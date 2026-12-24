#!/usr/bin/env python3
"""gzip/ against zlib: gzip_zlib.py GZPROBE [FILE...]

GZPROBE is out/gzprobe (tools/gzipverdict.sh). Each content is compressed in pieces and unpacked by
Python's zlib, once with the gzip wrapper (CRC-32 and length checked) and once byte by byte."""
import random, subprocess, sys, zlib

probe, files = sys.argv[1], sys.argv[2:]
rnd = random.Random(1952)
text = b"".join(b"<li class=\"item-%d\"><a href=\"/shop/product-%d\">Product %d</a></li>\n" % (i, i * 7, i % 13) for i in range(4000))
cases = {
    "empty": b"", "one byte": b"x", "zeros": bytes(70000), "text": text,
    "noise": rnd.randbytes(50000), "every byte": bytes(range(256)) * 70,
    "text then noise": text[:20000] + rnd.randbytes(20000) + text[:20000],
    "one piece exactly": text[:16000], "one more": text[:16001], "one less": text[:15999],
}
for f in files:
    cases[f.rsplit("/", 1)[-1]] = open(f, "rb").read()
bad = 0


def check(name, ok, note=""):
    global bad
    bad += not ok
    print(("PASS " if ok else "FAIL ") + name + (": " + note if note else ""), flush=True)


for name, data in cases.items():
    for level in range(1, 10):
        for size in (1, 100, 5000, 16000) if len(data) < 2000 or level == 2 else (16000,):
            if size == 1 and len(data) > 2000:
                continue
            what = f"{name}, level {level}, pieces of {size}"
            r = subprocess.run([probe, str(level), str(size)], input=data, stdout=subprocess.PIPE, timeout=60)
            pieces = -(-len(data) // size)
            if r.returncode:
                check(what, False, f"exit {r.returncode}")
                continue
            try:
                d = zlib.decompressobj(31)
                same = d.decompress(r.stdout) == data and d.eof and d.unused_data == b""
                step = zlib.decompressobj(31)
                if len(data) < 20000:
                    same = same and b"".join(step.decompress(r.stdout[i:i + 1]) for i in range(len(r.stdout))) == data
            except zlib.error as e:
                check(what, False, str(e))
                continue
            check(what, same and len(r.stdout) <= len(data) + 10 * pieces + 20, f"{len(data)} -> {len(r.stdout)}")
sys.exit(1 if bad else 0)
