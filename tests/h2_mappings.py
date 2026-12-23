"""tlsweb serving several folders under URL prefixes over HTTP/2 (MAPPINGS-PLAN.md): the checks of
tests/tlsweb_mappings.py through curl and nghttp, several locations on one connection, and a large file under a
location through small windows.

Writes /config/rattle.conf and folders under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-h2tools:local python3 /t/tests/h2_mappings.py /t/out/tlsweb
"""
import hashlib, os, re, shutil, subprocess, sys, time, socket

BIN = sys.argv[1]
URL = "https://localhost:8443"
assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"

def write(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(b)

shutil.rmtree("/srv", ignore_errors=True)
write("/srv/site/index.html", b"root index\n")
write("/srv/site/docs/shadow.txt", b"shadowed\n")
write("/srv/site/docsx/index.html", b"root docsx\n")
write("/srv/site/secret.txt", b"root secret\n")
write("/srv/docs/index.html", b"docs index\n")
write("/srv/docs/a.txt", b"docs a\n")
write("/srv/docs/.env", b"SECRET=1\n")
big = os.urandom(300_000)
write("/srv/docs/big.bin", big)
write("/srv/a/f.txt", b"a f\n")
write("/srv/ab/f.txt", b"ab f\n")
write("/srv/outside.txt", b"outside\n")
os.symlink("/srv/outside.txt", "/srv/docs/out.txt")
write("/config/rattle.conf", b"root /srv/site\nlocation /docs /srv/docs\nlocation /a/b /srv/ab\nlocation /a /srv/a\n")

fail = 0
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, str(info)[:160])
    fail |= not ok

def curl(path, *args):
    """(status, header dict, body) of one request over HTTP/2."""
    p = subprocess.run(["curl", "-sk", "--http2", "-D", "-", "-o", "/tmp/body", *args, URL + path], capture_output=True, timeout=60)
    lines = p.stdout.decode("latin-1").replace("\r", "").split("\n")
    m = re.match(r"HTTP/2 ([0-9]{3})", lines[0]) if lines else None
    hd = {}
    for l in lines[1:]:
        if ": " in l: k, v = l.split(": ", 1); hd[k.lower()] = v
    body = open("/tmp/body", "rb").read() if os.path.exists("/tmp/body") else b""
    if os.path.exists("/tmp/body"): os.remove("/tmp/body")
    return (m.group(1) if m else "none:" + lines[0]), hd, body

srv = subprocess.Popen([BIN])
try:
    for _ in range(200):
        try: socket.create_connection(("127.0.0.1", 8443), timeout=1).close(); break
        except OSError: time.sleep(.05)
    for p, want in [("/", b"root index\n"), ("/docs/", b"docs index\n"), ("/docs/a.txt", b"docs a\n"), ("/docsx/", b"root docsx\n"),
                    ("/a/f.txt", b"a f\n"), ("/a/b/f.txt", b"ab f\n"), ("/do%63s/a.txt", b"docs a\n")]:
        st, hd, b = curl(p)
        check("serves " + p, st == "200" and b == want, (st, b[:30]))
    for p, loc in [("/docs", "/docs/"), ("/a/b", "/a/b/"), ("/docsx", "/docsx/"), ("/docs?x=1", "/docs/?x=1")]:
        st, hd, b = curl(p)
        check("301 at " + p, st == "301" and hd.get("location") == loc, (st, hd))
    st, hd, b = curl("/docs/shadow.txt")
    check("no fallback to root", st == "404" and b"shadowed" not in b, st)
    for a in ["/docs/../secret.txt", "/docs/%2e%2e/secret.txt", "/docs/%2e%2e/%2e%2e/outside.txt", "/docs%2fa.txt", "/docs/.env",
              "/docs/out.txt", "/a/b/%2e%2e/f.txt", "/docs//a.txt"]:
        st, hd, b = curl(a, "--path-as-is")
        check("refused " + a, st in ("400", "404") and b"outside" not in b and b"SECRET" not in b and b"root secret" not in b
              and b"docs a" not in b and b"a f" not in b, st)
    p = subprocess.run(["nghttp", "-n", "-s", URL + "/docs/big.bin", URL + "/docs/a.txt", URL + "/a/b/f.txt", URL + "/a/f.txt",
                        URL + "/", URL + "/docs"], capture_output=True, timeout=60)
    codes = re.findall(r"^\s*[0-9]+\s+\+\S+\s+\+\S+\s+\S+\s+([0-9]{3})\s", p.stdout.decode(), re.M)
    check("six streams, four folders, one connection", p.returncode == 0 and sorted(codes) == ["200"] * 5 + ["301"], p.stdout[-400:])
    p = subprocess.run(["nghttp", "-w", "15", "-W", "16", URL + "/docs/big.bin"], capture_output=True, timeout=60)
    check("large file under a location through small windows", p.returncode == 0 and hashlib.sha256(p.stdout).digest() == hashlib.sha256(big).digest(), len(p.stdout))
    st, hd, b = curl("/docs/big.bin", "-H", "Range: bytes=-70000")
    check("206 under a location", st == "206" and b == big[-70000:], (st, len(b)))
finally:
    srv.kill(); srv.wait()
os.remove("/config/rattle.conf")
sys.exit(fail)
