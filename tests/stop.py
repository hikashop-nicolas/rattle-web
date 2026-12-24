"""A clean stop (RUNNING-PLAN.md, phase 1), tlsweb and port80: TERM and INT, idle connections end at once, a download, an upload and
PHP go on to their end, new connections meanwhile go nowhere or to another copy, and the limit cuts what is left, visibly.

Writes /config/rattle.conf and folders under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm --init --network none --sysctl=net.ipv4.ip_unprivileged_port_start=1024 -v "$PWD":/t:ro -v CERTDIR:/certs rattle-web-check:3237c14 \
    python3 /t/tests/stop.py /t/out/tlsweb /t/out/port80
"""
import os, signal, socket, ssl, struct, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import access_cases as C
from h2_php import H2 as Line

BIN, P80 = sys.argv[1:3]
fail, T0 = 0, time.monotonic()
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:300], "(%.0f s)" % (time.monotonic() - T0), flush=True)
    fail |= not ok

def ctx(proto):
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
    c.set_alpn_protocols([proto]); return c
H1, H2 = ctx("http/1.1"), ctx("h2")

def start(b=BIN, port=8443):
    p = subprocess.Popen([b], stderr=subprocess.PIPE)
    for _ in range(200):
        try: socket.create_connection(("127.0.0.1", port), timeout=5).close(); time.sleep(.2); return p
        except OSError: time.sleep(.05)
        if p.poll() is not None: break
    raise SystemExit("FAIL server did not listen")

def tcp(rcv=None, port=8443):
    s = socket.socket(); s.settimeout(40)
    if rcv: s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcv)
    s.connect(("127.0.0.1", port)); return s
def tls(c=H1, rcv=None): return c.wrap_socket(tcp(rcv), server_hostname="localhost")

def head(t):
    b = b""
    while b"\r\n\r\n" not in b:
        d = t.recv(4096)
        if not d: break
        b += d
    h, _, r = b.partition(b"\r\n\r\n"); return h, r
def all_of(t, b=b""):
    """All that comes, and whether the TLS end was said (close_notify)."""
    try:
        while d := t.recv(65536): b += d
        return b, True
    except (ssl.SSLError, OSError): return b, False
def idle(c=H1):
    """A connection that got one whole reply and waits."""
    t = tls(c)
    if c is H1:
        t.sendall(b"GET /hello.txt HTTP/1.1\r\nHost: localhost\r\n\r\n"); h, r = head(t)
        while len(r) < 6: r += t.recv(4096)
    else:
        t.sendall(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n" + b"\0\0\0\4\0\0\0\0\0"); time.sleep(.2); t.recv(4096)
        t.sendall(b"\0\0\0\4\1\0\0\0\0"); time.sleep(.2)
    return t
def ended(p, limit):
    t0 = time.monotonic()
    try: p.wait(limit)
    except subprocess.TimeoutExpired: return None
    return time.monotonic() - t0
def refused(port=8443):
    try: tcp(port=port).close(); return False
    except ConnectionRefusedError: return True

class Slow(C.Fpm):
    """PHP that takes 3 seconds."""
    def out(self, p): time.sleep(3); return super().out(p)

C.setup(); fpm = Slow(); C.conf(C.HEAD)
SIZE = 30 << 20; big = os.urandom(1 << 20) * 30
with open("/srv/site/big.bin", "wb") as f: f.write(big)
GET = b"GET /big.bin HTTP/1.1\r\nHost: localhost\r\n\r\n"

# ---- nothing to wait for ----
for sig in (signal.SIGTERM, signal.SIGINT):
    p = start(); p.send_signal(sig); t = ended(p, 8)
    check("%s with no connection ends within 2 s, status 0" % sig.name, t is not None and t < 2 and p.returncode == 0, (t, p.returncode))
p = start(); a = [idle(), idle(), idle(H2)]; time.sleep(3); p.send_signal(signal.SIGTERM); t = ended(p, 8)
check("idle HTTP/1.1 and HTTP/2 connections do not hold it", t is not None and t < 2 and p.returncode == 0, (t, p.returncode))
for i, c in enumerate(a): b, said = all_of(c); check("idle connection %d ends with close_notify, and nothing else for HTTP/1.1" % i, said and (i == 2 or b == b""), (b, said))

# ---- requests in progress ----
p = start(); still = idle(); time.sleep(3); d = tls(rcv=65536); d.sendall(GET); h, r = head(d)
u = tls(); body = b"x" * 40000
u.sendall(b"POST /index.php HTTP/1.1\r\nHost: localhost\r\nContent-Length: 40000\r\n\r\n" + body[:20000])
q = tls(); q.sendall(b"GET /index.php HTTP/1.1\r\nHost: localhost\r\n\r\n"); time.sleep(.3)
young = tls(); time.sleep(.3); p.send_signal(signal.SIGTERM); time.sleep(.5)
check("the door is shut half a second later", refused()); check("while requests go on", p.poll() is None)
check("an idle connection is gone already", all_of(still) == (b"", True))
young.sendall(b"GET /hello.txt HTTP/1.1\r\nHost: localhost\r\n\r\n"); check("a new connection's first request is answered", head(young)[0].startswith(b"HTTP/1.1 200"))
time.sleep(1); u.sendall(body[20000:])
ha, _ = head(u); check("an upload goes on to its reply", ha.startswith(b"HTTP/1.1 200"), ha)
hq, _ = head(q); check("PHP that takes 3 s answers", hq.startswith(b"HTTP/1.1 200"), hq)
while len(r) < SIZE:
    x = d.recv(65536)
    if not x: break
    r += x
check("a download goes on to its last byte", h.startswith(b"HTTP/1.1 200") and r == big, (h, len(r)))
t = ended(p, 8); check("then it ends, status 0", t is not None and t < 3 and p.returncode == 0, (t, p.returncode))
for c in (d, u, q, young): c.close()

# ---- clients that ask again and again on one connection ----
p = start(); h1, h2, n, bad = idle(), Line(), 0, []; t0 = time.monotonic() + 2.5; sent = False; on = [True, True]
while any(on) and time.monotonic() - t0 < 12:
    if not sent and time.monotonic() >= t0: p.send_signal(signal.SIGTERM); sent = True; n = 0; t0 = time.monotonic()
    if on[0]:
        try:
            h1.sendall(b"GET /hello.txt HTTP/1.1\r\nHost: localhost\r\n\r\n"); b, r = head(h1)
            while b and len(r) < 6: r += h1.recv(4096) or b"cut..."
        except OSError: b = b""
        if not b: on[0] = False
        elif not b.startswith(b"HTTP/1.1 200"): bad.append(b)
    if on[1]:
        try: r = h2.ask("/hello.txt")
        except OSError: r = None
        if r and r.code == 200 and r.end: n += 1
        else: on[1] = False; r and r.code and bad.append(r)
    time.sleep(.2)
t = ended(p, 25); check("clients that ask five times a second do not hold it: 2 to 5 s", t is not None and time.monotonic() - t0 < 6 and p.returncode == 0 and n >= 5, (t, time.monotonic() - t0, n))
check("no reply was cut, and HTTP/2 was told (GOAWAY)", not bad and h2.goaway is not None, (bad[:2], h2.goaway))

# ---- two copies, one restarted (guide: one at a time) ----
p, o = start(), start(); lost = []; run = [True]
def visitor():
    while run[0]:
        try:
            with tls() as c: c.sendall(b"GET /hello.txt HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"); b, _ = all_of(c); b.endswith(b"hello\n") or lost.append(b)
        except OSError as e: lost.append(e)
ts = [threading.Thread(target=visitor) for _ in range(4)]; [x.start() for x in ts]
time.sleep(1); p.send_signal(signal.SIGTERM); t = ended(p, 8); time.sleep(1); run[0] = False; [x.join() for x in ts]
check("one of two copies stops", t is not None and p.returncode == 0, (t, p.returncode)); check("the other serves", not refused())
print("INFO visitors lost during it:", len(lost), lost[:2]); check("at most a few visitors on their way in are lost", len(lost) <= 4, lost)

# ---- the limit: a visitor who takes a little at a time ----
d = tls(rcv=8192); d.sendall(GET); h, r = head(d); n = 0; o.send_signal(signal.SIGTERM); t0 = time.monotonic(); o.send_signal(signal.SIGTERM)
def sip():
    """A visitor who takes a little at a time."""
    global r
    try:
        while x := d.recv(1024): r += x; o.poll() is None and time.sleep(.05)
    except (ssl.SSLError, OSError): pass
x = threading.Thread(target=sip); x.start(); 

# ---- port80, while that lasts ----
w = start(P80, 8080)
s = tcp(port=8080); s.sendall(b"GET / HTTP/1.1\r\nHost: example.com\r\n"); time.sleep(.2)
w.send_signal(signal.SIGTERM); time.sleep(1.5); check("port80: the door is shut", refused(8080)); s.sendall(b"\r\n"); b = s.recv(4096)
check("port80: a request that was coming is answered", b.startswith(b"HTTP/1.1 ") and b"\r\nConnection: close\r\n" in b, b); s.close(); t = ended(w, 8)
check("port80: then it ends, status 0", t is not None and t < 3 and w.returncode == 0, (t, w.returncode))
for sig in (signal.SIGTERM, signal.SIGINT):
    w = start(P80, 8080); w.send_signal(sig); t = ended(w, 8); check("port80: %s ends it at once, status 0" % sig.name, t is not None and t < 2 and w.returncode == 0, (t, w.returncode))
w = start(P80, 8080); s = tcp(port=8080); time.sleep(.2); w.send_signal(signal.SIGTERM); t = ended(w, 12)
check("port80: a silent visitor holds it 5 s at most", t is not None and 2 < t < 7.5 and w.returncode == 0, (t, w.returncode)); s.close()

# ---- the limit is over ----
o.wait(40); t = time.monotonic() - t0
check("a download that takes too long ends the stop at its limit, about 30 s, status 0", t is not None and 27 < t < 33 and o.returncode == 0, (t, o.returncode))
x.join(20); check("and it is short of its Content-Length", b"Content-Length: %d" % SIZE in h and len(r) < SIZE, (h, len(r)))
os.remove("/config/rattle.conf")
sys.exit(fail)
