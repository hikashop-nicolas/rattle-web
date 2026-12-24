#!/bin/bash
# Fast proof loop for the compressor: tools/gzipdev.sh [bytes|common|blocks|deflate|gzip]; all five without a name
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
parts=(bytes common blocks deflate gzip); [[ $# -eq 0 ]] || parts=("$1")
COPYFILE_DISABLE=1 tar --no-xattrs -cf - gzip | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/gzip; tar -xf - -C /build/rattle'
for part in "${parts[@]}"; do
    case "$part" in gzip) target=//gzip:gzip.dev;; *) target=//gzip/$part:$part.dev;; esac
    docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache run --jobs=6 --define checked=off "$1"' _ "$target"
done
