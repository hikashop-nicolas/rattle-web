#!/usr/bin/env python3
"""The words of ACME (acme/), against Python's own JSON and base64 (ACME-PLAN.md phase 4).

  python3 tests/acme_words.py TLSPROBE

One PASS or FAIL line per check; exit 1 if any fails.
"""
import base64, json, random, subprocess, sys

rnd = random.Random(1)
fail = 0


def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:700], flush=True)
    fail |= not ok


def ask(qs):
    b = lambda x: x if isinstance(x, bytes) else x.encode()
    o = subprocess.run([sys.argv[1]], input=b"".join(b" ".join([b"acme"] + [b(w).hex().encode() for w in q]) + b"\n" for q in qs), stdout=subprocess.PIPE, timeout=120)
    return [None if a == b"none" else [bytes.fromhex(x.decode()) for x in a.split(b".")[1:]] if q[0] == "items" else bytes.fromhex(a.decode())
            for q, a in zip(qs, o.stdout.split(b"\n"))]


b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=")
unb64 = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))

raw = [rnd.randbytes(n) for n in list(range(130)) + [1000, 4999, 5000, 5001]] + [bytes(range(256)), b"\xff" * 33]
check(f"base64 of {len(raw)} texts, as Python writes it", ask([("b64u", r) for r in raw]) == [b64(r) for r in raw])

# ---- requests: Python reads each and finds what was put in ----
q, nonce, url, kid = rnd.randbytes(64), "oFvnlFP1wIhRlYS2jTaXbA_-", "https://ca.example/acme/new-order?a=1&b={}<>", "https://ca.example/acct/1"
new, old, sig = *ask([("new", q, nonce, url), ("kid", kid, nonce, url)]), rnd.randbytes(64)
jwk = {"crv": "P-256", "kty": "EC", "x": b64(q[:32]).decode(), "y": b64(q[32:]).decode()}
ok = json.loads(new) == {"alg": "ES256", "jwk": jwk, "nonce": nonce, "url": url} and json.loads(old) == {"alg": "ES256", "kid": kid, "nonce": nonce, "url": url}
check("the two kinds of protected header", ok and json.dumps(jwk, separators=(",", ":")).encode() in new, (new, old))
names = [["example.com"], ["example.com", "www.example.com"], [f"n{i}.example.com" for i in range(100)], ["a" * 253]]
got = ask([("order", *n) for n in names])
check("orders for 1 to 100 names", [json.loads(g) for g in got] == [{"identifiers": [{"type": "dns", "value": x} for x in n]} for n in names], got[:2])
body = got[1]
env, over, fin = ask([("envelope", old, body, sig), ("signed", old, body), ("finalize", raw[100])])
e = json.loads(env)
check("the envelope and what is signed", {k: unb64(v) for k, v in e.items()} == {"protected": old, "payload": body, "signature": sig}
      and over == f"{e['protected']}.{e['payload']}".encode() and json.loads(fin) == {"csr": b64(raw[100]).decode()}, env)
bad = [("new", q, n, url) for n in ("", 'a"b', "a b", "a\\", "a+b", "a=", "é", "a" * 1025)] + [("new", q, nonce, u) for u in ("", 'https://a/"', "https://a/\\", "https://a/ b", "https://a/\n", "https://a/é", "h" * 2049)] \
    + [("kid", k, nonce, url) for k in ("", 'x","alg":"none', "a\0")] + [("new", q[:63], nonce, url), ("new", q + b"a", nonce, url)] \
    + [("order", *n) for n in ([], [""], ["a", ""], ['a"'], ["A.example"], ["a_b"], ["*.example.com"], ["a" * 254], ["é.example"], ["a.example", "b example"])]
got = ask(bad)
check(f"{len(bad)} requests with what could change their meaning: none", got == [None] * len(bad), [bad[i] for i, g in enumerate(got) if g])

# ---- answers ----
PLAIN = "abcXYZ019-_./:{}[],<>'"
def word(odd=.15):
    s = "".join(rnd.choice(PLAIN) for _ in range(rnd.randint(0, 9)))
    return s + rnd.choice([" x", '"', "\\", "é", "\n", "\u2028"]) if rnd.random() < odd else s


def value(d):
    k = rnd.random()
    if d == 0 or k < .45: return word()
    if k < .6: return rnd.choice([0, -12, 1.5e9, True, False, None])
    if k < .8: return [value(d - 1) for _ in range(rnd.randint(0, 4))]
    return {(word(.02)): value(d - 1) for _ in range(rnd.randint(0, 5))}


def write(v):
    """v as JSON with spaces anywhere, and the raw text of each member's value."""
    s = lambda: "".join(rnd.choice(" \t\r\n") for _ in range(rnd.choice([0, 0, 0, 1, 3])))
    if isinstance(v, dict): return "{" + s() + ("," + s()).join(json.dumps(k, ensure_ascii=rnd.random() < .5) + s() + ":" + s() + write(x) + s() for k, x in v.items()) + "}"
    if isinstance(v, list): return "[" + s() + ("," + s()).join(write(x) + s() for x in v) + "]"
    return json.dumps(v, ensure_ascii=rnd.random() < .5)


plain = lambda s: all(33 <= ord(c) <= 126 and c not in '"\\' for c in s)
docs = [{word(.02): value(3) for _ in range(rnd.randint(0, 7))} for _ in range(3000)]
qs, want = [], []
for d in docs:
    t = rnd.choice(["", " ", "\r\n"]) + write(d) + rnd.choice(["", "\n", " \t"])
    for n in list(d)[:3] + ["missing"]:
        good = all(plain(k) for k in d) and n in d
        qs.append(("value", t, n)); want.append(d[n] if good else KeyError)
        qs.append(("text", t, n)); want.append(d[n] if good and isinstance(d[n], str) and plain(d[n]) else KeyError)
wrong = [(q_, g) for q_, g, w in zip(qs, ask(qs), want) if (g is None) != (w is KeyError) or g is not None and (json.loads(g) if q_[0] == "value" else g.decode()) != w]
found = sum(w is not KeyError for w in want)
check(f"{len(qs)} questions on {len(docs)} answers with spaces anywhere, {found} with a reply: as Python reads them", not wrong and found > 5000, wrong[:2])

lists = [[value(3) for _ in range(rnd.randint(0, 8))] for _ in range(1000)]
got = ask([("items", write(l)) for l in lists])
check(f"{len(lists)} lists: the elements that Python finds", all(g is not None and [json.loads(x) for x in g] == l for g, l in zip(got, lists)))

# One to three bytes changed, taken out, put in or doubled: where Python still reads it, both must agree on what a name means.
def damage(b):
    b = bytearray(b)
    for _ in range(rnd.randint(1, 3)):
        i = rnd.randrange(len(b)); k = rnd.random(); c = rnd.choice(b'"\\{}[],: \n\0a') if rnd.random() < .8 else rnd.randrange(256)
        if k < .3: b[i] = c
        elif k < .5: del b[i:i + rnd.randint(1, 4)]
        elif k < .8: b.insert(i, c)
        else: j = rnd.randrange(len(b)); b[i:i] = b[min(i, j):max(i, j)][:40]
        b = b or bytearray(b"{")
    return bytes(b)


qs = []
for d in docs:
    b = write(d).encode()
    for _ in range(6):
        x = damage(b); qs += [("value", x, n) for n in (list(d)[:2] or ["a"])]
disagree, both, more = [], 0, 0
for q_, g in zip(qs, ask(qs)):
    if g is None: continue
    try: pairs = json.loads(q_[1], object_pairs_hook=lambda p: ("object", p))
    except (ValueError, RecursionError): more += 1; continue
    both += 1
    hits = [v for k, v in pairs[1] if k == q_[2]]
    if hits != [json.loads(g, object_pairs_hook=lambda p: ("object", p))]: disagree.append((q_, g))
check(f"{len(qs)} questions on damaged answers, {both} with a reply where Python also reads them: never another meaning", not disagree and both > 3000, disagree[:2])
print(f"     {more} more had a reply although Python refuses the whole (wrong numbers, bytes that are not UTF-8, damage elsewhere)")

deep = lambda n: '{"a":' + "[" * n + "]" * n + "}"
odd = ['{"a":"1","a":"2"}', '{"a":"1","\\u0061":"2"}', '{"a":"1","b\\n":"2"}', '{"a":"1",}', '{,"a":"1"}', '{"a":"1","b"}', '{"a":"1","b":}', '{"a":"1"', '"a":"1"}', '{"a":"1"}}', '{"a":"1"}x', '[{"a":"1"}]',
       '{"a":"1","b":[}]}', '{"a":"1","b":[1}}', "", " ", "{}", '{"a" "1"}', '{a:"1"}', deep(21), '{"a":"1\n"}', '{"a":"1']
got = ask([("value", o, "a") for o in odd])
check(f"{len(odd)} answers that are not clear: nothing", got == [None] * len(odd), [odd[i] for i, g in enumerate(got) if g])
check("20 levels are read", ask([("value", deep(19), "a")])[0] is not None)
print("result:", "FAIL" if fail else "PASS")
sys.exit(fail)
