#!/bin/bash
# The container part of tests/tlsweb_h2.sh, also run by release.sh: the HTTP/2 checks against the
# tlsweb binary given as argument, in rattle-h2tools with the repository (or a snapshot) at /t.
#   tests/tlsweb_h2_run.sh BINARY
set -uo pipefail
"${1:?usage: tlsweb_h2_run.sh BINARY}" & srv=$!
for _ in $(seq 100); do (exec 3<>/dev/tcp/127.0.0.1/8443) 2>/dev/null && break; sleep .05; done
fail=0
check() { if [[ "$2" == "$3" ]]; then echo "PASS $1 ($2)"; else echo "FAIL $1: want $3, got $2"; fail=1; fi; }
url=https://localhost:8443/
c() { curl -sk --http2 -o /dev/null -w '%{http_version} %{http_code}' "$@"; }
check "200 over h2" "$(c $url)" "2 200"
check "304 on a matching tag" "$(c -H 'If-None-Match: "rattle-1"' $url)" "2 304"
check "206 on a range" "$(c -H 'Range: bytes=0-4' $url)" "2 206"
check "416 past the end" "$(c -H 'Range: bytes=15-' $url)" "2 416"
check "421 for another host" "$(c --resolve example.org:8443:127.0.0.1 https://example.org:8443/)" "2 421"
check "body" "$(curl -sk --http2 $url | head -c 4)" "<h1>"
sts() { curl -sk --http2 -o /dev/null -D - "$@" | tr -d '\r' | grep -ci '^strict-transport-security: max-age=86400$'; }
check "HSTS once on 200 over h2" "$(sts $url)" "1"
check "HSTS once on 404 over h2" "$(sts ${url}x)" "1"
check "HSTS once on 304 over h2" "$(sts -H 'If-None-Match: "rattle-1"' $url)" "1"
check "HSTS once on HEAD over h2" "$(sts -I $url)" "1"
check "HSTS once on 421 over h2" "$(sts --resolve example.org:8443:127.0.0.1 https://example.org:8443/)" "1"
check "http/1.1 still chosen when h2 is not offered" "$(curl -sk --http1.1 -o /dev/null -w '%{http_version} %{http_code}' $url)" "1.1 200"

echo "== idle deadline: GOAWAY NO_ERROR, then close_notify"
python3 - <<'PY' || fail=1
import socket, ssl, time
c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
c.set_alpn_protocols(["h2"])
t = c.wrap_socket(socket.create_connection(("127.0.0.1", 8443), timeout=20), server_hostname="localhost", suppress_ragged_eofs=False)
t.sendall(b"PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n" + bytes([0, 0, 0, 4, 0, 0, 0, 0, 0]))
start, buf, frames, eof = time.time(), b"", [], "no"
while True:
    try: d = t.recv(65536)
    except (ssl.SSLError, OSError) as e: eof = repr(e); break
    if not d: eof = "close_notify"; break  # ragged EOFs raise instead
    buf += d
    while len(buf) >= 9 and len(buf) >= 9 + int.from_bytes(buf[:3], "big"):
        n = int.from_bytes(buf[:3], "big"); typ, flags = buf[3], buf[4]
        frames.append((typ, buf[9:9 + n])); buf = buf[9 + n:]
        if typ == 4 and not flags & 1:
            t.sendall(bytes([0, 0, 0, 4, 1, 0, 0, 0, 0]))  # ACK the server's SETTINGS (else SETTINGS_TIMEOUT)
waited = time.time() - start
last = frames[-1] if frames else None
ok = last is not None and last[0] == 7 and last[1][4:8] == b"\0\0\0\0" and eof == "close_notify" and waited >= 9
print("PASS" if ok else "FAIL", "idle GOAWAY after %.1f s: frames %s, end %s" % (waited, [f[0] for f in frames], eof))
raise SystemExit(0 if ok else 1)
PY

echo "== byte-level cases (tests/tlsweb_h2cases.py)"
python3 /t/tests/tlsweb_h2cases.py || fail=1

echo "== nghttp -v (one GET)"
nghttp -v -n https://localhost:8443/ 2>&1 | grep -E 'recv|send' | sed 's/^\[[ 0-9.]*\] //' | head -40

echo "== h2load"
out="$(h2load -n 2000 -c 10 -m 10 https://localhost:8443/ 2>&1)"
echo "$out" | grep -E '^(requests|status codes|traffic|finished in)'
echo "$out" | grep -qE 'requests: 2000 total, 2000 started, 2000 done, 2000 succeeded, 0 failed, 0 errored' || { echo "FAIL h2load"; fail=1; }

echo "== h2spec"
# The h2spec 2.6.0 binary is built with Go 1.12, where TLS 1.3 (the only version tlsweb speaks) is opt-in.
GODEBUG=tls13=1 h2spec -t -k -h 127.0.0.1 -p 8443 -o 3 > /tmp/h2spec.txt 2>&1
grep -E '^[0-9]+ tests' /tmp/h2spec.txt
grep -B2 '×' /tmp/h2spec.txt | head -40
grep -qE '^([0-9]+) tests, \1 passed, 0 skipped, 0 failed' /tmp/h2spec.txt || { echo "FAIL h2spec"; fail=1; }
kill $srv
[[ $fail == 0 ]] && echo "ALL PASS" || echo "SOME FAILED"
exit $fail
