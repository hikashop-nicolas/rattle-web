"""tlsweb's `header` lines over HTTP/1.1 (ACCESS-PLAN.md H2 to H4): the cases of tests/header_cases.py, each reply compared with that of the same site without the lines, on kept connections, closing ones and HTTP/1.0.
tests/h2_headers.py has the HTTP/2 side. Lines read at start: tests/tlsweb_access_lines.py.

Writes /config/rattle.conf and folders under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_headers.py /t/out/tlsweb
"""
import os, socket, ssl, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import header_cases as H

BIN = sys.argv[1]
fail = 0
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:700], flush=True)
    fail |= not ok

ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
def dial():
    for _ in range(200):
        try: return ctx.wrap_socket(socket.create_connection(("127.0.0.1", 8443), timeout=15))
        except ConnectionRefusedError: time.sleep(.05)
    raise SystemExit("FAIL server did not listen")

def recv(t):
    try: return t.recv(65536)
    except (ssl.SSLError, OSError): return b""

def reply(t, method):
    """(status, fields as sent, content, the raw head)"""
    b = b""
    while b"\r\n\r\n" not in b:
        d = recv(t)
        if not d: return 0, [], b, b
        b += d
    head, _, b = b.partition(b"\r\n\r\n"); code = int(head[9:12])
    f = [(k.lower().decode(), v[1:].decode("latin-1")) for k, _, v in (l.partition(b":") for l in head.split(b"\r\n")[1:])]
    one = dict(f)
    if one.get("transfer-encoding"):
        while not b.endswith(b"0\r\n\r\n"):
            d = recv(t)
            if not d: break
            b += d
    elif method != "HEAD" and code not in (204, 304):
        n = int(one.get("content-length", -1))
        while n < 0 or len(b) < n:
            d = recv(t)
            if not d: break
            b += d
    return code, f, b, head

def ask(t, case, version="1.1", extra=""):
    _, host, method, target, fs, body, _, _ = case
    fs = "".join("%s: %s\r\n" % x for x in fs.items()) + (("Content-Length: %d\r\n" % len(body)) if body is not None else "") + extra
    t.sendall(("%s %s HTTP/%s\r\nHost: %s\r\n%s\r\n" % (method, target, version, host, fs)).encode() + (body or b"")); return reply(t, method)

def runs():
    """The replies by case: on connections that go on, on closing ones, and to HTTP/1.0."""
    kept, closed, old = {}, {}, {}; t = dial()
    for c in H.CASES:
        r = kept[c[0]] = ask(t, c)
        if not r[0] or ("connection", "close") in r[1]: t.close(); t = dial()
        with dial() as u: closed[c[0]] = ask(u, c, extra="Connection: close\r\n")
        with dial() as u: old[c[0]] = ask(u, c, "1.0")
    t.close(); return kept, closed, old

H.setup(); fpm = H.Fpm(); seen = {}
try:
    for lines in ("", "as written", "shuffled"):
        H.conf(lines); srv = subprocess.Popen([BIN])
        try: seen[lines] = runs(); check("still running", srv.poll() is None)
        finally: srv.kill(); srv.wait()
finally: os.remove("/config/rattle.conf")
for lines in ("as written", "shuffled"):
    for i, tag in enumerate(("kept,", "closing,", "HTTP/1.0,")): H.judge(check, lines + ", " + tag, seen[""][i], seen[lines][i])
odd = [r[3] for r in seen["as written"][0].values() if b"X-Odd" in r[3]]
check("a value that looks like a second line is on one line", odd and all(b"\r\nX-Odd: " + H.ODD.encode() in h and b"\r\nSet-Cookie" not in h for h in odd))
sys.exit(fail)
