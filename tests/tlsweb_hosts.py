"""tlsweb's 421 rule (RFC 9110 7.4): hosts outside its names are refused; conditional requests
(RFC 9110 13) on a kept connection; Date on every reply; a head that cannot end
well refused without waiting (RFC 9112 2.2). Not run by check.sh.

Run in a Linux container with a P-256 key (PKCS#8) and certificate in /certs, e.g.:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_hosts.py /t/out/tlsweb
"""
import re, socket, ssl, subprocess, time, sys
srv = subprocess.Popen([sys.argv[1]])
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
def ask(req):
    for _ in range(100):
        try:
            s = socket.create_connection(("127.0.0.1", 8443), timeout=5); break
        except OSError: time.sleep(.05)
    with ctx.wrap_socket(s, server_hostname="localhost") as t:
        t.sendall(req)
        out = b""
        while True:
            try: d = t.recv(4096)
            except (ssl.SSLError, OSError): break
            if not d: break
            out += d
    return out
cases = [
 ("site host", b"GET / HTTP/1.1\r\nHost: rattle-web.example.com:8443\r\nConnection: close\r\n\r\n", b"200"),
 ("site host, upper case", b"GET / HTTP/1.1\r\nHost: RATTLE-WEB.example.COM\r\nConnection: close\r\n\r\n", b"200"),
 ("localhost", b"GET / HTTP/1.1\r\nHost: localhost:8443\r\nConnection: close\r\n\r\n", b"200"),
 ("other host", b"GET / HTTP/1.1\r\nHost: example.org\r\nConnection: close\r\n\r\n", b"421"),
 ("ip host", b"GET / HTTP/1.1\r\nHost: 127.0.0.1:8443\r\nConnection: close\r\n\r\n", b"421"),
 ("https absolute-form, site", b"GET https://rattle-web.example.com/ HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n", b"200"),
 ("https absolute-form, other", b"GET https://example.org/ HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n", b"421"),
 ("other host, HEAD", b"HEAD / HTTP/1.1\r\nHost: example.org\r\n\r\n", b"421"),
 ("http/1.0 without host", b"GET / HTTP/1.0\r\n\r\n", b"200"),
 ("bad framing first", b"GET / HTTP/1.1\r\nHost: example.org\r\nContent-Length: x\r\n\r\n", b"400"),
 ("conditions on a kept connection", b'GET / HTTP/1.1\r\nHost: localhost\r\nIf-None-Match: "rattle-1"\r\n\r\nGET / HTTP/1.1\r\nHost: localhost\r\n\r\nGET / HTTP/1.1\r\nHost: localhost\r\nIf-Match: "x"\r\n\r\nHEAD / HTTP/1.1\r\nHost: localhost\r\nIf-Modified-Since: Sun, 20 Dec 2026 00:00:00 GMT\r\nConnection: close\r\n\r\n', b"304|200|412|304"),
 ("conditions ignored by 421", b"GET / HTTP/1.1\r\nHost: example.org\r\nIf-None-Match: *\r\n\r\n", b"421"),
 ("bare LF head, answered at once", b"GET / HTTP/1.1\nHost: localhost\nConnection: close\n\n", b"400"),
 ("kept connection then a stray CR, at once", b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\nGET / HTTP/1.1\r\nX: va\rlue\r\r\n", b"200|400"),
 ("keep-alive then 421 closes", b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\nGET / HTTP/1.1\r\nHost: example.org\r\n\r\nGET / HTTP/1.1\r\nHost: localhost\r\n\r\n", b"200|421"),
]
fail = 0
for name, req, want in cases:
    t0 = time.monotonic(); r = ask(req); took = time.monotonic() - t0
    codes = b"|".join(re.findall(rb"HTTP/1\.1 ([0-9]{3}) ", r))
    ok = codes == want and r.count(b"\r\nDate: ") == len(re.findall(rb"HTTP/1\.1 [0-9]{3} ", r))
    if name == "other host, HEAD": ok = ok and r.endswith(b"\r\n\r\n")
    if name.endswith("at once"): ok = ok and took < 2
    print("PASS" if ok else "FAIL", name, codes.decode(), len(r))
    fail |= not ok
srv.kill()
sys.exit(fail)
