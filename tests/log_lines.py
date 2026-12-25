"""The log's lines (LOG-PLAN.md, phases 3 and 4): one for each reply, with its site, status, bytes, seconds and what the visitor said of itself; also
for the replies that were cut, for those nobody waited for and for requests that could not be read; in the right file; and all of them when the server stops.

Writes /config/rattle.conf and folders under /srv and /logs, so run it only in a throwaway container, as release.sh does:
  docker run --rm --init --network none --sysctl=net.ipv4.ip_unprivileged_port_start=1024 -v "$PWD":/t:ro -v CERTDIR:/certs rattle-web-check:3237c14 \
    python3 /t/tests/log_lines.py /t/out/tlsweb
"""
import calendar, os, re, shutil, signal, socket, ssl, struct, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import access_cases as C
from h2_php import H2, frame

BIN = sys.argv[1]
fail, T0 = 0, time.monotonic()
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:600], "(%.0f s)" % (time.monotonic() - T0), flush=True)
    fail |= not ok

LINE = re.compile(rb'(\S+) - - \[([^\]]+)\] "([^"]*)" (\d+) (\d+) "([^"]*)" "([^"]*)" "([^"]*)" (\d+\.\d{3})( cut)?')
class L:
    def __init__(self, b):
        m = LINE.fullmatch(b); assert m, b
        self.who, self.at, self.req, self.st, self.n, self.ref, self.agent, self.site = m[1], m[2], m[3], int(m[4]), int(m[5]), m[6], m[7], m[8]
        self.s, self.cut = float(m[9]), bool(m[10])
        self.t = calendar.timegm(time.strptime(m[2].decode(), "%d/%b/%Y:%H:%M:%S +0000"))
    def __repr__(self): return repr(vars(self))
def lines(p="/logs/all.log"):
    b = open(p, "rb").read(); assert b == b"" or b.endswith(b"\n"), b[-200:]; return [L(x) for x in b.split(b"\n")[:-1]]

class Server:
    def __init__(self, conf, **kw):
        C.conf("root /srv/site\nphp /run/fpm.sock\ncounters off\n" + conf); self.p = subprocess.Popen([BIN], **kw); self.seen = {}
        for _ in range(200):
            try: socket.create_connection(("127.0.0.1", 8443), timeout=5).close(); time.sleep(.2); return
            except OSError: time.sleep(.05)
            if self.p.poll() is not None: break
        raise SystemExit("FAIL server did not listen")
    def new(self, n=1, p="/logs/all.log", wait=5):
        """The lines since the last question: n of them, and a moment for one too many. USR1: they do not wait for more."""
        k = self.seen.get(p, 0)
        for _ in range(int(wait / .05)):
            if len(lines(p)) >= k + n: break
            self.p.send_signal(signal.SIGUSR1); time.sleep(.05)
        self.p.send_signal(signal.SIGUSR1); time.sleep(.15); a = lines(p); self.seen[p] = len(a); return a[k:]
    def stop(self): self.p.send_signal(signal.SIGTERM); return self.p.wait(40)

X = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); X.check_hostname = False; X.verify_mode = ssl.CERT_NONE; X.set_alpn_protocols(["http/1.1"])
def tls(host="localhost", rcv=None, who="127.0.0.2"):
    s = socket.socket(); s.settimeout(30)
    if rcv: s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcv)
    s.bind((who, 0)); s.connect(("127.0.0.1", 8443)); return X.wrap_socket(s, server_hostname=host)
def head(path, host="localhost", method="GET", extra="", close=False):
    return ("%s %s HTTP/1.1\r\nHost: %s\r\n%s%s\r\n" % (method, path, host, extra, "Connection: close\r\n" if close else "")).encode()
def all_of(t):
    b = b""
    try:
        while d := t.recv(65536): b += d
    except OSError: pass
    return b
def page(t):
    """One reply of a connection that stays open."""
    b = b""
    while b"\r\n\r\n" not in b or len(b.split(b"\r\n\r\n", 1)[1]) < int(re.search(rb"\r\nContent-Length: (\d+)", b)[1]):
        d = t.recv(65536); assert d, b; b += d
    return b
def one(path, host="localhost", method="GET", extra="", body=b"", raw=None):
    """One request on its own connection: (status, the bytes behind the head as they came)."""
    with tls(host) as t:
        t.sendall(raw if raw is not None else head(path, host, method, extra, True) + body); b = all_of(t)
    h, _, c = b.partition(b"\r\n\r\n"); return int(h[9:12] or 0), len(c)

class Php(C.Fpm):
    """slow: a second; big: 300,000 bytes; gone: it dies before a reply; cut: in the middle of one."""
    def one(self, c): self.at.c = c; super().one(c)
    at = threading.local()
    def out(self, p):
        q = p[b"QUERY_STRING"]
        if q.startswith(b"slow"): time.sleep(1)
        if q == b"cut":
            x = b"Content-Type: text/plain\r\n\r\nhalf"; self.at.c.sendall(struct.pack(">BBHHBB", 1, 6, 1, len(x), 0, 0) + x); time.sleep(.3)
        if q in (b"gone", b"cut"): raise OSError
        return (b"Status: 404 No\r\n" if q == b"404" else b"") + super().out(p)

C.setup(); fpm = Php(); shutil.rmtree("/logs", ignore_errors=True); os.makedirs("/logs"); BIG = 30_000_000
def write(p, b): os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "wb").write(b)
ROOT = "/srv/site"
write(ROOT + "/a.txt", b"0123456789"); write(ROOT + "/big.bin", bytes(BIG)); write(ROOT + "/dir/index.html", b"dir\n"); write("/srv/a/a.txt", b"a\n"); write("/srv/b/a.txt", b"b\n")

# ---- a reply, its line ----
s = Server("log /logs/all.log\n"); check("a connection without a request has no line", s.new(0) == [])
one("/a.txt"); t = time.monotonic()
while not lines() and time.monotonic() - t < 5: time.sleep(.02)
check("a line waits for others, two seconds at most", len(s.new()) == 1 and time.monotonic() - t < 2.3, time.monotonic() - t)
one("/a.txt"); check("a stop writes those that wait", s.stop() == 0 and len(lines()) == 2, lines()); os.remove("/logs/all.log"); s = Server("log /logs/all.log\n")
r = one("/a.txt", extra="Referer: https://from.example.com/x?y=1\r\nUser-Agent: Test/1.0 (a b)\r\nCookie: secret=1\r\nAuthorization: Basic c2VjcmV0\r\n"); a = s.new()
l = a[0]; check("a file", len(a) == 1 and (l.who, l.req, l.st, l.n, l.ref, l.agent, l.site, l.cut) ==
    (b"127.0.0.2", b"GET /a.txt HTTP/1.1", 200, 10, b"https://from.example.com/x?y=1", b"Test/1.0 (a b)", b"localhost", False), a)
check("its time is now, and it took none", abs(l.t - time.time()) < 5 and l.s < .5, l); check("no cookie, no password", b"ecret" not in open("/logs/all.log", "rb").read() and b"c2Vj" not in open("/logs/all.log", "rb").read())
def same(name, got, *want):
    a = s.new(); check(name, len(a) == 1 and (a[0].st, a[0].n) == got and not a[0].cut and got[0] in want, (got, a)); return a[0] if a else None
same("no such page", one("/none"), 404); same("a folder without its /", one("/dir"), 301, 308); same("a folder", one("/dir/"), 200)
same("a part of a file", one("/a.txt", extra="Range: bytes=2-4\r\n"), 206); same("nothing new", one("/a.txt", extra="If-None-Match: *\r\n"), 304)
l = same("HEAD has no bytes", one("/a.txt", method="HEAD"), 200); check("its name is there", l.req == b"HEAD /a.txt HTTP/1.1", l)
same("a method that a file has not", one("/a.txt", method="DELETE"), 405, 501); l = same("a name of nobody", one("/a.txt", host="other.example.net"), 200, 404, 421); check("is there as it was sent", l.site == b"other.example.net", l)
same("a big file, all its bytes", one("/big.bin"), 200)

# ---- several on a connection ----
with tls() as t:
    for i in range(5): t.sendall(head("/a.txt?n=%d" % i)); page(t)
    a = s.new(5); check("five, one after the other, while it stays open", [x.req for x in a] == [b"GET /a.txt?n=%d HTTP/1.1" % i for i in range(5)] and all((x.st, x.n) == (200, 10) for x in a), a)
    t.sendall(b"".join(head("/a.txt?p=%d" % i, close=i == 29) for i in range(30))); all_of(t)
a = s.new(30); check("thirty at once, each with its line, in order", [x.req for x in a] == [b"GET /a.txt?p=%d HTTP/1.1" % i for i in range(30)], a)
time.sleep(.3); check("the end of the connection has none", s.new(0) == [])

# ---- what a visitor can put in it ----
one("/", extra='User-Agent: a"b\\c\x01\x7f\r\nReferer: ' + "r" * 3000 + "\r\n"); l = s.new()[0]
check("a quote, a backslash and control characters are written as numbers, or the request is refused", l.st == 400 or l.agent == rb"a\x22b\x5Cc\x01\x7F", l)
l = (one("/" + "x" * 5000), s.new())[1][0]; check("a long address is cut", l.req.endswith(b"...") or b"... HTTP" in l.req, l); check("a line is 4,096 bytes at most", max(map(len, open("/logs/all.log", "rb").read().split(b"\n"))) < 4096)
g = one("", raw=b"what is this\r\n\r\n"); l = s.new()[0]; check("a request that is none: 400, with its first line and no more", (g[0], l.st, l.req, l.ref, l.agent, l.site) == (400, 400, b"what is this", b"-", b"-", b"-"), (g, l))
g = one("", raw=b"\x00\x01\n\r\n\r\n"); a = s.new(1); check("nor does one of raw bytes break a line", len(a) == 1 and a[0].st == 400 and a[0].req.startswith(rb"\x00"), a)

# ---- PHP ----
l = same("a page of PHP", one("/index.php?slow"), 200); check("its second is there", 1 <= l.s < 2.5, l); same("a 404 that PHP wrote", one("/index.php?404"), 404); same("PHP dies before its reply", one("/index.php?gone"), 502)
one("/index.php?cut"); l = s.new()[0]; check("PHP dies in the middle: cut", l.st == 200 and l.cut, l)
b = b"z" * 300000; l = same("an upload", one("/index.php", method="POST", extra="Content-Length: %d\r\n" % len(b), body=b), 200); check("its method is there", l.req == b"POST /index.php HTTP/1.1", l)
with tls() as t: t.sendall(head("/index.php?slow9", method="POST", extra="Content-Length: 5\r\nExpect: 100-continue\r\n", close=True)); time.sleep(.2); t.sendall(b"hello"); g = all_of(t)
l = s.new()[0]; check("one that asked to go on first has the last status, not 100", (l.st, l.cut) == (200, False) and b" 100 " in g[:20], (l, g[:60]))
os.rename("/run/fpm.sock", "/run/away"); same("PHP is not there", one("/index.php"), 502); os.rename("/run/away", "/run/fpm.sock")

# ---- cut, and given up ----
t = tls(rcv=8192); t.sendall(head("/big.bin")); t.recv(1000); time.sleep(.3); t.close(); a = s.new(); check("a download that was cut: what left, and the mark", len(a) == 1 and a[0].st == 200 and a[0].cut and 0 < a[0].n < BIG, a)
t = tls(); t.sendall(head("/index.php?slow")); time.sleep(.3); t.close(); a = s.new(1, wait=8); check("a visitor who left before the reply: 499", len(a) == 1 and (a[0].st, a[0].n, a[0].cut) == (499, 0, True), a)
t = tls(); t.sendall(b"GET /a.txt HTTP/1.1\r\nHo"); time.sleep(.2); t.close(); time.sleep(.3); check("one that never came whole has none", s.new(0) == [])

# ---- HTTP/2: each stream has its line ----
def two(path, **k):
    with H2() as t: r = t.ask(path, **k); return r.code, len(r.body)
with H2() as t: t.rest(.2)
check("HTTP/2: a connection without a request has no line", s.new(0) == [])
r = two("/a.txt?x=1", extra=[("referer", "https://from.example.com/"), ("user-agent", "Two/2"), ("cookie", "secret=1")]); a = s.new(); l = a[0]
check("HTTP/2: a file", len(a) == 1 and (l.who, l.req, l.st, l.n, l.ref, l.agent, l.site, l.cut) ==
    (b"127.0.0.2", b"GET /a.txt?x=1 HTTP/2.0", 200, 10, b"https://from.example.com/", b"Two/2", b"localhost", False) and l.s < .5 and abs(l.t - time.time()) < 5, a)
for name, path, k, want in [("no such page", "/none", {}, 404), ("a folder without its /", "/dir", {}, 301), ("a folder", "/dir/", {}, 200), ("a part of a file", "/a.txt", {"extra": [("range", "bytes=2-4")]}, 206),
        ("nothing new", "/a.txt", {"extra": [("if-none-match", "*")]}, 304), ("HEAD", "/a.txt", {"method": "HEAD"}, 200), ("a big file", "/big.bin", {}, 200), ("a name of nobody", "/a.txt", {"host": "other.example.net"}, 421),
        ("a page of PHP", "/index.php?slow", {}, 200), ("a 404 that PHP wrote", "/index.php?404", {}, 404), ("PHP dies before its reply", "/index.php?gone", {}, 502), ("an upload", "/index.php", {"method": "POST", "body": b}, 200)]:
    l = same("HTTP/2: " + name, two(path, **k), want, *({200, 404} if want == 421 else {308} if want == 301 else ()))
    check("  its first line", l and l.req == ("%s %s HTTP/2.0" % (k.get("method", "GET"), path)).encode() and (1 if "slow" in path else 0) <= l.s < 2.5, l)
two("/index.php?cut"); l = s.new()[0]; check("HTTP/2: PHP dies in the middle: cut", l.st == 200 and l.cut, l)
with H2() as t: t.t.sendall(frame(4, 0, 0, struct.pack(">HI", 1, 100))); t.rest(.2); r = t.ask("/none")
l = s.new()[0]; check("HTTP/2: the status is read behind a table size update", (l.st, l.n) == (404, len(r.body)), (l, r))
with H2() as t:
    t.ask("/a.txt", extra=[("connection", "close")]); check("HTTP/2: a malformed request is reset: 400, cut", [(x.st, x.n, x.cut, x.req) for x in s.new()] == [(400, 0, True, b"GET /a.txt HTTP/2.0")])
    r = t.ask("/a.txt", extra=[("x-%d" % i, "y" * 10) for i in range(210)]); a = s.new(); check("HTTP/2: fields over the limit: its status, and nothing that was not kept", [(x.st, x.req, x.agent, x.cut) for x in a] == [(431, b"-", b"-", False)] and r.code == 431, (a, r))
    r = t.ask("/a.txt"); check("HTTP/2: the next one of that connection has its line", [(x.st, x.n) for x in s.new()] == [(200, 10)])
W = ["/a.txt", "/none", "/dir/", "/index.php?slow", "/index.php?404", "/big.bin"]
with H2() as t:
    q = [(p + ("&" if "?" in p else "?") + str(i), t.head(p + ("&" if "?" in p else "?") + str(i))) for i, p in enumerate(W * 10)]; t.run(lambda: all(t.st[k].over() for _, k in q)); a = s.new(60)
    check("HTTP/2: sixty at once, mixed: a line for each, with its own status and bytes", sorted((x.req, x.st, x.n, x.cut) for x in a) == sorted((("GET %s HTTP/2.0" % p).encode(), t.st[k].code, len(t.st[k].body), False) for p, k in q), a)
    check("HTTP/2: they are written while it stays open, the slow ones after the others", b"slow" in a[-1].req or b"big" in a[-1].req, a[-1])
with H2(credit=False) as t:
    k = t.head("/big.bin"); j = t.head("/index.php?slow"); t.rest(.4); t.reset(k); t.reset(j); a = s.new(2); n = len(t.st[k].body)
    check("HTTP/2: two that the client gave up: what left, and 499", sorted((x.st, x.n, x.cut) for x in a) == [(200, n, True), (499, 0, True)] and n > 0, (a, n))
    t.win = 65535; check("HTTP/2: once", s.new(0) == [])
t = H2(credit=False); k = t.head("/big.bin"); t.head("/index.php?slow"); t.rest(.3); t.t.close(); a = s.new(2); check("HTTP/2: the connection is lost with two open: both", sorted((x.st, x.cut) for x in a) == [(200, True), (499, True)], a)
with H2() as t: k = t.head("/index.php", method="POST", end=False, length=5); t.run(t.st[k].over, 40)
l = (s.new(1) or [None])[0]; check("HTTP/2: an upload to PHP that stops: reset, 500, cut", l is not None and (l.st, l.n, l.cut) == (500, 0, True) and l.s > 9, l)

# ---- many at once, a HUP between ----
N, errs = 12, []
def many(i):
    try:
        with tls(who="127.0.0.%d" % (10 + i)) as t:
            for j in range(50): t.sendall(head("/a.txt?%d.%d" % (i, j))); page(t)
    except Exception as e: errs.append(e)
q = [threading.Thread(target=many, args=(i,)) for i in range(N)]; [x.start() for x in q]; time.sleep(.1); os.rename("/logs/all.log", "/logs/all.1"); s.p.send_signal(signal.SIGHUP); [x.join() for x in q]; time.sleep(.4)
a = [x for p in ("/logs/all.1", "/logs/all.log") for x in lines(p)][s.seen["/logs/all.log"]:]; w = {(b"127.0.0.%d" % (10 + i), b"GET /a.txt?%d.%d HTTP/1.1" % (i, j)) for i in range(N) for j in range(50)}
check("600 requests on 12 connections while the file is renamed: 600 lines", not errs and len(a) == len(w) and {(x.who, x.req) for x in a} == w, (errs, len(a)))
s.seen["/logs/all.log"] = len(lines())
u = H2(); k = u.head("/index.php?slow2"); t = tls(); t.sendall(head("/index.php?slow")); time.sleep(.3); s.p.send_signal(signal.SIGTERM); g = all_of(t); check("a stop: the page that was on its way is served", g[9:12] == b"200", g[:80]); u.run(u.st[k].over); check("over HTTP/2 too", u.st[k].code == 200); u.t.close(); check("status 0", s.p.wait(40) == 0)
a = s.new(2); check("and each has its line", len(a) == 2 and all(x.st == 200 and not x.cut for x in a), a)

# ---- files of their own, and what is left out ----
for p in ("all.log", "all.1"): os.remove("/logs/" + p)
s = Server("log /logs/all.log\nhost a.example.com\nroot /srv/a\nlog /logs/a.log\nlog_query off\nhost b.example.com\nroot /srv/b\nlog off\n")
one("/a.txt?x=1"); one("/a.txt?key=2", "a.example.com", extra="Referer: https://a.example.com/reset?key=3\r\n"); one("/a.txt?key=4", "b.example.com"); two("/a.txt?key=5", host="b.example.com"); a, b = s.new(), s.new(p="/logs/a.log")
check("each site in its own file, one in none", [x.site for x in a] == [b"localhost"] and [x.site for x in b] == [b"a.example.com"], (a, b))
check("log_query off: neither of the two addresses has it", b[0].req == b"GET /a.txt HTTP/1.1" and b[0].ref == b"https://a.example.com/reset" and a[0].req == b"GET /a.txt?x=1 HTTP/1.1", (a, b))
two("/a.txt?key=6", host="a.example.com", extra=[("referer", "https://a.example.com/reset?key=7")]); b = s.new(p="/logs/a.log"); check("HTTP/2: the same", [(x.req, x.ref, x.site) for x in b] == [(b"GET /a.txt HTTP/2.0", b"https://a.example.com/reset", b"a.example.com")], b); check("status 0", s.stop() == 0)
r, w = os.pipe(); s = Server("log stdout\n", stdout=w, stderr=subprocess.PIPE); os.close(w); one("/a.txt"); time.sleep(.2); b = os.read(r, 65536); check("on the standard output", L(b[:-1]).st == 200 and b.endswith(b"\n"), b)
def flood(n):
    with tls() as t:
        for _ in range(n): t.sendall(head("/a.txt?" + "x" * 1500)); page(t)
flood(200); check("nobody reads it: the pages still come", one("/a.txt")[0] == 200); os.set_blocking(r, False); b, n = b"", 201
for _ in range(60):
    try: b += os.read(r, 1 << 20)
    except BlockingIOError: pass
    time.sleep(.05); one("/a.txt"); n += 1
s.p.send_signal(signal.SIGUSR1); s.p.stderr.readline(); time.sleep(.3)
try: b += os.read(r, 1 << 20)
except BlockingIOError: pass
s.p.send_signal(signal.SIGUSR1); lost = int(re.search(rb"log lines lost (\d+)\n", s.p.stderr.readline())[1]); got = len([L(x) for x in b.split(b"\n")[:-1]])
check("then it is read: whole lines, and those that are missing were counted", b.endswith(b"\n") and got > 20 and lost > 100 and got + lost == n, (got, lost, n))
flood(200); check("a stop does not wait for a reader", s.stop() == 0); os.close(r)
s = Server(""); one("/a.txt"); two("/a.txt"); check("no log line: no line", s.stop() == 0 and not os.path.exists("/logs/off")); os.remove("/config/rattle.conf")
sys.stdout.flush(); os._exit(int(fail))
