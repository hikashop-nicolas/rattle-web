#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
# Only publish on IPv4 loopback. Keep the compiler and cache out of the runtime.
image=rattle-web-demo:local
docker run --rm --network none -v rattle-web-local-3237c14:/build:ro rattle-web-check:3237c14 \
    bash -ec 'cd /build/rattle/web; sha256sum -c verified.sha256 >&2; tar -cf - server Dockerfile' |
    docker build --network none -t "$image" -
docker run -d --name rattle-web-demo --read-only --cap-drop=ALL --security-opt=no-new-privileges \
    --pids-limit=16 --memory=128m --user 65534:65534 -e RATTLE_DOCKER_DEMO=1 \
    -p 127.0.0.1:18080:8080 "$image"
