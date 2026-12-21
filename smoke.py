"""Run inside the private Linux container after the proved build succeeds."""
import os
import re
import socket
import struct
import subprocess
import sys
import time

request = b"GET / HTTP/1.1\r\nHost: 127.0.0.1:8080\r\n\r\n"
head200 = (b"HTTP/1.1 200 OK\r\nCache-Control: no-cache\r\nContent-Type: text/html\r\nContent-Length: 15\r\nETag: \"rattle-1\"\r\n"
           b"Last-Modified: Sun, 20 Dec 2026 00:00:00 GMT\r\nAccept-Ranges: bytes\r\nConnection: close\r\n\r\n")
success = head200 + b"<h1>Rattle</h1>"
r204 = b"HTTP/1.1 204 No Content\r\nCache-Control: no-store\r\nAllow: GET, HEAD, OPTIONS\r\nConnection: close\r\n\r\n"


# Every reply carries Date (RFC 9110 6.6.1) right after its status line, as an IMF-fixdate.
date_line = re.compile(rb"(HTTP/1\.1 [0-9]{3} [^\r\n]*\r\n)Date: (Mon|Tue|Wed|Thu|Fri|Sat|Sun), [0-9]{2} "
                       rb"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) [0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2} GMT\r\n")


def undate(reply):
    """The reply without its Date line, which must be there."""
    m = date_line.match(reply)
    if not m:
        raise AssertionError(("no Date", reply))
    return m.group(1) + reply[m.end():]


def error(code, reason, text, allow=False):
    """An error reply: its head (the HEAD form) and the head with its explanation."""
    head = b"HTTP/1.1 " + code + b" " + reason + b"\r\nCache-Control: no-store\r\n"
    if allow:
        head += b"Allow: GET, HEAD, OPTIONS\r\n"
    head += b"Content-Type: text/plain\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % len(text)
    return head, head + text


h400, reject = error(b"400", b"Bad Request", b"Malformed request: it breaks HTTP/1.1 syntax or framing. Do not repeat it unchanged.\n")
h404, r404 = error(b"404", b"Not Found", b"Not found: this server has only the page at /.\n")
h405, r405 = error(b"405", b"Method Not Allowed", b"Method not allowed: this resource takes GET, HEAD and OPTIONS.\n", allow=True)
h501, r501 = error(b"501", b"Not Implemented", b"Not implemented: this server does not know that method or transfer coding.\n")
h413, r413 = error(b"413", b"Content Too Large", b"Content too large: a request body may take 16384 bytes.\n")
h414, r414 = error(b"414", b"URI Too Long", b"Request target too long: the request head may take 8192 bytes.\n")
h431, r431 = error(b"431", b"Request Header Fields Too Large", b"Header fields too large: the request head may take 8192 bytes.\n")
h505, r505 = error(b"505", b"HTTP Version Not Supported", b"HTTP version not supported: this server speaks HTTP/1.1 and HTTP/1.0.\n")
h421, r421 = error(b"421", b"Misdirected Request", b"Misdirected request: this server does not answer for that host or scheme on this connection.\n")


def check(label, chunks, expected):
    with subprocess.Popen([sys.argv[1]]) as proc:
        try:
            for _ in range(150):
                if proc.poll() is not None:
                    raise RuntimeError(f"server exited before accept ({proc.returncode})")
                try:
                    client = socket.create_connection(("127.0.0.1", 8080), timeout=5)
                    break
                except ConnectionRefusedError:
                    time.sleep(.02)
            else:
                raise TimeoutError("no loopback listener")
            with client:
                for part in chunks:
                    client.sendall(part)
                    if len(chunks) > 1:
                        time.sleep(.01)
                client.shutdown(socket.SHUT_WR)
                with client.makefile("rb") as reader:
                    reply = reader.read(1024)
            if undate(reply) != expected or proc.wait(timeout=5) != 0:
                raise AssertionError((label, reply, proc.returncode))
            if b"strict-transport-security" in reply.lower():
                raise AssertionError((label, "HSTS over plain HTTP (RFC 6797 7.2)", reply))
            print("PASS", label)
        finally:
            if proc.poll() is None:
                proc.kill()


check("root", [request], success)
check("fragmented", [request[:2], request[2:-1], request[-1:]], success)
for name, data, expected in [
    ("post", request.replace(b"GET", b"POST"), r405),
    ("other path", request.replace(b"/ ", b"/admin "), r404),
    ("http/1.0", request.replace(b"1.1\r", b"1.0\r"), success),
    ("http/1.0 without host", b"GET / HTTP/1.0\r\n\r\n", success),
    ("http/2.0", request.replace(b"1.1\r", b"2.0\r"), r505),
    ("missing host", b"GET / HTTP/1.1\r\n\r\n", reject),
    ("duplicate host", request[:-2] + b"Host: example.org\r\n\r\n", reject),
    ("length", request[:-2] + b"Content-Length: 1\r\n\r\n", reject),
    ("transfer coding cut short", request[:-2] + b"Transfer-Encoding: chunked\r\n\r\n", reject),
    ("content-length body", request[:-2] + b"Content-Length: 5\r\n\r\nhello", success),
    ("content-length zero", request[:-2] + b"Content-Length: 0\r\n\r\n", success),
    ("post with body", request.replace(b"GET", b"POST")[:-2] + b"Content-Length: 3\r\n\r\nabc", r405),
    ("content-length list", request[:-2] + b"Content-Length: 3, 3\r\n\r\nabc", success),
    ("content-length twice", request[:-2] + b"Content-Length: 3\r\nContent-Length: 3\r\n\r\nabc", success),
    ("content-length list differs", request[:-2] + b"Content-Length: 3, 4\r\n\r\nabcd", reject),
    ("content-length twice differs", request[:-2] + b"Content-Length: 3\r\nContent-Length: 4\r\n\r\nabcd", reject),
    ("content-length sign", request[:-2] + b"Content-Length: +3\r\n\r\n", reject),
    ("content-length too large", request[:-2] + b"Content-Length: 16385\r\n\r\n", r413),
    ("content-length huge", request[:-2] + b"Content-Length: 99999999999999999999\r\n\r\n", r413),
    ("chunked", request[:-2] + b"Transfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n0\r\n\r\n", success),
    ("chunked upper", request[:-2] + b"transfer-encoding: CHUNKED\r\n\r\nA\r\n0123456789\r\n0\r\n\r\n", success),
    ("chunked ext and trailer", request[:-2] + b"Transfer-Encoding: chunked\r\n\r\n3 ; a = \"x\\\"y\" ;b\r\nabc\r\n000;z=1\r\nX-T: 1\r\n\r\n", success),
    ("chunked data with CRLF", request[:-2] + b"Transfer-Encoding: chunked\r\n\r\n4\r\n\r\n\r\n\r\n0\r\n\r\n", success),
    ("chunked short data", request[:-2] + b"Transfer-Encoding: chunked\r\n\r\n5\r\nhelloX", reject),
    ("chunked bad size", request[:-2] + b"Transfer-Encoding: chunked\r\n\r\nx\r\n", reject),
    ("chunked bare LF", request[:-2] + b"Transfer-Encoding: chunked\r\n\r\n5\n", reject),
    ("chunked bad ext", request[:-2] + b"Transfer-Encoding: chunked\r\n\r\n5;\r\n", reject),
    ("chunked bad trailer", request[:-2] + b"Transfer-Encoding: chunked\r\n\r\n0\r\nbad trailer\r\n", reject),
    ("chunked over limit", request[:-2] + b"Transfer-Encoding: chunked\r\n\r\n4001\r\n" + b"a" * (16384 - 6), r413),
    ("gzip then chunked", request[:-2] + b"Transfer-Encoding: gzip, chunked\r\n\r\n", r501),
    ("chunked not last", request[:-2] + b"Transfer-Encoding: chunked, gzip\r\n\r\n", reject),
    ("chunked after empty element", request[:-2] + b"Transfer-Encoding: , chunked\r\n\r\n0\r\n\r\n", success),
    ("chunked before empty element", request[:-2] + b"Transfer-Encoding: chunked,\r\n\r\n0\r\n\r\n", success),
    ("chunked among empty elements", request[:-2] + b"Transfer-Encoding: ,, chunked , ,\r\n\r\n1\r\nx\r\n0\r\n\r\n", success),
    ("gzip, empty, chunked", request[:-2] + b"Transfer-Encoding: gzip, ,chunked\r\n\r\n", r501),
    ("only empty elements", request[:-2] + b"Transfer-Encoding: , ,\r\n\r\n", reject),
    ("chunked, empty, gzip", request[:-2] + b"Transfer-Encoding: chunked, , gzip\r\n\r\n", reject),
    ("transfer-encoding in 1.0", b"GET / HTTP/1.0\r\nTransfer-Encoding: chunked\r\n\r\n", reject),
    ("both framings", request[:-2] + b"Content-Length: 0\r\nTransfer-Encoding: chunked\r\n\r\n", reject),
    ("body cut short", request[:-2] + b"Content-Length: 10\r\n\r\nabc", reject),
    ("truncated", request[:-1], reject),
    ("NUL", request.replace(b"GET", b"G\x00T"), reject),
    ("head", request.replace(b"GET", b"HEAD"), head200),
    ("head, other path", request.replace(b"GET /", b"HEAD /x"), h404),
    ("head, unknown version", request.replace(b"GET", b"HEAD").replace(b"1.1\r", b"2.0\r"), h505),
    ("head, missing host", b"HEAD / HTTP/1.1\r\n\r\n", h400),
    ("head that does not parse", b"\r\nHEAD  / HTTP/1.1\r\nHost: a\r\n\r\n", h400),
    ("not head, does not parse", b"HEADX  / HTTP/1.1\r\nHost: a\r\n\r\n", reject),
    ("options star", b"OPTIONS * HTTP/1.1\r\nHost: a\r\n\r\n", r204),
    ("star needs options", b"GET * HTTP/1.1\r\nHost: a\r\n\r\n", reject),
    ("unknown method", request.replace(b"GET", b"FOO"), r501),
    ("lower-case method", request.replace(b"GET", b"get"), r501),
    ("host case", request.replace(b"Host", b"hOsT"), success),
    ("invalid host", b"GET / HTTP/1.1\r\nHost: a b\r\n\r\n", reject),
    ("bad port", b"GET / HTTP/1.1\r\nHost: a:8x\r\n\r\n", reject),
    ("empty host", b"GET / HTTP/1.1\r\nHost:\r\n\r\n", success),
    ("pct target", request.replace(b"/ ", b"/%2F ", 1), r404),
    ("broken pct", request.replace(b"/ ", b"/%2 ", 1), reject),
    ("fragment", request.replace(b"/ ", b"/#x ", 1), reject),
    ("space before colon", request[:-2] + b"Accept : x\r\n\r\n", reject),
    ("obs-fold", request[:-2] + b"Accept: x\r\n y\r\n\r\n", reject),
    ("bare LF", b"GET / HTTP/1.1\nHost: a\n\n", reject),
    ("lower http", request.replace(b"HTTP/1.1", b"http/1.1"), reject),
    ("double space", request.replace(b"GET /", b"GET  /"), reject),
    ("leading empty line", b"\r\n" + request, success),
    ("leading bare LF", b"\n" + request, reject),
    ("leading empty lines", b"\r\n\r\n\r\n" + request, success),
    ("only empty lines then text", b"\r\n\r\nx\r\n\r\n", reject),
    ("early reply, unread body", request.replace(b"GET", b"POST")[:-2] + b"Content-Length: 5000\r\n\r\n" + b"x" * 5000, r405),
    ("too large, body sent", request[:-2] + b"Content-Length: 20000\r\n\r\n" + b"x" * 20000, r413),
    ("bad chunk, more sent", request[:-2] + b"Transfer-Encoding: chunked\r\n\r\nzz\r\n" + b"x" * 10000, reject),
    ("query", request.replace(b"/ ", b"/?q=1 ", 1), success),
    ("absolute-form", request.replace(b"/ ", b"http://example.org/ ", 1), success),
    ("absolute-form no path", request.replace(b"/ ", b"http://example.org:80 ", 1), success),
    ("https target over plaintext", request.replace(b"/ ", b"HTTPS://example.org:443 ", 1), r421),
    ("https target with path", request.replace(b"/ ", b"https://example.org/x ", 1), r421),
    ("https target, HEAD", request.replace(b"GET / ", b"HEAD https://example.org/ ", 1), h421),
    ("https target, bad framing", request.replace(b"/ ", b"https://example.org/ ", 1)[:-2] + b"Content-Length: 1, 2\r\n\r\n", reject),
    ("absolute-form other path", request.replace(b"/ ", b"http://example.org/x?y ", 1), r404),
    ("absolute-form other scheme", request.replace(b"/ ", b"ftp://example.org/ ", 1), reject),
    ("absolute-form no host", request.replace(b"/ ", b"http:///x ", 1), reject),
    ("absolute-form bad host", request.replace(b"/ ", b"http://a%zz/ ", 1), reject),
    ("absolute-form IPv6", request.replace(b"/ ", b"http://[::1]:80/ ", 1), success),
    ("connect", b"CONNECT example.org:443 HTTP/1.1\r\nHost: example.org:443\r\n\r\n", r405),
    ("connect needs port", b"CONNECT example.org HTTP/1.1\r\nHost: example.org\r\n\r\n", reject),
    ("connect origin-form", b"CONNECT / HTTP/1.1\r\nHost: a\r\n\r\n", reject),
    ("authority needs connect", b"GET example.org:443 HTTP/1.1\r\nHost: a\r\n\r\n", reject),
    ("ipv6 host", request.replace(b"127.0.0.1:8080", b"[2001:db8::1]:8080"), success),
    ("ipv4-mapped host", request.replace(b"127.0.0.1:8080", b"[::ffff:192.0.2.1]"), success),
    ("ipvfuture host", request.replace(b"127.0.0.1:8080", b"[v1.x:y]"), success),
    ("bad ipv6 host", request.replace(b"127.0.0.1:8080", b"[1:2:3:4:5:6:7:8:9]"), reject),
    ("bad ipv4 in ipv6", request.replace(b"127.0.0.1:8080", b"[::1.2.3.256]"), reject),
    ("double ::", request.replace(b"127.0.0.1:8080", b"[1::2::3]"), reject),
    ("unclosed bracket", request.replace(b"127.0.0.1:8080", b"[::1"), reject),
    ("options path", request.replace(b"GET", b"OPTIONS"), r204),
]:
    check(name, [data], expected)

# Same binary, optional persistent demo listener. Still only container loopback here.
with subprocess.Popen([sys.argv[1]], env={**os.environ, "RATTLE_DOCKER_DEMO": "1"}) as server:
    try:
        browser = request.replace(b":8080", b":18080")[:-2] + b"User-Agent: test\r\nAccept: */*\r\n\r\n"
        base = request.replace(b":8080", b":18080")
        def field(value):
            return base[:-2] + value + b"\r\n\r\n"
        maximum = field(b"Accept: " + b"a" * (8192 - len(field(b"Accept: "))))
        assert len(maximum) == 8192
        for name, data, expected in [
            ("demo first", browser, success),
            ("demo other port", request, success),
            ("demo folded header", browser[:-2] + b" more\r\n\r\n", reject),
            ("demo duplicate host", browser[:-2] + b"Host: test\r\n\r\n", reject),
            ("demo framing", browser[:-2] + b"Content-Length: 1\r\n\r\nx", success),
            ("demo chunked", browser[:-2] + b"Transfer-Encoding: chunked\r\n\r\n1\r\nx\r\n0\r\n\r\n", success),
            ("demo empty fields", base, success),
            ("demo max head", maximum, success),
            ("demo exhausted bound", b"x" * 8192, reject),
            ("demo long target", b"GET /" + b"a" * 8187, r414),
            ("demo long fields", base[:-2] + b"A: " + b"a" * (8192 - len(base) + 2 - 3), r431),
            ("demo long bad line", b"GET /\x01" + b"a" * 8186, reject),
            ("demo long line, second space", b"GET /a HTTP/1.1" + b"x" * (8192 - 15), reject),
            ("demo long after bad line", b"GET  / HTTP/1.1\r\n" + b"a" * (8192 - 17), reject),
            ("demo length conflict", field(b"Content-Length: 0\r\nTransfer-Encoding: chunked"), reject),
            ("demo embedded CR", field(b"Accept: a\rb"), reject),
            ("demo embedded LF", field(b"Accept: a\nb"), reject),
            ("demo bare LF", field(b"Accept: x\nAccept: y"), reject),
            ("demo tab", field(b"Accept: a\tb"), success),
            ("demo DEL", field(b"Accept: \x7f"), reject),
            ("demo obs-text", field(b"Accept: \x80"), success),
            ("demo printable boundary", field(b"Accept:  ~"), success),
            ("demo blank value", field(b"Accept: "), success),
            ("demo unknown", field(b"X-Misc: 1"), success),
            ("demo malformed name", field(b"Accept : value"), reject),
            ("demo no space", field(b"Accept:value"), success),
            ("demo wrong route", browser.replace(b"/ ", b"/admin "), r404),
            ("demo after errors", browser, success),
        ]:
            for _ in range(150):
                try:
                    sock = socket.create_connection(("127.0.0.1", 8080), timeout=5)
                    break
                except ConnectionRefusedError:
                    time.sleep(.02)
            else:
                raise TimeoutError("no demo listener")
            with sock, sock.makefile("rb") as reader:
                sock.sendall(data)
                answer = reader.read(2048)
            if undate(answer) != expected:
                raise AssertionError((name, answer))
            print("PASS", name)
        # Terminate one request mid-head with EOF, another with TCP reset.
        with socket.create_connection(("127.0.0.1", 8080), timeout=5) as conn:
            conn.sendall(browser[:-3])
            conn.shutdown(socket.SHUT_WR)
            with conn.makefile("rb") as reader:
                assert undate(reader.read(1024)) == reject
            print("PASS demo partial EOF")
        with socket.create_connection(("127.0.0.1", 8080), timeout=5) as conn:
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            conn.sendall(b"GET / HT")
        with socket.create_connection(("127.0.0.1", 8080), timeout=7) as conn:
            conn.sendall(b"GE")
            assert conn.recv(1) == b""
            print("PASS demo idle timeout")
        with socket.create_connection(("127.0.0.1", 8080), timeout=5) as conn:
            for part in (browser[:38], browser[38:39], browser[39:-2], browser[-2:]):
                conn.sendall(part)
                time.sleep(.01)
            with conn.makefile("rb") as reader:
                assert undate(reader.read(1024)) == success
            print("PASS demo fragmented after reset and timeout")
    finally:
        server.terminate()
