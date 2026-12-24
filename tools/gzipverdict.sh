#!/bin/bash
# Full verified build of gzip/ and its test program (out/gzprobe).
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - gzip gzprobe http | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/gzip /build/rattle/gzprobe /build/rattle/http; tar -xf - -C /build/rattle'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache build --jobs=6 --define checked=off //gzip/common:common //gzip/bytes:bytes //gzip/blocks:blocks //gzip/deflate:deflate //gzip:gzip //gzprobe:gzprobe'
mkdir -p out
docker exec rw-dev cat /build/rattle/bazel-bin/gzprobe/gzprobe > out/gzprobe
chmod 755 out/gzprobe
