#!/usr/bin/env python3
"""port80 with real ACME clients (PORT80-PLAN.md phase 4): certbot and lego in webroot mode get certificates from Pebble, Let's Encrypt's
test server, whose HTTP-01 checks port80 answers; then http:// leads to https:// at tlsweb, with those certificates, checked in full.

  python3 tests/port80_acme.py PORT80 TLSWEB [CHECK_IMAGE]

Runs on a host with Docker, in throwaway containers on a network with no way out, so no real authority can be reached. The network, the
containers and the volumes are removed at the end. One PASS or FAIL line per check; exit 1 if any fails.
"""
import json, os, socket, ssl, subprocess, sys, threading, time

PEBBLE = "ghcr.io/letsencrypt/pebble@sha256:0c81f05db371f436c97fb894bd6d2ab8fc9c8e2ce40f8bef8a8e15941bcd75ef"
CERTBOT = "certbot/certbot@sha256:413b8d8eecba42541b89c2e0fa9bcc858ac110447371a7f4fd79b789283344dc"
LEGO = "goacme/lego@sha256:0fa29493509862be957ae838f71b1694dc62f57bd39deedad339b9d62d43bbf3"
CHECK = "rattle-web-check:3237c14"
DIR = "https://pebble:14000/dir"

CONF = """server_port 8443
http_port 80
acme_webroot /srv/acme
root /srv/www
host www.example.com example.com
root /srv/www
host shop.example.net
root /srv/www
cert /certs/shop
"""

fail = 0
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[-600:], flush=True)
    fail |= not ok

def docker(*a, **k):
    return subprocess.run(["docker", *a], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **k)

def must(*a):
    r = docker(*a)
    if r.returncode: raise SystemExit(f"FAIL docker {a[0]}: {r.stdout[-400:]}")
    return r.stdout

def host(port80, tlsweb, image):
    here = os.path.dirname(os.path.abspath(__file__))
    tag = f"rwacme-{os.getpid()}"
    vols = {v: f"{tag}-{v}" for v in ("srv", "config", "le", "lego", "certs")}
    names = [f"{tag}-{c}" for c in ("pebble", "port80", "tlsweb", "client")]
    mount = lambda v, at, ro=False: ["-v", f"{vols[v]}:{at}" + (":ro" if ro else "")]
    py = lambda *a, extra=(): docker("run", "--rm", "-v", f"{here}:/t:ro", *extra, image, "python3", "-B", "/t/port80_acme.py", *a)
    # In parallel: the first run may fetch them.
    ts = [threading.Thread(target=lambda i=i: docker("pull", "-q", "--platform", "linux/amd64", i)) for i in (PEBBLE, CERTBOT, LEGO)
          if docker("image", "inspect", i).returncode]
    for t in ts: t.start()
    for t in ts: t.join()
    certbot = lambda *a, w="/srv/acme": docker("run", "--rm", "--network", tag, *mount("srv", "/srv"), *mount("le", "/etc/letsencrypt"), CERTBOT,
        "certonly", "--webroot", "-w", w, "--server", DIR, "--no-verify-ssl", "--agree-tos", "--register-unsafely-without-email", "-n",
        "--elliptic-curve", "secp256r1", *a)  # certbot's own choice is P-384 in 5.12, and tlsweb reads P-256
    lego = lambda: docker("run", "--rm", "--network", tag, *mount("srv", "/srv"), *mount("lego", "/lego-data"), LEGO, "run", "--path", "/lego-data", "--server", DIR,
        "--tls-skip-verify", "--accept-tos", "--email", "admin@example.net", "--key-type", "EC256", "--http", "--http.webroot", "/srv/acme",
        "-d", "shop.example.net")
    try:
        must("network", "create", "--internal", tag)
        for v in vols.values(): must("volume", "create", v)
        r = py("files", extra=["--network", "none", *mount("srv", "/srv"), *mount("config", "/config")])
        check("folders written", r.returncode == 0, r.stdout)
        must("run", "-d", "--name", names[0], "--network", tag, "--network-alias", "pebble", "-e", "PEBBLE_VA_NOSLEEP=1", "-e", "PEBBLE_WFE_NONCEREJECT=0", "-e", "PEBBLE_AUTHZREUSE=0",  # every certificate is checked anew
             *mount("config", "/config", True), PEBBLE, "-config", "/config/pebble.json")
        # Not root: the challenge files must be readable by the server's user, as the clients write them.
        must("run", "-d", "--name", names[1], "--network", tag, "--network-alias", "www.example.com", "--network-alias", "example.com",
             "--network-alias", "shop.example.net", "--user", "65532", "--cap-drop", "ALL", "--read-only", "--sysctl", "net.ipv4.ip_unprivileged_port_start=80",
             *mount("srv", "/srv", True), *mount("config", "/config", True), "-v", f"{port80}:/port80:ro", image, "/port80")
        time.sleep(2)
        out = {}
        a = threading.Thread(target=lambda: out.update(certbot=certbot("-d", "www.example.com", "-d", "example.com")))
        b = threading.Thread(target=lambda: out.update(lego=lego()))
        a.start(); b.start(); a.join(); b.join()
        check("certbot gets a certificate for two names", out["certbot"].returncode == 0, out["certbot"].stdout)
        check("lego gets a certificate, at the same time", out["lego"].returncode == 0, out["lego"].stdout)
        log = docker("logs", names[0]).stdout
        check("Pebble asked over HTTP and was answered", "/.well-known/acme-challenge/" in log, log)
        # With an account of its own: Pebble gives 1 certificate in 100 on an earlier check of the same account, even with PEBBLE_AUTHZREUSE=0.
        r = certbot("-d", "example.com", "--cert-name", "elsewhere", "--config-dir", "/tmp/other", w="/srv/www")
        check("a challenge outside acme_webroot is not served: certbot fails", r.returncode != 0 and "returned 404" in r.stdout, r.stdout)
        r = py("wipe", extra=["--network", "none", *mount("srv", "/srv")])
        r = certbot("-d", "www.example.com", "-d", "example.com", "--force-renewal")
        check("renewal, with .well-known deleted meanwhile and port80 not restarted", r.returncode == 0, r.stdout)
        r = py("install", extra=["--network", "none", *mount("le", "/le", True), *mount("lego", "/lego", True), *mount("certs", "/certs")])
        check("both certificates are where tlsweb reads them", r.returncode == 0, r.stdout)
        must("run", "-d", "--name", names[2], "--network", f"container:{names[1]}", *mount("srv", "/srv", True), *mount("config", "/config", True),
             *mount("certs", "/certs", True), "-v", f"{tlsweb}:/tlsweb:ro", image, "/tlsweb")
        r = docker("run", "--rm", "--name", names[3], "--network", tag, "-v", f"{here}:/t:ro", image, "timeout", "120", "python3", "-B", "/t/port80_acme.py", "client")
        print(r.stdout, end="", flush=True)
        check("http:// to https:// with both certificates", r.returncode == 0, docker("inspect", "-f", "tlsweb: running {{.State.Running}}, exit {{.State.ExitCode}}", names[2]).stdout + docker("logs", names[2]).stdout)
        check("port80 still runs", docker("inspect", "-f", "{{.State.Running}}", names[1]).stdout.strip() == "true", docker("logs", names[1]).stdout)
    finally:
        for c in names: docker("rm", "-f", c)
        for v in vols.values(): docker("volume", "rm", "-f", v)
        docker("network", "rm", tag)
    return fail

def files():
    os.makedirs("/srv/acme", exist_ok=True); os.makedirs("/srv/www", exist_ok=True)
    open("/srv/www/page.html", "w").write("over TLS\n")
    open("/config/rattle.conf", "w").write(CONF)
    json.dump({"pebble": {"listenAddress": "0.0.0.0:14000", "managementListenAddress": "0.0.0.0:15000", "certificate": "/test/certs/localhost/cert.pem",
        "privateKey": "/test/certs/localhost/key.pem", "httpPort": 80, "tlsPort": 5001, "ocspResponderURL": "", "externalAccountBindingRequired": False}},
        open("/config/pebble.json", "w"))

def install():
    import glob, shutil
    os.makedirs("/certs/shop", exist_ok=True)
    live = "/le/live/www.example.com/"
    leaf = [f for f in glob.glob("/lego/certificates/**/shop.example.net*", recursive=True)]
    crt = next(f for f in leaf if f.endswith(".crt") and "issuer" not in f)
    key = next(f for f in leaf if f.endswith(".key"))
    for a, b in ((live + "fullchain.pem", ""), (crt, "shop/")): shutil.copyfile(a, f"/certs/{b}fullchain.pem")
    for a, b in ((live + "privkey.pem", ""), (key, "shop/")): shutil.copyfile(a, f"/certs/{b}privkey.pem")

def ask(name, port, path, ctx=None):
    for _ in range(100):
        try: s = socket.create_connection((name, port), timeout=20); break
        except ConnectionRefusedError: time.sleep(.1)
    else: raise SystemExit("FAIL no server on " + str(port))
    if ctx: s = ctx.wrap_socket(s, server_hostname=name)
    s.sendall(f"GET {path} HTTP/1.1\r\nHost: {name}\r\nConnection: close\r\n\r\n".encode())
    out = b""
    while True:
        try: d = s.recv(65536)
        except ssl.SSLEOFError: break
        if not d: break
        out += d
    return out

def client():
    any_ca = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); any_ca.check_hostname = False; any_ca.verify_mode = ssl.CERT_NONE
    root = ask("pebble", 15000, "/roots/0", any_ca).split(b"\r\n\r\n", 1)[1].decode()
    ctx = ssl.create_default_context(cadata=root[root.index("-----BEGIN"):root.rindex("-----END")] + "-----END CERTIFICATE-----\n")
    for name in ("www.example.com", "example.com", "shop.example.net"):
        r = ask(name, 80, "/page.html?a=1")
        want = f"Location: https://{name}:8443/page.html?a=1\r\n".encode()
        check(f"{name}: 308 to https", r.startswith(b"HTTP/1.1 308 ") and want in r, r)
        try: r = ask(name, 8443, "/page.html?a=1", ctx)
        except ssl.SSLError as e: r = str(e).encode()
        check(f"{name}: the certificate is good for the name, and the page arrives", r.startswith(b"HTTP/1.1 200 ") and r.endswith(b"over TLS\n"), r)
    return fail

if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "files": files()
    elif a[0] == "wipe":
        import shutil; shutil.rmtree("/srv/acme/.well-known")
    elif a[0] == "install": install()
    elif a[0] == "client": sys.exit(client())
    else: sys.exit(host(os.path.abspath(a[0]), os.path.abspath(a[1]), a[2] if len(a) > 2 else CHECK))
