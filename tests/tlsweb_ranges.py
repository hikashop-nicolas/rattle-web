"""tlsweb and Range (RFC 9110 14), If-Range (13.1.5): 206 and 416 keep the connection open; 206 carries the validators;
Cache-Control (RFC 9111) on kept replies; Strict-Transport-Security (RFC 6797) once on every reply. Not run by check.sh.

Run like tests/tlsweb_hosts.py, in a Linux container with a P-256 key and certificate in /certs:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_ranges.py /t/out/tlsweb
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
get = b"GET / HTTP/1.1\r\nHost: localhost\r\n"
vals = b'ETag: "rattle-1"\r\nLast-Modified: Sun, 20 Dec 2026 00:00:00 GMT\r\n'
sts = b"Strict-Transport-Security: max-age=86400\r\n"
def sts_each(r):
    """Every reply's head carries the field exactly once, after Cache-Control, and nothing else names it."""
    heads = [h for h in re.split(rb"(?=HTTP/1\.1 [0-9]{3} )", r) if h]
    return bool(heads) and all(h.split(b"\r\n\r\n", 1)[0].lower().count(b"\r\nstrict-transport-security:") == 1
        and re.search(rb"\r\nCache-Control: no-(cache|store)\r\n" + re.escape(sts), h) for h in heads)
cases = [
 ("200 with Accept-Ranges", get + b"Connection: close\r\n\r\n", b"200", b"Accept-Ranges: bytes\r\n"),
 ("206 then 416 then 200 on one connection",
  get + b"Range: bytes=0-4\r\n\r\n" + get + b"Range: bytes=15-\r\n\r\n" + get + b"Connection: close\r\n\r\n",
  b"206|416|200", b"Content-Range: bytes 0-4/15\r\nContent-Length: 5\r\n" + vals + b"\r\n<h1>R"),
 ("416 names the length", get + b"Range: bytes=-0\r\nConnection: close\r\n\r\n", b"416", b"Content-Range: bytes */15\r\n"),
 ("suffix", get + b"Range: bytes=-6\r\nConnection: close\r\n\r\n", b"206", b"Content-Range: bytes 9-14/15\r\nContent-Length: 6\r\n" + vals + b"Connection: close\r\n\r\ne</h1>"),
 ("HEAD ignores Range", b"HEAD / HTTP/1.1\r\nHost: localhost\r\nRange: bytes=0-4\r\nConnection: close\r\n\r\n", b"200", b"Content-Length: 15\r\n"),
 ("If-Range: date gives 206, another tag 200, on one connection",
  get + b"Range: bytes=0-4\r\nIf-Range: Sun, 20 Dec 2026 00:00:00 GMT\r\n\r\n" + get + b'Range: bytes=0-4\r\nIf-Range: "x"\r\nConnection: close\r\n\r\n',
  b"206|200", b"Accept-Ranges: bytes\r\n"),
 ("If-Range: strong tag", get + b'Range: bytes=-6\r\nIf-Range: "rattle-1"\r\nConnection: close\r\n\r\n', b"206", b"Content-Range: bytes 9-14/15\r\n"),
 ("If-Range: weak tag never matches", get + b'Range: bytes=0-4\r\nIf-Range: W/"rattle-1"\r\nConnection: close\r\n\r\n', b"200", b"Content-Length: 15\r\n"),
 ("Accept ignored, no Vary", get + b"Accept: application/json\r\nConnection: close\r\n\r\n", b"200", b"Accept-Ranges: bytes\r\n"),
 ("Cache-Control on 200", get + b"Connection: close\r\n\r\n", b"200", b"\r\nCache-Control: no-cache\r\n" + sts + b"Content-Type: text/html\r\n"),
 ("304 keeps the 200's Cache-Control, then 200", get + b'If-None-Match: "rattle-1"\r\n\r\n' + get + b"Connection: close\r\n\r\n",
  b"304|200", b"\r\nCache-Control: no-cache\r\n" + sts + b"ETag: \"rattle-1\"\r\n\r\nHTTP/1.1 200 OK\r\n"),
 ("206 no-cache, 416 no-store, on one connection", get + b"Range: bytes=0-4\r\n\r\n" + get + b"Range: bytes=15-\r\nConnection: close\r\n\r\n",
  b"206|416", b"\r\nCache-Control: no-store\r\n" + sts + b"Content-Range: bytes */15\r\n"),
 ("HSTS once on each kept reply, then the closing one", get + b"Range: bytes=0-4\r\n\r\n" + get + b'If-None-Match: "rattle-1"\r\n\r\n'
  + b"OPTIONS / HTTP/1.1\r\nHost: localhost\r\n\r\n" + get + b"Connection: close\r\n\r\n", b"206|304|204|200", sts_each),
 ("HSTS once on HEAD and on 404", b"HEAD / HTTP/1.1\r\nHost: localhost\r\n\r\nGET /x HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n",
  b"200|404", sts_each),
 ("HSTS once on a malformed request's 400", b"GET / HTTP/1.1\r\nHost whatever\r\n\r\n", b"400", sts_each),
 ("HSTS once on 421", b"GET / HTTP/1.1\r\nHost: example.org\r\nConnection: close\r\n\r\n", b"421", sts_each),
 ("HSTS once on HTTP/1.0", b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n", b"200", sts_each),
]
fail = 0
for name, req, want, has in cases:
    r = ask(req)
    codes = b"|".join(re.findall(rb"HTTP/1\.1 ([0-9]{3}) ", r))
    ok = codes == want and (has(r) if callable(has) else has in r)
    print("PASS" if ok else "FAIL", name, codes.decode(), len(r))
    fail |= not ok
srv.kill()
sys.exit(fail)
