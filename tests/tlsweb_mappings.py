"""tlsweb serving several folders under URL prefixes (MAPPINGS-PLAN.md): nested prefixes, whole segments only,
the 301 at a prefix, decoded matching, traversal attempts per location, pieces of a large file under a location,
and bad configs refused with their line. HTTP/1.1; tests/h2_mappings.py has the HTTP/2 side. Not run by check.sh.

Writes /config/rattle.conf and folders under /srv, so run it only in a throwaway Linux container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_mappings.py /t/out/tlsweb
"""
import os, re, shutil, socket, ssl, subprocess, sys, time

BIN = sys.argv[1]
assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"

def write(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(b)

def conf(text):
    write("/config/rattle.conf", text.encode())

shutil.rmtree("/srv", ignore_errors=True)
write("/srv/site/index.html", b"root index\n")
write("/srv/site/docs/shadow.txt", b"shadowed\n")
write("/srv/site/docsx/index.html", b"root docsx\n")
write("/srv/site/secret.txt", b"root secret\n")
write("/srv/docs/index.html", b"docs index\n")
write("/srv/docs/a.txt", b"docs a\n")
write("/srv/docs/apix.txt", b"docs apix\n")
write("/srv/docs/sub/index.html", b"docs sub\n")
write("/srv/docs/.env", b"SECRET=1\n")
big = os.urandom(300_000)
write("/srv/docs/big.bin", big)
write("/srv/api/index.html", b"api index\n")
write("/srv/api/x.txt", b"api x\n")
write("/srv/a/f.txt", b"a f\n")
write("/srv/a/bc.txt", b"a bc\n")
write("/srv/a/b/f.txt", b"a/b in a\n")
write("/srv/ab/f.txt", b"ab f\n")
write("/srv/outside.txt", b"outside\n")
os.symlink("/srv/outside.txt", "/srv/docs/out.txt")
os.symlink("/srv/site", "/srv/docs/up")
# Order in the file does not matter: the longer prefixes come first here for /a and after for /docs.
conf("root /srv/site\nlocation /docs /srv/docs\nlocation /a/b /srv/ab\nlocation /a /srv/a\nlocation /docs/api /srv/api\n")

ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
ctx.set_alpn_protocols(["http/1.1"])

def connect():
    for _ in range(200):
        try: return socket.create_connection(("127.0.0.1", 8443), timeout=10)
        except OSError: time.sleep(.05)
    raise SystemExit("FAIL server did not listen")

def ask(req, slow=False):
    s = connect()
    if slow: s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    with ctx.wrap_socket(s, server_hostname="localhost") as t:
        t.sendall(req)
        out = b""
        while True:
            try: d = t.recv(1024 if slow else 65536)
            except (ssl.SSLError, OSError): break
            if not d: break
            out += d
            if slow: time.sleep(.001)
    return out

def get(path, method=b"GET"):
    return method + b" " + path + b" HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"

def head_of(r): return r.split(b"\r\n\r\n", 1)[0]
def body_of(r): return r.split(b"\r\n\r\n", 1)[1] if b"\r\n\r\n" in r else b""
def code(r): return r[9:12]
def field(r, name):
    m = re.search(rb"\r\n" + name + rb": ([^\r]*)\r\n", head_of(r) + b"\r\n", re.I)
    return m.group(1) if m else None

fail = 0
def check(name, ok, info=b""):
    global fail
    print("PASS" if ok else "FAIL", name, info[:120] if isinstance(info, bytes) else info)
    fail |= not ok

srv = subprocess.Popen([BIN])
try:
    served = [(b"/", b"root index\n"), (b"/docs/", b"docs index\n"), (b"/docs/a.txt", b"docs a\n"),
              (b"/docs/sub/", b"docs sub\n"), (b"/docsx/", b"root docsx\n"), (b"/docs/api/", b"api index\n"),
              (b"/docs/api/x.txt", b"api x\n"), (b"/docs/apix.txt", b"docs apix\n"), (b"/a/f.txt", b"a f\n"),
              (b"/a/bc.txt", b"a bc\n"), (b"/a/b/f.txt", b"ab f\n"), (b"/do%63s/a.txt", b"docs a\n"),
              (b"/docs/%61.txt", b"docs a\n"), (b"/a/%62/f.txt", b"ab f\n"), (b"/secret.txt", b"root secret\n"),
              (b"http://localhost/docs/a.txt", b"docs a\n")]
    for p, want in served:
        r = ask(get(p))
        check("serves " + p.decode(), code(r) == b"200" and body_of(r) == want, head_of(r) + b" " + body_of(r)[:30])
    for p, loc in [(b"/docs", b"/docs/"), (b"/docs?x=1", b"/docs/"), (b"/a/b", b"/a/b/"), (b"/a", b"/a/"),
                   (b"/docs/api", b"/docs/api/"), (b"/docsx", b"/docsx/"), (b"/docs/sub", b"/docs/sub/"), (b"/do%63s", b"/do%63s/")]:
        r = ask(get(p))
        check("301 at " + p.decode(), code(r) == b"301" and field(r, b"Location") == loc, head_of(r))
    r = ask(get(b"/docs", b"HEAD"))
    check("HEAD at a prefix: 301, no content", code(r) == b"301" and body_of(r) == b"", head_of(r))
    # A location hides the same name under root (or a shorter location); nothing falls back.
    for p in [b"/docs/shadow.txt", b"/docs/missing.txt", b"/a/b/missing", b"/a/b/"]:
        r = ask(get(p))
        check("no fallback " + p.decode(), code(r) == b"404" and b"shadowed" not in r and b"a/b in a" not in r, head_of(r))
    attacks = [b"/docs/..", b"/docs/../secret.txt", b"/docs/%2e%2e/secret.txt", b"/docs/%2E%2E/secret.txt",
               b"/docs/%2e%2e/%2e%2e/outside.txt", b"/docs/..%2fsecret.txt", b"/docs%2fa.txt", b"/docs%2Fa.txt",
               b"/docs%5ca.txt", b"/docs/.env", b"/docs/%2eenv", b"/docs/out.txt", b"/docs/up/secret.txt",
               b"/docs//a.txt", b"/docs/./a.txt", b"/docs/a.txt%00", b"/a/b/../f.txt", b"/a/b/%2e%2e/f.txt",
               b"/a/b/%2e%2e/%2e%2e/outside.txt", b"/a/%2e%2e/docs/a.txt", b"/docs/api/%2e%2e/a.txt",
               b"http://localhost/docs/%2e%2e/secret.txt"]
    for a in attacks:
        r = ask(get(a))
        check("refused " + a.decode()[:44], code(r) in (b"400", b"404") and b"outside" not in r and b"SECRET" not in r
              and b"root secret" not in r and b"docs a" not in r and b"a/b in a" not in r and b"a f" not in r, head_of(r))
    two = b"GET /docs/a.txt HTTP/1.1\r\nHost: localhost\r\n\r\nGET /a/b/f.txt HTTP/1.1\r\nHost: localhost\r\n\r\n" + get(b"/")
    r = ask(two)
    check("kept connection: three folders", re.findall(rb"HTTP/1\.1 ([0-9]{3}) ", r) == [b"200"] * 3 and b"docs a\n" in r and b"ab f\n" in r
          and r.endswith(b"root index\n"), r[-60:])
    r = ask(get(b"/docs/big.bin"), slow=True)
    check("large file under a location to a slow reader", code(r) == b"200" and body_of(r) == big, len(body_of(r)))
    r = ask(b"GET /docs/big.bin HTTP/1.1\r\nHost: localhost\r\nRange: bytes=-70000\r\nConnection: close\r\n\r\n")
    check("206 under a location over several pieces", code(r) == b"206" and body_of(r) == big[-70000:], head_of(r))
finally:
    srv.kill(); srv.wait()

# No cap on locations (HOSTS-PLAN.md H18): 200 locations start and the last one answers.
for i in range(200): os.makedirs("/srv/m/%d" % i, exist_ok=True)
conf("root /srv/site\n" + "".join("location /m%d /srv/m/%d\n" % (i, i) for i in range(200)))
srv = subprocess.Popen([BIN])
try:
    r = ask(get(b"/m199/"))
    check("200 locations start", code(r) in (b"404",) and srv.poll() is None, head_of(r))
finally:
    srv.kill(); srv.wait()

def refused(name, text, line, reason):
    conf(text)
    p = subprocess.run([BIN], capture_output=True, timeout=20)
    want = ("rattle.conf:%d: %s" % (line, reason)).encode()
    check("refused config: " + name, p.returncode == 27 and want in p.stderr, p.stderr)

refused("prefix twice", "root /srv/site\nlocation /docs /srv/docs\nlocation /docs /srv/api\n", 3, "location: prefix given twice")
refused("folder does not open", "root /srv/site\nlocation /docs /srv/docs\n\nlocation /m /srv/missing\n", 4, "location: the folder cannot be opened")
refused("folder is a file", "root /srv/site\nlocation /m /srv/outside.txt\n", 2, "location: the folder cannot be opened")
refused("relative prefix", "root /srv/site\nlocation docs /srv/docs\n", 2, "location: the prefix")
refused("prefix /", "root /srv/site\nlocation / /srv/docs\n", 2, "location: the prefix")
refused("prefix with a final /", "root /srv/site\nlocation /docs/ /srv/docs\n", 2, "location: the prefix")
refused("prefix with ..", "root /srv/site\nlocation /a/../docs /srv/docs\n", 2, "location: the prefix")
refused("prefix with //", "root /srv/site\nlocation /a//b /srv/docs\n", 2, "location: the prefix")
refused("prefix with %", "root /srv/site\nlocation /do%63s /srv/docs\n", 2, "location: the prefix")
refused("prefix with a dotfile", "root /srv/site\nlocation /.git /srv/docs\n", 2, "location: the prefix")
refused("relative folder", "root /srv/site\nlocation /docs srv/docs\n", 2, "location: the folder is")
refused("folder with ..", "root /srv/site\nlocation /docs /srv/../etc\n", 2, "location: the folder is")
refused("one value", "root /srv/site\nlocation /docs\n", 2, "location: expected a prefix and a folder")
refused("three values", "root /srv/site\nlocation /docs /srv/docs /srv/api\n", 2, "location: expected a prefix and a folder")
refused("location before a bad line still names that line", "location /docs /srv/docs\nroot /srv/site\nlisten 80\n", 3, "unknown directive")
# PHP lines (PHP-PLAN.md P4): their own reasons with their line; not served yet, so the server does not start.
refused("a relative php socket", "root /srv/site\nphp fpm.sock\n", 2, "php: the socket is an absolute path")
refused("front without php", "root /srv/site\nfront / /index.php\n", 2, "front, static and body_max need a php line")
refused("server_port out of range", "root /srv/site\nserver_port 65536\n", 2, "server_port: one port")
refused("five index names", "root /srv/site\nindex a b c d e\n", 2, "index: one to four plain file names")
refused("php, not served yet", "root /srv/site\nphp /run/fpm/php.sock\n", 0, "php and several index names are not served yet")
refused("php in a host site", "root /srv/site\nhost a.example.com\nroot /srv/docs\nphp /run/fpm/php.sock\n", 0, "php and several index names are not served yet")
refused("two index names, not served yet", "root /srv/site\nindex index.html a.html\n", 0, "php and several index names are not served yet")
os.remove("/config/rattle.conf")
sys.exit(fail)
