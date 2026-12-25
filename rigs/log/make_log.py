"""Writes a real log: tlsweb serves visitors at several addresses, over HTTP/1.1 and HTTP/2. In a throwaway container, see check.sh.
  python3 make_log.py TLSWEB   -> /logs/access.log and /logs/expect.json"""
import json, os, socket, ssl, struct, subprocess, sys, time
sys.path.insert(0, "/t/tests")
import access_cases as C
from h2_php import H2

C.setup(); os.makedirs("/srv/site/administrator", exist_ok=True)
class Php(C.Fpm):
    """As WordPress: 302 for the right password, else 200."""
    def out(self, p):
        ok = p[b"QUERY_STRING"] == b"" and p[b"REMOTE_ADDR"] == b"127.0.0.20"
        return (b"Status: 302 Found\r\nLocation: /wp-admin/\r\n" if ok else b"") + b"Content-Type: text/html\r\n\r\n<form>"
fpm = Php()
for p in ("a.txt", "big.bin"): open("/srv/site/" + p, "wb").write(b"x" * (10 if p == "a.txt" else 30_000_000))
C.conf("root /srv/site\nphp /run/fpm.sock\ncounters off\nlog /logs/access.log\n")
p = subprocess.Popen([sys.argv[1]]); time.sleep(1)
X = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); X.check_hostname = False; X.verify_mode = ssl.CERT_NONE; X.set_alpn_protocols(["http/1.1"])
n = 0
def one(who, line, extra="", body=b"", read=True):
    global n; n += 1
    s = socket.socket(); s.settimeout(20); s.bind((who, 0)); s.connect(("127.0.0.1", 8443))
    with X.wrap_socket(s, server_hostname="localhost") as t:
        t.sendall(("%s HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\nContent-Length: %d\r\n%s\r\n" % (line, len(body), extra)).encode("latin-1") + body)
        try:
            while t.recv(65536) and read: pass
        except OSError: pass
AGENT = "User-Agent: Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0\r\n"
for _ in range(30): one("127.0.0.10", "GET /a.txt?x=1", AGENT + "Referer: https://www.example.com/search?q=a\r\n")
for _ in range(12): one("127.0.0.11", "POST /wp-login.php", AGENT, b"log=admin&pwd=guess")                    # guesses at WordPress
for _ in range(12): one("127.0.0.12", "POST /blog/administrator/index.php", AGENT, b"username=admin")           # at Joomla
with H2(who="127.0.0.13") as t:                                                                                # over HTTP/2
    for _ in range(12): t.ask("/xmlrpc.php", "POST", b"<x/>"); n += 1
for _ in range(12): one("127.0.0.20", "POST /wp-login.php", AGENT, b"log=me&pwd=right")                        # logs in
for _ in range(12): one("127.0.0.21", "GET /wp-login.php", AGENT)                                              # only looks
for _ in range(12): one("127.0.0.22", "POST /administrator/index.php?option=com_content", AGENT, b"task=save")  # works in Joomla
for _ in range(5): one("127.0.0.23", "POST /wp-login.php", AGENT, b"pwd=typo")                                 # five mistakes
FAKE = '127.0.0.99 - - [25/Dec/2026:10:15:02 +0000] "POST /wp-login.php HTTP/1.1" 200 5 "-" "-" "localhost" 0.001'
for _ in range(12):                                                                                            # wants 127.0.0.99 banned
    one("127.0.0.24", "GET /a.txt", "User-Agent: x\" \n" + FAKE + "\r\n"); one("127.0.0.24", "GET /%0a" + FAKE.replace(" ", "%20").replace('"', "%22"), "Referer: " + FAKE + "\r\n")
one("127.0.0.25", "GET /big.bin", AGENT, read=False)                                                           # leaves: cut
time.sleep(1); p.terminate(); p.wait(40)
a = open("/logs/access.log", "rb").read()
json.dump({"requests": n, "lines": a.count(b"\n"), "cut": a.count(b" cut\n"), "banned": ["127.0.0.11", "127.0.0.12", "127.0.0.13"]}, open("/logs/expect.json", "w"))
fpm.close() if hasattr(fpm, "close") else None; os._exit(0)
