"""The logs' files (LOG-PLAN.md, phase 2): made at the start, 0640, always written at their end; each file once, whatever number of sites name it; opened
again on HUP, or the old one kept; what stops the start; and a standard error that nobody reads no longer holds the server up.

Writes /config/rattle.conf and folders under /srv and /logs, so run it only in a throwaway container, as release.sh does:
  docker run --rm --init --network none --sysctl=net.ipv4.ip_unprivileged_port_start=1024 -v "$PWD":/t:ro -v CERTDIR:/certs rattle-web-check:3237c14 \
    python3 /t/tests/logs.py /t/out/tlsweb
"""
import fcntl, os, re, shutil, signal, socket, ssl, stat, subprocess, sys, threading, time

BIN = sys.argv[1]
assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"
fail, T0 = 0, time.monotonic()
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:400], "(%.0f s)" % (time.monotonic() - T0), flush=True)
    fail |= not ok

LINE = re.compile(rb"tlsweb: open \d+, [^\n]*, log lines lost (\d+)\n")
NEW = b"tlsweb: new certificates\n"
def kept(p): return b"tlsweb: the log cannot be opened again, the old file stays in use: %s\n" % p.encode()
def write(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(b)
def conf(s): write("/config/rattle.conf", s.encode())
def reset():
    for d in ("/srv", "/logs"): shutil.rmtree(d, ignore_errors=True)
    os.makedirs("/logs"); write("/srv/site/index.html", b"default\n"); write("/srv/a/index.html", b"a\n"); write("/srv/b/index.html", b"b\n")
X = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); X.check_hostname = False; X.verify_mode = ssl.CERT_NONE
def get(host="localhost"):
    with X.wrap_socket(socket.create_connection(("127.0.0.1", 8443), timeout=10), server_hostname=host) as t:
        t.sendall(b"GET / HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n" % host.encode()); b = b""
        while d := t.recv(65536): b += d
    return b.rsplit(b"\r\n\r\n", 1)[-1]

class Server:
    def __init__(self, s, read=True, size=None, umask=0o022, **kw):
        conf(s); self.said = b""; r, w = os.pipe(); self.r = r
        if size: fcntl.fcntl(w, 1031, size)  # F_SETPIPE_SZ
        old = os.umask(umask); self.p = subprocess.Popen([BIN], stderr=w, **kw); os.umask(old); os.close(w); self.t = None
        if read: self.t = threading.Thread(target=self.read); self.t.start()
        for _ in range(200):
            try: socket.create_connection(("127.0.0.1", 8443), timeout=5).close(); time.sleep(.2); return
            except OSError: time.sleep(.05)
            if self.p.poll() is not None: break
        raise SystemExit("FAIL server did not listen: %s" % self.said)
    def read(self):
        while d := os.read(self.r, 65536): self.said += d
    def files(self):
        """Descriptor -> (path, flags) of every file open for writing beneath /logs."""
        out = {}
        for n in os.listdir("/proc/%d/fd" % self.p.pid):
            try: to = os.readlink("/proc/%d/fd/%s" % (self.p.pid, n)); f = open("/proc/%d/fdinfo/%s" % (self.p.pid, n)).read()
            except OSError: continue
            if to.startswith("/logs"): out[int(n)] = (to, int(re.search(r"flags:\s+(\d+)", f)[1], 8))
        return out
    def paths(self): return sorted(p for p, _ in self.files().values())
    def hup(self):
        n = len(self.said); self.p.send_signal(signal.SIGHUP)
        for _ in range(100):
            time.sleep(.05)
            if NEW in self.said[n:]: break
        return self.said[n:]
    def stop(self):
        self.p.send_signal(signal.SIGTERM); rc = self.p.wait(40)
        if self.t: self.t.join(5)
        os.close(self.r); return rc

HEAD = "root /srv/site\ncounters off\n"

# ---- the files of the start ----
reset(); s = Server(HEAD); check("no log line: no file", s.paths() == [] and os.listdir("/logs") == [], s.files()); check("and it serves", get() == b"default\n"); check("status 0", s.stop() == 0)
write("/logs/old.log", b"yesterday\n"); os.chmod("/logs/old.log", 0o600)
s = Server(HEAD + "log /logs/all.log\nhost a.example.com\nroot /srv/a\nlog /logs/a.log\nhost b.example.com\nroot /srv/b\nlog off\nhost c.example.com\nroot /srv/b\nlog /logs/all.log\n"
           "host d.example.com\nroot /srv/b\nlog /logs/old.log\nlog_query off\n", umask=0)
check("each file that a site names is open once", s.paths() == ["/logs/a.log", "/logs/all.log", "/logs/old.log"], s.files())
f = s.files().values(); W = os.O_WRONLY | os.O_APPEND | os.O_NONBLOCK
check("for writing only, at the end, never waiting", all(x & (os.O_ACCMODE | os.O_APPEND | os.O_NONBLOCK) == W for _, x in f), f)
check("not for a program it would start", all(x & os.O_CLOEXEC for _, x in f), f)
m = [stat.S_IMODE(os.stat("/logs/" + n).st_mode) for n in ("all.log", "a.log", "old.log")]; check("new ones are 0640, an old one keeps its mode", m == [0o640, 0o640, 0o600], list(map(oct, m)))
check("an old file keeps what it has", open("/logs/old.log", "rb").read() == b"yesterday\n")
check("the sites answer", (get(), get("a.example.com"), get("d.example.com")) == (b"default\n", b"a\n", b"b\n")); check("nothing is said of it", s.said == b"", s.said)

# ---- HUP ----
os.rename("/logs/all.log", "/logs/all.log.1"); before = s.files(); said = s.hup()
check("HUP after a rename: the path is a new file", s.paths() == ["/logs/a.log", "/logs/all.log", "/logs/old.log"] and os.path.exists("/logs/all.log"), s.files())
check("as many descriptors as before", len(s.files()) == len(before), (before, s.files())); check("only the certificates are said", said == NEW, said)
n = len(os.listdir("/proc/%d/fd" % s.p.pid)); [s.hup() for _ in range(20)]; k = len(os.listdir("/proc/%d/fd" % s.p.pid)); check("twenty more leave no descriptor behind", n == k, (n, k))
os.rename("/logs/a.log", "/logs/a.log.1"); os.mkdir("/logs/a.log"); said = s.hup()
check("a path that cannot be opened: a line says so", said == kept("/logs/a.log") + NEW, said); check("the old file stays in use", s.paths() == ["/logs/a.log.1", "/logs/all.log", "/logs/old.log"], s.files())
check("and it serves", get("a.example.com") == b"a\n"); os.rmdir("/logs/a.log"); said = s.hup(); check("the next HUP opens it", said == NEW and s.paths() == ["/logs/a.log", "/logs/all.log", "/logs/old.log"], (said, s.files()))
z = {x: open("/logs/" + x, "rb").read().count(b"\n") for x in ("all.log", "a.log", "all.log.1", "a.log.1")}; check("each request is in the file of its time", z == {"all.log": 0, "a.log": 0, "all.log.1": 1, "a.log.1": 2}, z); check("status 0", s.stop() == 0)

# ---- the standard output ----
r, w = os.pipe(); s = Server(HEAD + "log stdout\n", stdout=w); os.close(w); check("log stdout opens no file", s.paths() == [], s.files()); said = s.hup(); check("nor on HUP", said == NEW and s.paths() == [], said)
check("status 0", s.stop() == 0); check("nothing is written without a request", os.read(r, 10) == b""); os.close(r)
os.mkfifo("/logs/pipe"); r = os.open("/logs/pipe", os.O_RDONLY | os.O_NONBLOCK); s = Server(HEAD + "log /logs/pipe\n"); check("a named pipe with a reader is good", s.paths() == ["/logs/pipe"], s.files())
os.close(r); said = s.hup(); check("without one HUP does not wait", said == kept("/logs/pipe") + NEW and get() == b"default\n", said); check("status 0", s.stop() == 0)

# ---- a standard error that nobody reads ----
s = Server(HEAD, read=False, size=8192)
for _ in range(60): s.p.send_signal(signal.SIGUSR1); time.sleep(.02)
check("sixty lines of counters into a full pipe: it serves", get() == b"default\n")
s.p.send_signal(signal.SIGHUP); time.sleep(.5); check("HUP too", get() == b"default\n")
b = os.read(s.r, 65536); check("what fitted is whole lines", 10 <= len(LINE.findall(b)) < 60 and LINE.sub(b"", b) == b"", b[-300:])
s.p.send_signal(signal.SIGUSR1); time.sleep(.3); b = os.read(s.r, 65536); check("once it is read again, lines come again", LINE.fullmatch(b) and LINE.fullmatch(b)[1] == b"0", b)
for _ in range(60): s.p.send_signal(signal.SIGUSR1); time.sleep(.01)
check("and a stop does not wait for a reader", s.stop() == 0)

# ---- what stops the start ----
def no(name, text, why, line):
    conf(text); r = subprocess.run([BIN], stderr=subprocess.PIPE, timeout=10); want = b"rattle.conf:%d: %s\n" % (line, why)
    check("refused: " + name, r.returncode == 27 and r.stderr == want, (r.returncode, r.stderr))
P, Q, IN, NO = b"log: off, stdout, or the file as an absolute path of plain names", b"log_query: on or off", b"log: the file is in a folder that a site serves", b"log: the file cannot be opened"
no("no such folder", HEAD + "log /nowhere/a.log\n", NO, 3); os.mkdir("/logs/dir"); no("a folder", HEAD + "log /logs/dir\n", NO, 3); no("a pipe without a reader", HEAD + "log /logs/pipe\n", NO, 3)
no("the second file, its own line", HEAD + "log /logs/one.log\nhost a.example.com\nroot /srv/a\nlog /nowhere/a.log\n", NO, 6)
no("in the default site's folder", HEAD + "log /srv/site/a.log\n", IN, 3); check("which was not made", not os.path.exists("/srv/site/a.log"))
no("in another site's folder", HEAD + "log /srv/a/logs/a.log\nhost a.example.com\nroot /srv/a\n", IN, 3)
no("in a location's folder", HEAD + "location /x /logs\nlog /logs/a.log\n", IN, 4)
no("not a path", HEAD + "log access.log\n", P, 3); no("a path with ..", HEAD + "log /logs/../a.log\n", P, 3); no("without a value", HEAD + "log\n", P, 3)
no("twice", HEAD + "log off\nlog stdout\n", b"log: given twice in a site", 4); no("log_query maybe", HEAD + "log_query maybe\n", Q, 3)
no("log_query twice", HEAD + "log_query on\nlog_query off\n", b"log_query: given twice in a site", 4)
s = Server(HEAD + "log /srv/site2.log\n"); check("beside a site's folder is fine", os.path.exists("/srv/site2.log")); check("status 0", s.stop() == 0)
os.remove("/config/rattle.conf")
sys.stdout.flush(); os._exit(int(fail))
