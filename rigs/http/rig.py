#!/usr/bin/env python3
"""port80 beside nginx (PORT80-PLAN.md phase 4), and a real Chromium that starts at http://.

  python3 rigs/http/rig.py compare [PORT80]            the same requests to both, on port 80 of a network of their own; every difference must
                                                       be one that DIFFERS explains, and each of those must still be there
  python3 rigs/http/rig.py browser [PORT80 [TLSWEB]]   http://www.example.com/... in Chromium ends on tlsweb's page over https://

Needs Docker; browser also Node, and the driver of rigs/php/browser. No port 80 on the host is used: Chromium is told to look for the name on
two free ports of 127.0.0.1. Containers and networks are removed at the end. Exit 1 if anything fails. Not part of release.sh.
"""
import os, re, socket, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))
NGINX = "nginx:1.29-alpine@sha256:5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de"
CHECK = "rattle-web-check:3237c14"
TOKEN, PRINT = b"T" * 43, b"p" * 43

RATTLE = """server_port 443
http_port 80
acme_webroot /srv/acme
root /srv/www
host www.example.com example.com
root /srv/www
host *.c.example.net
root /srv/www
"""
# The redirect of docs/config.md, and the challenge folder as certbot's documentation has it.
NGINX_CONF = """server {
    listen 80 default_server;
    location ^~ /.well-known/acme-challenge/ { root /srv/acme; default_type application/octet-stream; }
    location / { return 308 https://$host$request_uri; }
}
"""

def r(path, host=b"www.example.com", method=b"GET", extra=b"", version=b"1.1", body=b""):
    h = b"" if host is None else b"Host: " + host + b"\r\n"
    return method + b" " + path + b" HTTP/" + version + b"\r\n" + h + extra + b"\r\n" + body
C = b"/.well-known/acme-challenge/"
CASES = {
    "root": r(b"/"), "path and query": r(b"/a/b.html?x=1&y=%20z"), "empty query": r(b"/a?"), "two slashes": r(b"//evil.example/x"),
    "dots": r(b"/a/../b/./c"), "encoded": r(b"/%0d%0aSet-Cookie:x"), "encoded slash": r(b"/a%2Fb"), "long path": r(b"/" + b"a" * 6000),
    "other name of the site": r(b"/", b"example.com"), "upper case": r(b"/", b"WWW.Example.COM"), "final dot": r(b"/", b"www.example.com."),
    "port in Host": r(b"/", b"www.example.com:8080"), "wildcard": r(b"/x", b"shop.c.example.net"), "localhost": r(b"/", b"localhost"),
    "HEAD": r(b"/a", method=b"HEAD"), "POST": r(b"/a", method=b"POST", extra=b"Content-Length: 3\r\n", body=b"abc"),
    "POST chunked": r(b"/a", method=b"POST", extra=b"Transfer-Encoding: chunked\r\n", body=b"1\r\na\r\n0\r\n\r\n"),
    "OPTIONS": r(b"/a", method=b"OPTIONS"), "DELETE": r(b"/a", method=b"DELETE"), "TRACE": r(b"/a", method=b"TRACE"),
    "absolute target": r(b"http://www.example.com/a?b"), "HTTP/1.0 with Host": r(b"/a", version=b"1.0"),
    "no Host": r(b"/", None), "two Hosts": r(b"/", extra=b"Host: b.example.com\r\n"), "Host with a slash": r(b"/", b"www.example.com/x"),
    "HTTP/2.0 in the line": r(b"/", version=b"2.0"), "no version": b"GARBAGE\r\n\r\n",
    "challenge": r(C + TOKEN), "challenge, HEAD": r(C + TOKEN, method=b"HEAD"), "challenge with a query": r(C + TOKEN + b"?x"),
    "challenge missing": r(C + b"M" * 43), "challenge, POST": r(C + TOKEN, method=b"POST", extra=b"Content-Length: 0\r\n"),
    "challenge, unknown host": r(C + TOKEN, b"new.example.org"),
    "unknown name": r(b"/", b"evil.example"), "IP address": r(b"/", b"192.0.2.1"), "two labels before a wildcard": r(b"/", b"a.b.c.example.net"),
    "a label that is encoded": r(b"/", b"a%2fb.c.example.net"), "brackets in the query": r(b"/?f[a]=1"), "HTTP/1.0 without Host": r(b"/", None, version=b"1.0"),
    "target of https": r(b"https://www.example.com/a"), "OPTIONS *": r(b"*", method=b"OPTIONS"),
    "another file in the folder": r(C + b"note.txt"), "a file that is not a challenge": r(C + b"N" * 43), "line end after the challenge": r(C + b"L" * 43),
    "challenge, encoded name": r(C + b"%54" + TOKEN[1:]),
}
DIFFERS = {
    "unknown name": "R1: only names of the file, else 421", "IP address": "R1", "two labels before a wildcard": "R1", "a label that is encoded": "R1",
    "brackets in the query": "R3: written so that Location is a URI", "HTTP/1.0 without Host": "reply table, step 5: no name to send the client to",
    "target of https": "reply table, step 4: 421", "OPTIONS *": "reply table, step 3: 204",
    "another file in the folder": "R10: not a token's name", "a file that is not a challenge": "R11: its content is checked",
    "line end after the challenge": "R11: blanks after it are not sent", "challenge, encoded name": "R10: compared as sent",
}

def docker(*a, **k): return subprocess.run(["docker", *a], check=True, stdout=subprocess.PIPE, text=True, **k).stdout.strip()

def ask(name, b):
    for _ in range(100):
        try: s = socket.create_connection((name, 80), timeout=10); break
        except OSError: time.sleep(.1)
    s.sendall(b); s.shutdown(socket.SHUT_WR); out = b""
    try:
        while d := s.recv(65536): out += d
    except ConnectionResetError: pass
    head, _, body = out.partition(b"\r\n\r\n")
    loc = re.search(rb"(?im)^location: *([^\r]*)", head)
    st = head[9:12].decode("latin1")
    # The text of a redirect or an error is each server's own; a challenge's content is not.
    return st, loc and loc[1].decode("latin1"), body.decode("latin1") if st == "200" else ""

def probe():
    fail = same = 0
    for n, b in CASES.items():
        a, p = ask("nginx", b), ask("port80", b)
        if a == p and n not in DIFFERS: same += 1; print("PASS", n, a[0], (a[1] or "")[:70])
        elif a != p and n in DIFFERS: print("PASS", n, "differs as planned:", a[:2], p[:2], "-", DIFFERS[n])
        else: fail = 1; print("FAIL", n, "nginx", a, "port80", p)
    print(f"{len(CASES)} requests, {same} answered alike, {len(DIFFERS)} differences planned")
    return fail

def files(d):
    for p, b in {"config/rattle.conf": RATTLE, "nginx.conf": NGINX_CONF, "srv/www/page.html": "<!doctype html><title>over TLS</title><p id=q></p><script>q.textContent = location.href</script>\n",
                 "srv/acme/.well-known/acme-challenge/" + TOKEN.decode(): (TOKEN + b"." + PRINT).decode(),
                 "srv/acme/.well-known/acme-challenge/" + "L" * 43: "L" * 43 + "." + PRINT.decode() + "\n",
                 "srv/acme/.well-known/acme-challenge/" + "N" * 43: "not one\n", "srv/acme/.well-known/acme-challenge/note.txt": "a note\n"}.items():
        os.makedirs(os.path.dirname(os.path.join(d, p)) or d, exist_ok=True); open(os.path.join(d, p), "w").write(b)

def compare(port80):
    tag = f"rwhttp-{os.getpid()}"
    with tempfile.TemporaryDirectory(dir=os.path.join(ROOT, "out")) as d:
        files(d)
        try:
            docker("network", "create", "--internal", tag)
            docker("run", "-d", "--name", tag + "-nginx", "--network", tag, "--network-alias", "nginx", "-v", f"{d}/nginx.conf:/etc/nginx/conf.d/default.conf:ro", "-v", f"{d}/srv:/srv:ro", NGINX)
            docker("run", "-d", "--name", tag + "-port80", "--network", tag, "--network-alias", "port80", "--user", "65532", "-v", f"{port80}:/port80:ro", "-v", f"{d}/config:/config:ro", "-v", f"{d}/srv:/srv:ro", CHECK, "/port80")
            return subprocess.run(["docker", "run", "--rm", "--network", tag, "-v", f"{HERE}:/t:ro", CHECK, "timeout", "300", "python3", "-B", "/t/rig.py", "probe"]).returncode
        finally:
            for c in ("-nginx", "-port80"): subprocess.run(["docker", "rm", "-f", tag + c], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.run(["docker", "network", "rm", tag], stdout=subprocess.DEVNULL)

def browser(port80, tlsweb):
    tag = f"rwhttp-{os.getpid()}"; php = os.path.join(ROOT, "rigs/php/browser")
    if not os.path.isdir(php + "/node_modules/playwright-core"): subprocess.run(["npm", "--prefix", php, "ci", "--silent"], check=True)
    subprocess.run([php + "/node_modules/.bin/playwright-core", "install", "chromium-headless-shell"], check=True, stdout=subprocess.DEVNULL)
    with tempfile.TemporaryDirectory(dir=os.path.join(ROOT, "out")) as d:
        files(d); os.makedirs(d + "/certs")
        docker("run", "--rm", "--network", "none", "-v", f"{d}/certs:/certs", CHECK, "bash", "-ec", "openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out /certs/privkey.pem 2>/dev/null; "
               "openssl req -x509 -new -key /certs/privkey.pem -subj /CN=www.example.com -days 2 -out /certs/fullchain.pem")
        try:
            vols = ["-v", f"{d}/config:/config:ro", "-v", f"{d}/srv:/srv:ro"]
            docker("run", "-d", "--name", tag + "-port80", "-p", "127.0.0.1::80", *vols, "-v", f"{port80}:/port80:ro", CHECK, "/port80")
            docker("run", "-d", "--name", tag + "-tlsweb", "-p", "127.0.0.1::8443", *vols, "-v", f"{d}/certs:/certs:ro", "-v", f"{tlsweb}:/tlsweb:ro", CHECK, "/tlsweb")
            time.sleep(1)
            at = [docker("port", tag + c, p).split("\n")[0] for c, p in (("-port80", "80"), ("-tlsweb", "8443"))]
            return subprocess.run(["node", os.path.join(HERE, "browser.mjs"), *at]).returncode
        finally:
            for c in ("-tlsweb", "-port80"): subprocess.run(["docker", "rm", "-f", tag + c], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

if __name__ == "__main__":
    a = sys.argv[1:] or [""]
    port80, tlsweb = [os.path.abspath(x) for x in (a[1:] + [ROOT + "/out/port80", ROOT + "/out/tlsweb"][len(a) - 1:])[:2]]
    if a[0] == "probe": sys.exit(probe())
    elif a[0] == "compare": sys.exit(compare(port80))
    elif a[0] == "browser": sys.exit(browser(port80, tlsweb))
    else: print(__doc__); sys.exit(2)
