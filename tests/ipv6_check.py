"""Spec-level check: the ipv6 definition in http/specs/Lib.antt (mirrored here
clause by clause) accepts exactly RFC 3986's IPv6address ABNF (as a regex)."""
import itertools, random, re

HEX = set(b"0123456789abcdefABCDEF")

def find(c, xs):
    return next((i for i, x in enumerate(xs) if x == c), None)

def rfind(c, xs):
    r = [i for i, x in enumerate(xs) if x == c]
    return r[-1] if r else None

def find2(xs):
    return next((i for i in range(len(xs) - 1) if xs[i] == 58 and xs[i + 1] == 58), None)

def octet_ok(v, l, z): return 1 <= l and v <= 255 and (not z or l == 1)

def v4(xs, d=0, v=0, l=0, z=False):
    for c in xs:
        if c == 46:
            if not (octet_ok(v, l, z) and d < 3): return False
            d, v, l, z = d + 1, 0, 0, False
        else:
            if not (48 <= c <= 57 and l < 3): return False
            z = (c == 48) if l == 0 else z
            v, l = v * 10 + (c - 48), l + 1
    return d == 3 and octet_ok(v, l, z)

def h16s(xs, g=0, k=0):
    for c in xs:
        if c == 58:
            if k == 0: return None
            g, k = g + 1, 0
        else:
            if not (c in HEX and k < 4): return None
            k += 1
    if g == 0 and k == 0: return 0
    if k == 0: return None
    return g + 1

def h16s_v4(xs):
    if find(46, xs) is None: return h16s(xs)
    i = rfind(58, xs)
    if i is None: return 2 if v4(xs) else None
    if not v4(xs[i + 1:]): return None
    n = h16s(xs[:i])
    return None if n is None or n == 0 else n + 2

def ipv6(xs):
    i = find2(xs)
    if i is None:
        n = h16s_v4(xs)
        return n == 8
    a = h16s(xs[:i])
    if a is None: return False
    b = h16s_v4(xs[i + 2:])
    return b is not None and a + b <= 7

# RFC 3986 3.2.2, transcribed alternative by alternative.
h16 = r"[0-9A-Fa-f]{1,4}"
dec = r"(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9][0-9]|[0-9])"
v4re = rf"{dec}\.{dec}\.{dec}\.{dec}"
ls32 = rf"(?:{h16}:{h16}|{v4re})"
alts = [
    rf"(?:{h16}:){{6}}{ls32}",
    rf"::(?:{h16}:){{5}}{ls32}",
    rf"(?:{h16})?::(?:{h16}:){{4}}{ls32}",
    rf"(?:(?:{h16}:){{0,1}}{h16})?::(?:{h16}:){{3}}{ls32}",
    rf"(?:(?:{h16}:){{0,2}}{h16})?::(?:{h16}:){{2}}{ls32}",
    rf"(?:(?:{h16}:){{0,3}}{h16})?::{h16}:{ls32}",
    rf"(?:(?:{h16}:){{0,4}}{h16})?::{ls32}",
    rf"(?:(?:{h16}:){{0,5}}{h16})?::{h16}",
    rf"(?:(?:{h16}:){{0,6}}{h16})?::",
]
abnf = re.compile("(?:" + "|".join(alts) + r")\Z")

def check(s):
    want = abnf.match(s) is not None
    got = ipv6(s.encode())
    if want != got:
        raise SystemExit(f"MISMATCH {s!r}: abnf={want} spec={got}")
    return want

n = yes = 0
for length in range(0, 10):
    for t in itertools.product("0f:.g", repeat=length):
        yes += check("".join(t)); n += 1
for length in range(10, 13):
    for t in itertools.product("1:.", repeat=length):
        yes += check("".join(t)); n += 1
rng = random.Random(1)
parts = ["0", "1", "ff", "abcd", "12345", "", "1.2.3.4", "255.255.255.255", "256.1.1.1", "01.1.1.1", "1.2.3"]
for _ in range(400000):
    k = rng.randint(1, 10)
    groups = [rng.choice(parts) for _ in range(k)]
    s = ":".join(groups)
    if rng.random() < 0.5:
        p = rng.randint(0, len(s)); s = s[:p] + rng.choice(["::", ":", "", "."]) + s[p:]
    yes += check(s); n += 1
print(f"ipv6 spec agrees with the RFC 3986 ABNF on {n} strings ({yes} valid)")
