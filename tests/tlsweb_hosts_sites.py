"""tlsweb serving several sites by host name (HOSTS-PLAN.md): host lines in rattle.conf, names matched
without case, without the port and without one final dot, the default site for the built-in names (unless
a host site is given one), no cap on sites, names or locations, 421 for any other name,
traversal attempts per site, locations inside a site, pieces of a large file of a host site, and bad
configs refused with their line. HTTP/1.1; tests/h2_hosts_sites.py has the HTTP/2 side. Not run by check.sh.

Writes /config/rattle.conf and folders under /srv, so run it only in a throwaway Linux container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_hosts_sites.py /t/out/tlsweb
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
write("/srv/site/index.html", b"default index\n")
write("/srv/site/only-default.txt", b"default only\n")
write("/srv/ddocs/x.txt", b"default docs x\n")
write("/srv/a/index.html", b"a index\n")
write("/srv/a/a.txt", b"a file\n")
write("/srv/a/docs/shadow.txt", b"a shadowed\n")
write("/srv/adocs/index.html", b"a docs index\n")
write("/srv/adocs/x.txt", b"a docs x\n")
write("/srv/adocs/.env", b"SECRET=1\n")
write("/srv/b/home.html", b"b home\n")
write("/srv/b/secret.txt", b"b secret\n")
big = os.urandom(300_000)
write("/srv/b/big.bin", big)
write("/srv/outside.txt", b"outside\n")
os.symlink("/srv/outside.txt", "/srv/a/out.txt")
os.symlink("/srv/b", "/srv/a/up")
# The default site first (it answers localhost and rattle-web.example.com), then two host sites.
conf("# default\nroot /srv/site\nlocation /docs /srv/ddocs\n\n"
     "host a.example.com WWW.A.Example.com\nroot /srv/a\nlocation /docs /srv/adocs\n\n"
     "host B.example.org\nroot /srv/b\nindex home.html\n")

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
    with ctx.wrap_socket(s, server_hostname=None) as t:  # no SNI: matched by Host alone (H12)
        t.sendall(req)
        out = b""
        while True:
            try: d = t.recv(1024 if slow else 65536)
            except (ssl.SSLError, OSError): break
            if not d: break
            out += d
            if slow: time.sleep(.001)
    return out

def get(host, path, method=b"GET", extra=b""):
    h = b"" if host is None else b"Host: " + host + b"\r\n"
    return method + b" " + path + b" HTTP/1.1\r\n" + h + extra + b"Connection: close\r\n\r\n"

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

others = [b"default index", b"default only", b"default docs", b"a index", b"a file", b"a docs", b"a shadowed",
          b"b home", b"b secret", b"outside", b"SECRET"]
def only(r, want):
    return all(o not in r for o in others if o not in want)

srv = subprocess.Popen([BIN])
try:
    served = [(b"a.example.com", b"/", b"a index\n"), (b"A.EXAMPLE.COM:8443", b"/a.txt", b"a file\n"),
              (b"www.a.example.com", b"/", b"a index\n"), (b"Www.A.example.COM:443", b"/a.txt", b"a file\n"),
              (b"b.example.org", b"/", b"b home\n"), (b"B.Example.Org:8443", b"/", b"b home\n"),
              (b"localhost", b"/", b"default index\n"), (b"localhost:8443", b"/only-default.txt", b"default only\n"),
              (b"rattle-web.example.com", b"/", b"default index\n"), (b"RATTLE-WEB.example.com:8443", b"/", b"default index\n"),
              (b"a.example.com", b"/docs/x.txt", b"a docs x\n"), (b"a.example.com", b"/docs/", b"a docs index\n"),
              (b"localhost", b"/docs/x.txt", b"default docs x\n"), (b"a.example.com", b"/do%63s/x.txt", b"a docs x\n"),
              # One final dot is the DNS root's (H17): the same name.
              (b"a.example.com.", b"/", b"a index\n"), (b"B.example.org.:8443", b"/", b"b home\n"), (b"localhost.", b"/", b"default index\n")]
    for h, p, want in served:
        r = ask(get(h, p))
        check("serves %s %s" % (h.decode(), p.decode()), code(r) == b"200" and body_of(r) == want and only(r, want), head_of(r) + b" " + body_of(r)[:30])
    r = ask(b"GET / HTTP/1.0\r\n\r\n")
    check("HTTP/1.0 without Host: the default site", code(r) == b"200" and body_of(r) == b"default index\n", head_of(r))
    for h, p, want in [(b"localhost", b"https://b.example.org/", b"b home\n"), (b"b.example.org", b"https://A.example.com:8443/a.txt", b"a file\n"),
                       (b"a.example.com", b"https://localhost/", b"default index\n")]:
        r = ask(get(h, p))
        check("absolute form names the site: " + p.decode(), code(r) == b"200" and body_of(r) == want, head_of(r))
    for h in [b"example.com", b"c.example.com", b"example.org", b"a.example.org", b"b.example.com", b"xa.example.com",
              b"www.b.example.org", b"127.0.0.1:8443", b"[::1]:8443"]:
        r = ask(get(h, b"/"))
        check("421 for " + h.decode(), code(r) == b"421" and only(r, []), head_of(r))
    r = ask(get(b"localhost", b"https://c.example.org/"))
    check("421 for an absolute form outside the names", code(r) == b"421", head_of(r))
    r = ask(get(b"c.example.org", b"/", b"HEAD"))
    check("421 to HEAD, no content", code(r) == b"421" and r.endswith(b"\r\n\r\n"), head_of(r))
    # Each site is its own folder: nothing of another site, nothing outside, no fallback.
    for h, p in [(b"a.example.com", b"/home.html"), (b"a.example.com", b"/only-default.txt"), (b"b.example.org", b"/a.txt"),
                 (b"b.example.org", b"/docs/x.txt"), (b"localhost", b"/a.txt"), (b"localhost", b"/home.html"),
                 (b"a.example.com", b"/docs/shadow.txt")]:
        r = ask(get(h, p))
        check("not in that site: %s %s" % (h.decode(), p.decode()), code(r) == b"404" and only(r, []), head_of(r))
    attacks = [(b"a.example.com", b"/../b/secret.txt"), (b"a.example.com", b"/%2e%2e/b/secret.txt"), (b"a.example.com", b"/%2E%2E/site/only-default.txt"),
               (b"a.example.com", b"/docs/%2e%2e/a.txt"), (b"a.example.com", b"/docs/%2e%2e/%2e%2e/outside.txt"), (b"a.example.com", b"/docs/.env"),
               (b"a.example.com", b"/out.txt"), (b"a.example.com", b"/up/secret.txt"), (b"a.example.com", b"/docs%2fx.txt"),
               (b"b.example.org", b"/%2e%2e/a/a.txt"), (b"b.example.org", b"/..%2fa/a.txt"), (b"b.example.org", b"/%2e%2e/outside.txt"),
               (b"localhost", b"/%2e%2e/a/a.txt"), (b"localhost", b"/docs/%2e%2e/%2e%2e/b/secret.txt"),
               (b"localhost", b"https://a.example.com/%2e%2e/b/secret.txt")]
    for h, a in attacks:
        r = ask(get(h, a))
        check("refused %s %s" % (h.decode(), a.decode()[:40]), code(r) in (b"400", b"404") and only(r, []), head_of(r))
    r = ask(get(b"a.example.com", b"/docs"))
    check("301 at a location of a host site", code(r) == b"301" and field(r, b"Location") == b"/docs/", head_of(r))
    three = (b"GET /a.txt HTTP/1.1\r\nHost: a.example.com\r\n\r\nGET / HTTP/1.1\r\nHost: b.example.org\r\n\r\n"
             b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n" + get(b"www.a.example.com:8443", b"/docs/x.txt"))
    r = ask(three)
    check("kept connection: four requests, three sites", re.findall(rb"HTTP/1\.1 ([0-9]{3}) ", r) == [b"200"] * 4
          and r.find(b"a file\n") < r.find(b"b home\n") < r.find(b"default index\n") < r.find(b"a docs x\n"), r[-80:])
    r = ask(b"GET / HTTP/1.1\r\nHost: a.example.com\r\n\r\nGET / HTTP/1.1\r\nHost: c.example.org\r\n\r\nGET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
    check("421 on a kept connection closes it", re.findall(rb"HTTP/1\.1 ([0-9]{3}) ", r) == [b"200", b"421"], r[-80:])
    r = ask(get(b"B.EXAMPLE.ORG:8443", b"/big.bin"), slow=True)
    check("large file of a host site to a slow reader", code(r) == b"200" and body_of(r) == big, len(body_of(r)))
    r = ask(get(b"b.example.org", b"/big.bin", extra=b"Range: bytes=-70000\r\n"))
    check("206 of a host site over several pieces", code(r) == b"206" and body_of(r) == big[-70000:], head_of(r))
finally:
    srv.kill(); srv.wait()

# No host line: exactly the sites of before (example names stay 421).
conf("root /srv/site\n")
srv = subprocess.Popen([BIN])
try:
    r = ask(get(b"localhost", b"/"))
    check("no host line: localhost", code(r) == b"200" and body_of(r) == b"default index\n", head_of(r))
    r = ask(get(b"a.example.com", b"/"))
    check("no host line: other names 421", code(r) == b"421", head_of(r))
finally:
    srv.kill(); srv.wait()

# The lines of plain HTTP (PORT80-PLAN.md R16) change nothing here.
conf("http_port 8081\nroot /srv/site\nacme_webroot /srv/acme\nhttp_connections 16\nlocation /docs /srv/ddocs\n"
     "host a.example.com\nroot /srv/a\n")
srv = subprocess.Popen([BIN])
try:
    for h, p, want in [(b"localhost", b"/", b"default index\n"), (b"a.example.com", b"/a.txt", b"a file\n"), (b"localhost", b"/docs/x.txt", b"default docs x\n")]:
        r = ask(get(h, p))
        check("plain HTTP lines: %s %s" % (h.decode(), p.decode()), code(r) == b"200" and body_of(r) == want, head_of(r))
    r = ask(get(b"localhost", b"/.well-known/acme-challenge/" + b"a" * 43))
    check("plain HTTP lines: no challenge over HTTPS", code(r) == b"404", head_of(r))
    s = socket.socket()
    check("plain HTTP lines: tlsweb does not listen on http_port", s.connect_ex(("127.0.0.1", 8081)) != 0)
    s.close()
finally:
    srv.kill(); srv.wait()

# No cap (H18): 40 host sites of 12 names and a wildcard each, 100 locations; the last ones answer.
for i in range(40): os.makedirs("/srv/h/%d" % i, exist_ok=True)
write("/srv/h/39/index.html", b"h39\n")
many = ("root /srv/site\n" + "".join("location /d%d /srv/h/0\n" % k for k in range(40))
        + "".join("host " + " ".join("n%d.s%d.example.com" % (j, i) for j in range(12)) + " *.w%d.example.com\nroot /srv/h/%d\n" % (i, i)
                  for i in range(40))
        + "".join("location /m%d /srv/h/39/m%d\n" % (k, k) for k in range(60)))
for k in range(60): os.makedirs("/srv/h/39/m%d" % k, exist_ok=True)
conf(many)
srv = subprocess.Popen([BIN])
try:
    r = ask(get(b"N11.S39.example.com", b"/"))
    check("40 host sites of 13 names start", code(r) == b"200" and body_of(r) == b"h39\n", head_of(r))
    r = ask(get(b"any.w39.example.com", b"/"))
    check("the last site's wildcard answers", code(r) == b"200" and body_of(r) == b"h39\n", head_of(r))
    write("/srv/h/39/m59/f.txt", b"h39 m59\n")
    r = ask(get(b"n0.s39.example.com", b"/m59/f.txt"))
    check("the 100th location answers", code(r) == b"200" and body_of(r) == b"h39 m59\n", head_of(r))
    r = ask(get(b"n12.s39.example.com", b"/"))
    check("a name no site holds is still 421", code(r) == b"421", head_of(r))
finally:
    srv.kill(); srv.wait()

# A built-in name given to a host site (H19): that site serves it; the other built-in name stays the default's.
conf("root /srv/site\nhost localhost a.example.com\nroot /srv/a\n")
srv = subprocess.Popen([BIN])
try:
    r = ask(get(b"localhost:8443", b"/"))
    check("localhost given to a host site", code(r) == b"200" and body_of(r) == b"a index\n", head_of(r))
    r = ask(get(b"rattle-web.example.com", b"/"))
    check("the other built-in name stays the default site's", code(r) == b"200" and body_of(r) == b"default index\n", head_of(r))
    r = ask(b"GET / HTTP/1.0\r\n\r\n")
    check("no Host, no server_name: the default site", code(r) == b"200" and body_of(r) == b"default index\n", head_of(r))
finally:
    srv.kill(); srv.wait()

def refused(name, text, line, reason):
    conf(text)
    p = subprocess.run([BIN], capture_output=True, timeout=20)
    want = ("rattle.conf:%d: %s" % (line, reason)).encode()
    check("refused config: " + name, p.returncode == 27 and want in p.stderr, p.stderr)

base = "root /srv/site\n"
refused("no name", base + "host\nroot /srv/a\n", 2, "host: expected a name")
refused("name twice on a line", base + "host a.example.com A.example.com\nroot /srv/a\n", 2, "host: name given twice")
refused("name twice across sites", base + "host a.example.com\nroot /srv/a\nhost b.example.org a.EXAMPLE.com\nroot /srv/b\n", 4, "host: name given twice")
refused("built-in name in two sites", base + "host localhost\nroot /srv/a\nhost LOCALHOST\nroot /srv/b\n", 4, "host: name given twice")
refused("wildcard twice", base + "host *.w.example.com\nroot /srv/a\nhost *.W.Example.com\nroot /srv/b\n", 4, "host: name given twice")
for bad in ["*", "*.", "**.example.com", "*example.com", "a.*.example.com", "*.*.example.com", "*.example.com.", "a_b.example.com", "a.example.com:8443", "a.example.com.", ".a.example.com", "a..example.com",
            "-a.example.com", "a-.example.com", "a" * 64 + ".example.com", "a/b.example.com"]:
    refused("bad name " + bad[:20], base + "host " + bad + "\nroot /srv/a\n", 2, "host: a name is letters, digits, '-' and '.'")
refused("site without root, then another", base + "host a.example.com\nindex a.txt\n\nhost b.example.org\nroot /srv/b\n", 2, "host: the site has no root, nor a redirect for /*")
refused("last site without root", base + "host a.example.com\nroot /srv/a\nhost b.example.org\n# none\n", 4, "host: the site has no root, nor a redirect for /*")
refused("root does not open", base + "host a.example.com\nroot /srv/a\n\nhost b.example.org\nroot /srv/missing\n", 5, "host: the site's root cannot be opened")
refused("root is a file", base + "host b.example.org\nroot /srv/outside.txt\n", 2, "host: the site's root cannot be opened")
refused("location of a site does not open", base + "host a.example.com\nroot /srv/a\nlocation /docs /srv/missing\n", 4, "location: the folder cannot be opened")
refused("default root missing", "host a.example.com\nroot /srv/a\n", 0, "root is missing")
refused("root twice in a site", base + "host a.example.com\nroot /srv/a\nroot /srv/b\n", 4, "directive given twice")
refused("prefix twice in a site", base + "host a.example.com\nroot /srv/a\nlocation /d /srv/adocs\nlocation /d /srv/ddocs\n", 5, "location: prefix given twice")
refused("unknown directive in a site", base + "host a.example.com\nroot /srv/a\nlisten 80\n", 4, "unknown directive")
for name, good, bad, why in [("http_port", "8081", ["0", "65536", "x", "80 81", ""], "one port, 1 to 65535"),
                             ("acme_webroot", "/srv/acme", ["srv/acme", "/srv/../acme", "/srv/.acme", "/srv//acme", ""], "the folder is an absolute path of plain names"),
                             ("http_connections", "512", ["15", "4097", "-1", "many", "16 17", ""], "one number, 16 to 4096"),
                             ("connections_per_address", "0", ["4097", "-1", "many", "16 17", ""], "one number, 0 (no limit) to 4096"),
                             ("ipv6", "off", ["yes", "on off", "ON", ""], "on or off")]:
    for b in bad: refused("%s %s" % (name, b), base + name + " " + b + "\n", 2, name + ": " + why)
    refused(name + " twice", base + (name + " " + good + "\n") * 2, 3, name + ": given twice")
    refused(name + " in a site", base + "host a.example.com\nroot /srv/a\n" + name + " " + good + "\n", 4, name + ": before the first host line")
refused("http_port 8443", base + "http_port 8443\n", 2, "http_port: 8443 is the port tlsweb listens on")
os.remove("/config/rattle.conf")
sys.exit(fail)
