"""port80 (PORT80-PLAN.md): plain HTTP answered with a 308 to https, an HTTP-01 challenge or an error; names, paths, content that is
not waited for, challenge files that must not leave, slots, deadlines, the oldest connection closed for a new one, refusals at start.

Writes /config/rattle.conf and folders under /srv, so run it only in a throwaway Linux container, as release.sh does:
  docker run --rm --network none --sysctl=net.ipv4.ip_unprivileged_port_start=1024 --sysctl="net.ipv4.tcp_wmem=4096 8192 16384" -v "$PWD":/t:ro rattle-web-check:3237c14 python3 /t/tests/port80.py /t/out/port80
"""
import os, re, resource, shutil, signal, socket, struct, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ipv6_kernel

BIN = sys.argv[1]
assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"
PORT = 8080

def write(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(b)

def conf(text):
    write("/config/rattle.conf", text.encode())

fail = 0
def check(name, ok, info=b""):
    global fail
    print("PASS" if ok else "FAIL", name, info[:160] if isinstance(info, bytes) else info, flush=True)
    fail |= not ok

def connect(port=None):
    for _ in range(200):
        try: return socket.create_connection(("127.0.0.1", port or PORT), timeout=30)
        except ConnectionRefusedError: time.sleep(.02)
    raise SystemExit("FAIL server did not listen")

def rest(s):
    out = b""
    while True:
        d = s.recv(65536)
        if not d: return out
        out += d

def ask(req, port=None):
    with connect(port) as s:
        s.sendall(req)
        return rest(s)

def req(host, path, method=b"GET", extra=b"", version=b"1.1"):
    h = b"" if host is None else b"Host: " + host + b"\r\n"
    return method + b" " + path + b" HTTP/" + version + b"\r\n" + h + extra + b"\r\n"

def code(r): return r[9:12]
def body(r): return r.split(b"\r\n\r\n", 1)[1] if b"\r\n\r\n" in r else b""
def fields(r): return [l.split(b": ", 1) for l in r.split(b"\r\n\r\n", 1)[0].split(b"\r\n")[1:]]
def field(r, name):
    v = [x[1] for x in fields(r) if x[0].lower() == name.lower()]
    return v[0] if len(v) == 1 else None

URI = re.compile(rb"https://[a-z0-9._-]+(:[0-9]+)?/[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]*\Z")
def sane(name, r):
    ok = r.startswith(b"HTTP/1.1 ") and b"strict-transport" not in r.lower() and field(r, b"Connection") == b"close" and field(r, b"Date") is not None
    l = field(r, b"Location")
    if l is not None: ok = ok and URI.match(l) is not None and code(r) == b"308"
    if not ok: check("well formed: " + name, False, r)

def up(name, request, want):
    r = ask(request); sane(name, r)
    check(name, code(r) == b"308" and field(r, b"Location") == want, r)
    return r

def status(name, request, want, **has):
    r = ask(request); sane(name, r)
    check(name, code(r) == want and field(r, b"Location") is None, r)
    return r

def start(text=None, **kw):
    if text is None: shutil.rmtree("/config", ignore_errors=True)
    else: conf(text)
    return subprocess.Popen([BIN], stderr=subprocess.PIPE, **kw)

def stop(p):
    alive = p.poll() is None
    if alive: p.kill()
    p.stderr.close(); p.wait()
    return alive

A = "acme_webroot /srv/acme\n"
SITES = "root /srv/a\n\nhost www.example.com Example.COM\nroot /srv/a\n\nhost *.shop.example.net\nroot /srv/b\n"
CH = "/srv/acme/.well-known/acme-challenge/"
TOK, PRINT = b"evaGxfADs6pSRb2LAv9IZf17Dt3juxGJ-PCt92wr_oA", b"nP1qzpXGymHBrUEepNY9HCsQk7K8KhOypzEt62jcerQ"
PRE = b"/.well-known/acme-challenge/"
for d in ("/srv/a", "/srv/b"): write(d + "/index.html", b"never served here\n")

os.makedirs("/srv/acme", exist_ok=True)  # empty, as before the first renewal

# ---- Names, paths, methods ----
p = start(A + SITES)
try:
    r = up("a name of the file", req(b"www.example.com", b"/a/b?x=1"), b"https://www.example.com/a/b?x=1")
    check("the fields of a 308", [f[0] for f in fields(r)] == [b"Date", b"Location", b"Content-Type", b"Content-Length", b"Connection"]
          and int(field(r, b"Content-Length")) == len(body(r)) > 0, r)
    h = ask(req(b"www.example.com", b"/a/b?x=1", b"HEAD"))
    check("HEAD: the same fields, no content", fields(h)[1:] == fields(r)[1:] and body(h) == b"" and code(h) == b"308", h)
    for host, want in [(b"WWW.Example.Com", b"www.example.com"), (b"example.com", b"Example.COM".lower()), (b"www.example.com.", b"www.example.com"),
                       (b"www.example.com:8080", b"www.example.com"), (b"www.example.com:80", b"www.example.com"), (b"LocalHost", b"localhost"),
                       (b"rattle-web.example.com", b"rattle-web.example.com"), (b"Mine_1.Shop.Example.net", b"mine_1.shop.example.net")]:
        up("name %s" % host.decode(), req(host, b"/x"), b"https://" + want + b"/x")
    for host in [b"other.example.org", b"192.0.2.1", b"[2001:db8::1]", b"[::1]:80", b"a.b.shop.example.net", b"shop.example.net",
                 b"x%2Fc.shop.example.net", b"a;b.shop.example.net", b"a" * 64 + b".shop.example.net", b"www.example.com.evil.example", b"evil-www.example.com"]:
        status("unknown name %s" % host.decode()[:40], req(host, b"/"), b"421")
    status("no Host", req(None, b"/"), b"400")
    status("HTTP/1.0 without Host", req(None, b"/", version=b"1.0"), b"400")
    up("HTTP/1.0 with Host", req(b"www.example.com", b"/", version=b"1.0"), b"https://www.example.com/")
    status("empty Host", req(b"", b"/"), b"400")
    status("Host twice", req(b"www.example.com", b"/", extra=b"Host: www.example.com\r\n"), b"400")
    status("user information in Host", req(b"www.example.com@evil.example", b"/"), b"400")
    status("HTTP/2.0", req(b"www.example.com", b"/", version=b"2.0"), b"505")
    status("not HTTP", b"\x16\x03\x01\x02\x00\x01\x00\x01\xfc\x03\x03\r\n\r\n", b"400")
    for path in [b"//evil.example", b"//evil.example/%2e%2e", b"/..", b"/%2e%2e/", b"/.env", b"/%0d%0aSet-Cookie:x", b"/a%20b", b"/@evil.example"]:
        up("path %s as sent" % path.decode(), req(b"www.example.com", path), b"https://www.example.com" + path)
    up("raw brackets in the query are encoded", req(b"www.example.com", b"/p?f[a]=1&b={x}|^"), b"https://www.example.com/p?f%5Ba%5D=1&b=%7Bx%7D%7C%5E")
    up("a lone question mark stays", req(b"www.example.com", b"/p?"), b"https://www.example.com/p?")
    long = b"/" + b"a" * 7900
    up("a long path", req(b"www.example.com", long), b"https://www.example.com" + long)
    r = ask(req(b"www.example.com", b"/" + b"a" * 9000)); check("too long a target", code(r) in (b"414", b"431"), r)
    r = ask(req(b"www.example.com", b"/", extra=b"X: " + b"a" * 9000 + b"\r\n")); check("too long a head", code(r) == b"431", r)
    up("absolute http target", req(b"other.example.org", b"http://www.example.com:8080/x?y"), b"https://www.example.com/x?y")
    up("absolute target without a path", req(b"www.example.com", b"http://example.com"), b"https://example.com/")
    up("absolute target, a lone query", req(b"www.example.com", b"http://example.com?q"), b"https://example.com/?q")
    status("absolute https target", req(b"www.example.com", b"https://www.example.com/x"), b"421")
    status("absolute target of another scheme", req(b"www.example.com", b"ftp://www.example.com/x"), b"421")
    status("absolute target, unknown name", req(b"www.example.com", b"http://evil.example/x"), b"421")
    status("TRACE", req(b"www.example.com", b"/", b"TRACE"), b"405")
    status("CONNECT", req(b"www.example.com:443", b"www.example.com:443", b"CONNECT"), b"405")
    status("OPTIONS *", req(b"www.example.com", b"*", b"OPTIONS"), b"204")
    for m in (b"PUT", b"DELETE", b"PROPFIND", b"OPTIONS"):
        up("method %s" % m.decode(), req(b"www.example.com", b"/", m), b"https://www.example.com/")

    # ---- Content is not waited for (R5) ----
    U = b"https://www.example.com/form"
    up("POST of 0", req(b"www.example.com", b"/form", b"POST", b"Content-Length: 0\r\n"), U)
    up("POST of 1 KB", req(b"www.example.com", b"/form", b"POST", b"Content-Length: 1000\r\n") + b"x" * 1000, U)
    t = time.time()
    up("1 GiB announced, nothing sent", req(b"www.example.com", b"/form", b"POST", b"Content-Length: 1073741824\r\n"), U)
    with connect() as s:
        s.sendall(req(b"www.example.com", b"/form", b"POST", b"Content-Length: 1000\r\nExpect: 100-continue\r\n"))
        r = s.recv(65536)
        check("Expect: 100-continue gets the 308 at once", code(r) == b"308" and time.time() - t < 4, r)
    up("chunked", req(b"www.example.com", b"/form", b"POST", b"Transfer-Encoding: chunked\r\n") + b"5\r\nhello\r\n0\r\n\r\n", U)
    status("both lengths", req(b"www.example.com", b"/form", b"POST", b"Content-Length: 5\r\nTransfer-Encoding: chunked\r\n") + b"0\r\n\r\n", b"400")
    with connect() as s:
        big, got = b"y" * 1_000_000, b""
        def push():
            try: s.sendall(req(b"www.example.com", b"/form", b"POST", b"Content-Length: 1000000\r\n") + big)
            except OSError: pass
        th = threading.Thread(target=push); th.start()
        try:
            while b"\r\n\r\n" not in got:
                d = s.recv(65536)
                if not d: break
                got += d
        except OSError: pass
        check("POST of 1 MB: the 308 arrives", field(got, b"Location") == U, got)
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass
        th.join()
    with connect() as s:
        one = req(b"www.example.com", b"/one"); s.sendall(one + req(b"www.example.com", b"/two"))
        r = rest(s); check("two requests in one go: one reply", r.count(b"HTTP/1.1 ") == 1 and field(r, b"Location").endswith(b"/one"), r)
    with connect() as s:
        for b in req(b"www.example.com", b"/slowly"): s.sendall(bytes([b])); time.sleep(.002)
        r = rest(s); check("a head in single bytes", field(r, b"Location") == b"https://www.example.com/slowly", r)

    # ---- Challenges ----
    good, chal = TOK + b"." + PRINT, lambda t: req(b"www.example.com", PRE + t)
    status("no challenge written yet", chal(TOK), b"404")
    def put(t, b): write(CH + t.decode(), b)
    def served(name, request, want=good):
        r = ask(request); sane(name, r)
        check(name, code(r) == b"200" and body(r) == want and field(r, b"Content-Type") == b"application/octet-stream"
              and field(r, b"Cache-Control") == b"no-store" and field(r, b"Content-Length") == b"%d" % len(good), r)
    put(TOK, good)
    served("a challenge", chal(TOK))
    served("a challenge: HEAD", req(b"www.example.com", PRE + TOK, b"HEAD"), b"")
    served("a challenge: unknown name", req(b"new.example.org", PRE + TOK))
    served("a challenge: by address", req(b"192.0.2.7", PRE + TOK))
    served("a challenge: absolute target", req(b"www.example.com", b"http://new.example.org" + PRE + TOK))
    served("a challenge: a query is ignored", chal(TOK + b"?a=b"))
    r = status("a challenge: POST", req(b"www.example.com", PRE + TOK, b"POST", b"Content-Length: 0\r\n"), b"405")
    check("a challenge: Allow", field(r, b"Allow") == b"GET, HEAD", r)
    status("a challenge under https://", req(b"www.example.com", b"https://www.example.com" + PRE + TOK), b"421")
    status("a challenge without Host", req(None, PRE + TOK), b"400")
    # certbot removes the inner folders after a renewal and makes them again at the next.
    shutil.rmtree("/srv/acme/.well-known"); status("the inner folders gone", chal(TOK), b"404")
    put(TOK, good); served("the inner folders made again", chal(TOK))
    for i, tail in enumerate([b"\n", b"\r\n", b" \t\n\n"]):
        put(TOK, good + tail); served("blanks after it are not sent %d" % i, chal(TOK))
    put(TOK, good + b"\n" * (1024 - len(good))); served("1,024 bytes", chal(TOK))
    for name, b in [("1,025 bytes", good + b"\n" * (1025 - len(good))), ("another token inside", b"x" + good[1:]), ("a print too short", good[:-1]),
                    ("a print too long", good + b"A"), ("text after it", good + b"\nsecret"), ("empty", b""), ("a key", b"-----BEGIN " + b"PRIVATE KEY-----\n"),
                    ("a byte outside the alphabet", good[:-1] + b"+")]:
        put(TOK, b); r = status("not a challenge: " + name, chal(TOK), b"404"); check("nothing of it leaves: " + name, b == b"" or b[:20] not in body(r), r)
    path = CH + TOK.decode()
    os.remove(path); os.mkfifo(path); t = time.time(); status("a FIFO", chal(TOK), b"404"); check("a FIFO does not hold it up", time.time() - t < 2)
    os.remove(path); os.mkdir(path); status("a folder", chal(TOK), b"404"); os.rmdir(path)
    write("/srv/out/acme-challenge/" + TOK.decode(), good)
    os.symlink("/srv/out/acme-challenge/" + TOK.decode(), path); status("a symbolic link to a file", chal(TOK), b"404"); os.remove(path)
    write(CH + "real", good); os.symlink("real", path); status("a symbolic link beside it", chal(TOK), b"404"); os.remove(path)
    os.remove(CH + "real"); os.rmdir(CH[:-1]); os.symlink("/srv/out/acme-challenge", CH[:-1]); status("a symbolic link one level up", chal(TOK), b"404"); os.remove(CH[:-1])
    os.rmdir("/srv/acme/.well-known"); os.symlink("/srv/out", "/srv/acme/.well-known"); status("a symbolic link two levels up", chal(TOK), b"404")
    os.remove("/srv/acme/.well-known"); put(TOK, good)
    os.chmod(path, 0); served("root reads it anyway", chal(TOK)); os.chmod(path, 0o644)
    for t, why in [(b"", "no name"), (b"a" * 21, "21 characters"), (b"a" * 129, "129 characters"), (b"../" + TOK, "a step up"), (TOK + b"/", "a slash after it"),
                   (TOK + b".txt", "a dot"), (b"%65" + TOK[1:], "an encoded letter"), (b"x/" + TOK, "a folder")]:
        if len(t) and "%" not in why and "/" not in t.decode(): put(t, t + b"." + PRINT)
        status("a bad token: " + why, chal(t), b"404")
    for t in (b"b" * 22, b"b" * 128, b"-_" * 20):
        put(t, t + b"." + PRINT); r = ask(chal(t)); check("a token of %d" % len(t), code(r) == b"200" and body(r) == t + b"." + PRINT, r)
    up("beside the prefix it is a redirect", req(b"www.example.com", b"/.well-known/security.txt"), b"https://www.example.com/.well-known/security.txt")
    up("the prefix without its slash", req(b"www.example.com", PRE[:-1]), b"https://www.example.com" + PRE[:-1])
    fds = "/proc/%d/fd" % p.pid
    n = len(os.listdir(fds))
    for _ in range(300): ask(chal(TOK)); ask(chal(b"c" * 30))
    check("no descriptor is left open", len(os.listdir(fds)) == n, "%d, then %d" % (n, len(os.listdir(fds))))

    # ---- Clients that go away ----
    for _ in range(50):
        s = connect(); s.sendall(req(b"www.example.com", b"/"))
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0)); s.close()
    for _ in range(50): connect().close()
    s = connect(); s.sendall(b"GET / HT"); s.shutdown(socket.SHUT_WR); check("the client ends in the middle of the head", rest(s) == b""); s.close()
    up("still there after resets", req(b"www.example.com", b"/"), b"https://www.example.com/")
finally:
    check("still running", stop(p), "exit %s" % p.returncode)

# ---- server_port, no folder, no file ----
p = start("server_port 8443\n" + SITES)
try:
    up("server_port is written", req(b"www.example.com:80", b"/x?y"), b"https://www.example.com:8443/x?y")
    up("without acme_webroot a challenge is a path like others", req(b"www.example.com", PRE + TOK), b"https://www.example.com:8443" + PRE + TOK)
finally: check("still running, server_port", stop(p))
p = start(None)
try:
    up("no file: localhost", req(b"localhost", b"/"), b"https://localhost/")
    status("no file: another name", req(b"www.example.com", b"/"), b"421")
finally: check("still running, no file", stop(p))
p = start("http_port 9090\n" + SITES)
try: check("http_port", code(ask(req(b"www.example.com", b"/"), 9090)) == b"308")
finally: check("still running, http_port", stop(p))

# ---- Slots and deadlines (R21 to R23) ----
p = start(SITES)
try:
    connect().close()
    slow = connect(); born = time.time()
    idle = [connect() for _ in range(600)]
    t = time.time(); up("600 idle connections: still an answer", req(b"www.example.com", b"/"), b"https://www.example.com/")
    check("and at once", time.time() - t < 1, "%.3f s" % (time.time() - t))
    def over(s, wait=1.0):
        s.settimeout(wait)
        try: return s.recv(1) == b""
        except socket.timeout: return False
        except OSError: return True
    check("the oldest made room", over(slow) and over(idle[0]) and over(idle[50]))
    check("the newest are kept", not over(idle[-1], .1) and not over(idle[-400], .1))
    for s in idle + [slow]: s.close()
    s = connect(); t = time.time()
    try:
        for b in req(b"www.example.com", b"/", extra=b"X: " + b"a" * 100 + b"\r\n"): s.sendall(bytes([b])); time.sleep(1)
    except OSError: pass
    check("one byte a second: cut after 10 s", 9 < time.time() - t < 14, "%.1f s" % (time.time() - t)); s.close()
    s = connect(); t = time.time(); closed = over(s, 15); check("nothing sent: closed after 10 s", closed and 9 < time.time() - t < 13, "%.1f s" % (time.time() - t)); s.close()
    s = connect(); s.sendall(req(b"www.example.com", b"/", b"POST", b"Content-Length: 100000\r\n")); s.recv(65536); t = time.time()
    r = rest(s); end = time.time() - t; s.sendall(b"x"); time.sleep(3.5)
    try: s.sendall(b"x"); time.sleep(.2); s.sendall(b"x"); gone = False
    except OSError: gone = True
    check("the client that never sends its content is left after 2 s", end < 1 and gone, "%.1f s" % end); s.close()
finally: check("still running, slots", stop(p))
# A client that never reads: a reply larger than what the kernel takes at once.
p = start(SITES)
try:
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2048)
    connect().close(); s.connect(("127.0.0.1", PORT)); s.sendall(req(b"www.example.com", b"/?" + b"^" * 7900))
    held = lambda: [l for f in ("tcp", "tcp6") for l in open("/proc/net/" + f).read().splitlines()[1:] if l.split()[1].endswith(":%04X" % PORT) and l.split()[3] == "01"]
    time.sleep(5); mid = len(held()); time.sleep(9); left = held()
    check("a client that never reads is cut", mid == 1 and not left, "%d after 5 s, %d after 14 s" % (mid, len(left))); s.close()
finally: check("still running, no reader", stop(p))
p = start(SITES, preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64)))
try:
    many = [connect() for _ in range(200)]
    up("64 descriptors, 200 connections: still an answer", req(b"www.example.com", b"/"), b"https://www.example.com/")
    c0 = sum(map(int, open("/proc/%d/stat" % p.pid).read().split()[13:15])); time.sleep(2)
    c1 = sum(map(int, open("/proc/%d/stat" % p.pid).read().split()[13:15]))
    check("and it does not spin", c1 - c0 < 50, "%d ticks" % (c1 - c0))
    for s in many: s.close()
finally: check("still running, 64 descriptors", stop(p))
p = start(SITES)
try:
    connect().close(); used = len(os.listdir("/proc/%d/fd" % p.pid))
    resource.prlimit(p.pid, resource.RLIMIT_NOFILE, (used + 8, used + 8))  # lowered while it runs: accept says EMFILE
    many = [connect() for _ in range(60)]
    up("no descriptor left while it runs: still an answer", req(b"www.example.com", b"/"), b"https://www.example.com/")
    for s in many: s.close()
finally: check("still running, no descriptor left", stop(p))

# ---- Start-up ----
def refused(name, text, code_, why, **kw):
    q = start(text, **kw)
    try: err = q.communicate(timeout=5)[1]
    except subprocess.TimeoutExpired: q.kill(); err = b"it started: " + q.communicate()[1]
    check(name, q.returncode == code_ and err == why.encode() + b"\n", b"%d " % q.returncode + err)
for name, good_, bad, why in [("http_port", "8081", ["0", "65536", "x", "80 81", ""], "one port, 1 to 65535"),
                             ("acme_webroot", "/srv/acme", ["srv/acme", "/srv/../acme", "/srv/.acme", "/srv//acme", ""], "the folder is an absolute path of plain names"),
                             ("http_connections", "512", ["15", "4097", "-1", "many", "16 17", ""], "one number, 16 to 4096"),
                             ("ipv6", "off", ["yes", "on off", ""], "on or off")]:
    for v in bad: refused("%s %s" % (name, v), "root /srv/a\n%s %s\n" % (name, v), 27, "rattle.conf:2: %s: %s" % (name, why))
    refused(name + " twice", "root /srv/a\n%s %s\n%s %s\n" % (name, good_, name, good_), 27, "rattle.conf:3: %s: given twice" % name)
    refused(name + " after a host", SITES + "%s %s\n" % (name, good_), 27, "rattle.conf:8: %s: before the first host line" % name)
refused("http_port 8443", "root /srv/a\nhttp_port 8443\n", 27, "rattle.conf:2: http_port: 8443 is the port tlsweb listens on")
for what in ("/srv/none", "/srv/a/index.html"):
    refused("acme_webroot " + what, "root /srv/a\nacme_webroot %s\n" % what, 27, "rattle.conf:2: acme_webroot: the folder cannot be opened")
other = socket.socket(); other.bind(("0.0.0.0", 8082)); other.listen()
refused("a port in use", "root /srv/a\nhttp_port 8082\n", 3, "port80: port 8082: already in use"); other.close()
if int(open("/proc/sys/net/ipv4/ip_unprivileged_port_start").read()) > 80:
    os.chmod(BIN, 0o755) if os.access(BIN, os.W_OK) and not os.access(BIN, os.X_OK) else None
    refused("a port not allowed", "root /srv/a\nhttp_port 80\n", 3, "port80: port 80: no permission", user=65534, group=65534)
else: check("a port not allowed: run with --sysctl=net.ipv4.ip_unprivileged_port_start=1024", False)
p = start("http_port 80\n" + SITES)
try: check("port 80 itself", code(ask(req(b"www.example.com", b"/"), 80)) == b"308")
finally: check("still running, port 80", stop(p))
a = start(SITES); b = None
try:
    connect().close(); b = start(SITES); time.sleep(.3)
    check("two copies on one port", a.poll() is None and b.poll() is None and all(code(ask(req(b"www.example.com", b"/"))) == b"308" for _ in range(40)))
    stop(a); time.sleep(.1)
    up("one stops, the other answers", req(b"www.example.com", b"/"), b"https://www.example.com/")
finally:
    if b: stop(b)
    stop(a) if a.returncode is None else None
# ---- IPv6 and IPv4 (IPV6-PLAN.md D8) ----
def six(port=None):
    try:
        with socket.create_connection(("::1", port or PORT), timeout=5) as s: s.sendall(req(b"www.example.com", b"/x")); return code(rest(s))
    except ConnectionRefusedError: return None
def four(): return code(ask(req(b"www.example.com", b"/x")))
for name, line, kw, want in [("both kinds by default", "", {}, b"308"), ("ipv6 off", "ipv6 off\n", {}, None), ("no IPv6 in the kernel", "", {"preexec_fn": ipv6_kernel.refusing(97)}, None)]:
    p = start(line + SITES, **kw)
    try: got = four(), six(); check(name, got == (b"308", want), str(got))
    finally: check("still running, " + name, stop(p))
q = start(SITES, preexec_fn=ipv6_kernel.refusing(13))
try: q.communicate(timeout=5)
except subprocess.TimeoutExpired: q.kill()
check("any other refusal of an IPv6 socket stops the start", q.returncode == 1, b"%d" % (q.returncode or 0))
print("port80:", "FAIL" if fail else "all passed")
sys.exit(1 if fail else 0)
