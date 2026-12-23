"""The sites, their `allow` and `deny` lines and the cases that tests/tlsweb_access.py and tests/h2_access.py share (ACCESS-PLAN.md).
A stand-in for PHP-FPM says which script it was asked to run and for whom, and counts: a refused request must never reach it."""
import os, shutil, socket, struct, subprocess, threading

# The clients: an office is 127.10.0.0/16, one pest is 127.66.6.6.
OFFICE, OTHER, PEST = "127.10.3.4", "127.0.0.2", "127.66.6.6"

# The order says nothing (key-order), so shuffled() must answer the same.
LINES = """allow /wp-admin/* 127.10.0.0/16
allow /wp-login.php 127.10.0.0/16
allow /wp-admin/admin-ajax.php all
deny /xmlrpc.php
deny /administrator/logs/*
deny /* 127.66.6.6 203.0.113.9
deny /private/index.html
deny /caf%C3%A9
deny /a%20b.txt
deny /one.txt
allow /deep/* 127.10.0.0/16
allow /deep/open/* all
deny /deep/open/shut/*
deny /deep/open/file.txt 127.0.0.2
allow /r0.txt 0.0.0.0/0
allow /r8.txt 127.0.0.0/8
allow /r8no.txt 126.0.0.0/8
allow /r24.txt 127.20.30.0/24
allow /r31.txt 127.20.30.6/31
allow /r32.txt 127.20.30.7/32
allow /r1.txt 128.0.0.0/1
allow /two.txt 127.20.30.7 127.10.0.0/16
redirect /old/* 301 /new/*
deny /old/x"""

HEAD = "root /srv/site\nphp /run/fpm.sock\nindex index.php index.html\nfront / /index.php\n"
TAIL = """
host closed.example.com
root /srv/site
php /run/fpm.sock
front / /index.php
deny /index.php

host files.example.com
root /srv/files
deny /shut/*
allow /mine.txt 127.10.0.0/16

host open.example.com
root /srv/files
"""

FILES = {"site/hello.txt": b"hello\n", "site/index.php": b"<?php", "site/xmlrpc.php": b"<?php", "site/wp-login.php": b"<?php", "site/wp-admin/index.php": b"<?php",
         "site/wp-admin/admin-ajax.php": b"<?php", "site/wp-admin/style.css": b"css{}\n", "site/wp-admins/x.txt": b"admins\n", "site/administrator/logs/e.txt": b"SECRET log\n",
         "site/private/index.html": b"SECRET index\n", "site/private/other.txt": b"other\n", "site/caf\u00e9": b"SECRET cafe\n", "site/a b.txt": b"SECRET space\n",
         "site/one.txt": b"SECRET one\n", "site/one.txt.bak": b"bak\n", "site/deep/f.txt": b"SECRET deep\n", "site/deep/open/file.txt": b"open\n", "site/deep/open/shut/f.txt": b"SECRET shut\n",
         "files/index.html": b"files\n", "files/shut/f.txt": b"SECRET files\n", "files/mine.txt": b"mine\n", "files/big.bin": b"x" * 300000}
for n in ("r0", "r8", "r8no", "r24", "r31", "r32", "r1", "two"): FILES["site/%s.txt" % n] = n.encode() + b"\n"

D, CLOSED, F, OPEN = "localhost", "closed.example.com", "files.example.com", "open.example.com"

# (client, host, address, status, what the text has); 403 has one text.
def php(script): return b"ran " + script.encode() + b" for "
CASES = [
    # what sites need
    (OTHER, D, "/hello.txt", 200, b"hello"), (OTHER, D, "/", 200, php("/index.php")), (OTHER, D, "/any/page", 200, php("/index.php")),
    (OTHER, D, "/wp-admin/", 403, None), (OTHER, D, "/wp-admin", 403, None), (OTHER, D, "/wp-admin/style.css", 403, None), (OTHER, D, "/wp-admin/nothing", 403, None),
    (OFFICE, D, "/wp-admin/", 200, php("/wp-admin/index.php")), (OFFICE, D, "/wp-admin/style.css", 200, b"css"),
    (OTHER, D, "/wp-admins/x.txt", 200, b"admins"), (OTHER, D, "/wp-login.php", 403, None), (OFFICE, D, "/wp-login.php", 200, php("/wp-login.php")),
    (OTHER, D, "/wp-admin/admin-ajax.php?action=x", 200, php("/wp-admin/admin-ajax.php")), (OTHER, D, "/administrator/logs/e.txt", 403, None), (OFFICE, D, "/administrator/logs/", 403, None),
    # a block holds everywhere, whatever a key lets in
    (PEST, D, "/hello.txt", 403, None), (PEST, D, "/", 403, None), (PEST, D, "/wp-admin/admin-ajax.php", 403, None), (PEST, D, "/deep/open/file.txt", 403, None), (PEST, D, "/nothing/here", 403, None),
    ("127.66.6.5", D, "/hello.txt", 200, b"hello"), ("127.66.6.7", D, "/hello.txt", 200, b"hello"), (PEST, OPEN, "/mine.txt", 200, b"mine"),
    # the longest path decides
    (OTHER, D, "/deep/f.txt", 403, None), (OFFICE, D, "/deep/f.txt", 200, b"SECRET deep"), (OFFICE, D, "/deep/open/file.txt", 200, b"open"), (OTHER, D, "/deep/open/file.txt", 403, None),
    ("127.0.0.3", D, "/deep/open/file.txt", 200, b"open"), (OFFICE, D, "/deep/open/shut/f.txt", 403, None), (OFFICE, D, "/deep/open/shut", 403, None),
    # the ways around
    (OFFICE, D, "/xmlrpc.php", 403, None), (OTHER, D, "/xmlrpc.php/x", 403, None), (OTHER, D, "/xmlrpc.php/", 403, None), (OTHER, D, "/%78mlrpc.php", 403, None), (OTHER, D, "/xmlrpc%2Ephp", 403, None),
    (OTHER, D, "/xmlrpc.php?a=/hello.txt", 403, None), (OTHER, D, "/%77p-admin/style.css", 403, None), (OTHER, D, "/wp-login.php/admin-ajax.php", 403, None),
    (OTHER, D, "/private/", 403, None), (OTHER, D, "/private/index.html", 403, None), (OTHER, D, "/private/other.txt", 200, b"other"),
    (OTHER, D, "/caf%C3%A9", 403, None), (OTHER, D, "/a%20b.txt", 403, None), (OTHER, D, "/one.txt", 403, None), (OTHER, D, "/one.txt/", 403, None), (OTHER, D, "/one.txt.bak", 200, b"bak"),
    # the front script, which every address that names nothing runs
    (OTHER, CLOSED, "/any/page", 403, None), (OTHER, CLOSED, "/index.php/x", 403, None), (OTHER, CLOSED, "/hello.txt", 200, b"hello"),
    # a site without PHP
    (OTHER, F, "/", 200, b"files"), (OTHER, F, "/shut/f.txt", 403, None), (OTHER, F, "/shut", 403, None), (OTHER, F, "/mine.txt", 403, None), (OFFICE, F, "/mine.txt", 200, b"mine"),
    (OTHER, OPEN, "/shut/f.txt", 200, b"SECRET files"), (OTHER, F, "/none.txt", 404, None),
    # a redirect goes out before the rules are asked, but for the pest nothing else does
    (OTHER, D, "/old/x", 301, None), (PEST, D, "/old/x", 301, None), (PEST, D, "/new/x", 403, None),
    # ranges and their edges
    (OTHER, D, "/r0.txt", 200, b"r0"), (OTHER, D, "/r8.txt", 200, b"r8"), ("127.255.255.254", D, "/r8.txt", 200, b"r8"), (OTHER, D, "/r8no.txt", 403, None), (OTHER, D, "/r1.txt", 403, None),
    ("127.20.30.0", D, "/r24.txt", 200, b"r24"), ("127.20.30.255", D, "/r24.txt", 200, b"r24"), ("127.20.29.255", D, "/r24.txt", 403, None), ("127.20.31.0", D, "/r24.txt", 403, None),
    ("127.20.30.5", D, "/r31.txt", 403, None), ("127.20.30.6", D, "/r31.txt", 200, b"r31"), ("127.20.30.7", D, "/r31.txt", 200, b"r31"), ("127.20.30.8", D, "/r31.txt", 403, None),
    ("127.20.30.6", D, "/r32.txt", 403, None), ("127.20.30.7", D, "/r32.txt", 200, b"r32"), ("127.20.30.8", D, "/r32.txt", 403, None), ("127.7.30.20", D, "/r32.txt", 403, None),
    ("127.20.30.7", D, "/two.txt", 200, b"two"), (OFFICE, D, "/two.txt", 200, b"two"), (OTHER, D, "/two.txt", 403, None),
]

def conf(text):
    with open("/config/rattle.conf", "wb") as f: f.write(text.encode())

def shuffled():
    a = LINES.split("\n")
    return HEAD + "\n".join(a[1::2][::-1] + a[0::2][::-1]) + "\n" + TAIL

def setup():
    assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"
    for d in ("/srv/site", "/srv/files"): shutil.rmtree(d, ignore_errors=True)
    for n, b in FILES.items():
        p = os.path.join("/srv", n); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f: f.write(b)
    os.makedirs("/config", exist_ok=True); os.makedirs("/run", exist_ok=True)
    conf(HEAD + LINES + "\n" + TAIL)


class Fpm:
    """Answers every FastCGI request with the script's name and the visitor's address; n: connections taken."""
    def __init__(self, path="/run/fpm.sock"):
        if os.path.exists(path): os.remove(path)
        self.n, self.s = 0, socket.socket(socket.AF_UNIX); self.s.bind(path); os.chmod(path, 0o666); self.s.listen(64)
        threading.Thread(target=self.loop, daemon=True).start()

    def out(self, p): return b"Content-Type: text/plain\r\n\r\nran " + p[b"SCRIPT_NAME"] + b" for " + p[b"REMOTE_ADDR"] + b"\n"

    def loop(self):
        while True:
            c, _ = self.s.accept(); self.n += 1
            threading.Thread(target=self.one, args=(c,), daemon=True).start()

    def one(self, c):
        b, ps = b"", b""
        def rec(t, x): return struct.pack(">BBHHBB", 1, t, 1, len(x), 0, 0) + x
        try:
            while True:
                while len(b) < 8 or len(b) < 8 + int.from_bytes(b[4:6], "big") + b[6]:
                    d = c.recv(65536)
                    if not d: return
                    b += d
                t, n, pad = b[1], int.from_bytes(b[4:6], "big"), b[6]; x, b = b[8:8 + n], b[8 + n + pad:]
                if t == 4: ps += x
                if t == 5 and not n: break
            p, i = {}, 0
            def size(i): return (ps[i], i + 1) if ps[i] < 128 else (int.from_bytes(ps[i:i + 4], "big") & 0x7fffffff, i + 4)
            while i < len(ps):
                k, i = size(i); v, i = size(i); p[ps[i:i + k]] = ps[i + k:i + k + v]; i += k + v
            out = self.out(p)
            c.sendall(rec(6, out) + rec(6, b"") + rec(3, bytes(8)))
        except OSError: pass
        finally: c.close()
