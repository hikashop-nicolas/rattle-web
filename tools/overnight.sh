#!/bin/bash
# Manual only. No scheduler, host port, or Docker daemon settings.
set -euo pipefail
cd "$(dirname "$0")/.."
rev=3237c1496bb7566637d2bacf51c67d8c984d4e56
image=rattle-web-dev:3237c14
volume=rattle-web-3237c14
if [[ ! -d upstream/.git ]]; then
    git clone --no-checkout https://github.com/anthropics/rattle.git upstream
    git -C upstream checkout --detach "$rev"
fi
git -C upstream cat-file -e "$rev^{commit}"
mkdir -p logs
log="logs/$(date +%Y%m%d-%H%M%S).log"
echo "Logging to $log"
(
    set -euo pipefail
    docker build -t "$image" - < toolchain/Dockerfile
    flags=(--rm --platform linux/amd64 --mount "type=volume,source=$volume,target=/build")
    if ! docker run "${flags[@]}" "$image" test -f "/build/$rev.ready"; then
        git -C upstream archive "$rev" | docker run "${flags[@]}" -i "$image" tar -xf -
        docker run "${flags[@]}" "$image" touch "/build/$rev.ready"
    fi
    # Limit bootstrap parallelism inside this container on a 16 GiB VM.
    docker run "${flags[@]}" --name rattle-web-bootstrap --cpuset-cpus=0-3 \
        -e JOBS=2 -e CARGO_BUILD_JOBS=4 "$image" bash -ec '
        grep -qw avx2 /proc/cpuinfo
        cd /build/rattle
        if ! test -x build/rattle; then
            tools/bootstrap.sh
        fi
        sha256sum build/rattle'
    # Make a fresh source snapshot for each run. Reuse the compiler and Bazel cache.
    runid=$(date +%Y%m%d%H%M%S)
    package="web_$runid"
    COPYFILE_DISABLE=1 tar -cf - -C web src specs proofs BUILD.bazel smoke.py | \
        docker run "${flags[@]}" -i "$image" bash -ec 'mkdir "/build/rattle/$1"; tar -xf - -C "/build/rattle/$1"' _ "$package"
    docker run "${flags[@]}" --name rattle-web-check --cpuset-cpus=0-3 "$image" bash -ec '
        cd /build/rattle
        bazel --batch --output_user_root=/build/bazel-cache build --jobs=3 --define checked=off "//$1:web"
        install -m755 "bazel-bin/$1/web" "/build/rattle/$1/server"' _ "$package"
    docker run "${flags[@]}" --network none "$image" bash -ec '
        cd "/build/rattle/$1"
        python3 smoke.py ./server' _ "$package"
    echo "Build and smoke tests passed. Snapshot in Docker volume $volume at rattle/$package"
) 2>&1 | tee "$log"
