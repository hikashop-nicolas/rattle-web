"""The files, the sites and the Accept-Encoding values that tests/tlsweb_gzip.py and tests/h2_gzip.py share (COMPRESSION-PLAN.md).
Every reply is unpacked by Python's zlib and compared with the file byte by byte."""
import os, random, shutil, zlib

rnd = random.Random(1951)
WORDS = [b"the", b"server", b"<p>", b"</p>", b"\n", b"margin:0;", b"function", b"{", b"}", b"caf\xc3\xa9", b"1951", b"compress"]
def text(n): return b" ".join(rnd.choice(WORDS) for _ in range(n // 3 + 2))[:n]

# Sizes around the least that is compressed, a piece, what a piece may be over HTTP/2, and the deflate window.
SIZES = [0, 1, 511, 512, 513, 15999, 16000, 16001, 16355, 16356, 16357, 16383, 16384, 16385, 32767, 32768, 32769, 49152, 100000]
FILES = {"s%d.txt" % n: text(n) for n in SIZES}
FILES.update({"zeros.css": bytes(200000), "random.js": rnd.randbytes(100000), "bytes.html": bytes(range(256)) * 300, "flat.txt": b"a" * 16384 + rnd.randbytes(16384) + b"b" * 5,
              "big.json": (text(1 << 20) + rnd.randbytes(1000)) * 14, "page.html": text(5000), "index.html": b"<!doctype html>" + text(3000)})
# (extension, whether its type is on the list)
TYPES = [("html", 1), ("css", 1), ("js", 1), ("mjs", 1), ("json", 1), ("xml", 1), ("svg", 1), ("txt", 1), ("csv", 1), ("wasm", 1), ("ttf", 1), ("otf", 1), ("ico", 1),
         ("png", 0), ("jpg", 0), ("gif", 0), ("webp", 0), ("woff", 0), ("woff2", 0), ("mp4", 0), ("pdf", 0), ("zip", 0), ("gz", 0), ("nothing", 0)]
for e, _ in TYPES: FILES["t." + e] = text(2000)

# Packed to some 200 KB: no socket is ever full on the way (the turns' limit).
TURNS = b"a line of a log, the same as the last\n" * 1200000

ON, OFF, L1, L9 = "localhost", "off.example.com", "one.example.com", "nine.example.com"
CONF = "root /srv/site\ncompress on\n\nhost %s\nroot /srv/site\n\nhost %s\nroot /srv/site\ncompress 1\n\nhost %s\nroot /srv/site\ncompress 9\nheader X-Site nine\n" % (OFF, L1, L9)

# (the values of the Accept-Encoding fields, whether gzip may be used); tests/zip_rules.py has some 10,500 more.
ACCEPT = [([], 0), ([""], 0), (["gzip"], 1), (["gzip, deflate, br, zstd"], 1), (["GZIP"], 1), (["x-gzip"], 1), (["*"], 1), (["deflate, br"], 0), (["identity"], 0),
          (["gzip;q=0"], 0), (["gzip;q=0.000"], 0), (["gzip;q=0.001"], 1), (["gzip;q=1.000"], 1), (["*;q=0"], 0), (["*, gzip;q=0"], 0), (["gzip, *;q=0"], 1),
          (["gzip;q=0.5, identity;q=0.5"], 1), (["gzip;q=0.4, identity;q=0.5"], 0), (["gzip;q=2"], 0), (["gzip;q=0.1234"], 0), (["gzip;"], 0), (["gzip x"], 0),
          (["deflate", "gzip"], 1), (["gzip", "gzip;q=0"], 0), (["br"], 0), (["gzipped"], 0)]


def setup():
    assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"
    shutil.rmtree("/srv/site", ignore_errors=True); os.makedirs("/srv/site"); os.makedirs("/config", exist_ok=True)
    for n, b in FILES.items():
        with open("/srv/site/" + n, "wb") as f: f.write(b)
    conf(CONF)


def conf(t):
    with open("/config/rattle.conf", "wb") as f: f.write(t.encode())


def unzip(b):
    """The content of exactly one whole gzip member (zlib checks its CRC and length), else None."""
    d = zlib.decompressobj(31)
    try: out = d.decompress(bytes(b))
    except zlib.error: return None
    return out if d.eof and not d.unused_data else None


def partial(b):
    """What a member that ends too soon has so far, and whether it is unfinished."""
    d = zlib.decompressobj(31); out = d.decompress(bytes(b))
    return out, not d.eof


# (what the reply must be, request fields); W: the weak tag of the compressed reply, S: the strong one, F: a later date, P: an earlier one.
def conditions(S, W, later, earlier):
    G = ("accept-encoding", "gzip")
    return [("a strong tag", 304, [G, ("if-none-match", S)]), ("the weak tag", 304, [G, ("if-none-match", W)]), ("the weak tag, plain asked", 304, [("if-none-match", W)]),
            ("another tag", 200, [G, ("if-none-match", '"x"')]), ("a list with ours", 304, [G, ("if-none-match", '"x", ' + W)]), ("If-Match with the strong tag", 200, [G, ("if-match", S)]),
            ("If-Match with the weak one never matches", 412, [G, ("if-match", W)]), ("not modified since", 304, [G, ("if-modified-since", later)]), ("modified since", 200, [G, ("if-modified-since", earlier)]),
            ("unmodified since, false", 412, [G, ("if-unmodified-since", earlier)]), ("a range", 206, [G, ("range", "bytes=10-19")]), ("a range past the end", 416, [G, ("range", "bytes=99999999-")]),
            ("a range if the strong tag", 206, [G, ("range", "bytes=10-19"), ("if-range", S)]), ("a range if the weak tag: whole", 200, [G, ("range", "bytes=10-19"), ("if-range", W)])]
