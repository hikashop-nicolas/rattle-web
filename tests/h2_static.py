"""tlsweb serving a folder over HTTP/2 (STATIC-PLAN.md S5): the replies of tests/tlsweb_static.py through curl
and nghttp, several files on one connection, a large file through small windows, and h2spec with a site.

Writes /config/rattle.conf and a site under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-h2tools:local python3 /t/tests/h2_static.py /t/out/tlsweb
"""
import hashlib, os, re, shutil, ssl, struct, subprocess, sys, time, socket

BIN = sys.argv[1]
ROOT = "/srv/site"
URL = "https://localhost:8443"
assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"

def write(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(b)

shutil.rmtree("/srv", ignore_errors=True)
write(ROOT + "/index.html", b"<h1>home</h1>\n")
write(ROOT + "/style.css", b"body{}\n")
write(ROOT + "/app.js", b"1;\n")
write(ROOT + "/docs/index.html", b"<p>docs</p>\n")
write(ROOT + "/.env", b"SECRET=1\n")
write("/srv/outside.txt", b"outside\n")
os.symlink("/srv/outside.txt", ROOT + "/out.txt")
big = os.urandom(300_000)
write(ROOT + "/big.bin", big)
os.mkfifo(ROOT + "/fifo")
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
write("/config/rattle.conf", b"root /srv/site\nindex index.html\n")

fail = 0
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, str(info)[:160])
    fail |= not ok

def curl(path, *args):
    """(status, header dict, body) of one request over HTTP/2."""
    p = subprocess.run(["curl", "-sk", "--http2", "-D", "-", "-o", "/tmp/body", *args, URL + path], capture_output=True, timeout=60)
    lines = p.stdout.decode("latin-1").replace("\r", "").split("\n")
    m = re.match(r"HTTP/2 ([0-9]{3})", lines[0]) if lines else None
    hd = {}
    for l in lines[1:]:
        if ": " in l: k, v = l.split(": ", 1); hd[k.lower()] = v
    body = open("/tmp/body", "rb").read() if os.path.exists("/tmp/body") else b""
    if os.path.exists("/tmp/body"): os.remove("/tmp/body")
    return (m.group(1) if m else "none:" + lines[0]), hd, body

def frame(ty, fl, s, p=b""): return len(p).to_bytes(3, "big") + bytes([ty, fl]) + s.to_bytes(4, "big") + p

class Alone:
    """An HTTP/2 connection that sends nothing but what a test asks for (curl and nghttp always send more)."""
    def __init__(self, window=65535):
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE; c.set_alpn_protocols(["h2"])
        self.t = c.wrap_socket(socket.create_connection(("127.0.0.1", 8443), timeout=5)); self.buf = b""
        self.t.sendall(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n" + frame(4, 0, 0, struct.pack(">HI", 4, window)) + frame(4, 1, 0))
        self.read(lambda f: f[0] == 4 and f[1] & 1)
    def get(self, s, path, *extra):
        lit = lambda b: bytes([len(b)]) + b
        b = b"\x82\x87\x04" + lit(path) + b"\x01" + lit(b"localhost")
        for n, v in extra: b += b"\x00" + lit(n) + lit(v)
        self.t.sendall(frame(1, 5, s, b))
    def read(self, last, wait=3):
        """Frames (type, flags, stream, payload) up to one that last takes, or what came in wait seconds."""
        out, end = [], time.time() + wait
        while time.time() < end:
            while len(self.buf) >= 9 and len(self.buf) >= 9 + int.from_bytes(self.buf[:3], "big"):
                n = int.from_bytes(self.buf[:3], "big"); h = self.buf
                out.append((h[3], h[4], int.from_bytes(h[5:9], "big"), h[9:9 + n])); self.buf = h[9 + n:]
                if last(out[-1]): return out
            self.t.settimeout(max(.01, end - time.time()))
            try: d = self.t.recv(65536)
            except (TimeoutError, socket.timeout): break
            if not d: break
            self.buf += d
        return out
    def reply(self, s, wait=3):
        """(headers seen, body, ended) of stream s, with no frame sent meanwhile."""
        fs = [f for f in self.read(lambda f: f[2] == s and f[1] & 1, wait) if f[2] == s]
        return sum(f[0] == 1 for f in fs), b"".join(f[3] for f in fs if f[0] == 0), bool(fs) and bool(fs[-1][1] & 1)

srv = subprocess.Popen([BIN])
try:
    for _ in range(200):
        try: socket.create_connection(("127.0.0.1", 8443), timeout=1).close(); break
        except OSError: time.sleep(.05)
    st, hd, b = curl("/")
    check("index at / over h2", st == "200" and b == b"<h1>home</h1>\n" and hd.get("content-type") == "text/html; charset=utf-8", (st, hd))
    check("nosniff and HSTS", hd.get("x-content-type-options") == "nosniff" and hd.get("strict-transport-security") == "max-age=86400", hd)
    check("length", hd.get("content-length") == "14", hd)
    et, lm = hd.get("etag"), hd.get("last-modified")
    check("validators", et is not None and lm is not None, hd)
    st, hd, b = curl("/style.css")
    check("type text/css", st == "200" and hd.get("content-type") == "text/css; charset=utf-8" and b == b"body{}\n", (st, hd))
    for x, ct in TYPES:
        st, hd, b = curl("/types/t." + x)
        check("type of ." + x, (st, hd.get("content-type"), hd.get("x-content-type-options")) == ("200", ct, "nosniff"), (st, hd))
    st, hd, b = curl("/docs/")
    check("index of a folder", st == "200" and b == b"<p>docs</p>\n", st)
    st, hd, b = curl("/docs")
    check("301 adds the slash", st == "301" and hd.get("location") == "/docs/", (st, hd))
    st, hd, b = curl("/", "-H", "If-None-Match: " + (et or ""))
    check("304 on the ETag", st == "304" and b == b"", st)
    st, hd, b = curl("/", "-H", "If-Modified-Since: " + (lm or ""))
    check("304 on the date", st == "304", st)
    st, hd, b = curl("/big.bin", "-H", "Range: bytes=100-199")
    check("206", st == "206" and b == big[100:200] and hd.get("content-range") == "bytes 100-199/300000", (st, hd))
    st, hd, b = curl("/big.bin", "-H", "Range: bytes=-70000")
    check("206 suffix over several pieces", st == "206" and b == big[-70000:], (st, len(b)))
    st, hd, b = curl("/big.bin", "-H", "Range: bytes=300000-")
    check("416", st == "416" and hd.get("content-range") == "bytes */300000", (st, hd))
    st, hd, b = curl("/big.bin", "-I")
    check("HEAD", st == "200" and hd.get("content-length") == "300000", (st, hd))
    p = subprocess.run(["nghttp", "-s", "-H", ":method: HEAD", URL + "/big.bin"], capture_output=True, timeout=60)
    check("HEAD sends no DATA", p.returncode == 0 and re.search(rb"\s200\s+0\s+/big\.bin", p.stdout) is not None, p.stdout[-200:])
    st, hd, b = curl("/big.bin")
    check("large file", st == "200" and b == big, (st, len(b)))
    st, hd, b = curl("/missing.html")
    check("404", st == "404" and hd.get("strict-transport-security") == "max-age=86400", st)
    check("404 text does not speak of one page", b"only the page" not in b, b)
    st, hd, b = curl("/fifo")
    check("not a regular file: 403", st == "403", st)
    for a in ["/../outside.txt", "/%2e%2e/outside.txt", "/docs/%2e%2e/index.html", "/.env", "/out.txt", "/docs%2findex.html", "//index.html"]:
        st, hd, b = curl(a, "--path-as-is")
        check("refused " + a, st in ("400", "404") and b"outside" not in b and b"SECRET" not in b, st)
    # The site's own replies end without another frame from the client.
    a = Alone()
    for s, name, path, extra in [(1, "404", b"/missing", ()), (3, "403", b"/fifo", ()), (5, "416", b"/big.bin", ((b"range", b"bytes=300000-"),))]:
        a.get(s, path, *extra)
        h, b, end = a.reply(s)
        check(name + " whole with no further frame", h == 1 and len(b) > 0 and end, (h, b, end))
    # Raw in a query (PHP-PLAN.md O20): 0x88 is :status 200, 0x8c is 400 (RFC 7541 Appendix A).
    a, s = Alone(), 1
    def status(target):
        global s
        a.get(s, target)
        fs = [f for f in a.read(lambda f: f[2] == s and f[1] & 1) if f[2] == s]
        s += 2
        return fs[0][3][:1] if fs and fs[0][0] == 1 else b""
    for c in b"[]|\\^`{}":
        q = bytes([c])
        check("raw 0x%02x in a query" % c, status(b"/style.css?a" + q + b"=1") == b"\x88")
        check("raw 0x%02x in a path: 400" % c, status(b"/" + q + b"?x") == b"\x8c")
    for c in b" \"#<>\x01\x7f\x80\xff":
        got = status(b"/style.css?a" + bytes([c]))
        check("0x%02x in a query: refused" % c, got != b"\x88", got)
    for q, loc in [("/docs?x=1", "/docs/?x=1"), ("/docs?", "/docs/"), ("/docs?a[]=1|2", "/docs/?a%5B%5D=1%7C2"),
                  ("/docs?[]|\\^`{}", "/docs/?%5B%5D%7C%5C%5E%60%7B%7D"), ("/docs?a%5b=%41??/", "/docs/?a%5b=%41??/")]:
        st, hd, b = curl(q, "-g")
        check("301 keeps the query: " + q, st == "301" and hd.get("location") == loc, (st, hd))
    a = Alone(window=5)
    a.get(1, b"/missing")
    fs = a.read(lambda f: f[0] == 0)
    first = b"".join(f[3] for f in fs if f[0] == 0)
    check("404 through a 5-byte window: 5 bytes first", len(first) == 5 and not fs[-1][1] & 1, fs)
    a.t.sendall(frame(8, 0, 1, struct.pack(">I", 1000)))
    h, b, end = a.reply(1)
    check("then the rest", end and first + b == curl("/missing")[2], (first, b, end))
    # Several files on one connection, at once.
    p = subprocess.run(["nghttp", "-n", "-s", URL + "/big.bin", URL + "/style.css", URL + "/app.js", URL + "/docs/", URL + "/missing"],
                       capture_output=True, timeout=60)
    out = p.stdout.decode()
    codes = re.findall(r"^\s*[0-9]+\s+\+\S+\s+\+\S+\s+\S+\s+([0-9]{3})\s", out, re.M)
    check("five streams on one connection", p.returncode == 0 and sorted(codes) == ["200", "200", "200", "200", "404"], out[-400:])
    # A large file through a 64 KiB connection window and 32 KiB stream windows: WINDOW_UPDATE carries it.
    p = subprocess.run(["nghttp", "-w", "15", "-W", "16", URL + "/big.bin"], capture_output=True, timeout=60)
    check("large file through small windows", p.returncode == 0 and hashlib.sha256(p.stdout).digest() == hashlib.sha256(big).digest(), len(p.stdout))
    # Their DATA interleaves on stdout, so check the sizes; the content is checked above.
    p = subprocess.run(["nghttp", "-n", "-s", "-w", "15", "-W", "16", URL + "/big.bin?1", URL + "/big.bin?2", URL + "/big.bin?3"], capture_output=True, timeout=60)
    rows = re.findall(r"^\s*[0-9]+\s+\+\S+\s+\+\S+\s+\S+\s+([0-9]{3})\s+(\S+)\s", p.stdout.decode(), re.M)
    check("three large files sharing small windows", p.returncode == 0 and rows == [("200", "292K")] * 3, rows)
    # The file changes while it is sent: that stream is reset, the connection lives on.
    write(ROOT + "/grow.bin", b"x" * 20_000_000)
    q = subprocess.Popen(["nghttp", "-v", "-n", "-w", "14", "-W", "16", URL + "/grow.bin"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(.5)
    write(ROOT + "/grow.bin", b"y" * 100)
    o, e = q.communicate(timeout=60)
    got = sum(int(n) for n in re.findall(rb"recv DATA frame <length=([0-9]+)", o))
    check("file changed mid-reply: stream reset", 0 < got < 20_000_000 and re.search(rb"recv RST_STREAM frame <[^>]*stream_id=[0-9]+>\s+\(error_code=INTERNAL_ERROR", o) is not None, (got, o[-300:]))
    # The same size and modification time, as a copy with cp -p leaves them: still another version.
    write(ROOT + "/twin.bin", b"x" * 20_000_000); os.utime(ROOT + "/twin.bin", (1_700_000_000, 1_700_000_000))
    q = subprocess.Popen(["nghttp", "-v", "-n", "-w", "14", "-W", "16", URL + "/twin.bin"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(.3)
    write(ROOT + "/twin.new", b"y" * 20_000_000); os.utime(ROOT + "/twin.new", (1_700_000_000, 1_700_000_000)); os.replace(ROOT + "/twin.new", ROOT + "/twin.bin")
    o, e = q.communicate(timeout=60)
    got = sum(int(n) for n in re.findall(rb"recv DATA frame <length=([0-9]+)", o))
    check("a twin mid-reply: stream reset", 0 < got < 20_000_000 and re.search(rb"recv RST_STREAM frame <[^>]*stream_id=[0-9]+>\s+\(error_code=INTERNAL_ERROR", o) is not None, (got, o[-300:]))
    st, hd, b = curl("/app.js")
    check("server still serves after a reset", st == "200" and b == b"1;\n", st)
    # h2spec against a site's index: every case it runs must pass.
    # The h2spec 2.6.0 binary is built with Go 1.12, where TLS 1.3 is opt-in.
    p = subprocess.run(["h2spec", "-t", "-k", "-h", "127.0.0.1", "-p", "8443", "-o", "3"], capture_output=True, timeout=600, env=dict(os.environ, GODEBUG="tls13=1"))
    o = p.stdout.decode()
    m = re.search(r"([0-9]+) tests, ([0-9]+) passed, ([0-9]+) skipped, ([0-9]+) failed", o)
    check("h2spec with a site", m is not None and m.group(1) == m.group(2) and m.group(3) == "0" and m.group(4) == "0", m.group(0) if m else o[-300:])
finally:
    srv.kill(); srv.wait()
os.remove("/config/rattle.conf")
sys.exit(fail)
