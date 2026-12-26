#!/bin/bash
# Full verified build of tls/ (the only thing that gives a verdict) and of its test program (out/tlsprobe).
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - tls acme tlsprobe | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/tls /build/rattle/acme /build/rattle/tlsprobe; tar -xf - -C /build/rattle'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache build --jobs=6 --define checked=off //tls:tls //acme:acme //tlsprobe:tlsprobe'
mkdir -p out
docker exec rw-dev cat /build/rattle/bazel-bin/tlsprobe/tlsprobe > out/tlsprobe
chmod 755 out/tlsprobe
