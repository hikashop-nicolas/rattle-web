"""The sites, their `header` lines and the cases that tests/tlsweb_headers.py and tests/h2_headers.py share (ACCESS-PLAN.md H2 to H4).
Each case runs first without the lines and then with them: but for the fields a case names, the two replies must be the same, dates aside."""
import os, shutil
import access_cases as C

HSTS = "max-age=31536000; includeSubDomains"
LINES = """header X-Frame-Options SAMEORIGIN
header *.svg X-Frame-Options DENY
header /assets/exact.svg X-Frame-Options EXACT
header /assets/* X-Frame-Options FOLDER
header /assets/deep/* X-Frame-Options DEEP
header /assets/* Cache-Control max-age=2592000
header /* Strict-Transport-Security """ + HSTS + """
header *.svg Content-Security-Policy script-src 'none'
header X-Lines mine
header X-Odd a\\r\\nSet-Cookie: x=1	"q" # no comment"""
ODD = "a\\r\\nSet-Cookie: x=1\t\"q\" # no comment"
# Without PHP, and lines of its own only.
FILES_LINES = "header X-Files yes\nheader /c/* Cache-Control max-age=60"

def conf(lines):
    a, f = (LINES, FILES_LINES) if lines else ("", "")
    if lines == "shuffled": a = "\n".join(LINES.split("\n")[::-1])
    C.conf("root /srv/site\nphp /run/fpm.sock\nindex index.php index.html\nbody_max 1000\nredirect /old 301 /new\ndeny /shut.php\n" + a
           + "\n\nhost files.example.com\nroot /srv/files\n" + f + "\n\nhost bare.example.com\nroot /srv/files\n")

D, F, BARE = "localhost", "files.example.com", "bare.example.com"
SITE = {"x-frame-options": ["SAMEORIGIN"], "strict-transport-security": [HSTS], "x-lines": ["mine"], "x-odd": [ODD]}
def site(**k): return {**SITE, **{n.replace("_", "-"): v for n, v in k.items()}}
CSP, YEAR, FILE = ["script-src 'none'"], ["max-age=2592000"], {"x-files": ["yes"]}

# (what, host, method, address, fields of the request, content, status, the fields the lines change with all their values)
CASES = [
    ("a file", D, "GET", "/a.txt", {}, None, 200, site()), ("HEAD", D, "HEAD", "/a.txt", {}, None, 200, site()),
    ("a query changes nothing", D, "GET", "/a.txt?b=c.svg", {}, None, 200, site()),
    ("a folder's caching", D, "GET", "/assets/a.css", {}, None, 200, site(x_frame_options=["FOLDER"], cache_control=YEAR)),
    ("percent-encoded", D, "GET", "/%61ssets/%61.css", {}, None, 200, site(x_frame_options=["FOLDER"], cache_control=YEAR)),
    ("the longer folder", D, "GET", "/assets/deep/a.css", {}, None, 200, site(x_frame_options=["DEEP"], cache_control=YEAR)),
    ("not a folder of the same beginning", D, "GET", "/assetsx/a.css", {}, None, 200, site()),
    ("an extension", D, "GET", "/p.svg", {}, None, 200, site(x_frame_options=["DENY"], content_security_policy=CSP)),
    ("in capitals", D, "GET", "/P.SVG", {}, None, 200, site(x_frame_options=["DENY"], content_security_policy=CSP)),
    ("an extension before a folder", D, "GET", "/assets/deep/p.svg", {}, None, 200, site(x_frame_options=["DENY"], content_security_policy=CSP, cache_control=YEAR)),
    ("the address itself first", D, "GET", "/assets/exact.svg", {}, None, 200, site(x_frame_options=["EXACT"], content_security_policy=CSP, cache_control=YEAR)),
    ("304", D, "GET", "/assets/a.css", {"if-none-match": "*"}, None, 304, site(x_frame_options=["FOLDER"], cache_control=YEAR)),
    ("206", D, "GET", "/assets/a.css", {"range": "bytes=1-2"}, None, 206, site(x_frame_options=["FOLDER"], cache_control=YEAR)),
    # No caching line on any of these.
    ("416", D, "GET", "/assets/a.css", {"range": "bytes=900-"}, None, 416, site(x_frame_options=["FOLDER"])),
    ("412", D, "GET", "/assets/a.css", {"if-match": '"no"'}, None, 412, site(x_frame_options=["FOLDER"])),
    ("404", D, "GET", "/assets/none.css", {}, None, 404, site(x_frame_options=["FOLDER"])), ("405", D, "POST", "/assets/a.css", {}, b"x", 405, site(x_frame_options=["FOLDER"])),
    ("204", D, "OPTIONS", "/assets/a.css", {}, None, 204, site(x_frame_options=["FOLDER"])),
    ("403 of the server", D, "GET", "/shut.php", {}, None, 403, site()), ("403 behind PATH_INFO", D, "GET", "/shut.php/x.svg", {}, None, 403, site(x_frame_options=["DENY"], content_security_policy=CSP)),
    ("the folder's own redirect", D, "GET", "/assets/deep", {}, None, 301, site(x_frame_options=["DEEP"])),
    ("a redirect line", D, "GET", "/old", {}, None, 301, site()),
    ("413", D, "POST", "/plain.php", {}, b"b" * 1001, 413, site()),
    # PHP: its own fields stay, but for the HSTS it may not send, and only the missing ones are added.
    ("a script", D, "GET", "/plain.php", {}, None, 200, site()), ("a script, HEAD", D, "HEAD", "/plain.php", {}, None, 200, site()), ("a script, POST", D, "POST", "/plain.php", {}, b"b" * 1000, 200, site()),
    ("a script in a cached folder", D, "GET", "/assets/plain.php", {}, None, 200, site(x_frame_options=["FOLDER"])),
    ("PHP's own fields", D, "GET", "/assets/own.php", {}, None, 200, {"strict-transport-security": [HSTS], "x-lines": ["theirs"], "x-frame-options": ["PHP"], "cache-control": ["private"], "x-odd": [ODD]}),
    ("PHP's field given twice", D, "GET", "/twice.php", {}, None, 200, site(x_lines=["one", "two"])), ("PHP's 404", D, "GET", "/lost.php", {}, None, 404, site()),
    ("PHP's 304", D, "GET", "/same.php", {}, None, 304, site()), ("502", D, "GET", "/bad.php", {}, None, 502, site()), ("502 without a word", D, "GET", "/dies.php", {}, None, 502, site()),
    # The other sites.
    ("a site without PHP", F, "GET", "/", {}, None, 200, FILE), ("its cached folder", F, "GET", "/c/a.txt", {}, None, 200, {**FILE, "cache-control": ["max-age=60"]}),
    ("a file over 64 KiB", F, "GET", "/c/big.bin", {}, None, 200, {**FILE, "cache-control": ["max-age=60"]}), ("its 404", F, "GET", "/c/none", {}, None, 404, FILE),
    ("a site without lines", BARE, "GET", "/c/a.txt", {}, None, 200, {}), ("its 404 too", BARE, "GET", "/none", {}, None, 404, {}),
]

class Fpm(C.Fpm):
    OUT = {b"/own.php": b"X-LINES: theirs\r\nX-Frame-Options: PHP\r\nCache-Control: private\r\nStrict-Transport-Security: max-age=1\r\n", b"/twice.php": b"X-Lines: one\r\nX-Lines: two\r\n",
           b"/lost.php": b"Status: 404 Not Found\r\n", b"/same.php": b"Status: 304 Not Modified\r\n"}
    def out(self, p):
        n = p[b"SCRIPT_NAME"]; n = n[n.rfind(b"/"):]
        if n == b"/dies.php": return b""
        if n == b"/bad.php": return b"no field at all\r\n\r\ntext"
        return b"Content-Type: text/plain\r\n" + self.OUT.get(n, b"") + b"\r\n" + (b"" if n == b"/same.php" else b"ran " + n + b"\n")

def setup():
    assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"
    for d in ("/srv/site", "/srv/files"): shutil.rmtree(d, ignore_errors=True)
    php = ["shut", "plain", "assets/plain", "assets/own", "twice", "lost", "same", "bad", "dies"]
    for n in ["site/%s.php" % n for n in php] + ["site/a.txt", "site/p.svg", "site/P.SVG", "site/assets/a.css", "site/assets/exact.svg", "site/assets/deep/a.css", "site/assets/deep/p.svg", "site/assets/deep/index.html",
              "site/assetsx/a.css", "files/index.html", "files/c/a.txt", "files/c/big.bin"]:
        p = os.path.join("/srv", n); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f: f.write(n.encode() * (20000 if n.endswith(".bin") else 1)); os.utime(p, (1700000000, 1700000000))
    os.makedirs("/config", exist_ok=True); os.makedirs("/run", exist_ok=True)

def plain(fields): return sorted(x for x in fields if x[0] != "date")

def judge(check, tag, bare, got):
    """bare, got: by case, (status, [(name, value)], content)."""
    for what, host, method, target, _, _, code, want in CASES:
        b, g = bare[what], got[what]; name = "%s %s: %s %s" % (tag, what, method, target)
        vals = lambda r, n: [v for k, v in r[1] if k == n]
        ok = g[0] == b[0] == code and g[2] == b[2]
        # What the case names is there with these values; nothing else changed.
        ok = ok and all(vals(g, n) == v for n, v in want.items()) and [x for x in plain(g[1]) if x[0] not in want] == [x for x in plain(b[1]) if x[0] not in want]
        check(name, ok, (g[0], [x for x in g[1] if x not in b[1]], [x for x in b[1] if x not in g[1]], g[2][:60], b[0]))
