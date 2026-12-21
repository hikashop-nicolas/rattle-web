"""tlsweb and ALPN (RFC 7301): h2 chosen when offered, else http/1.1, no ALPN works as before, a client
offering only protocols we do not speak gets the no_application_protocol alert, and a resumed
handshake chooses again. Not run by check.sh.

Run like tests/tlsweb_hosts.py, in a Linux container with a P-256 key and certificate in /certs:
  docker run --rm -v "$PWD":/t -v CERTDIR:/certs rattle-web-check:3237c14 python3 /t/tests/tlsweb_alpn.py /t/out/tlsweb
"""
import re, socket, ssl, subprocess, time, sys
srv = subprocess.Popen([sys.argv[1]])
REQ = b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"

def ctx_for(protos):
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
    if protos is not None: c.set_alpn_protocols(protos)
    return c

def connect():
    for _ in range(100):
        try: return socket.create_connection(("127.0.0.1", 8443), timeout=5)
        except OSError: time.sleep(.05)

def ask(ctx, session=None):
    """(chosen protocol, status codes, resumed, session) or the handshake error."""
    s = connect()
    try:
        t = ctx.wrap_socket(s, server_hostname="localhost", session=session)
    except ssl.SSLError as e:
        s.close(); return ("error", str(e))
    with t:
        alpn = t.selected_alpn_protocol()
        t.sendall(REQ)
        out = b""
        while True:
            try: d = t.recv(4096)
            except (ssl.SSLError, OSError): break
            if not d: break
            out += d
        codes = b"|".join(re.findall(rb"HTTP/1\.1 ([0-9]{3}) ", out)).decode()
        return (alpn, codes, t.session_reused, t.session)

fail = 0
def check(name, ok, got):
    global fail
    print("PASS" if ok else "FAIL", name, got)
    fail |= not ok

r = ask(ctx_for(None)); check("no ALPN: as before", r[0] is None and r[1] == "200", r[:3])
r = ask(ctx_for(["http/1.1"])); check("http/1.1 offered", r[0] == "http/1.1" and r[1] == "200", r[:3])
r = ask(ctx_for(["h2", "http/1.1"])); check("h2 and http/1.1 offered (a browser): h2", r[0] == "h2", r[:1])
r = ask(ctx_for(["http/1.1", "h2"])); check("http/1.1 first, h2 too: still h2", r[0] == "h2", r[:1])
r = ask(ctx_for(["h2"])); check("h2 only", r[0] == "h2", r[:1])
r = ask(ctx_for(["spdy/3", "foo"])); check("unknown names only: no_application_protocol", r[0] == "error" and "NO APPLICATION PROTOCOL" in r[1].upper().replace("_", " "), r)

# Resumption: the ticket from an http/1.1 connection, then a resumed one that chooses again.
c = ctx_for(["http/1.1"])
first = ask(c)
r = ask(c, first[3]); check("resumed, http/1.1 chosen again", r[0] == "http/1.1" and r[1] == "200" and r[2], r[:3])
c.set_alpn_protocols(["h2"])
r = ask(c, first[3]); check("resumed with h2 only: h2", r[0] == "h2" and r[2], (r[0], r[2]))
c.set_alpn_protocols(["spdy/3"])
r = ask(c, first[3]); check("resumed attempt with unknown names: no_application_protocol", r[0] == "error" and "NO APPLICATION PROTOCOL" in r[1].upper().replace("_", " "), r)
c.set_alpn_protocols(["http/1.1"])
r = ask(c, first[3]); check("resumed, http/1.1 only", r[0] == "http/1.1" and r[1] == "200" and r[2], r[:3])
srv.kill()
sys.exit(fail)
