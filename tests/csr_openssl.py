#!/usr/bin/env python3
"""Signed messages and certificate requests with P-256 keys, read and checked by openssl (ACME-PLAN.md phase 4).

  python3 tests/csr_openssl.py TLSPROBE

One PASS or FAIL line per check; exit 1 if any fails.
"""
import os, random, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor

rnd = random.Random(1)
N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
fail = 0


def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:600], flush=True)
    fail |= not ok


def ask(lines):
    o = subprocess.run([sys.argv[1]], input=b"".join(b" ".join([l[0]] + [w.hex().encode() for w in l[1:]]) + b"\n" for l in lines), stdout=subprocess.PIPE, timeout=120)
    return [None if a == b"none" else bytes.fromhex(a.decode()) for a in o.stdout.split(b"\n")[:-1]]


def ssl(*a, data=None):
    r = subprocess.run(["openssl", *a], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return r.returncode, r.stdout, r.stderr


tmp = tempfile.mkdtemp()
def put(name, b):
    p = os.path.join(tmp, name)
    with open(p, "wb") as f: f.write(b)
    return p


def public(d, name):
    """The public key of d as a file, by openssl alone."""
    sec1 = bytes.fromhex("30310201010420") + d + bytes.fromhex("a00a06082a8648ce3d030107")
    c, out, err = ssl("ec", "-inform", "DER", "-pubout", "-outform", "DER", data=sec1)
    assert c == 0, err
    return put(name, out), out


def integer(b):
    b = b.lstrip(b"\0") or b"\0"
    b = b"\0" * (b[0] > 127) + b
    return b"\2" + bytes([len(b)]) + b


keys = [rnd.randrange(1, N).to_bytes(32, "big") for _ in range(20)] + [(1).to_bytes(32, "big"), (N - 1).to_bytes(32, "big"), (255).to_bytes(32, "big")]
with ThreadPoolExecutor(8) as ex: pubs = list(ex.map(lambda i: public(keys[i], f"k{i}"), range(len(keys))))

jobs = [(i % len(keys), rnd.randbytes(rnd.choice([0, 1, 55, 56, 64, 300, 5000]))) for i in range(120)]
sigs = ask([(b"sign", keys[k], m) for k, m in jobs])


def good(i):
    (k, m), s = jobs[i], sigs[i]
    if s is None or len(s) != 64: return False
    b = integer(s[:32]) + integer(s[32:])
    return ssl("dgst", "-sha256", "-verify", pubs[k][0], "-keyform", "DER", "-signature", put(f"s{i}", b"\x30" + bytes([len(b)]) + b), put(f"m{i}", m))[0] == 0


with ThreadPoolExecutor(8) as ex: bad = [i for i, ok in enumerate(ex.map(good, range(len(jobs)))) if not ok]
check(f"{len(jobs)} signatures with {len(keys)} keys: openssl accepts them", not bad, bad)

# RFC 6979 A.2.5: the message "sample" with SHA-256.
d = bytes.fromhex("C9AFA9D845BA75166B5C215767B1D6934E50C3DB36E89B127B8A622B120F6721")
want = "EFD48B2AACB6A8FD1140DD9CD45E81D69D2C877B56AAF991C34D0EA84EAF3716F7CB1C942D657C41D436C7A1B6E29F65F3E900DBB9AFF4064DC4AB2F843ACDA8"
check("the published signature of RFC 6979 A.2.5", ask([(b"sign", d, b"sample")])[0] == bytes.fromhex(want))

label = lambda: "".join(rnd.choice("abcdefghijklmnopqrstuvwxyz0123456789-") for _ in range(rnd.randint(1, 60))).strip("-") or "a"
sets = [["example.com"], ["example.com", "www.example.com"], ["xn--bcher-kva.example"], [".".join(["a" * 63] * 3 + ["b" * 61])],
        [f"n{i}.example.com" for i in range(100)], [".".join(["c" * 60] * 4)] * 100] + [[f"{label()}.{label()}.net" for _ in range(rnd.randint(1, 12))] for _ in range(40)]
reqs = ask([(b"csr", keys[i % len(keys)], *[n.encode() for n in s]) for i, s in enumerate(sets)])


def right(i):
    r = reqs[i]
    if r is None: return "none"
    c, out, err = ssl("req", "-inform", "DER", "-noout", "-verify", "-text", "-nameopt", "RFC2253", data=r)
    t = out.decode()
    if c or b"verify OK" not in out + err: return f"signature: {err[:200]}"
    names = re.findall(r"DNS:([^,\s]+)", t)
    if names != sets[i]: return f"names {names[:3]}"
    if not re.search(r"Version: 1 \(0x0\)\s+Subject:\s*\n", t) or "ecdsa-with-SHA256" not in t: return t[:300]
    c, out, err = ssl("req", "-inform", "DER", "-noout", "-pubkey", data=r)
    c, out, err = ssl("pkey", "-pubin", "-outform", "DER", data=out)
    if out != pubs[i % len(keys)][1]: return "another public key"
    # Written again by openssl: the same bytes, so nothing is left over and every length is right.
    return None if ssl("req", "-inform", "DER", "-outform", "DER", data=r)[1] == r else "openssl writes it otherwise"


with ThreadPoolExecutor(8) as ex: bad = [(i, w) for i, w in enumerate(ex.map(right, range(len(sets)))) if w]
check(f"{len(sets)} requests for 1 to 100 names: openssl reads the names, the key and the signature", not bad, bad[:3])

none = [(b"sign", b"", b"m"), (b"sign", bytes(32), b"m"), (b"sign", N.to_bytes(32, "big"), b"m"), (b"sign", b"\xff" * 32, b"m"), (b"sign", keys[0][:31], b"m"),
        (b"sign", keys[0] + b"\0", b"m"), (b"csr", bytes(32), b"example.com"), (b"csr", keys[0] + b"\0", b"example.com"), (b"csr", keys[0], *[b"a" * 250] * 300)]
got = ask(none)
check(f"{len(none)} questions with what is not a key, or with too many names: no answer", got == [None] * len(none), [i for i, g in enumerate(got) if g])
print("result:", "FAIL" if fail else "PASS")
sys.exit(fail)
