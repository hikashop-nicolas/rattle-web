"""tlsweb's `header` lines over HTTP/2 (ACCESS-PLAN.md H2 to H4): the cases of tests/header_cases.py, each reply compared with that of the same site without the lines, and h2spec against a site with such lines.

Writes /config/rattle.conf and folders under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-h2tools:local python3 /t/tests/h2_headers.py /t/out/tlsweb
"""
import os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import header_cases as H
from h2_php import H2

BIN = sys.argv[1]
fail = 0
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:700], flush=True)
    fail |= not ok

def runs():
    got = {}
    with H2() as t:
        for what, host, method, target, fs, body, _, _ in H.CASES:
            r = t.ask(target, method, host=host, extra=list(fs.items()), body=body)
            names = [k for k, _ in r.fields]
            if not r.end or r.rst not in (None, 0) or any(k != k.lower() for k in names): check(what + ": whole, names in lower case", False, r)
            got[what] = (r.code, [(k.decode(), v.decode("latin-1")) for k, v in r.fields if not k.startswith(b":")], bytes(r.body))
        check("all on one connection", not t.closed and t.goaway is None, t.goaway)
    return got

H.setup(); fpm = H.Fpm(); seen = {}
try:
    for lines in ("", "as written", "shuffled"):
        H.conf(lines); srv = subprocess.Popen([BIN])
        try:
            seen[lines] = runs()
            if lines == "as written":
                p = subprocess.run(["h2spec", "-h", "127.0.0.1", "-p", "8443", "-t", "-k", "-o", "5"], capture_output=True, timeout=300, env=dict(os.environ, GODEBUG="tls13=1"))
                m = re.search(rb"(\d+) tests, (\d+) passed, (\d+) skipped, (\d+) failed", p.stdout)
                check("h2spec with header lines in the file", m and m[1] == m[2] and int(m[1]) >= 146, m and m[0])
            check("still running", srv.poll() is None)
        finally: srv.kill(); srv.wait()
finally: os.remove("/config/rattle.conf")
for lines in ("as written", "shuffled"): H.judge(check, lines + ",", seen[""], seen[lines])
sys.exit(fail)
