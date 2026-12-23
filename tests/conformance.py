"""RFC 9110/9112 cases named in conformance/requirements.md; run by check.sh after smoke.py.

Checks the status code, that the server closes, and properties every reply must have,
so that Phase 3's response changes only touch the expected codes, not these tests.
"""
import re
import socket
import subprocess
import sys
import time

host = b"Host: 127.0.0.1:8080\r\n"
request = b"GET / HTTP/1.1\r\n" + host + b"\r\n"
status_line = re.compile(rb"HTTP/1\.1 ([1-5][0-9][0-9]) [^\r\n]+\r\n")
# RFC 9110 5.6.7 IMF-fixdate, the form the server sends.
imf = rb"(Mon|Tue|Wed|Thu|Fri|Sat|Sun), [0-9]{2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) [0-9]{4} [0-2][0-9]:[0-5][0-9]:[0-6][0-9] GMT"
date_field = re.compile(rb"\r\nDate: (" + imf + rb")\r\n")
etag = b'"rattle-1"'
last_modified = b"Sun, 20 Dec 2026 00:00:00 GMT"


def exchange(data, half_close=True):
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
                client.sendall(data)
                if half_close:
                    client.shutdown(socket.SHUT_WR)
                else:
                    # Well under the server's 3 s receive timeout: the reply must not wait for it.
                    client.settimeout(1.5)
                with client.makefile("rb") as reader:
                    # read() returns at EOF: the server closed the connection.
                    reply = reader.read(65536)
            if proc.wait(timeout=5) != 0:
                raise AssertionError(("exit", proc.returncode))
            return reply
        finally:
            if proc.poll() is None:
                proc.kill()


def head_of(reply):
    end = reply.find(b"\r\n\r\n")
    assert end >= 0, reply
    return reply[:end + 4], reply[end + 4:]


def general(reply):
    """Properties of every reply (9112 4, 6.1, 9.3; 9110 8.6)."""
    head, _ = head_of(reply)
    m = status_line.match(head)
    assert m, head
    lines = head[:-4].split(b"\r\n")
    assert all(b"\r" not in l and b"\n" not in l for l in lines), head
    names = [l.split(b":", 1)[0].lower() for l in lines[1:]]
    assert b"transfer-encoding" not in names, head
    assert len(names) == len(set(names)), head
    code = int(m.group(1))
    assert code >= 200, head
    # 6.6.1: Date in every final reply, the first field, an IMF-fixdate.
    assert names[0] == b"date" and date_field.search(head), head
    if code in (204, 304):
        assert b"content-length" not in names, head
    else:
        assert b"content-length" in names, head
    assert b"Connection: close\r\n" in head, head
    return code


def case(label, data, code, extra=None, half_close=True):
    reply = exchange(data, half_close)
    got = general(reply)
    if got != code:
        raise AssertionError((label, reply))
    if extra is not None and not extra(reply):
        raise AssertionError((label, "extra", reply))
    print("PASS", label)
    return reply


def one_reply(reply):
    head, rest = head_of(reply)
    length = int(re.search(rb"Content-Length: ([0-9]+)\r\n", head).group(1))
    return len(rest) == length


case("whitespace after start-line", b"GET / HTTP/1.1\r\n " + host + b"\r\n", 400)
case("long method", request.replace(b"GET", b"GET" * 20), 501)
case("8000-octet target", b"GET /" + b"a" * 7999 + b" HTTP/1.1\r\n" + host + b"\r\n", 404)
case("higher minor version", request.replace(b"HTTP/1.1", b"HTTP/1.9"), 200)
case("raw characters in a query", request.replace(b"/ ", b"/?a[]=1|2\\3^4`{5} ", 1), 200)
case("raw bracket in a path", request.replace(b"/ ", b"/[?x ", 1), 400)
case("'#' in a query", request.replace(b"/ ", b"/?a#b ", 1), 400)
case("userinfo in absolute-form", request.replace(b"/ ", b"http://user@example.org/ ", 1), 400)
case("connect empty port", b"CONNECT example.org: HTTP/1.1\r\nHost: example.org:\r\n\r\n", 405)
chunked = request[:-2] + b"Transfer-Encoding: chunked\r\n\r\n"
case("huge chunk size", chunked + b"F" * 40 + b"\r\n" + b"a" * 16384, 413)
case("chunked with a parameter", request[:-2] + b"Transfer-Encoding: chunked;x=1\r\n\r\n", 400)
case("trailer not merged", chunked + b"1\r\nx\r\n0\r\nHost: other.example\r\n\r\n", 200)
case("connection close", request[:-2] + b"Connection: close\r\n\r\n", 200, one_reply)
case("nothing after close", request[:-2] + b"Connection: close\r\n\r\n" + request.replace(b"/ ", b"/x "), 200,
     lambda r: one_reply(r) and r.count(b"HTTP/1.1 ") == 1)
case("upgrade ignored", request[:-2] + b"Upgrade: h2c\r\nConnection: Upgrade, HTTP2-Settings\r\nHTTP2-Settings: AAMAAABkAAQAAP__\r\n\r\n", 200)
case("upgrade ignored in HTTP/1.0", b"GET / HTTP/1.0\r\nUpgrade: h2c\r\nConnection: Upgrade\r\n\r\n", 200)
case("expect in HTTP/1.0", b"GET / HTTP/1.0\r\nExpect: 100-continue\r\n\r\n", 200)
get = exchange(request)


def undated(head):
    return date_field.sub(b"\r\n", head, count=1)


case("HEAD fields equal GET fields", request.replace(b"GET", b"HEAD"), 200, lambda r: undated(r) == undated(head_of(get)[0]))


def explained(reply):
    """An error with a text/plain explanation, framed by its Content-Length (9110 15.5, 15.6)."""
    head, rest = head_of(reply)
    return one_reply(reply) and len(rest) > 0 and b"Content-Type: text/plain\r\n" in head


case("empty list element before chunked", chunked.replace(b": chunked", b": , chunked") + b"0\r\n\r\n", 200)
case("empty list element after chunked", chunked.replace(b": chunked", b": chunked,") + b"0\r\n\r\n", 200)
case("https target over plaintext", request.replace(b"/ ", b"https://example.org/ ", 1), 421, explained)
case("400 explained", b"GET / HTTP/1.1\r\n\r\n", 400, explained)
case("404 explained", request.replace(b"/ ", b"/x ", 1), 404, explained)
case("501 explained", request.replace(b"GET", b"BREW"), 501, explained)
case("505 names the versions", request.replace(b"HTTP/1.1", b"HTTP/2.0"), 505,
     lambda r: explained(r) and b"HTTP/1.1 and HTTP/1.0" in head_of(r)[1])
case("HEAD error without content", request.replace(b"GET /", b"HEAD /x"), 404,
     lambda r: head_of(r)[1] == b"" and b"Content-Length: 47\r\n" in head_of(r)[0])


# ---- Date, validators and conditional requests (RFC 9110 6.6.1, 8.8, 13) ----

def field(name, value):
    return request[:-2] + name + b": " + value + b"\r\n\r\n"


def has(reply, name, value):
    return (b"\r\n" + name + b": " + value + b"\r\n") in head_of(reply)[0]


def validators(reply):
    """200 carries the page's strong ETag and its Last-Modified (8.8.2, 8.8.3)."""
    return has(reply, b"ETag", etag) and has(reply, b"Last-Modified", last_modified)


def not_modified(reply):
    """304: no content, the ETag a 200 would carry, no Content-Length (15.4.5)."""
    head, rest = head_of(reply)
    return rest == b"" and has(reply, b"ETag", etag) and b"Last-Modified" not in head


def failed(reply):
    return explained(reply) and b"Precondition failed" in head_of(reply)[1]


def date_after_lm(reply):
    """The server's clock is past Last-Modified, so Date is not before it (8.8.2.1)."""
    import email.utils
    d = email.utils.parsedate_to_datetime(date_field.search(head_of(reply)[0]).group(1).decode())
    return d >= email.utils.parsedate_to_datetime(last_modified.decode())


case("Date on 200", request, 200, lambda r: validators(r) and date_after_lm(r))
case("Date on 400", b"GET / HTTP/1.1\r\n\r\n", 400)
case("Date on 501", request.replace(b"GET", b"BREW"), 501)
case("HEAD carries the validators", request.replace(b"GET", b"HEAD"), 200, validators)
case("If-None-Match strong", field(b"If-None-Match", etag), 304, not_modified)
case("If-None-Match weak compares weakly", field(b"If-None-Match", b'W/' + etag), 304, not_modified)
case("If-None-Match list", field(b"If-None-Match", b'"x", ' + etag), 304, not_modified)
case("If-None-Match star", field(b"If-None-Match", b"*"), 304, not_modified)
case("If-None-Match other", field(b"If-None-Match", b'"x"'), 200, validators)
case("If-None-Match malformed", field(b"If-None-Match", b'rattle-1'), 200)
case("If-None-Match on HEAD", field(b"If-None-Match", etag).replace(b"GET", b"HEAD"), 304, not_modified)
case("If-None-Match on two lines", request[:-2] + b'If-None-Match: "x"\r\nIf-None-Match: ' + etag + b"\r\n\r\n", 304)
case("If-Modified-Since equal", field(b"If-Modified-Since", last_modified), 304, not_modified)
case("If-Modified-Since rfc850", field(b"If-Modified-Since", b"Sunday, 20-Dec-26 00:00:00 GMT"), 304)
case("If-Modified-Since asctime", field(b"If-Modified-Since", b"Sun Dec 20 00:00:00 2026"), 304)
case("If-Modified-Since earlier", field(b"If-Modified-Since", b"Sat, 19 Dec 2026 23:59:59 GMT"), 200)
case("If-Modified-Since invalid ignored", field(b"If-Modified-Since", b"Sun, 32 Dec 2026 00:00:00 GMT"), 200)
case("If-Modified-Since not GMT ignored", field(b"If-Modified-Since", b"Sun, 20 Dec 2026 00:00:00 UTC"), 200)
case("If-None-Match wins over If-Modified-Since",
     request[:-2] + b'If-None-Match: "x"\r\nIf-Modified-Since: ' + last_modified + b"\r\n\r\n", 200)
case("If-Match strong", field(b"If-Match", etag), 200)
case("If-Match star", field(b"If-Match", b"*"), 200)
case("If-Match weak fails", field(b"If-Match", b'W/' + etag), 412, failed)
case("If-Match other", field(b"If-Match", b'"x"'), 412, failed)
case("If-Match on HEAD", field(b"If-Match", b'"x"').replace(b"GET", b"HEAD"), 412, lambda r: head_of(r)[1] == b"")
case("If-Unmodified-Since earlier", field(b"If-Unmodified-Since", b"Sat, 19 Dec 2026 00:00:00 GMT"), 412, failed)
case("If-Unmodified-Since equal", field(b"If-Unmodified-Since", last_modified), 200)
case("If-Match wins over If-Unmodified-Since",
     request[:-2] + b"If-Match: " + etag + b"\r\nIf-Unmodified-Since: Sat, 19 Dec 2026 00:00:00 GMT\r\n\r\n", 200)
case("If-Match fails before If-None-Match",
     request[:-2] + b'If-Match: "x"\r\nIf-None-Match: ' + etag + b"\r\n\r\n", 412)
case("conditions ignored off the page", field(b"If-None-Match", b"*").replace(b"/ ", b"/x ", 1), 404)
case("conditions ignored by POST", field(b"If-Match", b'"x"').replace(b"GET", b"POST"), 405)
case("conditions ignored by OPTIONS", field(b"If-None-Match", b"*").replace(b"GET", b"OPTIONS"), 204)


# Range requests (RFC 9110 14): one byte range of the page, GET only.
page = b"<h1>Rattle</h1>"


def ranged(rng):
    return request[:-2] + b"Range: " + rng + b"\r\n\r\n"


def part(first, last):
    def check(reply):
        head, rest = head_of(reply)
        return (one_reply(reply) and rest == page[first:last + 1]
                and b"Content-Range: bytes %d-%d/15\r\n" % (first, last) in head
                and b"Content-Type: text/html\r\n" in head and b"Accept-Ranges" not in head
                and validators(reply))
    return check


def whole(reply):
    head, rest = head_of(reply)
    return rest == page and b"Accept-Ranges: bytes\r\n" in head and b"Content-Range" not in head


case("accept-ranges on 200", request, 200, whole)
case("accept-ranges on HEAD 200", request.replace(b"GET", b"HEAD"), 200,
     lambda r: head_of(r)[1] == b"" and b"Accept-Ranges: bytes\r\n" in head_of(r)[0])
case("range first bytes", ranged(b"bytes=0-4"), 206, part(0, 4))
case("range open end", ranged(b"bytes=10-"), 206, part(10, 14))
case("range suffix", ranged(b"bytes=-6"), 206, part(9, 14))
case("range suffix longer than the page", ranged(b"bytes=-100"), 206, part(0, 14))
case("range last-pos past the end", ranged(b"bytes=3-1000"), 206, part(3, 14))
case("range one byte", ranged(b"bytes=14-14"), 206, part(14, 14))
case("range unit in any case, empty elements", ranged(b"BYTES= , 2-5 ,"), 206, part(2, 5))
case("range large numerals", ranged(b"bytes=0-" + b"9" * 60), 206, part(0, 14))
case("range in HTTP/1.0", b"GET / HTTP/1.0\r\nRange: bytes=1-2\r\n\r\n", 206, part(1, 2))


def unsatisfied(reply):
    head, rest = head_of(reply)
    return explained(reply) and b"Content-Range: bytes */15\r\n" in head


case("range past the end", ranged(b"bytes=15-"), 416, unsatisfied)
case("range first-pos too large", ranged(b"bytes=" + b"9" * 60 + b"-"), 416, unsatisfied)
case("range zero suffix", ranged(b"bytes=-0"), 416, unsatisfied)
case("range backwards ignored", ranged(b"bytes=5-2"), 200, whole)
case("several ranges answered whole", ranged(b"bytes=0-1,4-5"), 200, whole)
case("unknown range unit ignored", ranged(b"items=0-1"), 200, whole)
case("other-range ignored", ranged(b"bytes=x"), 200, whole)
case("two Range fields ignored", ranged(b"bytes=0-1")[:-2] + b"Range: bytes=0-1\r\n\r\n", 200, whole)
case("range on HEAD ignored", ranged(b"bytes=0-1").replace(b"GET", b"HEAD"), 200,
     lambda r: head_of(r)[1] == b"" and b"Content-Length: 15\r\n" in head_of(r)[0])
case("range on another resource ignored", ranged(b"bytes=0-1").replace(b"/ ", b"/x ", 1), 404, explained)
case("range on OPTIONS ignored", ranged(b"bytes=0-1").replace(b"GET", b"OPTIONS"), 204)
case("range after If-None-Match match", ranged(b"bytes=0-1")[:-2] + b"If-None-Match: " + etag + b"\r\n\r\n", 304, not_modified)
case("range after If-None-Match miss", ranged(b"bytes=0-1")[:-2] + b'If-None-Match: "x"\r\n\r\n', 206, part(0, 1))
case("range after If-Match failure", ranged(b"bytes=0-1")[:-2] + b'If-Match: "x"\r\n\r\n', 412, failed)
case("range after If-Match success", ranged(b"bytes=0-1")[:-2] + b"If-Match: " + etag + b"\r\n\r\n", 206, part(0, 1))


# If-Range (RFC 9110 13.1.5): the range only when the validator is the current one.
def if_range(rng, v, more=b""):
    return ranged(rng)[:-2] + b"If-Range: " + v + b"\r\n" + more + b"\r\n"


case("if-range strong tag", if_range(b"bytes=0-1", etag), 206, part(0, 1))
case("if-range other tag", if_range(b"bytes=0-1", b'"x"'), 200, whole)
case("if-range weak tag", if_range(b"bytes=0-1", b"W/" + etag), 200, whole)
case("if-range date equal", if_range(b"bytes=0-1", last_modified), 206, part(0, 1))
case("if-range rfc850 date", if_range(b"bytes=0-1", b"Sunday, 20-Dec-26 00:00:00 GMT"), 206, part(0, 1))
case("if-range later date", if_range(b"bytes=0-1", b"Sun, 20 Dec 2026 00:00:01 GMT"), 200, whole)
case("if-range invalid value", if_range(b"bytes=0-1", b"rattle-1"), 200, whole)
case("if-range two fields", if_range(b"bytes=0-1", etag, b"If-Range: " + etag + b"\r\n"), 200, whole)
case("if-range true keeps 416", if_range(b"bytes=15-", etag), 416, unsatisfied)
case("if-range without range", field(b"If-Range", b'"x"'), 200, whole)
case("if-range on HEAD", if_range(b"bytes=0-1", etag).replace(b"GET", b"HEAD"), 200,
     lambda r: head_of(r)[1] == b"" and b"Content-Length: 15\r\n" in head_of(r)[0])
case("if-range after If-None-Match match", if_range(b"bytes=0-1", etag, b"If-None-Match: " + etag + b"\r\n"), 304, not_modified)


# Content negotiation (RFC 9110 12): one representation, Accept-* not read, no Vary.
def no_vary(reply):
    return whole(reply) and b"Vary" not in head_of(reply)[0]


case("accept another type", field(b"Accept", b"application/json"), 200, no_vary)
case("accept with q=0 for html", field(b"Accept", b"text/html;q=0, */*;q=0"), 200, no_vary)
case("accept-language and encoding", field(b"Accept-Language", b"fr")[:-2] + b"Accept-Encoding: br;q=1\r\n\r\n", 200, no_vary)


# A head that cannot end well is refused at once, the sending side left open (9112 2.2, M-009).
def held(label, data, code=400, extra=None):
    case(label + " (no half-close)", data, code, extra, half_close=False)


held("bare LF line ends", b"GET / HTTP/1.1\nHost: whatever\nConnection: close\n\n")
held("stray CR in a field value", b"GET / HTTP/1.1\r\nHeader: va\rlue\r\r\n")
held("CR CR before LF", b"GET / HTTP/1.1\r\r\n")
held("leading bare LF", b"\nGET / HTTP/1.1\r\n")
held("NUL in the target", b"GET /\x00 HTTP/1.1\r\n")
held("control byte in a field", b"GET / HTTP/1.1\r\nX: a\x01b\r\n")
held("DEL in a field", b"GET / HTTP/1.1\r\nX: a\x7fb\r\n")
held("bare LF on HEAD", b"HEAD / HTTP/1.1\nHost: a\n\n", 400, lambda r: head_of(r)[1] == b"")
# Bytes a valid head may hold are not refused early: leading CRLF, HTAB, obs-text.
held("valid head with HTAB and obs-text", b"\r\n" + request[:-2] + b"X: a\tb\xe9\r\n\r\n", 200, whole)
# A completed line no valid head can hold is refused at its CRLF, before the head ends.
held("non-ASCII byte in the target", b"GET /\x95 HTTP/1.1\r\n")
held("bad version", b"GET / HTTP/1.x\r\nHost: a\r\n")
held("empty target after empty lines", b"\r\n\r\nGET  HTTP/1.1\r\n")
held("field line without colon", b"GET / HTTP/1.1\r\nHost whatever\r\n")
held("space before the colon", b"GET / HTTP/1.1\r\nHost : a\r\n")
held("obs-fold", b"GET / HTTP/1.1\r\nX: a\r\n folded\r\n")
held("bad line on HEAD", b"HEAD /\x95 HTTP/1.1\r\n", 400, lambda r: head_of(r)[1] == b"")
held("valid head after empty lines", b"\r\n\r\n" + request, 200, whole)
# Caching (RFC 9111): Cache-Control right after Date, no Age, Expires or Pragma.
def cc(value):
    def check(reply):
        head = head_of(reply)[0]
        names = [l.split(b":", 1)[0].lower() for l in head[:-4].split(b"\r\n")[1:]]
        return (names[1] == b"cache-control" and has(reply, b"Cache-Control", value)
                and not {b"age", b"expires", b"pragma"} & set(names))
    return check


case("cache-control on 200", request, 200, lambda r: cc(b"no-cache")(r) and whole(r))
case("cache-control on HEAD 200", request.replace(b"GET", b"HEAD"), 200, cc(b"no-cache"))
case("cache-control on 304 as on 200", field(b"If-None-Match", etag), 304, lambda r: cc(b"no-cache")(r) and not_modified(r))
case("cache-control on HEAD 304", field(b"If-Modified-Since", last_modified).replace(b"GET", b"HEAD"), 304, cc(b"no-cache"))
case("cache-control on 206", ranged(b"bytes=0-4"), 206, lambda r: cc(b"no-cache")(r) and part(0, 4)(r))
case("cache-control on 206 after If-Range", if_range(b"bytes=-6", etag), 206, cc(b"no-cache"))
case("no-store on 204", request.replace(b"GET", b"OPTIONS"), 204, cc(b"no-store"))
case("no-store on 400", b"GET / HTTP/1.1\r\n\r\n", 400, cc(b"no-store"))
case("no-store on 404", request.replace(b"/ ", b"/x ", 1), 404, cc(b"no-store"))
case("no-store on HEAD 404", request.replace(b"GET /", b"HEAD /x"), 404, cc(b"no-store"))
case("no-store on 405", request.replace(b"GET", b"POST"), 405, cc(b"no-store"))
case("no-store on 412", field(b"If-Match", b'"x"'), 412, cc(b"no-store"))
case("no-store on 416", ranged(b"bytes=15-"), 416, cc(b"no-store"))
case("no-store on 421", request.replace(b"/ ", b"https://example.org/ ", 1), 421, cc(b"no-store"))
case("no-store on 501", request.replace(b"GET", b"BREW"), 501, cc(b"no-store"))
case("no-store on 505", request.replace(b"HTTP/1.1", b"HTTP/2.0"), 505, cc(b"no-store"))
case("request cache directives ignored", field(b"Cache-Control", b"no-cache, max-age=0")[:-2] + b"Pragma: no-cache\r\n\r\n", 200,
     lambda r: cc(b"no-cache")(r) and whole(r))
case("request only-if-cached ignored", field(b"Cache-Control", b"only-if-cached"), 200, whole)
# HSTS (RFC 6797 7.2): over plain HTTP the server never sends Strict-Transport-Security.
def no_sts(reply):
    head = head_of(reply)[0]
    return not any(l.split(b":", 1)[0].strip().lower() == b"strict-transport-security" for l in head[:-4].split(b"\r\n")[1:])


case("no HSTS over plain HTTP on 200", request, 200, lambda r: no_sts(r) and whole(r))
case("no HSTS on HEAD 200", request.replace(b"GET", b"HEAD"), 200, no_sts)
case("no HSTS on 304", field(b"If-None-Match", etag), 304, no_sts)
case("no HSTS on 206", ranged(b"bytes=0-4"), 206, no_sts)
case("no HSTS on 400", b"GET / HTTP/1.1\r\n\r\n", 400, no_sts)
case("no HSTS on 404", request.replace(b"/ ", b"/x ", 1), 404, no_sts)
held("no HSTS on an unparsed head", b"GET / HTTP/1.1\r\nHost whatever\r\n", 400, no_sts)


# ---- Request bodies (BODIES-PLAN.md): every method framed the same, RFC 9110 8.6 and 10.1.1 ----
def text(t):
    return lambda r: head_of(r)[1] == t


t405 = b"Method not allowed: this resource takes GET, HEAD and OPTIONS.\n"
t417 = b"Expectation failed: this server takes only Expect: 100-continue.\n"
for m in (b"POST", b"PUT", b"PATCH", b"DELETE", b"TRACE"):
    case(m.decode() + " with a Content-Length body is 405", request.replace(b"GET", m)[:-2] + b"Content-Length: 5\r\n\r\nhello",
         405, lambda r: text(t405)(r) and has(r, b"Allow", b"GET, HEAD, OPTIONS"))
    case(m.decode() + " with a chunked body is 405", request.replace(b"GET", m)[:-2]
         + b"Transfer-Encoding: chunked\r\n\r\n5;x=y\r\nhello\r\n0\r\nX-T: 1\r\n\r\n", 405, text(t405))
case("OPTIONS with a body is 204", request.replace(b"GET", b"OPTIONS")[:-2] + b"Content-Length: 2\r\n\r\nhi", 204)
case("extension method with a body is 501", request.replace(b"GET", b"BREW")[:-2] + b"Content-Length: 2\r\n\r\nhi", 501)
case("CONNECT authority-form is 405", b"CONNECT localhost:443 HTTP/1.1\r\n" + host + b"\r\n", 405)
case("CONNECT origin-form is 400", b"CONNECT / HTTP/1.1\r\n" + host + b"\r\n", 400)
case("POST body cut short is 400", request.replace(b"GET", b"POST")[:-2] + b"Content-Length: 9\r\n\r\nabc", 400)
case("Content-Length list of equal values frames the body", request[:-2] + b"Content-Length: 3 , 3,3\r\n\r\nabc", 200, whole)
case("Content-Length lines of equal values frame the body", request[:-2] + b"Content-Length: 2\r\nContent-Length: 2, 2\r\n\r\nab", 200, whole)
case("Content-Length values written differently are 400", request[:-2] + b"Content-Length: 3, 03\r\n\r\nabc", 400)
case("Content-Length empty element is 400", request[:-2] + b"Content-Length: 3,,3\r\n\r\nabc", 400)
case("Content-Length trailing comma is 400", request[:-2] + b"Content-Length: 3,\r\n\r\nabc", 400)
case("Content-Length space inside a value is 400", request[:-2] + b"Content-Length: 1 2\r\n\r\n" + b"x" * 12, 400)
case("Content-Length and chunked is 400", request[:-2] + b"Content-Length: 5\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n", 400)
case("Transfer-Encoding twice is 400", request[:-2] + b"Transfer-Encoding: chunked\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n", 400)
case("obfuscated chunked is 400", request[:-2] + b"Transfer-Encoding: xchunked\r\n\r\n0\r\n\r\n", 400)
case("chunked with space before the colon is 400", request[:-2] + b"Transfer-Encoding : chunked\r\n\r\n0\r\n\r\n", 400)
case("chunked with a tab before the value is read", request[:-2] + b"Transfer-Encoding:\tchunked\r\n\r\n0\r\n\r\n", 200, whole)
case("chunk size with a sign is 400", request[:-2] + b"Transfer-Encoding: chunked\r\n\r\n+5\r\nhello\r\n0\r\n\r\n", 400)
case("chunk size with 0x is 400", request[:-2] + b"Transfer-Encoding: chunked\r\n\r\n0x5\r\nhello\r\n0\r\n\r\n", 400)
case("chunk size past 64 bits is 413", request[:-2] + b"Transfer-Encoding: chunked\r\n\r\n1" + b"0" * 20 + b"\r\n" + b"a" * 16384, 413)
case("Expect other than 100-continue is 417", request[:-2] + b"Expect: something\r\n\r\n", 417, text(t417))
case("Expect 100-continue twice is one expectation", request[:-2] + b"Expect: 100-continue\r\nExpect: 100-continue\r\n\r\n", 200, whole)
case("Expect list of 100-continue twice is one expectation", request[:-2] + b"Expect: 100-continue, 100-Continue\r\n\r\n", 200, whole)
case("Expect with empty members around 100-continue", request[:-2] + b"Expect: , 100-continue ,\t\r\n\r\n", 200, whole)
case("empty Expect is no expectation", request[:-2] + b"Expect:\r\n\r\n", 200, whole)
case("Expect with only commas is no expectation", request[:-2] + b"Expect: ,,\r\n\r\n", 200, whole)
case("Expect 100-continue with a parameter is 417", request[:-2] + b"Expect: 100-continue;a=b\r\n\r\n", 417)
case("Expect with a space inside the member is 417", request[:-2] + b"Expect: 100- continue\r\n\r\n", 417)
case("Expect 100-continue then another line is 417", request[:-2] + b"Expect: 100-continue\r\nExpect: x\r\n\r\n", 417)
case("Expect list with 100-continue and more is 417", request[:-2] + b"Expect: 100-continue, x\r\n\r\n", 417)
case("Expect on HEAD gets 417 without content", request.replace(b"GET", b"HEAD")[:-2] + b"Expect: x\r\n\r\n", 417, text(b""))
case("Expect in HTTP/1.0 is ignored", b"GET / HTTP/1.0\r\nExpect: something\r\n\r\n", 200, whole)
case("Expect 100-continue without content is answered at once", request[:-2] + b"Expect: 100-continue\r\n\r\n", 200, whole)
case("Expect 100-continue on a bad framing is 400, not 417", request[:-2] + b"Content-Length: x\r\nExpect: y\r\n\r\n", 400)
