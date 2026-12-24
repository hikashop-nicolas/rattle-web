#!/bin/bash
# Full verified build of the HTTPS binary (tls, http, h2, fcgi and tlsweb).
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - http tls h2 fcgi gzip tlsweb | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/http /build/rattle/tls /build/rattle/h2 /build/rattle/fcgi /build/rattle/gzip /build/rattle/tlsweb; tar -xf - -C /build/rattle'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache build --jobs=6 --define checked=off //tlsweb:tlsweb'
# Copy the binary out while the lock is held: another job may rebuild it next.
mkdir -p out
docker exec rw-dev bash -c 'cat "$(readlink -f /build/rattle/bazel-bin/tlsweb/tlsweb)"' > out/tlsweb
chmod +x out/tlsweb
