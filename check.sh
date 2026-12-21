#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
source ./lock.sh
# The dev server's memory is needed here.
docker exec rw-dev bash -c 'cd /build/rattle && bazel --output_user_root=/build/cache shutdown' >/dev/null 2>&1 || true
rev=3237c1496bb7566637d2bacf51c67d8c984d4e56
image=rattle-web-check:3237c14
volume=rattle-web-local-3237c14
mkdir -p logs
docker build -t "$image" - < Dockerfile.prebuilt
flags=(--rm --mount "type=volume,source=$volume,target=/build")
if ! docker run "${flags[@]}" "$image" test -f /build/.ready; then
    git -C upstream archive "$rev" | docker run "${flags[@]}" -i "$image" tar -xf - -C /build
    docker run "${flags[@]}" "$image" touch /build/.ready
fi
COPYFILE_DISABLE=1 tar --no-xattrs -cf - http | docker run "${flags[@]}" -i "$image" bash -ec 'rm -rf http; mkdir http; tar -xf - -C . '
COPYFILE_DISABLE=1 tar --no-xattrs -cf - tls | docker run "${flags[@]}" -i "$image" bash -ec 'rm -rf tls; mkdir tls; tar -xf - -C . '
COPYFILE_DISABLE=1 tar --no-xattrs -cf - h2 | docker run "${flags[@]}" -i "$image" bash -ec 'rm -rf h2; mkdir h2; tar -xf - -C . '
COPYFILE_DISABLE=1 tar --no-xattrs -cf - src specs proofs BUILD.bazel smoke.py tests/conformance.py Dockerfile.demo | docker run "${flags[@]}" -i "$image" bash -ec 'if test -d web; then mv web "previous-$(date +%s%N)"; fi; mkdir web; tar -xf - -C web; install -D /opt/rattle build/rattle'
docker run "${flags[@]}" --name rw-check "$image" bash -ec '
bazel --batch --output_user_root=/build/cache build --jobs=6 --define checked=off //http:http //tls:tls //h2:h2 //web:web
cmp bazel-bin/web/web bazel-bin/web/web.verdict
install -m755 bazel-bin/web/web web/server'
docker run "${flags[@]}" --network none "$image" bash -ec '
cd web
python3 smoke.py ./server
python3 tests/conformance.py ./server
cp Dockerfile.demo Dockerfile
sha256sum server Dockerfile > verified.sha256
cat verified.sha256'
