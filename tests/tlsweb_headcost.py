"""What a request head of nearly 8192 bytes costs tlsweb, by shape: one event loop serves every connection,
so a field whose scan is quadratic lets one small request hold up all of them. The cost is the CPU time the
server took for the head (/proc/PID/schedstat; not the handshake, and not the network: a delayed ACK alone
adds 40 ms to the clock on the wall), against a head of the same size whose bytes are in a field nothing
reads, sent as one line or as many. The cheapest of several runs counts, so a busy machine does not fail
the test. Linear scans stay under 5 times the reference; the quadratic Expect scan of G1's first version
was at 100 to 260 times (BODIES-PLAN.md).

Run like tests/tlsweb_hosts.py, in a Linux container with a P-256 key and certificate in /certs:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_headcost.py /t/out/tlsweb
With --plain after the binary it speaks plain TCP on 8080, for the echo server out/garden.
"""
import socket, ssl, subprocess, sys, time

SIZE = 8100     # of the whole head; the limit is 8192
RUNS = 9
LIMIT = 8

plain = "--plain" in sys.argv[2:]
srv = subprocess.Popen([sys.argv[1]])
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE


def connect():
    for _ in range(100):
        try:
            s = socket.create_connection(("127.0.0.1", 8080 if plain else 8443), timeout=20); break
        except OSError: time.sleep(.05)
    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return s if plain else ctx.wrap_socket(s, server_hostname="localhost")


START = b"GET / HTTP/1.1\r\n"
HOST = b"Host: localhost\r\n"


def one(name, unit, first=b"", last=b"", host=HOST):
    """A head of SIZE bytes: one line of `name`, its value first + unit repeated + last."""
    room = SIZE - len(START + host + name + b": \r\n\r\n" + first + last)
    return START + host + name + b": " + first + unit * (room // len(unit)) + last + b"\r\n\r\n"


def many(line, host=HOST):
    """A head of about SIZE bytes: the same field line again and again."""
    return START + host + line * ((SIZE - len(START + host) - 2) // len(line)) + b"\r\n"


def cpu():
    """The server's CPU time so far, in ms, once it has gone back to waiting."""
    time.sleep(.002)
    # Once it sleeps: Linux adds up the time of a turn at its end.
    for _ in range(1000):
        if open("/proc/%d/stat" % srv.pid).read().rsplit(")", 1)[1].split()[0] == "S": break
        time.sleep(.001)
    with open("/proc/%d/schedstat" % srv.pid) as f:
        return int(f.read().split()[0]) / 1e6


def cost(head):
    """The least CPU time the server took for the head, in ms, and the reply's code."""
    best, code = None, b""
    for _ in range(RUNS):
        with connect() as t:
            before = cpu()
            t.sendall(head)
            r = t.recv(65536)
            ms = cpu() - before
        best = ms if best is None else min(best, ms)
        code = r[9:12]
    return best, code


LINE, LINES = "line", "lines"
E, CL, TE, H = b"Expect", b"Content-Length", b"Transfer-Encoding", b"Host"
sp = b" \t"
END = b"0\r\n\r\n"  # the content of a head that ends up chunked
cases = [  # name, reference, head, codes a reply may have
    ("Expect: one long member", LINE, one(E, b"x"), b"417"),
    ("Expect: a long parameter after 100-continue", LINE, one(E, b"x", b"100-continue;a="), b"417"),
    ("Expect: commas", LINE, one(E, b","), b"200"),
    ("Expect: short members", LINE, one(E, b"x,"), b"417"),
    ("Expect: 100-continue members", LINE, one(E, b"100-continue,"), b"200"),
    ("Expect: spaces inside a member", LINE, one(E, sp, b"x", b"y"), b"417"),
    ("Expect: a space between every two bytes", LINE, one(E, b"x "), b"417"),
    ("Expect: spaces between members", LINE, one(E, sp, b"100-continue,", b",100-continue"), b"200"),
    ("Expect: short lines", LINES, many(b"Expect:x\r\n"), b"417"),
    ("Expect: empty lines", LINES, many(b"Expect:\r\n"), b"200"),
    ("Expect: 100-continue lines", LINES, many(b"Expect:100-continue\r\n"), b"200"),
    ("Content-Length: one long number", LINE, one(CL, b"1"), b"413"),
    ("Content-Length: two long numbers", LINE, START + HOST + CL + b": " + b"1" * 4000 + b"," + b"1" * 4000 + b"\r\n\r\n", b"413"),
    ("Content-Length: commas", LINE, one(CL, b","), b"400"),
    ("Content-Length: short elements", LINE, one(CL, b"0,", b"", b"0"), b"200"),
    ("Content-Length: spaces before an element", LINE, one(CL, sp, b"0,", b"0"), b"200"),
    ("Content-Length: spaces inside an element", LINE, one(CL, sp, b"0", b"0"), b"400"),
    ("Content-Length: lines", LINES, many(b"Content-Length:0\r\n"), b"200"),
    ("Transfer-Encoding: one long member", LINE, one(TE, b"x"), b"400"),
    ("Transfer-Encoding: commas after chunked", LINE, one(TE, b",", b"chunked") + END, b"200"),
    ("Transfer-Encoding: commas before chunked", LINE, one(TE, b",", b"", b"chunked") + END, b"200"),
    ("Transfer-Encoding: short members", LINE, one(TE, b"x,", b"", b"chunked"), b"501"),
    ("Transfer-Encoding: spaces inside a member", LINE, one(TE, sp, b"x", b"y"), b"400"),
    ("Transfer-Encoding: spaces before chunked", LINE, one(TE, sp, b",", b"chunked") + END, b"200"),
    ("Transfer-Encoding: lines", LINES, many(b"Transfer-Encoding:chunked\r\n"), b"400"),
    ("Host: one long name", LINE, one(H, b"x", host=b""), b"200 421"),
    ("Host: dots", LINE, one(H, b"x.", host=b""), b"200 421"),
    ("Host: percent escapes", LINE, one(H, b"%61", host=b""), b"200 421"),
    ("Host: a long port", LINE, one(H, b"1", b"localhost:", host=b""), b"200 421"),
    ("Host: commas", LINE, one(H, b",", host=b""), b"200 421"),
    ("Host: spaces inside", LINE, one(H, sp, b"x", b"y", host=b""), b"400"),
    ("Host: lines", LINES, many(b"Host:x\r\n", host=b""), b"400"),
]
# Fields read later, on the way to a reply; any reply will do.
for f in (b"Connection", b"Range", b"If-None-Match", b"If-Match", b"If-Modified-Since", b"If-Range", b"Accept-Encoding"):
    n = f.decode()
    cases += [(n + ": one long member", LINE, one(f, b"x"), b""), (n + ": commas", LINE, one(f, b","), b""),
              (n + ": short members", LINE, one(f, b"x,"), b""), (n + ": spaces inside", LINE, one(f, sp, b"x", b"y"), b""),
              (n + ": lines", LINES, many(f + b":x\r\n"), b"")]
cases += [("Range: many ranges", LINE, one(b"Range", b"0-0,", b"bytes=", b"0-0"), b""),
          ("Range: long numbers", LINE, one(b"Range", b"1", b"bytes=0-"), b""),
          ("If-None-Match: many tags", LINE, one(b"If-None-Match", b'"x",', b"", b'"x"'), b""),
          ("If-None-Match: one long tag", LINE, one(b"If-None-Match", b"x", b'"', b'"'), b""),
          ("a long target", LINE, START.replace(b"/ ", b"/" + b"a" * 7900 + b" ") + HOST + b"\r\n", b""),
          ("a target of slashes and dots", LINE, START.replace(b"/ ", b"/" + b"../" * 2600 + b" ") + HOST + b"\r\n", b""),
          ("a target of percent escapes", LINE, START.replace(b"/ ", b"/" + b"%2e" * 2600 + b" ") + HOST + b"\r\n", b""),
          ("a long query", LINE, START.replace(b"/ ", b"/?" + b"a" * 7900 + b" ") + HOST + b"\r\n", b"")]

fails = 0
connect().close()
ref = {LINE: one(b"X-Pad", b"x"), LINES: many(b"X:x\r\n")}
base = {}
for k, h in ref.items():
    base[k], code = cost(h)
    assert base[k] > 0, "no CPU time in /proc/PID/schedstat"
    print("reference, %s: %.2f ms, %s" % (k, base[k], code.decode()))
for name, k, head, want in cases:
    assert len(head) <= 8192, name  # content included
    ms, code = cost(head)
    ok = ms <= LIMIT * base[k] and code != b"" and (plain or not want or code in want.split())
    print("PASS" if ok else "FAIL", "%s: %.2f ms, %.1f times the reference, %s" % (name, ms, ms / base[k], code.decode()))
    fails += 0 if ok else 1
srv.kill()
sys.exit(1 if fails else 0)
