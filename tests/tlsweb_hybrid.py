#!/usr/bin/env python3
"""X25519MLKEM768 in tlsweb's handshake (RFC 10024, PQ-PLAN.md phase 4): tlsweb_hybrid.py TLSWEB

With an OpenSSL that knows the group (3.5 or later): full and resumed handshakes under both suites, and clients without it.
Then ClientHellos made here, whose share is wrong in one place at a time: each gets the alert illegal_parameter.
/certs must hold a certificate for localhost.
"""
import os, re, socket, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tls13 import x25519, vec

BIN = sys.argv[1]
HYB, X = 0x11EC, 0x001D
REQ = b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"
ILLEGAL, NO_ALPN = bytes([21, 3, 3, 0, 2, 2, 47]), bytes([21, 3, 3, 0, 2, 2, 120])
tmp = tempfile.mkdtemp()
fail = 0

def check(name, ok, got=""):
    global fail
    print("PASS" if ok else "FAIL", name, got if not ok else "")
    fail |= not ok

def start():
    srv = subprocess.Popen([BIN])
    for _ in range(200):
        try: socket.create_connection(("127.0.0.1", 8443), timeout=5).close(); return srv
        except OSError: time.sleep(.05)
    sys.exit("FAIL the server does not answer")

def ask(*args):
    """(status, group, resumed, suite) of one request with openssl."""
    p = subprocess.run(["openssl", "s_client", "-connect", "127.0.0.1:8443", "-servername", "localhost", "-tls1_3", "-ign_eof", *args],
                       input=REQ, capture_output=True, timeout=20)
    out = (p.stdout + p.stderr).decode("latin-1")
    find = lambda r: (re.findall(r, out) or [""])[0]
    group = find(r"Negotiated TLS1\.3 group: (\S+)") or find(r"Peer Temp Key: (\w+)")
    return find(r"HTTP/1\.1 ([0-9]{3}) "), group, "Reused, TLSv1.3" in out, find(r"Cipher is (\S+)")

def ext(t, b): return t.to_bytes(2, "big") + vec(b)

def hello(shares, alpn=b"http/1.1"):
    """A ClientHello record with these key shares: (group, bytes), or bytes taken as they are."""
    ks = b"".join(s if isinstance(s, bytes) else s[0].to_bytes(2, "big") + vec(s[1]) for s in shares)
    e = (ext(0, vec(b"\0" + vec(b"localhost"))) + ext(10, vec(bytes([0x11, 0xEC, 0, 29]))) + ext(13, vec(bytes([4, 3])))
         + ext(43, bytes([2, 3, 4])) + ext(16, vec(vec(alpn, 1))) + ext(51, vec(ks)))
    b = b"\3\3" + os.urandom(32) + vec(os.urandom(32), 1) + vec(bytes([0x13, 1])) + b"\1\0" + vec(e)
    m = b"\1" + len(b).to_bytes(3, "big") + b
    return b"\x16\3\1" + vec(m)

def send(rec):
    """What the server sends back: all of it if it ends the connection, else what came in its first records."""
    s = socket.create_connection(("127.0.0.1", 8443), timeout=5)
    s.sendall(rec); got = b""
    try:
        while len(got) < 1200:
            d = s.recv(65536)
            if not d: break
            got += d
    except (TimeoutError, ConnectionResetError): pass
    s.close()
    return got

def answer(got):
    """(random, group, share) of a ServerHello record."""
    if got[:1] != b"\x16" or got[5:6] != b"\2": return None
    b = got[9:5 + int.from_bytes(got[3:5], "big")]
    if len(b) != int.from_bytes(got[6:9], "big"): return None
    p = 35 + b[34] + 3
    if len(b) != p + 2 + int.from_bytes(b[p:p + 2], "big"): return None
    p += 2
    while p < len(b):
        t, n = int.from_bytes(b[p:p + 2], "big"), int.from_bytes(b[p + 2:p + 4], "big")
        if t == 51:
            k = b[p + 4:p + 4 + n]
            return (b[2:34], int.from_bytes(k[:2], "big"), k[4:]) if len(k) == 4 + int.from_bytes(k[2:4], "big") else None
        p += 4 + n
    return None

def coef(ek, i, v):
    """ek with its number i set to v (12 bits each, FIPS 203 ByteEncode)."""
    n = int.from_bytes(ek[:1152], "little")
    return (n & ~(4095 << 12 * i) | v << 12 * i).to_bytes(1152, "little") + ek[1152:]

srv = start()
try:
    # ---- With openssl ----
    H, AES, CHA = "X25519MLKEM768", "TLS_AES_128_GCM_SHA256", "TLS_CHACHA20_POLY1305_SHA256"
    sess = lambda n: os.path.join(tmp, n)
    r = ask(); check("openssl as it comes offers both groups and gets the hybrid", r[:3] == ("200", H, False), r)
    r = ask("-groups", H, "-sess_out", sess("h")); check("the hybrid alone", r[:3] == ("200", H, False), r)
    r = ask("-groups", "X25519", "-sess_out", sess("x")); check("X25519 alone", r[:3] == ("200", "X25519", False), r)
    r = ask("-groups", "X25519:" + H); check("a share for X25519 only, the hybrid just listed: X25519, no second ClientHello", r[:3] == ("200", "X25519", False), r)
    for name, suite in (("AES-128-GCM", AES), ("ChaCha20-Poly1305", CHA)):
        r = ask("-groups", H, "-ciphersuites", suite); check("the hybrid under " + name, r == ("200", H, False, suite), r)
        r = ask("-groups", H, "-ciphersuites", suite, "-sess_in", sess("h")); check("a ticket resumes with the hybrid under " + name, r == ("200", H, True, suite), r)
    r = ask("-groups", "X25519", "-sess_in", sess("h")); check("a ticket of the hybrid resumes with X25519", r[:3] == ("200", "X25519", True), r)
    r = ask("-groups", H, "-sess_in", sess("x")); check("a ticket of X25519 resumes with the hybrid", r[:3] == ("200", H, True), r)

    # ---- By hand ----
    run = lambda *a: subprocess.run(["openssl", *a], cwd=tmp, capture_output=True, check=True)
    run("genpkey", "-algorithm", "ML-KEM-768", "-out", "k.pem")
    run("pkey", "-in", "k.pem", "-pubout", "-outform", "DER", "-out", "k.der")
    ek = open(os.path.join(tmp, "k.der"), "rb").read()[-1184:]
    pub = x25519(os.urandom(32), b"\x09" + bytes(31))
    good = ek + pub
    a, b = answer(send(hello([(HYB, good)]))), answer(send(hello([(HYB, good)])))
    check("a good share gets 1,120 bytes back", a and a[1] == HYB and len(a[2]) == 1120, a and a[1:2])
    check("a second time, all of it is new", a and b and a[0] != b[0] and a[2][:1088] != b[2][:1088] and a[2][1088:] != b[2][1088:])
    a = answer(send(hello([(X, pub), (HYB, good)]))); check("the hybrid is taken wherever it stands in the list", a and a[1] == HYB)
    a = answer(send(hello([(X, pub), (0x0A0A, b"\0")]))); check("an unknown group beside X25519 is passed over", a and a[1] == X and len(a[2]) == 32)

    def refused(name, shares):
        got = send(hello(shares)); check(name, got == ILLEGAL, got[:16].hex() or "closed")
    a = [answer(send(hello([(HYB, coef(ek, i, 3328) + pub)]))) for i in (0, 255, 256, 511, 512, 767)]
    check("a number of 3328 in the ML-KEM key is fine", all(a))
    for i in (0, 1, 255, 256, 511, 512, 766, 767):
        refused("number %d of the ML-KEM key is 3329" % i, [(HYB, coef(ek, i, 3329) + pub)])
    refused("a number of the ML-KEM key is 4095", [(HYB, coef(ek, 300, 4095) + pub)])
    for name, u in (("0", bytes(32)), ("1", b"\1" + bytes(31)), ("0 with the top bit", bytes(31) + b"\x80"), ("the prime, 0 again", (2**255 - 19).to_bytes(32, "little")),
                    ("a point of order 8", bytes.fromhex("e0eb7a7c3b41b8ae1656e3faf19fc46ada098deb9c32b1fd866205165f49b800"))):
        refused("the X25519 key is " + name, [(HYB, ek + u)])
    for n in (0, 1, 32, 1184, 1215, 1217, 1248):
        refused("a share of %d bytes" % n, [(HYB, (good + bytes(40))[:n])])
    refused("a bad hybrid share with a good X25519 one beside it", [(HYB, coef(ek, 9, 3329) + pub), (X, pub)])
    got = send(hello([(HYB, coef(ek, 9, 3329) + pub)], alpn=b"spdy/1")); check("with no protocol in common, that alert goes first", got == NO_ALPN, got[:16].hex())
    got = send(hello([HYB.to_bytes(2, "big") + b"\x04\xc1" + good])); check("a share longer than its list: closed, no alert", got == b"", got[:16].hex())
    got = send(hello([(0x0017, b"\4" + os.urandom(64))])); check("neither group: closed, no alert", got == b"", got[:16].hex())
    r = ask(); check("the server still answers", r[:2] == ("200", H), r)
finally:
    srv.kill()
sys.exit(fail)
