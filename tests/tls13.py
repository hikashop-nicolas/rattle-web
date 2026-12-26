"""The server's side of TLS 1.3 (RFC 8446) with one suite, AES-128-GCM, written to be wrong in one place at a time (client_openssl.py)."""
import hashlib, hmac, os, struct

P = 2**255 - 19


def x25519(k, u):
    k = int.from_bytes(k, "little") & ~7 & (2**254 - 1) | 2**254
    x1 = int.from_bytes(u, "little") & (2**255 - 1)
    x2, z2, x3, z3, swap = 1, 0, x1, 1, 0
    for t in range(254, -1, -1):
        b = k >> t & 1
        if swap ^ b: x2, x3, z2, z3 = x3, x2, z3, z2
        swap = b
        a, c = (x2 + z2) % P, (x2 - z2) % P
        aa, bb = a * a % P, c * c % P
        e = aa - bb
        da, cb = (x3 - z3) * a % P, (x3 + z3) * c % P
        x3, z3 = (da + cb) ** 2 % P, x1 * (da - cb) ** 2 % P
        x2, z2 = aa * bb % P, e * (aa + 121665 * e) % P
    if swap: x2, z2 = x3, z3
    return (x2 * pow(z2, P - 2, P) % P).to_bytes(32, "little")


def xt(a): return (a << 1 ^ (0x1b if a & 128 else 0)) & 255


SBOX = [99]
_exp, _x = [], 1
for _ in range(255):
    _exp.append(_x)
    _x ^= xt(_x)
for _i in range(1, 256):
    _v = _exp[(255 - _exp.index(_i)) % 255]
    SBOX.append(_v ^ 99 ^ ((_v * 257 >> 7 ^ _v * 257 >> 6 ^ _v * 257 >> 5 ^ _v * 257 >> 4) & 255))


def expand(key):
    w, r = [list(key[i:i + 4]) for i in range(0, 16, 4)], 1
    for i in range(4, 44):
        t = w[i - 1]
        if i % 4 == 0:
            t = [SBOX[b] for b in t[1:] + t[:1]]
            t[0] ^= r
            r = xt(r)
        w.append([a ^ b for a, b in zip(w[i - 4], t)])
    return [sum(w[i:i + 4], []) for i in range(0, 44, 4)]


def aes(rk, block):
    s = [a ^ b for a, b in zip(block, rk[0])]
    for r in range(1, 11):
        s = [SBOX[s[(i + 4 * (i % 4)) % 16]] for i in range(16)]
        if r < 10:
            o = []
            for c in range(0, 16, 4):
                a = s[c:c + 4]
                x = a[0] ^ a[1] ^ a[2] ^ a[3]
                o += [a[i] ^ x ^ xt(a[i] ^ a[(i + 1) % 4]) for i in range(4)]
            s = o
        s = [a ^ b for a, b in zip(s, rk[r])]
    return bytes(s)


class Gcm:
    def __init__(self, key):
        self.rk = expand(key)
        h = int.from_bytes(aes(self.rk, bytes(16)), "big")
        self.table = []
        for _ in range(128):
            self.table.append(h)
            h = h >> 1 ^ (0xe1 << 120 if h & 1 else 0)

    def crypt(self, n, m):
        o = b"".join(aes(self.rk, n + struct.pack(">I", i + 2)) for i in range((len(m) + 15) // 16))
        return bytes(a ^ b for a, b in zip(m, o))

    def tag(self, n, aad, c):
        y = 0
        for d in (aad, c, struct.pack(">QQ", len(aad) * 8, len(c) * 8)):
            for i in range(0, len(d), 16):
                y ^= int.from_bytes(d[i:i + 16].ljust(16, b"\0"), "big")
                z = 0
                for b in range(128):
                    if y >> 127 - b & 1: z ^= self.table[b]
                y = z
        return (y ^ int.from_bytes(aes(self.rk, n + b"\0\0\0\1"), "big")).to_bytes(16, "big")


def h256(m): return hashlib.sha256(m).digest()
def mac(k, m): return hmac.new(k, m, hashlib.sha256).digest()


def label(secret, name, ctx, n):
    info = struct.pack(">H", n) + bytes([len(name) + 6]) + b"tls13 " + name + bytes([len(ctx)]) + ctx
    return mac(secret, info + b"\1")[:n]


class Side:
    """One direction: records under a traffic secret."""
    def __init__(self, secret):
        self.secret, self.seq = secret, 0
        self.gcm, self.iv = Gcm(label(secret, b"key", b"", 16)), label(secret, b"iv", b"", 12)

    def nonce(self):
        n = (int.from_bytes(self.iv, "big") ^ self.seq).to_bytes(12, "big")
        self.seq += 1
        return n

    def seal(self, ty, m, pad=0):
        i = m + bytes([ty]) + bytes(pad)
        aad, n = struct.pack(">BHH", 23, 0x0303, len(i) + 16), self.nonce()
        c = self.gcm.crypt(n, i)
        return aad + c + self.gcm.tag(n, aad, c)

    def open(self, h, b):
        n = self.nonce()
        assert self.gcm.tag(n, h, b[:-16]) == b[-16:]
        i = self.gcm.crypt(n, b[:-16]).rstrip(b"\0")
        return i[-1], i[:-1]


def msg(t, b): return bytes([t]) + len(b).to_bytes(3, "big") + b
def vec(b, n=2): return len(b).to_bytes(n, "big") + b
def plain(t, m): return struct.pack(">BHH", t, 0x0303, len(m)) + m


def read(s, n):
    o = b""
    while len(o) < n:
        d = s.recv(n - len(o))
        if not d: raise EOFError
        o += d
    return o


def record(s):
    h = read(s, 5)
    return h, read(s, h[3] * 256 + h[4])


VERSION = b"\0\x2b\0\2\3\4"
ALG = b"\5\3"


def serve(s, chain, sign, **o):
    """One connection; sign(message) gives a signature. The words of o each change one thing; without them it is a correct server."""
    get = lambda k, d: o.get(k, d)
    _, ch = record(s)
    i = ch.index(b"\0\x33\0\x26\0\x24\0\x1d\0\x20") + 10
    sk = os.urandom(32)
    pk = get("share", x25519(sk, (9).to_bytes(32, "little")))
    key = b"\0\x33\0\x24\0\x1d\0\x20" + pk
    exts = get("sh_exts", lambda v, k: v + k)(VERSION, key)
    sh = get("sh", lambda m: m)(msg(2, b"\3\3" + get("random", os.urandom(32)) + get("sid", b"\0") + get("suite", b"\x13\1") + b"\0" + vec(exts)))
    s.sendall(get("before", b"") + plain(22, sh) + get("ccs", b""))
    early = mac(bytes(32), bytes(32))
    hs = mac(label(early, b"derived", h256(b""), 32), x25519(sk, ch[i:i + 32]))
    t = ch + sh
    out, back = Side(label(hs, b"s hs traffic", h256(t), 32)), Side(label(hs, b"c hs traffic", h256(t), 32))
    ee = msg(8, get("ee", vec(b"")))
    cert = msg(11, get("cert", get("context", b"\0") + vec(b"".join(vec(c, 3) + get("cert_ext", b"\0\0") for c in chain), 3)))
    pre = t + ee + get("request", b"") + cert
    what = get("signed", lambda t: b" " * 64 + b"TLS 1.3, server CertificateVerify\0" + h256(t))(pre)
    cv = msg(15, get("cv", lambda g: ALG + vec(g))(sign(what)))
    vd = mac(label(out.secret, b"finished", b"", 32), h256(pre + cv))
    fin = msg(20, get("fin", lambda v: v)(vd))
    parts = get("order", lambda *m: b"".join(m))(ee, get("request", b"") + cert, cv, fin) + get("more", b"")
    size, pad = get("size", 16384), get("pad", 0)
    for a in range(0, len(parts), size): s.sendall(out.seal(get("inner", 22), parts[a:a + size], pad))
    t = pre + cv + fin
    while True:
        h, b = record(s)
        if h[0] != 20: break
    ty, m = back.open(h, b)
    assert ty == 22 and m == msg(20, mac(label(back.secret, b"finished", b"", 32), h256(t))), "the client's Finished"
    ms = mac(label(hs, b"derived", h256(b""), 32), bytes(32))
    out, back = Side(label(ms, b"s ap traffic", h256(t), 32)), Side(label(ms, b"c ap traffic", h256(t), 32))
    ty, m = back.open(*record(s))
    assert ty == 23
    for ty, d, pad in get("answer", lambda q: [(23, q, 0), (21, b"\1\0", 0)])(m):
        s.sendall(out.seal(ty, d, pad))
    if get("wait", True):
        ty, m = back.open(*record(s))
        assert (ty, m) == (21, b"\1\0"), "the client's close_notify"
