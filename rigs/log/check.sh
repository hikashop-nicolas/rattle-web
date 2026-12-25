#!/usr/bin/env bash
# The files that docs/running.md gives for logrotate, fail2ban and GoAccess, tried on a real log of tlsweb.
#   rigs/log/check.sh TLSWEB CERTDIR    (CERTDIR: privkey.pem and fullchain.pem for localhost)
# Throwaway containers without a network; the second one may change its own firewall only.
set -euo pipefail
cd "$(dirname "$0")/../.."
bin="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"; cert="$(cd "$2" && pwd)"; work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
docker build -q -t rattle-logtools:local rigs/log >/dev/null
docker run --rm --init --network none -v "$PWD":/t:ro -v "$bin":/tlsweb:ro -v "$cert":/certs:ro -v "$work":/logs -w /tmp "${CHECK_IMAGE:-rattle-web-check:3237c14}" python3 /t/rigs/log/make_log.py /tlsweb
docker run --rm --init --network none --cap-add NET_ADMIN -v "$PWD":/t:ro -v "$work":/in:ro -w /tmp rattle-logtools:local python3 /t/rigs/log/readers.py
