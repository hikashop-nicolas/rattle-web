#!/bin/bash
# Full verified build of http/ (the only thing that gives a verdict).
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - http | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/http; tar -xf - -C /build/rattle'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache build --jobs=6 --define checked=off //http:http'
