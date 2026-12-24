"""One visitor's download does not hold the server (it has one thread): how many small replies another visitor gets
before a large file has ended. Counted, not timed, so a slow machine changes little. Both protocols.

Writes /config/rattle.conf and a folder under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_turns.py /t/out/tlsweb
"""
import os, socket, ssl, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gzip_cases as C
from h2_php import H2

BIN = sys.argv[1]
fail = 0
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:400], flush=True)
    fail |= not ok

ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
ctx.set_alpn_protocols(["http/1.1"])
def dial():
    for _ in range(200):
        try: return ctx.wrap_socket(socket.create_connection(("127.0.0.1", 8443), timeout=60))
        except ConnectionRefusedError: time.sleep(.05)
    raise SystemExit("FAIL server did not listen")

def ask(t, target, extra=""):
    """One reply of the kinds used here: a length or chunks. Its body."""
    t.sendall(("GET %s HTTP/1.1\r\nHost: localhost\r\n%s\r\n" % (target, extra)).encode()); b = bytearray()
    def upto(n):
        while len(b) < n:
            d = t.recv(1 << 16)
            if not d: raise EOFError(len(b))
            b.extend(d)
    while b"\r\n\r\n" not in b: upto(len(b) + 1)
    head, _, rest = bytes(b).partition(b"\r\n\r\n"); b[:] = rest; low = head.lower()
    assert head.startswith(b"HTTP/1.1 200 "), head[:100]
    if b"content-length:" in low:
        n = int(low.split(b"content-length:")[1].split(b"\r\n")[0]); upto(n); return bytes(b[:n])
    out = bytearray()
    while True:
        while b"\r\n" not in b: upto(len(b) + 1)
        i = b.index(b"\r\n"); n = int(bytes(b[:i]), 16); upto(i + 4 + n); out += b[i + 2:i + 2 + n]; del b[:i + 4 + n]
        if not n: return bytes(out)

def load1(u, target, extra):
    with u: return ask(u, target, extra)
def load2(u, target, extra):
    """HTTP/2, with windows so large that only the turn's limit stops the file."""
    with u:
        s = u.head(target); u.t.settimeout(60); n = 0
        while n < os.path.getsize("/srv/site" + target):  # read first, frames taken apart after: a slow reader hides a long turn
            d = u.t.recv(1 << 18)
            if not d: break
            u.buf += d; n += len(d)
        u.run(u.st[s].over); return bytes(u.st[s].body)

def beside(target, extra, right, loaders=1, h2=False):
    """Small replies one visitor gets while others load target, and whether their copies are right."""
    done, got = [], 0
    def load(u):
        done.append(right((load2 if h2 else load1)(u, target, extra)))
    us = [H2(window=(1 << 31) - 1, conn=(1 << 31) - 65536, credit=False) if h2 else dial() for _ in range(loaders)]
    with dial() as t:
        ask(t, "/index.html"); ws = [threading.Thread(target=load, args=(u,)) for u in us]
        for w in ws: w.start()
        while any(w.is_alive() for w in ws): got += ask(t, "/index.html") == C.FILES["index.html"]
    return got, len(done) == loaders and all(done)

C.setup()
big = os.urandom(1 << 20) * 64
with open("/srv/site/turns.txt", "wb") as f: f.write(C.TURNS)
with open("/srv/site/big.bin", "wb") as f: f.write(big)
srv = subprocess.Popen([BIN])
try:
    GZ = "Accept-Encoding: gzip\r\n"
    g, ok = beside("/turns.txt", GZ, lambda b: C.unzip(b) == C.TURNS); check("a file packed so well that no socket is full: others are answered", ok and g >= 20, (g, ok)); print("replies beside it:", g)
    g, ok = beside("/turns.txt", GZ, lambda b: C.unzip(b) == C.TURNS, 4); check("four of them at once", ok and g >= 20, (g, ok)); print("replies beside them:", g)
    g, ok = beside("/big.bin", "", lambda b: b == big); check("64 MB as they are", ok and g >= 20, (g, ok)); print("replies beside it:", g)
    g, ok = beside("/big.bin", "", lambda b: b == big, h2=True); check("64 MB over HTTP/2", ok and g >= 20, (g, ok)); print("replies beside it:", g)
finally:
    srv.kill(); srv.wait()
sys.exit(fail)
