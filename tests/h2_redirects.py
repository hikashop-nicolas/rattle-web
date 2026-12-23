"""tlsweb's `redirect` lines over HTTP/2 (REDIRECTS-PLAN.md): the cases of tests/redirect_cases.py on one connection, the reply
to content still arriving (it ends the stream at once, and the connection goes on), curl following a
redirect, and h2spec against a site with redirects.

Writes /config/rattle.conf and folders under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-h2tools:local python3 /t/tests/h2_redirects.py /t/out/tlsweb
"""
import os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import redirect_cases as C
from h2_php import H2, frame

BIN = sys.argv[1]
fail = 0
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:300], flush=True)
    fail |= not ok

loc = lambda r: (r.get(b"location") or b"").decode() or None
whole = lambda r: r.end and r.rst is None

def cases(tag):
    with H2() as t:
        for host, target, code, to in C.CASES:
            r = t.ask(target, host=host)
            ok = r.code == code and loc(r) == to and whole(r)
            if code in (301, 302, 303, 307, 308) and target != "/sub":
                ok = ok and r.get(b"cache-control") is None and r.get(b"content-type") == b"text/plain" and r.body and r.get(b"date") and r.get(b"strict-transport-security")
            check("%s %s%s: %d %s" % (tag, host, target, code, to or ""), ok, r)
        check(tag + ": all on one connection", not t.closed and t.goaway is None, t.goaway)

C.setup()
srv = subprocess.Popen([BIN])
try:
    cases("case")
    with H2() as t:
        for m in ["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH", "BREW"]:
            r = t.ask("/seven", m, body=b"hello" if m in ("POST", "PUT", "PATCH") else None)
            check("307 for " + m, r.code == 307 and loc(r) == "https://shop.example.org:8444/seven" and r.end, r)
        g, h = t.ask("/old-page"), t.ask("/old-page", "HEAD")
        drop = lambda r: [x for x in r.fields if x[0] != b"date"]
        check("HEAD: the fields of GET, no content", drop(g) == drop(h) and g.body and not h.body and whole(h), (g, h))
        r = t.ask("/old-page", "TRACE"); check("TRACE is not redirected", r.code != 301 and loc(r) is None, r)
        r = t.ask("*", "OPTIONS"); check("OPTIONS * is not redirected", loc(r) is None, r)
        r = t.ask("/old-page", extra=[("if-none-match", "*"), ("range", "bytes=0-1")]); check("conditions and ranges ignored", r.code == 301, r)
        # Content: the reply does not wait for it.
        for name, n in [("5 bytes", 5), ("16384 bytes", 16384), ("16385 bytes", 16385), ("1 GiB", 1 << 30), ("no length", None)]:
            s = t.head("/old-page", "POST", end=False, length=n); r = t.st[s]
            check(name + " announced, none sent: the redirect at once", t.run(r.over, 3) and r.code == 301 and r.end, r)
        r = t.ask("/old-page", "POST", body=b"b" * 200000); check("200000 bytes sent meanwhile", r.code == 301 and r.end and r.rst in (None, 0), r)
        # The connection's window comes back: more in all than it holds.
        for i in range(8): t.ask("/blog/%d" % i, "POST", body=b"b" * 60000)
        r = t.ask("/kept.txt"); check("the connection goes on", r.code == 200 and bytes(r.body) == b"kept\n" and not t.closed, r)
        ss = [t.head("/blog/%d" % i if i % 2 else "/kept.txt") for i in range(60)]
        t.run(lambda: all(t.st[s].over() for s in ss), 10)
        check("60 streams at once", all((loc(t.st[s]) == "/news/%d" % i) if i % 2 else t.st[s].code == 200 for i, s in enumerate(ss)), [t.st[s] for s in ss][:4])
    with H2(window=0) as t:
        s = t.head("/old-page"); r = t.st[s]; t.run(lambda: r.code, 3)
        check("no window: the fields come, the text waits", r.code == 301 and not r.end, r)
        t.give(s, 1000); t.run(r.over, 3); check("then the text", whole(r) and r.body, r)
    p = subprocess.run(["curl", "-skL", "--http2", "-w", "%{num_redirects} %{http_code} %{url_effective}", "https://localhost:8443/docs/gone.txt?x=1"], capture_output=True, timeout=30)
    check("curl follows it", p.stdout == b"docs kept\n1 200 https://localhost:8443/docs/kept.txt?x=1", p.stdout)
    p = subprocess.run(["h2spec", "-h", "127.0.0.1", "-p", "8443", "-t", "-k", "-o", "5"], capture_output=True, timeout=300, env=dict(os.environ, GODEBUG="tls13=1"))
    m = re.search(rb"(\d+) tests, (\d+) passed, (\d+) skipped, (\d+) failed", p.stdout)
    check("h2spec with redirects in the file", m and m[1] == m[2] and int(m[1]) >= 146, m and m[0])
    check("still running", srv.poll() is None)
finally:
    srv.kill(); srv.wait()
C.conf(C.shuffled())
srv = subprocess.Popen([BIN])
try: cases("other order")
finally: srv.kill(); srv.wait()
os.remove("/config/rattle.conf")
sys.exit(fail)
