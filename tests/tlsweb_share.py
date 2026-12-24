"""tlsweb sharing its 256 places (ACCESS-PLAN.md C1, C2): at most connections_per_address connections of one client address, and
with every place taken the connection idle longest gives its own to a new client. Clients connect from several 127.0.0.0/8 addresses.

Writes /config/rattle.conf and a site under /srv, so run it only in a throwaway Linux container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_share.py /t/out/tlsweb
"""
import os, shutil, socket, ssl, struct, subprocess, sys, time

BIN = sys.argv[1]
assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"
shutil.rmtree("/srv", ignore_errors=True)
os.makedirs("/srv/site"); os.makedirs("/config", exist_ok=True)
with open("/srv/site/index.html", "wb") as f: f.write(b"<h1>home</h1>\n")
with open("/srv/site/big.bin", "wb") as f: f.write(b"x" * 8_000_000)

def ctx(proto):
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
    c.set_alpn_protocols([proto]); return c
H1, H2 = ctx("http/1.1"), ctx("h2")
GET = b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n"

fail = 0
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, info if not ok else "", flush=True)
    fail |= not ok

srv = None
def start(line):
    global srv
    if srv: srv.kill(); srv.wait()
    with open("/config/rattle.conf", "w") as f: f.write(line + "root /srv/site\n")
    srv = subprocess.Popen([BIN])
    for _ in range(200):
        try: socket.create_connection(("127.0.0.1", 8443), timeout=5).close(); time.sleep(.2); return
        except OSError: time.sleep(.05)
    raise SystemExit("FAIL server did not listen")

def raw(who, rcv=None):
    s = socket.socket(); s.settimeout(8)
    if rcv: s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcv)
    s.bind((who, 0)); s.connect(("127.0.0.1", 8443)); return s

def tls(who, c=H1, **kw):
    """A connection whose handshake is over, or None when the server closed it before."""
    s = raw(who, **kw)
    try: return c.wrap_socket(s, server_hostname="localhost")
    except (ssl.SSLError, OSError): s.close(); return None

def read_reply(t):
    out = b""
    while b"</h1>\n" not in out:
        d = t.recv(4096)
        if not d: break
        out += d
    return out

def served(t):
    try: t.sendall(GET); return read_reply(t).startswith(b"HTTP/1.1 200")
    except (ssl.SSLError, OSError): return False

def ended(t):
    """How a connection stands: open, closed (with close_notify), or cut. What the server sent after the handshake is dropped."""
    t.settimeout(0)
    try:
        while t.recv(65536): pass
        return "closed"
    except (BlockingIOError, ssl.SSLWantReadError): return "open"
    except (ssl.SSLError, OSError): return "cut"
    finally:
        try: t.settimeout(8)
        except OSError: pass

def over(conns):
    """Which of them the server ended."""
    time.sleep(.3)
    return [i for i, t in enumerate(conns) if ended(t) != "open"]

def frame(ty, fl, sid, b=b""): return struct.pack(">I", len(b))[1:] + bytes([ty, fl]) + struct.pack(">I", sid) + b

try:
    # ---- the limit, and its default ----
    start("")
    a = [tls("127.0.0.2") for _ in range(64)]
    check("64 connections from one address", all(a))
    s = raw("127.0.0.2"); t0 = time.time()
    try: got = s.recv(10)
    except OSError as e: got = type(e).__name__.encode()
    check("the 65th is closed at once, before a byte of it", got in (b"", b"ConnectionResetError") and time.time() - t0 < 1, got); s.close()
    check("another address is served meanwhile", (b := tls("127.0.0.3")) is not None and served(b))
    check("the 64 are still served", all(served(t) for t in a))
    a.pop().close(); time.sleep(.2)
    check("one closed, one more fits", (c := tls("127.0.0.2")) is not None and served(c) and tls("127.0.0.2") is None)
    for t in a + [b, c]: t.close()

    start("connections_per_address 2\n")
    a = [tls("127.0.0.2") for _ in range(3)]
    check("a limit of 2", a[0] and a[1] and a[2] is None, a)
    h = [raw("127.0.0.4") for _ in range(2)]; time.sleep(.2)
    check("connections still in their handshake count", tls("127.0.0.4") is None)
    for t in a[:2] + h: t.close()

    # ---- room: a place for a new client while one is idle ----
    start("connections_per_address 0\n")
    slow = tls("127.0.0.2", rcv=4096); slow.sendall(b"GET /big.bin HTTP/1.1\r\nHost: localhost\r\n\r\n"); n = len(slow.recv(1000))
    ping = tls("127.0.0.2", H2); ping.sendall(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n" + frame(4, 0, 0) + frame(4, 1, 0)); time.sleep(1.1)
    many = [tls("127.0.0.2") for _ in range(254)]
    check("no limit with 0: 256 from one address", all(many))
    ping.sendall(frame(6, 0, 0, b"12345678")); time.sleep(1.1); ping.sendall(frame(6, 0, 0, b"12345678")); time.sleep(.2)
    for _ in range(10): ping.sendall(frame(6, 0, 0, b"12345678")); time.sleep(.02)
    check("nobody ended yet", (o := over(many)) == [], o)
    new = tls("127.0.0.3")
    check("a new client gets in", new is not None and served(new))
    out = b""
    try:
        while d := ping.recv(4096): out += d
        how = "close_notify"
    except (ssl.SSLError, OSError) as e: how = repr(e)
    check("the one idle longest went, its PINGs do not make it younger", how == "close_notify" and frame(7, 0, 0)[3:5] in out, (how, out[-40:]))
    check("none of the others did", (o := over(many)) == [], o)
    # used ones are younger than one that did nothing
    check("the others are served", all(served(t) for t in many[:20] + many[21:]))
    time.sleep(1.1); new2 = tls("127.0.0.3")
    check("next goes the only one that asked nothing", new2 is not None and served(new2) and (o := over(many)) == [20], o)
    size = n
    while size < 8_000_000 and (d := slow.recv(1 << 20)): size += len(d)
    check("a slow download is not idle", size > 8_000_000, size)
    for t in many + [new, new2, slow]: t.close()

    # ---- none idle: the new one is closed, as before ----
    start("connections_per_address 0\n")
    half = [raw("127.0.0.2") for _ in range(256)]; time.sleep(.5)
    check("with none idle a new client is closed", tls("127.0.0.3") is None and over(half) == [], over(half))
    for s in half: s.close()

    # ---- an address at its limit cannot end the others' connections one after the other ----
    start("")
    many = [tls("127.0.0.%d" % (5 - i // 64)) for i in range(256)]
    check("four addresses fill the server", all(many))
    got = [tls("127.0.0.2") for _ in range(10)]; o = over(many)
    check("ten tries over its limit get nothing", not any(got), got)
    check("and cost one idle connection, the oldest", o == [0], o)
    check("the server is alive", srv.poll() is None)
finally:
    srv.kill()
sys.exit(fail)
