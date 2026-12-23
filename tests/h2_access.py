"""tlsweb's `allow` and `deny` lines over HTTP/2 (ACCESS-PLAN.md A2 to A7): the cases of tests/access_cases.py, one connection for each client, the 403 itself, content still arriving,
and h2spec against a site with such lines.

Writes /config/rattle.conf and folders under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-h2tools:local python3 /t/tests/h2_access.py /t/out/tlsweb
"""
import os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import access_cases as C
from h2_php import H2

BIN = sys.argv[1]
fail = 0
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:300], flush=True)
    fail |= not ok

FORBIDDEN = None
but_date = lambda r: ([x for x in r.fields if x[0] != b"date"], bytes(r.body))
refused = lambda r: r.code == 403 and r.end and r.rst in (None, 0) and but_date(r) == FORBIDDEN

def cases(tag):
    by = {}
    for c in C.CASES: by.setdefault(c[0], []).append(c)
    for who, cs in by.items():
        with H2(who=who) as t:
            for _, host, target, code, text in cs:
                asked = fpm.n; r = t.ask(target, host=host); ran = text is not None and text.startswith(b"ran ")
                ok = r.code == code and r.end and r.rst is None and (fpm.n > asked) == ran
                if code == 403: ok = ok and refused(r)
                if text: ok = ok and text in bytes(r.body) and (not ran or bytes(r.body) == text + who.encode() + b"\n")
                check("%s %s %s%s: %d" % (tag, who, host, target, code), ok, (r, fpm.n - asked))
            check("%s %s: all on one connection" % (tag, who), not t.closed and t.goaway is None, t.goaway)

C.setup()
fpm = C.Fpm()
srv = subprocess.Popen([BIN])
try:
    with H2() as t:
        r = t.ask("/xmlrpc.php"); FORBIDDEN = but_date(r)
        check("the 403: no-store, one line of text", r.code == 403 and r.get(b"cache-control") == b"no-store" and r.get(b"content-type") == b"text/plain" and r.get(b"date") and r.get(b"last-modified") is None
              and bytes(r.body).count(b"\n") == 1 and b"xmlrpc" not in bytes(r.body), r)
    cases("case")
    asked = fpm.n
    with H2() as t:
        for m in ("GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH", "BREW"):
            r = t.ask("/xmlrpc.php", m, body=b"hello" if m in ("POST", "PUT", "PATCH") else None); check("403 for " + m, refused(r), r)
        h = t.ask("/administrator/logs/e.txt", "HEAD"); check("HEAD: the fields of GET, no content", h.code == 403 and but_date(h)[0] == FORBIDDEN[0] and not h.body and h.end, h)
        check("an existing file and a missing one: the same reply", but_date(t.ask("/administrator/logs/e.txt")) == but_date(t.ask("/administrator/logs/none.txt")) == FORBIDDEN)
        for f in ("x-forwarded-for", "forwarded", "x-real-ip"):
            r = t.ask("/wp-login.php", extra=[(f, "127.10.0.1")]); check("no way in by " + f, refused(r), r)
        r = t.ask("/administrator/logs/e.txt", extra=[("if-none-match", "*"), ("range", "bytes=0-1")]); check("conditions and ranges ignored", refused(r), r)
        for p in ("/x/../xmlrpc.php", "//xmlrpc.php", "/./xmlrpc.php", "/xmlrpc.php%00", "/%2fxmlrpc.php"):
            r = t.ask(p); check(p + " does not lead there", r.code in (400, 403, 404) and b"ran" not in bytes(r.body), r)
        # Content: the reply does not wait for it, for the script behind PATH_INFO neither.
        for p in ("/xmlrpc.php", "/xmlrpc.php/x"):
            for name, n in (("5 bytes", 5), ("16384 bytes", 16384), ("1 GiB", 1 << 30)):
                s = t.head(p, "POST", end=False, length=n); r = t.st[s]
                check("%s, %s announced, none sent: the 403 at once" % (p, name), t.run(r.over, 3) and r.code == 403 and r.end, r)
        r = t.ask("/xmlrpc.php", "POST", body=b"b" * 200000); check("200000 bytes sent meanwhile", r.code == 403 and r.end, r)
        for i in range(8): t.ask("/xmlrpc.php", "POST", body=b"b" * 60000)
        r = t.ask("/hello.txt"); check("the connection goes on", r.code == 200 and bytes(r.body) == b"hello\n" and not t.closed, r)
        ss = [t.head("/xmlrpc.php" if i % 2 else "/hello.txt") for i in range(60)]
        t.run(lambda: all(t.st[s].over() for s in ss), 10)
        check("60 streams at once", all(t.st[s].code == (403 if i % 2 else 200) for i, s in enumerate(ss)), [t.st[s] for s in ss][:4])
    check("PHP was asked for none of these", fpm.n == asked, fpm.n - asked)
    with H2(window=0) as t:
        s = t.head("/xmlrpc.php"); r = t.st[s]; t.run(lambda: r.code, 3); check("no window: the fields come, the text waits", r.code == 403 and not r.end, r)
        t.give(s, 1000); t.run(r.over, 3); check("then the text", refused(r), r)
    p = subprocess.run(["h2spec", "-h", "127.0.0.1", "-p", "8443", "-t", "-k", "-o", "5"], capture_output=True, timeout=300, env=dict(os.environ, GODEBUG="tls13=1"))
    m = re.search(rb"(\d+) tests, (\d+) passed, (\d+) skipped, (\d+) failed", p.stdout)
    check("h2spec with access rules in the file", m and m[1] == m[2] and int(m[1]) >= 146, m and m[0])
    check("still running", srv.poll() is None)
finally: srv.kill(); srv.wait()
C.conf(C.shuffled())
srv = subprocess.Popen([BIN])
try: cases("other order")
finally: srv.kill(); srv.wait()
os.remove("/config/rattle.conf")
sys.exit(fail)
