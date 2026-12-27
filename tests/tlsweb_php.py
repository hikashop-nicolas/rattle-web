#!/usr/bin/env python3
"""tlsweb passing HTTP/1.1 requests to a real PHP-FPM (PHP-PLAN.md P4), and to a stub responder for what PHP cannot do.

  python3 tests/tlsweb_php.py TLSWEB [FPM_IMAGE [CHECK_IMAGE [PART...]]]

Runs on a host with Docker, in four parts at the same time (PARTS). Each part has one throwaway container with PHP-FPM
and one with tlsweb and the client, no network, sharing the document root and the socket's folder in two volumes that
are removed at the end. The second container runs this same file with "client". One PASS or FAIL line per check; exit 1
if any fails. Takes about 70 s: the 60 s limit of a silent PHP (504) is one of the checks.
"""
import hashlib, json, os, re, shutil, socket, ssl, struct, subprocess, sys, threading, time, urllib.parse
from urllib.parse import quote
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import php_gzip_cases as Z

FPM = "php:8.4-fpm@sha256:cac1a98c3857bd820ae1d73d09a12e959dfa33fb4c6c1333cf8b2229a52ee25f"
CHECK = "rattle-web-check:3237c14"

POOLS = """[www]
user = www-data
group = www-data
listen = /run/fpm/php.sock
listen.mode = 0666
pm = static
pm.max_children = 8
catch_workers_output = yes
php_admin_value[post_max_size] = 200M
php_admin_value[memory_limit] = 512M
php_admin_value[display_errors] = 0
php_admin_value[output_buffering] = 0
[one]
user = www-data
group = www-data
listen = /run/fpm/one.sock
listen.mode = 0666
pm = static
pm.max_children = 1
request_terminate_timeout = 4s
[lazy]
user = www-data
group = www-data
listen = /run/fpm/lazy.sock
listen.mode = 0666
pm = static
pm.max_children = 8
php_admin_value[enable_post_data_reading] = 0
"""

SCRIPTS = {
    "index.php": "<?php echo 'front:', $_SERVER['REQUEST_URI'], ':', $_SERVER['SCRIPT_NAME'], ':', $_SERVER['PATH_INFO'] ?? '';",
    "api/index.php": "<?php echo 'api:', $_SERVER['REQUEST_URI'];",
    "dir/index.php": "<?php echo 'dir index';",
    "hello.php": "<?php echo 'hello from php';",
    "env.php": "<?php header('Content-Type: application/json'); echo json_encode($_SERVER);",
    "method.php": "<?php header('X-Method: ' . $_SERVER['REQUEST_METHOD']); echo $_SERVER['REQUEST_METHOD'];",
    "sha.php": "<?php $b = file_get_contents('php://input'); echo strlen($b), ':', hash('sha256', $b), ':', $_SERVER['CONTENT_LENGTH'] ?? '-';",
    "noread.php": "<?php echo 'did not read';",
    "slowread.php": "<?php $f = fopen('php://input', 'r'); $n = 0; usleep(1500000); while (!feof($f)) { $n += strlen(fread($f, 65536)); } echo $n;",
    "big.php": "<?php for ($i = 0; $i < 32; $i++) { echo str_repeat(chr(97 + $i % 26), 1048576); }",
    "drip.php": "<?php for ($i = 0; $i < 300; $i++) { echo $i, ','; flush(); }",
    "status.php": "<?php http_response_code(404); header('X-Test: one'); echo 'not here';",
    "redirect.php": "<?php header('Location: https://rattle-web.example.com/new');",
    "local.php": "<?php header('Location: /elsewhere');",
    "fields.php": (
        "<?php foreach (['Connection: close', 'Keep-Alive: timeout=5', 'Proxy-Connection: keep-alive',"
        " 'Transfer-Encoding: chunked', 'TE: trailers', 'Trailer: X-T', 'Upgrade: h2c',"
        " 'Date: Mon, 01 Jan 2001 00:00:00 GMT', 'Server: php', 'Strict-Transport-Security: max-age=1',"
        " 'X-Keep: yes'] as $h) { header($h); } setcookie('a', '1'); setcookie('b', '2'); setcookie('c', '3'); echo 'ok';"),
    "clen.php": "<?php header('Content-Length: 5'); echo 'hello';",
    "clen_short.php": "<?php header('Content-Length: 10'); echo 'hello';",
    "clen_long.php": "<?php header('Content-Length: 3'); echo 'hello';",
    "clen_late.php": "<?php header('Content-Length: 3'); echo 'abc'; flush(); usleep(300000); echo 'defg';",
    "clen_two.php": "<?php header('Content-Length: 5, 5'); echo 'hello';",
    "head16k.php": "<?php header_remove(); header('Content-type: text/plain'); header('X-Big: ' . str_repeat('a', (int) $_GET['n'])); echo 'b';",
    "n204.php": "<?php http_response_code(204); header('Content-Length: 9');",
    "n304.php": "<?php http_response_code(304); header('Content-Length: 9');",
    "sleep.php": "<?php sleep(20); echo 'late';",
    "cut.php": "<?php echo str_repeat('p', 1000); flush(); sleep(20);",
    "kill.php": "<?php posix_kill(getmypid(), 9);",
    "half.php": "<?php usleep(400000); echo 'one at a time';",
    "count.php": "<?php file_put_contents('/run/fpm/count', 'x', FILE_APPEND); $b = file_get_contents('php://input'); file_put_contents('/run/fpm/got', strlen($b) . \"\\n\", FILE_APPEND); echo 'counted';",
    "up/evil.php": "<?php echo 'ran';",
    "up/x.jpg": '<?php echo "ran"; ?>',
    "wp-config.php.bak": "<?php $secret = 'SOURCE';",
    "x.PHP": "<?php $secret = 'SOURCE';",
    "x.phtml": "<?php $secret = 'SOURCE';",
    "a.inc": "<?php $secret = 'SOURCE';",
    "style.css": "body{}\n",
    **Z.SCRIPTS,
}


# ---- the host side ----

def driver(argv, parts=None, script="tlsweb_php.py"):
    """Each part runs in its own pair of containers, all at the same time."""
    tlsweb = os.path.abspath(argv[0])
    fpm = (argv[1] if len(argv) > 1 else "") or FPM
    image = argv[2] if len(argv) > 2 else CHECK
    names = argv[3:] or list(parts or PARTS)
    codes = {}
    ts = [threading.Thread(target=lambda n=n: codes.update({n: pair(n, tlsweb, fpm, image, script)})) for n in names]
    for t in ts: t.start()
    for t in ts: t.join()
    return max(codes.get(n, 1) for n in names)


def pair(part, tlsweb, fpm, image, script):
    here = os.path.dirname(os.path.abspath(__file__))
    tag = f"rwphp-{os.getpid()}-{part}"
    run = lambda *a, **k: subprocess.run(["docker", *a], check=True, stdout=subprocess.DEVNULL, **k)
    www, sock = f"{tag}-www", f"{tag}-run"
    code = 1
    try:
        run("volume", "create", www)
        run("volume", "create", sock)
        mounts = ["-v", f"{www}:/srv", "-v", f"{sock}:/run/fpm"]
        run("run", "--rm", "--network", "none", *mounts, "-v", f"{here}:/t:ro", image, "python3", "-B", f"/t/{script}", "files")
        run("run", "-d", "--name", f"{tag}-fpm", "--network", "none", *mounts, fpm, "sh", "-c",
            "cp /run/fpm/pools.conf /usr/local/etc/php-fpm.d/zz.conf; rm -f /usr/local/etc/php-fpm.d/www.conf "
            "/usr/local/etc/php-fpm.d/docker.conf /usr/local/etc/php-fpm.d/zz-docker.conf; exec php-fpm -F")
        code = subprocess.run(["docker", "run", "--rm", "--name", f"{tag}-web", "--network", "none", *mounts,
                               "-v", f"{here}:/t:ro", "-v", f"{tlsweb}:/rel/tlsweb:ro", image,
                               "timeout", "400", "python3", "-B", f"/t/{script}", "client", "/rel/tlsweb", part]).returncode
        if code:
            subprocess.run(["docker", "logs", "--tail", "20", f"{tag}-fpm"])
    finally:
        for c in (f"{tag}-web", f"{tag}-fpm"):
            subprocess.run(["docker", "rm", "-f", c], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for v in (www, sock):
            subprocess.run(["docker", "volume", "rm", "-f", v], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return code


def files():
    for name, text in SCRIPTS.items():
        p = "/srv/www/" + name
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f: f.write(text)
    os.symlink("/srv/www/hello.php", "/srv/www/link.php")
    os.makedirs("/srv/files", exist_ok=True)
    for name, text in {"f.txt": "a file\n", "s.php": "<?php 'SOURCE';", "index.html": "files index\n"}.items():
        with open("/srv/files/" + name, "w") as f: f.write(text)
    os.makedirs("/srv/plain", exist_ok=True)
    for name, text in {"b.html": "second index\n", "x.php": "<?php 'SOURCE';"}.items():
        with open("/srv/plain/" + name, "w") as f: f.write(text)
    with open("/run/fpm/pools.conf", "w") as f: f.write(POOLS)
    os.chmod("/run/fpm", 0o777)


# ---- the client side ----

checks = [0, 0]


def check(name, ok, detail=""):
    checks[0 if ok else 1] += 1
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" {str(detail)[:300]}"), flush=True)


ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
ctx.set_alpn_protocols(["http/1.1"])


def dial(rcvbuf=None, who="127.0.0.2"):
    for _ in range(200):
        s = socket.socket()
        s.settimeout(90)
        if rcvbuf: s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcvbuf)
        try:
            s.bind((who, 0))  # not the server's address: REMOTE_ADDR and SERVER_ADDR differ
            s.connect(("127.0.0.1", 8443))
            return ctx.wrap_socket(s, server_hostname=None)
        except (ConnectionRefusedError, ConnectionResetError):
            s.close(); time.sleep(.05)
    raise SystemExit("FAIL server did not listen")


class Reply:
    """One reply read from a connection: status, fields, body; cut: it ended before its framing says."""
    def __init__(self, t, method="GET", buf=b"", pause=0):
        self.cut, self.body, self.more, self.eof = False, b"", b"", False
        self.t, self.buf, self.pause = t, bytearray(buf), pause
        while b"\r\n\r\n" not in self.buf:
            if not self.pull(): break
        h, sep, rest = bytes(self.buf).partition(b"\r\n\r\n")
        self.head = h
        self.buf = bytearray(rest)
        self.code = int(h[9:12]) if h[9:12].isdigit() else 0
        self.fields = [tuple(x.strip() for x in l.split(b":", 1)) for l in h.split(b"\r\n")[1:]]
        if not sep: self.cut = True; return
        cl, te = self.get(b"content-length"), self.get(b"transfer-encoding")
        if method == "HEAD" or self.code in (204, 304) or self.code < 200: pass
        elif te == b"chunked": self.chunks()
        elif cl is not None:
            while len(self.buf) < int(cl):
                if not self.pull(): self.cut = True; break
            self.body = bytes(self.buf[:int(cl)]); self.buf = self.buf[int(cl):]
        else:
            while self.pull(): pass
            self.body = bytes(self.buf); self.buf = bytearray()
        self.more = bytes(self.buf)

    def pull(self):
        if self.pause: time.sleep(self.pause)
        try: d = self.t.recv(65536)
        except (ssl.SSLError, OSError): d = b""
        self.eof = not d
        self.buf += d
        return bool(d)

    def chunks(self):
        out, i = [], 0
        while True:
            while (j := self.buf.find(b"\r\n", i)) < 0:
                if not self.pull(): self.cut = True; self.body = b"".join(out); return
            n = int(self.buf[i:j], 16)
            while len(self.buf) < j + 2 + n + 2:
                if not self.pull(): self.cut = True; self.body = b"".join(out); return
            out.append(bytes(self.buf[j + 2:j + 2 + n])); i = j + 2 + n + 2
            if n == 0: break
            if i > 1 << 20: del self.buf[:i]; i = 0
        self.body = b"".join(out); self.buf = self.buf[i:]

    def get(self, name):
        v = [x[1] for x in self.fields if x[0].lower() == name]
        return v[0] if v else None

    def all(self, name): return [x[1] for x in self.fields if x[0].lower() == name]


def req(path, method="GET", host="localhost", extra="", body=b"", close=False):
    cl = f"Content-Length: {len(body)}\r\n" if body or method in ("POST", "PUT") else ""
    return (f"{method} {path} HTTP/1.1\r\nHost: {host}\r\n{extra}{cl}" + ("Connection: close\r\n" if close else "") + "\r\n").encode() + body


def ask(path, method="GET", **k):
    with dial() as t:
        t.sendall(req(path, method, **k))
        return Reply(t, method)


def chunked(parts, path="/sha.php", host="localhost"):
    b = b"".join(b"%x\r\n%s\r\n" % (len(p), p) for p in parts) + b"0\r\n\r\n"
    return b, f"POST {path} HTTP/1.1\r\nHost: {host}\r\nTransfer-Encoding: chunked\r\n\r\n".encode() + b


def cpu(pid):
    """CPU time of the server so far, in ms."""
    with open(f"/proc/{pid}/schedstat") as f: return int(f.read().split()[0]) / 1e6


def rss(pid):
    with open(f"/proc/{pid}/status") as f:
        return int(re.search(r"VmRSS:\s+(\d+)", f.read()).group(1))


# ---- a stub FastCGI responder ----

def rec(t, b, i=1, pad=0): return struct.pack(">BBHHBB", 1, t, i, len(b), pad, 0) + b + bytes(pad)
END = rec(3, bytes(8))
OK = b"Content-Type: text/plain\r\n\r\n"

STUBS = {
    "good": rec(6, OK + b"stub") + rec(6, b"") + END,
    "bytes": rec(6, OK + b"in pieces") + rec(6, b"") + END,
    "badver": b"\x02" + rec(6, OK + b"x")[1:],
    "badtype": rec(99, b"zz") + rec(6, OK + b"after") + END,
    "otherid": rec(6, OK + b"x", i=2) + END,
    "barecr": rec(6, b"X-A: a\rb\r\n\r\nx") + END,
    "s100": rec(6, b"Status: 100 Continue\r\n\r\n") + END,
    "s103": rec(6, b"Status: 103 Early\r\n\r\nx") + END,
    "max": rec(6, OK + b"m" * (65535 - len(OK))) + rec(6, b"n" * 65535, pad=255) + END,
    "stderr": rec(6, OK) + rec(7, b"e" * 60000) + rec(6, b"after stderr") + END,
    "stderr2": rec(6, OK) + b"".join(rec(7, b"e" * 60000) for _ in range(5)) + rec(6, b"after stderr") + END,
    # The same bytes in small records and in large ones, for the CPU they cost.
    "tiny": rec(6, OK) + rec(6, b"x") * 100000 + END,
    "wide": rec(6, OK) + rec(6, b"x" * 12500) * 8 + END,
    "tinyerr": rec(6, OK) + rec(7, b"e") * 30000 + rec(6, b"after stderr") + END,
    "widebytes": rec(6, OK) + rec(6, b"x" * 13500) * 20 + END,
    "overload": rec(3, b"\0\0\0\0\x02\0\0\0"),
    "nohead": rec(6, b"") + END,
    "eof": b"",
    "latecut": rec(6, OK + b"half"),
    "hang": None,
}


def stub(path):
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(path); srv.listen(128)
    held = []

    def one(c):
        b, params, done = b"", b"", False
        while not done:
            d = c.recv(65536)
            if not d: c.close(); return
            b += d
            while len(b) >= 8:
                n, p = struct.unpack(">HB", b[4:7])
                if len(b) < 8 + n + p: break
                if b[1] == 4: params += b[8:8 + n]
                if b[1] == 5 and n == 0: done = True
                b = b[8 + n + p:]
        name = re.search(rb"/([a-z0-9]+)\.php", params).group(1).decode()
        out = STUBS[name]
        if out is None: held.append(c); return
        try:
            if name == "bytes":
                for i in range(len(out)): c.sendall(out[i:i + 1]); time.sleep(.002)
            else: c.sendall(out)
        except OSError: pass
        c.close()

    def loop():
        while True:
            c, _ = srv.accept()
            threading.Thread(target=one, args=(c,), daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()


def client(binary, part, parts=None):
    os.makedirs("/config", exist_ok=True); os.makedirs("/certs", exist_ok=True); os.makedirs("/run/stub", exist_ok=True)
    os.makedirs("/opt/stub", exist_ok=True)
    for n in STUBS: open(f"/opt/stub/{n}.php", "w").write("<?php")
    if not os.path.exists("/certs/privkey.pem"):
        subprocess.run("openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out /certs/privkey.pem && "
                       "openssl req -x509 -new -key /certs/privkey.pem -subj /CN=localhost -days 2 -out /certs/fullchain.pem",
                       shell=True, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    dead = socket.socket(socket.AF_UNIX); dead.bind("/run/stub/dead.sock"); dead.close()
    stub("/run/stub/stub.sock")
    seen = socket.socket(socket.AF_UNIX); seen.bind("/run/stub/seen.sock"); seen.listen(8); seen.settimeout(0)
    global fpm_seen
    fpm_seen = seen
    with open("/config/rattle.conf", "w") as f:
        f.write("server_port 443\nroot /srv/www\nphp /run/fpm/php.sock\nfront / /index.php\nfront /api /api/index.php\n"
                "static /up\nlocation /files /srv/files\n\n"
                "host small.example.com\nroot /srv/www\nphp /run/fpm/php.sock\nbody_max 10000\n\n"
                "host none.example.com\nroot /srv/www\nphp /run/stub/none.sock\n\n"
                "host dead.example.com\nroot /srv/www\nphp /run/stub/dead.sock\n\n"
                "host one.example.com\nroot /srv/www\nphp /run/fpm/one.sock\n\n"
                "host lazy.example.com\nroot /srv/www\nphp /run/fpm/lazy.sock\n\n"
                "host moved.example.com\nroot /srv/www\nphp /run/stub/seen.sock\nfront / /index.php\nlocation /files /srv/files\n"
                "redirect /hello.php 301 /new\nredirect /old/* 302 /new/*\nredirect /files/f.txt 302 /new\nredirect /style.css 302 /new\n\n"
                "host stub.example.com\nroot /opt/stub\nphp /run/stub/stub.sock\n\n"
                "host plain.example.com\nroot /srv/plain\nindex a.html b.html\n" + Z.SITES)
    for _ in range(200):
        if all(os.path.exists(f"/run/fpm/{n}.sock") for n in ("php", "one", "lazy")): break
        time.sleep(.05)
    web = subprocess.Popen([binary])
    try:
        (parts or PARTS)[part](web)
        time.sleep(.3)
        fds = os.listdir(f"/proc/{web.pid}/fd")
        check(f"no descriptor is left behind ({part})", len(fds) < 40, len(fds))
    finally:
        check(f"the server is still running ({part})", web.poll() is None, web.returncode)
        web.kill()


def untouched():
    """Whether nobody has connected to the FastCGI socket of moved.example.com."""
    try: fpm_seen.accept()[0].close(); return False
    except BlockingIOError: return True


MOVED = [("/hello.php?a=1", 301, b"/new?a=1"), ("/old/x.php/y", 302, b"/new/x.php/y"), ("/old/wp-config.php.bak", 302, b"/new/wp-config.php.bak"),
         ("/files/f.txt", 302, b"/new"), ("/style.css", 302, b"/new")]

text = lambda path, **k: ask(path, **k).body
sums = lambda b: b"%d:%s:%d" % (len(b), hashlib.sha256(b).hexdigest().encode(), len(b))
s = lambda n: ask(f"/{n}.php", host="stub.example.com")


def dispatch(web):
    # ---- redirects in front of a PHP site (REDIRECTS-PLAN.md R7) ----
    for p, code, to in MOVED:
        r = ask(p, host="moved.example.com", method="POST", body=b"x" * 20000)
        check(f"{p} is redirected with its content unread", (r.code, r.get(b"location"), r.get(b"connection")) == (code, to, b"close"), r.head)
        r = ask(p, host="moved.example.com"); check(f"{p} is redirected", (r.code, r.get(b"location")) == (code, to), r.head)
    check("PHP-FPM saw no connection for them", untouched())
    r = ask("/files/index.html", host="moved.example.com"); check("a neighbour in a location is served", r.body == b"files index\n", r.head)
    with dial() as t:
        t.sendall(req("/hello.php/x", host="moved.example.com")); time.sleep(.3)
        check("a neighbour goes to PHP-FPM", not untouched())
    # ---- dispatch ----
    r = ask("/hello.php")
    check("a script answers", (r.code, r.body) == (200, b"hello from php"), (r.head, r.body))
    check("its reply is framed", r.get(b"transfer-encoding") == b"chunked" and r.get(b"content-length") is None, r.head)
    r = ask("/missing.php"); check("a missing script is 404 from the server", r.code == 404 and b"front" not in r.body, r.body)
    check("the first .php segment is the script", text("/index.php/a/b") == b"front:/index.php/a/b:/index.php:/a/b", text("/index.php/a/b"))
    check("a path that names nothing goes to the front script", text("/some/pretty/url?q=1") == b"front:/some/pretty/url?q=1:/index.php:")
    # A name no file can have is a missing path (D8, O7).
    word = "日本語の長いタイトル" * 14
    alias = urllib.parse.quote(word)
    long = {"300 bytes": "/" + "a" * 300, "256 bytes": "/" + "a" * 256, "255 bytes": "/" + "a" * 255,
            "a long folder": "/" + "a" * 300 + "/x", "a final slash": "/" + "a" * 300 + "/", "420 encoded bytes": "/" + alias,
            "a long name in a real folder": "/dir/" + "b" * 300, "4700 bytes in short names": ("/" + "c" * 234) * 20,
            "7000 bytes": "/" + "d" * 7000}
    assert len(word.encode()) == 420
    for n, p in long.items():
        r = ask(p); check(f"a too-long address goes to the front script: {n}", (r.code, r.body) == (200, f"front:{p}:/index.php:".encode()), (r.head, r.body[:200]))
        r = ask(p, host="one.example.com"); check(f"without a front script it is 404: {n}", r.code == 404 and b"front" not in r.body, r.head)
    p = "/api/" + "a" * 300; check("the longest front prefix wins for it too", text(p) == b"api:" + p.encode())
    for n, p in {"a script": "/" + "a" * 300 + ".php", "a script, then a path": "/" + "a" * 300 + ".php/x", "under a static folder": "/up/" + "a" * 300,
                 "in a location": "/files/" + "a" * 300, "a dotfile": "/." + "a" * 300, "script-like": "/" + "a" * 300 + ".php.bak",
                 "an encoded slash": "/" + "a" * 300 + "%2Fx", "a control byte": "/" + "a" * 300 + "%01"}.items():
        for h in ("localhost", "one.example.com") if n[:2] == "a " else ("localhost",):
            r = ask(p, host=h); check(f"a too-long name is 404 from the server: {n}, {h}", r.code == 404 and b"front" not in r.body, (r.head, r.body[:200]))
    p = "/index.php/" + alias; check("a long PATH_INFO", text(p) == b"front:" + p.encode() + b":/index.php:/" + word.encode(), text(p)[:200])
    r = ask("/" + "a" * 300, host="plain.example.com"); check("a too-long name on a site without PHP is 404", r.code == 404, r.head)
    check("the longest front prefix wins", text("/api/items/3") == b"api:/api/items/3")
    check("the root's index is index.php", text("/") == b"front:/:/index.php:", text("/"))
    check("a folder's index is index.php", text("/dir/") == b"dir index")
    r = ask("/dir?a[]=1&b=2"); check("a folder's 301 keeps the query", (r.code, r.get(b"location")) == (301, b"/dir/?a%5B%5D=1&b=2"), r.head)
    for p in ("/x.PHP", "/wp-config.php.bak", "/x.phtml", "/a.inc", "/link.php", "/up/evil.php", "/up/x.jpg/y.php", "/files/s.php"):
        r = ask(p); check(f"{p} is 404 without source", r.code == 404 and b"SOURCE" not in r.body and b"ran" != r.body, (r.code, r.body))
    r = ask("/up/x.jpg"); check("a file under static is sent, not run", (r.code, r.body) == (200, SCRIPTS["up/x.jpg"].encode()), r.head)
    r = ask("/style.css"); check("a file of the site is a file", (r.code, r.body) == (200, b"body{}\n"), r.head)
    r = ask("/files/f.txt"); check("a location's file", (r.code, r.body) == (200, b"a file\n"), r.head)
    r = ask("/files/"); check("a location's index is not PHP", (r.code, r.body) == (200, b"files index\n"), r.head)
    r = ask("/", host="plain.example.com"); check("the second index name", (r.code, r.body) == (200, b"second index\n"), (r.head, r.body))
    r = ask("/style.css", "POST", body=b"x"); check("POST to a file is 405", r.code == 405, r.head)
    for m in ("OPTIONS", "DELETE", "PUT", "PATCH", "PROPFIND"):
        r = ask("/method.php", m); check(f"{m} reaches PHP", (r.code, r.body) == (200, m.encode()), r.head)
    r = ask("/method.php", "HEAD"); check("HEAD has PHP's fields and no body", r.code == 200 and r.get(b"x-method") == b"HEAD" and not r.more, r.head)
    r = ask("/method.php", "TRACE"); check("TRACE does not reach PHP", r.code != 200 and b"TRACE" not in r.body, r.head)

    # ---- params ----
    e = json.loads(text("/env.php/in%20fo?a=1&b=%32", extra="Proxy: evil\r\nX-Two: 1\r\nX-Two: 2\r\nCookie: k=v\r\nContent-Type: text/x\r\n"))
    want = {"SCRIPT_FILENAME": "/srv/www/env.php", "SCRIPT_NAME": "/env.php", "PATH_INFO": "/in fo", "QUERY_STRING": "a=1&b=%32",
            "REQUEST_URI": "/env.php/in%20fo?a=1&b=%32", "DOCUMENT_ROOT": "/srv/www", "SERVER_NAME": "localhost", "SERVER_PORT": "443",
            "SERVER_PROTOCOL": "HTTP/1.1", "REMOTE_ADDR": "127.0.0.2", "SERVER_ADDR": "127.0.0.1", "HTTPS": "on", "REQUEST_METHOD": "GET",
            "GATEWAY_INTERFACE": "CGI/1.1", "HTTP_HOST": "localhost", "HTTP_COOKIE": "k=v"}
    for k, v in want.items(): check(f"param {k}", e.get(k) == v, e.get(k))
    check("param REMOTE_PORT", e.get("REMOTE_PORT", "").isdigit() and int(e["REMOTE_PORT"]) > 1023, e.get("REMOTE_PORT"))
    check("no HTTP_PROXY", "HTTP_PROXY" not in e)
    again = json.loads(text(quote(e["SCRIPT_NAME"] + e["PATH_INFO"]) + "?" + e["QUERY_STRING"]))  # RFC 3875 3.3: the Script-URI
    check("the Script-URI gives the same script and path info", all(again.get(k) == e.get(k) for k in ("SCRIPT_NAME", "PATH_INFO", "QUERY_STRING", "SCRIPT_FILENAME")), again)
    # Raw in a query (PHP-PLAN.md O20): PHP gets these as they came, and none of them in a path.
    raw = "a[]=1&b[x]=2|3&c=\\^`{}"
    q = json.loads(text("/env.php/p?" + raw))
    check("raw characters reach PHP unchanged", (q.get("QUERY_STRING"), q.get("REQUEST_URI")) == (raw, "/env.php/p?" + raw), (q.get("QUERY_STRING"), q.get("REQUEST_URI")))
    r = ask("/page/[1]?" + raw); check("raw brackets in a path stay refused", r.code == 400, r.head)
    check("two fields of one name", e.get("HTTP_X_TWO") in ("1, 2", "1,2"), e.get("HTTP_X_TWO"))
    check("no CONTENT_TYPE without content", e.get("CONTENT_TYPE", "") == "" and "HTTP_CONTENT_TYPE" not in e, e.get("CONTENT_TYPE"))
    e = json.loads(text("/env.php", method="POST", body=b"abc", extra="Content-Type: text/x\r\n"))
    check("CONTENT_TYPE and CONTENT_LENGTH with content", (e.get("CONTENT_TYPE"), e.get("CONTENT_LENGTH")) == ("text/x", "3"), (e.get("CONTENT_TYPE"), e.get("CONTENT_LENGTH")))

    # Requests one after the other on one connection: a small write that waits for the client's ACK takes 40 ms.
    for path in ("/hello.php", "/style.css"):
        took = []
        with dial() as t:
            for _ in range(30):
                at = time.time(); t.sendall(req(path)); r = Reply(t); took.append(time.time() - at)
        check(f"30 small replies of {path} without a wait", r.code == 200 and sorted(took)[15] < .02, f"median {sorted(took)[15] * 1000:.1f} ms")


def bodies(web):
    for n in (0, 1, 16383, 16384, 16385, 1 << 20, 8 << 20):
        b = os.urandom(n); r = ask("/sha.php", "POST", body=b)
        check(f"a body of {n} bytes", (r.code, r.body) == (200, sums(b)), (r.head, r.body))
    b = os.urandom(100 << 20); r = ask("/sha.php", "POST", body=b)
    check("a body of 100 MiB", (r.code, r.body) == (200, sums(b)), (r.head, r.body))
    check("the server held little of it", rss(web.pid) < 40000, rss(web.pid))
    b = os.urandom(20000)
    with dial() as t:
        q = req("/sha.php", "POST", body=b)
        for i in range(0, len(q), 997): t.sendall(q[i:i + 997]); time.sleep(.001)
        check("a body in small pieces", Reply(t).body == sums(b))
    # Chunked (D14, O5): at most 16384 bytes as sent, framing included.
    whole = {}
    for n in range(16300, 16384):
        size = len(chunked([b"z" * n])[0])
        whole[size] = n
    cases = [("small", [b"hello ", b"chunks"]), ("empty", []), ("of 16384 bytes as sent", [b"z" * whole[16384]])]
    for name, parts in cases:
        wire, q = chunked(parts); b = b"".join(parts)
        with dial() as t: t.sendall(q); r = Reply(t)
        check(f"a chunked body, {name}", (r.code, r.body) == (200, sums(b)), (len(wire), r.head, r.body))
    wire, q = chunked([b"z" * (whole[16384] + 1)])
    with dial() as t: t.sendall(q); r = Reply(t)
    check("a chunked body of 16385 bytes as sent is 411", len(wire) == 16385 and r.code == 411, (len(wire), r.head))
    _, q = chunked([b"z" * 10001], host="small.example.com")
    with dial() as t: t.sendall(q); r = Reply(t)
    check("a chunked body over body_max is 413", r.code == 413, r.head)
    _, q = chunked([b"z" * 10000], host="small.example.com")
    with dial() as t: t.sendall(q); r = Reply(t)
    check("a chunked body of body_max bytes", r.code == 200, r.head)
    r = ask("/count.php", "POST", host="small.example.com", body=b"z" * 10001)
    check("a body over body_max is 413 and PHP sees nothing", r.code == 413 and not os.path.exists("/run/fpm/count"), r.head)
    # A client cut mid-body: PHP never gets a complete request.
    with dial() as t:
        t.sendall(b"POST /count.php HTTP/1.1\r\nHost: localhost\r\nContent-Length: 100000\r\n\r\n" + b"z" * 50000); time.sleep(.3)
    time.sleep(.5)
    got = open("/run/fpm/got").read().split() if os.path.exists("/run/fpm/got") else []
    check("a body cut short is never whole at PHP", "100000" not in got, got)
    r = ask("/noread.php", "POST", body=b"z" * (4 << 20))
    check("a script that answers without reading", r.code == 200 and r.body == b"did not read", (r.head, r.body))
    with dial() as t:
        t.sendall(b"POST /sha.php HTTP/1.1\r\nHost: localhost\r\nContent-Length: 20000\r\nExpect: 100-continue\r\n\r\n")
        r = Reply(t); check("100 when PHP is there", r.code == 100, r.head)
        t.sendall(b"y" * 20000); r = Reply(t, buf=r.more)
        check("then the reply", (r.code, r.body) == (200, sums(b"y" * 20000)), (r.head, r.body))
    with dial() as t:
        t.sendall(b"POST /sha.php HTTP/1.1\r\nHost: none.example.com\r\nContent-Length: 20000\r\nExpect: 100-continue\r\n\r\n")
        r = Reply(t); check("no 100 when PHP is down: 502", r.code == 502, r.head)

    # ---- backpressure ----
    r = ask("/slowread.php", "POST", body=b"z" * (32 << 20))
    check("PHP reading slowly gets it all", r.body == str(32 << 20).encode(), (r.head, r.body))
    with dial(rcvbuf=4096) as t:
        t.sendall(req("/big.php")); time.sleep(1); held = rss(web.pid); r = Reply(t)
    check("a slow reader gets 32 MiB", r.code == 200 and len(r.body) == 32 << 20 and not r.cut
          and r.body == b"".join(bytes([97 + i % 26]) * 1048576 for i in range(32)), (r.head, len(r.body)))
    check("the server did not hold it", held < 40000 and rss(web.pid) < 40000, (held, rss(web.pid)))


def replies(web):
    r = ask("/drip.php"); check("300 flushes", r.body == b"".join(b"%d," % i for i in range(300)) and not r.cut, r.body[-40:])
    r = ask("/status.php"); check("PHP's status", (r.code, r.get(b"x-test"), r.body) == (404, b"one", b"not here"), r.head)
    r = ask("/redirect.php"); check("Location gives 302", (r.code, r.get(b"location")) == (302, b"https://rattle-web.example.com/new"), r.head)
    r = ask("/local.php"); check("a local Location", (r.code, r.get(b"location")) == (302, b"/elsewhere"), r.head)
    r = ask("/fields.php")
    check("three Set-Cookie", [c[:4] for c in r.all(b"set-cookie")] == [b"a=1", b"b=2", b"c=3"] or len(r.all(b"set-cookie")) == 3, r.head)
    check("fields PHP may not set", r.get(b"x-keep") == b"yes" and r.get(b"te") is None and r.get(b"trailer") is None and r.get(b"upgrade") is None
          and r.get(b"keep-alive") is None and r.get(b"proxy-connection") is None and b"2001" not in r.head and r.all(b"server") != [b"php"]
          and r.all(b"strict-transport-security") != [b"max-age=1"] and r.all(b"transfer-encoding") == [b"chunked"], r.head)
    with dial() as t:
        t.sendall(req("/clen.php")); r = Reply(t)
        check("PHP's exact Content-Length", (r.code, r.get(b"content-length"), r.body) == (200, b"5", b"hello") and r.get(b"transfer-encoding") is None, r.head)
        t.sendall(req("/hello.php")); r = Reply(t, buf=r.more); check("the connection is kept", r.body == b"hello from php", r.head)
    r = ask("/clen_short.php"); check("a body shorter than its Content-Length is cut", r.cut, (r.head, r.body))
    r = ask("/clen_long.php"); check("a body longer than its Content-Length from the start is 502", r.code == 502, (r.head, r.body, r.more))
    r = ask("/clen_late.php"); check("one that grows longer later: none sent past it", r.code == 200 and r.body == b"abc" and not r.more, (r.head, r.body, r.more))
    r = ask("/clen_two.php"); check("two Content-Length values are 502", r.code == 502, r.head)
    r = ask("/head16k.php?n=15000"); check("a header block under 16 KiB", r.code == 200 and len(r.get(b"x-big") or b"") == 15000, r.head[:200])
    r = ask("/head16k.php?n=16400"); check("a header block over 16 KiB is 502", r.code == 502, r.head[:200])
    for n in (204, 304):
        with dial() as t:
            t.sendall(req(f"/n{n}.php") + req("/hello.php")); r = Reply(t); nxt = Reply(t, buf=r.more)
        check(f"{n} has no body", r.code == n and r.get(b"transfer-encoding") is None and nxt.body == b"hello from php", (r.head, nxt.head))
        want = None if n == 204 else b"9"
        check(f"PHP's Content-Length on a {n}: {'dropped' if n == 204 else 'kept'}", r.get(b"content-length") == want, r.head)
    with dial() as t:
        t.sendall(req("/hello.php") + req("/style.css") + req("/sha.php", "POST", body=b"abc") + req("/dir/", close=True))
        out, buf = [], b""
        for _ in range(4): r = Reply(t, buf=buf); buf = r.more; out.append(r.body)
    check("four requests sent at once, answered in order", out == [b"hello from php", b"body{}\n", sums(b"abc"), b"dir index"], out)
    r = ask("/hello.php", close=True); check("Connection: close", r.get(b"connection") == b"close" and not r.more, r.head)
    with dial() as t:
        t.sendall(b"GET /hello.php HTTP/1.0\r\nHost: localhost\r\n\r\n"); r = Reply(t)
    check("HTTP/1.0 gets no chunks", r.get(b"transfer-encoding") is None and r.body == b"hello from php" and r.eof, (r.head, r.body))

    # ---- failures ----
    r = ask("/hello.php", host="none.example.com"); check("no socket is 502", r.code == 502, r.head)
    r = ask("/hello.php", host="dead.example.com"); check("a socket nobody listens on is 502", r.code == 502, r.head)
    r = ask("/style.css", host="none.example.com"); check("files are served without PHP", r.body == b"body{}\n", r.head)
    r = ask("/sleep.php", host="one.example.com"); check("PHP killed before any output is 502", r.code == 502, r.head)
    r = ask("/cut.php", host="one.example.com"); check("PHP killed after some output: the reply is cut", r.code == 200 and r.cut, (r.head, r.body))
    r = ask("/kill.php"); check("PHP that dies is 502", r.code == 502, r.head)
    out = []
    ts = [threading.Thread(target=lambda: out.append(ask("/half.php", host="one.example.com").body)) for _ in range(6)]
    for t in ts: t.start()
    for t in ts: t.join()
    check("one PHP worker serves six clients", out == [b"one at a time"] * 6, out)

    # ---- the stub ----
    r = s("good"); check("stub: a good reply", (r.code, r.body) == (200, b"stub"), r.head)
    r = s("bytes"); check("stub: byte by byte", (r.code, r.body) == (200, b"in pieces"), (r.head, r.body))
    for n in ("badver", "barecr", "s100", "s103", "nohead", "eof"):
        r = s(n); check(f"stub: {n} is 502", r.code == 502, (r.head, r.body))
    r = s("otherid"); check("stub: another request's record is not the reply", r.body != b"x", (r.head, r.body))
    r = s("badtype"); check("stub: an unknown record type", r.code == 502 or r.body == b"after", (r.head, r.body))
    r = s("max"); check("stub: records of 65535 bytes", len(r.body) == 2 * 65535 - len(OK) and not r.cut, (r.head, len(r.body)))
    r = s("stderr"); check("stub: STDERR under 64 KiB is dropped", r.body == b"after stderr" and not r.cut, (r.head, r.body))
    r = s("stderr2"); check("stub: STDERR over 64 KiB cuts the reply", r.cut or r.code == 502, (r.head, r.body))
    r = s("overload"); check("stub: OVERLOADED is 503", r.code == 503, r.head)
    r = s("latecut"); check("stub: an end without END_REQUEST cuts the reply", r.cut, (r.head, r.body))


def places(web):
    # The 64 places at PHP, taken by requests nobody answers: 504 after 60 s, and 503 for one that waits 5 s.
    hang = []

    def hold():
        # From another address: one has at most 64 connections (ACCESS-PLAN.md C1).
        t0 = time.time()
        with dial(who="127.0.0.3") as t:
            t.sendall(req("/hang.php", host="stub.example.com")); r = Reply(t)
        hang.append((r.code, time.time() - t0))

    ts = [threading.Thread(target=hold) for _ in range(64)]
    for t in ts: t.start()
    time.sleep(2)
    t0 = time.time(); r = ask("/hello.php"); w = time.time() - t0
    check("no place at PHP: 503 after 5 s", r.code == 503 and 4 <= w <= 9, (r.code, w))
    t0 = time.time(); r = ask("/style.css"); check("files go on meanwhile", r.body == b"body{}\n" and time.time() - t0 < 1, r.head)
    t0 = time.time(); r = ask("/missing.php"); check("so do the server's own replies", r.code == 404 and time.time() - t0 < 1, r.head)
    for t in ts: t.join()
    check("a silent PHP is 504 after 60 s", len(hang) == 64 and all(c == 504 and 58 <= w <= 70 for c, w in hang), sorted(hang)[:3] + sorted(hang)[-3:])
    r = ask("/hello.php"); check("the places are free again", r.body == b"hello from php", r.head)

    # ---- the CPU many small records cost (PHP-PLAN.md D29) ----
    # Against that of small files: large records would be no measure, they get cheaper with every faster cipher.
    def cost(n, size):
        best = 1e9
        for _ in range(3):
            c = cpu(web.pid); r = s(n); best = min(best, cpu(web.pid) - c)
            if len(r.body) != size or r.cut: return 1e9
        return best

    def files(n=1000):
        best = 1e9
        for _ in range(3):
            with dial() as t:
                b = b""; c = cpu(web.pid)
                for _ in range(n): t.sendall(req("/style.css")); r = Reply(t, buf=b); b = r.more
                best = min(best, cpu(web.pid) - c)
            if r.body != b"body{}\n": return 0
        return best
    y = files()
    for name, limit, a in (("100000 body bytes, one to a record", 20, ("tiny", 100000)), ("30000 one-byte STDERR records", 1, ("tinyerr", 12))):
        x = cost(*a)
        check(f"CPU of {name}: at most {limit} times that of 1000 small files", 0 < x <= limit * y, f"{x:.1f} ms against {y:.1f} ms")
        print(f"     {x:.1f} ms against {y:.1f} ms", flush=True)


def zipped(web):
    """COMPRESSION-PLAN.md phase 4."""
    def get(path, extra, method, host):
        r = ask(path, method, host=host, extra="".join(f"{n}: {v}\r\n" for n, v in extra))
        r.whole = not r.cut; return r
    Z.run(check, get)
    zip_ = dict(host="zip.example.com", extra="Accept-Encoding: gzip\r\n")
    with dial() as t:
        t.sendall(req(Z.path(3000), **zip_) + req("/hello.php") + req(Z.path(3000), "HEAD", **zip_) + req(Z.path(700, f=9), **zip_))
        a = Reply(t); b = Reply(t, buf=a.more); c = Reply(t, "HEAD", buf=b.more); d = Reply(t, buf=c.more)
        check("four in a row on one connection", Z.unzip(a.body) == Z.page(3000) and b.body == b"hello from php" and c.body == b"" and Z.unzip(d.body) == Z.page(700), (a.head, b.head, c.head, d.head))
        check("in chunks", a.get(b"transfer-encoding") == b"chunked", a.head)
    with dial() as t:
        t.sendall(req(Z.path(3000), **zip_).replace(b" HTTP/1.1\r\n", b" HTTP/1.0\r\n", 1)); r = Reply(t)
        check("HTTP/1.0 gets it as it is", r.body == Z.page(3000) and r.get(b"content-encoding") is None and r.get(b"transfer-encoding") is None, r.head)
    with dial() as t:
        t0 = time.time(); t.sendall(req("/later.php", **zip_)); b = b""; import zlib
        while time.time() - t0 < 2 and b.count(b"\r\n") < 12:
            t.settimeout(2)
            try: b += t.recv(65536)
            except (TimeoutError, socket.timeout, ssl.SSLWantReadError): break
        w = time.time() - t0; t.settimeout(20); r = Reply(t, buf=b)
        h = b.partition(b"\r\n\r\n")[2]; out, d = b"", zlib.decompressobj(31)
        while h[:1] and (n := int(h.partition(b"\r\n")[0], 16)): h = h.partition(b"\r\n")[2]; out += d.decompress(h[:n]); h = h[n + 2:]
        check("what PHP flushed can be read before the page is done", out == b"first " * 1000 and w < 2.5, (len(out), w))
        check("and the rest comes", Z.unzip(r.body) == b"first " * 1000 + b"last", r.head)
    # A client that reads slowly gets it all, and the server does not hold it all.
    m = rss(web.pid)
    with dial(rcvbuf=4096) as t:
        t.sendall(req(Z.path(8000000, r=True), **zip_)); time.sleep(1.5); m2 = rss(web.pid); r = Reply(t)
        check("a slow client: whole, and memory bounded", Z.unzip(r.body) == Z.page(8000000, True) and m2 - m < 4000, (m, m2, r.head))
    x, y = 1e9, 1e9
    for _ in range(3):
        c = cpu(web.pid); r = ask("/tiny.php", host="zipstub.example.com", extra="Accept-Encoding: gzip\r\n"); x = min(x, cpu(web.pid) - c)
        ok = Z.unzip(r.body) == b"x" * 100000
        c = cpu(web.pid); ask("/tiny.php", host="stub.example.com"); y = min(y, cpu(web.pid) - c)
    check("100000 records of one byte: at most 12 times the CPU of the same as they are", ok and x <= 12 * y, f"{x:.1f} ms against {y:.1f} ms")
    print(f"     {x:.1f} ms against {y:.1f} ms, {len(r.body)} bytes", flush=True)


PARTS = {"dispatch": dispatch, "bodies": bodies, "replies": replies, "places": places, "zipped": zipped}


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a: raise SystemExit(__doc__)
    if a[0] == "files": files(); raise SystemExit
    if a[0] == "client":
        client(a[1], a[2]); print(f"{checks[0]} passed, {checks[1]} failed ({a[2]})"); raise SystemExit(1 if checks[1] else 0)
    raise SystemExit(driver(a))
