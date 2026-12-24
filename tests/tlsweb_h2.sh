#!/bin/bash
# tlsweb over HTTP/2 (RFC 9113, plan H6): curl, h2spec, h2load, nghttp and tests/tlsweb_h2cases.py
# against a local server.
# Not run by check.sh. Needs out/tlsweb (tools/tlswebverdict.sh) and a P-256 key and certificate in
# CERTDIR (as for tests/tlsweb_alpn.py); builds the client image (tests/h2tools.Dockerfile) once.
#   tests/tlsweb_h2.sh CERTDIR
# Every h2spec case must pass (conformance/h2spec.md). Runs under the build lock, like the other
# container jobs.
set -uo pipefail
[[ -n "${RW_LOCK_HELD:-}" ]] || set -- "$(cd "${1:?usage: tests/tlsweb_h2.sh CERTDIR}" && pwd)"
cd "$(dirname "$0")"
source ../tools/lock.sh
cd ..
certs="$1"
docker image inspect rattle-h2tools:local >/dev/null 2>&1 || docker build -q -t rattle-h2tools:local -f tests/h2tools.Dockerfile tests >/dev/null || exit 1
exec docker run --rm --sysctl net.ipv4.tcp_wmem="4096 8192 16384" -v "$PWD":/t:ro -v "$certs":/certs:ro rattle-h2tools:local bash /t/tests/tlsweb_h2_run.sh /t/out/tlsweb
