"""tlsweb's compressed files over HTTP/1.1 (COMPRESSION-PLAN.md phase 3): what each reply says and that it unpacks to the file, which requests get one, conditions, ranges, HEAD, HTTP/1.0,
files that change on the way, sites with and without the line. tests/h2_gzip.py has the HTTP/2 side; both share tests/gzip_cases.py.

Writes /config/rattle.conf and a folder under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_gzip.py /t/out/tlsweb
"""
import email.utils, os, socket, ssl, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gzip_cases as C

BIN = sys.argv[1]
fail = 0
def check(name, ok, info=b""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:400], flush=True)
    fail |= not ok

ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
ctx.set_alpn_protocols(["http/1.1"])

def dial(rcvbuf=None):
    for _ in range(200):
        s = socket.socket(); s.settimeout(20)
        if rcvbuf: s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcvbuf)
        try: s.connect(("127.0.0.1", 8443)); return ctx.wrap_socket(s)
        except ConnectionRefusedError: s.close(); time.sleep(.05)
    raise SystemExit("FAIL server did not listen")

class Reply:
    """One reply; chunks: their lengths, whole: it came to its end."""
    def __init__(self, t, method="GET", rest=b""):
        b, self.t = bytearray(rest), t
        while b"\r\n\r\n" not in b and self.more(b): pass
        head, _, b = bytes(b).partition(b"\r\n\r\n"); b = bytearray(b)
        self.head, self.code = head, int(head[9:12] or 0)
        self.f = [(k.lower().decode(), v.strip().decode("latin-1")) for k, _, v in (l.partition(b":") for l in head.split(b"\r\n")[1:])]
        self.chunks, self.whole = [], True
        if self.get("transfer-encoding") and method != "HEAD":
            out, i = bytearray(), 0
            while True:
                while (j := b.find(b"\r\n", i)) < 0:
                    if not self.more(b): self.whole = False; break
                if not self.whole: break
                n = int(bytes(b[i:j]), 16)
                while len(b) < j + 4 + n:
                    if not self.more(b): self.whole = False; break
                if not self.whole or b[j + 2 + n:j + 4 + n] != b"\r\n": self.whole = False; break
                out += b[j + 2:j + 2 + n]; i = j + 4 + n
                if not n: break
                self.chunks.append(n)
            self.body, self.rest = bytes(out), bytes(b[i:]); return
        n = 0 if method == "HEAD" or self.code == 304 else int(self.get("content-length") or 0)
        while len(b) < n and self.more(b): pass
        self.whole = len(b) >= n; self.body, self.rest = bytes(b[:n]), bytes(b[n:])
    def more(self, b):
        try: d = self.t.recv(65536)
        except (ssl.SSLError, OSError): d = b""
        b += d; return bool(d)
    def get(self, k): return next((x for n, x in self.f if n == k), None)
    def all(self, k): return [x for n, x in self.f if n == k]
    def but_date(self): return [x for x in self.f if x[0] != "date"], self.body
    def __repr__(self): return "%r %d chunks %r body %d whole %s" % (self.head, len(self.chunks), self.chunks[:4], len(self.body), self.whole)

GZ = [("accept-encoding", "gzip")]
def req(target, method="GET", host=C.ON, extra=(), v="1.1"):
    return ("%s %s HTTP/%s\r\nHost: %s\r\n%s\r\n" % (method, target, v, host, "".join("%s: %s\r\n" % x for x in extra))).encode("latin-1")
def ask(t, target, method="GET", **k):
    t.sendall(req(target, method, **k)); return Reply(t, method)

def packed(r, b):
    return (r.code == 200 and r.whole and r.all("content-encoding") == ["gzip"] and r.all("transfer-encoding") == ["chunked"] and r.get("content-length") is None and r.get("accept-ranges") is None
            and r.all("vary") == ["Accept-Encoding"] and r.get("etag").startswith('W/"') and C.unzip(r.body) == b and all(n <= 16384 + 28 for n in r.chunks) and not r.rest)
def plain(r, b, vary):
    return (r.code == 200 and r.whole and r.body == b and r.get("content-encoding") is None and r.get("transfer-encoding") is None and r.get("content-length") == str(len(b))
            and r.get("accept-ranges") == "bytes" and r.all("vary") == (["Accept-Encoding"] if vary else []) and r.get("etag").startswith('"') and not r.rest)

C.setup()
srv = subprocess.Popen([BIN])
try:
    # ---- Every file, one after the other on one connection ----
    with dial() as t:
        for n, b in sorted(C.FILES.items()):
            r = ask(t, "/" + n, extra=GZ); ext = n.rsplit(".", 1)[1]
            z = len(b) >= 512 and dict(C.TYPES).get(ext, 0); check("%s, %d bytes: %s" % (n, len(b), "gzip" if z else "as it is"), (packed if z else lambda r, b: plain(r, b, False))(r, b), r)
        r = ask(t, "/", extra=GZ); check("the page of a folder", packed(r, C.FILES["index.html"]), r)
        r = ask(t, "/zeros.css", extra=GZ); check("zeros shrink", len(r.body) < 5000, r)
        r = ask(t, "/random.js", extra=GZ); check("random bytes grow by little", len(r.body) < 100000 + 200, r)
        for h in (C.L1, C.L9): r = ask(t, "/big.json", host=h, extra=GZ); check("14 MB on " + h, packed(r, C.FILES["big.json"]), r)
        a, b = ask(t, "/page.html", host=C.L1, extra=GZ), ask(t, "/page.html", host=C.L9, extra=GZ); check("level 9 is smaller than level 1", len(b.body) < len(a.body), (a, b))
        check("a header line goes with it", b.get("x-site") == "nine" and a.get("x-site") is None, b)

    # ---- Who gets it ----
    with dial() as t:
        for vs, g in C.ACCEPT:
            r = ask(t, "/page.html", extra=[("Accept-Encoding", v) for v in vs]); check("Accept-Encoding %r: %s" % (vs, "gzip" if g else "as it is"), packed(r, C.FILES["page.html"]) if g else plain(r, C.FILES["page.html"], True), r)
        r = ask(t, "/page.html", host=C.OFF, extra=GZ); check("a site without the line", plain(r, C.FILES["page.html"], False), r)
        r = ask(t, "/none.html", extra=GZ); check("404 as it is", r.code == 404 and r.get("content-encoding") is None and r.get("vary") is None and r.get("content-length") == str(len(r.body)), r)
        r = ask(t, "/page.html", "OPTIONS", extra=GZ); check("OPTIONS as it is", r.code == 204 and r.get("content-encoding") is None, r)
        r = ask(t, "/page.html", "POST", extra=GZ + [("content-length", "0")]); check("405 as it is", r.code == 405 and r.get("content-encoding") is None, r)

    # ---- HEAD says what GET would ----
    fields = lambda r: [x for x in r.f if x[0] != "date"]
    with dial() as t:
        for n in ("page.html", "big.json", "s511.txt", "s512.txt", "t.png"):
            for e in (GZ, []):
                h, g = ask(t, "/" + n, "HEAD", extra=e), ask(t, "/" + n, extra=e); check("HEAD %s%s" % (n, " gzip" if e else ""), fields(h) == fields(g) and not h.body and not h.rest, (h, g))

    # ---- HTTP/1.0 knows no chunks ----
    with dial() as t:
        r = ask(t, "/page.html", extra=GZ, v="1.0"); check("HTTP/1.0: as it is, with Vary", r.code == 200 and r.body == C.FILES["page.html"] and r.get("content-encoding") is None and r.get("transfer-encoding") is None and r.get("vary") == "Accept-Encoding", r)

    # ---- Conditions and ranges with both tags ----
    with dial() as t:
        a, b = ask(t, "/page.html"), ask(t, "/page.html", extra=GZ); S, W = a.get("etag"), b.get("etag"); page = C.FILES["page.html"]
        check("the tags differ only by W/", W == "W/" + S, (a, b))
        when = email.utils.parsedate_to_datetime(a.get("last-modified")).timestamp(); d = lambda x: email.utils.formatdate(x, usegmt=True)
        for name, code, fs in C.conditions(S, W, d(when), d(when - 100)):
            r = ask(t, "/page.html", extra=fs); ok = r.code == code and r.whole and not r.rest
            if code == 200: ok = ok and (packed(r, page) if not any(k == "range" for k, _ in fs) else plain(r, page, True))
            if code == 206: ok = ok and r.body == page[10:20] and r.get("content-encoding") is None and r.get("vary") == "Accept-Encoding" and r.get("etag") == S
            if code == 304: ok = ok and not r.body and r.get("vary") == "Accept-Encoding" and r.get("etag") in (S, W) and r.get("content-encoding") is None and r.get("transfer-encoding") is None
            if code in (412, 416): ok = ok and r.get("content-encoding") is None and r.get("transfer-encoding") is None
            check("%s: %d" % (name, code), ok, r)

    # ---- Several requests at once on one connection ----
    with dial() as t:
        names = ["page.html", "s16384.txt", "s0.txt", "zeros.css", "s16385.txt", "t.png", "random.js", "s512.txt"] * 3; rest = b""; ok = True
        t.sendall(b"".join(req("/" + n, extra=GZ if i % 4 else []) for i, n in enumerate(names)))
        for i, n in enumerate(names):
            r = Reply(t, rest=rest); rest = r.rest; r.rest = b""; b = C.FILES[n]; z = i % 4 and len(b) >= 512 and n != "t.png"
            ok = ok and (packed(r, b) if z else r.code == 200 and r.body == b)
        check("24 requests sent together", ok and not rest, r)

    # ---- A file that is not the same at its end ----
    big = C.FILES["big.json"]
    def during(name, change, want):
        with open("/srv/site/live.json", "wb") as f: f.write(big)
        with dial(4096) as t:
            t.sendall(req("/live.json", extra=GZ)); time.sleep(.3); change(); r = Reply(t); check(name, want(r), r)
    def shrink(): os.truncate("/srv/site/live.json", 1 << 20)
    def grow():
        with open("/srv/site/live.json", "ab") as f: f.write(b"more")
    def swap():
        with open("/srv/site/new.json", "wb") as f: f.write(b"{}" * 9000000)
        os.replace("/srv/site/new.json", "/srv/site/live.json")
    def cut(r):
        out, short = C.partial(r.body); return r.code == 200 and not r.whole and short and big.startswith(out)
    during("cut to 1 MB on the way: no last chunk, a client knows", shrink, cut)
    during("replaced on the way: no last chunk, a client knows", swap, cut)
    during("longer on the way: no wrong end", grow, lambda r: cut(r) or (r.whole and C.unzip(r.body) == big))
    with dial() as t: r = ask(t, "/page.html", extra=GZ); check("and the server goes on", packed(r, C.FILES["page.html"]), r)
finally:
    srv.kill(); srv.wait()

# ---- The line at start ----
def starts(text):
    C.conf(text); p = subprocess.Popen([BIN], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try: out, _ = p.communicate(timeout=1.5); return p.returncode, out
    except subprocess.TimeoutExpired: p.kill(); return None, p.communicate()[0]
for l in ["on", "off", "1", "5", "9"]: r = starts("root /srv/site\ncompress %s\n" % l); check("compress %s starts" % l, r[0] is None, r)
for l in ["", "0", "10", "yes", "ON", "on on", "-1", "gzip"]:
    r = starts("root /srv/site\ncompress %s\n" % l); check("compress %r is refused" % l, r[0] not in (None, 0) and b"compress" in r[1] and b"2" in r[1], r)
r = starts("root /srv/site\ncompress on\ncompress off\n"); check("given twice is refused", r[0] not in (None, 0) and b"twice" in r[1], r)
sys.exit(fail)
