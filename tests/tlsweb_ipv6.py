"""tlsweb over IPv6 and IPv4 at once (IPV6-PLAN.md): one port for both, `ipv6 off`, a kernel without IPv6, allow and deny, what PHP
is told, and connections_per_address by the first 64 bits.

Gives lo addresses, writes /config/rattle.conf and folders under /srv, so run it only in a throwaway container, as release.sh does:
  docker run --rm --network none --cap-add=NET_ADMIN -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_ipv6.py /t/out/tlsweb
"""
import os, shutil, socket, ssl, struct, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import access_cases as C, ipv6_kernel as K

BIN = sys.argv[1]
assert os.path.exists("/.dockerenv") or os.environ.get("RATTLE_THROWAWAY") == "1", "run in a throwaway container"
# One network's visitors, another in the same /48, and strangers.
HOME, HOME2, NEXT, FAR = "2001:db8:1:1::5", "2001:db8:1:1:ffff:ffff:ffff:ffff", "2001:db8:1:2::5", "2001:db8:99::1:0:0:1"
K.add(HOME, HOME2, NEXT, FAR)
fail = 0
def check(name, ok, info=""):
    global fail
    print("PASS" if ok else "FAIL", name, "" if ok else str(info)[:300], flush=True)
    fail |= not ok

def ctx(proto):
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
    c.set_alpn_protocols([proto]); return c
H1, H2 = ctx("http/1.1"), ctx("h2")

srv = None
def stop():
    if srv: srv.kill(); srv.wait()

def start(text, **kw):
    global srv
    stop(); C.conf(text); srv = subprocess.Popen([BIN], stderr=subprocess.PIPE, **kw)
    for _ in range(200):
        try: socket.create_connection(("127.0.0.1", 8443), timeout=5).close(); time.sleep(.2); return
        except OSError: time.sleep(.05)
        if srv.poll() is not None: break
    raise SystemExit("FAIL server did not listen")

def tls(who, to=None, c=H1):
    """A connection from this address, its handshake over, or None when the server closed it before."""
    s = socket.create_connection((to or ("::1" if ":" in who else "127.0.0.1"), 8443), timeout=8, source_address=(who, 0))
    try: return c.wrap_socket(s, server_hostname="localhost")
    except (ssl.SSLError, OSError): s.close(); return None

def ask(who, path, to=None):
    with tls(who, to) as t:
        t.sendall(b"GET " + path.encode() + b" HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"); b = b""
        while d := t.recv(65536): b += d
    head, _, body = b.partition(b"\r\n\r\n"); return int(head[9:12] or 0), body

def no_answer(to):
    try: socket.create_connection((to, 8443), timeout=3).close(); return False
    except ConnectionRefusedError: return True

C.setup(); fpm = C.Fpm()
SITE = C.HEAD + """allow /wp-admin/* 2001:db8:1::/48 127.10.0.0/16
allow /one.txt 2001:db8:1:1::5
allow /two.txt all
allow /r8.txt 0.0.0.0/0
allow /r24.txt ::/0
deny /deep/* 2001:db8:99::/48 127.0.0.2
"""
try:
    start(SITE)
    for who in ("127.0.0.1", "::1", HOME, FAR):
        code, body = ask(who, "/hello.txt"); check("a page for " + who, code == 200 and body == b"hello\n", (code, body))
    for who in ("127.0.0.1", HOME):
        with tls(who, c=H2) as t:
            t.sendall(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n" + b"\0\0\0\4\0\0\0\0\0"); check("HTTP/2 for " + who, t.selected_alpn_protocol() == "h2" and t.recv(9)[3] == 4)
    check("an IPv4 visitor who asks for ::ffff:127.0.0.1", ask("::ffff:127.0.0.9", "/hello.txt", "::ffff:127.0.0.1")[0] == 200)
    # ---- what PHP is told ----
    for who, said in [("127.0.0.2", "127.0.0.2"), ("::1", "::1"), (HOME, HOME), (HOME2, HOME2), (FAR, "2001:db8:99:0:1::1"), ("::ffff:127.0.0.9", "127.0.0.9")]:
        code, body = ask(who, "/index.php", "::ffff:127.0.0.1" if "ffff:127" in who else None)
        check("REMOTE_ADDR of %s is %s" % (who, said), code == 200 and b" for " + said.encode() + b"\n" in body, (code, body))
    # ---- allow and deny ----
    for who, path, want in [(HOME, "/wp-admin/style.css", 200), (NEXT, "/wp-admin/style.css", 200), (FAR, "/wp-admin/style.css", 403), ("::1", "/wp-admin/style.css", 403),
                            ("127.10.3.4", "/wp-admin/style.css", 200), ("127.0.0.2", "/wp-admin/style.css", 403), (HOME, "/one.txt", 200), (HOME2, "/one.txt", 403), (NEXT, "/one.txt", 403),
                            ("127.0.0.1", "/one.txt", 403), (FAR, "/two.txt", 200), ("127.0.0.1", "/two.txt", 200), ("127.0.0.1", "/r8.txt", 200), (HOME, "/r8.txt", 403),
                            (HOME, "/r24.txt", 200), ("127.0.0.1", "/r24.txt", 403), (FAR, "/deep/f.txt", 403), (HOME, "/deep/f.txt", 200), ("127.0.0.2", "/deep/f.txt", 403), ("127.0.0.1", "/deep/f.txt", 200)]:
        code, body = ask(who, path); check("%s from %s: %d" % (path, who, want), code == want, (code, body))
    code, _ = ask("::ffff:127.0.0.2", "/deep/f.txt", "::ffff:127.0.0.1"); check("a refused IPv4 address is refused however it is written", code == 403, code)
    # ---- the limit ----
    start("connections_per_address 2\n" + SITE)
    a = [tls(HOME), tls(HOME2)]
    check("two from one /64", all(a)); check("its third address is not another visitor", tls(HOME) is None and tls(HOME2) is None)
    b = [tls(w) for w in (NEXT, NEXT, FAR, "127.0.0.2", "127.0.0.2", "127.0.0.3")]
    check("the next /64, another network and IPv4 have their own", all(b), b)
    check("each with its limit", tls(NEXT) is None and tls("127.0.0.2") is None)
    check("one IPv4 address counts once, however it came", (tls("127.0.0.3"), tls("::ffff:127.0.0.3", "::ffff:127.0.0.1"))[1] is None)
    a.pop().close(); time.sleep(.2); check("one closed, one more fits", tls(HOME) is not None)
    # ---- off, and a kernel without ----
    start("ipv6 off\n" + SITE)
    check("ipv6 off: IPv4 is served", ask("127.0.0.1", "/hello.txt")[0] == 200); check("ipv6 off: nobody answers on ::1", no_answer("::1"))
    check("ipv6 off: PHP is told the IPv4 address", b" for 127.0.0.2\n" in ask("127.0.0.2", "/index.php")[1])
    start("ipv6 on\n" + SITE); check("ipv6 on", ask(HOME, "/hello.txt")[0] == ask("127.0.0.1", "/hello.txt")[0] == 200)
    start(SITE, preexec_fn=K.refusing(97)); check("no IPv6 in the kernel: IPv4 is served", ask("127.0.0.1", "/hello.txt")[0] == 200); check("and nobody answers on ::1", no_answer("::1"))
    stop(); C.conf(SITE); srv = subprocess.Popen([BIN], stderr=subprocess.PIPE, preexec_fn=K.refusing(13))
    try: srv.wait(5)
    except subprocess.TimeoutExpired: pass
    check("any other refusal stops the start", srv.returncode == 1, srv.returncode)
    # ---- two copies ----
    start(SITE); two = subprocess.Popen([BIN]); time.sleep(.5)
    check("two copies share the port over both", two.poll() is None and all(ask(w, "/hello.txt")[0] == 200 for w in (HOME, "127.0.0.1") * 10)); two.kill(); two.wait()
    check("still running", srv.poll() is None)
finally: stop()
os.remove("/config/rattle.conf")
sys.exit(fail)
