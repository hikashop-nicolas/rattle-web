"""A day of the log (LOG-PLAN.md phase 5): two copies of tlsweb share the port and the files while visitors come over HTTP/1.1 and HTTP/2, the files
are renamed as logrotate does it, and each copy stops and starts again. Each reply that a visitor got has exactly one line. Then requests that try to forge one.

Writes /config/rattle.conf and folders under /srv and /logs, so run it only in a throwaway container, as release.sh does:
  docker run --rm --init --network none --sysctl=net.ipv4.ip_unprivileged_port_start=1024 -v "$PWD":/t:ro -v CERTDIR:/certs rattle-web-check:3237c14 \
    python3 /t/tests/log_day.py /t/out/tlsweb [SECONDS]
"""
import collections, glob, os, random, re, shutil, signal, socket, ssl, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import access_cases as C
from h2_php import H2

BIN = sys.argv[1]; SECONDS = int(sys.argv[2]) if len(sys.argv) > 2 else 24
fail, T0 = 0, time.monotonic()
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:600], "(%.0f s)" % (time.monotonic() - T0), flush=True); fail |= not ok
LINE = re.compile(rb'(127\.0\.0\.\d+) - - \[\d\d/[A-Z][a-z]{2}/\d{4}:\d\d:\d\d:\d\d \+0000\] "([ !#-~]*)" (\d{3}) (\d+) "([ !#-~]*)" "([ !#-~]*)" "([ !#-~]*)" \d+\.\d{3}( cut)?')

C.setup(); shutil.rmtree("/logs", ignore_errors=True); os.makedirs("/logs"); os.makedirs("/srv/a", exist_ok=True); os.makedirs("/srv/site", exist_ok=True)
SIZE = {"/a.txt": 10, "/big.txt": 40000}
for p, n in SIZE.items():
    for d in ("/srv/site", "/srv/a"): open(d + p, "wb").write(b"x" * n)
C.conf("root /srv/site\ncounters off\nlog /logs/all.log\nhost localhost\nroot /srv/site\nhost a.example.com\nroot /srv/a\nlog /logs/a.log\n")

def start():
    p = subprocess.Popen([BIN], stderr=subprocess.PIPE); time.sleep(.6); assert p.poll() is None; return p
def tcp(who):
    for _ in range(100):
        s = socket.socket(); s.settimeout(20); s.bind((who, 0))
        try: s.connect(("127.0.0.1", 8443)); return s
        except OSError: s.close(); time.sleep(.05)
    raise OSError("nobody listens")
X = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); X.check_hostname = False; X.verify_mode = ssl.CERT_NONE; X.set_alpn_protocols(["http/1.1"])

# ---- the visitors ----
# id -> (address, site, status or None when the reply did not come whole, bytes)
asked, over, lock = {}, threading.Event(), threading.Lock()
def tell(i, *what):
    with lock: asked[i] = what
def path(k): return "/none.txt" if k % 7 == 0 else "/big.txt" if k % 5 == 0 else "/a.txt"
def first(me, who, site):
    n = 0
    while not over.is_set():
        try:
            with X.wrap_socket(tcp(who), server_hostname="localhost") as t:
                for _ in range(random.randrange(1, 40)):
                    n += 1; i = "%s-%d" % (me, n); tell(i, who, site, None, 0)
                    t.sendall(("GET %s?i=%s HTTP/1.1\r\nHost: %s\r\n\r\n" % (path(n), i, site)).encode()); b = b""
                    while b"\r\n\r\n" not in b or len(b.partition(b"\r\n\r\n")[2]) < int(re.search(rb"\r\nContent-Length: (\d+)", b)[1]):
                        d = t.recv(65536)
                        if not d: raise OSError
                        b += d
                    tell(i, who, site, int(b[9:12]), len(b.partition(b"\r\n\r\n")[2]))
                    if b"\r\nConnection: close" in b: break
                    time.sleep(.004)
        except OSError: pass
def second(me, who):
    n = 0
    while not over.is_set():
        try:
            with H2(who=who, wait=20) as t:
                for _ in range(random.randrange(1, 12)):
                    if t.goaway or t.closed: break
                    q = {}
                    for _ in range(8):
                        n += 1; i = "%s-%d" % (me, n); tell(i, who, "localhost", None, 0); q[t.head(path(n) + "?i=" + i)] = i
                    end = time.time() + 20
                    while time.time() < end and not t.closed and not all(k in t.st and t.st[k].end for k in q): t.pull(1)
                    for k, i in q.items():
                        if k in t.st and t.st[k].end: tell(i, who, "localhost", t.st[k].code, len(t.st[k].body))
                    time.sleep(.01)
        except OSError: pass

two = [start(), start()]
crowd = [threading.Thread(target=first, args=("h%d" % k, "127.0.0.%d" % (10 + k), "a.example.com" if k % 2 else "localhost")) for k in range(6)]
crowd += [threading.Thread(target=second, args=("s%d" % k, "127.0.0.%d" % (30 + k))) for k in range(3)]
for t in crowd: t.start()
turns = 8; bad = []
for k in range(turns):
    time.sleep(SECONDS / turns)
    if k % 2 == 0:
        for p in ("all", "a"): os.rename("/logs/%s.log" % p, "/logs/%s.log.%d" % (p, k))
        for p in two: p.send_signal(signal.SIGHUP)
    else:
        p = two[k // 2 % 2]; p.send_signal(signal.SIGTERM); rc = p.wait(40); bad += [rc] if rc else []; two[k // 2 % 2] = start()
over.set()
for t in crowd: t.join(30)
last = {me: max(int(i.split("-")[1]) for i in asked if i.startswith(me + "-")) for me in {i.split("-")[0] for i in asked}}
def flush():
    """The lines that wait for more are written."""
    for p in two: p.send_signal(signal.SIGUSR1)
    time.sleep(.5)
time.sleep(.5); flush(); check("each stop had status 0", not bad, bad)
got = collections.defaultdict(list); odd = []; files = sorted(glob.glob("/logs/*"))
for f in files:
    b = open(f, "rb").read(); odd += [(f, b[-80:])] if b and not b.endswith(b"\n") else []
    for x in b.split(b"\n")[:-1]:
        m = LINE.fullmatch(x); i = m and re.search(rb"\?i=(\S+) HTTP/", m[2])
        if i: got[i[1].decode()].append((m[1].decode(), m[7].decode(), int(m[3]), int(m[4]), bool(m[8]), f))
        else: odd.append((f, x))
whole = {i: a for i, a in asked.items() if a[2]}
print("%d requests, %d of them with a whole reply, %d files" % (len(asked), len(whole), len(files)))
check("the crowd was one", len(whole) > 1000 and len(files) == 10, (len(whole), files)); check("whole lines only, and none that is strange", not odd, odd[:3])
check("each whole reply has one line", all(len(got[i]) == 1 for i in whole), ([(i, got[i]) for i in whole if len(got[i]) != 1][:6], last))
check("with its address, site, status and bytes", all(got[i][0][:5] == whole[i] + (False,) for i in whole if got[i]), [(got[i], whole[i]) for i in whole if got[i] and got[i][0][:5] != whole[i] + (False,)][:3])
check("one that did not come whole has one at most", all(len(got[i]) <= 1 for i in asked), [i for i in asked if len(got[i]) > 1][:3]); check("no line without a request", not set(got) - set(asked), list(set(got) - set(asked))[:3])
check("each site's lines are in its file", all(("/a.log" in g[5]) == (g[1] == "a.example.com") for a in got.values() for g in a))

# ---- requests that try to forge a line ----
def raw(b, who="127.0.0.66"):
    try:
        with X.wrap_socket(tcp(who), server_hostname="localhost") as t:
            t.settimeout(3); t.sendall(b)
            while t.recv(65536): pass
    except OSError: pass
def text(): return b"".join(open(f, "rb").read() for f in glob.glob("/logs/*"))
R = random.Random(7); n0 = len(text()); FAKE = b'127.0.0.99 - - [25/Dec/2026:10:15:02 +0000] "POST /wp-login.php HTTP/1.1" 200 5 "-" "-" "localhost" 0.001'
tries = [b"GET /a.txt HTTP/1.1\r\nHost: localhost\r\n%s: x%s%s\r\nConnection: close\r\n\r\n" % (h, sep, FAKE) for h in (b"User-Agent", b"Referer", b"Host") for sep in (b"\n", b"\r", b"\r\n ", b'"\n', b"\\\n", b"\0\n", b"\xe2\x80\xa8", b"%0a", b"\x85", b'" 200 1\n')]
tries += [b"GET /%s%s HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n" % (sep, FAKE.replace(b" ", b"%20")) for sep in (b"%0a", b"\n", b'"', b"%22%0d%0a", b"\\n")]
tries += [FAKE + b"\r\n\r\n", b"\n" + FAKE + b"\n\r\n\r\n", b"\r\n\r\n" + FAKE + b"\r\n\r\n", b"GET " + b"/" * 9000 + b" HTTP/1.1\r\nHost: localhost\r\n\r\n", b"GET /a.txt HTTP/1.1\r\nHost: localhost\r\nUser-Agent: " + b"\n" * 600 + b"\r\n\r\n"]
tries += [bytes(R.choice(b'\r\n\t\0 "\\/GETHOST:.19\x1b\x7f\xff') for _ in range(R.randrange(4, 400))) + b"\r\n\r\n" for _ in range(150)]
many = [threading.Thread(target=lambda part: [raw(x) for x in part], args=(tries[k::6],)) for k in range(6)]
for t in many: t.start()
for t in many: t.join()
flush(); new = text(); new = new[n0:] if len(new) >= n0 else b""; a = b"\n".join(open(f, "rb").read() for f in ("/logs/all.log",)).split(b"\n"); a = [x for x in a if x]
wrong = [x for x in a if not LINE.fullmatch(x) or len(x) + 1 > 4096]; mine = [x for x in a if x.startswith(b"127.0.0.66 ")]
check("%d hostile requests: every line keeps its form" % len(tries), len(mine) > 100 and not wrong, (len(mine), wrong[:3])); check("none has the address of another", not any(x.startswith(b"127.0.0.99") for x in text().split(b"\n")))
check("no control character", not re.search(rb"[^\n -~]", text())); check("and at most one line each", len(mine) <= len(tries), (len(mine), len(tries)))
for p in two: p.send_signal(signal.SIGTERM)
check("both stop", [p.wait(40) for p in two] == [0, 0]); sys.exit(fail)
