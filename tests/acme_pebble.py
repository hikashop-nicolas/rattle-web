#!/usr/bin/env python3
"""A certificate from Pebble, Let's Encrypt's test server, by our own client over our own TLS (ACME-PLAN.md phase 4); port80 answers its checks.

  python3 tests/acme_pebble.py TLSPROBE PORT80 [CHECK_IMAGE]

Runs on a host with Docker, in throwaway containers on a network with no way out, so no real authority can be reached. The network, the
containers and the volumes are removed at the end. One PASS or FAIL line per check; exit 1 if any fails.
"""
import base64, os, re, socket, struct, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import port80_acme as A
from port80_acme import check, docker, must

NAMES = ["example.com", "www.example.com", "shop.example.net"]
CONF = "server_port 8443\nhttp_port 80\nacme_webroot /srv/acme\nroot /srv/www\nhost example.com www.example.com shop.example.net\nroot /srv/www\n"


def host(probe, port80, image):
    here = os.path.dirname(os.path.abspath(__file__))
    tag = f"rwpeb-{os.getpid()}"
    vols = {v: f"{tag}-{v}" for v in ("srv", "config")}
    names = [f"{tag}-{c}" for c in ("pebble", "port80")]
    mount = lambda v, at, ro=False: ["-v", f"{vols[v]}:{at}" + (":ro" if ro else "")]
    if docker("image", "inspect", A.PEBBLE).returncode: must("pull", "-q", "--platform", "linux/amd64", A.PEBBLE)
    try:
        must("network", "create", "--internal", tag)
        for v in vols.values(): must("volume", "create", v)
        must("run", "--rm", "--network", "none", *mount("srv", "/srv"), *mount("config", "/config"), "-v", f"{here}:/t:ro", image, "python3", "-B", "/t/acme_pebble.py", "files")
        # A third of all nonces are refused, and no earlier check of a name is used again.
        must("run", "-d", "--name", names[0], "--network", tag, "--network-alias", "pebble", "-e", "PEBBLE_VA_NOSLEEP=1", "-e", "PEBBLE_WFE_NONCEREJECT=33",
             "-e", "PEBBLE_AUTHZREUSE=0", *mount("config", "/config", True), A.PEBBLE, "-config", "/config/pebble.json")
        must("run", "-d", "--name", names[1], "--network", tag, *(x for n in NAMES for x in ("--network-alias", n)), "--user", "65532", "--cap-drop", "ALL", "--read-only",
             "--sysctl", "net.ipv4.ip_unprivileged_port_start=80", *mount("srv", "/srv", True), *mount("config", "/config", True), "-v", f"{port80}:/port80:ro", image, "/port80")
        time.sleep(1)
        r = docker("run", "--rm", "--network", tag, *mount("srv", "/srv"), "-v", f"{here}:/t:ro", "-v", f"{probe}:/tlsprobe:ro", image,
                   "timeout", "300", "python3", "-B", "/t/acme_pebble.py", "client")
        print(r.stdout, end="", flush=True)
        if r.returncode: print(docker("logs", names[0]).stdout[-3000:])
        check("every check was made", r.returncode == 0 and "result:" in r.stdout, r.returncode)
        check("port80 still runs", docker("inspect", "-f", "{{.State.Running}}", names[1]).stdout.strip() == "true", docker("logs", names[1]).stdout)
    finally:
        for c in names: docker("rm", "-f", c)
        for v in vols.values(): docker("volume", "rm", "-f", v)
        docker("network", "rm", tag)
    return A.fail


def files():
    import json
    from certs384 import MIDDLE, NOT_CA, eku, ku, leaf, lf, san, tlv
    os.makedirs("/srv/acme/.well-known/acme-challenge"); os.makedirs("/srv/www")
    pem = lambda kind, b: f"-----BEGIN {kind}-----\n{base64.encodebytes(b).decode()}-----END {kind}-----\n"
    with open("/config/api.pem", "w") as f: f.write(pem("CERTIFICATE", lf([ku(128), eku(1), NOT_CA, san(b"pebble")])) + pem("CERTIFICATE", MIDDLE))
    with open("/config/api.key", "w") as f:
        f.write(pem("EC PRIVATE KEY", tlv(48, b"\2\1\1", tlv(4, leaf.d.to_bytes(48, "big")), tlv(160, bytes.fromhex("06052b81040022")), tlv(161, tlv(3, b"\0" + leaf.point)))))
    with open("/config/rattle.conf", "w") as f: f.write(CONF)
    with open("/config/pebble.json", "w") as f:
        json.dump({"pebble": {"listenAddress": "0.0.0.0:14000", "managementListenAddress": "0.0.0.0:15000", "certificate": "/config/api.pem", "privateKey": "/config/api.key",
                              "httpPort": 80, "tlsPort": 5001, "ocspResponderURL": "", "externalAccountBindingRequired": False}}, f)


def ssl(*a, data=None):
    return subprocess.run(["openssl", *a], input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def client():
    from certs384 import NOW, R, other, root
    for _ in range(100):
        try: socket.create_connection(("pebble", 14000), 2).close(); break
        except OSError: time.sleep(.1)
    addr = struct.pack("<H", 2) + struct.pack(">H", 14000) + socket.inet_aton(socket.gethostbyname("pebble")) + bytes(8)
    N256 = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
    key = lambda: (int.from_bytes(os.urandom(40), "big") % (N256 - 1) + 1).to_bytes(32, "big")
    account = key()

    def ask(names, site, account=account, folder=b"/srv/acme", top=root, directory=b"https://pebble:14000/dir", addr=b""):
        q = b" ".join([b"certify"] + [w.hex().encode() for w in (addr, NOW.to_bytes(8, "big"), R[2:], top.point, directory, account, site, folder, *(n.encode() for n in names))]) + b"\n"
        p = subprocess.run(["/tlsprobe"], input=q, stdout=subprocess.PIPE, timeout=200)
        o = p.stdout.split(b" ") if not p.returncode else [b"exit", b"0", b""]
        return o[0].decode(), int(o[1]), bytes.fromhex(o[2].strip().decode())

    def good(names, site, got):
        word, made, pem = got
        if word != "ok": return got
        t = ssl("x509", "-noout", "-text", "-pubkey", data=pem).stdout.decode()
        sec1 = bytes.fromhex("30310201010420") + site + bytes.fromhex("a00a06082a8648ce3d030107")
        pub = ssl("ec", "-inform", "DER", "-pubout", data=sec1).stdout.decode()
        if sorted(re.findall(r"DNS:([^,\s]+)", t)) != sorted(names): return t
        if "BEGIN PUBLIC KEY" not in pub or pub not in t: return "another key"
        return None if pem.count(b"BEGIN CERTIFICATE") >= 2 else "no chain"

    # Side by side: one name, two and three, some with an account of their own, each under a key of its own.
    jobs = [(NAMES[i % 3:i % 3 + 1] if i < 4 else NAMES[:2 + i % 2], key(), account if i % 2 else key()) for i in range(10)]
    with ThreadPoolExecutor(5) as ex: got = list(ex.map(lambda j: ask(j[0], j[1], j[2]), jobs))
    bad = [(j[0], w) for j, g in zip(jobs, got) if (w := good(j[0], j[1], g))]
    check(f"{len(jobs)} certificates for 1 to 3 names, a third of the nonces refused: right names, right key, with a chain", not bad, bad[:2])
    made = [(len(j[0]), g[1]) for j, g in zip(jobs, got)]
    check("each within its budget of requests", all(m <= 40 + 12 * n for n, m in made), made)
    print("     names and requests:", *(f"{n}:{m}" for n, m in made), flush=True)
    site = key()
    r = ask(["elsewhere.example.org"], site); check("a name that leads nowhere: given up at its check", r[0] == "no" and r[1] == 6, r)
    r = ask([NAMES[0]], site, addr=addr); check("an address given instead of looked up", not good([NAMES[0]], site, r), r)
    r = ask([NAMES[0]], site, directory=b"https://nobody.invalid/dir"); check("an authority whose name leads nowhere", r == ("no", 0, b"lookup"), r)
    # These two with an account of their own: Pebble uses 1 earlier check in 100 of the same account again, even with PEBBLE_AUTHZREUSE=0.
    r = ask([NAMES[0]], site, key(), folder=b"/tmp"); check("no folder for the challenge: given up before it is announced", r[0] == "no" and r[1] == 4 and r[2] == b"missing", r)
    r = ask([NAMES[0]], site, top=other); check("an authority with another root: nothing is sent", r == ("no", 0, b"proof"), r)
    own = key(); r = ask([NAMES[0]], own, own); check("the account's key as the site's: the authority refuses the request", r[0] == "no" and r[1] == 7, r)
    r = [ask(n, site) for n in ([], ["a b"], ["*.example.com"])]; check("no names, or none that a certificate can have: nothing is sent", all(x == ("no", 0, b"names") for x in r), r)
    print("result:", "FAIL" if A.fail else "PASS")
    return A.fail


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "files": files()
    elif a[0] == "client": sys.exit(client())
    else: sys.exit(host(os.path.abspath(a[0]), os.path.abspath(a[1]), a[2] if len(a) > 2 else A.CHECK))
