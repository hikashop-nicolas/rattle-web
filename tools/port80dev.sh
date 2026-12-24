#!/bin/bash
# Proof loop for the plain HTTP program: sync http/ and port80/ into rw-dev, run port80.dev.
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - http port80 | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/http /build/rattle/port80; tar -xf - -C /build/rattle'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache run --jobs=6 --define checked=off //port80:port80.dev -- "$@"' _ "$@"
