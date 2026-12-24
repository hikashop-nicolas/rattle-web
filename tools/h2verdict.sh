#!/bin/bash
# Full verified build of h2/ (the only thing that gives a verdict).
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - http h2 | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/http /build/rattle/h2; tar -xf - -C /build/rattle'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache build --jobs=6 --define checked=off //h2:h2'
