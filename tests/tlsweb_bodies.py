"""tlsweb and request bodies (BODIES-PLAN.md): every method's content is read before the reply, so a
kept-alive connection stays in step (RFC 9112 6.3, 9.3); smuggling attempts close it; 100 (Continue) only
when the content will be read, 417 otherwise (RFC 9110 10.1.1); a body trickled too slowly is cut (D8).

Run like tests/tlsweb_hosts.py, in a Linux container with a P-256 key and certificate in /certs:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_bodies.py /t/out/tlsweb
"""
import re, socket, ssl, subprocess, sys, threading, time

srv = subprocess.Popen([sys.argv[1]])
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE


def connect():
    for _ in range(100):
        try:
            s = socket.create_connection(("127.0.0.1", 8443), timeout=10); break
        except OSError: time.sleep(.05)
    return ctx.wrap_socket(s, server_hostname="localhost")


def rest(t, limit=10):
    """Everything until the server closes (close_notify or EOF)."""
    out, end = b"", time.time() + limit
    t.settimeout(limit)
    while time.time() < end:
        try: d = t.recv(65536)
        except (ssl.SSLError, OSError): break
        if not d: break
        out += d
    return out


def ask(req):
    with connect() as t:
        t.sendall(req)
        return rest(t)


def codes(r):
    return b"|".join(re.findall(rb"HTTP/1\.1 ([0-9]{3}) ", r))


H = b"Host: localhost\r\n"
get_close = b"GET / HTTP/1.1\r\n" + H + b"Connection: close\r\n\r\n"
fails = 0


def check(name, ok, detail=b""):
    global fails
    print("PASS" if ok else "FAIL", name, "" if ok else detail[:300])
    fails += 0 if ok else 1


def m(meth, more=b""):
    return meth + b" / HTTP/1.1\r\n" + H + more


chunked = b"Transfer-Encoding: chunked\r\n\r\n5;a=b\r\nhello\r\n3\r\nabc\r\n0\r\nX-Trailer: 1\r\n\r\n"

# Every method's body is read and dropped: the next request on the connection is answered as itself.
for meth in (b"POST", b"PUT", b"PATCH", b"DELETE", b"TRACE"):
    r = ask(m(meth, b"Content-Length: 11\r\n\r\nhello world") + get_close)
    check(meth.decode() + " Content-Length body, then GET", codes(r) == b"405|200" and b"Allow: GET, HEAD, OPTIONS\r\n" in r, r)
    r = ask(m(meth, chunked) + get_close)
    check(meth.decode() + " chunked body with extension and trailer, then GET", codes(r) == b"405|200", r)
r = ask(m(b"OPTIONS", b"Content-Length: 4\r\n\r\nGET ") + get_close)
check("OPTIONS body that looks like a request line, then GET", codes(r) == b"204|200", r)
r = ask(m(b"POST", b"Content-Length: 3\r\nContent-Length: 3\r\n\r\nabc") + get_close)
check("equal Content-Length lines frame the body (RFC 9110 8.6)", codes(r) == b"405|200", r)
r = ask(m(b"POST", b"Content-Length: 2, 2\r\n\r\nab") + get_close)
check("equal Content-Length list frames the body", codes(r) == b"405|200", r)
body = b"GET /x HTTP/1.1\r\n" + H + b"\r\n"
r = ask(m(b"POST", b"Content-Length: %d\r\n\r\n" % len(body)) + body + get_close)
check("a request inside a body is content, never a request", codes(r) == b"405|200", r)
r = ask(m(b"POST", b"Transfer-Encoding: chunked\r\n\r\n%x\r\n" % len(body)) + body + b"\r\n0\r\n\r\n" + get_close)
check("a request inside a chunk is content, never a request", codes(r) == b"405|200", r)
r = ask(m(b"BREW", b"Content-Length: 2\r\n\r\nhi") + get_close)
check("extension method with a body: 501, then close", codes(r) == b"501", r)
r = ask(m(b"POST", b"Content-Length: 1\r\n\r\nx") + m(b"PUT", b"Content-Length: 1\r\n\r\ny") + m(b"DELETE", b"\r\n") + get_close)
check("pipelined POST, PUT, DELETE, GET in one write", codes(r) == b"405|405|405|200", r)

# Smuggling: ambiguous framing gets 400 and the connection closes, so nothing after it is read as a request.
smuggled = b"GET /x HTTP/1.1\r\n" + H + b"\r\n"
for name, head in [
    ("Content-Length and Transfer-Encoding", b"Content-Length: 5\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n"),
    ("Transfer-Encoding and Content-Length", b"Transfer-Encoding: chunked\r\nContent-Length: 5\r\n\r\n0\r\n\r\n"),
    ("two different Content-Length", b"Content-Length: 5\r\nContent-Length: 0\r\n\r\nhello"),
    ("Content-Length list that differs", b"Content-Length: 0, 5\r\n\r\nhello"),
    ("Content-Length with a sign", b"Content-Length: +5\r\n\r\nhello"),
    ("obfuscated chunked", b"Transfer-Encoding: xchunked\r\n\r\n0\r\n\r\n"),
    ("chunked, then identity", b"Transfer-Encoding: chunked, identity\r\n\r\n0\r\n\r\n"),
    ("Transfer-Encoding twice", b"Transfer-Encoding: chunked\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n"),
    ("space before the colon", b"Transfer-Encoding : chunked\r\n\r\n0\r\n\r\n"),
    ("chunk size not hex", b"Transfer-Encoding: chunked\r\n\r\ng\r\n\r\n"),
    ("chunk size with a bare LF", b"Transfer-Encoding: chunked\r\n\r\n0\n\r\n"),
    ("chunk data longer than its size", b"Transfer-Encoding: chunked\r\n\r\n1\r\nab\r\n0\r\n\r\n"),
]:
    r = ask(m(b"POST", head) + smuggled)
    check("smuggling, " + name + ": one 400, then close", codes(r) == b"400", r)
r = ask(m(b"POST", b"Transfer-Encoding: gzip, chunked\r\n\r\n0\r\n\r\n") + smuggled)
check("coding before chunked: one 501, then close", codes(r) == b"501", r)

# Limits.
r = ask(m(b"POST", b"Content-Length: 16385\r\n\r\n") + smuggled)
check("Content-Length over the limit: 413 at once, then close", codes(r) == b"413", r)
r = ask(m(b"POST", b"Transfer-Encoding: chunked\r\n\r\n1" + b"0" * 20 + b"\r\n") + b"a" * 16384)
check("chunk size past 64 bits: 413, then close", codes(r) == b"413", r)
r = ask(m(b"POST", b"Content-Length: 16384\r\n\r\n") + b"a" * 16384 + get_close)
check("a body of exactly the limit is read, then GET", codes(r) == b"405|200", r)

# Expect (RFC 9110 10.1.1).
with connect() as t:
    t.sendall(m(b"POST", b"Content-Length: 5\r\nExpect: 100-continue\r\n\r\n"))
    t.settimeout(5)
    first = t.recv(65536)
    t.sendall(b"hello" + get_close)
    r = first + rest(t)
check("100-continue: 100 before the content, then 405 and GET", first == b"HTTP/1.1 100 Continue\r\n\r\n" and codes(r) == b"100|405|200", r)
with connect() as t:
    t.sendall(m(b"POST", b"Transfer-Encoding: chunked\r\nExpect: 100-continue\r\n\r\n"))
    t.settimeout(5)
    first = t.recv(65536)
    t.sendall(b"2\r\nhi\r\n0\r\n\r\n" + get_close)
    r = first + rest(t)
check("100-continue on chunked: 100, then 405 and GET", first == b"HTTP/1.1 100 Continue\r\n\r\n" and codes(r) == b"100|405|200", r)
r = ask(m(b"POST", b"Content-Length: 0\r\nExpect: 100-continue\r\n\r\n") + get_close)
check("100-continue with no content: no 100, 405 then GET", codes(r) == b"405|200", r)
r = ask(m(b"POST", b"Content-Length: 20000\r\nExpect: 100-continue\r\n\r\n"))
check("100-continue over the limit: 413 at once, no 100", codes(r) == b"413", r)
r = ask(m(b"GET", b"Expect: 100-continue\r\n\r\n") + get_close)
check("100-continue on GET without content: no 100, 200 then 200", codes(r) == b"200|200", r)
r = ask(m(b"POST", b"Content-Length: 2\r\nExpect: something-else\r\n\r\nhi") + smuggled)
check("other expectation: 417, then close", codes(r) == b"417" and r.endswith(b"Expect: 100-continue.\n"), r)
r = ask(b"POST / HTTP/1.0\r\nContent-Length: 2\r\nExpect: something-else\r\n\r\nhi")
check("HTTP/1.0 ignores Expect", codes(r) == b"405", r)

# Slow clients (D8), all at the same time: one byte every 5 s keeps a connection busy, but a handshake or a
# request must be whole within 30 s, the TLS record that carries it included.
def hello_bytes():
    i, o = ssl.MemoryBIO(), ssl.MemoryBIO()
    try: ctx.wrap_bio(i, o, server_hostname="localhost").do_handshake()
    except ssl.SSLWantReadError: pass
    return o.read()


def raw():
    return socket.create_connection(("127.0.0.1", 8443), timeout=10)


class Tap:
    """TLS over a socket, with the records we send in hand."""
    def __init__(self):
        self.s, self.i, self.o = raw(), ssl.MemoryBIO(), ssl.MemoryBIO()
        self.t = ctx.wrap_bio(self.i, self.o, server_hostname="localhost")

    def step(self, f):
        while True:
            try: r = f()
            except ssl.SSLWantReadError:
                self.s.sendall(self.o.read()); self.i.write(self.s.recv(65536)); continue
            return r

    def shake(self, finish=True):
        while True:
            try: self.t.do_handshake(); break
            except ssl.SSLWantReadError: self.s.sendall(self.o.read()); self.i.write(self.s.recv(65536))
        last = self.o.read()
        if finish: self.s.sendall(last)
        return last

    def record(self, b):
        self.t.write(b); return self.o.read()


def drip(s, data, out, name, gap=5):
    """data byte by byte; when the server closed, and what it sent before."""
    start, got, n = time.time(), b"", 0
    s.settimeout(.5)
    while time.time() - start < 60:
        try: s.sendall(data[n:n + 1]); n += 1
        except OSError: out[name] = (time.time() - start, got); return
        end = time.time() + gap
        while time.time() < end:
            try: d = s.recv(65536)
            except socket.timeout: continue
            except OSError: d = b""
            if not d: out[name] = (time.time() - start, got); return
            got += d
    out[name] = (None, got)


out = {}
body = connect(); body.sendall(m(b"POST", b"Content-Length: 100\r\n\r\n"))
fin = Tap(); last = fin.shake(finish=False)
rec = Tap(); rec.shake()
again = Tap(); again.shake(); again.s.sendall(again.record(m(b"GET", b"\r\n")))
again.i.write(again.s.recv(65536)); first = again.step(lambda: again.t.read(65536))
idle = raw()
work = [(body, b"x" * 100, "body"), (raw(), hello_bytes(), "hello"), (fin.s, last, "finished"),
        (rec.s, rec.record(get_close), "record"), (again.s, again.record(get_close), "next record")]
ts = [threading.Thread(target=drip, args=(s, d, out, n)) for s, d, n in work]
ts.append(threading.Thread(target=drip, args=(idle, b"", out, "silent")))
[t.start() for t in ts]
time.sleep(12); r = ask(get_close)
check("another client is served meanwhile", codes(r) == b"200", r)
[t.join() for t in ts]
at, got = out["body"]
check("slow body: closed within 30 s (and the sweep) of the head, without a reply",
      at is not None and 25 <= at <= 45 and codes(got) == b"", b"%r %r" % (at, got))
for n in ("hello", "finished", "record", "next record"):
    at, got = out[n]
    check("slow %s: closed within 30 s (and the sweep)" % n, at is not None and 25 <= at <= 45, b"%r %r" % (at, got[:80]))
at, got = out["silent"]
check("no byte at all: closed after 10 s", at is not None and 9 <= at <= 14, b"%r" % at)
check("a kept-alive connection was answered first", first.startswith(b"HTTP/1.1 200"), first)

srv.kill()
raise SystemExit(fails)
