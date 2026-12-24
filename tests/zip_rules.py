#!/usr/bin/env python3
"""The rules of compress (COMPRESSION-PLAN.md Z1 to Z11) against a second reading of them in Python: zip_rules.py GZPROBE

GZPROBE is out/gzprobe (tools/gzipverdict.sh). Accept-Encoding follows the grammar of RFC 9110 12.4.2 and 12.5.3 by regular expressions."""
import itertools, random, re, subprocess, sys

probe, rnd = sys.argv[1], random.Random(9110)
asked, bad = [], 0


def ask(name, want, *words):
    asked.append((name, want, "\t".join(words)))


def b(x): return "1" if x else "0"
def fl(fs): return [f"{k}={v}" for k, v in fs]
def out(goes, fs): return b(goes) + "\t" + "".join(x + "\t" for x in fl(fs))


# ---- Accept-Encoding ----
ELEM = re.compile(r"([!#$%&'*+\-.^_`|~0-9A-Za-z]+)[ \t]*(?:;[ \t]*[qQ]=(0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?))?\Z")


def accepts(fs):
    w = {}
    for k, v in fs:
        if k.lower() != "accept-encoding": continue
        for e in v.split(","):
            e = e.strip(" \t")
            if not e: continue
            m = ELEM.match(e)
            if not m: return False
            n = m[1].lower().replace("x-gzip", "gzip") if m[1].lower() == "x-gzip" else m[1].lower()
            q = float(m[2]) if m[2] is not None else 1.0
            w[n] = min(w.get(n, 2), q)
    star = w.get("*", 0)
    g, i = w.get("gzip", star), w.get("identity", star)
    return g > 0 and i <= g


names = ["gzip", "x-gzip", "GZIP", "*", "identity", "br", "deflate", "", "gz ip", "gzip/1"]
qs = ["", ";q=0", ";q=1", ";q=0.5", ";q=0.001", ";q=0.000", ";Q=0.8", " ; q=0.3", ";q=1.000", ";q=1.001", ";q=0.0001", ";q=2", ";q=", ";q", ";", ";q=.5", ";q=0.",
      ";q=1.", ";q=-1", ";q=0,5", ";x=1", ";q=0.5;x=1", ";q =0.5", ";q=0.a", ";q=0x5"]
one = [n + q for n in names for q in qs]
for e in one: ask("ae", b(accepts([("Accept-Encoding", e)])), "ae", "Accept-Encoding=" + e)
short = [n + q for n in ["gzip", "x-gzip", "*", "identity", "br"] for q in ["", ";q=0", ";q=0.5", ";q=0.9"]]
for x, y in itertools.product(short, short):
    ask("ae pair", b(accepts([("A", ""), ("Accept-Encoding", x + ", " + y)])), "ae", f"Accept-Encoding={x}, {y}")
    ask("ae two fields", b(accepts([("Accept-Encoding", x), ("accept-encoding", y)])), "ae", "Accept-Encoding=" + x, "accept-encoding=" + y)
for _ in range(4000):
    v = "".join(rnd.choice(["gzip", "x-gzip", "*", "identity", "br", ";", "q=", "0", "1", ".", "5", ",", " ", ";q=0.", "00", "é"]) for _ in range(rnd.randrange(1, 9)))
    ask("ae random", b(accepts([("Accept-Encoding", v)])), "ae", "Accept-Encoding=" + v)
ask("ae none", "0", "ae", "Accept=gzip")

# ---- types ----
yes = """text/html text/css text/javascript application/javascript application/x-javascript application/json application/ld+json application/manifest+json application/vnd.api+json
application/xml text/xml application/rss+xml application/atom+xml application/xhtml+xml image/svg+xml text/plain text/csv text/vtt application/wasm
font/ttf font/otf application/vnd.ms-fontobject image/x-icon image/vnd.microsoft.icon""".split()
no = """image/png image/jpeg image/webp image/avif video/mp4 audio/mpeg application/zip application/gzip font/woff font/woff2 application/pdf text/event-stream
application/octet-stream text text/ /html text/htmlx xtext/html""".split() + [""]
for t in yes + no:
    for form in (t, t.upper(), t + "; charset=utf-8", t + " ;x", " " + t):
        ask("type", b(t in yes), "type", form)

# ---- who asks ----
for ck, fields in itertools.product(["", "Cookie=a", "cookie=", "Authorization=Basic x", "X-Cookie=a"],
                                    [[], ["same-origin"], ["none"], ["same-site"], ["cross-site"], [""], ["Same-Origin"], ["none", "cross-site"], ["same-origin", "none"], ["same-origin, cross-site"]]):
    secret = ck.lower().startswith(("cookie", "auth"))
    ask("risky", b(secret and any(f not in ("same-origin", "none") for f in fields)), "risky", *([ck] if ck else []), *("Sec-Fetch-Site=" + f for f in fields))

# ---- the config ----
for v in ["on", "off", *"0123456789", "10", "ON", "-1", "1.5", "yes", "", "a", "/", ":"]:
    ask("level " + v, {"on": "2", "off": "0"}.get(v, v if v in list("123456789") else ":"), "level", v)
why, twice = "compress: on, off or a level from 1 to 9", "compress: given twice in a site"
for lines, want in [(["compress on"], "20 "), (["compress off"], "01 "), (["compress 9"], "90 "), (["root /a"], "01 "),
                    (["compress 1", "host a.example.com", "compress 7", "host b.example.com"], "10 70 01 "),
                    (["compress"], f"rattle.conf:1: {why}"), (["", "compress 0"], f"rattle.conf:2: {why}"), (["compress on 3"], f"rattle.conf:1: {why}"),
                    (["compress on", "compress on"], f"rattle.conf:2: {twice}"), (["compress off", "", "compress 3"], f"rattle.conf:3: {twice}")]:
    ask("config " + " | ".join(lines), want, "conf", "\1".join(lines))

# ---- a file's fields ----
AE = ("Accept-Encoding", "gzip")
base = [("Date", "d"), ("Content-Type", "text/css"), ("Content-Length", "600"), ("ETag", '"a-b-c"'), ("Accept-Ranges", "bytes"), ("X", "content-length")]
gz, vary = ("Content-Encoding", "gzip"), ("Vary", "Accept-Encoding")
for lv, v11, k, n, t, rq in itertools.product(["on", "off", "9"], [True, False], [200, 206, 304, 404, 403, 416, 412], [0, 511, 512, 14000000], ["text/css", "image/png"],
                                              [[], [AE], [AE, ("Range", "bytes=0-1")], [("Accept-Encoding", "br")]]):
    could = lv != "off" and n >= 512 and t == "text/css"
    goes = could and v11 and rq == [AE]
    want = list(base)
    if could and k in (200, 206, 304):
        if goes: want = [(a, "W/" + c if a == "ETag" else c) for a, c in want]
        if goes and k == 200: want = [f for f in want if f[0] not in ("Content-Length", "Accept-Ranges")] + [gz]
        want.append(vary)
    if k == 206 and goes: continue  # not without Range
    ask(f"file {lv} {v11} {k} {n} {t} {rq}", out(goes, want), "file", lv, b(v11), str(k), str(n), t, *fl(rq), "--", *fl(base))

# ---- PHP's fields ----
tags = {'"x"': 'W/"x-gz"', 'W/"x"': 'W/"x-wgz"', '""': 'W/"-gz"', 'x': 'x', '"x': '"x', 'w/"x"': 'w/"x"', '"a"b"': '"a"b"', '"a-gz"': 'W/"a-gz-gz"', "": "", '"': '"'}
RISK = [("Cookie", "s=1"), ("Sec-Fetch-Site", "cross-site")]
for lv, v11, k, cl, extra, rq in itertools.product(["on", "off"], [True, False], [200, 201, 204, 205, 206, 304, 404, 500], ["-", "0", "511", "512"],
        [[], [("Content-Encoding", "gzip")], [("cache-control", "private, No-Transform")], [("Cache-Control", "no-cache")], [("Vary", "Cookie")]],
        [[AE], [], [AE] + RISK, [AE, RISK[0]], [AE, RISK[1]], [AE, ("If-None-Match", 'W/"x-gz"')]]):
    fs = [("Content-Type", "text/html; charset=UTF-8"), ("etag", '"x"')] + ([("Content-Length", cl)] if cl != "-" else []) + extra
    could = lv == "on" and k not in (204, 205, 206, 304) and (cl in ("-", "512")) and (not extra or extra[0][0] == "Vary" or extra[0][1] == "no-cache")
    goes = could and v11 and AE in rq and rq[1:] != RISK
    want = list(fs)
    if goes: want = [(a, 'W/"x-gz"' if a == "etag" else c) for a, c in fs if a != "Content-Length"] + [gz]
    if could: want.append(vary)
    if lv == "on" and k == 304 and rq[-1:] == [("If-None-Match", 'W/"x-gz"')]: want = [(a, 'W/"x-gz"' if a == "etag" else c) for a, c in fs] + [vary]
    ask(f"php {lv} {v11} {k} {cl} {extra} {rq}", out(goes, want), "php", lv, b(v11), str(k), cl, *fl(rq), "--", *fl(fs))
for t, m in tags.items():
    ask("tag out " + t, out(True, [("Content-Type", "text/html"), ("ETag", m), gz, vary]), "php", "on", "1", "200", "-", *fl([AE]), "--", "Content-Type=text/html", "ETag=" + t)
    ask("tag back " + m, t, "tag", "on", m)
    ask("tag back, off " + m, m, "tag", "off", m)
for v in ["*", '"a-gz"', '"a", W/"b-gz"', 'W/"a", W/"b-gz"', 'W/"b-gz", "a"', 'W/"a-gzip"', 'W/"agz"', '-gz"', 'W/"', 'W/"-g"', 'W/-gz"']:
    ask("tag kept " + v, v, "tag", "on", v)

r = subprocess.run([probe, "rules"], input="\n".join(a[2] for a in asked).encode(), stdout=subprocess.PIPE, timeout=60)
got = r.stdout.decode().split("\n")[:-1]
groups = {}
if r.returncode or len(got) != len(asked): print(f"FAIL the program: exit {r.returncode}, {len(got)} answers to {len(asked)} questions"); sys.exit(1)
for (name, want, q), g in zip(asked, got):
    kind = name.split(" ")[0]
    groups.setdefault(kind, [0, 0])
    groups[kind][0] += 1
    if g != want:
        groups[kind][1] += 1; bad += 1
        if bad <= 20: print(f"FAIL {name}: {q!r} gives {g!r}, not {want!r}")
for kind, (n, f) in groups.items():
    if not f: print(f"PASS {kind}: {n} questions")
sys.exit(1 if bad else 0)
