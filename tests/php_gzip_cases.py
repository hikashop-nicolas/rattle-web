"""PHP's replies compressed (COMPRESSION-PLAN.md phase 4): the cases that tests/tlsweb_php.py (HTTP/1.1) and tests/h2_php.py (HTTP/2) share.

run(check, get): get(path, extra, method, host) gives a reply with code, get, all, body and whole; extra is a list of (name, value).
"""
import hashlib, zlib
from urllib.parse import quote

# A page of n bytes with any status and fields, given at once or f bytes at a time.
PAGE = """<?php http_response_code((int) ($_GET['s'] ?? 200)); foreach ((array) ($_GET['h'] ?? []) as $h) header($h);
$n = (int) ($_GET['n'] ?? 3000); $f = (int) ($_GET['f'] ?? 0); $b = '';
if (isset($_GET['r'])) { $x = 'seed'; while (strlen($b) < $n) { $x = hash('sha256', $x, true); $b .= $x; } $b = substr($b, 0, $n); }
else $b = substr(str_repeat("<p>one line of a page</p>\\n", intdiv($n, 26) + 1), 0, $n);
if (!$f) echo $b; else foreach (str_split($b, $f) as $x) { echo $x; flush(); }"""
SCRIPTS = {
    "page.php": PAGE,
    # What PHP is told, and its own 304.
    "tag.php": """<?php $t = $_GET['t']; $m = $_SERVER['HTTP_IF_NONE_MATCH'] ?? ''; header("ETag: $t"); header("X-Told: $m");
if ($m === $t) { http_response_code(304); exit; } echo str_repeat('tagged ', 500);""",
    "dies.php": "<?php echo str_repeat('p', 20000); flush(); usleep(200000); posix_kill(getmypid(), 9);",
    "later.php": "<?php echo str_repeat('first ', 1000); flush(); sleep(3); echo 'last';",
}
SITES = ("\nhost zip.example.com\nroot /srv/www\nphp /run/fpm/php.sock\ncompress on\n"
         "\nhost zip9.example.com\nroot /srv/www\nphp /run/fpm/php.sock\ncompress 9\n"
         "\nhost zipstub.example.com\nroot /opt/stub\nphp /run/stub/stub.sock\ncompress on\n")
AE = ("Accept-Encoding", "gzip, deflate, br")


def page(n, r=False):
    if not r: return (b"<p>one line of a page</p>\n" * (n // 26 + 1))[:n]
    b, x = b"", b"seed"
    while len(b) < n: x = hashlib.sha256(x).digest(); b += x
    return b[:n]


def unzip(b):
    """The content, or None unless b is exactly one whole gzip member."""
    d = zlib.decompressobj(31)
    try: out = d.decompress(b)
    except zlib.error: return None
    return out if d.eof and not d.unused_data else None


def path(n=3000, h=(), s=200, f=0, r=False):
    return f"/page.php?n={n}&s={s}&f={f}" + ("&r=1" if r else "") + "".join("&h[]=" + quote(x, safe="") for x in h)


def run(check, get, host="zip.example.com"):
    g = lambda p, *extra, method="GET", host=host: get(p, list(extra), method, host)
    packed = lambda r: r.all(b"content-encoding") == [b"gzip"] and r.get(b"content-length") is None and r.get(b"vary") == b"Accept-Encoding"
    asis = lambda r: r.get(b"content-encoding") is None
    good = lambda r, b, code=200: r.code == code and r.whole and packed(r) and unzip(r.body) == b
    d = lambda r: (r.code, r.whole, r.fields, len(r.body), r.body[:40])

    for n in (0, 1, 511, 3000, 16384, 16385, 65535, 100000, 3000000):
        r = g(path(n), AE); check(f"a page of {n} bytes unpacks to what PHP wrote", good(r, page(n)), d(r))
        if n >= 3000: check(f"and {n} bytes are far fewer", len(r.body) < n // 4, len(r.body))
    r = g(path(100000, r=True), AE); check("bytes that do not pack", good(r, page(100000, True)) and len(r.body) < 101000, d(r))
    r = g(path(1500, f=1), AE); check("one byte at a time", good(r, page(1500)), d(r))
    r = g(path(200000, f=777), AE); check("777 bytes at a time", good(r, page(200000)), d(r))
    a, b = g(path(100000), AE), g(path(100000), AE, host="zip9.example.com")
    check("level 9 packs better than 2", good(b, page(100000)) and len(b.body) < len(a.body), (len(a.body), len(b.body)))

    # ---- which replies ----
    r = g(path()); check("not to a client that does not ask", asis(r) and r.body == page(3000) and r.get(b"vary") == b"Accept-Encoding", d(r))
    for v, yes in (("gzip;q=0", False), ("br", False), ("*", True), ("gzip;q=0.5, identity;q=1", False), ("x-gzip", True), ("gzip;q=2", False)):
        r = g(path(), ("Accept-Encoding", v)); check(f"Accept-Encoding: {v}", good(r, page(3000)) if yes else asis(r) and r.body == page(3000), d(r))
    r = g(path(h=["Content-Length: 3000"]), AE); check("with PHP's Content-Length", good(r, page(3000)), d(r))
    r = g(path(300, h=["Content-Length: 300"]), AE); check("a page said to be small is not packed", asis(r) and r.body == page(300) and r.get(b"content-length") == b"300", d(r))
    r = g(path(3000, h=["Content-Length: 4000"]), AE); check("PHP gives less than it said: cut", not r.whole, d(r))
    r = g(path(100000, h=["Content-Length: 50000"], f=10000), AE); check("PHP gives more than it said: cut or 502", not r.whole or r.code == 502, d(r))
    r = g(path(h=["Content-Encoding: br"]), AE); check("never twice", r.all(b"content-encoding") == [b"br"] and r.body == page(3000), d(r))
    r = g(path(h=["Cache-Control: public, no-transform"]), AE); check("no-transform is left alone", asis(r) and r.body == page(3000), d(r))
    r = g(path(h=["Content-Type: image/png"]), AE); check("a picture is not packed", asis(r) and r.body == page(3000) and r.get(b"vary") is None, d(r))
    r = g(path(h=["Content-Type: Application/JSON ; charset=utf-8"]), AE); check("JSON is", good(r, page(3000)), d(r))
    r = g(path(h=["Accept-Ranges: bytes"]), AE); check("a packed page has no ranges", good(r, page(3000)) and r.get(b"accept-ranges") is None, d(r))
    r = g(path(h=["Vary: Cookie"]), AE); check("PHP's own Vary stays beside ours", r.all(b"vary") == [b"Cookie", b"Accept-Encoding"] and unzip(r.body) == page(3000), d(r))
    for s in (201, 403, 404, 500, 503):
        r = g(path(s=s), AE); check(f"a page with status {s}", good(r, page(3000), s), d(r))
    for s in (204, 304):
        r = g(path(0, s=s), AE); check(f"{s} has no body and no coding", r.code == s and asis(r) and r.body == b"" and r.whole, d(r))
    r = g(path(), AE, method="HEAD"); check("HEAD says the same and has no body", r.code == 200 and packed(r) and r.body == b"" and r.whole, d(r))

    # ---- a visitor's secret and another site (Z11) ----
    for site in (None, "none", "same-origin", "same-site", "cross-site", "odd"):
        for secret in (None, ("Cookie", "wp=1"), ("Authorization", "Basic eDp5")):
            x = [AE] + ([("Sec-Fetch-Site", site)] if site else []) + ([secret] if secret else [])
            r = g(path(), *x); yes = not (secret and site not in (None, "none", "same-origin"))
            check(f"Sec-Fetch-Site {site} with {secret and secret[0]}: {'packed' if yes else 'as it is'}", good(r, page(3000)) if yes else asis(r) and r.body == page(3000), d(r))

    # ---- tags (Z10) ----
    for t, out in (('"abc"', b'W/"abc-gz"'), ('W/"abc"', b'W/"abc-wgz"')):
        p = "/tag.php?t=" + quote(t, safe="")
        r = g(p, AE); check(f"PHP's tag {t} goes out marked", r.get(b"etag") == out and unzip(r.body) == b"tagged " * 500, d(r))
        r = g(p, AE, ("If-None-Match", out.decode())); check(f"and comes back as {t}: 304", r.code == 304 and r.get(b"x-told") == t.encode() and r.get(b"etag") == out and r.body == b"" and r.get(b"vary") == b"Accept-Encoding", d(r))
        r = g(p); check(f"{t} as it is without gzip", r.get(b"etag") == t.encode() and r.body == b"tagged " * 500, d(r))
        r = g(p, ("If-None-Match", t)); check(f"{t} found again without gzip", r.code == 304 and r.get(b"etag") == t.encode(), d(r))
        r = g(p, AE, ("If-None-Match", out.decode()), host="localhost"); check(f"a site without compress passes {out.decode()} on", r.code == 200 and r.get(b"x-told") == out and r.get(b"etag") == t.encode(), d(r))

    # ---- a site without the line ----
    r = g(path(h=["Content-Length: 3000"]), AE, host="localhost")
    check("without compress nothing changes", asis(r) and r.get(b"vary") is None and r.body == page(3000) and r.get(b"content-length") == b"3000", d(r))

    # ---- replies that stop, odd records ----
    r = g("/dies.php", AE); check("a PHP that dies half way: the reply is cut", r.code == 200 and not r.whole and unzip(r.body) is None, d(r))
    z = lambda n: g(f"/{n}.php", AE, host="zipstub.example.com")
    r = z("bytes"); check("stub: records in pieces", good(r, b"in pieces"), d(r))
    r = z("max"); check("stub: the largest records", good(r, b"m" * (65535 - 28) + b"n" * 65535), d(r))
    r = z("stderr"); check("stub: STDERR is not packed", good(r, b"after stderr"), d(r))
    r = z("latecut"); check("stub: an end without END_REQUEST cuts it", not r.whole and unzip(r.body) is None, d(r))
