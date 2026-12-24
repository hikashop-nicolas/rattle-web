#!/bin/bash
# Verified build of the HTTP Garden echo server (garden/, never deployed); copies it to out/garden.
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - http garden | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/http /build/rattle/garden; tar -xf - -C /build/rattle'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache build --jobs=6 --define checked=off //garden:garden'
# Copy the binary out while the lock is held: another job may rebuild it next.
mkdir -p out
docker exec rw-dev bash -c 'cat "$(readlink -f /build/rattle/bazel-bin/garden/garden)"' > out/garden
chmod +x out/garden
