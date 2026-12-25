#!/usr/bin/env python3
"""A server's certificate and those above it, checked to a root, against openssl: chain_openssl.py TLSPROBE

TLSPROBE is out/tlsprobe (tools/tlsverdict.sh). The certificates are written here, byte by byte, so that they can be wrong in one
place and still be signed correctly. What the program accepts, openssl must accept too; where it is stricter, the case says so."""
import base64, calendar, hashlib, os, random, re, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from p384 import G, N, mul, sign

probe = sys.argv[1]
here = os.path.dirname(os.path.abspath(__file__))
rnd = random.Random(5280)
NAME, NOW = b"acme.example.com", 20270115120000
bad = 0


def check(name, ok, note=""):
    global bad
    bad += not ok
    print(("PASS " if ok else "FAIL ") + name + (": " + note if note else ""), flush=True)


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


good = lf()
# Name of the case: chain, name, time, what the program answers, and whether openssl answers otherwise.
cases = {}
def case(name, chain, want, differs=False, host=NAME, now=NOW): cases[name] = (chain, host, now, want, differs)


# ---- Accepted ----
case("one authority between", [good, MIDDLE], True)
case("the root signed it", [lf(issuer=R, by=root)], True)
case("two authorities between", [lf(issuer=M2, by=mid2), md([ku(6), ca(0)], subject=M2, key=mid2, issuer=M, by=mid), md([ku(6), ca(1)])], True)
case("the root comes along", [good, MIDDLE, ROOT], True)
case("a certificate too many at the end", [good, MIDDLE, lf(issuer=R, by=other)], True)
case("several names", [lf([ku(128), san(b"a.example", NAME, b"b.example")]), MIDDLE], True)
case("another kind of name before it", [lf([ku(128), ext(17, tlv(48, tlv(135, b"\x7f\0\0\1"), tlv(130, NAME)))]), MIDDLE], True)
case("no keyUsage and no extKeyUsage", [lf([san(NAME)]), md([ca()])], True)
case("servers among other uses", [lf([eku(2, 1), san(NAME)]), MIDDLE], True)
case("an unknown extension that is not critical", [lf(LEAF + [ext(b"\x2a\x03\x04", b"\x05\x00")]), MIDDLE], True)
case("the last second", [good, MIDDLE], True, True, now=20280101000000)  # openssl counts it as late; RFC 5280 4.1.2.5 includes it.
case("the first second", [good, MIDDLE], True, now=20260101000000)
case("dates with four digits for the year", [lf(dates=tlv(24, b"20260101000000Z") + tlv(24, b"20510101000000Z")), MIDDLE], True)
case("dates of the last century", [lf(dates=utc("990101000000Z") + utc("280101000000Z")), MIDDLE], True)
case("a long serial number", [lf(serial=num(2**158 + 1)), MIDDLE], True)

# ---- Who signed ----
case("another key signed the server's", [lf(by=other), MIDDLE], False)
case("another key signed the middle one", [good, md(by=other)], False)
case("an unknown root", [good, md(issuer=dn("Other Root"), by=other)], False)
case("the root's name with another key", [lf(issuer=R, by=other)], False)
case("the issuer has another name", [good, md(subject=M2)], False)
case("the middle one is missing", [good], False)
case("in the wrong order", [MIDDLE, good], False)
case("nothing", [], False)
case("signed by itself", [cert(L, leaf, L, leaf, LEAF)], False)
case("the middle one is no authority", [good, md([ku(134), NOT_CA])], False)
case("the middle one says nothing about being an authority", [good, md([ku(134)])], False)
case("a server's certificate signs another", [cert(L, other, L, leaf, LEAF), lf(), MIDDLE], False)
case("the middle one may not sign certificates", [good, md([ku(130), ca(0)])], False)
case("the middle one is not for servers", [good, md([ku(134), eku(2), ca(0)])], False)
case("more authorities than allowed", [lf(issuer=M2, by=mid2), md([ku(6), ca(0)], subject=M2, key=mid2, issuer=M, by=mid), md([ku(6), ca(0)])], False)
case("ten above the server's", [good] + [MIDDLE] * 10, False, True)

# ---- When ----
case("a second too late", [good, MIDDLE], False, now=20280101000001)
case("a second too early", [good, MIDDLE], False, now=20251231235959)
case("the middle one is out of date", [good, md(dates=utc("250101000000Z") + utc("270101000000Z"))], False)
case("the middle one is not valid yet", [good, md(dates=utc("270201000000Z") + utc("280101000000Z"))], False)
case("a date without Z", [lf(dates=utc("2601010000000") + utc("280101000000Z")), MIDDLE], False)
case("a date with an offset", [lf(dates=utc("260101000000+0000") + utc("280101000000Z")), MIDDLE], False)
case("a date without seconds", [lf(dates=utc("2601010000Z") + utc("280101000000Z")), MIDDLE], False)
case("a letter in a date", [lf(dates=utc("26010100000aZ") + utc("280101000000Z")), MIDDLE], False)
case("month 13", [lf(dates=utc("260101000000Z") + utc("271301000000Z")), MIDDLE], False)
case("day 0", [lf(dates=utc("260100000000Z") + utc("280101000000Z")), MIDDLE], False)
case("hour 24", [lf(dates=utc("260101240000Z") + utc("280101000000Z")), MIDDLE], False)
case("one date only", [lf(dates=utc("280101000000Z")), MIDDLE], False)
case("three dates", [lf(dates=DATES + utc("280101000000Z")), MIDDLE], False)

# ---- For whom ----
case("another name", [lf([san(b"other.example.com")]), MIDDLE], False)
case("a longer name", [lf([san(NAME + b".evil.example")]), MIDDLE], False)
case("a zero byte after the name", [lf([san(NAME + b"\0.evil.example")]), MIDDLE], False)
case("the name's start", [lf([san(NAME[:-1])]), MIDDLE], False)
case("no names", [lf([ku(128)]), MIDDLE], False)
case("the name in the subject only", [cert(dn(NAME.decode()), leaf, M, mid, [ku(128)]), MIDDLE], False, True)
case("the name as a mail address", [lf([ext(17, tlv(48, tlv(129, NAME)))]), MIDDLE], False)
case("a wildcard", [lf([san(b"*.example.com")]), MIDDLE], False, True)
case("the name in capitals", [lf([san(NAME.upper())]), MIDDLE], False, True)
case("not for servers", [lf([ku(128), eku(2), san(NAME)]), MIDDLE], False)
case("the key may not sign", [lf([ku(8), san(NAME)]), MIDDLE], False, True)

# ---- Extensions ----
case("an unknown critical extension", [lf(LEAF + [ext(b"\x2a\x03\x04", b"\x05\x00", True)]), MIDDLE], False)
case("an unknown critical extension above", [good, md(MID + [ext(b"\x2a\x03\x04", b"\x05\x00", True)])], False)
case("name constraints above, critical", [good, md(MID + [ext(30, tlv(48, tlv(160, tlv(48, tlv(130, b"other.example")))), True)])], False)
case("name constraints above, not critical", [good, md(MID + [ext(30, tlv(48, tlv(160, tlv(48, tlv(130, b"example.com")))))])], False, True)
case("the names given twice", [lf(LEAF + [san(b"b.example")]), MIDDLE], False)
case("an authority, then not one", [good, md(MID + [NOT_CA])], False)
case("no extensions", [lf(None), MIDDLE], False)
case("critical as FALSE", [lf([tlv(48, tlv(6, oid(17)), b"\x01\x01\x00", tlv(4, tlv(48, tlv(130, NAME))))]), MIDDLE], False, True)
case("critical as 1", [lf([tlv(48, tlv(6, oid(17)), b"\x01\x01\x01", tlv(4, tlv(48, tlv(130, NAME))))]), MIDDLE], False, True)
case("an empty value", [lf([ext(17, b"")]), MIDDLE], False)
case("keyUsage with 8 unused bits", [lf([ku(128, 8), san(NAME)]), MIDDLE], False)
case("basicConstraints that is no sequence", [lf([ext(19, b"\x05\x00"), san(NAME)]), MIDDLE], False)
case("bytes after the names", [lf([ext(17, tlv(48, tlv(130, NAME)) + b"\0")]), MIDDLE], False, True)
case("room below zero", [good, md([ku(134), ext(19, tlv(48, b"\x01\x01\xff", b"\x02\x01\xff"), True)])], False)

# ---- Forms ----
case("signed with SHA-256", [lf(alg=ALG256, sig=lambda t: mid.sig(t, "sha256")), MIDDLE], False, True)
case("two algorithms", [lf(outer=ALG256), MIDDLE], False)
case("version 1", [lf(version=b""), MIDDLE], False, True)
case("version 2", [lf(version=b"\xa0\x03\x02\x01\x01"), MIDDLE], False, True)
case("a point off the curve above", [good, md(spki=mid.spki[:-1] + bytes([mid.spki[-1] ^ 1]))], False)
case("a compressed key above", [good, md(spki=tlv(48, mid.spki[2:20], tlv(3, b"\0" + bytes([2 + (mid.point[-1] & 1)]) + mid.point[1:49])))], False, True)
case("bytes after the extensions", [lf(tail=b"\x05\x00"), MIDDLE], False)
case("bytes after the certificate", [good + b"\0", MIDDLE], False, True)
case("a certificate cut short", [good[:-1], MIDDLE], False)
case("an empty certificate", [b"", MIDDLE], False)
case("a long form of a short length", [lf(sig=lambda t: (lambda s: b"\x30\x81" + s[1:])(mid.sig(t))), MIDDLE], False)
case("a signature of zeros", [lf(sig=lambda t: tlv(48, num(0), num(0))), MIDDLE], False)
case("a negative number in the signature", [lf(sig=lambda t: tlv(48, tlv(2, b"\xff"), num(5))), MIDDLE], False)
case("a zero too many in the signature", [lf(sig=lambda t: (lambda s: tlv(48, tlv(2, b"\0\0" + s[4:4 + s[3]].lstrip(b"\0")), s[4 + s[3]:]))(mid.sig(t))), MIDDLE], False)
case("a number of 49 bytes in the signature", [lf(sig=lambda t: tlv(48, num(2**385), num(5))), MIDDLE], False)


def line(chain, host, now, name=R[2:], key=root.point):
    return " ".join(["chain", host.hex(), now.to_bytes(7, "big").hex(), name.hex(), key.hex()] + [c.hex() for c in chain])


def ask(lines):
    n = min(8, os.cpu_count() or 1)
    def run(part):
        r = subprocess.run([probe], input="".join(l + "\n" for l in part).encode(), stdout=subprocess.PIPE, timeout=600)
        return r.returncode, r.stdout.decode().split("\n")[:-1]
    with ThreadPoolExecutor(n) as pool: got = list(pool.map(run, [lines[i::n] for i in range(n)]))
    out = [None] * len(lines)
    for i, (code, a) in enumerate(got):
        if code or len(a) != len(lines[i::n]):
            check("the test program answers every line", False, f"exit {code}")
            sys.exit(1)
        out[i::n] = a
    return out


def pem(c): return "-----BEGIN CERTIFICATE-----\n" + "\n".join(re.findall(".{1,64}", base64.b64encode(c).decode())) + "\n-----END CERTIFICATE-----\n"


def openssl(chain, host, now):
    """Whether openssl accepts the chain, by its own path from the first certificate."""
    if not chain: return False
    t = calendar.timegm(time.strptime(str(now), "%Y%m%d%H%M%S"))
    with tempfile.TemporaryDirectory() as d:
        for f, cs in (("leaf", chain[:1]), ("above", chain[1:]), ("root", [ROOT])): open(f"{d}/{f}", "w").write("".join(map(pem, cs)))
        above = ["-untrusted", "above"] if chain[1:] else []
        r = subprocess.run(["openssl", "verify", "-CAfile", "root", *above, "-attime", str(t), "-purpose", "sslserver", "-verify_hostname", host.decode(), "leaf"], cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return r.returncode == 0 and b"leaf: OK" in r.stdout


def both(cs):
    with ThreadPoolExecutor(8) as pool: theirs = list(pool.map(lambda c: openssl(*c), cs))
    return ask([line(*c) for c in cs]), theirs


names = list(cases)
ours, theirs = both([cases[n][:3] for n in names])
seen = {True: 0, False: 0}
for n, a, t in zip(names, ours, theirs):
    chain, _, _, want, differs = cases[n]
    right = leaf.point.hex() if want else "none"
    seen[want] += a == right
    if a != right: check(n, False, f"the program says {a[:12]}")
    if (t != want) != differs: check(n, False, f"openssl {'accepts' if t else 'refuses'} it, and the case does not say so")
total = {w: sum(c[3] == w for c in cases.values()) for w in (True, False)}
check(f"{total[True]} chains are accepted, and the key is the server's", seen[True] == total[True])
check(f"{total[False]} chains with one thing wrong are refused", seen[False] == total[False])

# ---- One bit changed anywhere: nothing of it may be accepted, except in a certificate that is not needed ----
flips = []
for _ in range(400):
    c = [bytearray(good), bytearray(MIDDLE)]
    k = rnd.randrange(2)
    i = rnd.randrange(len(c[k]))
    c[k][i] ^= 1 << rnd.randrange(8)
    flips.append(([bytes(x) for x in c], NAME, NOW))
got = ask([line(*f) for f in flips])
check(f"{len(flips)} chains with one bit changed are refused", got == ["none"] * len(flips), f"{len(flips) - got.count('none')} accepted")

# ---- Bytes changed before the authority signs: what the program accepts, openssl accepts ----
# Except where the bytes changed are the server's key, which ecdsa384 refuses if it is no point of the curve, its subject, a serial
# number or an unknown extension's identifier: nobody reads those.
def unread(chain):
    return L not in chain[0] or any(b":BAD " in subprocess.run(["openssl", "asn1parse", "-inform", "DER"], input=c, stdout=subprocess.PIPE).stdout for c in chain)
odd = []
def damage(t):
    b = bytearray(t)
    for _ in range(rnd.choice((1, 1, 2))):
        i = rnd.randrange(len(b))
        how = rnd.randrange(3)
        if how == 0: b[i] = rnd.randrange(256)
        elif how == 1: b[i] ^= 1 << rnd.randrange(8)
        else: b[i:i + 1] = rnd.choice((b"", bytes([b[i]] * 2)))
    return bytes(b)
for _ in range(int(os.environ.get("ODD", "400"))): odd.append(([lf(change=damage), MIDDLE] if rnd.random() < .6 else [good, md(change=damage)], NAME, NOW))
ours, theirs = both(odd)
loose = [i for i, (a, t) in enumerate(zip(ours, theirs)) if a == leaf.point.hex() and not t and not unread(odd[i][0])]
yes = len(ours) - ours.count("none")
check(f"of {len(odd)} certificates damaged before they were signed, openssl accepts what the program accepts ({yes})", not loose and yes > 0, f"not {len(loose)}, such as {' '.join(c.hex() for c in odd[loose[0]][0])[:3000]}" if loose else "")

# ---- Let's Encrypt's own service, as it was on 26 December 2026 ----
real = [base64.b64decode(b) for b in re.findall(r"-----BEGIN CERTIFICATE-----(.*?)-----END", open(f"{here}/letsencrypt_chain.pem").read(), re.S)]
def inside(b, n):
    """The items of b, n levels down along the first one."""
    out, i = [], 0
    while i < len(b):
        h, l = (2, b[i + 1]) if b[i + 1] < 128 else (2 + b[i + 1] - 128, int.from_bytes(b[i + 2:i + 2 + b[i + 1] - 128], "big"))
        out.append((b[i:i + h + l], b[i + h:i + h + l]))
        i += h + l
    return out if n == 0 else inside(out[0][1], n - 1)
def of(c):
    f = inside(c, 2)
    return f[5][1], f[6][0][-97:]
host = b"acme-v02.api.letsencrypt.org"
ye, x2 = of(real[2]), of(real[3])
now = 20261226000000
want = of(real[0])[1].hex()
got = ask([line(real, host, now, *ye), line(real, host, now, *x2), line(real[:2], host, now, *ye), line(real[:2], host, now, *x2), line(real, b"example.com", now, *ye), line(real, host, 20270401000000, *ye), line(real, host, now, x2[0], ye[1])])
check("Let's Encrypt's service is accepted up to Root YE and up to ISRG Root X2, and refused for another name, later, or with another root", got == [want] * 3 + ["none"] * 4, " ".join(g[:8] for g in got))
print("result: " + ("FAIL" if bad else "PASS"))
sys.exit(bad != 0)
