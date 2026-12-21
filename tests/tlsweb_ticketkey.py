"""tlsweb's ticket key file (RFC 8446 4.6.1): with /certs/ticketkey, a ticket from one process resumes
on another process that has a new certificate key; without the file, tickets come from the
certificate key as before (they resume while it stays, and stop resuming when it changes).
A ticket key file that is not 32 bytes, or that cannot be read, stops the server at startup (exit 26).
Not run by check.sh.

It makes throwaway keys and certificates itself (never printed), so /certs must be an empty
writable directory, e.g. a fresh one under the gitignored out/:
  docker run --rm -v "$PWD":/t -v "$PWD/out/tk-certs":/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_ticketkey.py /t/out/tlsweb
"""
import os, re, shutil, socket, subprocess, tempfile, time, sys
BIN = sys.argv[1]
REQ = b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"
tmp = tempfile.mkdtemp()
q = dict(capture_output=True, check=True)

def make_cert(name):
    """A fresh P-256 key (PKCS#8) and a self-signed certificate for localhost, kept in tmp."""
    k, c = os.path.join(tmp, name + ".key"), os.path.join(tmp, name + ".crt")
    subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256", "-out", k], **q)
    subprocess.run(["openssl", "req", "-x509", "-new", "-key", k, "-subj", "/CN=localhost", "-days", "2", "-out", c], **q)
    return k, c

def use(cert, ticket):
    """Put a certificate and (or not) a ticket key in /certs."""
    for f in ("privkey.pem", "fullchain.pem", "ticketkey"):
        p = os.path.join("/certs", f)
        if os.path.isdir(p): shutil.rmtree(p)
        elif os.path.exists(p): os.remove(p)
    shutil.copy(cert[0], "/certs/privkey.pem"); shutil.copy(cert[1], "/certs/fullchain.pem")
    if ticket == "dir": os.mkdir("/certs/ticketkey")
    elif ticket: shutil.copy(ticket, "/certs/ticketkey")

def start():
    srv = subprocess.Popen([BIN])
    for _ in range(200):
        if srv.poll() is not None: return srv
        try: socket.create_connection(("127.0.0.1", 8443), timeout=5).close(); return srv
        except OSError: time.sleep(.05)
    return srv

def stop(srv):
    srv.kill(); srv.wait()

def ask(sess_in=None, sess_out=None):
    """(status codes, resumed) for one request."""
    cmd = ["openssl", "s_client", "-connect", "127.0.0.1:8443", "-servername", "localhost", "-tls1_3", "-ign_eof"]
    if sess_in: cmd += ["-sess_in", sess_in]
    if sess_out: cmd += ["-sess_out", sess_out]
    p = subprocess.run(cmd, input=REQ, capture_output=True, timeout=20)
    out = p.stdout + p.stderr
    return ("|".join(x.decode() for x in re.findall(rb"HTTP/1\.1 ([0-9]{3}) ", out)), b"Reused, TLSv1.3" in out)

fail = 0
def check(name, ok, got):
    global fail
    print("PASS" if ok else "FAIL", name, got)
    fail |= not ok

A, B = make_cert("a"), make_cert("b")
T = os.path.join(tmp, "ticketkey"); subprocess.run(["openssl", "rand", "-out", T, "32"], **q)
T2 = os.path.join(tmp, "ticketkey2"); subprocess.run(["openssl", "rand", "-out", T2, "32"], **q)
SHORT = os.path.join(tmp, "short"); subprocess.run(["openssl", "rand", "-out", SHORT, "31"], **q)
s_none, s_file = os.path.join(tmp, "none.sess"), os.path.join(tmp, "file.sess")

# Without the file: as before, the ticket key comes from the certificate key.
use(A, None); srv = start()
r = ask(sess_out=s_none); check("no file, key A: full handshake, ticket kept", r == ("200", False), r)
stop(srv); srv = start()
r = ask(sess_in=s_none); check("no file, key A, new process: resumed", r == ("200", True), r)
stop(srv); use(B, None); srv = start()
r = ask(sess_in=s_none); check("no file, new key B: not resumed, full handshake", r == ("200", False), r)
stop(srv)

# With the file: a ticket outlives a new certificate key.
use(A, T); srv = start()
r = ask(sess_out=s_file); check("file, key A: full handshake, ticket kept", r == ("200", False), r)
r = ask(sess_in=s_none); check("file, key A: a ticket from before the file is not ours", r == ("200", False), r)
stop(srv); use(B, T); srv = start()
r = ask(sess_in=s_file); check("same file, new key B, new process: resumed", r == ("200", True), r)
stop(srv); use(B, T2); srv = start()
r = ask(sess_in=s_file); check("another file, key B: not resumed", r == ("200", False), r)
stop(srv); use(A, None); srv = start()
r = ask(sess_in=s_file); check("file removed, key A: not resumed", r == ("200", False), r)
stop(srv)

# A file that is there but not usable stops the server before it listens.
for name, t in (("31-byte file", SHORT), ("a directory", "dir")):
    use(A, t); srv = start(); code = srv.wait(timeout=10)
    check(name + ": exit 26", code == 26, code)

use(A, None)
for f in ("privkey.pem", "fullchain.pem"): os.remove(os.path.join("/certs", f))
shutil.rmtree(tmp)
sys.exit(fail)
