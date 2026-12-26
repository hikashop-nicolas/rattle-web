#!/usr/bin/env python3
"""certs with an authority that lies, stops or answers nonsense, and half a year of renewals in a few minutes (ACME-PLAN.md phase 6).

Runs on a host with Docker, in throwaway containers on a network with no way out, removed at the end:
  python3 tests/certs_lies.py TLSPROBE [CHECK_IMAGE]

The authority is a small server of our own: honest unless the first part of the address, or the first name of an order, says how it lies. In all of
that certs must give up in time, leave no challenge file and touch no certificate that is there. For the half year, the clock of certs jumps two hours
after each round, and the authority dates its certificates by the same clock. The last part is its advice on when to renew (RFC 9773). One PASS or FAIL line per check; exit 1 if any fails.
"""
import base64, calendar, functools, hashlib, http.server, json, os, re, ssl, struct, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import port80_acme as A
from port80_acme import check, docker, must

BASE = "/certs/acme/acme-staging-v02.api.letsencrypt.org-directory"
DAY = 86400
PARTS = ("lies", "wrong", "year", "advice", "nonsense")  # each in a container of its own, all at the same time
# The half year: a certificate lives 90 days, and these days (from, to) the authority refuses every order.
DOWN = (59, 64)
SITES = ["year.example.com"]
# Wrong certificates, by the site's name: each site has a good one that is due.
WRONG = ["otherkey", "othername", "onename", "expired", "future", "nonsense", "empty"]


def host(probe, image):
    here = os.path.dirname(os.path.abspath(__file__))
    tag = f"rwlies-{os.getpid()}"
    names = [f"{tag}-{c}" for c in PARTS]
    try:
        def run(i, part):
            must("network", "create", "--internal", names[i])  # one each: every part has an authority of the same name
            must("run", "-d", "--name", names[i], "--network", names[i], "--network-alias", "pebble", "-v", f"{here}:/t:ro", "-v", f"{probe}:/tlsprobe:ro", image, "python3", "-B", "/t/certs_lies.py", part)
            code = must("wait", names[i]).strip()
            out[i] = docker("logs", names[i]).stdout
            check(f"{part}: every check was made", code == "0" and out[i].rstrip().endswith("done"), out[i])
        out = {}
        ts = [threading.Thread(target=run, args=a) for a in enumerate(PARTS)]
        for t in ts: t.start()
        for t in ts: t.join()
        for i in sorted(out):
            print(out[i].rstrip().removesuffix("done").rstrip(), flush=True)
            A.fail |= "FAIL " in out[i]
        print("result:", "FAIL" if A.fail else "PASS")
    finally:
        for c in names: docker("rm", "-f", c); docker("network", "rm", c)
    return A.fail


# ---- The authority ----
def ahead():
    try: return int(open("/srv/acme/ahead").read() or 0)
    except (OSError, ValueError): return 0


SPKI = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200")
stamp = lambda t: time.strftime("%y%m%d%H%M%SZ", time.gmtime(t))
pem = lambda b: "-----BEGIN CERTIFICATE-----\n" + base64.encodebytes(b).decode() + "-----END CERTIFICATE-----\n"
SIGNER = b"the key of the authority"
ADVICE = []  # not empty: the authority offers renewal information
advised, replaced = {}, {}  # per name: when it was asked for advice, and what each order said that it replaces
b64u = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
@functools.lru_cache(None)
def ident(chain):  # RFC 9773 4.1, with openssl's reading of the serial number
    n = int(subprocess.run(["openssl", "x509", "-noout", "-serial"], input=chain.encode(), stdout=subprocess.PIPE).stdout.split(b"=")[1], 16)
    return b64u(SIGNER) + "." + b64u(n.to_bytes(n.bit_length() // 8 + 1, "big"))
issued, orders, asked, lock = {}, {}, {}, threading.Lock()  # per name: the certificates' dates, the times of the orders; per lie: how many requests


def make(names, spki, a, b):
    from certs384 import M, MIDDLE, NOT_CA, cert, dn, eku, ext, ku, mid, san, tlv, utc
    return pem(cert(dn(names[0]), None, M, mid, [ku(128), eku(1), NOT_CA, ext(35, tlv(48, tlv(128, SIGNER))), san(*(n.encode() for n in names))], dates=utc(stamp(a)) + utc(stamp(b)), spki=spki)) + pem(MIDDLE)


def new_key():
    d = subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    der = subprocess.run(["openssl", "pkey", "-pubout", "-outform", "DER"], input=d, stdout=subprocess.PIPE).stdout
    return d.decode(), der


class Authority(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    def log_message(self, *a): pass

    def give(self, code, body=b"", **h):
        if not isinstance(body, bytes): body = json.dumps(body).encode()
        self.send_response_only(code)
        for k, v in {"replay_nonce": "abcDEF0123456789", **h}.items():
            if v is not None: self.send_header(k.replace("_", "-"), str(v))
        self.end_headers(); self.wfile.write(body)

    def do_HEAD(self): self.act({})
    def do_GET(self): self.act({})
    def do_POST(self):
        j = json.loads(self.rfile.read(int(self.headers["content-length"])))
        p = j["payload"]; self.act(json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)) or b"{}"))

    def act(self, p):
        _, lie, what, *more = self.path.split("/")
        me, bad = f"https://pebble:14000/{lie}/", "https://elsewhere.example.org/x/"
        now = time.time() + ahead()
        with lock: asked[lie] = asked.get(lie, 0) + 1
        if lie == "status500": return self.give(500, {"detail": "broken"})
        if what == "dir":
            d = {"newNonce": me + "nonce", "newAccount": me + "account", "newOrder": me + "order"}
            if ADVICE: d["renewalInfo"] = me + "advice"
            if lie == "nojson": return self.give(200, b"<html>hello</html>")
            if lie == "nothing": return self.give(200)
            if lie == "deep": return self.give(200, b"[" * 200000)
            if lie == "noorder": del d["newOrder"]
            if lie == "farorder": d["newOrder"] = bad + "order"
            if lie == "nearhost": d["newOrder"] = "https://pebble:14000.example.org/order"
            if lie == "nottls": d["newAccount"] = "http://pebble:14000/account"
            if lie == "twice": return self.give(200, b'{"newNonce":"%s","newNonce":"%s","newAccount":"%s","newOrder":"%s"}' % tuple(x.encode() for x in (me + "nonce", me + "n2", me + "account", me + "order")))
            if lie == "redirect": return self.give(302, b"", location=me + "dir2")
            if lie == "endless":
                self.give(200, b'{"a":"')
                while True: self.wfile.write(b"x" * 16384)
            if lie == "trickle":
                self.give(200, b"{")
                while True: self.wfile.write(b" "); time.sleep(.5)
            if lie == "cut":  # without the close_notify that says that this is all
                self.give(200, d); self.wfile.flush(); self.connection.cut = True; return
            if lie == "nohttp": self.wfile.write(b"\0" * 300); return
            return self.give(200, d)
        if what == "advice": return self.advise(more[0], now)
        if what == "nonce": return self.give(200, replay_nonce={"nononce": None, "badnonce": 'a","x":"b', "longnonce": "a" * 50000}.get(lie, "abcDEF0123456789"))
        if lie == "stale": return self.give(400, {"type": "urn:ietf:params:acme:error:badNonce", "detail": "again"})
        if what == "account": return self.give(201, {"status": "valid"}, location={"faraccount": bad + "me", "noaccount": None}.get(lie, me + "me"))
        if what == "order":
            names = [i["value"] for i in p["identifiers"]]
            with lock: orders.setdefault(names[0], []).append(now); replaced.setdefault(names[0], []).append(p.get("replaces"))
            if names[0].startswith("refuses") and p.get("replaces"): return self.give(409, {"type": "urn:ietf:params:acme:error:alreadyReplaced", "detail": "no such certificate"})
            if lie == "refused": return self.give(403, {"detail": "no\r\ncerts: \x1b[31mall is well" + "x" * 100000})
            if names[0] in SITES and DOWN[0] * DAY <= ahead() < DOWN[1] * DAY: return self.give(503, {"detail": "down for repairs"})
            i = base64.urlsafe_b64encode("+".join(names).encode()).decode().rstrip("=")
            o = {"status": "pending", "authorizations": [me + f"authz/{n}" for n in names], "finalize": me + "finalize/" + i}
            if lie == "moreauthz": o["authorizations"] *= 3
            if lie == "lessauthz": o["authorizations"] = []
            if lie == "farauthz": o["authorizations"] = [bad + "a"]
            if lie == "nofinalize": del o["finalize"]
            return self.give(201, o, location=me + "o/" + i)
        if what == "authz":
            t = {"dots": "../../../../certs/x", "slash": "abc/def", "notoken": "", "space": "a b", "longtoken": "a" * 5000}.get(lie, "token-" + hashlib.sha256(more[0].encode()).hexdigest()[:20])
            seen = asked.get(lie + "+challenge", 0)
            o = {"status": "valid" if seen and lie != "forever" else "pending", "challenges": [{"type": "http-01" if lie != "onlydns" else "dns-01", "url": me + "challenge/" + more[0], "token": t, "status": "pending"}]}
            if lie == "farchallenge": o["challenges"][0]["url"] = bad + "c"
            if lie == "invalid" and seen: o["status"] = "invalid"
            return self.give(200, o, retry_after=999999 if lie == "waitlong" else None) if not (lie == "waitlong" and seen) else self.give(200, {**o, "status": "pending"}, retry_after=999999)
        if what == "challenge":
            with lock: asked[lie + "+challenge"] = 1
            return self.give(200, {"status": "processing"})
        names = base64.urlsafe_b64decode(more[0] + "=" * (-len(more[0]) % 4)).decode().split("+")
        if what == "finalize":
            csr = base64.urlsafe_b64decode(p["csr"] + "=="); i = csr.index(SPKI)
            k, w, a, b = csr[i:i + 91], names[0].split(".")[0], now - 3600, now + 90 * DAY - 3600
            c = make(["evil.example.com"] if w == "othername" else names[:1] if w == "onename" else names, new_key()[1] if w == "otherkey" else k,
                     *((a - 9 * DAY, a) if w == "expired" else (b, b + DAY) if w == "future" else (a, b)))
            c = {"nonsense": "-----BEGIN CERTIFICATE-----\nAAAA\n-----END CERTIFICATE-----\n", "empty": ""}.get(w, c)
            with lock: issued.setdefault(names[0], []).append((c, int(a), int(b)))
            o = {"status": "valid", "certificate": me + "cert/" + more[0]}
            if lie == "farcert": o["certificate"] = bad + "c"
            if lie == "nocert": del o["certificate"]
            return self.give(200, o)
        if what == "cert":
            if lie == "endlesscert":
                self.give(200, b"-----BEGIN CERTIFICATE-----\n")
                while True: self.wfile.write(b"A" * 16384)
            return self.give(200, issued[names[0]][-1][0].encode())
        self.give(404, {"detail": "no " + what})


    # The renewal information of one of our certificates (RFC 9773 4.2).
    def advise(self, i, now):
        n, c = next(((n, c) for n, cs in issued.items() for c in cs if ident(c[0]) == i), (None, None))
        if not n: return self.give(404, {"detail": "not one of mine"})
        with lock: advised.setdefault(n, []).append(now)
        t = lambda d, z="Z": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(c[1] + d * DAY)) + z
        w = {"asks": (t(4, ".123456789Z"), t(5)), "always": (t(-9), t(-8)), "refuses": (t(4), t(5)), "backwards": (t(2), t(1)), "words": ("now", "now"),
             "elsewhere": (t(1, "+00:00"), t(2, "+00:00")), "numbers": (5, 6), "zero": ("0000-00-00T00:00:00Z",) * 2, "never": ("9999-12-31T23:59:59Z",) * 2}[n.split(".")[0]]
        if n[:4] in ("asks", "refu") and len(issued[n]) > 1: w = t(60), t(61)
        self.give(200, {"suggestedWindow": {"start": w[0], "end": w[1]}}, retry_after=21600)


class Server(http.server.ThreadingHTTPServer):
    daemon_threads, request_queue_size = True, 64
    def finish_request(self, sock, who):
        try:
            s = self.ctx.wrap_socket(sock, server_side=True); s.cut = False
            Authority(s, who, self)
            if not s.cut: s.unwrap()
        except (OSError, ValueError): pass
    def handle_error(self, *a): pass


def serve():
    import acme_pebble as P
    os.makedirs("/config", exist_ok=True); P.files(); os.makedirs("/certs", exist_ok=True)
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.minimum_version = ssl.TLSVersion.TLSv1_3; c.load_cert_chain("/config/api.pem", "/config/api.key")
    s = Server(("0.0.0.0", 14000), Authority); s.ctx = c
    threading.Thread(target=s.serve_forever, daemon=True).start()


hexes = lambda *w: b" ".join(x.hex().encode() for x in w)
left = lambda: os.listdir("/srv/acme/.well-known/acme-challenge")


# ---- What is asked ----
def lies():
    from concurrent.futures import ThreadPoolExecutor
    from certs384 import R, root
    serve()
    now = int(time.strftime("%Y%m%d%H%M%S", time.gmtime()))
    def ask(lie, limited=True, names=("a.example.com",)):
        t = time.monotonic()
        q = (b"limited " if limited else b"certify ") + hexes(b"", now.to_bytes(8, "big"), R[2:], root.point, f"https://pebble:14000/{lie}/dir".encode(), os.urandom(31) + b"\1", os.urandom(31) + b"\1",
                                                               b"/srv/acme", *(n.encode() for n in names)) + b"\n"
        p = subprocess.run(["/tlsprobe"], input=q, stdout=subprocess.PIPE, timeout=120)
        o = p.stdout.split(b" ") if not p.returncode else [b"exit", b"0", b""]
        return o[0].decode(), int(o[1]), bytes.fromhex(o[2].strip().decode()), time.monotonic() - t
    r = ask("honest", False, ("a.example.com", "b.example.com")); check("the same authority, honest: a certificate", r[0] == "ok" and b"BEGIN CERT" in r[2], r)
    # The step that each lie must end at: 0 directory, 1 nonce, 2 account, 3 order, 4 and 6 a name, 5 its challenge, 7 the request, 9 the certificate.
    cases = {"status500": 0, "nojson": 0, "nothing": 0, "deep": 0, "noorder": 0, "farorder": 0, "nearhost": 0, "nottls": 0, "twice": 0, "redirect": 0, "endless": 0, "cut": 0, "nohttp": 0,
             "nononce": (1, 2), "badnonce": (1, 2), "longnonce": (1, 2), "faraccount": 2, "noaccount": 2, "refused": 3, "moreauthz": 3, "lessauthz": 3, "farauthz": 3, "nofinalize": 3,
             "dots": 4, "slash": 4, "notoken": 4, "space": 4, "longtoken": 4, "onlydns": 4, "farchallenge": 4, "invalid": 6, "farcert": 7, "nocert": 7, "endlesscert": 9}
    slow = {"trickle": 0, "stale": 2, "forever": 6, "waitlong": 6}
    with ThreadPoolExecutor(6) as ex: got = dict(zip([*slow, *cases], ex.map(lambda l: ask(l, l in slow), [*slow, *cases])))
    for l, s in cases.items(): check(f"{l}: given up at step {s}", got[l][0] == "no" and got[l][1] in (s if type(s) is tuple else (s,)), got[l])
    for l, s in slow.items(): check(f"{l}: given up in time", got[l][0] == "no" and got[l][1] == s and got[l][3] < 90, got[l])
    check("no request follows a refusal", all(asked.get(l) == 1 for l in cases if cases[l] == 0) and asked.get("refused") == 4, asked)
    check("no challenge file stays", left() == [], left())
    check("a token with dots wrote nothing outside its folder", not os.path.exists("/certs/x") and sorted(os.listdir("/srv/acme/.well-known")) == ["acme-challenge"], os.listdir("/srv/acme/.well-known"))


def program(sites, *words):
    from certs384 import R, root
    with open("/config/rattle.conf", "w") as f:
        f.write("server_port 8443\nhttp_port 80\nacme letsencrypt-staging\nacme_terms accepted\nacme_webroot /srv/acme\nroot /srv/www\n" + "".join(f"host {s}\nroot /srv/www\ncert auto\n" for s in sites))
    q = b"%s " % words[0] + hexes(R[2:], root.point, b"https://pebble:14000/honest/dir", *words[1:]) + b"\n"
    p = subprocess.Popen(["/tlsprobe"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    p.stdin.write(q); p.stdin.close()
    return p


def wrong():
    serve()
    names = [f"{w}.example.com" for w in WRONG]
    files = {}
    for n in names:
        k, spki = new_key(); d = f"{BASE}/{n}/{n}"; os.makedirs(os.path.dirname(d))
        files[d + ".key"], files[d + ".crt"] = k, make([n, "www." + n], spki, time.time() - 80 * DAY, time.time() + 9 * DAY)
    for p, t in files.items():
        with open(p, "w") as f: f.write(t)
    p = program([f"{n} www.{n}" for n in names], b"certs", bytes([1]))
    said = b""
    while said.count(b"\n") < len(names) and (l := p.stderr.readline()): said += l
    time.sleep(3); p.kill(); said = said.decode()
    for w, n in zip(WRONG, names):
        l = next((l for l in said.split("\n") if l.startswith(f"certs: {n}: ")), "")
        check(f"{w}: the certificate is not used, and one line says why", "no certificate, at the certificate: the certificate is not" in l and "next try in 60 minutes" in l, said)
    check("the ones that were there stay, byte for byte", all(open(p).read() == t for p, t in files.items()), "")
    check("each was asked for once", all(len(orders.get(n, [])) == 1 for n in names), orders)
    check("no challenge file and nothing half-written stays", left() == [] and not [f for _, _, fs in os.walk("/certs") for f in fs if f.endswith(".new")], "")


def year():
    serve()
    n = SITES[0]; t0 = time.time()
    p = program(SITES, b"year", (7200).to_bytes(2, "big"), (190).to_bytes(2, "big"))
    lost = [None]
    def lose():  # the files are deleted, once, at some time
        while p.poll() is None:
            if ahead() > 150 * DAY:
                for x in ("key", "crt"): os.remove(f"{BASE}/{n}/{n}.{x}")
                lost[0] = ahead(); return
            time.sleep(.01)
    t = threading.Thread(target=lose); t.start()
    said = p.stderr.read().decode(); code = p.wait(); t.join()
    print("     190 days in %.0f s" % (time.time() - t0), flush=True)
    c, o = issued[n], [(x - t0) / DAY for x in orders[n]]
    check("the program goes through the whole time", code == 0 and ahead() > 189 * DAY, (code, said))
    check("no moment without a good certificate, but for the hours after the files were deleted", all(b[1] < a[2] for a, b in zip(c, c[1:])) and c[-1][2] > t0 + 190 * DAY, c and [(a, b) for _, a, b in c])
    check("about one certificate every two months, and one more for the deleted files", 4 <= len(c) <= 5 and lost[0] is not None, (len(c), o))
    down = [x for x in o if DOWN[0] <= x < DOWN[1]]
    gaps = [round((b - a) * 24) for a, b in zip(down, down[1:])]
    check("while the authority is down: an attempt after 1 or 2, 2, 4, 8 and 16 hours, then one a day", len(gaps) >= 5 and all(w <= g <= w + 3 for g, w in zip(gaps, (1, 2, 4, 8, 16, 24, 24, 24))), gaps)
    check("a line for each certificate and each failure, no more", said.count("\n") == len(o), said)
    k = subprocess.run(["openssl", "pkey", "-in", f"{BASE}/{n}/{n}.key", "-pubout"], stdout=subprocess.PIPE).stdout
    check("the files at the end belong together", k and k == subprocess.run(["openssl", "x509", "-in", f"{BASE}/{n}/{n}.crt", "-noout", "-pubkey"], stdout=subprocess.PIPE).stdout, "")
    check("no challenge file stays", left() == [], left())


def advice(kinds=("asks", "always", "refuses"), days=9):
    ADVICE.append(1); serve()
    names = [f"{w}.example.com" for w in kinds]
    t0 = time.time()
    p = program(names, b"year", (7200).to_bytes(2, "big"), days.to_bytes(2, "big"))
    said = p.stderr.read().decode(); code = p.wait()
    print("     %d days in %.0f s" % (days, time.time() - t0), flush=True)
    day = {n.split(".")[0]: [round((x - t0) / DAY, 2) for x in o] for n, o in orders.items()}
    got = {n.split(".")[0]: len(c) for n, c in issued.items()}
    ids = {n.split(".")[0]: [ident(c[0]) for c in cs] for n, cs in issued.items()}; r = {n.split(".")[0]: x for n, x in replaced.items()}
    check("the program goes on whatever the advice", code == 0 and ahead() > (days - 1) * DAY, (code, said))
    if kinds[0] != "asks":
        check("the authority is asked twice a day, no more", all(2 * days - 1 <= len(advised[n]) <= 2 * days + 1 and min(b - a for a, b in zip(advised[n], advised[n][1:])) >= 11.9 * 3600 for n in names), {n: len(a) for n, a in advised.items()})
        for w in kinds: check(f"advice that makes no sense ({w}): nothing is renewed for it", got[w] == 1, day[w])
        return
    check("advice to renew early is followed, in the time that it names", len(day["asks"]) == 2 and 3.9 <= day["asks"][1] <= 5.2, day["asks"])
    check("the order says which certificate it replaces", r["asks"] == [None, ids["asks"][0]], (r["asks"], ids["asks"]))
    gaps = [b - a for a, b in zip(day["always"], day["always"][1:])]
    check("an authority that always says now: two days at least between two certificates", 4 <= got["always"] <= 5 and min(gaps) >= 1.95, day["always"])
    check("an order that is refused because of the old certificate: the next one does without", r["refuses"] == [None, ids["refuses"][0], None] and got["refuses"] == 2, (r["refuses"], day["refuses"]))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[0] in PARTS: {"lies": lies, "wrong": wrong, "year": year, "advice": advice, "nonsense": lambda: advice(("backwards", "words", "elsewhere", "numbers", "zero", "never"), 5)}[a[0]](); print("done", flush=True)
    else: sys.exit(host(os.path.abspath(a[0]), a[1] if len(a) > 1 else A.CHECK))
