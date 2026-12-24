#!/usr/bin/env python3
"""The fcgi crate against a real PHP-FPM (FCGI-PLAN.md, phase F5; PHP-PLAN.md P1).

Usage: python3 tests/fcgi_fpm.py PROBE [IMAGE]

PROBE is the fcgiprobe binary (tools/fcgiprobe.sh builds it to out/fcgiprobe); IMAGE defaults to
php:8.4-fpm. The driver runs on the host and needs Docker. It starts one throwaway PHP-FPM container
with no network, the test scripts and the probe mounted read-only, and FPM listening on a Unix socket
inside the container. Each case runs the probe there (docker exec): the probe reads a job on stdin,
makes the request through the proved library (params, request records, reply engine, CGI split and
fields) and prints what it got. The h1 cases give it a raw HTTP/1.x request instead: http::preq builds the
description and the fields, http::prep the whole HTTP/1.1 reply, which Python's http.client reads back. The request is streamed as tlsweb will send it (PHP-PLAN.md D15:
the opening, STDIN records of at most 16384 bytes, the empty STDIN record) unless a job says whole. Both directions use FastCGI name-value pairs. One PASS or FAIL line
per check; exit 1 if any fails.
"""
import hashlib
import http.client
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

SOCK = "/run/fpm/php.sock"
ROOT = "/srv/www"

POOL = """[www]
listen = /run/fpm/php.sock
listen.mode = 0666
pm = static
pm.max_children = 2
request_terminate_timeout = 3s
catch_workers_output = yes
php_admin_value[post_max_size] = 1M
php_admin_value[memory_limit] = 128M
php_admin_value[display_errors] = 0
php_admin_value[log_errors] = 1
php_admin_value[output_buffering] = 0
php_admin_value[fastcgi.logging] = 1
"""

SCRIPTS = {
    "hello.php": "<?php echo 'hello from php';",
    "echo.php": (
        "<?php header('Content-Type: text/plain');"
        "echo file_get_contents('php://input'), '|', $_SERVER['CONTENT_LENGTH'] ?? '-', '|',"
        " $_SERVER['CONTENT_TYPE'] ?? '-', '|', $_POST['a'] ?? '-';"
    ),
    "env.php": (
        "<?php header('Content-Type: application/json');"
        "$s = $_SERVER; $s['getenv_proxy'] = getenv('HTTP_PROXY'); echo json_encode($s);"
    ),
    "status.php": "<?php http_response_code(404); header('X-Test: one'); setcookie('a', 'b'); echo 'not here';",
    "redirect.php": "<?php header('Location: https://rattle-web.example.com/new');",
    "local.php": "<?php header('Location: /elsewhere');",
    "big.php": "<?php echo str_repeat('x', 1048576);",
    "huge.php": "<?php for ($i = 0; $i < 18; $i++) { echo str_repeat('y', 1048576); }",
    "bighead.php": "<?php header('X-Big: ' . str_repeat('a', 20000)); echo 'b';",
    "stderr.php": "<?php trigger_error('probe-stderr-marker', E_USER_WARNING); echo 'ok';",
    "die.php": "<?php echo 'partial'; exit(3);",
    "fatal.php": "<?php no_such_function();",
    "slow.php": "<?php sleep(10); echo 'late';",
    "post.php": "<?php echo count($_POST), ':', strlen(file_get_contents('php://input'));",
    "sha.php": "<?php echo hash('sha256', file_get_contents('php://input')), ':', $_SERVER['CONTENT_LENGTH'] ?? '-';",
    "fields.php": (
        "<?php foreach (['Connection: close', 'Keep-Alive: timeout=5', 'Proxy-Connection: keep-alive',"
        " 'Transfer-Encoding: chunked', 'TE: trailers', 'Trailer: X-T', 'Upgrade: h2c',"
        " 'Date: Mon, 01 Jan 2001 00:00:00 GMT', 'Server: php', 'Strict-Transport-Security: max-age=1',"
        " 'X-Accel-Redirect: /x', 'X-Accel-Buffering: no', 'X-Keep: yes', 'Content-Length: 2'] as $h)"
        " { header($h); } setcookie('a', '1'); setcookie('b', '2'); setcookie('c', '3'); echo 'ok';"
    ),
    "reason.php": "<?php header('HTTP/1.1 299 Custom Thing'); echo 'r';",
    "clen_short.php": "<?php header('Content-Length: 10'); echo 'hello';",
    "clen_long.php": "<?php header('Content-Length: 3'); echo 'hello';",
    "clen_nc.php": "<?php http_response_code(204); header('Content-Length: 99');",
    "clen_204.php": "<?php http_response_code(304); header('Content-Length: 99');",
    "kill_early.php": "<?php posix_kill(getmypid(), 9);",
    "kill_late.php": "<?php echo 'partial'; flush(); usleep(200000); posix_kill(getmypid(), 9);",
    "drip.php": "<?php for ($i = 0; $i < 300; $i++) { echo $i, ','; flush(); }",
    "clen2.php": "<?php header('Content-Length: 5, 5'); echo 'hello';",
}

# PHP-PLAN.md D20: never passed from PHP to the client.
NOT_PASSED = {"status", "connection", "keep-alive", "proxy-connection", "transfer-encoding", "te", "trailer",
              "upgrade", "date", "server", "strict-transport-security"}

checks = {"pass": 0, "fail": 0}


def check(name, ok, detail=""):
    if ok:
        checks["pass"] += 1
        print(f"PASS {name}")
    else:
        checks["fail"] += 1
        print(f"FAIL {name} {detail}".rstrip())


def nv_len(n):
    return bytes([n]) if n < 128 else (n | 0x80000000).to_bytes(4, "big")


def nv(k, v):
    k = k.encode() if isinstance(k, str) else k
    v = v.encode() if isinstance(v, str) else v
    return nv_len(len(k)) + nv_len(len(v)) + k + v


def nv_decode(b):
    out, i = [], 0
    def length():
        nonlocal i
        if b[i] < 128:
            i += 1
            return b[i - 1]
        n = int.from_bytes(b[i:i + 4], "big") & 0x7FFFFFFF
        i += 4
        return n
    while i < len(b):
        kl = length()
        vl = length()
        out.append((b[i:i + kl], b[i + kl:i + kl + vl]))
        i += kl + vl
    return out


def job(script, method="GET", query="", body=b"", ctype="", headers=(), https=True, uri=None, path_info="",
        whole=False):
    d = [method, f"{ROOT}/{script}", f"/{script}", path_info, query,
         uri or (f"/{script}" + (f"?{query}" if query else "")), ROOT, "rattle-web.example.com", "443",
         "HTTP/1.1", "127.0.0.1", "50000", ctype, str(len(body)) if body else "",
         "https" if https else "http", "127.0.0.2", f"/{script}", "200"]
    b = nv("socket", SOCK) + nv("mode", "request") + b"".join(nv("d", x) for x in d)
    if https:
        b += nv("https", "1")
    if whole:
        b += nv("whole", "1")
    for k, v in headers:
        b += nv("H:" + k, v)
    return b + nv("body", body)


def h1job(req, script, info="", cap=2 ** 63 - 1, host="rattle-web.example.com", port=443, step=0):
    def addr(a, prt):
        return b"\x02\x00" + prt.to_bytes(2, "big") + bytes(int(x) for x in a.split(".")) + bytes(8)
    b = nv("socket", SOCK) + nv("mode", "h1") + nv("N", "") + nv("N", "rattle-web.example.com") + nv("req", req)
    b += nv("root", ROOT) + nv("info", info) + nv("host", host) + nv("port", str(port)) + nv("cap", str(cap))
    b += nv("step", str(step)) + nv("peer", addr("192.0.2.7", 50123)) + nv("local", addr("198.51.100.9", 8443))
    return b + b"".join(nv("script", x) for x in script.split("/"))


class Wire(io.BytesIO):
    """The reply bytes, as the socket http.client reads."""
    def makefile(self, *a, **k):
        return self

    def close(self):
        pass


def read_reply(wire, method="GET"):
    w = Wire(wire)
    r = http.client.HTTPResponse(w, method=method)
    r.begin()
    body = r.read()
    return r, body, len(wire) - w.tell()


class Fpm:
    def __init__(self, probe, image):
        self.dir = tempfile.mkdtemp(prefix="fcgi-fpm-")
        www = os.path.join(self.dir, "www")
        os.mkdir(www)
        for name, text in SCRIPTS.items():
            with open(os.path.join(www, name), "w") as f:
                f.write(text)
        os.mkdir(os.path.join(www, "a b"))
        shutil.copy(os.path.join(www, "env.php"), os.path.join(www, "a b", "env.php"))
        with open(os.path.join(self.dir, "zz-test.conf"), "w") as f:
            f.write(POOL)
        shutil.copy(probe, os.path.join(self.dir, "probe"))
        os.chmod(os.path.join(self.dir, "probe"), 0o755)
        self.name = f"fcgi-fpm-{os.getpid()}"
        subprocess.run(["docker", "run", "-d", "--rm", "--name", self.name, "--network", "none",
                        "-v", f"{www}:{ROOT}:ro",
                        "-v", f"{self.dir}/zz-test.conf:/usr/local/etc/php-fpm.d/zz-test.conf:ro",
                        "-v", f"{self.dir}/probe:/probe:ro",
                        "--tmpfs", "/run/fpm:mode=1777",
                        image], check=True, stdout=subprocess.DEVNULL)
        for _ in range(100):
            r = subprocess.run(["docker", "exec", self.name, "test", "-S", SOCK])
            if r.returncode == 0:
                return
            time.sleep(0.1)
        raise RuntimeError("PHP-FPM did not open its socket")

    def run(self, blob, timeout=60):
        r = subprocess.run(["docker", "exec", "-i", self.name, "/probe"], input=blob,
                           capture_output=True, timeout=timeout)
        res = {}
        fields = []
        passed = []
        for k, v in nv_decode(r.stdout):
            k = k.decode()
            if k.startswith("F:"):
                fields.append((k[2:], v.decode("latin-1")))
            elif k.startswith("P:"):
                passed.append((k[2:], v.decode("latin-1")))
            else:
                res[k] = v
        res["fields"] = fields
        res["passed"] = passed
        res["code"] = r.returncode
        return res

    def close(self):
        subprocess.run(["docker", "rm", "-f", self.name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        shutil.rmtree(self.dir, ignore_errors=True)


def s(res, k):
    return res.get(k, b"").decode("latin-1")


def field(res, name):
    for k, v in res["fields"]:
        if k.lower() == name.lower():
            return v
    return None


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    probe = sys.argv[1]
    image = sys.argv[2] if len(sys.argv) > 2 else "php:8.4-fpm@sha256:cac1a98c3857bd820ae1d73d09a12e959dfa33fb4c6c1333cf8b2229a52ee25f"
    fpm = Fpm(probe, image)
    try:
        cases(fpm)
    finally:
        fpm.close()
    print(f"{checks['pass']} passed, {checks['fail']} failed")
    return 1 if checks["fail"] else 0


HEAD = "Host: rattle-web.example.com\r\n"


def h1_cases(fpm):
    def run(line, script, extra="", body=b"", method="GET", **kw):
        r = fpm.run(h1job((line + "\r\n" + HEAD + extra + "\r\n").encode() + body, script, **kw))
        if "wire" not in r:
            return None, b"", r
        rep, got, left = read_reply(r["wire"], method)
        return rep, got, left

    # The CGI values from a raw request (D11, O1).
    rep, got, left = run("GET /a%20b/env.php/x%2Fy?q=1&r=%41?s HTTP/1.1", "a b/env.php", info="/x/y",
                         extra="X-One: 1\r\nCookie: a=1\r\nCookie: b=2\r\n")
    env = json.loads(got or b"{}")
    want = {"REQUEST_METHOD": "GET", "SCRIPT_FILENAME": f"{ROOT}/a b/env.php", "SCRIPT_NAME": "/a b/env.php",
            "DOCUMENT_URI": "/a b/env.php", "PATH_INFO": "/x/y", "QUERY_STRING": "q=1&r=%41?s",
            "REQUEST_URI": "/a%20b/env.php/x%2Fy?q=1&r=%41?s", "DOCUMENT_ROOT": ROOT,
            "SERVER_NAME": "rattle-web.example.com", "SERVER_PORT": "443", "SERVER_PROTOCOL": "HTTP/1.1",
            "REMOTE_ADDR": "192.0.2.7", "REMOTE_PORT": "50123", "SERVER_ADDR": "198.51.100.9", "HTTPS": "on",
            "REQUEST_SCHEME": "https", "REDIRECT_STATUS": "200", "HTTP_HOST": "rattle-web.example.com",
            "HTTP_X_ONE": "1", "HTTP_COOKIE": "a=1; b=2"}
    for k, v in want.items():
        check(f"h1 env: {k}", env.get(k) == v, env.get(k))
    check("h1 env: no CONTENT_TYPE, CONTENT_LENGTH", not {"CONTENT_TYPE", "CONTENT_LENGTH"} & set(env))
    check("h1 reply: chunked, ended, nothing after", rep.getheader("Transfer-Encoding") == "chunked" and left == 0)
    check("h1 reply: Date and HSTS once", len(rep.headers.get_all("Date")) == 1
          and rep.headers.get_all("Strict-Transport-Security") == ["max-age=86400"], rep.getheaders())
    check("h1 reply: kept open", rep.getheader("Connection") is None, rep.getheaders())
    r = fpm.run(h1job(b"GET https://rattle-web.example.com?z=1 HTTP/1.1\r\nHost: evil.example\r\n\r\n", "env.php"))
    env = json.loads(read_reply(r["wire"])[1])
    check("h1 absolute form: checked authority as HTTP_HOST, '/' added (O1)",
          (env.get("HTTP_HOST"), env.get("REQUEST_URI"), env.get("QUERY_STRING"))
          == ("rattle-web.example.com", "/?z=1", "z=1"), (env.get("HTTP_HOST"), env.get("REQUEST_URI")))

    # What may not go to PHP.
    for line in ("TRACE /env.php HTTP/1.1", "CONNECT rattle-web.example.com:443 HTTP/1.1", "OPTIONS * HTTP/1.1"):
        check(f"h1 refused: {line.split()[0]}", run(line, "env.php")[2].get("http") == b"refused")
    r = fpm.run(h1job(b"GET /env.php HTTP/1.1\r\nHost: evil.example\r\n\r\n", "env.php"))
    check("h1 refused: a host the connection does not serve (D12)", r.get("http") == b"refused", r)
    for m in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS", "PROPFIND"):
        rep, got, _ = run(f"{m} /env.php HTTP/1.1", "env.php", method=m)
        check(f"h1 method {m} reaches PHP", rep is not None and json.loads(got).get("REQUEST_METHOD") == m)

    # Lengths (D13, D14, D31, O5).
    data = bytes((i * 5 + 1) % 256 for i in range(20000))
    n = f"Content-Length: {len(data)}\r\nContent-Type: a/b\r\n"
    rep, got, _ = run("POST /sha.php HTTP/1.1", "sha.php", extra=n, body=data)
    check("h1 body of 20000 bytes whole", got.decode() == hashlib.sha256(data).hexdigest() + ":20000", got)
    check("h1 body at the cap", run("POST /sha.php HTTP/1.1", "sha.php", extra=n, body=data, cap=20000)[0].status == 200)
    check("h1 body over the cap: 413", run("POST /sha.php HTTP/1.1", "sha.php", extra=n, body=data, cap=19999)[0].status == 413)
    big = "Content-Length: 99999999999999999999\r\n"
    check("h1 length past 2^63: 413", run("POST /sha.php HTTP/1.1", "sha.php", extra=big)[0].status == 413)
    # Chunked (D14, O5): at most 16384 bytes as sent, sizes and CRLFs included, go to PHP decoded.
    te = "Transfer-Encoding: chunked\r\n"

    def chunked(n, size=8192):
        b = bytes((i * 3 + 7) % 256 for i in range(n))
        return b, b"".join(b"%x\r\n%s\r\n" % (len(b[i:i + size]), b[i:i + size]) for i in range(0, n, size)) + b"0\r\n\r\n"

    def post(wire, **kw):
        # What the reader holds: it stops at 16384 bytes of a chunked body.
        return run("POST /sha.php HTTP/1.1", "sha.php", extra=te, body=wire[:16384], **kw)

    def whole(name, n, size, sent, **kw):
        b, wire = chunked(n, size)
        rep, got, _ = post(wire, **kw)
        check(f"h1 chunked, {name}", len(wire) == sent and rep.status == 200
              and got.decode() == hashlib.sha256(b).hexdigest() + f":{n}", (len(wire), rep.status, got))

    whole("3 bytes", 3, 8192, 13)
    whole("empty: CONTENT_LENGTH 0", 0, 8192, 5)
    whole("16384 bytes as sent", 16371, 16371, 16384)
    b, wire = chunked(16372, 16372)
    rep, _, _ = post(wire)
    check("h1 chunked, 16385 bytes as sent: 411", len(wire) == 16385 and rep.status == 411
          and rep.reason == "Length Required", (len(wire), rep.status))
    check("h1 chunked, 16384 bytes decoded (more as sent): 411", post(chunked(16384, 16384)[1])[0].status == 411)
    whole("decoded length at body_max", 1000, 100, 1065, cap=1000)
    check("h1 chunked, decoded length over body_max: 413", post(chunked(1001, 100)[1], cap=1000)[0].status == 413)
    check("h1 chunked, malformed: 400", post(b"zz\r\n")[0].status == 400)
    check("h1 bad Content-Length: 400",
          run("POST /sha.php HTTP/1.1", "sha.php", extra="Content-Length: 1, 2\r\n")[0].status == 400)

    # Reply framing (D22, D32), large replies included.
    rep, got, left = run("GET /big.php HTTP/1.1", "big.php")
    check("h1 1 MiB reply, chunked, exact", got == b"x" * 1048576 and left == 0, len(got))
    t = time.time()
    rep, got, left = run("GET /huge.php HTTP/1.1", "huge.php")
    check("h1 18 MiB reply, chunked, exact", got == b"y" * (18 * 1048576) and left == 0, len(got))
    print(f"     18 MiB in {time.time() - t:.1f} s")
    rep, got, left = run("GET /big.php HTTP/1.0", "big.php")
    check("h1 HTTP/1.0: to the close, no framing field", got == b"x" * 1048576
          and rep.getheader("Transfer-Encoding") is None and rep.getheader("Content-Length") is None
          and rep.getheader("Connection") == "close", rep.getheaders())
    rep, got, left = run("HEAD /big.php HTTP/1.1", "big.php", method="HEAD")
    check("h1 HEAD: the head only", got == b"" and left == 0 and rep.getheader("Transfer-Encoding") is None, left)
    rep, got, left = run("GET /fields.php HTTP/1.1", "fields.php")
    check("h1 PHP's Content-Length kept, not chunked", (rep.getheader("Content-Length"), got, left) == ("2", b"ok", 0)
          and rep.getheader("Transfer-Encoding") is None, rep.getheaders())
    check("h1 one Date, not PHP's", len(rep.headers.get_all("Date")) == 1 and "2001" not in rep.getheader("Date"))
    check("h1 three Set-Cookie", len(rep.headers.get_all("Set-Cookie")) == 3, rep.getheaders())
    for name, script, want in (("PHP's 404", "status.php", (404, "Not Found")), ("PHP's phrase", "reason.php", (299, "Custom Thing")),
                               ("302", "redirect.php", (302, "Found")), ("two lengths", "clen2.php", (502, "Bad Gateway")),
                               ("head over 16384", "bighead.php", (502, "Bad Gateway"))):
        rep, _, left = run(f"GET /{script} HTTP/1.1", script)
        check(f"h1 status: {name}", (rep.status, rep.reason) == want and left == 0, (rep.status, rep.reason, left))
    many = "".join(f"a{i}: {i}\r\n" for i in range(700))

    # The reply engine (D24, D32): a reply that failed is a 502 before its head, and never looks whole after it.
    def wire(script, line="GET / HTTP/1.1", **kw):
        return fpm.run(h1job((line + "\r\n" + HEAD + "\r\n").encode(), script, **kw)).get("wire", b"")

    drip = "".join(f"{i}," for i in range(300)).encode()
    check("h1 300 small records, exact", run("GET / HTTP/1.1", "drip.php")[1] == drip)
    for n in (1, 7):
        check(f"h1 read {n} bytes at a time, exact", run("GET / HTTP/1.1", "drip.php", step=n)[1] == drip
              and run("GET / HTTP/1.1", "bighead.php", step=n)[0].status == 502)
    check("h1 worker killed before the head: 502", b" 502 " in wire("kill_early.php")[:20])
    w = wire("kill_late.php")
    check("h1 worker killed after the head: no last chunk", b" 200 " in w[:20] and w.endswith(b"\r\n0007\r\npartial\r\n"), w[-60:])
    w = wire("clen_short.php")
    check("h1 fewer bytes than Content-Length: cut short", b"\r\nContent-Length: 10\r\n" in w and w.endswith(b"\r\n\r\nhello"), w[-60:])
    w = wire("clen_long.php")
    check("h1 more bytes than Content-Length: cut, none sent past it", b"\r\nContent-Length: 3\r\n" in w and w.endswith(b"\r\n\r\n"), w[-60:])
    w = wire("clen_204.php")
    check("h1 304: head only", b" 304 " in w[:20] and w.endswith(b"\r\n\r\n"), w[-60:])
    w = wire("clen_nc.php")
    check("h1 204: no Content-Length (O6)", b" 204 " in w[:20] and b"ontent-length" not in w.replace(b"L", b"l") and w.endswith(b"\r\n\r\n"), w[-60:])
    rep, got, _ = run("GET /env.php HTTP/1.1", "env.php", extra=many)
    env = json.loads(got or b"{}")
    check("h1 700 fields all passed", all(env.get(f"HTTP_A{i}") == str(i) for i in range(700)))


def cases(fpm):
    h1_cases(fpm)
    # Hello world: a document, 200, ended by END_REQUEST, nothing after it.
    r = fpm.run(job("hello.php"))
    check("hello: END_REQUEST", s(r, "result") == "end", r)
    check("hello: protocolStatus REQUEST_COMPLETE", s(r, "proto") == "0", s(r, "proto"))
    check("hello: header block split", s(r, "split") == "1", s(r, "split"))
    check("hello: kind 1, status 200", (s(r, "kind"), s(r, "status")) == ("1", "200"), (s(r, "kind"), s(r, "status")))
    check("hello: body", s(r, "body") == "hello from php", s(r, "body"))
    check("hello: Content-type from PHP", (field(r, "Content-type") or "").startswith("text/html"), r["fields"])
    check("hello: application closed after END_REQUEST (F-010)", s(r, "trailing") == "0", s(r, "trailing"))

    # POST body echo: STDIN reaches PHP whole, CONTENT_LENGTH and CONTENT_TYPE set (C-001, C-002).
    body = b"a=1&b=%C3%A9"
    r = fpm.run(job("echo.php", "POST", body=body, ctype="application/x-www-form-urlencoded"))
    check("post: body echo", s(r, "body") == "a=1&b=%C3%A9|12|application/x-www-form-urlencoded|1", s(r, "body"))
    r = fpm.run(job("echo.php"))
    check("get: no CONTENT_LENGTH or CONTENT_TYPE without a body", s(r, "body") == "|-|-|-", s(r, "body"))

    # A body spanning many STDIN records (D5: 65528-byte chunks).
    big_body = bytes(range(256)) * 1000
    r = fpm.run(job("echo.php", "PUT", body=big_body, ctype="application/octet-stream"))
    check("put 256000 bytes: echoed whole", r.get("body", b"")[:len(big_body)] == big_body, len(r.get("body", b"")))

    # The streamed request (PHP-PLAN.md D15) around the STDIN record size, and the whole one.
    for n in (0, 1, 16383, 16384, 16385, 1048576):
        data = bytes((i * 7 + 3) % 256 for i in range(n))
        r = fpm.run(job("sha.php", "POST" if n else "GET", body=data, ctype="application/octet-stream" if n else ""))
        want = hashlib.sha256(data).hexdigest() + ":" + (str(n) if n else "-")
        check(f"streamed body of {n} bytes reaches PHP whole", s(r, "body") == want, (s(r, "result"), s(r, "body")))
    r = fpm.run(job("echo.php", "PUT", body=big_body, ctype="application/octet-stream", whole=True))
    check("whole request (request()): 256000 bytes echoed", r.get("body", b"")[:len(big_body)] == big_body,
          len(r.get("body", b"")))

    # The params PHP sees (C-003 to C-017, D8, httpoxy).
    hdrs = [("User-Agent", "probe/1"), ("Proxy", "http://evil.example:1"), ("X_Spoof", "1"),
            ("X-Forwarded-For", "192.0.2.1"), ("Authorization", "Bearer t"), ("Content-Type", "text/evil"),
            ("pRoXy", "http://evil2.example:1")]
    r = fpm.run(job("env.php", query="a=1&b=2", headers=hdrs, path_info="/extra"))
    try:
        env = json.loads(r.get("body", b"{}"))
    except ValueError:
        env = {}
    check("env: GATEWAY_INTERFACE", env.get("GATEWAY_INTERFACE") == "CGI/1.1", env.get("GATEWAY_INTERFACE"))
    check("env: SERVER_SOFTWARE", env.get("SERVER_SOFTWARE") == "rattle-web", env.get("SERVER_SOFTWARE"))
    check("env: REQUEST_METHOD", env.get("REQUEST_METHOD") == "GET")
    check("env: SCRIPT_FILENAME", env.get("SCRIPT_FILENAME") == f"{ROOT}/env.php")
    check("env: SCRIPT_NAME", env.get("SCRIPT_NAME") == "/env.php")
    check("env: PATH_INFO", env.get("PATH_INFO") == "/extra", env.get("PATH_INFO"))
    check("env: QUERY_STRING", env.get("QUERY_STRING") == "a=1&b=2")
    check("env: REQUEST_URI", env.get("REQUEST_URI") == "/env.php?a=1&b=2")
    check("env: DOCUMENT_ROOT", env.get("DOCUMENT_ROOT") == ROOT)
    check("env: SERVER_NAME, SERVER_PORT, SERVER_PROTOCOL",
          (env.get("SERVER_NAME"), env.get("SERVER_PORT"), env.get("SERVER_PROTOCOL"))
          == ("rattle-web.example.com", "443", "HTTP/1.1"))
    check("env: REMOTE_ADDR, REMOTE_PORT", (env.get("REMOTE_ADDR"), env.get("REMOTE_PORT")) == ("127.0.0.1", "50000"))
    check("env: HTTPS=on", env.get("HTTPS") == "on")
    check("env: REQUEST_SCHEME, SERVER_ADDR, DOCUMENT_URI, REDIRECT_STATUS (PHP-PLAN.md D11)",
          (env.get("REQUEST_SCHEME"), env.get("SERVER_ADDR"), env.get("DOCUMENT_URI"), env.get("REDIRECT_STATUS"))
          == ("https", "127.0.0.2", "/env.php", "200"),
          (env.get("REQUEST_SCHEME"), env.get("SERVER_ADDR"), env.get("DOCUMENT_URI"), env.get("REDIRECT_STATUS")))
    check("env: HTTP_USER_AGENT", env.get("HTTP_USER_AGENT") == "probe/1")
    check("env: HTTP_X_FORWARDED_FOR", env.get("HTTP_X_FORWARDED_FOR") == "192.0.2.1")
    check("env: HTTP_AUTHORIZATION forwarded (D8)", env.get("HTTP_AUTHORIZATION") == "Bearer t")
    check("env: no HTTP_PROXY (httpoxy)", "HTTP_PROXY" not in env and env.get("getenv_proxy") is False,
          (env.get("HTTP_PROXY"), env.get("getenv_proxy")))
    check("env: no HTTP_X_SPOOF from a name with _", "HTTP_X_SPOOF" not in env)
    check("env: no HTTP_CONTENT_TYPE", "HTTP_CONTENT_TYPE" not in env and "CONTENT_TYPE" not in env)
    # D9: duplicate fields arrive merged, cookies joined with "; ".
    r = fpm.run(job("env.php", headers=[("Accept", "a"), ("Cookie", "x=1"), ("accept", "b"), ("Cookie", "y=2")]))
    try:
        env = json.loads(r.get("body", b"{}"))
    except ValueError:
        env = {}
    check("env: duplicate Accept merged", env.get("HTTP_ACCEPT") == "a, b", env.get("HTTP_ACCEPT"))
    check("env: duplicate Cookie merged with ; ", env.get("HTTP_COOKIE") == "x=1; y=2", env.get("HTTP_COOKIE"))
    r = fpm.run(job("env.php", https=False))
    try:
        env = json.loads(r.get("body", b"{}"))
    except ValueError:
        env = {}
    check("env: no HTTPS over plain HTTP", "HTTPS" not in env and env.get("QUERY_STRING") == "", env.get("HTTPS"))

    # Status and other fields (C-020).
    r = fpm.run(job("status.php"))
    check("status: 404 from Status", (s(r, "kind"), s(r, "status")) == ("1", "404"), (s(r, "kind"), s(r, "status")))
    check("status: X-Test passed on", field(r, "X-Test") == "one", r["fields"])
    check("status: Set-Cookie passed on", (field(r, "Set-Cookie") or "").startswith("a=b"), r["fields"])
    check("status: body", s(r, "body") == "not here")

    check("status: sent 404 with PHP's reason (D19)", (s(r, "sent"), s(r, "phrase")) == ("404", "Not Found"),
          (s(r, "sent"), s(r, "phrase")))
    check("status: Status not passed on (D20)", all(k.lower() != "status" for k, _ in r["passed"]), r["passed"])
    r = fpm.run(job("reason.php"))
    check("reason: 299 with PHP's own reason phrase", (s(r, "sent"), s(r, "phrase")) == ("299", "Custom Thing"),
          (s(r, "sent"), s(r, "phrase"), r["fields"]))

    # D20: hop-by-hop, the server's own and X-Accel-* fields dropped; the rest kept in order.
    r = fpm.run(job("fields.php"))
    got = {k.lower() for k, _ in r["fields"]}
    check("fields: PHP sent D20's fields", {"transfer-encoding", "x-accel-redirect", "strict-transport-security",
          "connection", "server"} <= got, sorted(got))
    names = [k.lower() for k, _ in r["passed"]]
    check("fields: none of D20's set passed", not (set(names) & NOT_PASSED) and not any(n.startswith("x-accel-") for n in names),
          names)
    check("fields: X-Keep and Content-Length passed", "x-keep" in names and "content-length" in names, names)
    check("fields: three Set-Cookie passed apart", [v.split(";")[0] for k, v in r["passed"] if k.lower() == "set-cookie"]
          == ["a=1", "b=2", "c=3"], r["passed"])
    check("fields: passed = PHP's minus D20's set, in order", r["passed"] == [(k, v) for k, v in r["fields"]
          if k.lower() not in NOT_PASSED and not k.lower().startswith("x-accel-")], (r["passed"], r["fields"]))
    check("content-length: one digit value read (D32)", (s(r, "clen"), s(r, "clen_n")) == ("1", "2"),
          (s(r, "clen"), s(r, "clen_n")))
    r = fpm.run(job("clen2.php"))
    check("content-length: '5, 5' refused (D32)", s(r, "clen") == "2", (s(r, "clen"), r["fields"]))
    r = fpm.run(job("hello.php"))
    check("content-length: none from PHP", s(r, "clen") == "0" and s(r, "sent") == "200", (s(r, "clen"), s(r, "sent")))

    # Location (C-021, C-022): PHP adds "Status: 302 Found" itself.
    r = fpm.run(job("redirect.php"))
    check("redirect: 302 with Location", s(r, "status") == "302"
          and field(r, "Location") == "https://rattle-web.example.com/new", (s(r, "kind"), s(r, "status"), r["fields"]))
    r = fpm.run(job("local.php"))
    check("local Location: 302 from PHP's Status", s(r, "status") == "302" and field(r, "Location") == "/elsewhere",
          (s(r, "kind"), s(r, "status"), r["fields"]))

    # A big reply: 1 MiB over many STDOUT records.
    r = fpm.run(job("big.php"))
    check("big: 1 MiB body", r.get("body") == b"x" * 1048576, len(r.get("body", b"")))

    # Over 16 MiB: no STDOUT limit (D6), the whole reply arrives and END_REQUEST ends it.
    r = fpm.run(job("huge.php"), timeout=120)
    check("huge: a reply over 16 MiB is read to END_REQUEST", s(r, "result") == "end"
          and int(s(r, "stdout_len") or 0) > 16777216, (s(r, "result"), s(r, "reason"), s(r, "stdout_len")))

    # A header block over 16384 bytes: no split (C-025).
    r = fpm.run(job("bighead.php"))
    check("bighead: header block refused", s(r, "result") == "end" and s(r, "split") == "2", (s(r, "result"), s(r, "split")))

    # STDERR: a logged warning arrives on FCGI_STDERR, the page still on STDOUT.
    r = fpm.run(job("stderr.php"))
    check("stderr: marker on STDERR", "probe-stderr-marker" in s(r, "stderr"), s(r, "stderr"))
    check("stderr: page on STDOUT", s(r, "body") == "ok", s(r, "body"))

    # A script that exits early: END_REQUEST still ends the request.
    r = fpm.run(job("die.php"))
    check("die: END_REQUEST after exit()", s(r, "result") == "end" and s(r, "body") == "partial", (s(r, "result"), s(r, "body")))
    r = fpm.run(job("fatal.php"))
    check("fatal: 500 from PHP", s(r, "result") == "end" and s(r, "status") == "500", (s(r, "result"), s(r, "status")))
    check("fatal: error on STDERR", "no_such_function" in s(r, "stderr"), s(r, "stderr"))

    # FPM's own limits: a missing script, request_terminate_timeout, post_max_size.
    r = fpm.run(job("missing.php"))
    check("missing: 404 from FPM", s(r, "status") == "404" and s(r, "body").startswith("File not found"),
          (s(r, "status"), s(r, "body")))
    check("missing: Primary script unknown on STDERR", "Primary script unknown" in s(r, "stderr"), s(r, "stderr"))
    r = fpm.run(job("slow.php"))
    check("slow: request_terminate_timeout ends the connection without END_REQUEST", s(r, "result") in ("eof", "io"),
          s(r, "result"))
    r = fpm.run(job("post.php", "POST", body=b"a=" + b"z" * 2000000, ctype="application/x-www-form-urlencoded"))
    check("post_max_size: END_REQUEST, $_POST empty", s(r, "result") == "end" and s(r, "body").startswith("0:"),
          (s(r, "result"), s(r, "body")))
    check("post_max_size: warning on STDERR", "POST Content-Length" in s(r, "stderr"), s(r, "stderr"))

    # FCGI_GET_VALUES (F-011 to F-013).
    r = fpm.run(nv("socket", SOCK) + nv("mode", "values"))
    vals = {k.decode(): v.decode() for k, v in nv_decode(b"".join(nv(k, v) for k, v in r.items() if isinstance(v, bytes)))}
    got = {k[2:]: v for k, v in vals.items() if k.startswith("V:")}
    check("values: GET_VALUES_RESULT", vals.get("vkind") == "1", vals.get("vkind"))
    check("values: FCGI_MPXS_CONNS is 0", got.get("FCGI_MPXS_CONNS") == "0", got)
    # PHP-FPM answers only FCGI_MPXS_CONNS; the other two are left out, which §4.1 allows.
    check("values: only known variables, with digit values", all(k in ("FCGI_MAX_CONNS", "FCGI_MAX_REQS", "FCGI_MPXS_CONNS")
          and v.isdigit() for k, v in got.items()), got)


if __name__ == "__main__":
    sys.exit(main())
