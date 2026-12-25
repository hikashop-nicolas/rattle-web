#!/usr/bin/env python3
"""SHA-384 and the check of P-384 signatures against others: p384_openssl.py TLSPROBE

TLSPROBE is out/tlsprobe (tools/tlsverdict.sh). Hashes: Python's hashlib. Signatures: keys and signatures that the
openssl command makes, and corner cases whose right answer comes from a plain second reading of FIPS 186-5 in Python."""
import hashlib, os, random, re, subprocess, sys, tempfile

probe = sys.argv[1]
rnd = random.Random(384)
P = 2**384 - 2**128 - 2**96 + 2**32 - 1
N = 0xffffffffffffffffffffffffffffffffffffffffffffffffc7634d81f4372ddf581a0db248b0a77aecec196accc52973
B = 0xb3312fa7e23ee7e4988e056be3f82d19181d9c6efe8141120314088f5013875ac656398d8a2ed19d2a85c8edd3ec2aef
G = (0xaa87ca22be8b05378eb1c71ef320ad746e1d3b628ba79b9859f741e082542a385502f25dbf55296c3a545e3872760ab7,
     0x3617de4a96262c6f5d9e98bf9292dc29f8f41dbd289a147ce9da3113b5f0b8c00a60b1ce1d7e819d7a431d7c90ea0e5f)
bad = 0


def check(name, ok, note=""):
    global bad
    bad += not ok
    print(("PASS " if ok else "FAIL ") + name + (": " + note if note else ""), flush=True)


def ask(lines):
    r = subprocess.run([probe], input="".join(l + "\n" for l in lines).encode(), stdout=subprocess.PIPE, timeout=600)
    out = r.stdout.decode().split("\n")[:-1]
    if r.returncode or len(out) != len(lines):
        check("the test program answers every line", False, f"exit {r.returncode}, {len(out)} of {len(lines)}")
        sys.exit(1)
    return out


def add(p, q):
    if p is None or q is None: return q if p is None else p
    if p[0] == q[0]:
        if (p[1] + q[1]) % P == 0: return None
        l = (3 * p[0]**2 - 3) * pow(2 * p[1], -1, P)
    else: l = (q[1] - p[1]) * pow(q[0] - p[0], -1, P)
    x = (l * l - p[0] - q[0]) % P
    return x, (l * (p[0] - x) - p[1]) % P


def mul(k, p):
    r = None
    while k:
        if k & 1: r = add(r, p)
        p, k = add(p, p), k >> 1
    return r


def right(q, h, r, s):
    if not (q[0] < P and q[1] < P and (q[1]**2 - q[0]**3 + 3 * q[0] - B) % P == 0 and 0 < r < N and 0 < s < N): return False
    w = pow(s, -1, N)
    p = add(mul(h * w % N, G), mul(r * w % N, q))
    return p is not None and p[0] % N == r


o = lambda v: v.to_bytes(48, "big").hex()
line = lambda q, h, r, s: f"ecdsa384 04{o(q[0])}{o(q[1])} {o(h)} {o(r)}{o(s)}"

# ---- SHA-384: every length around the block's edges, then larger ones ----
msgs = [rnd.randbytes(n) for n in list(range(400)) + [1000, 1023, 1024, 4096, 16384]]
got = ask(["sha384 " + m.hex() for m in msgs])
wrong = [len(m) for m, g in zip(msgs, got) if g != hashlib.sha384(m).hexdigest()]
check(f"SHA-384 of {len(msgs)} messages agrees with hashlib", not wrong, f"lengths {wrong[:5]}" if wrong else "")

# ---- Signatures by openssl ----
good, qs = [], []
with tempfile.TemporaryDirectory() as d:
    run = lambda *a: subprocess.run(["openssl", *a], cwd=d, check=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    for k in range(4):
        run("ecparam", "-name", "secp384r1", "-genkey", "-noout", "-out", "k.pem")
        pub = run("ec", "-in", "k.pem", "-pubout", "-outform", "DER")[-97:]
        for i in range(5):
            m = rnd.randbytes(50 + i)
            open(os.path.join(d, "m"), "wb").write(m)
            der = run("dgst", "-sha384", "-sign", "k.pem", "m")
            n = der[3]
            r, s = int.from_bytes(der[4:4 + n], "big"), int.from_bytes(der[6 + n:], "big")
            q = (int.from_bytes(pub[1:49], "big"), int.from_bytes(pub[49:], "big"))
            good.append((q, int.from_bytes(hashlib.sha384(m).digest(), "big"), r, s))
got = ask([line(*g) for g in good])
check(f"{len(good)} signatures by openssl are accepted", got == ["1"] * len(good), "".join(got))
other = []
for i, (q, h, r, s) in enumerate(good):
    bit = 1 << rnd.randrange(384)
    other += [(q, h ^ bit, r, s), (q, h, r ^ bit, s), (q, h, r, s ^ bit), (good[(i + 5) % len(good)][0], h, r, s), (q, h, s, r)]
other = [c for c in other if c[2] < 2**384 and c[3] < 2**384]
got = ask([line(*c) for c in other])
check(f"{len(other)} with one bit changed, another key or r and s exchanged are refused", got == ["0"] * len(other), "".join(got))

# ---- Corners, against the second reading ----
q, h, r, s = good[0]
d = 5  # A small key: doublings and the point at infinity come up inside the sums.
def sign(d, h, k):
    r = mul(k, G)[0] % N
    return r, pow(k, -1, N) * (h + r * d) % N
corners = {
    "r is 0": (q, h, 0, s), "s is 0": (q, h, r, 0), "r is n": (q, h, N, s), "s is n": (q, h, r, N),
    "s is n - s": (q, h, r, N - s), "r and s are the largest": (q, h, 2**384 - 1, 2**384 - 1),
    "the key is 0, 0": ((0, 0), h, r, s), "the key's x is p": ((P, q[1]), h, r, s), "the key's y is p": ((q[0], P), h, r, s),
    "the key is off the curve": ((q[0], q[1] ^ 1), h, r, s), "the key's other y": ((q[0], P - q[1]), h, r, s),
}
for key in (1, 2, 5, N - 1):
    for hv in (0, 1, N - 1, N, 2**384 - 1):
        for k in (1, 2, 7):
            rs = sign(key, hv, k)
            corners[f"key {'n - 1' if key > 9 else key}, hash {hv if hv < 9 else hex(hv)[:4] + '..' + hex(hv)[-3:]}, k {k}"] = (mul(key, G), hv, *rs)
rs = r
corners["the sum is the point at infinity"] = (mul(d, G), (-rs * d) % N, rs, s)
names = list(corners)
got = ask([line(*corners[n]) for n in names])
want = ["1" if right(*corners[n]) else "0" for n in names]
for n, g, w in zip(names, got, want):
    if g != w: check(n, False, f"{g}, not {w}")
check(f"{len(names)} corner cases agree, {want.count('1')} accepted and {want.count('0')} refused", got == want and "1" in want and "0" in want)

# ---- Bytes that are no such signature at all ----
k, hh, sg = "04" + o(q[0]) + o(q[1]), o(h), o(r) + o(s)
odd = [f"ecdsa384 {a} {b} {c}" for a, b, c in ((k[:-2], hh, sg), (k + "00", hh, sg), ("02" + k[2:], hh, sg), ("00" + k[2:], hh, sg),
       (k, hh[:-2], sg), (k, hh + "00", sg), (k, hh, sg[:-2]), (k, hh, sg + "00"))]
got = ask(odd)
check(f"{len(odd)} of a wrong length or form are refused", got == ["0"] * len(odd), "".join(got))
print("result: " + ("FAIL" if bad else "PASS"))
sys.exit(bad != 0)
