"""A day in a minute (RUNNING-PLAN.md, phase 5): two copies on one port serve new visitors, uploads to PHP, slow downloads and an HTTP/2 connection
while the certificates change and each copy is replaced, again and again. Nobody is refused, nothing arrives cut or changed.

Replaces what is in /certs and writes /config/rattle.conf and /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm --init --network none --sysctl=net.ipv4.tcp_migrate_req=1 -v "$PWD":/t:ro -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/whole_day.py /t/out/tlsweb [SECONDS]
"""
import hashlib, os, re, signal, socket, ssl, struct, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import access_cases as C
from h2_php import H2

BIN, SECS = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 50
assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"
fail, T0 = 0, time.monotonic()
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:500], "(%.0f s)" % (time.monotonic() - T0), flush=True)
    fail |= not ok

class Fpm(C.Fpm):
    """PHP that says what it was sent."""
    def one(self, c):
        def rec(t, x): return struct.pack(">BBHHBB", 1, t, 1, len(x), 0, 0) + x
        b, h, n = b"", hashlib.sha256(), 0
        try:
            while True:
                while len(b) < 8 or len(b) < 8 + int.from_bytes(b[4:6], "big") + b[6]:
                    d = c.recv(65536)
                    if not d: return
                    b += d
                t, k, pad = b[1], int.from_bytes(b[4:6], "big"), b[6]; x, b = b[8:8 + k], b[8 + k + pad:]
                if t == 5:
                    if not k: break
                    h.update(x); n += k
            c.sendall(rec(6, b"Content-Type: text/plain\r\n\r\n%d %s" % (n, h.hexdigest().encode())) + rec(6, b"") + rec(3, bytes(8)))
        except OSError: pass
        finally: c.close()

def pair():
    subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256", "-out", "/certs/privkey.pem"], check=True, capture_output=True)
    subprocess.run(["openssl", "req", "-x509", "-new", "-key", "/certs/privkey.pem", "-days", "2", "-subj", "/CN=localhost", "-out", "/certs/fullchain.pem"], check=True, capture_output=True)
    return ssl.PEM_cert_to_DER_cert(open("/certs/fullchain.pem").read())

BIG = os.urandom(1 << 20) * 12
C.setup(); open("/srv/site/big.bin", "wb").write(BIG); C.conf(C.HEAD + "connections_per_address 0\ncounters off\n"); fpm = Fpm(); good = {pair()}

class Copy:
    def __init__(self):
        self.p = subprocess.Popen([BIN], stderr=subprocess.PIPE); self.out = b""; self.r = threading.Thread(target=self.read); self.r.start()
        def inode():
            links = set()
            for f in os.listdir("/proc/%d/fd" % self.p.pid):
                try: links.add(os.readlink("/proc/%d/fd/%s" % (self.p.pid, f)))
                except FileNotFoundError: pass  # closed since it was listed
            return links
        while len([x for x in inode() if "signalfd" in x or "eventpoll" in x]) < 2: assert self.p.poll() is None, self.out; time.sleep(.02)
    def read(self):
        while d := os.read(self.p.stderr.fileno(), 65536): self.out += d
    def hup(self):
        n = self.out.count(b"\n"); self.p.send_signal(signal.SIGHUP); end = time.monotonic() + 10
        while self.out.count(b"\n") == n and time.monotonic() < end: time.sleep(.01)
        return self.out.endswith(b"tlsweb: new certificates\n")

over, bad, count, seen = threading.Event(), [], {}, set()
def note(what, ok, info=""):
    count[what] = count.get(what, 0) + 1
    if not ok: bad.append((what, "%.1f s" % (time.monotonic() - T0), info))
X = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); X.check_hostname = False; X.verify_mode = ssl.CERT_NONE; X.set_alpn_protocols(["http/1.1"])
def tls(): return X.wrap_socket(socket.create_connection(("127.0.0.1", 8443), timeout=40), server_hostname="localhost")
def whole(t, slow=0):
    b = b""
    while d := t.recv(65536):
        b += d
        if slow: time.sleep(slow)
    h, _, x = b.partition(b"\r\n\r\n"); n = re.search(rb"\r\nContent-Length: (\d+)", h)
    return int(h[9:12] or 0), x, bool(n) and int(n[1]) == len(x)
def loop(f):
    def run():
        while not over.is_set():
            try: f()
            except Exception as e: note(f.__name__, False, repr(e))
    t = threading.Thread(target=run); t.start(); return t

def visitor():
    with tls() as t:
        c = t.getpeercert(binary_form=True); seen.add(c)
        t.sendall(b"GET /hello.txt HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"); r = whole(t)
    note("visitor", r == (200, b"hello\n", True) and c in good, r)
    time.sleep(.01)
def download():
    with tls() as t:
        t.sendall(b"GET /big.bin HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"); s, x, w = whole(t, .015)
    note("download", s == 200 and w and x == BIG, (s, len(x), w))
def upload():
    x = os.urandom(1 << 20) * 5
    with tls() as t:
        t.sendall(b"POST /index.php HTTP/1.1\r\nHost: localhost\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(x))
        for i in range(0, len(x), 65536): t.sendall(x[i:i + 65536]); time.sleep(.04)
        s, b, _ = whole(t)
    note("upload", s == 200 and hashlib.sha256(x).hexdigest().encode() in b, (s, b[:80]))
line, moved = [None], [0]
def http2():
    """One connection as long as the server keeps it; a page that was not begun when it ended is asked for again on the next, as browsers do."""
    for i in range(2):
        if line[0] is None: line[0] = H2(); moved[0] += 1
        try: r = line[0].ask("/hello.txt")
        except OSError: r = None
        if r and r.code == 200 and r.end and bytes(r.body) == b"hello\n": note("http2", True); break
        if i or (r and (r.code or r.body)): note("http2", False, r)
        line[0].t.close(); line[0] = None
    time.sleep(.02)

copies = [Copy(), Copy()]
threads = [loop(f) for f in (visitor, visitor, visitor, download, download, upload, upload, http2)]
changes, ends, i, end = 0, [], 0, time.monotonic() + SECS
# Five rounds at least: a round is as long as the slowest download, and four of them can fill the time on a slow machine.
while time.monotonic() < end or (len(ends) < 5 and time.monotonic() < end + 60):
    time.sleep(2); good.add(pair()); ok = all(c.hup() for c in copies); changes += ok
    if not ok: bad.append(("change", copies[0].out[-200:], copies[1].out[-200:]))
    time.sleep(1); old = copies[i]; old.p.send_signal(signal.SIGTERM); t = time.monotonic(); rc = old.p.wait(60); old.r.join(5)
    ends.append((rc, time.monotonic() - t)); copies[i] = Copy(); i ^= 1
over.set(); [t.join(60) for t in threads]
for f, n in (("visitor", 500), ("download", 4), ("upload", 6), ("http2", 200)):
    b = [x for x in bad if x[0] == f]; check("%s: every one is served, whole" % f, not b and count.get(f, 0) >= n, (count.get(f), len(b), b[:3]))
check("every change of certificates is taken by both copies", changes >= 5 and not [x for x in bad if x[0] == "change"], (changes, bad[:2]))
check("visitors get the new certificates", len(seen) >= changes, (len(seen), changes))
check("each copy ends with status 0 within 32 seconds", len(ends) >= 5 and all(rc == 0 and t < 32 for rc, t in ends), ends)
check("the HTTP/2 connection lasts until its copy is replaced, not less", moved[0] <= len(ends) + 1, (moved, len(ends)))
print("info", count, "changes", changes, "copies replaced", len(ends), "longest end %.1f s" % max(t for _, t in ends), "HTTP/2 connections", moved[0])
for c in copies: c.p.send_signal(signal.SIGTERM)
check("the end: status 0 for both", [c.p.wait(40) for c in copies] == [0, 0])
sys.stdout.flush(); os._exit(int(fail))
