#!/bin/bash
# Fast proof loop: sync h2/ into the dev container and run the incremental checker.
# Usage: tools/h2dev.sh [--only PREFIX]   (needs: docker run -d --name rw-dev ... sleep infinity)
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - http h2 | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/http /build/rattle/h2; tar -xf - -C /build/rattle'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache run --jobs=6 --define checked=off //h2:h2.dev -- "$@"' _ "$@"
