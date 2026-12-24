"""The counters (RUNNING-PLAN.md, phase 2): the line that USR1 asks for, the one every so often and the one at the end. What it says of
open connections, PHP, clients over their limit, a full table, idle ones ended to make room and those too slow; and that it holds nothing else.

Writes /config/rattle.conf and folders under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm --init --network none --sysctl=net.ipv4.ip_unprivileged_port_start=1024 -v "$PWD":/t:ro -v CERTDIR:/certs rattle-web-check:3237c14 \
    python3 /t/tests/counters.py /t/out/tlsweb
"""
import os, re, signal, socket, ssl, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import access_cases as C

BIN = sys.argv[1]
fail, T0 = 0, time.monotonic()
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:400], "(%.0f s)" % (time.monotonic() - T0), flush=True)
    fail |= not ok

LINE = re.compile(rb"tlsweb: open (\d+), at PHP (\d+), waiting for PHP (\d+) \| since start: accepted (\d+), over the limit per address (\d+), "
                  rb"no place (\d+), idle ones ended to make room (\d+), timed out (\d+)\n")
NAMES = "open php waiting accepted over noplace room late".split()

class Server:
    def __init__(self, conf):
        C.conf(C.HEAD + conf); self.out = b""
        self.p = subprocess.Popen([BIN], stderr=subprocess.PIPE)
        self.r = threading.Thread(target=self.read); self.r.start()
        for _ in range(200):
            try: socket.create_connection(("127.0.0.1", 8443), timeout=5).close(); time.sleep(.3); return
            except OSError: time.sleep(.05)
            if self.p.poll() is not None: break
        raise SystemExit("FAIL server did not listen: %s" % self.out)
    def read(self):
        while d := os.read(self.p.stderr.fileno(), 65536): self.out += d
    def ask(self):
        """USR1: the new line, as numbers."""
        n = len(self.out); self.p.send_signal(signal.SIGUSR1)
        for _ in range(60):
            time.sleep(.05)
            if self.out.endswith(b"\n") and len(self.out) > n: break
        m = LINE.fullmatch(self.out[n:]); return dict(zip(NAMES, map(int, m.groups()))) if m else self.out[n:]
    def stop(self):
        self.p.send_signal(signal.SIGTERM); self.p.wait(40); self.r.join(5); return self.p.returncode

X = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); X.check_hostname = False; X.verify_mode = ssl.CERT_NONE; X.set_alpn_protocols(["http/1.1"])
def tcp(): return socket.create_connection(("127.0.0.1", 8443), timeout=20)
def tls(): return X.wrap_socket(tcp(), server_hostname="localhost")
def get(t, path=b"/hello.txt"):
    t.sendall(b"GET " + path + b" HTTP/1.1\r\nHost: localhost\r\n\r\n"); b = b""
    while b"\r\n\r\n" not in b or len(b.split(b"\r\n\r\n", 1)[1]) < int((re.search(rb"\r\nContent-Length: (\d+)", b) or [0, 0])[1]):
        d = t.recv(65536)
        if not d: break
        b += d
    return b
def gone(s):
    try: return s.recv(1) == b""
    except OSError: return True
def has(a, **w): return isinstance(a, dict) and all(a[k] == v for k, v in w.items())

class Slow(C.Fpm):
    """PHP that takes 3 seconds."""
    def out(self, p): time.sleep(3); return super().out(p)
C.setup(); fpm = Slow()

# ---- one client, its limit ----
s = Server("connections_per_address 5\ncounters off\n"); a = s.ask()
check("a line on USR1: the one connection of the start, gone", has(a, open=0, php=0, waiting=0, accepted=1, over=0, noplace=0, room=0, late=0), a)
c = [tls() for _ in range(5)]; [get(t) for t in c]; a = s.ask(); check("five connections are open", has(a, open=5, accepted=6, over=0), a)
o = [tcp() for _ in range(3)]; check("three more are sent away", all(map(gone, o))); a = s.ask()
check("they count as accepted and as over the limit", has(a, open=5, accepted=9, over=3, noplace=0), a)
c.pop().close(); time.sleep(.3); a = s.ask(); check("one leaves: four are open, nothing else moves", has(a, open=4, accepted=9, over=3, room=0, late=0), a)
q = c[0]; q.sendall(b"GET /index.php HTTP/1.1\r\nHost: localhost\r\n\r\n"); time.sleep(.5); a = s.ask(); check("one request is at PHP", has(a, open=4, php=1, waiting=0), a)
time.sleep(3.5); a = s.ask(); check("and is not once it is answered", has(a, open=4, php=0), a)
get(c[1], b"/tlsweb:%20open%209?%0a"); s.p.send_signal(signal.SIGUSR1); s.p.send_signal(signal.SIGUSR1); a = s.ask()
check("nothing that a client sent is in a line", LINE.sub(b"", s.out) == b"", LINE.sub(b"", s.out))
n = len(s.out); time.sleep(2); check("off: no line by itself", len(s.out) == n); rc = s.stop(); check("nor at the end, status 0", len(s.out) == n and rc == 0, (rc, s.out[n:]))
[t.close() for t in c]

# ---- by itself ----
s = Server("counters 2\n"); time.sleep(7); k = s.out.count(b"\n"); check("counters 2: three or four lines in seven seconds", 3 <= k <= 4 and LINE.sub(b"", s.out) == b"", s.out)
t = tls(); get(t); rc = s.stop(); m = LINE.findall(s.out); check("the last one at the end: nothing open, two accepted", rc == 0 and m[-1][0] == b"0" and m[-1][3] == b"2", (rc, m[-1:]))
s = Server("counters 300\n"); time.sleep(3); check("the first line comes after the time, not at the start", s.out == b"", s.out); rc = s.stop()
check("a stop writes one", rc == 0 and len(LINE.findall(s.out)) == 1, s.out)

# ---- a full table, PHP's 64 places ----
s = Server("connections_per_address 0\n"); c = [tls() for _ in range(256)]; [get(t) for t in c]; a = s.ask(); check("256 are open", has(a, open=256, accepted=257, room=0, noplace=0), a)
t = tls(); check("one more is served", get(t).startswith(b"HTTP/1.1 200")); a = s.ask(); check("and an idle one ended to make room", has(a, open=256, accepted=258, room=1, noplace=0, over=0), a)
c.append(t); c = c[1:]
for t in c[:70]: t.sendall(b"GET /index.php HTTP/1.1\r\nHost: localhost\r\n\r\n")
time.sleep(1.5); a = s.ask(); check("70 requests: 64 at PHP, 6 wait", has(a, php=64, waiting=6), a)
[t.recv(10) for t in c[:70]]; a = s.ask(); check("all answered", has(a, php=0, waiting=0, late=0), a); [t.close() for t in c]; time.sleep(.5)
c = [tcp() for _ in range(256)]; time.sleep(.5); a = s.ask(); check("256 that say nothing", has(a, open=256, accepted=514), a)
t = tcp(); check("one more finds no place", gone(t)); a = s.ask(); check("and is counted so", has(a, open=256, accepted=515, noplace=1, over=0, room=1), a)
time.sleep(12); a = s.ask(); check("the silent ones are timed out", has(a, open=0, late=256, accepted=515), a)
t = tls(); get(t); time.sleep(12); a = s.ask(); check("an idle connection that reaches its end is not", has(a, late=256), a)

# ---- stderr that nobody has any more ----
s.stop(); p = subprocess.Popen([BIN], stderr=subprocess.PIPE); time.sleep(1); p.stderr.close(); p.send_signal(signal.SIGUSR1); time.sleep(.5)
check("a line that cannot be written stops nothing", p.poll() is None and get(tls()).startswith(b"HTTP/1.1 200"), p.poll()); p.terminate(); check("status 0 then", p.wait(40) == 0, p.returncode)

# ---- mistakes in the line ----
for l, why in (("counters 0", b"counters: off, or 1 to 86400 seconds"), ("counters 86401", b"counters: off, or 1 to 86400 seconds"), ("counters on", b"counters: off, or 1 to 86400 seconds"),
               ("counters 5\ncounters off", b"given twice"), ("host a.example.com\nroot /srv/site\ncounters 5", b"before the first host line")):
    C.conf(C.HEAD + l + "\n"); r = subprocess.run([BIN], stderr=subprocess.PIPE, timeout=10); check("refused: " + l.replace("\n", " | "), r.returncode == 27 and why in r.stderr, (r.returncode, r.stderr))
os.remove("/config/rattle.conf")
sys.stdout.flush(); os._exit(int(fail))
