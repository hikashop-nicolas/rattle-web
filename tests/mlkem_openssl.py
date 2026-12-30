#!/usr/bin/env python3
"""The server's half of ML-KEM-768 against others: mlkem_openssl.py TLSPROBE

TLSPROBE is out/tlsprobe (tools/tlsverdict.sh). NIST's published examples of encapsulation and of the check of a key (mlkem_nist.json);
keys that the openssl command makes, whose owner must find the secret we answer with; and keys with one number at the limit, where openssl
must take and refuse the same ones. Needs OpenSSL 3.5 or later."""
import json, os, random, subprocess, sys, tempfile

probe = sys.argv[1]
nist = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "mlkem_nist.json")))
rnd = random.Random(203)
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


line = lambda ek, m: f"mlkem {ek.hex()} {m.hex()}"
un = bytes.fromhex

# ---- NIST ----
ex = nist["encapsulation"]
got = ask([line(un(t["ek"]), un(t["m"])) for t in ex])
wrong = [t["tcId"] for t, g in zip(ex, got) if g != t["k"] + t["c"]]
check("NIST's 25 encapsulations: the same secret and ciphertext", len(ex) == 25 and not wrong, f"tests {wrong}" if wrong else "")
ex = nist["keyCheck"]
got = ask([line(un(t["ek"]), bytes(32)) for t in ex])
wrong = [t["tcId"] for t, g in zip(ex, got) if (g != "none") != t["testPassed"]]
check("NIST's 10 key checks: the same ones taken and refused", len(ex) == 10 and not wrong and {t["testPassed"] for t in ex} == {True, False}, f"tests {wrong}" if wrong else "")

with tempfile.TemporaryDirectory() as d:
    run = lambda *a: subprocess.run(["openssl", *a], cwd=d, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def put(name, b):
        with open(os.path.join(d, name), "wb") as f: f.write(b)

    # ---- What we send, opened by openssl ----
    keys, wrong = [], []
    for i in range(40):
        assert run("genpkey", "-algorithm", "ML-KEM-768", "-out", f"k{i}.pem").returncode == 0
        der = run("pkey", "-in", f"k{i}.pem", "-pubout", "-outform", "DER").stdout
        keys.append((der[:-1184], der[-1184:]))
    ms = [rnd.randbytes(32) for _ in keys]
    for i, g in enumerate(ask([line(ek, m) for (_, ek), m in zip(keys, ms)])):
        if g == "none" or len(un(g)) != 32 + 1088: wrong.append(i); continue
        put("ct", un(g)[32:])
        r = run("pkeyutl", "-decap", "-inkey", f"k{i}.pem", "-in", "ct", "-secret", "out")
        if r.returncode or open(os.path.join(d, "out"), "rb").read() != un(g)[:32]: wrong.append(i)
    check("the owners of 40 keys made by openssl find our secret", not wrong, f"keys {wrong}" if wrong else "")

    # ---- One number of a key at the limit: the first and last of each polynomial, and some between ----
    head, ek = keys[0]
    cases = []
    for at in [0, 1, 255, 256, 257, 511, 512, 513, 767] + rnd.sample(range(2, 766), 6):
        for v in (0, 3328, 3329, 4095):
            n = int.from_bytes(ek[:1152], "little")
            n = n & ~(4095 << 12 * at) | v << 12 * at
            cases.append((at, v, n.to_bytes(1152, "little") + ek[1152:]))
    got = ask([line(k, bytes(32)) for _, _, k in cases])
    wrong = [(at, v) for (at, v, _), g in zip(cases, got) if (g != "none") != (v < 3329)]
    check(f"{len(cases)} keys with one number at the limit: 3328 taken, 3329 refused", not wrong, f"{wrong[:5]}" if wrong else "")
    theirs = []
    for at, v, k in cases:
        put("pub", head + k)
        theirs.append(run("pkey", "-pubin", "-inform", "DER", "-in", "pub", "-noout").returncode == 0)
    wrong = [c[:2] for c, g, t in zip(cases, got, theirs) if (g != "none") != t]
    check("openssl takes and refuses the same ones", not wrong and True in theirs and False in theirs, f"{wrong[:5]}" if wrong else "")

    # ---- Lengths ----
    got = ask([line(k, bytes(32)) for k in (b"", ek[:32], ek[:1152], ek[:-1], ek + b"\0", ek + ek)])
    check("a key of another length is refused", got == ["none"] * 6, "" if got == ["none"] * 6 else str([g[:8] for g in got]))

print("ok" if not bad else f"{bad} failed")
sys.exit(bad != 0)
