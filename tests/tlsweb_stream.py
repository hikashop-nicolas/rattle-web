"""tlsweb and streamed request bodies (BODIES-PLAN.md D11 to D16): the test sink (POST /.rattle/sink on a
server with no rattle.conf) takes 1 MiB a second per connection, so a fast client must wait for it.
HTTP/1.1: the server stops reading the socket (the client's bytes queue in the kernel); HTTP/2: it gives
WINDOW_UPDATE only for what the sink took. Also tiny chunks, aborts, the caps (413) and the HTTP/2
per-stream body deadline (RST_STREAM CANCEL).

Run like tests/tlsweb_bodies.py, in a Linux container with a P-256 key and certificate in /certs:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_stream.py /t/out/tlsweb
"""
import os, re, socket, ssl, subprocess, sys, threading, time

srv = subprocess.Popen([sys.argv[1]])
MiB = 1 << 20
RATE = MiB
fails = 0


def check(name, ok, detail=""):
    global fails
    print("PASS" if ok else "FAIL", name, "" if ok else str(detail)[:300])
    fails += 0 if ok else 1


def connect(alpn=None, sndbuf=None):
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
    if alpn: c.set_alpn_protocols(alpn)
    for _ in range(100):
        try:
            s = socket.socket()
            if sndbuf: s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, sndbuf)
            s.settimeout(10); s.connect(("127.0.0.1", 8443)); break
        except OSError: time.sleep(.05)
    return c.wrap_socket(s, server_hostname="localhost", suppress_ragged_eofs=False)


def rest(t, limit=10):
    out, end = b"", time.time() + limit
    t.settimeout(limit)
    while time.time() < end:
        try: d = t.recv(65536)
        except (ssl.SSLError, OSError): break
        if not d: break
        out += d
    return out


def codes(r):
    return b"|".join(re.findall(rb"HTTP/1\.1 ([0-9]{3}) ", r))


def server_rxq():  # bytes waiting in the server's receive queues (local port 8443), from /proc/net/tcp
    q = 0
    for line in [l for n in ("tcp", "tcp6") for l in open("/proc/net/" + n).read().splitlines()[1:]]:
        f = line.split()
        if f[1].endswith(":20FB") and f[3] == "01": q = max(q, int(f[4].split(":")[1], 16))
    return q


def server_conns():  # the server's connections it has not closed (established or CLOSE_WAIT)
    return sum(1 for f in ("tcp", "tcp6") for line in open("/proc/net/" + f).read().splitlines()[1:]
               if line.split()[1].endswith(":20FB") and line.split()[3] in ("01", "08"))


def cpu():  # the server's user + system time, in seconds
    f = open("/proc/%d/stat" % srv.pid).read().rsplit(")", 1)[1].split()
    return (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")


def alive():
    with connect() as t:
        t.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
        return codes(rest(t)) == b"200"


def sink(extra, te=False):
    return (b"POST /.rattle/sink HTTP/1.1\r\nHost: localhost\r\n" + extra
            + (b"Transfer-Encoding: chunked\r\n" if te else b"") + b"\r\n")


# ---- HTTP/1.1 ----

# 1. A 16 MiB body sent as fast as the socket allows: the sink takes 1 MiB a second, so the server stops
# reading; the bytes wait in the server's kernel receive queue, the client's sends block, and after
# 3 s far less than the body has gone (at most what the sink took, the kernel buffers and 48 KiB held).
# How full the queue gets says little (a server that never pauses peaks at 95 KB too); how long waiting bytes
# lie untouched does: 2.0 to 2.3 s of the 3 s here, 0 for a body the sink does not pace.
N = 16 * MiB
t = connect(sndbuf=65536)
t.sendall(sink(b"Content-Length: %d\r\n" % N))
st = {"sent": 0}
def send_all():
    piece = b"x" * 65536
    try:
        while st["sent"] < N:
            t.sendall(piece); st["sent"] += len(piece)
    except (ssl.SSLError, OSError) as e:
        st["err"] = repr(e)
th = threading.Thread(target=send_all); t0 = time.time(); th.start()
c0 = cpu()
q0, since, unread = 0, t0, 0.0
while time.time() - t0 < 3:
    q, now = server_rxq(), time.time()
    if q != q0 or q == 0:
        if q0 and now - since >= 0.05: unread += now - since
        q0, since = q, now
    time.sleep(0.005)
at3, c3 = st["sent"], cpu()
th.join(60)
r = rest(t, 30); el = time.time() - t0
t.close()
check("16 MiB to the sink: 204 once the content ended", codes(r) == b"204" and "err" not in st, (r[:80], st.get("err")))
check("16 MiB to the sink: the server stopped reading (bytes lay unread in its queue for 1 s of 3)", unread >= 1, "%.2f s" % unread)
check("16 MiB to the sink: after 3 s the client could send at most 11 MiB", at3 <= 11 * MiB, "%d sent" % at3)
check("16 MiB to the sink: it took the sink's pace (at least 12 s)", el >= 12, "%.1f s" % el)
check("16 MiB to the sink: no busy loop while paused (under 1 s of CPU in 3 s)", c3 - c0 < 1.0, "%.2f s" % (c3 - c0))

# 2. Chunked with 60000 one-byte chunks (and some extensions): every byte is content, then 204.
body = b"".join(b"1;e=%d\r\nz\r\n" % (i % 7) if i % 5 == 0 else b"1\r\nz\r\n" for i in range(60000)) + b"0\r\nX-End: 1\r\n\r\n"
with connect() as t:
    t.sendall(sink(b"", te=True) + body)
    r = rest(t, 20)
check("60000 one-byte chunks with extensions and a trailer: 204", codes(r) == b"204", r[:80])

# 3. Aborts: the client goes away mid-body, while the sink is paused or not; the slot is freed, the
# server keeps serving and does not spin.
for wait in (0.2, 2.5):
    t = connect()
    t.sendall(sink(b"Content-Length: %d\r\n" % (8 * MiB)) + b"y" * (3 * MiB if wait > 1 else 100000))
    time.sleep(wait)
    t.close()
    end = time.time() + 10
    while time.time() < end and server_conns() > 0: time.sleep(0.05)
    check("abort mid-body after %.1f s: the connection is closed on our side" % wait, server_conns() == 0, server_conns())
    check("abort mid-body after %.1f s: the server still answers" % wait, alive())

# 4. Caps (D11): a declared length over 64 MiB is 413 before any content; a chunked body whose encoding
# passes 64 MiB is 413 at that byte (here mostly extension bytes, which the sink does not pace).
with connect() as t:
    t.sendall(sink(b"Content-Length: %d\r\n" % (64 * MiB + 1)))
    r = rest(t, 10)
check("Content-Length 64 MiB + 1 to the sink: 413 at once, then close", codes(r) == b"413" and b"Connection: close" in r, r[:120])
with connect() as t:
    t.sendall(sink(b"Content-Length: %d\r\n" % (2 * MiB)) + b"q" * (2 * MiB))
    r = rest(t, 20)
check("2 MiB Content-Length (over body_max, under stream_max) to the sink: 204", codes(r) == b"204", r[:80])
# G2: a coding list the server does not implement is not the sink's: 501 and close, as for any target.
for te in (b"gzip, chunked", b"chunked, chunked"):
    with connect() as t:
        t.sendall(sink(b"Transfer-Encoding: " + te + b"\r\n") + b"5\r\nhello\r\n0\r\n\r\n")
        r = rest(t, 10)
    check("Transfer-Encoding: %s to the sink: 501, then close" % te.decode(), codes(r) == b"501" and b"Connection: close" in r, r[:120])
chunk = b"1;" + b"e" * 8000 + b"\r\nA\r\n"
t = connect(); sent = 0; err = None
t.sendall(sink(b"", te=True))
try:
    while sent < 70 * MiB:
        t.sendall(chunk * 64); sent += len(chunk) * 64
except (ssl.SSLError, OSError) as e:
    err = e
r = rest(t, 20); t.close()
check("chunked encoding past 64 MiB: 413 and close", codes(r) == b"413", (sent, err, r[:80]))
check("chunked encoding past 64 MiB: not before 64 MiB was sent", sent >= 64 * MiB - len(chunk) * 64, sent)

# ---- HTTP/2 ----
PREFACE = b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n"


def frame(typ, flags, sid, payload=b""):
    return len(payload).to_bytes(3, "big") + bytes([typ, flags]) + sid.to_bytes(4, "big") + payload


SETTINGS, SETTINGS_ACK = frame(4, 0, 0), frame(4, 1, 0)


def lit(idx, value):
    head = bytes([idx]) if idx < 15 else bytes([15, idx - 15])
    return head + bytes([len(value)]) + value


def post(sid, path=b"/.rattle/sink", extra=b""):  # :method POST, :scheme https, :path, :authority
    return frame(1, 4, sid, b"\x83\x87" + lit(4, path) + lit(1, b"localhost") + extra)


def get(sid):
    return frame(1, 5, sid, b"\x82\x87\x84" + lit(1, b"localhost"))


class H2:
    """A client that keeps flow control (windows of 65535, as the server never changes them)."""
    def __init__(self):
        self.t = connect(["h2"]); self.buf = b""; self.frames = []; self.conn = 65535; self.win = {}
        self.credit = {0: 0}; self.log = []; self.t0 = time.time()
        self.t.sendall(PREFACE + SETTINGS)

    def poll(self, limit):
        self.t.settimeout(limit)
        try: d = self.t.recv(65536)
        except socket.timeout: return True
        except (ssl.SSLError, OSError): return False
        if not d: return False
        self.buf += d
        while len(self.buf) >= 9 and len(self.buf) >= 9 + int.from_bytes(self.buf[:3], "big"):
            n = int.from_bytes(self.buf[:3], "big")
            f = (self.buf[3], self.buf[4], int.from_bytes(self.buf[5:9], "big") & 0x7FFFFFFF, self.buf[9:9 + n])
            self.buf = self.buf[9 + n:]; self.frames.append(f)
            if f[0] == 4 and not f[1] & 1: self.t.sendall(SETTINGS_ACK)
            if f[0] == 8:
                k = int.from_bytes(f[3], "big")
                self.credit[f[2]] = self.credit.get(f[2], 0) + k
                if f[2] == 0: self.conn += k
                else: self.win[f[2]] = self.win.get(f[2], 0) + k
                self.log.append((time.time() - self.t0, f[2], self.credit[f[2]]))
        return True

    def ended(self, sid):
        return any(f[2] == sid and f[0] in (0, 1, 3) and (f[0] == 3 or f[1] & 1) for f in self.frames)

    def send_body(self, sid, n, end=True, stop=None):
        self.win.setdefault(sid, 65535); sent = 0
        while sent < n and not self.ended(sid):
            k = min(16384, self.conn, self.win[sid], n - sent)
            if k > 0:
                last = end and sent + k == n
                self.t.sendall(frame(0, 1 if last else 0, sid, b"d" * k))
                self.conn -= k; self.win[sid] -= k; sent += k
                if stop and stop(sent): return sent
            elif not self.poll(2):
                break
        return sent

    def wait(self, done, limit):
        end = time.time() + limit
        while time.time() < end and not done():
            if not self.poll(min(1, max(0.01, end - time.time()))): break


def status(fs, sid):
    for typ, flags, s, p in fs:
        if typ == 1 and s == sid:
            return {0x88: 200, 0x89: 204, 0x8d: 404}.get(p[0], p[:6])


# 5. 8 MiB to the sink over HTTP/2 with flow control kept: the credit (WINDOW_UPDATE) follows what the
# sink took, at most 1 MiB a second plus one window; the stream ends 204 and the connection's credit is
# the whole body.
N = 8 * MiB
h = H2()
h.t.sendall(post(1, extra=lit(28, b"%d" % N)))
sent = h.send_body(1, N)
h.wait(lambda: status(h.frames, 1) is not None, 30)
el = time.time() - h.t0
check("h2: 8 MiB to the sink, 204 once it ended", status(h.frames, 1) == 204 and sent == N, (status(h.frames, 1), sent))
ahead = [(round(ts, 2), c) for ts, sid, c in h.log if sid == 0 and c > RATE * (ts + 2) + 65535]
check("h2: connection credit never ahead of the sink's pace (1 MiB/s and one window)", not ahead, ahead[:3])
check("h2: it took the sink's pace (at least 6 s)", el >= 6, "%.1f s" % el)
h.wait(lambda: h.credit.get(0, 0) >= N, 3)
check("h2: the connection's credit totals the body once the sink took it all", h.credit.get(0, 0) == N, h.credit.get(0, 0))
check("h2: the stream's credit never passes what was sent", h.credit.get(1, 0) <= N, h.credit.get(1, 0))
h.t.close()

# 6. Abort over HTTP/2: RST_STREAM CANCEL mid-body; the queued DATA is dropped and credited to the
# connection, and a request on another stream is answered.
h = H2()
h.t.sendall(post(1, extra=lit(28, b"%d" % N)))
sent = h.send_body(1, N, stop=lambda s: s >= 2 * MiB)
h.t.sendall(frame(3, 0, 1, (8).to_bytes(4, "big")) + get(3))
h.wait(lambda: status(h.frames, 3) is not None and h.credit.get(0, 0) >= sent, 10)
check("h2: client RST_STREAM mid-body, then another stream is answered", status(h.frames, 3) == 200, status(h.frames, 3))
check("h2: after the reset, all DATA sent is credited to the connection", h.credit.get(0, 0) == sent, (h.credit.get(0, 0), sent))
h.t.close()

# 7. The per-stream body deadline (D15): a body that stops arriving is reset with CANCEL about 30 s after
# its head, even while PING keeps the connection busy; the connection and its other streams go on.
h = H2()
h.t.sendall(post(1, path=b"/", extra=lit(28, b"1000")) + frame(0, 0, 1, b"p" * 10))
t1 = time.time(); rst = None; n = 0
while time.time() - t1 < 45 and rst is None:
    h.t.sendall(frame(6, 0, 0, b"%08d" % n)); n += 1
    h.wait(lambda: any(f[0] == 3 and f[2] == 1 for f in h.frames), 4)
    rst = next((f for f in h.frames if f[0] == 3 and f[2] == 1), None)
el = time.time() - t1
check("h2: a stalled body is reset with RST_STREAM CANCEL", rst is not None and rst[3] == (8).to_bytes(4, "big"), rst)
check("h2: the reset comes after the 30 s deadline, not long after", 29 <= el <= 36, "%.1f s" % el)
check("h2: no GOAWAY: PING kept the connection", not any(f[0] == 7 for f in h.frames), [f[:3] for f in h.frames if f[0] == 7])
h.t.sendall(get(3))
h.wait(lambda: status(h.frames, 3) is not None, 5)
check("h2: the connection still answers after the reset", status(h.frames, 3) == 200, status(h.frames, 3))
h.t.close()

srv.terminate()
sys.exit(fails)
