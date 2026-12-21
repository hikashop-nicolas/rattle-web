"""tlsweb serving several sites by host name over HTTP/2 (HOSTS-PLAN.md): :authority picks the site as Host
does in HTTP/1.1 (tests/tlsweb_hosts_sites.py), without case and port; other names get 421; streams of one
connection for several sites; traversal per site; a large file of a host site through small windows.

Writes /config/rattle.conf and folders under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-h2tools:local python3 /t/tests/h2_hosts_sites.py /t/out/tlsweb
"""
import hashlib, os, re, shutil, socket, ssl, subprocess, sys, time

BIN = sys.argv[1]
assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"

def write(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(b)

shutil.rmtree("/srv", ignore_errors=True)
write("/srv/site/index.html", b"default index\n")
write("/srv/ddocs/x.txt", b"default docs x\n")
write("/srv/a/index.html", b"a index\n")
write("/srv/a/a.txt", b"a file\n")
write("/srv/adocs/x.txt", b"a docs x\n")
write("/srv/b/home.html", b"b home\n")
write("/srv/b/secret.txt", b"b secret\n")
big = os.urandom(300_000)
write("/srv/b/big.bin", big)
write("/srv/outside.txt", b"outside\n")
write("/config/rattle.conf", b"root /srv/site\nlocation /docs /srv/ddocs\n"
      b"host a.example.com www.a.example.com\nroot /srv/a\nlocation /docs /srv/adocs\n"
      b"host b.example.org\nroot /srv/b\nindex home.html\n")
others = [b"default index", b"default docs", b"a index", b"a file", b"a docs", b"b home", b"b secret", b"outside"]

fail = 0
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, str(info)[:160])
    fail |= not ok

def curl(host, path, *args):
    """(status, header dict, body) of one request over HTTP/2 to host (its :authority), on 127.0.0.1."""
    name = host.split(":")[0]
    p = subprocess.run(["curl", "-sk", "--http2", "--resolve", "%s:8443:127.0.0.1" % name, "-D", "-", "-o", "/tmp/body",
                        *args, "https://%s%s" % (host, path)], capture_output=True, timeout=60)
    lines = p.stdout.decode("latin-1").replace("\r", "").split("\n")
    m = re.match(r"HTTP/2 ([0-9]{3})", lines[0]) if lines else None
    hd = {}
    for l in lines[1:]:
        if ": " in l: k, v = l.split(": ", 1); hd[k.lower()] = v
    body = open("/tmp/body", "rb").read() if os.path.exists("/tmp/body") else b""
    if os.path.exists("/tmp/body"): os.remove("/tmp/body")
    return (m.group(1) if m else "none:" + lines[0]), hd, body

# Raw frames, for several :authority values on one connection.
PREFACE = b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n"
def frame(typ, flags, sid, payload=b""):
    return len(payload).to_bytes(3, "big") + bytes([typ, flags]) + sid.to_bytes(4, "big") + payload
def lit(idx, value):
    return (bytes([idx]) if idx < 15 else bytes([15, idx - 15])) + bytes([len(value)]) + value
def req(sid, authority, path):
    return frame(1, 5, sid, b"\x82\x87" + lit(4, path) + lit(1, authority))

def status_lit(p):
    n = p[1] & 0x7F
    v = p[2:2 + n]
    if not p[1] & 0x80: return v.decode("latin-1")
    # RFC 7541 Appendix B, the digits: '0' to '2' have 5 bits, '3' to '9' 6 bits.
    bits = "".join(format(x, "08b") for x in v)
    codes = {"00000": "0", "00001": "1", "00010": "2", "011001": "3", "011010": "4", "011011": "5", "011100": "6",
             "011101": "7", "011110": "8", "011111": "9"}
    out = ""
    while bits and len(out) < 3:
        for k, c in codes.items():
            if bits.startswith(k): out += c; bits = bits[len(k):]; break
        else: break
    return out

def streams(pairs):
    """stream id -> (status, body) for GETs of (authority, path) on one connection."""
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
    c.set_alpn_protocols(["h2"])
    s = socket.create_connection(("127.0.0.1", 8443), timeout=10)
    t = c.wrap_socket(s, server_hostname=None)  # no SNI: matched by :authority alone (H12)
    t.sendall(PREFACE + frame(4, 0, 0) + b"".join(req(1 + 2 * i, a, p) for i, (a, p) in enumerate(pairs)))
    want = {1 + 2 * i for i in range(len(pairs))}
    buf, st, body, ended, end = b"", {}, {}, set(), time.time() + 10
    while time.time() < end and not want <= ended:
        try: d = t.recv(65536)
        except (ssl.SSLError, OSError): break
        if not d: break
        buf += d
        while len(buf) >= 9 and len(buf) >= 9 + int.from_bytes(buf[:3], "big"):
            n = int.from_bytes(buf[:3], "big")
            typ, flags, sid, p = buf[3], buf[4], int.from_bytes(buf[5:9], "big") & 0x7FFFFFFF, buf[9:9 + n]
            buf = buf[9 + n:]
            if typ == 4 and not flags & 1: t.sendall(frame(4, 1, 0))
            if typ == 1:
                idx = {0x88: "200", 0x8d: "404", 0x8c: "400"}
                # 421 has no static-table entry: a literal :status (name index 8), its value raw or Huffman coded.
                st[sid] = idx.get(p[0]) or (status_lit(p) if p[0] & 0xF0 in (0x00, 0x10) and p[0] & 0x0F == 8 else "other 0x%02x" % p[0])
            if typ == 0: body[sid] = body.get(sid, b"") + p
            if typ in (0, 1) and flags & 1: ended.add(sid)
    t.close()
    return {s: (st.get(s), body.get(s, b"")) for s in want}

srv = subprocess.Popen([BIN])
try:
    for _ in range(200):
        try: socket.create_connection(("127.0.0.1", 8443), timeout=1).close(); break
        except OSError: time.sleep(.05)
    for h, p, want in [("a.example.com:8443", "/", b"a index\n"), ("A.Example.COM:8443", "/a.txt", b"a file\n"),
                       ("www.a.example.com:8443", "/docs/x.txt", b"a docs x\n"), ("B.EXAMPLE.ORG:8443", "/", b"b home\n"),
                       ("localhost:8443", "/", b"default index\n"), ("localhost:8443", "/docs/x.txt", b"default docs x\n"),
                       ("rattle-web.example.com:8443", "/", b"default index\n")]:
        st, hd, b = curl(h, p)
        check("serves %s %s" % (h, p), st == "200" and b == want, (st, b[:30]))
    for h in ["c.example.com:8443", "example.org:8443", "b.example.com:8443"]:
        st, hd, b = curl(h, "/")
        check("421 for " + h, st == "421" and all(o not in b for o in others), st)
    for h, p in [("a.example.com:8443", "/home.html"), ("b.example.org:8443", "/a.txt"), ("b.example.org:8443", "/docs/x.txt")]:
        st, hd, b = curl(h, p)
        check("not in that site: %s %s" % (h, p), st == "404" and all(o not in b for o in others), st)
    for h, a in [("a.example.com:8443", "/%2e%2e/b/secret.txt"), ("a.example.com:8443", "/docs/%2e%2e/%2e%2e/outside.txt"),
                 ("b.example.org:8443", "/../a/a.txt"), ("localhost:8443", "/%2e%2e/b/secret.txt")]:
        st, hd, b = curl(h, a, "--path-as-is")
        check("refused %s %s" % (h, a), st in ("400", "404") and all(o not in b for o in others), st)
    r = streams([(b"a.example.com", b"/a.txt"), (b"B.example.org:8443", b"/"), (b"localhost", b"/"), (b"www.a.example.com", b"/docs/x.txt"),
                 (b"c.example.org", b"/"), (b"b.example.org", b"/secret.txt")])
    check("six streams, three sites and a 421, one connection",
          r == {1: ("200", b"a file\n"), 3: ("200", b"b home\n"), 5: ("200", b"default index\n"), 7: ("200", b"a docs x\n"),
                9: ("421", r.get(9, (0, b""))[1]), 11: ("200", b"b secret\n")}, r)
    p = subprocess.run(["nghttp", "-w", "15", "-W", "16", "-H", ":authority: B.example.org:8443", "https://127.0.0.1:8443/big.bin"],
                       capture_output=True, timeout=60)
    check("large file of a host site through small windows", p.returncode == 0 and hashlib.sha256(p.stdout).digest() == hashlib.sha256(big).digest(), len(p.stdout))
    st, hd, b = curl("b.example.org:8443", "/big.bin", "-H", "Range: bytes=-70000")
    check("206 of a host site", st == "206" and b == big[-70000:], (st, len(b)))
finally:
    srv.kill(); srv.wait()
os.remove("/config/rattle.conf")
sys.exit(fail)
