#!/bin/bash
# Proof loop for the server crate: sync http/ and web/ into rw-dev, run web.dev.
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - http | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/http; tar -xf - -C /build/rattle'
COPYFILE_DISABLE=1 tar --no-xattrs -cf - -C web src specs proofs BUILD.bazel smoke.py Dockerfile.demo | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/web/src /build/rattle/web/specs /build/rattle/web/proofs; tar -xf - -C /build/rattle/web'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache run --jobs=6 --define checked=off //web:web.dev -- "$@"' _ "$@"
