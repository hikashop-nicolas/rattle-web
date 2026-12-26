#!/usr/bin/env python3
"""The client's side of TLS 1.3 against servers on this machine: client_openssl.py TLSPROBE

TLSPROBE is out/tlsprobe (tools/tlsverdict.sh). One server is openssl's, through Python. The other is tests/tls13.py, which lies in
one place at a time; the client must then stop before it sends its request."""
import base64, os, socket, ssl, struct, subprocess, sys, tempfile, threading
from certs384 import *
import tls13
from tls13 import ALG as CV_ALG, VERSION, msg, plain, vec

probe = sys.argv[1]
bad = 0
CHAIN = [lf(), MIDDLE]
ROOTS = R[2:], root.point
ASK = b"GET / HTTP/1.1\r\nHost: acme.example.com\r\n\r\n"
FLIPS = int(os.environ.get("FLIPS", "40"))


def check(name, ok, note=""):
    global bad
    bad += not ok
    print(("PASS " if ok else "FAIL ") + name + (": " + note if note else ""), flush=True)


def listen():
    s = socket.create_server(("127.0.0.1", 0))
    s.settimeout(60)
    a = struct.pack("<H", 2) + struct.pack(">H", s.getsockname()[1]) + bytes([127, 0, 0, 1]) + bytes(8)
    return s, a


def fetch(addr, name=NAME, now=NOW, roots=ROOTS, ask=ASK):
    q = b" ".join([b"fetch"] + [w.hex().encode() for w in (addr, name, now.to_bytes(8, "big"), *roots, ask)]) + b"\n"
    out = subprocess.run([probe], input=q, stdout=subprocess.PIPE, timeout=120).stdout.split()
    return (out[0].decode(), out[1].decode() if out[0] == b"no" else bytes.fromhex(out[1].decode()) if len(out) > 1 else b"")


def beside(serve, wait=60, **k):
    """The client's answer, and what the server ended with, for a server on one connection."""
    s, a = listen()
    end = []

    def run():
        try:
            c, _ = s.accept()
            c.settimeout(wait)
            with c: serve(c)
            end.append("done")
        except Exception as e: end.append(f"{type(e).__name__}: {e}")
    t = threading.Thread(target=run)
    t.start()
    got = fetch(a, **k)
    t.join(90)
    s.close()
    return got, (end or ["still running"])[0]


# ---- openssl ----
def pem(kind, der): return f"-----BEGIN {kind}-----\n{base64.encodebytes(der).decode()}-----END {kind}-----\n"


def key_file(k):
    return pem("EC PRIVATE KEY", tlv(48, b"\2\1\1", tlv(4, k.d.to_bytes(48, "big")), tlv(160, bytes.fromhex("06052b81040022")), tlv(161, tlv(3, b"\0" + k.point))))


work = tempfile.TemporaryDirectory()
files = os.path.join(work.name, "chain.pem"), os.path.join(work.name, "key.pem")
with open(files[0], "w") as f: f.write("".join(pem("CERTIFICATE", c) for c in CHAIN))
with open(files[1], "w") as f: f.write(key_file(leaf))


def by_openssl(answer, close=True, tickets=2, least=ssl.TLSVersion.TLSv1_3, ciphers=None, groups=None):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(*files)
    ctx.minimum_version, ctx.num_tickets = least, tickets
    if groups: ctx.set_ecdh_curve(groups)
    seen = []

    def serve(c):
        with ctx.wrap_socket(c, server_side=True, do_handshake_on_connect=True) as t:
            q = b""
            while not q.endswith(b"\r\n\r\n"):
                d = t.recv(65536)
                if not d: raise EOFError
                q += d
            seen.append((t.version(), t.cipher()[0], q))
            t.sendall(answer)
            if close: t.unwrap()
            else: t.detach()
    return serve, seen


big = bytes(rnd.randrange(256) for _ in range(300000))
notes, ok = [], True
for name, answer, tickets in (("small", b"hello", 2), ("large", big, 2), ("no tickets", big[:20000], 0), ("one byte", b"x", 1)):
    serve, seen = by_openssl(answer, tickets=tickets)
    got, end = beside(serve)
    good = got == ("ok", answer) and end == "done" and seen == [("TLSv1.3", "TLS_AES_128_GCM_SHA256", ASK)]
    ok &= good
    if not good: notes.append(f"{name}: {got[0]} {got[1][:60]!r} {end}")
long = b"GET /" + b"a" * 60000 + b" HTTP/1.1\r\n\r\n"
serve, seen = by_openssl(b"long")
got, end = beside(serve, ask=long)
if not (got == ("ok", b"long") and seen and seen[0][2] == long): ok = False; notes.append(f"long: {got} {end}")
check("openssl as the server: answers of 1 to 300000 bytes and a request of 60000 come through", ok, "; ".join(notes))

serve, seen = by_openssl(b"part", close=False)
got, end = beside(serve)
check("openssl ends without close_notify: the answer is marked as cut", got == ("cut", b"part"), f"{got}")

refused, wrong = 0, []
cases = {
    "another name": dict(name=b"other.example.com"),
    "too late": dict(now=20290101000000),
    "too early": dict(now=20200101000000),
    "another root's key": dict(roots=(R[2:], other.point)),
    "another root's name": dict(roots=(M[2:], root.point)),
}
for name, k in cases.items():
    serve, seen = by_openssl(b"hello")
    got, end = beside(serve, **k)
    if got == ("no", "proof") and not seen: refused += 1
    else: wrong.append(f"{name}: {got} {seen}")
serve, seen = by_openssl(b"hello", groups="secp384r1")
got, end = beside(serve)
if got[0] == "no" and not seen: refused += 1
else: wrong.append(f"another group: {got}")
check(f"openssl with {refused} things that are not as asked: refused, and no request is sent", not wrong, "; ".join(wrong))


# ---- A server that lies ----
def by_liar(chain=CHAIN, key=leaf, h="sha384", **o):
    return lambda c: tls13.serve(c, chain, lambda t: key.sig(t, h), **o)


def key_first(v, k): return k + v


GOOD = {
    "as it should be": {},
    "key_share before supported_versions": dict(sh_exts=key_first),
    "messages in pieces of 100 bytes": dict(size=100),
    "messages in pieces of 7 bytes, padded": dict(size=7 * 16, pad=33),
    "records padded": dict(pad=500),
    "a change_cipher_spec": dict(ccs=plain(20, b"\1")),
    "server_name answered": dict(ee=vec(b"\0\0\0\0")),
    "server_name and supported_groups answered": dict(ee=vec(b"\0\0\0\0\0\x0a\0\4\0\2\0\x1d")),
    "a ticket before the answer": dict(answer=lambda q: [(22, msg(4, bytes(20)), 0), (23, q, 0), (21, b"\1\0", 0)]),
    "the answer in many pieces, padded": dict(answer=lambda q: [(23, bytes([b]), 5) for b in q] + [(21, b"\1\0", 0)]),
    "empty records": dict(answer=lambda q: [(23, b"", 0), (23, b"", 9), (23, q, 0), (21, b"\1\0", 0)]),
}
wrong = []
for name, o in GOOD.items():
    got, end = beside(by_liar(**o))
    if got != ("ok", ASK) or end != "done": wrong.append(f"{name}: {got} {end}")
check(f"our own server, right in {len(GOOD)} ways: accepted", not wrong, "; ".join(wrong))


def flip(i): return lambda b: b[:i] + bytes([b[i] ^ 1]) + b[i + 1:]


HRR = bytes.fromhex("cf21ad74e59a6111be1d8c021e65b891c2a211167abb8c5e079e09e2c8a8339c")
BAD = {
    # ServerHello
    "TLS_CHACHA20_POLY1305_SHA256, not offered": dict(suite=b"\x13\3"),
    "TLS_AES_256_GCM_SHA384, not offered": dict(suite=b"\x13\2"),
    "a session id": dict(sid=b"\x20" + bytes(32)),
    "a hello of another version": dict(sh_exts=lambda v, k: b"\0\x2b\0\2\3\3" + k),
    "no supported_versions": dict(sh_exts=lambda v, k: k),
    "no key_share": dict(sh_exts=lambda v, k: v),
    "supported_versions twice": dict(sh_exts=lambda v, k: v + v + k),
    "a third extension": dict(sh_exts=lambda v, k: v + k + b"\0\x29\0\2\0\0"),
    "a key of another group": dict(sh_exts=lambda v, k: v + k[:5] + b"\x17" + k[6:]),
    "HelloRetryRequest": dict(random=HRR, sh_exts=lambda v, k: v + b"\0\x33\0\2\0\x1d"),
    "a byte after the hello": dict(sh=lambda m: m + b"\0"),
    "a hello of another type": dict(sh=lambda m: b"\1" + m[1:]),
    "the key 0": dict(share=bytes(32)),
    "the key 1": dict(share=b"\1" + bytes(31)),
    "an alert in clear": dict(before=plain(21, b"\2\x28")),
    # EncryptedExtensions
    "ALPN, not asked for": dict(ee=vec(b"\0\x10\0\5\0\3\2h2")),
    "early_data": dict(ee=vec(b"\0\x2a\0\0")),
    "extensions with a wrong length": dict(ee=b"\0\1"),
    "three extensions": dict(ee=vec(b"\0\0\0\0" * 3)),
    # Certificate
    "no certificate": dict(chain=[]),
    "a context": dict(context=b"\1x"),
    "an extension in Certificate": dict(cert_ext=b"\0\4\0\5\0\0"),
    "the certificate of the authority": dict(chain=[MIDDLE], key=mid),
    "a chain in the wrong order": dict(chain=[MIDDLE, CHAIN[0]]),
    "a chain without its middle": dict(chain=CHAIN[:1]),
    "eleven certificates": dict(chain=CHAIN + [MIDDLE] * 9),
    "a certificate signed by another": dict(chain=[lf(by=other), MIDDLE]),
    "CertificateRequest": dict(request=msg(13, b"\0" + vec(b"\0\x0d\0\4\0\2\5\3"))),
    # CertificateVerify
    "a signature of another key": dict(key=other),
    "a signature over SHA-256": dict(h="sha256"),
    "a signature named ecdsa_secp256r1_sha256": dict(cv=lambda g: b"\4\3" + vec(g)),
    "a signature named rsa_pss_rsae_sha256": dict(cv=lambda g: b"\x08\4" + vec(g)),
    "a signature as a client": dict(signed=lambda t: b" " * 64 + b"TLS 1.3, client CertificateVerify\0" + tls13.h256(t)),
    "a signature over another transcript": dict(signed=lambda t: b" " * 64 + b"TLS 1.3, server CertificateVerify\0" + tls13.h256(t[1:])),
    "a signature with a wrong bit": dict(cv=lambda g: CV_ALG + vec(g[:-1] + bytes([g[-1] ^ 1]))),
    "a signature with a byte after it": dict(cv=lambda g: CV_ALG + vec(g + b"\0")),
    "a signature with a wrong length": dict(cv=lambda g: CV_ALG + vec(g) + b"\0"),
    "an empty signature": dict(cv=lambda g: CV_ALG + vec(b"")),
    # Finished
    "Finished with a wrong bit": dict(fin=flip(0)),
    "Finished with a wrong last bit": dict(fin=lambda v: v[:-1] + bytes([v[-1] ^ 128])),
    "Finished too short": dict(fin=lambda v: v[:31]),
    "Finished too long": dict(fin=lambda v: v + b"\0"),
    "Finished empty": dict(fin=lambda v: b""),
    # The order of the messages
    "no EncryptedExtensions": dict(order=lambda e, c, v, f: c + v + f + f),
    "no Certificate": dict(order=lambda e, c, v, f: e + v + f + f),
    "no Certificate and no CertificateVerify": dict(order=lambda e, c, v, f: e + f + f + f),
    "no CertificateVerify": dict(order=lambda e, c, v, f: e + c + f + f),
    "CertificateVerify first": dict(order=lambda e, c, v, f: e + v + c + f),
    "Finished before CertificateVerify": dict(order=lambda e, c, v, f: e + c + f + v),
    "a ticket in the same record": dict(more=msg(4, bytes(20))),
    "messages as application data": dict(inner=23),
}
# The step that must refuse it: the hello, the records of the flight, or the proof that they carry.
def why(o): return "alert" if "before" in o else "flight" if "inner" in o else "hello" if set(o) & {"suite", "sid", "sh_exts", "sh", "share"} else "proof"


wrong = []
for name, o in BAD.items():
    got, end = beside(by_liar(**o))
    if got != ("no", why(o)) or end == "done": wrong.append(f"{name}: {got[0]} {got[1][:40]!r} {end}")
check(f"our own server with one lie in its handshake, {len(BAD)} kinds: refused, and no request is sent", not wrong, "; ".join(wrong))

wrong = []
for i in range(FLIPS):
    where = rnd.random(), rnd.randrange(8)

    def damage(*m):
        b = bytearray(b"".join(m))
        b[int(where[0] * len(b))] ^= 1 << where[1]
        return bytes(b)
    got, end = beside(by_liar(order=damage), wait=3)
    if got[0] != "no" or end == "done": wrong.append(f"{where}: {got[0]} {end}")
check(f"our own server with one bit of its flight changed under the keys, {FLIPS} times: refused", not wrong, "; ".join(wrong))

AFTER = {
    "a key update": [(22, msg(24, b"\0"), 0)],
    "a request for a certificate": [(22, msg(13, b"\0\0\0"), 0)],
    "a fatal alert": [(21, b"\2\x28", 0)],
    "a warning that does not end": [(21, b"\1\x5a", 0)],
    "only padding": [(0, b"", 40)],
    "a change_cipher_spec under the keys": [(20, b"\1", 0)],
    "forty tickets": [(22, msg(4, bytes(20)), 0)] * 40,
    "nothing more": [],
}
wrong = []
for name, r in AFTER.items():
    got, end = beside(by_liar(answer=lambda q, r=r: [(23, b"first", 0)] + r, wait=False))
    if got != ("cut", b"first"): wrong.append(f"{name}: {got} {end}")
check(f"after the first piece of an answer, {len(AFTER)} ends that are not close_notify: the answer is marked as cut", not wrong, "; ".join(wrong))

work.cleanup()
print("result: " + ("FAIL" if bad else "PASS"))
sys.exit(bad > 0)
