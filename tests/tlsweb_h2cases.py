"""tlsweb over HTTP/2, byte-level cases (RFC 9113 3.4, 4.1, 5.1, 6.5; plan H6).

Run by tests/tlsweb_h2.sh against a tlsweb on 127.0.0.1:8443 (any certificate). Each case prints
PASS or FAIL; the exit status is the number of failures.
"""
import socket, ssl, threading, time

PREFACE = b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n"
STATUS = {0x88: 200, 0x89: 204, 0x8a: 206, 0x8b: 304, 0x8c: 400, 0x8d: 404, 0x8e: 500}
fails = 0


def check(name, ok, detail=""):
    global fails
    print("PASS" if ok else "FAIL", name, ("(%s)" % (detail,)) if detail else "")
    fails += 0 if ok else 1


def conn(alpn, rcvbuf=None):
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
    if alpn: c.set_alpn_protocols(alpn)
    s = socket.socket()
    if rcvbuf: s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcvbuf)
    s.settimeout(10); s.connect(("127.0.0.1", 8443))
    return c.wrap_socket(s, server_hostname="localhost", suppress_ragged_eofs=False)


def frame(typ, flags, sid, payload=b""):
    return len(payload).to_bytes(3, "big") + bytes([typ, flags]) + sid.to_bytes(4, "big") + payload


SETTINGS, SETTINGS_ACK = frame(4, 0, 0), frame(4, 1, 0)


def lit(idx, value):  # literal without indexing, name from the static table
    head = bytes([idx]) if idx < 15 else bytes([15, idx - 15])
    return head + bytes([len(value)]) + value


def get(sid, path=b"/", extra=b""):
    block = b"\x82\x87" + (b"\x84" if path == b"/" else lit(4, path)) + lit(1, b"localhost") + extra
    return frame(1, 5, sid, block)  # END_STREAM | END_HEADERS


def frames_of(buf):
    out = []
    while len(buf) >= 9 and len(buf) >= 9 + int.from_bytes(buf[:3], "big"):
        n = int.from_bytes(buf[:3], "big")
        out.append((buf[3], buf[4], int.from_bytes(buf[5:9], "big") & 0x7FFFFFFF, buf[9:9 + n])); buf = buf[9 + n:]
    return out, buf


def read_until(t, done, limit=10.0, step=65536, pause=0.0):
    """Read frames until done(frames) or the peer closes; ACK the server's SETTINGS."""
    buf, frames, end = b"", [], time.time() + limit
    while time.time() < end and not done(frames):
        try: d = t.recv(step)
        except (ssl.SSLError, OSError): break
        if not d: break
        buf += d
        got, buf = frames_of(buf)
        for f in got:
            if f[0] == 4 and not f[1] & 1: t.sendall(SETTINGS_ACK)
        frames += got
        if pause: time.sleep(pause)
    return frames


def replies(frames):
    """stream id -> (status, body) for streams that ended."""
    st, body, ended = {}, {}, set()
    for typ, flags, sid, p in frames:
        if typ == 1:
            st[sid] = STATUS.get(p[0], "literal 0x%02x" % p[0])
        elif typ == 0:
            body[sid] = body.get(sid, b"") + p
        if typ in (0, 1) and flags & 1: ended.add(sid)
    return {s: (st.get(s), body.get(s, b"")) for s in ended}


def want(sids):
    return lambda fs: set(sids) <= set(replies(fs))


def h11(t, req=b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"):
    t.sendall(req)
    data = b""
    while True:
        try: d = t.recv(65536)
        except (ssl.SSLError, OSError): break
        if not d: break
        data += d
    return data


# 1. One server, both protocols: h2 when offered, HTTP/1.1 otherwise, even interleaved.
a, b, n = conn(["h2", "http/1.1"]), conn(["http/1.1"]), conn(None)
check("ALPN h2 offered -> h2", a.selected_alpn_protocol() == "h2")
check("ALPN http/1.1 only -> http/1.1", b.selected_alpn_protocol() == "http/1.1")
check("no ALPN -> none chosen", n.selected_alpn_protocol() is None)
a.sendall(PREFACE + SETTINGS)
b.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n")
a.sendall(get(1))
b.sendall(b"Connection: close\r\n\r\n")
r = replies(read_until(a, want([1])))
check("h2 and HTTP/1.1 open at once: h2 reply", r.get(1, (0,))[0] == 200 and r[1][1].startswith(b"<h1>"), r)
d = h11(b, b"")
check("h2 and HTTP/1.1 open at once: HTTP/1.1 reply", d.startswith(b"HTTP/1.1 200") and b"<h1>" in d, d[:20])
d = h11(n)
check("no ALPN: HTTP/1.1 served", d.startswith(b"HTTP/1.1 200"), d[:20])
for t in (a, b, n): t.close()

# 2. Fragmented preface: one byte per TLS record, each its own read on the server.
t = conn(["h2"])
for i in range(len(PREFACE)):
    t.sendall(PREFACE[i:i + 1]); time.sleep(0.01)
for i in range(0, 9, 3):
    t.sendall(SETTINGS[i:i + 3]); time.sleep(0.01)
t.sendall(get(1))
fs = read_until(t, want([1]))
check("fragmented preface: first server frame is SETTINGS", bool(fs) and fs[0][0] == 4 and fs[0][1] == 0 and fs[0][2] == 0,
      [f[:3] for f in fs[:3]])
check("fragmented preface: request served", replies(fs).get(1, (0,))[0] == 200)
t.close()

# 3. Preface, SETTINGS and a request in one write (one record, one read).
t = conn(["h2"])
t.sendall(PREFACE + SETTINGS + get(1))
fs = read_until(t, want([1]))
check("preface + SETTINGS in one read: first frame SETTINGS", bool(fs) and fs[0][0] == 4 and fs[0][1] == 0)
check("preface + SETTINGS in one read: SETTINGS ACK sent", any(f[0] == 4 and f[1] & 1 for f in fs))
check("preface + SETTINGS in one read: request served", replies(fs).get(1, (0,))[0] == 200)
t.close()

# 4. Unread bytes after a frame are kept: a write ending mid-frame, finished later.
t = conn(["h2"])
t.sendall(PREFACE + SETTINGS)
read_until(t, lambda fs: any(f[0] == 4 and not f[1] & 1 for f in fs))
g3 = get(3, extra=lit(50, b"bytes=0-4"))
t.sendall(SETTINGS_ACK + get(1) + g3[:5]); time.sleep(0.3)
t.sendall(g3[5:12]); time.sleep(0.3)
t.sendall(g3[12:])
r = replies(read_until(t, want([1, 3])))
check("frame split across writes: both requests served", r.get(1, (0,))[0] == 200 and r.get(3, (0,))[0] == 206, r)
t.close()

# 5. Interleaved streams: four requests open at once, each reply on its own stream.
t = conn(["h2"])
t.sendall(PREFACE + SETTINGS)
reqs = {1: (b"/", b""), 3: (b"/", lit(50, b"bytes=0-4")), 5: (b"/nothere", b""), 7: (b"/", lit(41, b'"rattle-1"'))}
t.sendall(b"".join(get(s, p, e) for s, (p, e) in reqs.items()))
fs = read_until(t, want(reqs))
r = replies(fs)
check("interleaved: 200 on stream 1", r.get(1, (0,))[0] == 200 and r[1][1].startswith(b"<h1>"), r.get(1))
check("interleaved: 206 on stream 3", r.get(3, (0,))[0] == 206 and len(r[3][1]) == 5, r.get(3))
check("interleaved: 404 on stream 5", r.get(5, (0,))[0] == 404, r.get(5))
check("interleaved: 304 on stream 7", r.get(7, (0,))[0] == 304 and r[7][1] == b"", r.get(7))
check("interleaved: no frame on a stream we did not open",
      all(f[2] in (0, 1, 3, 5, 7) for f in fs), sorted({f[2] for f in fs}))
t.close()

# 6. Slow reader with a small receive buffer. tlsweb_h2.sh caps send buffers at 16 KB (tcp_wmem); the
# replies are about 150 KB, so the server's socket fills while we wait. The server keeps the rest of the
# record that would block, waits for the socket (EPOLLOUT) and reads no more requests meanwhile; every
# reply must arrive, whole, on its own stream, in order.
N = 1500
def server_txq():  # bytes queued on the server's socket (local port 8443), from /proc/net/tcp
    q = 0
    for line in [l for n in ("tcp", "tcp6") for l in open("/proc/net/" + n).read().splitlines()[1:]]:
        f = line.split()
        if f[1].endswith(":20FB") and f[3] == "01": q = max(q, int(f[4].split(":")[0], 16))
    return q
def fill_peak(got):  # let the server's socket buffer fill first; keep its peak
    end = time.time() + 2
    while time.time() < end:
        got["txq"] = max(got.get("txq", 0), server_txq()); time.sleep(0.005)
t = conn(["h2"], rcvbuf=2048)
t.sendall(PREFACE + SETTINGS + SETTINGS_ACK)
got = {}
def reader():
    fill_peak(got)
    got["fs"] = read_until(t, want(range(1, 2 * N, 2)), limit=60, step=700, pause=0.0005)
th = threading.Thread(target=reader); th.start()
try:
    for i in range(0, N, 50):
        t.sendall(b"".join(get(2 * j + 1) for j in range(i, min(i + 50, N))))
except (ssl.SSLError, OSError) as e:
    got["send"] = repr(e)
th.join()
check("slow reader: server send buffer filled while we wait", got.get("txq", 0) >= 4096, "peak %d bytes queued" % got.get("txq", 0))
r = replies(got.get("fs", []))
whole = [s for s in sorted(r) if r[s][0] == 200 and len(r[s][1]) == 15]
check("slow reader: every reply received is whole, on its stream, in order",
      len(whole) == len(r) and whole == list(range(1, 2 * len(whole), 2)), "%d replies" % len(r))
check("slow reader: all %d replies arrive" % N, len(whole) == N, "%d replies%s" % (len(whole), ", send: " + got["send"] if "send" in got else ""))
t.close()

# 6b. The same over HTTP/1.1: N pipelined requests (the last one asks to close), read slowly.
def h11_replies(data):
    out = []
    while True:
        i = data.find(b"\r\n\r\n")
        if i < 0: return out, data
        head = data[:i].decode("latin-1").split("\r\n")
        n = next((int(h.split(":", 1)[1]) for h in head[1:] if h.lower().startswith("content-length:")), 0)
        if len(data) < i + 4 + n: return out, data
        out.append((head[0], data[i + 4:i + 4 + n])); data = data[i + 4 + n:]
t = conn(["http/1.1"], rcvbuf=65536)  # replies are ~340 KB; a 2 KB window would crawl on zero-window probes
got = {}
def reader11():
    fill_peak(got)
    data, end = b"", time.time() + 60
    while time.time() < end:
        try: d = t.recv(700)
        except (ssl.SSLError, OSError) as e: got["end"] = repr(e); break
        if not d: got["end"] = "close_notify"; break
        data += d; time.sleep(0.0005)
    got["replies"], got["rest"] = h11_replies(data)
th = threading.Thread(target=reader11); th.start()
plain = b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n"
try:
    for i in range(0, N, 50):
        t.sendall(b"".join(plain if j < N - 1 else plain[:-2] + b"Connection: close\r\n\r\n" for j in range(i, min(i + 50, N))))
except (ssl.SSLError, OSError) as e:
    got["send"] = repr(e)
th.join()
rs = got.get("replies", [])
check("HTTP/1.1 slow reader: server send buffer filled while we wait", got.get("txq", 0) >= 4096, "peak %d bytes queued" % got.get("txq", 0))
check("HTTP/1.1 slow reader: all %d replies arrive whole, then close_notify" % N,
      len(rs) == N and all(h.startswith("HTTP/1.1 200") and b.startswith(b"<h1>") and len(b) == 15 for h, b in rs)
      and got.get("rest") == b"" and got.get("end") == "close_notify",
      "%d replies, end %s%s" % (len(rs), got.get("end"), ", send: " + got["send"] if "send" in got else ""))
t.close()

# 7. HTTP/1.1 rules only on HTTP/1.1 connections, HTTP/2 rules only on h2 ones.
t = conn(["h2"])
t.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
fs = read_until(t, lambda fs: any(f[0] == 7 for f in fs), limit=5)
ga = [f for f in fs if f[0] == 7]
check("HTTP/1.1 request on an h2 connection: SETTINGS, then GOAWAY PROTOCOL_ERROR, no HTTP/1.1 reply",
      bool(fs) and fs[0][0] == 4 and ga and ga[0][3][4:8] == b"\0\0\0\1", [f[:2] for f in fs])
t.close()
t = conn(["http/1.1"])
d = h11(t, PREFACE + SETTINGS)
check("h2 preface on an HTTP/1.1 connection: an HTTP/1.1 reply", d.startswith(b"HTTP/1.1 "), d[:20])
t.close()

# 8. Client GOAWAY (RFC 9113 6.8, matrix T-121): the request sent before it is answered, and the server
# still sends its own GOAWAY (NO_ERROR, last stream 1) before it closes, at the idle deadline.
t = conn(["h2"])
t.settimeout(20)
t.sendall(PREFACE + SETTINGS + get(1) + frame(7, 0, 0, bytes(8)))
buf, fs, end, start = b"", [], "no", time.time()
while True:
    try: d = t.recv(65536)
    except (ssl.SSLError, OSError) as e: end = repr(e); break
    if not d: end = "close_notify"; break
    buf += d
    got, buf = frames_of(buf)
    for f in got:
        if f[0] == 4 and not f[1] & 1: t.sendall(SETTINGS_ACK)
    fs += got
ga = [f for f in fs if f[0] == 7]
check("client GOAWAY: stream 1 answered, then our GOAWAY NO_ERROR naming stream 1, then close_notify",
      replies(fs).get(1, (None,))[0] == 200 and len(ga) == 1 and fs[-1][0] == 7
      and ga[0][3][:8] == bytes([0, 0, 0, 1, 0, 0, 0, 0]) and end == "close_notify",
      "%.1f s, frames %s, end %s" % (time.time() - start, [f[:2] for f in fs], end))
t.close()

# 9. Frames in flight after our RST_STREAM (RFC 9113 5.1, 5.4.2, 6.4; matrix T-029, T-046, T-047, T-069).
# The client sends a stream's DATA and trailers before it can see that we reset the stream. We reset it
# once; the DATA is counted (a WINDOW_UPDATE on stream 0 gives its bytes back) and dropped with no second
# RST_STREAM, the trailers are read and dropped, and the connection goes on (stream 3 is answered).
TRAILER = lit(58, b"t")  # user-agent: t, a regular field
def late(name, trigger, code):
    t = conn(["h2"])
    t.sendall(PREFACE + SETTINGS)
    read_until(t, lambda fs: any(f[0] == 4 and not f[1] & 1 for f in fs))
    head = frame(1, 4, 1, b"\x82\x87\x84" + lit(1, b"localhost"))  # END_HEADERS only: the stream stays open
    t.sendall(SETTINGS_ACK + head + trigger + frame(0, 0, 1, b"abcde") + frame(1, 5, 1, TRAILER) + get(3))
    fs = read_until(t, want([3]), limit=5)
    rst = [f for f in fs if f[0] == 3]
    check(name + ": one RST_STREAM on stream 1 (code %d), no second one" % code,
          len(rst) == 1 and rst[0][2] == 1 and rst[0][3] == code.to_bytes(4, "big"), [f[:3] for f in fs])
    check(name + ": DATA in flight counted (WINDOW_UPDATE 5 on stream 0)",
          any(f[0] == 8 and f[2] == 0 and f[3] == (5).to_bytes(4, "big") for f in fs), [f[:3] for f in fs])
    check(name + ": trailers in flight dropped, no GOAWAY, stream 3 answered",
          not any(f[0] == 7 for f in fs) and replies(fs).get(3, (0,))[0] == 200, [f[:3] for f in fs])
    t.close()
# 9a. The engine resets: the client's WINDOW_UPDATE takes the stream window past 2^31-1 (FLOW_CONTROL_ERROR).
late("late frames after an engine reset", frame(8, 0, 1, (2147483647).to_bytes(4, "big")), 3)
# 9b. The serve layer resets: trailers without END_STREAM are malformed (PROTOCOL_ERROR).
late("late frames after a serve reset", frame(1, 4, 1, TRAILER), 1)
# 10. HSTS (RFC 6797, plan O-2): every reply's block holds strict-transport-security once, encoded as D4 says:
# static name index 56 as a literal without indexing (0x0f 0x29), then max-age=86400 Huffman-coded (10 octets).
STS = bytes.fromhex("0f298aa47e561cc581e71a003f")
t = conn(["h2"])
t.sendall(PREFACE + SETTINGS + get(1) + get(3, b"/nothere") + get(5, extra=lit(50, b"bytes=0-4")) + get(7, extra=lit(41, b'"rattle-1"')))
fs = read_until(t, want([1, 3, 5, 7]))
hs = {f[2]: f[3] for f in fs if f[0] == 1}
check("HSTS: 200, 404, 206 and 304 each carry it once, static name 56, never indexed",
      sorted(hs) == [1, 3, 5, 7] and all(b.count(STS) == 1 and b.count(b"\x0f\x29") == 1 for b in hs.values()),
      {s: b.hex() for s, b in hs.items()})
t.close()

# 11. Request bodies (BODIES-PLAN.md D10): DATA is the content, counted and dropped; content-length must
# equal the DATA total (RFC 9113 8.1.1); the content's flow-control credit comes back on arrival.
T405 = b"Method not allowed: this resource takes GET, HEAD and OPTIONS.\n"
T413 = b"Content too large: a request body may take 16384 bytes.\n"


def post(sid, extra=b""):  # :method POST, END_HEADERS only: the content follows
    return frame(1, 4, sid, b"\x83\x87\x84" + lit(1, b"localhost") + extra)


def credit(fs, sid):
    return sum(int.from_bytes(f[3], "big") for f in fs if f[0] == 8 and f[2] == sid)


t = conn(["h2"])
t.sendall(PREFACE + SETTINGS + post(1) + frame(0, 0, 1, b"hel") + frame(0, 1, 1, b"lo")
          + post(3, lit(28, b"5")) + frame(0, 0, 3, b"abc") + frame(0, 1, 3, b"de")
          + post(5, lit(35, b"100-continue")) + frame(0, 1, 5, b"x"))
fs = read_until(t, want([1, 3, 5]))
r = replies(fs)
check("POST with DATA: 405 after END_STREAM", r.get(1, (0, b""))[1] == T405, r.get(1))
check("POST with matching content-length over two DATA frames: 405", r.get(3, (0, b""))[1] == T405, r.get(3))
check("POST with Expect: no 1xx over h2, 405", r.get(5, (0, b""))[1] == T405
      and sum(1 for f in fs if f[0] == 1 and f[2] == 5) == 1, [f[:3] for f in fs if f[2] == 5])
check("DATA credit given back on the connection (WINDOW_UPDATE 0 totals 11)", credit(fs, 0) == 11, credit(fs, 0))
t.close()

t = conn(["h2"])
t.sendall(PREFACE + SETTINGS + post(1, lit(28, b"3")) + frame(0, 1, 1, b"hello") + get(3))
fs = read_until(t, want([3]), limit=5)
rst = [f for f in fs if f[0] == 3 and f[2] == 1]
check("content-length smaller than DATA: stream reset PROTOCOL_ERROR, stream 3 answered",
      len(rst) == 1 and rst[0][3] == (1).to_bytes(4, "big") and replies(fs).get(3, (0,))[0] == 200, [f[:3] for f in fs])
t.close()

t = conn(["h2"])
t.sendall(PREFACE + SETTINGS + post(1, lit(28, b"9")) + frame(0, 1, 1, b"hello") + get(3))
fs = read_until(t, want([3]), limit=5)
rst = [f for f in fs if f[0] == 3 and f[2] == 1]
check("content-length larger than DATA: stream reset PROTOCOL_ERROR, stream 3 answered",
      len(rst) == 1 and rst[0][3] == (1).to_bytes(4, "big") and replies(fs).get(3, (0,))[0] == 200, [f[:3] for f in fs])
t.close()

t = conn(["h2"])
t.sendall(PREFACE + SETTINGS + post(1) + frame(0, 0, 1, b"a" * 10000) + frame(0, 1, 1, b"b" * 10000) + get(3))
fs = read_until(t, want([1, 3]))
r = replies(fs)
check("POST with 20000 bytes of DATA: 413, the connection goes on", r.get(1, (0, b""))[1] == T413 and r.get(3, (0,))[0] == 200,
      (r.get(1), r.get(3, (0,))[0]))
t.close()

# Header lists around the 8192 octets we advertise (RFC 9113 6.5.2: name, value and 32 per field). Past
# them no field is built, but the block is read to its end: the table stays in step, errors are found.

def text(v):
    n = len(v)
    return (bytes([n]) if n < 127 else bytes([127, (n - 127) % 128 + 128, (n - 127) // 128])) + v


def add(idx, v): return bytes([0x40 | idx]) + text(v)                  # into the table, static name
def st431(r, sid): return r.get(sid, (0, b""))[0] == "literal 0x08" and b"Header fields too large" in r[sid][1]


HEAD = b"\x82\x87\x84" + lit(1, b"localhost")                          # counts 42 + 44 + 38 + 51
ROOM = 8192 - 175 - 47                                                 # for the value of accept-encoding
t = conn(["h2"])
t.sendall(PREFACE + SETTINGS + frame(1, 5, 1, HEAD + b"\x0f\x01" + text(b"a" * ROOM))
          + frame(1, 5, 3, HEAD + b"\x0f\x01" + text(b"a" * (ROOM + 1))) + get(5))
r = replies(read_until(t, want([1, 3, 5])))
check("a header list of 8192 octets is answered, one of 8193 gets 431, the next request 200",
      r.get(1, (0,))[0] == 200 and st431(r, 3) and r.get(5, (0,))[0] == 200, r)
t.close()

# Stream 3 passes the limit with references to one large field, then adds two fields: a path, and one
# that takes its name from the table. Stream 5 asks for them by index.
t = conn(["h2"])
t.sendall(PREFACE + SETTINGS + frame(1, 5, 1, HEAD + add(16, b"v" * 3000))
          + frame(1, 5, 3, HEAD + b"\xbe" * 5000 + add(4, b"/nope") + b"\x7e" + text(b"/nope2"))
          + frame(1, 5, 5, b"\x82\x87\xbf" + lit(1, b"localhost")) + frame(1, 5, 7, HEAD + b"\xc0")
          + frame(1, 5, 9, b"\x82\x87\xbe" + lit(1, b"localhost")) + get(11))
r = replies(read_until(t, want([1, 3, 5, 7, 9, 11])))
check("a list far past the limit: 431, and what its end added to the table is there for later requests",
      st431(r, 3) and [r.get(s, (0,))[0] for s in (1, 5, 7, 9, 11)] == [200, 404, 200, 404, 200],
      {s: v[0] for s, v in r.items()})
t.close()

for name, tail in [("an unknown index", b"\xff\x20"), ("a table size update", b"\x20"), ("a cut string", b"\x00\x05ab"),
                   ("bad Huffman padding", b"\x00\x81\x00\x00")]:
    t = conn(["h2"])
    t.sendall(PREFACE + SETTINGS + frame(1, 5, 1, HEAD + add(16, b"v" * 3000)) + frame(1, 5, 3, HEAD + b"\xbe" * 5000 + tail))
    fs = read_until(t, lambda fs: any(f[0] == 7 for f in fs))
    gone = [f[3][4:8] for f in fs if f[0] == 7]
    check("past the limit, %s is still COMPRESSION_ERROR" % name, gone == [(9).to_bytes(4, "big")], gone)
    t.close()

# Trailers have no limit of their own: only their field rules count.
t = conn(["h2"])
t.sendall(PREFACE + SETTINGS + frame(1, 5, 1, HEAD + add(16, b"v" * 3000))
          + post(3) + frame(1, 5, 3, b"\xbe" * 5000) + post(5) + frame(1, 5, 5, b"\xbe" * 5000 + b"\x84") + get(7))
fs = read_until(t, want([1, 3, 7]))
r = replies(fs)
rst = [(f[2], f[3]) for f in fs if f[0] == 3]
check("long trailers of good fields end the request, a pseudo-header field at their end resets it",
      r.get(3, (0, b""))[1] != b"" and rst == [(5, (1).to_bytes(4, "big"))] and r.get(7, (0,))[0] == 200,
      ({s: v[0] for s, v in r.items()}, rst))
t.close()

raise SystemExit(fails)
