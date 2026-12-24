"""tlsweb serving a folder (STATIC-PLAN.md): files, the index, 301, 304, 206, 404, 403, path attacks, dotfiles,
symlinks out of the root, large files in pieces to a slow reader, a file changed mid-reply, and a bad config.
HTTP/1.1; tests/h2_static.py has the HTTP/2 side. Not run by check.sh.

Writes /config/rattle.conf and a site under /srv, so run it only in a throwaway Linux container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_static.py /t/out/tlsweb
"""
import os, re, shutil, socket, ssl, subprocess, sys, time

BIN = sys.argv[1]
ROOT = "/srv/site"
assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"

def write(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(b)

def conf(text):
    write("/config/rattle.conf", text.encode())

shutil.rmtree("/srv", ignore_errors=True)
write(ROOT + "/index.html", b"<h1>home</h1>\n")
write(ROOT + "/style.css", b"body{}\n")
write(ROOT + "/app.js", b"1;\n")
write(ROOT + "/data.json", b"{}\n")
write(ROOT + "/pic.PNG", b"\x89PNG....")
write(ROOT + "/blob.bin", b"\x00\x01\x02")
for e in ("htm", "mjs", "JPEG", "wasm"): write(ROOT + "/t." + e, b"t")
# Extensions and their types (PHP-PLAN.md O21); the last ones stay downloads: a browser would run them.
TYPES = [
    ("avif", "image/avif"), ("bmp", "image/bmp"), ("heic", "image/heic"), ("woff", "font/woff"),
    ("ttf", "font/ttf"), ("otf", "font/otf"), ("eot", "application/vnd.ms-fontobject"), ("mp4", "video/mp4"),
    ("m4v", "video/mp4"), ("webm", "video/webm"), ("ogv", "video/ogg"), ("mov", "video/quicktime"),
    ("mpg", "video/mpeg"), ("mpeg", "video/mpeg"), ("mp3", "audio/mpeg"), ("m4a", "audio/mp4"),
    ("aac", "audio/aac"), ("ogg", "audio/ogg"), ("oga", "audio/ogg"), ("opus", "audio/ogg"),
    ("wav", "audio/wav"), ("flac", "audio/flac"), ("zip", "application/zip"), ("gz", "application/gzip"),
    ("tar", "application/x-tar"), ("7z", "application/x-7z-compressed"), ("rar", "application/vnd.rar"), ("xml", "text/xml"),
    ("csv", "text/csv; charset=utf-8"), ("vtt", "text/vtt; charset=utf-8"), ("map", "application/json"), ("webmanifest", "application/manifest+json"),
    ("doc", "application/msword"), ("xls", "application/vnd.ms-excel"), ("ppt", "application/vnd.ms-powerpoint"), ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"), ("pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"), ("odt", "application/vnd.oasis.opendocument.text"), ("ods", "application/vnd.oasis.opendocument.spreadsheet"),
    ("odp", "application/vnd.oasis.opendocument.presentation"),
    ("svg", "image/svg+xml"), ("woff2", "font/woff2"), ("WOFF", "font/woff"),
    ("xhtml", "application/octet-stream"), ("xht", "application/octet-stream"), ("xsl", "application/octet-stream"), ("shtml", "application/octet-stream"), ("swf", "application/octet-stream")]
for x, _ in TYPES: write(ROOT + "/types/t." + x, b"x\n")
write(ROOT + "/docs/index.html", b"<p>docs</p>\n")
write(ROOT + "/empty/keep.txt", b"k")
write(ROOT + "/.env", b"SECRET=1\n")
write(ROOT + "/.git/config", b"[core]\n")
write(ROOT + "/a b.txt", b"space\n")
big = os.urandom(300_000)
write(ROOT + "/big.bin", big)
write("/srv/outside.txt", b"outside\n")
os.symlink("/srv/outside.txt", ROOT + "/out.txt")
os.symlink("/etc", ROOT + "/etc")
os.symlink("index.html", ROOT + "/same.html")
os.mkfifo(ROOT + "/fifo")
conf("# test site\nroot /srv/site\nindex index.html\n")

ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
ctx.set_alpn_protocols(["http/1.1"])

def connect():
    for _ in range(200):
        try: return socket.create_connection(("127.0.0.1", 8443), timeout=10)
        except OSError: time.sleep(.05)
    raise SystemExit("FAIL server did not listen")

def ask(req, slow=False):
    s = connect()
    if slow: s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    with ctx.wrap_socket(s, server_hostname="localhost") as t:
        t.sendall(req)
        out = b""
        while True:
            try: d = t.recv(1024 if slow else 65536)
            except (ssl.SSLError, OSError): break
            if not d: break
            out += d
            if slow: time.sleep(.001)
    return out

def get(path, extra=b""):
    return b"GET " + path + b" HTTP/1.1\r\nHost: localhost\r\n" + extra + b"Connection: close\r\n\r\n"

def head_of(r): return r.split(b"\r\n\r\n", 1)[0]
def body_of(r): return r.split(b"\r\n\r\n", 1)[1] if b"\r\n\r\n" in r else b""
def field(r, name):
    m = re.search(rb"\r\n" + name + rb": ([^\r]*)\r\n", head_of(r) + b"\r\n", re.I)
    return m.group(1) if m else None

sts = b"Strict-Transport-Security: max-age=86400"
fail = 0
def check(name, ok, info=b""):
    global fail
    print("PASS" if ok else "FAIL", name, info[:120] if isinstance(info, bytes) else info)
    fail |= not ok

srv = subprocess.Popen([BIN])
try:
    def code(r): return r[9:12]
    r = ask(get(b"/"))
    check("index at /", code(r) == b"200" and body_of(r) == b"<h1>home</h1>\n" and field(r, b"Content-Type") == b"text/html; charset=utf-8", head_of(r))
    check("nosniff and HSTS", field(r, b"X-Content-Type-Options") == b"nosniff" and sts in r, head_of(r))
    et, lm = field(r, b"ETag"), field(r, b"Last-Modified")
    check("validators", et is not None and re.fullmatch(rb'"[0-9a-f]+-[0-9a-f]+-[0-9a-f]+"', et) is not None and lm is not None, head_of(r))
    for p, ct in [(b"/style.css", b"text/css; charset=utf-8"), (b"/app.js", b"text/javascript; charset=utf-8"),
                  (b"/data.json", b"application/json"), (b"/pic.PNG", b"image/png"), (b"/blob.bin", b"application/octet-stream"),
                  (b"/a%20b.txt", b"text/plain; charset=utf-8"), (b"/t.htm", b"text/html; charset=utf-8"),
                  (b"/t.mjs", b"text/javascript; charset=utf-8"), (b"/t.JPEG", b"image/jpeg"), (b"/t.wasm", b"application/wasm")]:
        r = ask(get(p))
        check("type " + p.decode(), code(r) == b"200" and field(r, b"Content-Type") == ct, head_of(r))
    for x, ct in TYPES:
        r = ask(get(b"/types/t." + x.encode()))
        check("type of ." + x, code(r) == b"200" and field(r, b"Content-Type") == ct.encode() and field(r, b"X-Content-Type-Options") == b"nosniff", head_of(r))
    r = ask(get(b"/docs/"))
    check("index of a folder", code(r) == b"200" and body_of(r) == b"<p>docs</p>\n", head_of(r))
    r = ask(get(b"/docs"))
    check("301 adds the slash", code(r) == b"301" and field(r, b"Location") == b"/docs/", head_of(r))
    for q, loc in [("/docs?x=1", "/docs/?x=1"), ("/docs?", "/docs/"), ("/docs?a[]=1|2", "/docs/?a%5B%5D=1%7C2"),
                  ("/docs?[]|\\^`{}", "/docs/?%5B%5D%7C%5C%5E%60%7B%7D"), ("/docs?a%5b=%41??/", "/docs/?a%5b=%41??/")]:
        for at in ["", "https://localhost"]:
            r = ask(get((at + q).encode()))
            check("301 keeps the query: " + at + q, code(r) == b"301" and field(r, b"Location") == loc.encode(), head_of(r))
    r = ask(get(b"/empty/"))
    check("folder without index: 404", code(r) == b"404", head_of(r))
    r = ask(get(b"/", b"If-None-Match: " + et + b"\r\n"))
    check("304 on the ETag", code(r) == b"304" and body_of(r) == b"", head_of(r))
    r = ask(get(b"/", b"If-Modified-Since: " + lm + b"\r\n"))
    check("304 on the date", code(r) == b"304", head_of(r))
    r = ask(get(b"/big.bin", b"Range: bytes=100-199\r\n"))
    check("206", code(r) == b"206" and body_of(r) == big[100:200] and field(r, b"Content-Range") == b"bytes 100-199/300000", head_of(r))
    r = ask(get(b"/big.bin", b"Range: bytes=-70000\r\n"))
    check("206 suffix over several pieces", code(r) == b"206" and body_of(r) == big[-70000:], head_of(r))
    r = ask(get(b"/big.bin", b"Range: bytes=300000-\r\n"))
    check("416", code(r) == b"416" and field(r, b"Content-Range") == b"bytes */300000", head_of(r))
    r = ask(b"HEAD /big.bin HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
    check("HEAD", code(r) == b"200" and field(r, b"Content-Length") == b"300000" and body_of(r) == b"", head_of(r))
    r = ask(get(b"/big.bin"), slow=True)
    check("large file to a slow reader", code(r) == b"200" and body_of(r) == big, len(body_of(r)))
    two = b"GET /style.css HTTP/1.1\r\nHost: localhost\r\n\r\n" + get(b"/app.js")
    r = ask(two)
    check("kept connection: two files", re.findall(rb"HTTP/1\.1 ([0-9]{3}) ", r) == [b"200", b"200"] and r.endswith(b"1;\n"), r[-40:])
    r = ask(get(b"/missing.html"))
    check("404", code(r) == b"404" and sts in r, head_of(r))
    check("404 text does not speak of one page", b"only the page" not in r, r)
    r = ask(get(b"/fifo"))
    check("not a regular file: 403", code(r) == b"403", head_of(r))
    attacks = [b"/..", b"/../outside.txt", b"/docs/../index.html", b"/%2e%2e/outside.txt", b"/%2E%2E/outside.txt",
               b"/docs/%2e%2e/index.html", b"/%2e", b"/docs%2findex.html", b"/docs%2Findex.html", b"/docs%5cindex.html",
               b"/index.html%00", b"/%00", b"//index.html", b"/docs//index.html", b"/./index.html", b"/%2e/index.html",
               b"/.env", b"/.git/config", b"/%2eenv", b"/%2egit/config", b"/out.txt", b"/etc/passwd", b"/same.html",
               b"/%zz", b"/index.html%", b"/" + b"a/" * 40 + b"x", b"/" + b"a" * 300]
    for a in attacks:
        r = ask(get(a))
        check("refused " + a.decode()[:40], code(r) in (b"400", b"404") and b"outside" not in r and b"SECRET" not in r and b"root:" not in r, head_of(r))
    for a in [b"http://localhost/../outside.txt", b"http://localhost/%2e%2e/outside.txt"]:
        r = ask(get(a))
        check("absolute form " + a.decode(), code(r) in (b"400", b"404") and b"outside" not in r, head_of(r))
    r = ask(get(b"/docs\\index.html"))
    check("raw backslash", code(r) in (b"400", b"404"), head_of(r))
    # One request after the other on one connection: a reply whose last small write waited for the client's delayed
    # ACK took 40 ms. Segments as on Ethernet; the next request goes out only once the reply is whole.
    for n in (100, 4000, 17000, 33000):
        write(ROOT + "/n%d.bin" % n, b"n" * n)
        s = socket.socket(); s.settimeout(10); s.setsockopt(socket.IPPROTO_TCP, socket.TCP_MAXSEG, 1400)
        s.connect(("127.0.0.1", 8443)); took, whole = [], 0
        with ctx.wrap_socket(s, server_hostname="localhost") as t:
            for _ in range(40):
                at = time.monotonic(); t.sendall(b"GET /n%d.bin HTTP/1.1\r\nHost: localhost\r\n\r\n" % n); r = b""
                while b"\r\n\r\n" not in r or len(body_of(r)) < n:
                    d = t.recv(65536)
                    if not d: break
                    r += d
                whole += body_of(r) == b"n" * n; took.append(time.monotonic() - at)
        ms = sorted(took)[20] * 1000
        check("%d bytes, 40 times on one connection, none waits" % n, whole == 40 and ms < 20, "median %.1f ms" % ms)
    # Browsers send these eight raw in a query (PHP-PLAN.md O20): accepted after the first '?', refused before it.
    for c in b"[]|\\^`{}":
        q, hx = bytes([c]), "%02x" % c
        for name, target in [("in a query", b"/style.css?a" + q + b"=1&b=" + q), ("after a second '?'", b"/style.css??" + q),
                             ("in an absolute-form query", b"https://localhost/style.css?" + q)]:
            r = ask(get(target))
            check("raw 0x%s %s" % (hx, name), code(r) == b"200" and body_of(r) == b"body{}\n", head_of(r))
        for name, target in [("in a path", b"/style.css" + q), ("in a path, before a query", b"/" + q + b"?x"),
                             ("in an absolute-form path", b"https://localhost/" + q + b"?x"), ("in an escape", b"/style.css?%4" + q)]:
            r = ask(get(target))
            check("raw 0x%s %s: 400" % (hx, name), code(r) == b"400", head_of(r))
    for c in b"\"#<>\t\x01\x7f\x80\xe9\xff":
        r = ask(get(b"/style.css?a[" + bytes([c]) + b"]"))
        check("0x%02x in a query: 400" % c, code(r) == b"400", head_of(r))
    r = ask(get(b"/style.css?a[ ]"))
    check("space in a query: 400", code(r) == b"400", head_of(r))
    # A file that changes while it is sent: the reply stops (close_notify) without the rest.
    write(ROOT + "/grow.bin", b"x" * 40_000_000)
    s = connect(); s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
    t = ctx.wrap_socket(s, server_hostname="localhost"); t.sendall(get(b"/grow.bin"))
    out = t.recv(1024)
    time.sleep(.3)
    write(ROOT + "/grow.bin", b"y" * 100)
    while True:
        try: d = t.recv(65536)
        except (ssl.SSLError, OSError): break
        if not d: break
        out += d
    t.close()
    check("file changed mid-reply: cut short", out.startswith(b"HTTP/1.1 200") and len(body_of(out)) < 40_000_000 and b"y" not in body_of(out), len(body_of(out)))
    # The same size and the same modification time, as a copy with cp -p leaves them: still another version, never mixed in.
    def swapped(how):
        write(ROOT + "/twin.bin", b"x" * 20_000_000); os.utime(ROOT + "/twin.bin", (1_700_000_000, 1_700_000_000))
        s = connect(); s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 65536)
        t = ctx.wrap_socket(s, server_hostname="localhost"); t.sendall(get(b"/twin.bin")); o = t.recv(1024); time.sleep(.3)
        write(ROOT + ("/twin.new" if how == "renamed" else "/twin.bin"), b"y" * 20_000_000)
        os.utime(ROOT + ("/twin.new" if how == "renamed" else "/twin.bin"), (1_700_000_000, 1_700_000_000))
        if how == "renamed": os.replace(ROOT + "/twin.new", ROOT + "/twin.bin")
        while True:
            try: d = t.recv(65536)
            except (ssl.SSLError, OSError): break
            o += d
            if not d or b"yy" in d: break
        t.close(); return o
    tags = []
    for how in ("renamed", "written over"):
        o = swapped(how); b = body_of(o); check("a twin %s mid-reply: cut short, not mixed" % how, o.startswith(b"HTTP/1.1 200") and 0 < len(b) < 20_000_000 and b"y" not in b, (len(b), b.count(b"y")))
        tags.append(re.search(rb'(?i)\r\netag: ("[^"]+")', o).group(1))
    check("each version has its own tag", len(set(tags)) == 2, tags)
finally:
    srv.kill(); srv.wait()

# A config with an unknown directive refuses to start, naming the line.
conf("root /srv/site\nlisten 80\n")
p = subprocess.run([BIN], capture_output=True, timeout=20)
check("bad config refuses to start", p.returncode == 27 and b"rattle.conf:2:" in p.stderr, p.stderr)
conf("root /srv/site\nheader Set-Cookie a=b\n")
p = subprocess.run([BIN], capture_output=True, timeout=20)
check("a header line for a field of the server's", p.returncode == 27 and b"rattle.conf:2: header: this field is the server's to send" in p.stderr, p.stderr)
conf("index index.html\n")
p = subprocess.run([BIN], capture_output=True, timeout=20)
check("missing root", p.returncode == 27 and b"rattle.conf" in p.stderr, p.stderr)
os.remove("/config/rattle.conf")
sys.exit(fail)
