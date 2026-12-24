#!/bin/bash
# Proof loop for the HTTPS binary: sync http/, tls/, h2/, fcgi/ and tlsweb/ into rw-dev, run tlsweb.dev.
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - http tls h2 fcgi gzip tlsweb | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/http /build/rattle/tls /build/rattle/h2 /build/rattle/fcgi /build/rattle/gzip /build/rattle/tlsweb; tar -xf - -C /build/rattle'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache run --jobs=6 --define checked=off //tlsweb:tlsweb.dev -- "$@"' _ "$@"
