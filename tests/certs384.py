"""Certificates with P-384 keys, written byte by byte, so that they can be wrong in one place and still be signed correctly."""
import hashlib, random
from p384 import G, N, mul, sign

rnd = random.Random(5280)
NAME, NOW = b"acme.example.com", 20270115120000


# ---- DER ----
def tlv(t, *parts):
    b = b"".join(parts)
    n = len(b)
    return bytes([t]) + (bytes([n]) if n < 128 else bytes([129, n]) if n < 256 else bytes([130, n >> 8, n & 255])) + b


def num(v): return tlv(2, v.to_bytes(v.bit_length() // 8 + 1, "big"))
def dn(cn): return tlv(48, tlv(49, tlv(48, tlv(6, b"\x55\x04\x03"), tlv(12, cn.encode()))))
def oid(k): return b"\x55\x1d" + bytes([k])
def ext(k, v, crit=False): return tlv(48, tlv(6, oid(k) if isinstance(k, int) else k), b"\x01\x01\xff" if crit else b"", tlv(4, v))
def san(*names): return ext(17, tlv(48, *(tlv(130, n) for n in names)))
def ku(bits, unused=0): return ext(15, tlv(3, bytes([unused, bits])), True)
def eku(*o): return ext(37, tlv(48, *(tlv(6, b"\x2b\x06\x01\x05\x05\x07\x03" + bytes([x])) for x in o)))
def ca(path=None): return ext(19, tlv(48, b"\x01\x01\xff", b"" if path is None else num(path)), True)
def utc(s): return tlv(23, s.encode())


NOT_CA = ext(19, tlv(48), True)
ALG = bytes.fromhex("300a06082a8648ce3d040303")
ALG256 = bytes.fromhex("300a06082a8648ce3d040302")
DATES = utc("260101000000Z") + utc("280101000000Z")
LEAF = [ku(128), eku(1), NOT_CA, san(NAME)]
MID = [ku(134), eku(1), ca(0)]


class Key:
    def __init__(self, d):
        self.d, q = d, mul(d, G)
        self.point = b"\x04" + q[0].to_bytes(48, "big") + q[1].to_bytes(48, "big")
        self.spki = bytes.fromhex("3076301006072a8648ce3d020106052b8104002203620000")[:-1] + self.point

    def sig(self, tbs, h="sha384"):
        r, s = sign(self.d, int.from_bytes(hashlib.new(h, tbs).digest(), "big"), rnd.randrange(1, N))
        return tlv(48, num(r), num(s))


root, mid, mid2, leaf, other = (Key(rnd.randrange(1, N)) for _ in range(5))


def cert(subject, key, issuer, by, exts, dates=DATES, version=b"\xa0\x03\x02\x01\x02", alg=ALG, outer=None, spki=None, tail=b"", sig=None, change=None, serial=None):
    tbs = tlv(48, version, serial or num(rnd.randrange(1, 2**120)), alg, issuer, tlv(48, dates), subject, spki or key.spki, tlv(163, tlv(48, *exts)) if exts is not None else b"", tail)
    if change: tbs = change(tbs)
    return tlv(48, tbs, outer or alg, tlv(3, b"\0", (sig or by.sig)(tbs)))


R, M, M2, L = dn("Test Root"), dn("Test Middle"), dn("Test Lower"), dn("server")
ROOT = cert(R, root, R, root, [ku(6), ca()])
MIDDLE = cert(M, mid, R, root, MID)
def lf(exts=LEAF, **k): return cert(L, leaf, k.pop("issuer", M), k.pop("by", mid), exts, **k)
def md(exts=MID, **k): return cert(k.pop("subject", M), k.pop("key", mid), k.pop("issuer", R), k.pop("by", root), exts, **k)
