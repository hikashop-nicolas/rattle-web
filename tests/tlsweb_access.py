"""tlsweb's `allow` and `deny` lines over HTTP/1.1 (ACCESS-PLAN.md A2 to A7), with clients on several addresses of 127.0.0.0/8: who may have what, the ways around a rule, the 403 itself,
content still arriving, and that a refused request never reaches PHP. tests/h2_access.py has the HTTP/2 side; both share tests/access_cases.py. Lines read at start: tests/tlsweb_access_lines.py.

Writes /config/rattle.conf and folders under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_access.py /t/out/tlsweb
"""
import os, socket, ssl, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import access_cases as C

BIN = sys.argv[1]
fail = 0
def check(name, ok, info=b""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:300], flush=True)
    fail |= not ok

ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
ctx.set_alpn_protocols(["http/1.1"])

def dial(who=C.OTHER):
    for _ in range(200):
        try: return ctx.wrap_socket(socket.create_connection(("127.0.0.1", 8443), timeout=15, source_address=(who, 0)))
        except ConnectionRefusedError: time.sleep(.05)
    raise SystemExit("FAIL server did not listen")

class Reply:
    def __init__(self, t, method="GET", rest=b""):
        b = rest
        while b"\r\n\r\n" not in b:
            d = self.recv(t)
            if not d: break
            b += d
        self.head, _, b = b.partition(b"\r\n\r\n")
        self.code = int(self.head[9:12] or 0)
        self.f = [(k.lower().decode(), v.strip().decode("latin-1")) for k, _, v in (l.partition(b":") for l in self.head.split(b"\r\n")[1:])]
        if self.get("transfer-encoding"):
            out = b""
            while True:
                while b"\r\n" not in b: b += self.recv(t) or b"0\r\n\r\n"
                n, _, b = b.partition(b"\r\n"); n = int(n, 16)
                while len(b) < n + 2: b += self.recv(t) or bytes(n + 2)
                out, b = out + b[:n], b[n + 2:]
                if not n: break
            self.body, self.rest = out, b; return
        n = 0 if method == "HEAD" else int(self.get("content-length") or 0)
        while len(b) < n:
            d = self.recv(t)
            if not d: break
            b += d
        self.body, self.rest = b[:n], b[n:]
    def recv(self, t):
        try: return t.recv(65536)
        except (ssl.SSLError, OSError): return b""
    def get(self, k): return next((x for n, x in self.f if n == k), None)
    def but_date(self): return [x for x in self.f if x[0] != "date"], self.body

def req(target, method="GET", host=C.D, extra="", body=b""):
    return ("%s %s HTTP/1.1\r\nHost: %s\r\n%s\r\n" % (method, target, host, extra)).encode("latin-1") + body

def ask(target, method="GET", who=C.OTHER, **k):
    with dial(who) as t:
        t.sendall(req(target, method, **k)); return Reply(t, method)

FORBIDDEN = None
def refused(r): return r.code == 403 and r.but_date() == FORBIDDEN and b"SECRET" not in r.head + r.body

def cases(tag):
    # One connection for each client.
    by = {}
    for c in C.CASES: by.setdefault(c[0], []).append(c)
    for who, cs in by.items():
        t = dial(who)
        for _, host, target, code, text in cs:
            asked = fpm.n; t.sendall(req(target, host=host)); r = Reply(t)
            ran = text is not None and text.startswith(b"ran ")
            ok = r.code == code and (fpm.n > asked) == ran
            if code == 403: ok = ok and refused(r)
            if text: ok = ok and text in r.body and (not ran or r.body == text + who.encode() + b"\n")
            check("%s %s %s%s: %d" % (tag, who, host, target, code), ok, (r.head, r.body[:80], fpm.n - asked))
            if r.get("connection") == "close" or not r.code: t.close(); t = dial(who)
        t.close()

def lost(size, tries=8):
    """How many clients that send size bytes before they read do not get the 403."""
    n, part = 0, b"u" * 65536
    for _ in range(tries):
        with dial() as t:
            try:
                t.sendall(req("/xmlrpc.php", "POST", extra="Content-Length: %d\r\n" % size))
                for _ in range(size // len(part)): t.sendall(part)
                n += Reply(t).code != 403
            except (ssl.SSLError, OSError): n += 1
    return n

C.setup()
fpm = C.Fpm()
srv = subprocess.Popen([BIN])
try:
    r = ask("/xmlrpc.php"); FORBIDDEN = r.but_date()
    check("the 403: no-store, one line of text, nothing of the request, the connection stays", r.code == 403 and r.get("cache-control") == "no-store" and r.get("content-type") == "text/plain" and r.get("date")
          and r.get("strict-transport-security") and r.get("last-modified") is None and r.get("etag") is None and r.get("connection") != "close" and r.body.count(b"\n") == 1 and b"xmlrpc" not in r.body, (r.head, r.body))
    cases("case")
    asked = fpm.n
    for m in ("GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH", "BREW"):
        for p in ("/xmlrpc.php", "/administrator/logs/e.txt"):
            x = "Content-Length: 5\r\n" if m in ("POST", "PUT", "PATCH") else ""
            r = ask(p, m, extra=x, body=b"hello" if x else b""); check("403 for %s %s" % (m, p), refused(r), r.head)
    h = ask("/administrator/logs/e.txt", "HEAD"); check("HEAD: the fields of GET, no content", h.code == 403 and h.but_date()[0] == FORBIDDEN[0] and not h.rest and not h.body, h.head)
    check("an existing file and a missing one: the same reply", ask("/administrator/logs/e.txt").but_date() == ask("/administrator/logs/none.txt").but_date() == ask("/administrator/logs/").but_date())
    for f in ("X-Forwarded-For: 127.10.0.1", "Forwarded: for=127.10.0.1", "X-Real-IP: 127.10.0.1", "Client-IP: 127.10.0.1", "X-Original-URL: /hello.txt", "X-Rewrite-URL: /hello.txt", "Referer: https://localhost/wp-admin/"):
        r = ask("/wp-login.php", extra=f + "\r\n"); check("no way in by " + f.split(":")[0], refused(r), r.head)
    r = ask("/hello.txt", who=C.PEST, extra="X-Forwarded-For: 127.10.0.1\r\n"); check("nor out of a block", refused(r), r.head)
    r = ask("/administrator/logs/e.txt", extra="If-None-Match: *\r\nRange: bytes=0-1\r\nIf-Modified-Since: Wed, 01 Jan 2031 00:00:00 GMT\r\n"); check("conditions and ranges ignored", refused(r), r.head)
    for p, ok in (("/x/../xmlrpc.php", (400, 403, 404)), ("//xmlrpc.php", (400, 403, 404)), ("/./xmlrpc.php", (400, 403, 404)), ("/%2e%2e/site/xmlrpc.php", (400, 403, 404)), ("/xmlrpc.php%00", (400, 403, 404)),
                  ("/x%2f..%2fxmlrpc.php", (400, 403, 404)), ("/%2fxmlrpc.php", (400, 403, 404)), ("/xmlrpc.php%2fx", (400, 403, 404))):
        r = ask(p); check("%s does not lead there" % p, r.code in ok and b"ran" not in r.body, (r.head, r.body))
    r = ask("https://localhost/xmlrpc.php"); check("absolute form", refused(r), r.head)
    r = ask("https://files.example.com/shut/f.txt", host=C.OPEN); check("absolute form names the site, not Host", refused(r), r.head)
    with dial() as t:
        t.sendall(b"GET /xmlrpc.php HTTP/1.0\r\n\r\n"); r = Reply(t); check("HTTP/1.0 without Host", r.code == 403, r.head)
    r = ask("/none", host="other.example.net"); check("another site's name is 421 first", r.code == 421, r.head)
    check("PHP was asked for none of these", fpm.n == asked, fpm.n - asked)
    # Content: read up to 16384 bytes and the connection lives on; else the 403 closes it, unread.
    for n in (0, 1, 16384):
        with dial() as t:
            t.sendall(req("/xmlrpc.php", "POST", extra="Content-Length: %d\r\n" % n, body=b"b" * n) + req("/hello.txt")); r = Reply(t); q = Reply(t, rest=r.rest)
            check("content of %d bytes, then the next request" % n, refused(r) and q.code == 200 and q.body == b"hello\n", (r.head, q.head))
    with dial() as t:
        t.sendall(req("/xmlrpc.php", "POST", extra="Transfer-Encoding: chunked\r\n", body=b"5\r\nhello\r\n0\r\n\r\n") + req("/hello.txt")); r = Reply(t); q = Reply(t, rest=r.rest)
        check("small chunked content, then the next request", refused(r) and q.code == 200, (r.head, q.head))
    for name, x in (("16385 bytes declared, none sent", "Content-Length: 16385\r\n"), ("1 GiB with Expect", "Content-Length: 1073741824\r\nExpect: 100-continue\r\n")):
        with dial() as t:
            t0 = time.time(); t.sendall(req("/xmlrpc.php", "POST", extra=x)); r = Reply(t); end = r.recv(t)
            check(name + ": the 403 at once, no 100, then close", r.code == 403 and r.get("connection") == "close" and end == b"" and time.time() - t0 < 3, (r.head, end))
    # The script behind PATH_INFO is refused only after the lookups: its content is not asked for either.
    with dial() as t:
        t.sendall(req("/xmlrpc.php/x", "POST", extra="Content-Length: 1073741824\r\nExpect: 100-continue\r\n")); r = Reply(t); check("PATH_INFO with Expect: no 100", r.code == 403 and r.get("connection") == "close", r.head)
    n = lost(6 << 20); check("6 MiB sent before reading: every client gets the 403", n == 0, "%d of 8 lost it" % n)
    with dial() as t:
        t.sendall(b"".join(req("/xmlrpc.php") + req("/hello.txt") for _ in range(3))); got, rest = [], b""
        for _ in range(6): r = Reply(t, rest=rest); rest = r.rest; got.append(r.code)
        check("6 pipelined requests in order", got == [403, 200] * 3, got)
    check("PHP still not asked", fpm.n == asked, fpm.n - asked)
    check("still running", srv.poll() is None)
finally: srv.kill(); srv.wait()

C.conf(C.shuffled())
srv = subprocess.Popen([BIN])
try: cases("other order")
finally: srv.kill(); srv.wait()
os.remove("/config/rattle.conf")
sys.exit(fail)
