"""tlsweb's compressed files over HTTP/2 (COMPRESSION-PLAN.md phase 3): the cases of tests/gzip_cases.py, windows of every size from one byte, windows opened bit by bit,
many streams at once, and a file that changes on the way.

Writes /config/rattle.conf and a folder under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-h2tools:local python3 /t/tests/h2_gzip.py /t/out/tlsweb
"""
import email.utils, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gzip_cases as C
from h2_php import H2

BIN = sys.argv[1]
fail = 0
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:400], flush=True)
    fail |= not ok

GZ = [("accept-encoding", "gzip")]
one = lambda r, n: r.all(n)
def packed(r, b):
    return (r.code == 200 and r.end and r.rst is None and one(r, b"content-encoding") == [b"gzip"] and not one(r, b"transfer-encoding") and not one(r, b"content-length") and not one(r, b"accept-ranges")
            and one(r, b"vary") == [b"Accept-Encoding"] and r.get(b"etag").startswith(b'W/"') and C.unzip(r.body) == b)
def plain(r, b, vary):
    return (r.code == 200 and r.end and r.rst is None and bytes(r.body) == b and not one(r, b"content-encoding") and one(r, b"content-length") == [b"%d" % len(b)] and one(r, b"accept-ranges") == [b"bytes"]
            and one(r, b"vary") == ([b"Accept-Encoding"] if vary else []) and r.get(b"etag").startswith(b'"'))
def goes(n): return len(C.FILES[n]) >= 512 and dict(C.TYPES).get(n.rsplit(".", 1)[1], 0)
def right(r, n): return packed(r, C.FILES[n]) if goes(n) else plain(r, C.FILES[n], False)
page = C.FILES["page.html"]

C.setup()
srv = subprocess.Popen([BIN])
try:
    with H2() as t:
        for n in sorted(C.FILES):
            r = t.ask("/" + n, extra=GZ); check("%s, %d bytes: %s" % (n, len(C.FILES[n]), "gzip" if goes(n) else "as it is"), right(r, n), r)
        r = t.ask("/", extra=GZ); check("the page of a folder", packed(r, C.FILES["index.html"]), r)
        for h in (C.L1, C.L9): r = t.ask("/big.json", host=h, extra=GZ); check("14 MB on " + h, packed(r, C.FILES["big.json"]), r)
        for vs, g in C.ACCEPT:
            r = t.ask("/page.html", extra=[("accept-encoding", v) for v in vs]); check("accept-encoding %r: %s" % (vs, "gzip" if g else "as it is"), packed(r, page) if g else plain(r, page, True), r)
        r = t.ask("/page.html", host=C.OFF, extra=GZ); check("a site without the line", plain(r, page, False), r)
        r = t.ask("/none.html", extra=GZ); check("404 as it is", r.code == 404 and not one(r, b"content-encoding") and not one(r, b"vary"), r)
        for n in ("page.html", "big.json", "s511.txt", "s512.txt", "t.png"):
            for e in (GZ, []):
                h, g = t.ask("/" + n, "HEAD", extra=e), t.ask("/" + n, extra=e); f = lambda r: [x for x in r.fields if x[0] != b"date"]
                check("HEAD %s%s" % (n, " gzip" if e else ""), f(h) == f(g) and not h.body and h.end, (h, g))
        a, b = t.ask("/page.html"), t.ask("/page.html", extra=GZ); S, W = a.get(b"etag").decode(), b.get(b"etag").decode()
        check("the tags differ only by W/", W == "W/" + S, (a, b))
        when = email.utils.parsedate_to_datetime(a.get(b"last-modified").decode()).timestamp(); d = lambda x: email.utils.formatdate(x, usegmt=True)
        for name, code, fs in C.conditions(S, W, d(when), d(when - 100)):
            r = t.ask("/page.html", extra=fs); ok = r.code == code and r.end
            if code == 200: ok = ok and (packed(r, page) if not any(k == "range" for k, _ in fs) else plain(r, page, True))
            if code == 206: ok = ok and bytes(r.body) == page[10:20] and not one(r, b"content-encoding") and one(r, b"vary") == [b"Accept-Encoding"]
            if code == 304: ok = ok and not r.body and one(r, b"vary") == [b"Accept-Encoding"] and not one(r, b"content-encoding")
            if code in (412, 416): ok = ok and not one(r, b"content-encoding")
            check("%s: %d" % (name, code), ok, r)
        check("all on one connection", not t.closed and t.goaway is None, t.goaway)

    # ---- Windows: below 1024 bytes when the reply begins, the file goes out as it is ----
    for w in (1, 29, 100, 1023, 1024, 1025, 16383, 16384, 16385, 65535, 1 << 20):
        with H2(window=w) as t:
            for n in (["s512.txt"] if w < 100 else ["page.html", "s16385.txt"] if w < 2000 else ["page.html", "s16385.txt", "random.js", "zeros.css"]):
                r = t.ask("/" + n, extra=GZ); b = C.FILES[n]
                check("window %d, %s: %s" % (w, n, "gzip" if w >= 1024 else "as it is"), packed(r, b) if w >= 1024 else plain(r, b, True), r)
    # A window opened by a few bytes at a time: nothing goes past it, and the reply still comes to its end.
    for w, by in ((1024, 1), (1024, 28), (1024, 29), (2000, 700), (16384, 5000)):
        with H2(window=w, credit=False, conn=1 << 24) as t:
            n = "s16385.txt" if by > 100 else "s513.txt" if by > 1 else "s512.txt"; s = t.head("/" + n, extra=GZ); r = t.st[s]; given, ok, end = w, True, time.time() + 40
            while not r.over() and time.time() < end:
                t.rest(.002 if by < 100 else .01); ok = ok and len(r.body) <= given
                if not r.over(): t.give(s, by); given += by
            check("window %d, then %d at a time, %s" % (w, by, n), ok and packed(r, C.FILES[n]), (r, given))
    with H2(window=1 << 20, credit=False) as t:
        s = t.head("/random.js", extra=GZ); r = t.st[s]; t.rest(.5)
        check("the connection's window holds it", 65535 - 28 - 16384 <= len(r.body) <= 65535 and not r.over(), r)
        t.give(0, 1 << 20); t.run(r.over); check("and goes on when it opens", packed(r, C.FILES["random.js"]), r)

    # ---- Many streams at once, of sites with other levels ----
    with H2(window=20000) as t:
        names = ["page.html", "big.json", "s16384.txt", "zeros.css", "s0.txt", "random.js", "t.png", "s16357.txt"]; hosts = [C.ON, C.L1, C.L9, C.OFF]
        ss = [(t.head("/" + n, host=h, extra=GZ), n, h) for h in hosts for n in names]; t.run(lambda: all(t.st[s].over() for s, _, _ in ss))
        for s, n, h in ss: r = t.st[s]; check("at once: %s on %s" % (n, h), plain(r, C.FILES[n], False) if h == C.OFF else right(r, n), r)
    with H2(window=4096, credit=False, conn=1 << 24) as t:
        ss = [t.head("/random.js", extra=GZ) for _ in range(20)]; t.rest(.5)
        for s in ss[::2]: t.reset(s)
        for s in ss[1::2]: t.give(s, 1 << 20)
        t.run(lambda: all(t.st[s].over() for s in ss[1::2])); check("ten reset by the client, ten whole", all(packed(t.st[s], C.FILES["random.js"]) for s in ss[1::2]) and t.goaway is None, [t.st[s] for s in ss[1::2]][:2])

    # ---- A file that is not the same at its end ----
    big = C.FILES["big.json"]
    for name, change in (("cut to 1 MB", lambda: os.truncate("/srv/site/live.json", 1 << 20)), ("replaced", lambda: (open("/srv/site/new.json", "wb").write(b"{}" * 9000000), os.replace("/srv/site/new.json", "/srv/site/live.json")))):
        with open("/srv/site/live.json", "wb") as f: f.write(big)
        with H2(credit=False) as t:
            s = t.head("/live.json", extra=GZ); r = t.st[s]; t.rest(.3); change(); t.credit = True; t.give(0, 1 << 24); t.give(s, 1 << 24); t.run(r.over)
            out, short = C.partial(r.body); check(name + " on the way: the stream is reset, a client knows", r.rst is not None and not r.end and short and big.startswith(out), r)
            q = t.ask("/page.html", extra=GZ); check("the connection goes on", packed(q, page), q)
finally:
    srv.kill(); srv.wait()
sys.exit(fail)
