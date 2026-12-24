#!/bin/bash
# Full verified build of the plain HTTP program (http and port80).
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - http port80 | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/http /build/rattle/port80; tar -xf - -C /build/rattle'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache build --jobs=6 --define checked=off //port80:port80'
# Copy the binary out while the lock is held: another job may rebuild it next.
mkdir -p out
docker exec rw-dev bash -c 'cat "$(readlink -f /build/rattle/bazel-bin/port80/port80)"' > out/port80
chmod +x out/port80
