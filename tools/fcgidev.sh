#!/bin/bash
# Fast proof loop: sync fcgi/ into the dev container and run the incremental checker.
# Usage: tools/fcgidev.sh [--only PREFIX]   (needs: docker run -d --name rw-dev ... sleep infinity)
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - fcgi | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/fcgi; tar -xf - -C /build/rattle'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache run --jobs=6 --define checked=off //fcgi:fcgi.dev -- "$@"' _ "$@"
