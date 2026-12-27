#!/usr/bin/env python3
"""tlsweb passing HTTP/2 requests to a real PHP-FPM (PHP-PLAN.md P5), and to a stub responder for what PHP cannot do.

  python3 tests/h2_php.py TLSWEB [FPM_IMAGE [H2_IMAGE [PART...]]]

Runs as tests/tlsweb_php.py does, with the same scripts and sites, in the image with curl, nghttp and h2spec. The client
here sends no frame a test did not ask for, but for window updates where a test turns them on (curl and nghttp always
send more, which hides a reply that waits for the client's next frame). Takes about 90 s, for the 60 s limit of PHP.
"""
import hashlib, json, os, random, re, socket, ssl, struct, subprocess, sys, threading, time
from urllib.parse import quote
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tlsweb_php as P
from tlsweb_php import check, cpu, rss, sums, OK

TOOLS = "rattle-h2tools:local"
P.SCRIPTS.update({
    "pause.php": "<?php sleep(12); echo 'after 12 s';",
    "late.php": "<?php sleep((int) $_GET['s']); echo hash('sha256', file_get_contents('php://input'));",
    "ends.php": "<?php register_shutdown_function(function () { file_put_contents('/run/fpm/ended', 'x', FILE_APPEND); }); header('X-A: 1'); while (true) { echo str_repeat('e', 8192); flush(); }",
    # Its byte takes 13 bits in HPACK's code: a block of 16 KiB from PHP becomes more than one frame.
    "wide.php": "<?php header('X-Big: ' . str_repeat('~', 16000)); echo 'b';",
    "heads.php": "<?php for ($i = 0; $i < (int) $_GET['n']; $i++) { header(\"X-H$i: \" . str_repeat(chr(97 + $i % 26), 1000)); } echo 'many fields';",
})
STATIC = """:authority|:method GET|:method POST|:path /|:path /index.html|:scheme http|:scheme https|:status 200|:status 204|:status 206|
:status 304|:status 400|:status 404|:status 500|accept-charset|accept-encoding gzip, deflate|accept-language|accept-ranges|accept|
access-control-allow-origin|age|allow|authorization|cache-control|content-disposition|content-encoding|content-language|content-length|
content-location|content-range|content-type|cookie|date|etag|expect|expires|from|host|if-match|if-modified-since|if-none-match|if-range|
if-unmodified-since|last-modified|link|location|max-forwards|proxy-authenticate|proxy-authorization|range|referer|refresh|retry-after|
server|set-cookie|strict-transport-security|transfer-encoding|user-agent|vary|via|www-authenticate""".replace("\n", "").split("|")
STATIC = [tuple(x.encode() for x in (e.split(" ", 1) + [""])[:2]) for e in STATIC]
assert len(STATIC) == 61


# The code length of each byte and of EOS (RFC 7541, Appendix B), 'A' for 5 bits: the codes follow from them.
HUFF = ("ISXXXXXXXTZXXZXXXXXXXXZXXXXXXXXXBFFHIBDGFFDGDBBBAAABBBBBBBCDKBHFIBCCCCCCCCCCCCCCCCCCCCCCDCDIOIJBKABA"
        "BABBBACCBBBABCBAABCCCCCKGJIXPRPPRRRSRSSSSSTSTTRSTSSSSQRSRSSTRQPRRSSQSRRTQRSSQQRQSRSSPRRRSRRSVVPORSRU"
        "VVVWWVTUOQVWWVWTQQVVXWWWPTPQRQQSRRUUTTVSVWVVWWWWWXWWWWWVZ")
CODES, _c, _p = {}, 0, 0
for _l, _s in sorted((ord(x) - 60, i) for i, x in enumerate(HUFF)):
    _c <<= _l - _p; _p = _l; CODES[_l, _c] = _s; _c += 1


def unhuff(b):
    out, l, v = bytearray(), 0, 0
    for i in range(8 * len(b)):
        l += 1; v = v << 1 | b[i >> 3] >> (7 - (i & 7)) & 1
        if (l, v) in CODES: out.append(CODES[l, v]); l = v = 0
    assert l < 8 and v == (1 << l) - 1, "padding"
    return bytes(out)


def num(b, i, bits):
    n = b[i] & ((1 << bits) - 1); i += 1
    if n == (1 << bits) - 1:
        m = 0
        while True:
            n += (b[i] & 127) << m; m += 7; i += 1
            if not b[i - 1] & 128: break
    return n, i


def enum(n, bits, top):
    if n < (1 << bits) - 1: return bytes([top | n])
    out = [top | (1 << bits) - 1]; n -= (1 << bits) - 1
    while n > 127: out.append(n & 127 | 128); n >>= 7
    return bytes(out + [n])


lit = lambda b: enum(len(b), 7, 0) + b
frame = lambda ty, fl, s, p=b"": len(p).to_bytes(3, "big") + bytes([ty, fl]) + s.to_bytes(4, "big") + p


class Reply:
    def __init__(self):
        self.fields, self.body, self.end, self.rst, self.frames, self.code, self.t = [], bytearray(), False, None, [], 0, 0

    def get(self, n): return next((v for k, v in self.fields if k == n), None)
    def all(self, n): return [v for k, v in self.fields if k == n]
    def over(self): return self.end or self.rst is not None
    def __repr__(self): return f"{self.code} end={self.end} rst={self.rst} {bytes(self.body[:60])!r} {self.fields} {self.frames[:6]}"


class H2:
    """A connection; credit: windows are given back as DATA comes."""
    def __init__(self, window=65535, credit=True, conn=0, rcvbuf=None, wait=90, who="127.0.0.2"):
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE; c.set_alpn_protocols(["h2"])
        for _ in range(200):
            s = socket.socket(); s.settimeout(wait)
            if rcvbuf: s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcvbuf)
            s.bind((who, 0))  # not the server's address: REMOTE_ADDR and SERVER_ADDR differ
            try: s.connect(("127.0.0.1", 8443)); break
            except (ConnectionRefusedError, ConnectionResetError): s.close(); time.sleep(.05)
        self.t = c.wrap_socket(s, server_hostname=None)
        self.credit, self.buf, self.st, self.table, self.next = credit, bytearray(), {}, [], 1
        self.win, self.init, self.sw, self.goaway, self.closed, self.block = 65535, 65535, {}, None, False, None
        self.t.sendall(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n" + frame(4, 0, 0, struct.pack(">HI", 4, window)) + (frame(8, 0, 0, struct.pack(">I", conn)) if conn else b""))
        self.acked = False
        self.run(lambda: self.acked)

    def __enter__(self): return self
    def __exit__(self, *a): self.t.close()

    def pull(self, wait):
        self.t.settimeout(max(.001, wait))
        try: d = self.t.recv(65536)
        except (TimeoutError, socket.timeout, ssl.SSLWantReadError): return False
        except OSError: d = b""
        if not d: self.closed = True; return False
        self.buf += d; i = 0; back = b""
        while len(self.buf) - i >= 9 and len(self.buf) - i >= 9 + (n := int.from_bytes(self.buf[i:i + 3], "big")):
            h = self.buf[i:i + 9]; back += self.take(h[3], h[4], int.from_bytes(h[5:9], "big"), bytes(self.buf[i + 9:i + 9 + n])); i += 9 + n
        del self.buf[:i]
        if back: self.t.settimeout(20); self.t.sendall(back)
        return True

    def take(self, ty, fl, s, p):
        r = self.st.setdefault(s, Reply()) if s else None
        if r and len(r.frames) < 200000: r.frames.append((ty, fl, len(p)))
        if ty == 0:
            r.body += p; r.end |= bool(fl & 1)
            if r.end: r.t = time.time()
            if self.credit and p: return frame(8, 0, 0, struct.pack(">I", len(p))) + (b"" if r.end else frame(8, 0, s, struct.pack(">I", len(p))))
        elif ty in (1, 9):
            self.block = p if ty == 1 else self.block + p
            if ty == 1: self.last = bool(fl & 1)
            if fl & 4:
                r.fields = self.decode(self.block); r.code = int(r.get(b":status") or 0); r.end |= self.last; r.t = time.time()
        elif ty == 3: r.rst = int.from_bytes(p, "big"); r.t = time.time()
        elif ty == 4 and not fl & 1:
            for i in range(0, len(p), 6):
                k, v = struct.unpack(">HI", p[i:i + 6])
                if k == 4:
                    self.init = v
                    for x in self.sw: self.sw[x] += v - 65535
            return frame(4, 1, 0)
        elif ty == 4: self.acked = True
        elif ty == 6 and not fl & 1: return frame(6, 1, 0, p)
        elif ty == 7: self.goaway = struct.unpack(">II", p[:8])
        elif ty == 8:
            n = int.from_bytes(p, "big")
            if s: self.sw[s] = self.sw.get(s, self.init) + n
            else: self.win += n
        return b""

    def decode(self, b):
        out, i = [], 0
        at = lambda n: STATIC[n - 1] if n <= 61 else self.table[n - 62]
        def string(i):
            z = b[i] & 128; n, i = num(b, i, 7); return (unhuff(b[i:i + n]) if z else b[i:i + n]), i + n
        while i < len(b):
            x = b[i]
            if x & 128: n, i = num(b, i, 7); out.append(at(n)); continue
            if x & 224 == 32: n, i = num(b, i, 5); continue
            n, i = num(b, i, 6 if x & 64 else 4)
            if n: name = at(n)[0]
            else: name, i = string(i)
            v, i = string(i); out.append((name, v))
            if x & 64: self.table.insert(0, (name, v))
        return out

    def run(self, until, wait=90):
        """Reads until the condition holds; whether it did."""
        end = time.time() + wait
        while not until():
            if self.closed or time.time() > end: return bool(until())
            self.pull(end - time.time())
        return True

    def rest(self, seconds): self.run(lambda: False, seconds)

    def head(self, path, method="GET", host="localhost", extra=(), end=True, length=None):
        """The HEADERS of a new stream, on its own; its number."""
        s = self.next; self.next += 2
        b = b"\x00" + lit(b":method") + lit(method.encode()) + b"\x87\x04" + lit(path.encode()) + b"\x01" + lit(host.encode())
        if length is not None: b += b"\x00" + lit(b"content-length") + lit(str(length).encode())
        for n, v in extra: b += b"\x00" + lit(n.encode()) + lit(v.encode())
        self.st[s] = Reply(); self.sw[s] = self.init
        fs = [b[i:i + 16384] for i in range(0, len(b), 16384)]
        self.t.sendall(b"".join(frame(9 if i else 1, (1 if end and not i else 0) | (4 if i == len(fs) - 1 else 0), s, x) for i, x in enumerate(fs)))
        return s

    def data(self, s, b, end=True, piece=16384, wait=30):
        """The body within the windows the server gives; stops when the stream is over."""
        i = 0; r = self.st[s]
        while i < len(b) and not r.over() and not self.closed:
            n = min(piece, len(b) - i, self.win, self.sw[s])
            if n <= 0:
                if not self.run(lambda: r.over() or min(self.win, self.sw[s]) > 0, wait): return i
                continue
            self.t.settimeout(60); self.t.sendall(frame(0, 1 if end and i + n == len(b) else 0, s, b[i:i + n]))
            i += n; self.win -= n; self.sw[s] -= n
        if not b and end: self.t.sendall(frame(0, 1, s))
        return i

    def reset(self, s, code=8): self.t.sendall(frame(3, 0, s, struct.pack(">I", code)))
    def give(self, s, n): self.t.sendall(frame(8, 0, s, struct.pack(">I", n)))

    def ask(self, path, method="GET", body=None, **k):
        if body is None: s = self.head(path, method, **k)
        else: s = self.head(path, method, end=False, length=len(body), **k); self.data(s, body)
        r = self.st[s]; self.run(r.over)
        return r


def ask(path, method="GET", **k):
    with H2() as t: return t.ask(path, method, **k)


text = lambda path, **k: bytes(ask(path, **k).body)
stub = lambda n, **k: ask(f"/{n}.php", host="stub.example.com", **k)
whole = lambda r: r.end and r.rst is None


def dispatch(web):
    # ---- redirects in front of a PHP site (REDIRECTS-PLAN.md R7) ----
    for p, code, to in P.MOVED:
        for body in (None, b"x" * 20000):
            r = ask(p, "POST" if body else "GET", host="moved.example.com", body=body)
            check(f"{p} is redirected ({len(body or b'')} bytes of content)", (r.code, r.get(b"location")) == (code, to) and r.end, r)
    check("PHP-FPM saw no connection for them", P.untouched())
    with H2() as t:
        t.head("/hello.php/x", host="moved.example.com"); t.rest(.3); check("a neighbour goes to PHP-FPM", not P.untouched())
    r = ask("/hello.php")
    check("a script answers", (r.code, bytes(r.body)) == (200, b"hello from php") and whole(r), r)
    check("no field of HTTP/1.1 framing", r.get(b"transfer-encoding") is None and r.get(b"connection") is None, r)
    r = ask("/missing.php"); check("a missing script is 404 from the server", r.code == 404 and b"front" not in r.body, r)
    for p, w in {"/index.php/a/b": b"front:/index.php/a/b:/index.php:/a/b", "/some/pretty/url?q=1": b"front:/some/pretty/url?q=1:/index.php:",
                 "/api/x?y=1": b"api:/api/x?y=1", "/dir/": b"dir index", "/style.css": b"body{}\n", "/files/f.txt": b"a file\n"}.items():
        r = ask(p); check(f"{p} goes where it does over HTTP/1.1", bytes(r.body) == w == P.text(p) and whole(r), r)
    # No source, whatever the name; the same status as over HTTP/1.1.
    for host, paths in {"localhost": ["/wp-config.php.bak", "/x.PHP", "/x.phtml", "/a.inc", "/link.php", "/up/evil.php", "/up/x.jpg/y.php", "/files/s.php",
                                      "/hello.php/", "/hello.php%00", "/%68ello.php", "/dir/../hello.php", "/./hello.php", "//hello.php", "/hello.php?x=1"],
                        "plain.example.com": ["/", "/x.php/"], "none.example.com": ["/hello.php", "/wp-config.php.bak"]}.items():
        for p in paths:
            r, o = ask(p, host=host), P.ask(p, host=host)
            check(f"{host}{p}: no source, and as over HTTP/1.1", b"<?php" not in r.body and b"SOURCE" not in r.body and r.code == o.code and whole(r), (r, o.head))
    r = ask("/dir?a[]=1&b=2"); check("a folder's 301 keeps the query", (r.code, r.get(b"location")) == (301, b"/dir/?a%5B%5D=1&b=2"), r)
    r = ask("/up/x.jpg"); check("a file of a static folder is only sent, never run", bytes(r.body) != b"ran", r)
    r = ask("/style.css", "POST", body=b"x"); check("POST to a file is 405", r.code == 405, r)
    for m in ("OPTIONS", "DELETE", "PUT", "PATCH", "PROPFIND"):
        r = ask("/method.php", m); check(f"{m} reaches PHP", (r.code, bytes(r.body)) == (200, m.encode()), r)
    r = ask("/method.php", "HEAD"); check("HEAD has PHP's fields and no body", r.code == 200 and r.get(b"x-method") == b"HEAD" and not r.body and whole(r), r)
    r = ask("/method.php", "TRACE"); check("TRACE does not reach PHP", r.code != 200 and b"TRACE" not in r.body, r)
    r = ask("/hello.php", host="elsewhere.example.com"); check("a name the server does not know", r.code == P.ask("/hello.php", host="elsewhere.example.com").code, r)
    # ---- params ----
    e = json.loads(text("/env.php/in%20fo?a=1&b=%32", extra=[("proxy", "evil"), ("x-two", "1"), ("x-two", "2"), ("cookie", "k=v"), ("cookie", "l=w"), ("cookie", "m=x"), ("content-type", "text/x")]))
    want = {"SCRIPT_FILENAME": "/srv/www/env.php", "SCRIPT_NAME": "/env.php", "PATH_INFO": "/in fo", "QUERY_STRING": "a=1&b=%32",
            "REQUEST_URI": "/env.php/in%20fo?a=1&b=%32", "DOCUMENT_ROOT": "/srv/www", "SERVER_NAME": "localhost", "SERVER_PORT": "443",
            "SERVER_PROTOCOL": "HTTP/2.0", "REMOTE_ADDR": "127.0.0.2", "SERVER_ADDR": "127.0.0.1", "HTTPS": "on", "REQUEST_METHOD": "GET",
            "GATEWAY_INTERFACE": "CGI/1.1", "HTTP_HOST": "localhost", "HTTP_COOKIE": "k=v; l=w; m=x"}
    for k, v in want.items(): check(f"param {k}", e.get(k) == v, e.get(k))
    check("param REMOTE_PORT", e.get("REMOTE_PORT", "").isdigit() and int(e["REMOTE_PORT"]) > 1023, e.get("REMOTE_PORT"))
    check("no HTTP_PROXY, and no pseudo-field", "HTTP_PROXY" not in e and not [k for k in e if ":" in k or k.startswith("HTTP__")], sorted(e))
    again = json.loads(text(quote(e["SCRIPT_NAME"] + e["PATH_INFO"]) + "?" + e["QUERY_STRING"]))  # RFC 3875 3.3: the Script-URI
    check("the Script-URI gives the same script and path info", all(again.get(k) == e.get(k) for k in ("SCRIPT_NAME", "PATH_INFO", "QUERY_STRING", "SCRIPT_FILENAME")), again)
    # Raw in a query (PHP-PLAN.md O20): PHP gets these as they came, and none of them in a path.
    raw = "a[]=1&b[x]=2|3&c=\\^`{}"
    q = json.loads(text("/env.php/p?" + raw))
    check("raw characters reach PHP unchanged", (q.get("QUERY_STRING"), q.get("REQUEST_URI")) == (raw, "/env.php/p?" + raw), (q.get("QUERY_STRING"), q.get("REQUEST_URI")))
    r = ask("/page/[1]?" + raw); check("raw brackets in a path stay refused", r.code == 400, r)
    check("two fields of one name", e.get("HTTP_X_TWO") in ("1, 2", "1,2"), e.get("HTTP_X_TWO"))
    check("no CONTENT_TYPE without content", e.get("CONTENT_TYPE", "") == "" and "HTTP_CONTENT_TYPE" not in e, e.get("CONTENT_TYPE"))
    e = json.loads(text("/env.php", method="POST", body=b"abc", extra=[("content-type", "text/x")]))
    check("CONTENT_TYPE and CONTENT_LENGTH with content", (e.get("CONTENT_TYPE"), e.get("CONTENT_LENGTH")) == ("text/x", "3"), e)
    p = subprocess.run(["curl", "-sk", "--http2", "-w", "%{http_version} %{http_code}", "https://localhost:8443/hello.php"], capture_output=True, timeout=30)
    check("curl", p.stdout == b"hello from php2 200", p.stdout)


def bodies(web):
    for n in (0, 1, 16383, 16384, 16385, 1 << 20, 8 << 20):
        b = os.urandom(n); r = ask("/sha.php", "POST", body=b)
        check(f"a body of {n} bytes", (r.code, bytes(r.body)) == (200, sums(b)) and whole(r), r)
    b = os.urandom(100 << 20); r = ask("/sha.php", "POST", body=b)
    check("a body of 100 MiB", (r.code, bytes(r.body)) == (200, sums(b)), r)
    check("the server held little of it", rss(web.pid) < 40000, rss(web.pid))
    with H2() as t:
        b = os.urandom(20000); s = t.head("/sha.php", "POST", end=False, length=len(b)); t.data(s, b, piece=97); r = t.st[s]; t.run(r.over)
        check("a body in small frames", bytes(r.body) == sums(b), r)
        s = t.head("/sha.php", "POST", end=False, length=5); t.data(s, b"abc"); r = t.st[s]; t.run(r.over)
        check("a body shorter than its content-length is reset", r.rst == 1, r)
        s = t.head("/sha.php", "POST", end=False, length=2); t.data(s, b"abc"); r = t.st[s]; t.run(r.over)
        check("one longer than its content-length is reset", r.rst == 1, r)
        r = t.ask("/hello.php"); check("the connection goes on", bytes(r.body) == b"hello from php", r)
    r = ask("/count.php", "POST", host="small.example.com", body=b"z" * 10001)
    check("a body over body_max is 413 and PHP sees nothing", r.code == 413 and not os.path.exists("/run/fpm/count"), r)
    with H2() as t:
        s = t.head("/count.php", "POST", end=False, length=100000); t.data(s, b"z" * 50000, end=False); t.rest(.3); t.reset(s); t.rest(.3)
        r = t.ask("/hello.php"); check("a reset mid-body leaves the connection", bytes(r.body) == b"hello from php", r)
    with H2() as t:
        s = t.head("/count.php", "POST", end=False, length=100000); t.data(s, b"z" * 50000, end=False); t.rest(.3)
    time.sleep(.5)
    got = open("/run/fpm/got").read().split() if os.path.exists("/run/fpm/got") else []
    check("a body cut short is never whole at PHP", "100000" not in got, got)
    with H2() as t:
        s = t.head("/noread.php", "POST", end=False, length=4 << 20); n = t.data(s, b"z" * (4 << 20)); r = t.st[s]; t.run(r.over)
        check("a script that answers without reading", r.code == 200 and bytes(r.body) == b"did not read" and r.end, r)
        r = t.ask("/hello.php"); check("the connection goes on after it", bytes(r.body) == b"hello from php", r)
    # ---- no content-length (O13) ----
    with H2() as t:
        def bare(b, piece=16384, path="/sha.php", gap=False, **k):
            s = t.head(path, "POST", end=False, **k); r = t.st[s]
            if gap: t.data(s, b, end=False, piece=piece); t.rest(.3); t.t.sendall(frame(0, 1, s))
            elif b: t.data(s, b, piece=piece)
            else: t.t.sendall(frame(0, 1, s))
            t.run(r.over); return r
        for n in (0, 1, 1000, 16384):
            b = os.urandom(n); r = bare(b)
            check(f"{n} bytes without a length", r.code == 200 and bytes(r.body) in ((sums(b),) if n else (sums(b), sums(b)[:-1] + b"-")) and whole(r), r)
        b = os.urandom(9000); r = bare(b, piece=10); check("the same in frames of 10 bytes", bytes(r.body) == sums(b), r)
        b = os.urandom(16384); r = bare(b, gap=True); check("the end in a frame of its own, later", bytes(r.body) == sums(b), r)
        r = bare(b"z" * 16385); check("16385 bytes without a length are 411", r.code == 411, r)
        r = bare(b"z" * 60000); check("60000 without a length too", r.code == 411, r)
        r = bare(b"z" * 10000, host="small.example.com"); check("body_max bytes without a length", r.code == 200, r)
        r = bare(b"abc", path="/style.css"); check("no length, to a file: 405", r.code == 405, r)
        s = t.head("/sha.php", "POST", end=False); t.data(s, b"abc", end=False); t.rest(.5); r = t.st[s]
        check("nothing before its end", not r.frames and not r.over(), r)
        q = t.ask("/hello.php"); check("other streams go on meanwhile", bytes(q.body) == b"hello from php", q)
        t.t.sendall(frame(0, 1, s, b"def")); t.run(r.over); check("then all of it", bytes(r.body) == sums(b"abcdef"), r)
        s = [t.head("/sha.php", "POST", end=False) for _ in range(20)]
        for x in s: t.data(x, b"%d" % x, end=False)
        q = t.ask("/hello.php"); check("twenty bodies that wait take no place at PHP", bytes(q.body) == b"hello from php", q)
        for x in s[::2]: t.reset(x)
        for x in s[1::2]: t.t.sendall(frame(0, 1, x))
        t.run(lambda: all(t.st[x].over() for x in s[1::2]))
        check("twenty at once, half of them reset", all(bytes(t.st[x].body) == sums(b"%d" % x) for x in s[1::2]), [t.st[x] for x in s[1::2]])
        for f in ("count", "got"):
            if os.path.exists("/run/fpm/" + f): os.unlink("/run/fpm/" + f)
        r = bare(b"z" * 10001, host="small.example.com", path="/count.php")
        check("over body_max without a length is 413", r.code == 413 and not os.path.exists("/run/fpm/count"), r)
        s = t.head("/count.php", "POST", end=False); t.data(s, b"z" * 77, end=False); t.reset(s); t.rest(.3)
        s = t.head("/count.php", "POST", end=False); t.data(s, b"z" * 78, end=False); t.rest(.3)
    time.sleep(.5); check("a body cut short without a length never reaches PHP", not os.path.exists("/run/fpm/count"), "ran")
    # Two uploads at once, and a file meanwhile.
    with H2() as t:
        b = [os.urandom(200000), os.urandom(200000)]; s = [t.head("/sha.php", "POST", end=False, length=200000) for _ in b]
        for i in range(0, 200000, 10000):
            for j in (0, 1): t.data(s[j], b[j][i:i + 10000], end=i == 190000)
            if i == 100000: r = t.ask("/style.css"); check("a file between two uploads", bytes(r.body) == b"body{}\n", r)
        t.run(lambda: all(t.st[x].over() for x in s))
        check("two bodies on one connection, interleaved", [bytes(t.st[x].body) for x in s] == [sums(x) for x in b], [t.st[x] for x in s])
    r = ask("/slowread.php", "POST", body=b"z" * (32 << 20))
    check("PHP reading slowly gets it all", bytes(r.body) == str(32 << 20).encode(), r)


def replies(web):
    r = ask("/drip.php"); check("300 flushes", bytes(r.body) == b"".join(b"%d," % i for i in range(300)) and whole(r), r)
    r = ask("/status.php"); check("PHP's status", (r.code, r.get(b"x-test"), bytes(r.body)) == (404, b"one", b"not here"), r)
    r = ask("/redirect.php"); check("Location gives 302", (r.code, r.get(b"location")) == (302, b"https://rattle-web.example.com/new"), r)
    r = ask("/local.php"); check("a local Location", (r.code, r.get(b"location")) == (302, b"/elsewhere"), r)
    r = ask("/fields.php")
    check("three Set-Cookie", len(r.all(b"set-cookie")) == 3, r)
    bad = [n for n in (b"te", b"trailer", b"upgrade", b"keep-alive", b"proxy-connection", b"connection", b"transfer-encoding") if r.get(n) is not None]
    check("fields PHP may not set", not bad and r.get(b"x-keep") == b"yes" and b"2001" not in (r.get(b"date") or b"") and r.all(b"server") != [b"php"]
          and r.all(b"strict-transport-security") != [b"max-age=1"], r)
    check("names in lower case", all(n == n.lower() for n, _ in r.fields), r)
    r = ask("/clen.php"); check("PHP's exact Content-Length", (r.code, r.get(b"content-length"), bytes(r.body)) == (200, b"5", b"hello") and whole(r), r)
    r = ask("/clen_short.php"); check("a body shorter than its Content-Length is reset", r.rst == 2 and not r.end, r)
    r = ask("/clen_long.php"); check("a body longer than its Content-Length from the start is 502", r.code == 502, r)
    r = ask("/clen_late.php"); check("one that grows longer later: none sent past it", r.code == 200 and bytes(r.body) in (b"abc", b"") and r.rst == 2, r)
    r = ask("/clen_two.php"); check("two Content-Length values are 502", r.code == 502, r)
    r = ask("/head16k.php?n=15000"); check("a field of 15000 bytes", r.code == 200 and len(r.get(b"x-big") or b"") == 15000 and bytes(r.body) == b"b", r.code)
    r = ask("/head16k.php?n=16400"); check("a header block over 16 KiB is 502", r.code == 502, r.code)
    r = ask("/wide.php")
    check("a block longer than a frame: HEADERS, then CONTINUATION", r.code == 200 and r.get(b"x-big") == b"~" * 16000 and [f[0] for f in r.frames[:2]] == [1, 9]
          and r.frames[0][1] & 4 == 0 and r.frames[0][2] == 16384 and r.frames[1][1] & 4 == 4 and bytes(r.body) == b"b" and whole(r), (r.code, r.frames))
    r = ask("/heads.php?n=15"); check("fifteen fields of 1000 bytes", r.code == 200 and all(r.get(b"x-h%d" % i) == bytes([97 + i]) * 1000 for i in range(15)), r.code)
    for n in (204, 304):
        r = ask(f"/n{n}.php"); check(f"{n} has no body", r.code == n and not r.body and whole(r), r)
    # ---- failures ----
    r = ask("/hello.php", host="none.example.com"); check("no socket is 502", r.code == 502 and whole(r), r)
    r = ask("/hello.php", host="dead.example.com"); check("a socket nobody listens on is 502", r.code == 502, r)
    r = ask("/style.css", host="none.example.com"); check("files are served without PHP", bytes(r.body) == b"body{}\n", r)
    with H2() as t:
        r = t.ask("/sleep.php", host="one.example.com"); check("PHP killed before any output is 502", r.code == 502, r)
        r = t.ask("/cut.php", host="one.example.com"); check("PHP killed after some output: RST_STREAM INTERNAL_ERROR", r.code == 200 and r.rst == 2 and not r.end, r)
        r = t.ask("/kill.php"); check("PHP that dies is 502", r.code == 502, r)
        r = t.ask("/hello.php"); check("the connection outlives all three", bytes(r.body) == b"hello from php", r)
    # ---- the stub ----
    r = stub("good"); check("stub: a good reply", (r.code, bytes(r.body)) == (200, b"stub"), r)
    r = stub("bytes"); check("stub: byte by byte", (r.code, bytes(r.body)) == (200, b"in pieces"), r)
    for n in ("badver", "barecr", "s100", "s103", "nohead", "eof"):
        r = stub(n); check(f"stub: {n} is 502", r.code == 502, r)
    r = stub("otherid"); check("stub: another request's record is not the reply", bytes(r.body) != b"x", r)
    r = stub("max"); check("stub: records of 65535 bytes", len(r.body) == 2 * 65535 - len(OK) and whole(r), r)
    r = stub("stderr"); check("stub: STDERR under 64 KiB is dropped", bytes(r.body) == b"after stderr" and whole(r), r)
    r = stub("stderr2"); check("stub: STDERR over 64 KiB cuts the reply", r.rst == 2 or r.code == 502, r)
    r = stub("overload"); check("stub: OVERLOADED is 503", r.code == 503, r)
    r = stub("latecut"); check("stub: an end without END_REQUEST is a reset, never an end", r.rst == 2 and not r.end, r)


def streams(web):
    big = b"".join(bytes([97 + i % 26]) * 1048576 for i in range(32))
    fds = lambda: len(os.listdir(f"/proc/{web.pid}/fd"))
    with H2() as t:
        s = [t.head(p) for p in ("/hello.php", "/style.css", "/drip.php", "/missing.php", "/dir/")]; t.run(lambda: all(t.st[x].over() for x in s))
        check("five streams at once", [t.st[x].code for x in s] == [200, 200, 200, 404, 200] and bytes(t.st[s[4]].body) == b"dir index", [t.st[x] for x in s])
    # Five that take 400 ms each: four at a time, so the fifth waits (D28).
    with H2() as t:
        t0 = time.time(); s = [t.head("/half.php") for _ in range(5)]; t.run(lambda: all(t.st[x].over() for x in s))
        w = sorted(t.st[x].t - t0 for x in s)
        check("five PHP streams on one connection: all answered", [bytes(t.st[x].body) for x in s] == [b"one at a time"] * 5, [t.st[x] for x in s])
        check("the fifth waited for a place", w[3] < .75 and w[4] >= .78, w)
    # Small windows: only what they allow, then the rest.
    with H2(window=5, credit=False) as t:
        s = t.head("/hello.php"); r = t.st[s]; t.rest(.5)
        check("a 5-byte window: 5 bytes first", bytes(r.body) == b"hello" and not r.end, r)
        t.give(s, 100); t.run(r.over, 5); check("then the rest, and the end", bytes(r.body) == b"hello from php" and r.end, r)
    with H2(window=0, credit=False) as t:
        s = t.head("/n204.php"); r = t.st[s]; t.run(r.over, 5); check("a reply with no body needs no window", r.code == 204 and r.end, r)
        s = t.head("/method.php", "HEAD"); r = t.st[s]; t.run(r.over, 5); check("nor does HEAD", r.code == 200 and r.end, r)
    p = subprocess.run(["nghttp", "-w", "10", "-W", "12", "https://localhost:8443/big.php"], capture_output=True, timeout=120)
    check("32 MiB of PHP through 1 KiB windows (nghttp)", p.returncode == 0 and hashlib.sha256(p.stdout).digest() == hashlib.sha256(big).digest(), (p.returncode, len(p.stdout), p.stderr[-200:]))
    r = ask("/big.php"); check("32 MiB of PHP", bytes(r.body) == big and whole(r), (r.code, len(r.body), r.rst))
    # One stream whose window is shut does not hold up another.
    with H2(credit=False, conn=1 << 24) as t:
        a = t.head("/big.php"); t.rest(.5); n = len(t.st[a].body)
        t0 = time.time(); r = t.ask("/hello.php"); w = time.time() - t0
        check("a shut stream does not hold up PHP on another", n == 65535 and bytes(r.body) == b"hello from php" and w < 1, (n, r, w))
        r = t.ask("/style.css"); check("nor a file", bytes(r.body) == b"body{}\n", r)
        check("nothing past the window meanwhile", len(t.st[a].body) == 65535, len(t.st[a].body))
        held = rss(web.pid); check("the server holds little of it", held < 40000, held)
        t.reset(a); t.rest(.3); r = t.ask("/hello.php"); check("a reset after the head", bytes(r.body) == b"hello from php" and len(t.st[a].body) == 65535, r)
    # Resets: PHP's connection is closed with the stream.
    base = fds()
    with H2() as t:
        s = [t.head("/hang.php", host="stub.example.com") for _ in range(4)]; t.rest(.4); up = fds()
        for x in s: t.reset(x)
        t.rest(.4); check("a reset before the head closes PHP's connection", up >= base + 4 and fds() <= base + 1, (base, up, fds()))
        r = t.ask("/hello.php"); check("the places are free again", bytes(r.body) == b"hello from php", r)
        for _ in range(200): t.reset(t.head("/hello.php"))
        r = t.ask("/hello.php"); check("200 streams reset at once", bytes(r.body) == b"hello from php" and not t.goaway, (r, t.goaway))
    time.sleep(.4); check("no connection to PHP is left", fds() <= base, (base, fds()))
    with H2() as t:
        for _ in range(4): t.head("/hang.php", host="stub.example.com")
        t.rest(.4); up = fds()
    time.sleep(.5); check("a client that goes away: PHP's connections are closed", up >= base + 4 and fds() <= base, (base, up, fds()))
    with H2(credit=False) as t:
        s = t.head("/ends.php"); t.rest(.5); t.reset(s); t.rest(1)
        check("a script whose client reset is ended", os.path.exists("/run/fpm/ended"), "")
    # A client that stops reading with 32 MiB to come: its connection ends, its PHP too, and others go on.
    t = H2(window=(1 << 31) - 1, conn=(1 << 30), rcvbuf=4096); t.head("/big.php"); time.sleep(1)
    t0 = time.time(); r = ask("/hello.php"); check("a client that does not read holds up nobody", bytes(r.body) == b"hello from php" and time.time() - t0 < 1, r)
    held = rss(web.pid); check("nor is its reply held in memory", held < 40000, held)
    end = time.time() + 40
    while fds() > base and time.time() < end: time.sleep(.5)
    check("its connection and PHP's are closed in time", fds() <= base, (base, fds())); t.t.close()
    # A busy PHP stream and other requests on the same connection and on others.
    with H2() as t, H2() as u:
        a = t.head("/big.php"); lat = []
        while not t.st[a].over() and len(lat) < 40:
            t0 = time.time(); r = u.ask("/hello.php"); lat.append(time.time() - t0); t.rest(.01)
        lat.sort(); check("a busy PHP stream does not hold up other connections", lat and lat[len(lat) // 2] < .25, lat[-3:])
        t0 = time.time(); r = t.ask("/style.css"); check("nor a file on its own", bytes(r.body) == b"body{}\n", r)
    # Connections to PHP opened, reset, closed and their descriptors used again at once: every reply is its own.
    bad, done, end = [], [0], time.time() + 6

    def churn(k):
        rnd = random.Random(k); n = 0
        while time.time() < end:
            with H2() as t:
                for _ in range(rnd.randint(1, 4)):
                    s = {}
                    for _ in range(4):
                        n += 1; u = f"/none/{k}/{n}"; kind = rnd.randint(0, 3)
                        if kind == 0: t.reset(t.head("/hang.php", host="stub.example.com"))
                        elif kind == 1: t.reset(t.head(u))
                        else: s[t.head(u)] = u
                    t.run(lambda: all(t.st[x].over() for x in s), 20)
                    for x, u in s.items():
                        done[0] += 1
                        if bytes(t.st[x].body) != f"front:{u}:/index.php:".encode() or not whole(t.st[x]): bad.append((u, t.st[x]))
                if rnd.randint(0, 1): t.head("/hang.php", host="stub.example.com")
    ts = [threading.Thread(target=churn, args=(k,)) for k in range(6)]
    for t in ts: t.start()
    for t in ts: t.join()
    check("streams and connections that come and go: every reply is its own", done[0] > 100 and not bad, (done, bad[:2]))
    time.sleep(.5); check("none of their connections is left", fds() <= base, (base, fds()))
    # The CPU many small records cost, against that of small files (D29; why not large records: tlsweb_php.py).
    def cost(n, size):
        best = 1e9
        for _ in range(3):
            c = cpu(web.pid); r = stub(n); best = min(best, cpu(web.pid) - c)
            if len(r.body) != size or not whole(r): return 1e9
        return best

    def files(n=1000):
        best = 1e9
        for _ in range(3):
            with H2() as t:
                c = cpu(web.pid)
                for _ in range(n): r = t.ask("/style.css")
                best = min(best, cpu(web.pid) - c)
            if bytes(r.body) != b"body{}\n": return 0
        return best
    y = files()
    for name, limit, a in (("100000 body bytes, one to a record", 20, ("tiny", 100000)), ("30000 one-byte STDERR records", 1, ("tinyerr", 12))):
        x = cost(*a)
        check(f"CPU of {name}: at most {limit} times that of 1000 small files", 0 < x <= limit * y, f"{x:.1f} ms against {y:.1f} ms")
        print(f"     {x:.1f} ms against {y:.1f} ms", flush=True)


def places(web):
    # The 64 places at PHP over both protocols (D28), and the 60 s limit of a silent PHP over HTTP/2 (D27).
    out = []

    def four():
        with H2() as t:
            t0 = time.time(); s = [t.head("/hang.php", host="stub.example.com") for _ in range(4)]; t.run(lambda: all(t.st[x].over() for x in s))
            out.extend((t.st[x].code, t.st[x].t - t0) for x in s); r = t.ask("/hello.php"); out.append((r.code, 60 if bytes(r.body) == b"hello from php" else 0))

    ts = [threading.Thread(target=four) for _ in range(16)]
    for t in ts: t.start()
    time.sleep(2)
    with H2() as t:
        t0 = time.time(); s = [t.head("/hello.php") for _ in range(3)]; t.run(lambda: all(t.st[x].over() for x in s), 20)
        w = [t.st[x].t - t0 for x in s]
        check("no place at PHP: 503 after 5 s", [t.st[x].code for x in s] == [503] * 3 and all(4 <= x <= 9 for x in w), (w, [t.st[x] for x in s]))
        t0 = time.time(); r = t.ask("/style.css"); check("files go on meanwhile", bytes(r.body) == b"body{}\n" and time.time() - t0 < 1, r)
    t0 = time.time(); r = P.ask("/hello.php"); w = time.time() - t0
    check("the places are shared with HTTP/1.1", r.code == 503 and 4 <= w <= 9, (r.code, w))
    for t in ts: t.join()
    late = [w for c, w in out if c == 504]
    check("a silent PHP is 504 after 60 s, its idle connection kept until then", len(late) == 64 and all(58 <= w <= 70 for w in late), sorted(out)[:3] + sorted(out)[-3:])
    check("the connections go on after it", sum(c == 200 for c, _ in out) == 16, sorted(out)[:3])
    with H2() as t:
        r = t.ask("/pause.php"); check("a script silent for 12 s, with no frame from the client", bytes(r.body) == b"after 12 s", (r, t.goaway))
        t0 = time.time(); t.run(lambda: t.closed, 30); w = time.time() - t0
        check("then the idle rule holds again", t.goaway is not None and t.goaway[1] == 0 and 7 <= w <= 15, (w, t.goaway))


def stalled(web):
    """A body without a length that never ends: the server lets go of it, and does not spin meanwhile."""
    with H2(wait=90) as t:
        s = t.head("/sha.php", "POST", end=False); t.data(s, b"abc", end=False); r = t.st[s]
        a = cpu(web.pid); t0 = time.time(); t.run(lambda: r.over() or t.closed, 60); d = time.time() - t0
        check("a body without a length that never ends is let go of", (r.over() or t.closed) and d < 45, (d, r))
        check("no CPU while it waits", cpu(web.pid) - a < 300, cpu(web.pid) - a)


def slow(web):
    """O14: the time an upload has does not run while PHP is the one that takes nothing, and runs when the client is.
    This pool reads no content before the script: FPM takes about 280 KB, which would give the client 47 s, no more."""
    got = {}; b = os.urandom(1 << 20)

    def case(name, path, send):
        with H2() as t:
            t0 = time.time(); s = t.head(path, "POST", host="lazy.example.com", end=False, length=len(b)); r = t.st[s]; send(t, s, r)
            t.run(lambda: r.over() or t.closed, 95); got[name] = (time.time() - t0, r)

    def trickle(first):
        def send(t, s, r):
            t.data(s, b[:first], end=False, wait=60); end = time.time() + 95
            while not r.over() and not t.closed and time.time() < end: t.data(s, b"z", end=False); t.run(r.over, 1)
        return send

    whole_ = lambda t, s, r: t.data(s, b, wait=60)
    a = cpu(web.pid)
    ts = [threading.Thread(target=case, args=x) for x in (
        ("late", "/late.php?s=52", whole_), ("never", "/late.php?s=90", whole_),
        ("stops", "/sha.php", lambda t, s, r: t.data(s, b[:200000], end=False)),
        ("trickles", "/sha.php", trickle(1000)), ("both", "/late.php?s=20", trickle(500000)))]
    for t in ts: t.start()
    for t in ts: t.join()
    w, r = got["late"]; check("1 MiB for a script that reads nothing for 52 s", r.code == 200 and bytes(r.body) == hashlib.sha256(b).hexdigest().encode() and whole(r) and w >= 52, (w, r))
    w, r = got["never"]; check("a script that reads nothing for 60 s is 504", r.code == 504 and 58 <= w <= 72, (w, r))
    w, r = got["stops"]; check("a client that stops sending is cut off after 10 s", r.rst is not None and not r.code and 9 <= w <= 16, (w, r))
    w, r = got["trickles"]; check("one that sends a byte a second after 30 s", r.rst == 8 and 29 <= w <= 38, (w, r))
    # 30 s, a second for each 16 KiB of the 500000 bytes, and the 20 s of PHP.
    w, r = got["both"]; check("PHP's time is given back once, no more", r.rst == 8 and 75 <= w <= 90, (w, r))
    check("little CPU while they wait", cpu(web.pid) - a < 1000, cpu(web.pid) - a)


def spec(web):
    for args, name in ((["-P", "/style.css"], "a file of a PHP site"), (["-P", "/hello.php"], "a script")):
        p = subprocess.run(["h2spec", "-t", "-k", "-h", "127.0.0.1", "-p", "8443", "-o", "3", *args], capture_output=True, timeout=300, env=dict(os.environ, GODEBUG="tls13=1"))
        o = p.stdout.decode(); m = re.search(r"([0-9]+) tests, ([0-9]+) passed, ([0-9]+) skipped, ([0-9]+) failed", o)
        check(f"h2spec with {name}", m is not None and m.group(1) == m.group(2) == "146", o[-1500:] if not m else m.group(0) + o[o.find("Failures"):][:1500])
        if m: print(m.group(0), flush=True)


def zipped(web):
    """COMPRESSION-PLAN.md phase 4."""
    Z = P.Z
    def get(path, extra, method, host):
        r = ask(path, method, host=host, extra=[(n.lower(), v) for n, v in extra])
        r.whole, r.body = whole(r), bytes(r.body); return r
    Z.run(check, get)
    ae = [("accept-encoding", "gzip")]
    for w in (1, 29, 100, 16384):
        with H2(window=w) as t:
            r = t.ask(Z.path(3000), host="zip.example.com", extra=ae); check(f"a window of {w}", whole(r) and Z.unzip(bytes(r.body)) == Z.page(3000), r)
            check(f"never more than {w} at once", all(n <= w for ty, _, n in r.frames if ty == 0), r.frames[:9])
    with H2() as t:
        ns = [(0, 100), (200000, 5000), (70000, 0), (3000, 1), (5, 0), (1000000, 0), (40000, 333)]
        ss = [t.head(Z.path(n, f=f), host="zip.example.com", extra=ae) for n, f in ns]
        t.run(lambda: all(t.st[s].over() for s in ss))
        check("seven at once on one connection", all(whole(t.st[s]) and Z.unzip(bytes(t.st[s].body)) == Z.page(n) for s, (n, f) in zip(ss, ns)), [t.st[s] for s in ss])
    with H2() as t:
        s = t.head(Z.path(5000000, r=True), host="zip.example.com", extra=ae); r = t.st[s]; t.run(lambda: len(r.body) > 50000); t.reset(s)
        q = t.ask(Z.path(3000), host="zip.example.com", extra=ae); check("after a reset the next one is whole", whole(q) and Z.unzip(bytes(q.body)) == Z.page(3000), q)


PARTS = {"zipped": zipped, "dispatch": dispatch, "bodies": bodies, "replies": replies, "streams": streams, "places": places, "stalled": stalled, "slow": slow, "spec": spec}


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a: raise SystemExit(__doc__)
    if a[0] == "files": P.files(); raise SystemExit
    if a[0] == "client":
        P.client(a[1], a[2], PARTS); print(f"{P.checks[0]} passed, {P.checks[1]} failed ({a[2]})"); raise SystemExit(1 if P.checks[1] else 0)
    raise SystemExit(P.driver((a + [""])[:2] + [a[2] if len(a) > 2 and a[2] else TOOLS] + a[3:], PARTS, "h2_php.py"))
