"""New certificates without a restart (RUNNING-PLAN.md, phase 4): on HUP the server reads every pair and the ticket key again. New connections
get the new pairs; open ones, a handshake in the middle and a long download go on; and when anything is wrong, one line says what and nothing changes.

Replaces what is in /certs and writes /config/rattle.conf and /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm --init --network none --sysctl=net.ipv4.ip_unprivileged_port_start=1024 -v "$PWD":/t:ro -v CERTDIR:/certs rattle-web-check:3237c14 \
    python3 /t/tests/new_certs.py /t/out/tlsweb
"""
import hashlib, os, re, shutil, signal, socket, ssl, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from h2_php import H2

BIN = sys.argv[1]
assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"
fail, T0 = 0, time.monotonic()
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:400], "(%.0f s)" % (time.monotonic() - T0), flush=True)
    fail |= not ok

def write(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(b)
def pair(d, cn, kind="ec"):
    """A new key and certificate in folder d; what the certificate is."""
    os.makedirs(d, exist_ok=True); k, c = d + "/privkey.pem", d + "/fullchain.pem"
    how = ["EC", "-pkeyopt", "ec_paramgen_curve:P-256"] if kind == "ec" else ["RSA", "-pkeyopt", "rsa_keygen_bits:2048"]
    subprocess.run(["openssl", "genpkey", "-algorithm", *how, "-out", k], check=True, capture_output=True)
    subprocess.run(["openssl", "req", "-x509", "-new", "-key", k, "-days", "2", "-subj", "/CN=" + cn, "-out", c], check=True, capture_output=True)
    with open(c) as f: return ssl.PEM_cert_to_DER_cert(f.read())

BIG = bytes(range(256)) * 40000
shutil.rmtree("/srv", ignore_errors=True)
write("/srv/site/index.html", b"default\n"); write("/srv/a/index.html", b"a\n"); write("/srv/b/index.html", b"b\n"); write("/srv/site/big.bin", BIG)
CONF = b"root /srv/site\ncounters off\nhost a.example.com\nroot /srv/a\ncert /srv/certs/a\nhost b.example.org\nroot /srv/b\ncert /srv/certs/b\n"
write("/config/rattle.conf", CONF)
if os.path.exists("/certs/ticketkey"): os.remove("/certs/ticketkey")
OLD = {None: pair("/certs", "localhost"), "a.example.com": pair("/srv/certs/a", "a.example.com"), "b.example.org": pair("/srv/certs/b", "b.example.org")}

NEW, STAY = b"tlsweb: new certificates\n", b"tlsweb: the old certificates stay\n"
srv = subprocess.Popen([BIN], stderr=subprocess.PIPE); said = b""
def read():
    global said
    while d := os.read(srv.stderr.fileno(), 65536): said += d
reader = threading.Thread(target=read); reader.start()
for _ in range(200):
    try: socket.create_connection(("127.0.0.1", 8443), timeout=5).close(); break
    except OSError: time.sleep(.05)
def hup():
    """HUP: what the server says of it."""
    n = len(said); srv.send_signal(signal.SIGHUP)
    for _ in range(100):
        time.sleep(.05)
        if said[n:].endswith((NEW, STAY)): break
    return said[n:]

def ctx():
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE; return c
def tls(sni=None, c=None, session=None):
    return (c or ctx()).wrap_socket(socket.create_connection(("127.0.0.1", 8443), timeout=20), server_hostname=sni, session=session)
def cert(sni):
    with tls(sni) as t: return t.getpeercert(binary_form=True)
def certs(): return {n: cert(n) for n in OLD}
def get(t, path="/", host="localhost"):
    t.sendall(("GET %s HTTP/1.1\r\nHost: %s\r\n\r\n" % (path, host)).encode()); b = b""
    while b"\r\n\r\n" not in b or len(b.split(b"\r\n\r\n", 1)[1]) < int(re.search(rb"\r\nContent-Length: (\d+)", b)[1]):
        d = t.recv(65536)
        if not d: break
        b += d
    return b.split(b"\r\n\r\n", 1)[1]
class Half:
    """A handshake by hand, so that it can wait at any point."""
    def __init__(self, sni):
        self.i, self.o = ssl.MemoryBIO(), ssl.MemoryBIO(); self.t = ctx().wrap_bio(self.i, self.o, server_hostname=sni)
        self.s = socket.create_connection(("127.0.0.1", 8443), timeout=20); self.go()
    def go(self):
        try: self.t.do_handshake(); return True
        except ssl.SSLWantReadError: return False
    def finish(self):
        while not self.go(): self.s.sendall(self.o.read()); self.i.write(self.s.recv(65536))
        self.s.sendall(self.o.read())
        self.t.write(b"GET / HTTP/1.1\r\nHost: a.example.com\r\nConnection: close\r\n\r\n"); self.s.sendall(self.o.read()); b = b""
        while d := self.s.recv(65536):
            self.i.write(d)
            try:
                while x := self.t.read(65536): b += x
            except (ssl.SSLWantReadError, ssl.SSLZeroReturnError): pass
        return self.t.getpeercert(binary_form=True), b[-2:]

check("the pairs of the start", certs() == OLD)

# ---- new pairs, while connections are open ----
one = tls("a.example.com"); get(one, host="a.example.com"); two = H2(); two.ask("/", host="localhost")
load = tls(); load.sendall(b"GET /big.bin HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"); got = load.recv(4096)
early = Half("a.example.com"); hello = early.o.read(); early.s.sendall(hello[:100])           # half a ClientHello before the change
late = Half("a.example.com"); late.s.sendall(late.o.read()); time.sleep(.3); first = late.s.recv(65536)  # the server's part of the handshake before it
first_of = dict(OLD)
OLD = {None: pair("/certs", "localhost"), "a.example.com": pair("/srv/certs/a", "a.example.com"), "b.example.org": OLD["b.example.org"]}
check("new files alone change nothing", certs() == first_of)
w = hup(); check("HUP: one line, new certificates", w == NEW, w)
check("new connections get the new pairs, and the site that has no new one its own", certs() == OLD)
check("an open HTTP/1.1 connection goes on", get(one, host="a.example.com") == b"a\n" and one.getpeercert(binary_form=True) == first_of["a.example.com"])
r = two.ask("/", host="localhost"); check("an open HTTP/2 connection goes on", r.code == 200 and r.body == b"default\n", r.code)
while d := load.recv(65536): got += d
check("a download goes on to its end, unchanged", got.split(b"\r\n\r\n", 1)[1] == BIG, len(got))
early.s.sendall(hello[100:]); c, b = early.finish(); check("half a ClientHello before HUP: the new pair", c == OLD["a.example.com"] and b == b"a\n", b)
late.i.write(first); c, b = late.finish(); check("the server's part before HUP: the old pair to the end", c == first_of["a.example.com"] and b == b"a\n", b)

# ---- anything wrong: nothing changes ----
def bad(name, f, line):
    """Break something, HUP, put it back."""
    for d in ("/certs", "/srv/certs/a"): shutil.rmtree(d + ".kept", ignore_errors=True); shutil.copytree(d, d + ".kept")
    fresh = pair("/srv/certs/b", "b.example.org"); f(); w = hup()
    check(name + ": one message, and that the old ones stay", w.endswith(STAY) and w.count(b"\n") == 2 and line in w and NEW not in w, w)
    check(name + ": every site keeps its pair", certs() == OLD)
    for d in ("/certs", "/srv/certs/a"):
        for x in os.listdir(d): os.remove(d + "/" + x)
        for x in os.listdir(d + ".kept"): shutil.copy(d + ".kept/" + x, d)
    return fresh
SITE, DEFAULT = b"rattle.conf:5: cert", b"/certs: expected"
bad("a site's certificate is gone", lambda: os.remove("/srv/certs/a/fullchain.pem"), SITE)
bad("a site's key is half written", lambda: write("/srv/certs/a/privkey.pem", open("/srv/certs/a/privkey.pem", "rb").read()[:90]), SITE)
bad("a site has an RSA key", lambda: pair("/srv/certs/a", "a.example.com", "rsa"), SITE)
bad("a site has a certificate for another key", lambda: shutil.copy("/srv/certs/b/fullchain.pem", "/srv/certs/a/fullchain.pem"), SITE)
bad("the default key is new and its certificate is not", lambda: shutil.copy("/srv/certs/b/privkey.pem", "/certs/privkey.pem"), DEFAULT)
bad("the default certificate is empty", lambda: write("/certs/fullchain.pem", b""), DEFAULT)
bad("the default key is gone", lambda: os.remove("/certs/privkey.pem"), b"a site would lose its certificate")
fresh = bad("a ticket key of 5 bytes", lambda: write("/certs/ticketkey", b"short"), DEFAULT)
r = two.ask("/", host="localhost"); check("the HTTP/2 connection goes on through all that", r.code == 200, r.code); two.t.close()
OLD["b.example.org"] = fresh; w = hup(); check("put right: the new pairs are used", w == NEW and certs() == OLD, w)

# ---- tickets ----
def ticket(c):
    with tls(None, c) as t: get(t); return t.session
def resumes(c, x):
    with tls(None, c, x) as t: return get(t) == b"default\n" and t.session_reused
write("/certs/ticketkey", b"k" * 32); w = hup(); c = ctx(); x = ticket(c); check("a ticket key put there is used", w == NEW and resumes(c, x), w)
OLD[None] = pair("/certs", "localhost"); w = hup(); check("its tickets outlive a new certificate key", w == NEW and resumes(c, x), w)
write("/certs/ticketkey", b"n" * 32 + b"k" * 32); w = hup(); check("and one change of the ticket key", w == NEW and resumes(c, x), w)
x2 = ticket(c); write("/certs/ticketkey", b"m" * 32 + b"n" * 32); w = hup()
check("not two; the connection is made without it", w == NEW and resumes(c, x) is False and get(tls()) == b"default\n", w)
check("a ticket of the key before is still good", resumes(c, x2))

# ---- what HUP is not ----
write("/config/rattle.conf", CONF.replace(b"/srv/a\n", b"/srv/b\n") + b"nonsense\n"); w = hup()
with tls("a.example.com") as t: check("rattle.conf is not read again", w == NEW and get(t, host="a.example.com") == b"a\n", w)
n = len(said); srv.send_signal(signal.SIGHUP); srv.send_signal(signal.SIGUSR1); time.sleep(.5)
check("HUP and USR1 together: both are done", said[n:].count(NEW) == 1 and said[n:].count(b" | since start:") == 1, said[n:])

# ---- a thousand times ----
def held(): return len(os.listdir("/proc/%d/fd" % srv.pid)), int(re.search(r"VmRSS:\s+(\d+)", open("/proc/%d/status" % srv.pid).read())[1])
one.close()  # idle, it would reach its time limit on a slow machine
for _ in range(20): hup()
time.sleep(.3); f0, m0 = held(); n = said.count(NEW); t0 = time.monotonic()
end = time.monotonic() + 60
while said.count(NEW) < n + 1000 and time.monotonic() < end: srv.send_signal(signal.SIGHUP); time.sleep(.002)
took = time.monotonic() - t0; time.sleep(.5); f1, m1 = held()
print("     %.1f ms for one change of 3 pairs" % took)
check("a thousand changes: no file left open, no memory kept", said.count(NEW) >= n + 1000 and f1 == f0 and m1 - m0 < 512, (said.count(NEW) - n, f0, f1, m0, m1))
check("and the pairs are still the right ones", certs() == OLD)

# ---- while stopping ----
one = tls("a.example.com"); get(one, host="a.example.com"); one.sendall(b"GET / HTTP/1.1\r\n"); time.sleep(.2); srv.send_signal(signal.SIGTERM); time.sleep(.3); w = hup()
check("HUP while stopping: still in progress", w == NEW and srv.poll() is None, w)
one.sendall(b"Host: a.example.com\r\n\r\n"); b = one.recv(65536); check("and the last request is answered", b.startswith(b"HTTP/1.1 200"), b[:80])
rc = srv.wait(40); reader.join(5); check("then the end, status 0", rc == 0, rc)
sys.exit(fail)
