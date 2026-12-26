"""tlsweb with a certificate per site, chosen by the ClientHello's server_name (HOSTS-PLAN.md H9 to H13).

Two host sites get their own P-256 pairs, made here with openssl for example names only. Checked:
openssl s_client and Python's ssl see each site's certificate for each of its names; no server_name, an
unknown one and a built-in one get the default pair from /certs; curl --resolve verifies each site
against its own certificate over HTTP/1.1 and HTTP/2; a Host or :authority naming another site than the
server_name gets 421 on both; a connection without server_name is matched by Host alone; a config whose
pair is missing or bad is refused at start with the line of its `cert` line. Phase 3: wildcards, one
final dot, localhost given to a host site, and HTTP/1.0 without Host served by the server_name's site.

Writes /config/rattle.conf and folders under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-h2tools:local python3 /t/tests/tlsweb_sni_certs.py /t/out/tlsweb
"""
import hashlib, os, re, shutil, socket, ssl, subprocess, sys, time

BIN = sys.argv[1]
assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"

def write(p, b):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f: f.write(b)

fail = 0
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, str(info)[:200])
    fail |= not ok

def make_pair(folder, cn, names, kind="ec"):
    os.makedirs(folder, exist_ok=True)
    key = os.path.join(folder, "privkey.pem")
    if kind in ("ec", "p384"):
        subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-" + ("256" if kind == "ec" else "384"), "-out", key], check=True,
                       capture_output=True)
    else:
        subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-out", key], check=True,
                       capture_output=True)
    subprocess.run(["openssl", "req", "-x509", "-new", "-key", key, "-days", "2", "-subj", "/CN=" + cn,
                    "-addext", "subjectAltName=" + ",".join("DNS:" + n for n in names),
                    "-out", os.path.join(folder, "fullchain.pem")], check=True, capture_output=True)

def der_of(folder):
    with open(os.path.join(folder, "fullchain.pem")) as f:
        return ssl.PEM_cert_to_DER_cert(f.read())

shutil.rmtree("/srv", ignore_errors=True)
write("/srv/site/index.html", b"default index\n")
write("/srv/a/index.html", b"a index\n")
write("/srv/b/index.html", b"b index\n")
write("/srv/c/index.html", b"c index\n")
make_pair("/srv/certs/a", "a.example.com", ["a.example.com", "www.a.example.com"])
make_pair("/srv/certs/b", "b.example.org", ["b.example.org"])
DEF, A, B = der_of("/certs"), der_of("/srv/certs/a"), der_of("/srv/certs/b")
check("three distinct test certificates", len({DEF, A, B}) == 3)

CONF = ("root /srv/site\n"
        "host a.example.com www.a.example.com\nroot /srv/a\ncert /srv/certs/a\n"
        "host b.example.org\nroot /srv/b\ncert /srv/certs/b\n"
        "host c.example.net\nroot /srv/c\n")
write("/config/rattle.conf", CONF.encode())

def wait_up():
    for _ in range(200):
        try: socket.create_connection(("127.0.0.1", 8443), timeout=1).close(); return
        except OSError: time.sleep(.05)

def peer(sni):
    """DER of the certificate the server sends for this server_name (None: no server_name)."""
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
    with socket.create_connection(("127.0.0.1", 8443), timeout=10) as s:
        with c.wrap_socket(s, server_hostname=sni) as t:
            return t.getpeercert(binary_form=True)

def s_client(*args):
    """Subject line of the certificate openssl s_client sees."""
    p = subprocess.run(["openssl", "s_client", "-connect", "127.0.0.1:8443", *args], input=b"", capture_output=True, timeout=30)
    m = re.search(rb"subject=([^\n]*)", p.stdout)
    return m.group(1).decode().replace(" ", "") if m else "none"

def h1(sni, host, path="/"):
    """(status, body) of one HTTP/1.1 GET with this server_name and Host."""
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
    c.set_alpn_protocols(["http/1.1"])
    with socket.create_connection(("127.0.0.1", 8443), timeout=10) as s:
        with c.wrap_socket(s, server_hostname=sni) as t:
            t.sendall(b"GET " + path.encode() + b" HTTP/1.1\r\nHost: " + host.encode() + b"\r\nConnection: close\r\n\r\n")
            r = b""
            while True:
                d = t.recv(65536)
                if not d: break
                r += d
    head, _, body = r.partition(b"\r\n\r\n")
    return head[9:12].decode(), body

def curl(name, proto, *args, ca=None, host=None):
    """(status, body) of curl --resolve name to 127.0.0.1: the URL's name is the server_name."""
    cmd = ["curl", "-s", proto, "--resolve", name + ":8443:127.0.0.1", "-o", "/tmp/body", "-w", "%{http_code}"]
    cmd += ["--cacert", ca] if ca else ["-k"]
    if host: cmd += ["-H", "Host: " + host]
    p = subprocess.run(cmd + list(args) + ["https://%s:8443/" % name], capture_output=True, timeout=60)
    body = open("/tmp/body", "rb").read() if os.path.exists("/tmp/body") else b""
    if os.path.exists("/tmp/body"): os.remove("/tmp/body")
    return p.stdout.decode(), body

srv = subprocess.Popen([BIN])
try:
    wait_up()
    # H11: the pair of the site whose names hold the server_name, compared without case.
    for sni, want, what in [("a.example.com", A, "a"), ("www.a.example.com", A, "a"), ("WWW.A.Example.COM", A, "a"),
                            ("b.example.org", B, "b"), ("c.example.net", DEF, "default (site without cert)"),
                            (None, DEF, "default"), ("unknown.example.com", DEF, "default"), ("localhost", DEF, "default"),
                            ("rattle-web.example.com", DEF, "default")]:
        got = peer(sni)
        check("server_name %s gets the %s certificate" % (sni, what), got == want, hashlib.sha256(got).hexdigest()[:16])
    check("s_client -servername a.example.com", s_client("-servername", "a.example.com") == "CN=a.example.com",
          s_client("-servername", "a.example.com"))
    check("s_client -servername b.example.org", s_client("-servername", "b.example.org") == "CN=b.example.org",
          s_client("-servername", "b.example.org"))
    check("s_client -noservername gets /certs", s_client("-noservername") == "CN=localhost", s_client("-noservername"))
    check("s_client -servername WWW.A.Example.COM", s_client("-servername", "WWW.A.Example.COM") == "CN=a.example.com")
    check("s_client unknown server_name gets /certs", s_client("-servername", "nope.example.org") == "CN=localhost")

    # curl verifies each site against its own certificate only.
    for proto in ["--http1.1", "--http2"]:
        for name, ca, want in [("a.example.com", "/srv/certs/a/fullchain.pem", b"a index\n"),
                               ("www.a.example.com", "/srv/certs/a/fullchain.pem", b"a index\n"),
                               ("b.example.org", "/srv/certs/b/fullchain.pem", b"b index\n")]:
            st, body = curl(name, proto, ca=ca)
            check("curl %s %s verified by its own certificate" % (proto, name), st == "200" and body == want, (st, body[:40]))
        st, body = curl("b.example.org", proto, ca="/srv/certs/a/fullchain.pem")
        check("curl %s b.example.org is not verified by a's certificate" % proto, st == "000", st)
        # H12: SNI and Host (or :authority) naming different sites get 421.
        for sni, host in [("a.example.com", "b.example.org"), ("b.example.org", "www.a.example.com"), ("a.example.com", "localhost"),
                          ("b.example.org", "c.example.net"), ("localhost", "a.example.com"), ("unknown.example.com", "b.example.org")]:
            st, body = curl(sni, proto, host=host)
            check("curl %s server_name %s, Host %s: 421" % (proto, sni, host), st == "421", st)
        for sni, host, want in [("a.example.com", "www.a.example.com", b"a index\n"), ("www.a.example.com", "A.example.com:8443", b"a index\n"),
                                ("localhost", "rattle-web.example.com", b"default index\n"),
                                ("unknown.example.com", "localhost", b"default index\n"),
                                ("c.example.net", "c.example.net", b"c index\n")]:
            st, body = curl(sni, proto, host=host)
            check("curl %s server_name %s, Host %s: same site" % (proto, sni, host), st == "200" and body == want, (st, body[:40]))

    # HTTP/1.1 by hand, and no server_name: Host alone picks the site (H12, as phase 1).
    for sni, host, want in [(None, "a.example.com", "200"), (None, "b.example.org", "200"), (None, "localhost", "200"),
                            (None, "nope.example.org", "421"), ("a.example.com", "b.example.org", "421"),
                            ("b.example.org", "b.example.org", "200"), ("c.example.net", "a.example.com", "421")]:
        st, _ = h1(sni, host)
        check("HTTP/1.1 server_name %s, Host %s: %s" % (sni, host, want), st == want, st)
finally:
    srv.kill(); srv.wait()

# Phase 3 (H16, H17, H19, H20): one-level wildcards, an exact name beats a wildcard and a built-in name
# beats a wildcard, one final dot dropped, localhost given to a host site, and a request without a host
# served by its server_name's site; the same rules for the certificate and for the 421 check.
write("/srv/w/index.html", b"w index\n")
write("/srv/x/index.html", b"x index\n")
write("/srv/e/index.html", b"e index\n")
make_pair("/srv/certs/w", "*.w.example.com", ["*.w.example.com"])
make_pair("/srv/certs/x", "x.w.example.com", ["x.w.example.com", "localhost"])
W, X = der_of("/srv/certs/w"), der_of("/srv/certs/x")
write("/config/rattle.conf", ("root /srv/site\n"
      "host *.w.example.com\nroot /srv/w\ncert /srv/certs/w\n"
      "host x.w.example.com localhost\nroot /srv/x\ncert /srv/certs/x\n"
      "host *.example.com\nroot /srv/e\n").encode())

def h10(sni):
    """(status, body) of an HTTP/1.0 GET without Host, with this server_name."""
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
    c.set_alpn_protocols(["http/1.1"])
    with socket.create_connection(("127.0.0.1", 8443), timeout=10) as s:
        with c.wrap_socket(s, server_hostname=sni) as t:
            t.sendall(b"GET / HTTP/1.0\r\n\r\n")
            r = b""
            while True:
                d = t.recv(65536)
                if not d: break
                r += d
    head, _, body = r.partition(b"\r\n\r\n")
    return head[9:12].decode(), body

srv = subprocess.Popen([BIN])
try:
    wait_up()
    for sni, want, what in [("www.w.example.com", W, "wildcard"), ("Other.W.Example.com", W, "wildcard"),
                            ("x.w.example.com", X, "exact over wildcard"), ("localhost", X, "localhost's host site"),
                            ("a.b.w.example.com", DEF, "default (two labels)"), ("w.example.com", DEF, "default (site e has none)"),
                            ("rattle-web.example.com", DEF, "default (built-in over wildcard)"), (None, DEF, "default")]:
        got = peer(sni)
        check("phase 3: server_name %s gets the %s certificate" % (sni, what), got == want, hashlib.sha256(got).hexdigest()[:16])
    check("s_client -servername x.w.example.com. (final dot)", s_client("-servername", "x.w.example.com.") == "CN=x.w.example.com",
          s_client("-servername", "x.w.example.com."))
    check("s_client -servername www.w.example.com. (final dot)", s_client("-servername", "www.w.example.com.") == "CN=*.w.example.com",
          s_client("-servername", "www.w.example.com."))
    for sni, host, want, body in [("www.w.example.com", "www.w.example.com", "200", b"w index\n"),
                                  ("www.w.example.com", "other.w.example.com:8443", "200", b"w index\n"),
                                  ("www.w.example.com", "x.w.example.com", "421", None),
                                  ("x.w.example.com", "www.w.example.com", "421", None),
                                  ("x.w.example.com", "LOCALHOST", "200", b"x index\n"),
                                  ("localhost", "x.w.example.com.", "200", b"x index\n"),
                                  ("rattle-web.example.com", "localhost", "421", None),
                                  ("rattle-web.example.com", "rattle-web.example.com.", "200", b"default index\n"),
                                  (None, "a.b.w.example.com", "421", None), (None, "w.example.com", "200", b"e index\n"),
                                  (None, "rattle-web.example.com", "200", b"default index\n"), (None, "localhost", "200", b"x index\n"),
                                  (None, "WWW.W.EXAMPLE.COM.:8443", "200", b"w index\n"), (None, "example.com", "421", None)]:
        st, b = h1(sni, host)
        check("phase 3: HTTP/1.1 server_name %s, Host %s: %s" % (sni, host, want), st == want and (body is None or b == body), (st, b[:30]))
    # Decision 7: no Host, the server_name's site; an unknown server_name or none, the default site.
    for sni, body in [("www.w.example.com", b"w index\n"), ("x.w.example.com", b"x index\n"), ("localhost", b"x index\n"),
                      ("unknown.example.org", b"default index\n"), (None, b"default index\n")]:
        st, b = h10(sni)
        check("phase 3: HTTP/1.0 without Host, server_name %s" % sni, st == "200" and b == body, (st, b[:30]))
    for proto in ["--http1.1", "--http2"]:
        st, body = curl("www.w.example.com", proto, ca="/srv/certs/w/fullchain.pem")
        check("phase 3: curl %s www.w.example.com verified by the wildcard certificate" % proto, st == "200" and body == b"w index\n", (st, body[:30]))
        st, body = curl("x.w.example.com", proto, ca="/srv/certs/x/fullchain.pem")
        check("phase 3: curl %s x.w.example.com verified by its own certificate" % proto, st == "200" and body == b"x index\n", (st, body[:30]))
        st, body = curl("www.w.example.com", proto, host="x.w.example.com")
        check("phase 3: curl %s server_name www.w, :authority x.w: 421" % proto, st == "421", st)
        st, body = curl("other.w.example.com", proto, host="www.w.example.com.")
        check("phase 3: curl %s wildcard site, final dot: same site" % proto, st == "200" and body == b"w index\n", (st, body[:30]))
finally:
    srv.kill(); srv.wait()

# H10: every pair is loaded and checked at start; a missing or bad one is refused with its line.
def refused(name, text, line, reason):
    write("/config/rattle.conf", text.encode())
    p = subprocess.run([BIN], capture_output=True, timeout=20)
    want = ("rattle.conf:%d: %s" % (line, reason)).encode()
    code = 28 if "cert: the files" in reason or "cert: expected" in reason else 27
    check("refused config: " + name, p.returncode == code and want in p.stderr, (p.returncode, p.stderr))

make_pair("/srv/certs/rsa", "r.example.com", ["r.example.com"], kind="rsa")
os.makedirs("/srv/certs/empty", exist_ok=True)
os.makedirs("/srv/certs/keyonly", exist_ok=True)
shutil.copy("/srv/certs/a/privkey.pem", "/srv/certs/keyonly/privkey.pem")
os.makedirs("/srv/certs/nochain", exist_ok=True)
shutil.copy("/srv/certs/a/privkey.pem", "/srv/certs/nochain/privkey.pem")
write("/srv/certs/nochain/fullchain.pem", b"not a certificate\n")
os.makedirs("/srv/certs/twokeys", exist_ok=True)
write("/srv/certs/twokeys/privkey.pem", open("/srv/certs/a/privkey.pem", "rb").read() + open("/srv/certs/b/privkey.pem", "rb").read())
shutil.copy("/srv/certs/a/fullchain.pem", "/srv/certs/twokeys/fullchain.pem")
base = "root /srv/site\nhost a.example.com\nroot /srv/a\ncert /srv/certs/a\n"
refused("cert outside a host site", "root /srv/site\ncert /srv/certs/a\n", 2, "cert: only in a host site; the default site's is /certs")
refused("cert twice", base + "cert /srv/certs/b\n", 5, "directive given twice")
refused("cert folder relative", base + "host b.example.org\nroot /srv/b\ncert srv/certs/b\n", 7, "cert: auto, or the folder as an absolute path of plain names")
refused("cert folder with ..", base + "host b.example.org\nroot /srv/b\ncert /srv/certs/../certs/b\n", 7, "cert: auto, or the folder as an absolute path of plain names")
refused("cert folder missing", base + "host b.example.org\nroot /srv/b\ncert /srv/certs/missing\n", 7, "cert: the files cannot be read")
refused("cert folder empty", base + "host b.example.org\nroot /srv/b\n\ncert /srv/certs/empty\n", 8, "cert: the files cannot be read")
refused("chain missing", base + "host b.example.org\nroot /srv/b\ncert /srv/certs/keyonly\n", 7, "cert: the files cannot be read")
refused("chain not PEM", base + "host b.example.org\nroot /srv/b\ncert /srv/certs/nochain\n", 7, "cert: expected one P-256 key and a chain for it")
refused("RSA key", base + "host b.example.org\nroot /srv/b\ncert /srv/certs/rsa\n", 7, "cert: expected one P-256 key and a chain for it")
refused("two keys", base + "host b.example.org\nroot /srv/b\ncert /srv/certs/twokeys\n", 7, "cert: expected one P-256 key and a chain for it")
os.makedirs("/srv/certs/mixed", exist_ok=True)  # b's certificate beside a's key
shutil.copy("/srv/certs/a/privkey.pem", "/srv/certs/mixed/privkey.pem"); shutil.copy("/srv/certs/b/fullchain.pem", "/srv/certs/mixed/fullchain.pem")
refused("a certificate for another key", base + "host b.example.org\nroot /srv/b\ncert /srv/certs/mixed\n", 7, "cert: expected one P-256 key and a chain for it")
refused("first site's pair bad, second good", "root /srv/site\nhost b.example.org\nroot /srv/b\ncert /srv/certs/rsa\nhost a.example.com\nroot /srv/a\ncert /srv/certs/a\n",
        4, "cert: expected one P-256 key and a chain for it")
os.remove("/config/rattle.conf")

# The default pair (PORT80-PLAN.md O9): one line that says what is expected, and nothing of the key.
make_pair("/srv/certs/p384", "localhost", ["localhost"], kind="p384")
WANT = b"/certs: expected one P-256 key in privkey.pem and a chain for it in fullchain.pem (certbot: --elliptic-curve secp256r1)\n"
good = {n: open("/certs/" + n, "rb").read() for n in ("privkey.pem", "fullchain.pem")}
for name, src, n, code in [("P-384 key", "p384", "privkey.pem", 25), ("RSA key", "rsa", "privkey.pem", 25), ("two keys", "twokeys", "privkey.pem", 24),
                           ("key not PEM", None, "privkey.pem", 24), ("chain not PEM", None, "fullchain.pem", 24), ("a certificate for another key", "b", "fullchain.pem", 25),
                           ("an RSA certificate", "rsa", "fullchain.pem", 25)]:
    write("/certs/" + n, open("/srv/certs/%s/%s" % (src, n), "rb").read() if src else b"-----BEGIN nothing\n")
    p = subprocess.run([BIN], capture_output=True, timeout=20)
    check("refused default pair: " + name, p.returncode == code and p.stderr == WANT and p.stdout == b"", (p.returncode, p.stderr))
    write("/certs/" + n, good[n])

# The key's own certificate is taken whatever its shape: the lengths in it take one, two or three bytes, and version 1 has no version field.
def sh(cmd): subprocess.run(cmd, shell=True, check=True, capture_output=True, cwd="/certs")
def starts(name):
    with open("/certs/fullchain.pem") as f: want = ssl.PEM_cert_to_DER_cert(re.search("-----BEGIN.*?END CERTIFICATE-----", f.read(), re.S)[0])
    p = subprocess.Popen([BIN], stderr=subprocess.PIPE); got = None
    for _ in range(100):
        try: got = ssl.PEM_cert_to_DER_cert(ssl.get_server_certificate(("127.0.0.1", 8443))); break
        except OSError: time.sleep(.05)
    p.kill(); err = p.communicate()[1]
    check("taken: " + name, got == want, err)
WHO = "/O=" + "o" * 60 + "/OU=" + "u" * 60 + "/L=" + "l" * 100
sh("openssl req -x509 -new -key privkey.pem -days 2 -subj '%s/CN=localhost' -out fullchain.pem" % WHO); starts("names of more than 128 bytes")
sh("openssl req -x509 -new -key privkey.pem -days 2 -subj '%s/O=%s/CN=localhost' -out fullchain.pem" % (WHO, "/O=".join(["x" * 60] * 4))); starts("names of more than 256 bytes")
sh("openssl req -new -key privkey.pem -subj /CN=localhost -out r.csr; openssl x509 -req -in r.csr -signkey privkey.pem -days 2 -out fullchain.pem"); starts("version 1, or no extensions")
sh("openssl req -x509 -new -key privkey.pem -days 2 -set_serial 1 -subj / -out fullchain.pem"); starts("no name, serial number 1")
sh("openssl req -x509 -newkey rsa:2048 -nodes -keyout ca.key -days 2 -subj /CN=ca -out ca.pem; openssl x509 -req -in r.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 2 -out leaf.pem; "
   "cat leaf.pem ca.pem > fullchain.pem"); starts("signed by an RSA authority, two certificates")
sh("cat ca.pem leaf.pem > fullchain.pem"); p = subprocess.run([BIN], capture_output=True, timeout=20)
check("refused default pair: the authority's certificate first", p.returncode == 25 and p.stderr == WANT, (p.returncode, p.stderr))
sh("cat leaf.pem | sed 5s/./A/ > fullchain.pem"); p = subprocess.Popen([BIN], stderr=subprocess.PIPE); time.sleep(.3); p.kill(); p.communicate()  # a damaged file: any answer but a crash
check("a damaged certificate does not make it fall over", p.returncode in (-9, 23, 24, 25), p.returncode)
for n in good: write("/certs/" + n, good[n])
sys.exit(fail)
