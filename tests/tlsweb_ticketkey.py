"""tlsweb's ticket key file (RFC 8446 4.6.1): with /certs/ticketkey, a ticket from one process resumes
on another process that has a new certificate key; without the file, tickets come from the
certificate key as before (they resume while it stays, and stop resuming when it changes).
Rotation (RFC 9325 3.4): a 64-byte file holds the current key, then the previous one; tickets are issued
under the current key and resume under either, so a ticket lives through one rotation, not two.
tools/rotate-ticketkey.sh makes those files (checked here on a throwaway folder).
A ticket key file that is not 32 or 64 bytes, or that cannot be read, stops the server at startup (exit 26).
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
ODD = {}
for n in (33, 63, 65):
    ODD[n] = os.path.join(tmp, "odd%d" % n); subprocess.run(["openssl", "rand", "-out", ODD[n], str(n)], **q)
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

# Rotation with throwaway keys KA, KB, KC (32 bytes each); a file "XY" is X (current) then Y (previous).
K = {}
for n in "ABC":
    K[n] = os.path.join(tmp, "k" + n); subprocess.run(["openssl", "rand", "-out", K[n], "32"], **q)
def pair(cur, prev):
    p = os.path.join(tmp, "pair" + cur + prev)
    with open(p, "wb") as o: o.write(open(K[cur], "rb").read() + open(K[prev], "rb").read())
    return p
s_a, s_b = os.path.join(tmp, "a.sess"), os.path.join(tmp, "b.sess")
use(A, K["A"]); srv = start()
r = ask(sess_out=s_a); check("rotation, file A: full handshake, ticket kept", r == ("200", False), r)
stop(srv); use(A, pair("B", "A")); srv = start()
r = ask(sess_in=s_a); check("rotation, file BA: ticket from A resumes (previous key)", r == ("200", True), r)
r = ask(sess_out=s_b); check("rotation, file BA: full handshake, new ticket kept", r == ("200", False), r)
stop(srv); use(A, K["B"]); srv = start()
r = ask(sess_in=s_b); check("rotation, file B: the new ticket was sealed under B (current)", r == ("200", True), r)
r = ask(sess_in=s_a); check("rotation, file B: ticket from A not resumed", r == ("200", False), r)
stop(srv); use(A, pair("C", "B")); srv = start()
r = ask(sess_in=s_a); check("rotation, file CB: ticket from A not resumed, full handshake", r == ("200", False), r)
r = ask(sess_in=s_b); check("rotation, file CB: ticket from B resumes (previous key)", r == ("200", True), r)
stop(srv)

# The rotation script, on a fresh throwaway folder (it is read-only in /t, so run it with bash).
RK = os.path.join(tmp, "rot"); os.mkdir(RK); RF = os.path.join(RK, "ticketkey")
rot = lambda: subprocess.run(["bash", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools", "rotate-ticketkey.sh"), RK],
                             capture_output=True)
def secret_free(p):
    return not any(len(x) >= 8 and x in p.stdout + p.stderr for x in (open(RF, "rb").read()[i:i + 8] for i in (0, 32)))
p = rot(); k1 = open(RF, "rb").read()
check("script, no file: 32 bytes, mode 0400", p.returncode == 0 and len(k1) == 32 and os.stat(RF).st_mode & 0o777 == 0o400, (p.returncode, len(k1)))
p = rot(); k2 = open(RF, "rb").read()
check("script, again: 64 bytes, new key then the old one", p.returncode == 0 and len(k2) == 64 and k2[32:] == k1 and k2[:32] != k1, (p.returncode, len(k2)))
check("script prints no key bytes", secret_free(p), "")
s_r = os.path.join(tmp, "r.sess")
use(A, RF); srv = start(); r = ask(sess_out=s_r); stop(srv)
p = rot(); k3 = open(RF, "rb").read()
check("script, third run: 64 bytes, new key then the last current", p.returncode == 0 and len(k3) == 64 and k3[32:] == k2[:32], (p.returncode, len(k3)))
use(A, RF); srv = start()
r = ask(sess_in=s_r); check("script, one rotation: ticket resumes", r == ("200", True), r)
stop(srv)
rot(); use(A, RF); srv = start()
r = ask(sess_in=s_r); check("script, two rotations: ticket not resumed", r == ("200", False), r)
stop(srv)
os.chmod(RF, 0o600); shutil.copy(SHORT, RF); before = open(RF, "rb").read()
p = rot()
check("script, 31-byte file: refused, file unchanged", p.returncode == 1 and open(RF, "rb").read() == before
      and not [x for x in os.listdir(RK) if x != "ticketkey"], p.returncode)

# A file that is there but not usable stops the server before it listens.
for name, t in (("31-byte file", SHORT), ("33-byte file", ODD[33]), ("63-byte file", ODD[63]), ("65-byte file", ODD[65]), ("a directory", "dir")):
    use(A, t); srv = start(); code = srv.wait(timeout=10)
    check(name + ": exit 26", code == 26, code)

use(A, None)
for f in ("privkey.pem", "fullchain.pem"): os.remove(os.path.join("/certs", f))
shutil.rmtree(tmp)
sys.exit(fail)
