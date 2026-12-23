"""tlsweb's `redirect` lines over HTTP/1.1 (REDIRECTS-PLAN.md): which address goes where, the query, the five codes, every
method, content still arriving, sites without a root, and every file refused at start with its line.
tests/h2_redirects.py has the HTTP/2 side; the cases both share are in tests/redirect_cases.py.

Writes /config/rattle.conf and folders under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_redirects.py /t/out/tlsweb
"""
import os, re, socket, ssl, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import redirect_cases as C

BIN = sys.argv[1]
fail = 0
def check(name, ok, info=b""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:300], flush=True)
    fail |= not ok

ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
ctx.set_alpn_protocols(["http/1.1"])

def dial(name=None):
    for _ in range(200):
        try: return ctx.wrap_socket(socket.create_connection(("127.0.0.1", 8443), timeout=15), server_hostname=name)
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
        n = 0 if method == "HEAD" else int(self.get("content-length") or 0)
        while len(b) < n:
            d = self.recv(t)
            if not d: break
            b += d
        self.body, self.rest = b[:n], b[n:]
    def recv(self, t):
        try: return t.recv(65536)
        except (ssl.SSLError, OSError): return b""
    def get(self, k):
        v = [x for n, x in self.f if n == k]
        return v[0] if len(v) == 1 else (None if not v else v)

def req(host, target, method="GET", extra="", body=b""):
    return ("%s %s HTTP/1.1\r\nHost: %s\r\n%s\r\n" % (method, target, host, extra)).encode("latin-1") + body

def ask(host, target, method="GET", extra="", body=b""):
    with dial() as t:
        t.sendall(req(host, target, method, extra, body))
        return Reply(t, method)

def cases(tag):
    # All on a few connections: a redirect keeps its connection open.
    t, used = dial(), 0
    for host, target, code, loc in C.CASES:
        t.sendall(req(host, target)); r = Reply(t); used += 1
        ok = r.code == code and r.get("location") == loc
        if code in (301, 302, 303, 307, 308) and target != "/sub":
            ok = ok and r.get("cache-control") is None and r.get("content-type") == "text/plain" and r.body and r.get("date") and r.get("strict-transport-security")
            ok = ok and r.get("connection") != "close"
        check("%s %s%s: %d %s" % (tag, host, target, code, loc or ""), ok, r.head)
        if r.get("connection") == "close" or not r.head or r.code == 0: t.close(); t = dial()
    t.close()

class Server:
    def __enter__(self): self.p = subprocess.Popen([BIN]); return self
    def __exit__(self, *a): self.p.kill(); self.p.wait()

def lost(target, code, size, tries=8):
    """How many clients that send size bytes before they read do not get the reply."""
    n, part = 0, b"u" * 65536
    for _ in range(tries):
        with dial() as t:
            try:
                t.sendall(req(C.D, target, "POST", "Content-Length: %d\r\n" % size))
                for _ in range(size // len(part)): t.sendall(part)
                n += Reply(t).code != code
            except (ssl.SSLError, OSError): n += 1
    return n

def refused_upload(out, name, gap, chunk):
    """Seconds until the server closes a connection whose upload it refused; chunk every gap seconds, or nothing. And the bytes sent."""
    t = dial(); t.sendall(req(C.D, "/old-page", "POST", "Content-Length: 1073741824\r\n"))
    r, t0, sent = Reply(t), time.time(), 0
    t.settimeout(10)
    while r.code == 301 and time.time() - t0 < 60:
        if chunk:
            try: t.sendall(chunk); sent += len(chunk)
            except (ssl.SSLError, OSError): break
            if gap: time.sleep(gap)
        else:
            fd = t.fileno(); t.setblocking(False)
            while time.time() - t0 < 60:
                try: d = os.read(fd, 4096)
                except BlockingIOError: time.sleep(.1); continue
                except OSError: break
                if not d: break
            break
    out[name] = (time.time() - t0, sent)
    t.close()

def uploads():
    # A reply before the content was read reaches the client all the same (O11): what still comes is dropped, for a while.
    for name, target, code in [("a redirect", "/old-page", 301), ("a 413", "/kept.txt", 413)]:
        n = lost(target, code, 6 << 20)
        check("%s for 6 MiB, sent before reading: every client gets it" % name, n == 0, "%d of 8 lost it" % n)
    out = {}
    ts = [threading.Thread(target=refused_upload, args=(out,) + a) for a in [("silent", 0, b""), ("slow", 1, b"x"), ("endless", 0, b"y" * 65536)]]
    [t.start() for t in ts]; time.sleep(1)
    t0 = time.time(); r = ask(C.D, "/kept.txt"); check("another client is served meanwhile", r.code == 200 and time.time() - t0 < 2, r.head)
    [t.join() for t in ts]
    check("a silent client is cut after 5 s", 4 <= out["silent"][0] <= 9, out)
    check("a slow one after 30 s", 28 <= out["slow"][0] <= 36, out)
    # The server counts bytes of the socket, records included: a little less than 64 MiB of content.
    check("an endless one after 64 MiB or 30 s", (63 << 20) <= out["endless"][1] <= (80 << 20) or 28 <= out["endless"][0] <= 36, out)

C.setup()
with Server() as srv:
    cases("case")
    for m in ["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH", "BREW"]:
        extra = "Content-Length: 5\r\n" if m in ("POST", "PUT", "PATCH") else ""
        r = ask(C.D, "/seven", m, extra, b"hello" if extra else b"")
        check("307 for " + m, r.code == 307 and r.get("location", ) == "https://shop.example.org:8444/seven", r.head)
    g, h = ask(C.D, "/old-page"), ask(C.D, "/old-page", "HEAD")
    drop = lambda r: [x for x in r.f if x[0] != "date"]
    check("HEAD: the fields of GET, no content", h.code == 301 and drop(g) == drop(h) and h.rest == b"" and g.body, (g.head, h.head))
    check("one line of text, nothing of the request", b"old-page" not in g.body and g.body.count(b"\n") == 1 and g.body.endswith(b"\n"), g.body)
    r = ask(C.D, "/old-page", "TRACE"); check("TRACE is 405, not redirected", r.code == 405 and r.get("location") is None, r.head)
    r = ask(C.W, "*", "OPTIONS"); check("OPTIONS * is not redirected", r.get("location") is None and r.code in (200, 204, 404, 405), r.head)
    r = ask(C.D, "https://www.example.org/q?x=1"); check("absolute form names the site", r.code == 301 and r.get("location") == "https://example.org/q?x=1", r.head)
    r = ask(C.D, "/old-page", extra="If-None-Match: *\r\nRange: bytes=0-1\r\nIf-Modified-Since: Wed, 01 Jan 2031 00:00:00 GMT\r\n")
    check("conditions and ranges ignored", r.code == 301 and r.get("content-range") is None, r.head)
    with dial() as t:
        t.sendall(b"GET /old-page HTTP/1.0\r\n\r\n"); r = Reply(t)
        check("HTTP/1.0 without Host", r.code == 301 and r.get("location") == "/new-page", r.head)
    # Content: read up to 16384 bytes and the connection lives on; else the redirect closes it, unread.
    for n in [0, 1, 16384]:
        with dial() as t:
            t.sendall(req(C.D, "/old-page", "POST", "Content-Length: %d\r\n" % n, b"b" * n) + req(C.D, "/kept.txt"))
            r = Reply(t); q = Reply(t, rest=r.rest)
            check("content of %d bytes, then the next request" % n, r.code == 301 and r.get("connection") != "close" and q.code == 200 and q.body == b"kept\n", (r.head, q.head))
    with dial() as t:
        t.sendall(req(C.D, "/old-page", "POST", "Transfer-Encoding: chunked\r\n", b"5\r\nhello\r\n0\r\n\r\n") + req(C.D, "/kept.txt"))
        r = Reply(t); q = Reply(t, rest=r.rest)
        check("small chunked content, then the next request", r.code == 301 and q.code == 200, (r.head, q.head))
    for name, extra in [("16385 bytes declared, none sent", "Content-Length: 16385\r\n"), ("1 GiB declared, none sent", "Content-Length: 1073741824\r\n"),
                        ("1 GiB with Expect", "Content-Length: 1073741824\r\nExpect: 100-continue\r\n")]:
        with dial() as t:
            t0 = time.time(); t.sendall(req(C.D, "/old-page", "POST", extra)); r = Reply(t)
            end = r.recv(t)
            check(name + ": the redirect at once, then close", r.code == 301 and r.get("connection") == "close" and end == b"" and time.time() - t0 < 3, (r.head, end))
    with dial() as t:
        t.sendall(req(C.D, "/old-page", "POST", "Transfer-Encoding: chunked\r\n", b"4e20\r\n" + b"c" * 20000)); r = Reply(t)
        check("chunked past 16384 bytes: the redirect, not 411", r.code == 301 and r.get("connection") == "close", r.head)
    # The server_name's site and Host's must agree.
    for sni, host, code in [("www.example.org", "www.example.org", 301), ("a.example.com", "www.example.org", 421), ("www.example.org", "a.example.com", 421)]:
        with dial(sni) as t:
            t.sendall(req(host, "/old-page")); r = Reply(t)
            check("server_name %s, Host %s: %d" % (sni, host, code), r.code == code and (r.get("location") is not None) == (code == 301), r.head)
    with dial() as t:  # pipelined: replies in order, none waits for the next second (REDIRECTS-PLAN.md O12)
        t0 = time.time()
        t.sendall(b"".join(req(C.D, "/blog/%d" % i) + req(C.D, "/kept.txt") for i in range(3)))
        got, rest = [], b""
        for i in range(6): r = Reply(t, rest=rest); rest = r.rest; got.append(r.get("location") or r.body.decode())
        took = time.time() - t0
        check("6 pipelined requests in order", got == [x for i in range(3) for x in ("/news/%d" % i, "kept\n")], got)
        check("and without a pause", took < 1, took)
    uploads()
    check("still running", srv.p.poll() is None)

C.conf(C.shuffled())
with Server(): cases("other order")

def starts(name, text):
    C.conf(text)
    p = subprocess.Popen([BIN], stderr=subprocess.PIPE)
    try: dial().close(); ok = p.poll() is None
    except SystemExit: ok = False
    p.kill(); err = p.stderr.read(); p.wait()
    check("accepted: " + name, ok, err)

def refused(name, text, line, reason):
    C.conf(text)
    p = subprocess.run([BIN], capture_output=True, timeout=20)
    check("refused: " + name, p.returncode == 27 and p.stderr == ("rattle.conf:%d: %s\n" % (line, reason)).encode(), (p.returncode, p.stderr))

R = "root /srv/site\n"
VALUES, FROM, CODE, TO = ("redirect: expected an address, a code and a new address", "redirect: the address is an absolute path without a query, /* only at its end",
                          "redirect: the code is 301, 302, 303, 307 or 308", "redirect: the new address is /path or http(s)://NAME[:PORT][/path], with an optional ?query")
STAR, TWICE = "redirect: /* in the new address needs /* in the old one", "redirect: address given twice in a site"
ASCII, LOOP = "redirect: the new address has a character outside ASCII: percent-encode it", "redirect: more than 10 redirects in a row, a loop"
ROOT = "host: the site has no root, nor a redirect for /*"
for v in ["", " /a", " /a 301", " /a 301 /b /c"]: refused("values" + v, R + "redirect" + v + "\n", 2, VALUES)
for v in ["a", "/a?b", "/a//b", "/a/../b", "/.x", "/a*", "/*/a", "/a/*/b", "*", "/a%2fb", "/a%zz", "/" + "a/" * 33]:
    refused("address " + v[:20], R + "redirect " + v + " 301 /b\n", 2, FROM)
for v in ["300", "304", "305", "200", "3010", "30", "permanent", "0301"]: refused("code " + v, R + "redirect /a " + v + " /b\n", 2, CODE)
for v in ["//evil.example", "/\\evil.example", "b", "ftp://example.org/", "https://", "https:///x", "https://u@example.org/", "https://example.org:0/",
          "https://example.org:65536/", "https://*.example.org/", "https://[::1]/", "https://example.org./", "/b/../c", "/b//c", "/.b", "/b#c", "/b%zz", "/b|c",
          "javascript:alert(1)", "/" + "b" * 2048, "/b?q=[1]"]:
    refused("new address " + v[:30], R + "redirect /a 301 " + v + "\n", 2, TO)
refused("new address outside ASCII", R + "redirect /a 301 /caf\u00e9\n", 2, ASCII)
refused("star only in the new address", R + "redirect /a 301 /b/*\n", 2, STAR)
refused("address twice", R + "redirect /a 301 /b\nindex index.html\nredirect /%61 302 /c\n", 4, TWICE)
refused("address twice, as written and percent-encoded", R + "redirect /caf\u00e9 301 /b\nredirect /caf%C3%A9 302 /c\n", 3, TWICE)
refused("folder twice", R + "redirect /a/* 301 /b\nredirect /a/* 302 /c\n", 3, TWICE)
starts("the same address, exact, with a slash and as a folder", R + "redirect /a 301 /b\nredirect /a/ 301 /c\nredirect /a/* 301 /d\n")
starts("the same address in two sites", R + "redirect /a 301 /b\nhost a.example.com\nroot /srv/a\nredirect /a 301 /b\n")
refused("a loop of two", R + "redirect /b 301 /a\nredirect /a 301 /b\n", 2, LOOP)
refused("a folder into itself", R + "redirect /x/* 301 /x/y/*\n", 2, LOOP)
refused("www to the main name and back", R + "server_port 8443\nhost www.example.org\nredirect /* 301 https://example.org:8443/*\nhost example.org\nredirect /* 301 https://www.example.org:8443/*\n", 4, LOOP)
starts("the same names on another port", R + "server_port 8443\nhost www.example.org\nredirect /* 301 https://example.org/*\nhost example.org\nredirect /* 301 https://www.example.org/*\n")
chain = lambda n: R + "".join("redirect /s%d 301 /s%d\n" % (i, i + 1) for i in range(n))
starts("10 in a row", chain(10))
refused("11 in a row", chain(11), 2, LOOP)
refused("a site without root, one folder redirected", R + "host w.example.org\nredirect /x/* 301 /y\n", 2, ROOT)
refused("the default site without root", "redirect /* 301 https://example.org/*\n", 0, "root is missing")
starts("about 1,000 lines", R + "".join("redirect /old/page-%04d 301 /new/page-%04d\n" % (i, i) for i in range(1000)))
os.remove("/config/rattle.conf")
sys.exit(fail)
