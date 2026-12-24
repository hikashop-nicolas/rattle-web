#!/bin/bash
# Build the PHP-FPM test tool (fcgiprobe/) and copy it to out/fcgiprobe.
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - fcgi http fcgiprobe | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/fcgi /build/rattle/http /build/rattle/fcgiprobe; tar -xf - -C /build/rattle'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache build --jobs=6 --define checked=off //fcgiprobe:fcgiprobe'
mkdir -p out
docker exec rw-dev cat /build/rattle/bazel-bin/fcgiprobe/fcgiprobe > out/fcgiprobe.tmp
chmod 755 out/fcgiprobe.tmp
mv -f out/fcgiprobe.tmp out/fcgiprobe
echo "out/fcgiprobe built"
