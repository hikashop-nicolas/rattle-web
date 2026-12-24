# h2spec run

Run on 2026-12-20, branch `h2/live` (plan phase H6), against a local `out/tlsweb` (full verdict build) with a throwaway self-signed P-256 certificate, over TLS 1.3 with ALPN `h2`.

## What ran

- **h2spec** 2.6.0, the release binary from github.com/summerwind/h2spec (`h2spec_linux_amd64.tar.gz`, sha256 `157ee0de...9318`), in the image of `tests/h2tools.Dockerfile` (Debian bookworm with curl and nghttp2-client). Not in git: the image is built locally by `tests/tlsweb_h2.sh`.
- **Command:** `GODEBUG=tls13=1 h2spec -t -k -h 127.0.0.1 -p 8443 -o 3`. The release binary is built with Go 1.12, where the client offers TLS 1.3 only with `GODEBUG=tls13=1`; tlsweb speaks only TLS 1.3, so without it every case stops at the handshake (`Error: EOF`).

## Numbers

146 cases, 146 passed, 0 skipped, 0 failed: generic tests 44, RFC 7540/9113 sections 3 to 8 94, HPACK 8.

## Excluded cases

None. The features the plan leaves out (server push, PRIORITY-driven scheduling, CONNECT, Upgrade, h2c) have no h2spec case that fails on them: PRIORITY frames are read and ignored, as RFC 9113 allows, and h2spec does not test push from the server side.

## To run again

`tools/tlswebverdict.sh`, then `tests/tlsweb_h2.sh CERTDIR` with a P-256 key (PKCS#8) and certificate in CERTDIR. The script also checks `curl --http2` (200, 304, 206, 416, 421), the idle deadline (GOAWAY NO_ERROR, then close_notify), one `nghttp -v` trace and `h2load -n 2000 -c 10 -m 10`, runs the byte-level cases of `tests/tlsweb_h2cases.py` (fragmented preface, interleaved streams, a slow reader and others; see `HTTP2-PLAN.md`, H6 status), and fails unless every h2spec case passes.
