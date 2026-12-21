"""tlsweb's cipher suites (RFC 8446 4.1.3, B.4; RFC 8439): TLS_CHACHA20_POLY1305_SHA256 and
TLS_AES_128_GCM_SHA256 each work alone, ChaCha20 is chosen when both are offered, other suites
are refused, a ticket resumes under either suite (4.6.1: same hash), and a kept connection
answers several requests. Uses openssl s_client -ciphersuites. Not run by check.sh.

Run like tests/tlsweb_alpn.py, in a Linux container with a P-256 key and certificate in /certs:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_suites.py /t/out/tlsweb
"""
import os, re, socket, subprocess, tempfile, time, sys
srv = subprocess.Popen([sys.argv[1]])
CHACHA, AES, AES256 = "TLS_CHACHA20_POLY1305_SHA256", "TLS_AES_128_GCM_SHA256", "TLS_AES_256_GCM_SHA384"
REQ = b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n"
LAST = b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"
tmp = tempfile.mkdtemp()

for _ in range(100):
    try: socket.create_connection(("127.0.0.1", 8443), timeout=5).close(); break
    except OSError: time.sleep(.05)

def ask(suites, n=1, sess_in=None, sess_out=None):
    """(suite chosen, status codes, resumed) for n requests on one connection."""
    cmd = ["openssl", "s_client", "-connect", "127.0.0.1:8443", "-servername", "localhost", "-tls1_3",
           "-ciphersuites", suites, "-ign_eof"]
    if sess_in: cmd += ["-sess_in", sess_in]
    if sess_out: cmd += ["-sess_out", sess_out]
    p = subprocess.run(cmd, input=REQ * (n - 1) + LAST, capture_output=True, timeout=20)
    out = p.stdout + p.stderr
    m = re.search(rb"Cipher is (\S+)", out)
    suite = m.group(1).decode() if m and m.group(1) != b"(NONE)" else None
    codes = b"|".join(re.findall(rb"HTTP/1\.1 ([0-9]{3}) ", out)).decode()
    return (suite, codes, b"Reused, TLSv1.3" in out)

fail = 0
def check(name, ok, got):
    global fail
    print("PASS" if ok else "FAIL", name, got)
    fail |= not ok

r = ask(CHACHA); check("ChaCha20 only", r == (CHACHA, "200", False), r)
r = ask(AES); check("AES-128-GCM only", r == (AES, "200", False), r)
r = ask(AES + ":" + CHACHA); check("both, AES first: the server picks ChaCha20", r == (CHACHA, "200", False), r)
r = ask(CHACHA + ":" + AES); check("both, ChaCha20 first", r == (CHACHA, "200", False), r)
r = ask(AES256); check("AES-256-GCM only (not ours): refused", r[0] is None and r[1] == "", r)
r = ask(AES256 + ":" + AES); check("AES-256-GCM and AES-128-GCM", r == (AES, "200", False), r)
r = ask(CHACHA, n=3); check("ChaCha20, three requests on one connection", r == (CHACHA, "200|200|200", False), r)
r = ask(AES, n=3); check("AES-128-GCM, three requests on one connection", r == (AES, "200|200|200", False), r)

# Resumption: tickets from either suite resume under either suite (both use SHA-256).
tc, ta = os.path.join(tmp, "c.pem"), os.path.join(tmp, "a.pem")
ask(CHACHA, sess_out=tc); ask(AES, sess_out=ta)
r = ask(CHACHA, sess_in=tc); check("ChaCha20 ticket, resumed with ChaCha20", r == (CHACHA, "200", True), r)
r = ask(AES, sess_in=tc); check("ChaCha20 ticket, resumed with AES-128-GCM", r == (AES, "200", True), r)
r = ask(CHACHA, sess_in=ta); check("AES-128-GCM ticket, resumed with ChaCha20", r == (CHACHA, "200", True), r)
r = ask(AES, n=2, sess_in=ta); check("AES-128-GCM ticket, resumed, two requests", r == (AES, "200|200", True), r)
srv.kill()
sys.exit(fail)
