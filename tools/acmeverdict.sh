#!/bin/bash
# Full verified build of acme/ (the only thing that gives a verdict).
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - acme | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/acme; tar -xf - -C /build/rattle'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache build --jobs=6 --define checked=off //acme:acme'
