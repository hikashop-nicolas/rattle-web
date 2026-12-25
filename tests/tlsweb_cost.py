"""tlsweb and the CPU time a request costs: awkward inputs against plain ones of the same size, both on this
machine, so that only a large factor fails (HTTP-PLAN.md). Each limit is a few times what was measured.

Run like tests/tlsweb_hosts.py, in a Linux container with a P-256 key and certificate in /certs:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_cost.py /t/out/tlsweb
"""
import socket, ssl, subprocess, sys, time

srv = subprocess.Popen([sys.argv[1]])
fails = 0


def cpu():
    """CPU time of the server so far, in ms: once it sleeps, for Linux adds up the time of a turn at its end."""
    for _ in range(1000):
        if open("/proc/%d/stat" % srv.pid).read().rsplit(")", 1)[1].split()[0] == "S": break
        time.sleep(.001)
    return int(open("/proc/%d/schedstat" % srv.pid).read().split()[0]) / 1e6


turn = 0
def connect(alpn):
    """From eight addresses by turns: one has at most 64 connections (ACCESS-PLAN.md C1)."""
    global turn
    turn += 1
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    ctx.set_alpn_protocols([alpn])
    for _ in range(100):
        try:
            s = socket.create_connection(("127.0.0.1", 8443), timeout=30, source_address=("127.0.0.%d" % (1 + turn % 8), 0)); break
        except OSError: time.sleep(.05)
    return ctx.wrap_socket(s, server_hostname="localhost")


def h1(req, rec=16384):
    """The cost of one HTTP/1.1 exchange, sent in records of rec bytes; it must be answered."""
    t = connect("http/1.1"); time.sleep(.02)
    c, out = cpu(), b""
    for i in range(0, len(req), rec): t.sendall(req[i:i + rec])
    while True:
        try: d = t.recv(65536)
        except OSError: break
        if not d: break
        out += d
    c = cpu() - c; t.close()
    if not out.startswith(b"HTTP/1.1 "): raise EOFError("no response")
    return c


def frame(t, f, s, p=b""):
    return len(p).to_bytes(3, "big") + bytes([t, f]) + s.to_bytes(4, "big") + p


def sync(t):
    """PING, then read to its answer: the server has done all that came before."""
    t.sendall(frame(6, 0, 0, b"cost-end"))
    while True:
        while len(t.buf) >= 9 and len(t.buf) >= 9 + int.from_bytes(t.buf[:3], "big"):
            n = 9 + int.from_bytes(t.buf[:3], "big"); f, t.buf = t.buf[:n], t.buf[n:]
            if f[3] == 6 and f[4] == 1: return
            if f[3] == 7: raise EOFError("GOAWAY " + f[9:].hex())
        d = t.recv(65536)
        if not d: raise EOFError("closed")
        t.buf += d


def h2(settings=b"", setup=b""):
    t = connect("h2"); t.buf = b""
    t.sendall(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n" + frame(4, 0, 0, settings) + frame(4, 1, 0) + setup); sync(t)
    return t


def h2cost(payload, setup=b"", settings=b""):
    t = h2(settings, setup); c = cpu()
    for i in range(0, len(payload), 16384): t.sendall(payload[i:i + 16384])
    sync(t); c = cpu() - c; t.close()
    return c


def check(name, limit, case, plain):
    """The best of three runs of each, so that a busy machine does not count."""
    global fails
    try:
        a, b = min(case() for _ in range(3)), min(plain() for _ in range(3))
        ok, text = a <= limit * b, "%.2f ms, plain %.2f ms, %.1f times (at most %d)" % (a, b, a / b, limit)
    except (EOFError, OSError) as e: ok, text = False, repr(e)
    print("PASS" if ok else "FAIL", name + ":", text, flush=True)
    fails += 0 if ok else 1


def get(more): return b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n" + more + b"\r\n"
def post(pad, n):
    return b"POST / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nX: " + b"a" * pad + b"\r\nContent-Length: %d\r\n\r\n" % n + b"b" * n
def lit(ix, v, inc=False):
    """An HPACK literal with a name from the static table; inc adds it to the dynamic table."""
    n = len(v)
    return (bytes([0x40 | ix]) if inc else bytes([ix]) if ix < 15 else bytes([15, ix - 15])) \
        + (bytes([n]) if n < 127 else bytes([127, (n - 127) % 128 + 128, (n - 127) // 128])) + v


connect("http/1.1").close()

# Memory for a small block that repeats a large table entry: past the list limit no field is built (it
# took 32 MB). First, before the server keeps memory from another case.
REQ = b"\x82\x87\x84" + lit(1, b"localhost")
big = frame(1, 5, 1, REQ + lit(16, b"v" * 4000, True))


def kb(k):
    return next(int(l.split()[1]) for l in open("/proc/%d/status" % srv.pid) if l.startswith(k + ":"))


t = h2(b"", big)
open("/proc/%d/clear_refs" % srv.pid, "w").write("5")
rss = kb("VmRSS")
try: t.sendall(frame(1, 5, 3, REQ + b"\xbe" * 8000)); sync(t); peak = kb("VmHWM") - rss
except (EOFError, OSError) as e: peak = 1 << 30
ok = peak <= 2048
print("PASS" if ok else "FAIL", "memory for 8000 references to a 4000-byte field: %d KB more (at most 2048)" % peak, flush=True)
fails += 0 if ok else 1
t.close()

# HTTP/1.1: a head or content in one-byte records costs what as many records of content cost.
check("a head of 7900 bytes in one-byte records", 5, lambda: h1(get(b"X: " + b"a" * 7850 + b"\r\n"), 1), lambda: h1(post(0, 7850), 1))
check("content in one-byte records after a long head", 5, lambda: h1(post(7000, 1000), 1), lambda: h1(post(0, 8000), 1))
# One record: fields that are walked or parsed again against one long field.
long = lambda: h1(get(b"X: " + b"a" * 7800 + b"\r\n"))
for name, more in [("many fields", b"a:\r\n" * 1950), ("If-None-Match with many tags", b"If-None-Match: " + b'"a",' * 1950 + b'"b"\r\n'),
                   ("Range with many ranges", b"Range: bytes=" + b"0-1," * 1950 + b"2-3\r\n")]:
    check(name, 12, lambda: h1(get(more)), long)

# HTTP/2 dates: the last year against this one, 80 of them in small requests.
def dates(y):
    d = b"Sun, 01 Jan " + y + b" 00:00:00 GMT"
    return h2cost(b"".join(frame(1, 5, 3 + 2 * i, REQ + b"\xbe\xbf") for i in range(40)), frame(1, 5, 1, REQ + lit(43, d, True) + lit(40, d, True)))
check("If-Modified-Since in the year 9999", 3, lambda: dates(b"9999"), lambda: dates(b"2026"))

# HTTP/2 frames while 99 streams are open: replies held by a zero window, then uploads.
idle = lambda: h2cost(frame(99, 0, 0) * 3600)
held = b"".join(frame(1, 5, 1 + 2 * i, REQ) for i in range(99))
check("frames while 99 replies wait for a window", 30, lambda: h2cost(frame(99, 0, 0) * 3600, held, b"\0\4\0\0\0\0"), idle)
up = b"".join(frame(1, 4, 1 + 2 * i, b"\x83\x87\x84" + lit(1, b"localhost")) for i in range(99))
check("frames while 99 uploads are open", 30, lambda: h2cost(frame(8, 0, 0, b"\0\0\0\1") * 3600, up), idle)

# The same block's time, against requests of the same size.
check("8000 references to a 4000-byte field", 12, lambda: h2cost(frame(1, 5, 3, REQ + b"\xbe" * 8000), big),
      lambda: h2cost(b"".join(frame(1, 5, 3 + 2 * i, REQ) for i in range(80)), big))
check("the same references as trailers", 12, lambda: h2cost(frame(1, 5, 3, b"\xbe" * 8000), big + frame(1, 4, 3, b"\x83\x87\x84" + lit(1, b"localhost"))),
      lambda: h2cost(b"".join(frame(1, 5, 3 + 2 * i, REQ) for i in range(80)), big))

# Other connections with waiting replies and half a frame each cost a busy one next to nothing.
def pings():
    t = h2(); c = cpu()
    for _ in range(200): sync(t)
    c = cpu() - c; t.close()
    return c
alone = min(pings() for _ in range(3))
others = [h2(b"\0\4\0\0\0\0", held) for _ in range(150)]
for t in others: t.sendall(frame(99, 0, 0, b"p" * 16000)[:-1])
time.sleep(1)
check("200 pings beside 150 connections with 99 waiting replies each", 5, pings, lambda: alone)
for t in others: t.close()

srv.kill()
print("fails:", fails)
sys.exit(1 if fails else 0)
