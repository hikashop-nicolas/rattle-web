#!/usr/bin/env python3
"""The program certs with Pebble, Let's Encrypt's test server (ACME-PLAN.md phase 5): first certificates, a renewal, a restart, and what it refuses.
Beside it runs tlsweb with the same rattle.conf, from before the first certificate: it must take each new one without a restart.

  python3 tests/certs_pebble.py TLSPROBE CERTS PORT80 TLSWEB [CHECK_IMAGE]

The program is asked for through tlsprobe, which gives it Pebble's address and root; CERTS is the one that is released, which knows only Let's
Encrypt. Runs on a host with Docker, in throwaway containers on a network with no way out, so no real authority can be reached. The network,
the containers and the volumes are removed at the end. One PASS or FAIL line per check; exit 1 if any fails.
"""
import json, os, re, stat, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import port80_acme as A
from port80_acme import check, docker, must
from acme_pebble import ssl

KEEP = os.environ.get("KEEP_LOG")  # a file for the program's whole output

NAMES = ["example.com", "www.example.com", "shop.example.net"]
TOP = "server_port 8443\nhttp_port 80\nacme letsencrypt-staging\nacme_terms accepted\nacme_webroot /srv/acme\nroot /srv/www\n"
SITES = ("host example.com www.example.com\nroot /srv/www/example\ncert auto\nhost shop.example.net\nroot /srv/www/shop\ncert auto\n"
         "host elsewhere.example.org\nroot /srv/www\ncert auto\nhost by.example.org\nroot /srv/www/by\ncert /certs/by\n")
LIFE = 60  # seconds that a certificate lives: renewed when 20 are left
BASE = "/certs/acme/acme-staging-v02.api.letsencrypt.org-directory"


def host(probe, certs, port80, tlsweb, image):
    here = os.path.dirname(os.path.abspath(__file__))
    tag = f"rwcerts-{os.getpid()}"
    vols = {v: f"{tag}-{v}" for v in ("srv", "config", "certs")}
    peb, web, prog, srv, eye, busy = names = [f"{tag}-{c}" for c in ("pebble", "port80", "certs", "tlsweb", "eye", "busy")]
    mount = lambda v, at, ro=False: ["-v", f"{vols[v]}:{at}" + (":ro" if ro else "")]
    py = lambda *a, extra=(): docker("run", "--rm", "--network", "none", "-v", f"{here}:/t:ro", *extra, image, "python3", "-B", "/t/certs_pebble.py", *a)
    everything = [*mount("srv", "/srv"), *mount("config", "/config"), *mount("certs", "/certs")]
    locked = ["--user", "65532", "--cap-drop", "ALL", "--read-only", "--security-opt", "no-new-privileges"]
    if docker("image", "inspect", A.PEBBLE).returncode: must("pull", "-q", "--platform", "linux/amd64", A.PEBBLE)
    try:
        must("network", "create", "--internal", tag)
        for v in vols.values(): must("volume", "create", v)
        r = py("files", extra=everything)
        if r.returncode: raise SystemExit("FAIL files: " + r.stdout)
        must("run", "-d", "--name", peb, "--network", tag, "--network-alias", "pebble", "-e", "PEBBLE_VA_NOSLEEP=1", "-e", "PEBBLE_WFE_NONCEREJECT=20",
             "-e", "PEBBLE_AUTHZREUSE=0", *mount("config", "/config", True), A.PEBBLE, "-config", "/config/pebble.json")
        must("run", "-d", "--name", web, "--network", tag, *(x for n in NAMES for x in ("--network-alias", n)), *locked,
             "--sysctl", "net.ipv4.ip_unprivileged_port_start=80", *mount("srv", "/srv", True), *mount("config", "/config", True), "-v", f"{port80}:/port80:ro", image, "/port80")
        time.sleep(1)
        run = ["--network", tag, *locked, *mount("srv", "/srv"), *mount("config", "/config", True), *mount("certs", "/certs"), "-v", f"{probe}:/tlsprobe:ro"]
        # Before any certificate, and without /certs/privkey.pem.
        must("run", "-d", "--name", srv, "--network", tag, "--network-alias", "server", *locked, *mount("srv", "/srv", True), *mount("config", "/config", True),
             *mount("certs", "/certs", True), "-v", f"{tlsweb}:/tlsweb:ro", image, "/tlsweb")
        must("run", "-d", "--name", eye, "--network", tag, *everything, "-v", f"{here}:/t:ro", image, "sleep", "600")
        served = lambda: json.loads(docker("exec", eye, "python3", "-B", "/t/certs_pebble.py", "served").stdout or "{}")
        until(served, lambda s: s.get("by.example.org"), 10)
        early = served()
        must("run", "-d", "--name", prog, *run, image, "bash", "-c", "exec /tlsprobe < /config/question")
        # The program that is released, at the same time as the rest: it shares nothing with it.
        real = lambda conf: docker("run", "--rm", "--network", tag, *locked, "--tmpfs", "/srv/acme:mode=1777", "--tmpfs", "/certs:mode=1777", "-v", f"{certs}:/certs-program:ro", "-e", "CONF=" + conf,
                                   "--tmpfs", "/config:mode=1777", image, "bash", "-c", 'printf "%s" "$CONF" > /config/rattle.conf; timeout 8 /certs-program; echo "exit $?"').stdout
        cases = (
            ("the released program looks for Let's Encrypt, and says when it cannot find it", TOP + SITES, "at reaching the authority: lookup; next try in 60 minutes", 124),
            ("no terms", TOP.replace("acme_terms accepted\n", "") + SITES, "rattle.conf:3: acme: needs a line acme_terms accepted", 27),
            ("no authority", TOP.replace("acme letsencrypt-staging\n", "") + SITES, "cert auto: needs a line acme letsencrypt", 27),
            ("no acme_webroot", TOP.replace("acme_webroot /srv/acme\n", "") + SITES, "acme: needs an acme_webroot", 27),
            ("a site that serves the keys", TOP + "host a.example.com\nroot /certs\ncert auto\n", "cert auto: a site serves the folder of the keys", 27),
            ("a name with *", TOP + "host *.example.com\nroot /srv/www\ncert auto\n", "rattle.conf:9: cert auto: not for a name with *", 27),
            ("a folder that cannot be made", TOP + "acme_folder /nowhere/acme\n" + SITES, "/nowhere/acme cannot be made", 29),
            ("no cert auto", TOP, "nothing to do", 0))
        said = {}
        def released():
            for what, conf, _, _ in cases: said[what] = real(conf)
            # Name servers that never answer, so that it is in the middle of an attempt when it is asked to stop.
            docker("run", "-d", "--name", busy, "--dns", "192.0.2.1", *locked, "--tmpfs", "/srv/acme:mode=1777", "--tmpfs", "/certs:mode=1777", "-v", f"{certs}:/certs-program:ro",
                   "-e", "CONF=" + TOP + SITES, "--tmpfs", "/config:mode=1777", image, "bash", "-c", 'printf "%s" "$CONF" > /config/rattle.conf; exec /certs-program')
            time.sleep(2); before = docker("logs", busy).stdout; t = time.time(); docker("stop", "-t", "10", busy)
            said[busy] = (before, time.time() - t, docker("inspect", "-f", "{{.State.ExitCode}}", busy).stdout.strip())
        side = threading.Thread(target=released); side.start()
        check("the server starts without a certificate, and answers for the site that has one", early.get("by.example.org", ["", ""])[1] == "by.example.org\n", early)
        check("a name whose certificate is not there yet gets no answer", early["example.com"] is None and early["shop.example.net"] is None, early)
        look = lambda: json.loads(py("look", extra=everything).stdout or "{}")
        log = lambda: docker("logs", prog).stdout
        first = until(lambda: look(), lambda s: s and all(s["sites"][n]["good"] for n in ("example.com", "shop.example.net")) and "elsewhere" in log(), 45)
        first = look()  # again: the last attempt may have ended after that look
        check("both sites get a certificate for their names and their key, with a chain", first and all(first["sites"][n]["good"] for n in ("example.com", "shop.example.net")), (first, log()))
        check("only the program's user may read them", first["modes"] == ["0o600"], first["modes"])
        check("the challenges are taken away", first["tokens"] == [], first["tokens"])
        check("nothing half-written stays", first["left"] == [], first["left"])
        t = log()
        check("a name that leads nowhere: one line, and an hour's wait", t.count("elsewhere.example.org: no certificate, at the check of a name") == 1 and "next try in 60 minutes" in t, t)
        check("a line for each certificate", t.count(": a new certificate, until ") >= 2, t)
        # A restart finds what is there.
        docker("restart", "-t", "0", prog); time.sleep(4)
        again = look()
        check("after a restart the same account", again["account"] == first["account"], "")
        check("after a restart the same certificates", all(again["sites"][n]["crt"] == first["sites"][n]["crt"] for n in ("example.com", "shop.example.net")), "")
        new = until(look, lambda s: all(s["sites"][n]["good"] and s["sites"][n]["crt"] != first["sites"][n]["crt"] for n in ("example.com", "shop.example.net")), LIFE)
        check("both are renewed in time, each with a new key", all(new["sites"][n]["good"] and new["sites"][n]["key"] != first["sites"][n]["key"] for n in ("example.com", "shop.example.net")), (new, log()))
        check("no key is in what the program writes", not any(k and k in log().replace("\n", "") for s in (first, new) for k in s["secrets"]), "")
        check("a site with a cert folder is left alone", new["by"] == first["by"] and sorted(first["by"]) == ["fullchain.pem", "privkey.pem"], new["by"])
        # The server looks once a minute, so what it has now may be the one before.
        got = until(served, lambda s: docker("logs", srv).stdout.count("tlsweb: new certificates") >= 2
                    and all(s[n] and s[n][0] != first["sites"][n]["der"] for n in ("example.com", "shop.example.net")), 135)
        check("the server takes the first certificates and the renewed ones without a restart", docker("logs", srv).stdout.count("tlsweb: new certificates") >= 2
              and all(got[n] and got[n][0] != first["sites"][n]["der"] for n in ("example.com", "shop.example.net")), (got, docker("logs", srv).stdout))
        check("each site answers under each of its names", all(got[n] and got[n][1] == n.removeprefix("www.") + "\n" for n in NAMES), got)
        check("a name of no site gets no answer, nor does a client that names none", got["unknown.example.org"] is None and got[""] is None, got)
        # Files that do not belong together, as a copy by hand could leave them.
        t = time.time(); docker("stop", "-t", "10", prog); t = time.time() - t
        check("asked to stop, it ends at once with status 0", t < 5 and docker("inspect", "-f", "{{.State.ExitCode}}", prog).stdout.strip() == "0", t)
        hup = lambda: (docker("kill", "-s", "HUP", srv), time.sleep(2))
        hup(); held = served()
        docker("exec", eye, "sh", "-c", f"cp {BASE}/example.com/example.com.crt /tmp/c && cat {BASE}/shop.example.net/shop.example.net.crt > {BASE}/example.com/example.com.crt")
        hup(); kept = served()
        check("a certificate that is not for the key: the old one stays, and one line says so", kept == held and kept["example.com"]
              and docker("logs", srv).stdout.endswith("do not belong together\ntlsweb: the old certificates stay\n"), (held, kept, docker("logs", srv).stdout))
        docker("exec", eye, "sh", "-c", f"cat /tmp/c > {BASE}/example.com/example.com.crt; rm {BASE}/shop.example.net/shop.example.net.key")
        hup(); kept = served()
        check("a key that is gone: the old pair stays", kept == held and docker("logs", srv).stdout.endswith("the old certificates stay\n"), (held, kept))
        side.join()
        check("also in the middle of an attempt", said[busy][0] == "" and said[busy][1] < 5 and said[busy][2] == "0", said[busy])
        for what, _, line, code in cases: check(f"{what}: exit {code}", line in said[what] and f"exit {code}" in said[what], said[what])
        if KEEP: open(KEEP, "w").write(log() + "\n==\n" + docker("logs", srv).stdout + "\n==\n" + docker("logs", peb).stdout)
        print("result:", "FAIL" if A.fail else "PASS")
    finally:
        for c in names: docker("rm", "-f", c)
        for v in vols.values(): docker("volume", "rm", "-f", v)
        docker("network", "rm", tag)
    return A.fail


def until(get, ok, seconds):
    end = time.time() + seconds
    while True:
        s = get()
        if ok(s) or time.time() > end: return s
        time.sleep(1)


def files():
    import acme_pebble as P
    from certs384 import R, root
    P.CONF = TOP + SITES
    P.files()
    c = json.load(open("/config/pebble.json"))
    c["pebble"]["profiles"] = {"default": {"description": "short", "validityPeriod": LIFE}}
    json.dump(c, open("/config/pebble.json", "w"))
    with open("/config/question", "w") as f:
        f.write(" ".join(["certs"] + [w.hex() for w in (R[2:], root.point, b"https://pebble:14000/dir", bytes([1]))]) + "\n")
    for d, t in (("example", "example.com"), ("shop", "shop.example.net"), ("by", "by.example.org")):
        os.makedirs(f"/srv/www/{d}", exist_ok=True)
        with open(f"/srv/www/{d}/index.html", "w") as f: f.write(t + "\n")
    os.makedirs("/certs/by")
    ssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256", "-out", "/certs/by/privkey.pem")
    ssl("req", "-x509", "-new", "-key", "/certs/by/privkey.pem", "-days", "2", "-subj", "/CN=by.example.org", "-out", "/certs/by/fullchain.pem")
    for f in ("privkey.pem", "fullchain.pem"): os.chown("/certs/by/" + f, 65532, 65532)
    for d in ("/certs", "/srv/acme", "/srv/acme/.well-known", "/srv/acme/.well-known/acme-challenge"): os.chown(d, 65532, 65532)


def digest(pem):
    import hashlib, ssl as S
    end = "-----END CERTIFICATE-----"
    return hashlib.sha256(S.PEM_cert_to_DER_cert(pem[:pem.index(end) + len(end)])).hexdigest() if end in pem else None


def served():
    """What the server answers for each name: its certificate and the page; None if it gives no answer."""
    import hashlib, socket, ssl as S
    o = {}
    for n in [*NAMES, "by.example.org", "unknown.example.org", ""]:
        c = S.create_default_context(); c.check_hostname = False; c.verify_mode = S.CERT_NONE
        o[n] = None
        try:
            with c.wrap_socket(socket.create_connection(("server", 8443), timeout=5), server_hostname=n or None) as t:
                der = t.getpeercert(True)
                t.sendall(f"GET / HTTP/1.1\r\nHost: {n or 'example.com'}\r\nConnection: close\r\n\r\n".encode())
                b = b""
                while d := t.recv(65536): b += d
            o[n] = [hashlib.sha256(der).hexdigest(), b.partition(b"\r\n\r\n")[2].decode()]
        except OSError: pass
    print(json.dumps(o))


def look():
    read = lambda p: open(p).read() if os.path.exists(p) else ""
    o = {"sites": {}, "modes": set(), "tokens": os.listdir("/srv/acme/.well-known/acme-challenge"), "left": [], "secrets": [], "by": os.listdir("/certs/by") if os.path.exists("/certs/by") else []}
    for d, _, fs in os.walk("/certs/acme"):
        for f in fs:
            o["modes"].add(oct(stat.S_IMODE(os.stat(f"{d}/{f}").st_mode)))
            if f.endswith(".new"): o["left"].append(f)
    for n, want in (("example.com", NAMES[:2]), ("shop.example.net", NAMES[2:])):
        k, c = read(f"{BASE}/{n}/{n}.key"), read(f"{BASE}/{n}/{n}.crt")
        good = False
        if k and c:
            t = ssl("x509", "-noout", "-text", "-pubkey", data=c.encode()).stdout.decode()
            pub = ssl("pkey", "-pubout", data=k.encode()).stdout.decode()
            good = "BEGIN PUBLIC" in pub and pub in t and sorted(re.findall(r"DNS:([^,\s]+)", t)) == sorted(want) and c.count("BEGIN CERT") >= 2
        o["sites"][n] = {"good": good, "key": k[60:120], "crt": c[-200:] + c[100:300], "der": digest(c)}
        o["secrets"].append(k.replace("\n", "")[75:115])
    o["account"] = read(f"{BASE}/_account/_account.key")[60:120]
    o["secrets"].append(read(f"{BASE}/_account/_account.key").replace("\n", "")[75:115])
    o["modes"] = sorted(o["modes"])
    print(json.dumps(o))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] == "files": files()
    elif a[0] == "look": look()
    elif a[0] == "served": served()
    else: sys.exit(host(*(os.path.abspath(p) for p in a[:4]), a[4] if len(a) > 4 else A.CHECK))
