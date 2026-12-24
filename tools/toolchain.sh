#!/bin/bash
# The pinned toolchain, for the Mac (one Docker host) and CI alike. Source it, or run a step:
#   tools/toolchain.sh upstream          fetch the Rattle tree at RATTLE_REV into upstream/
#   tools/toolchain.sh images [DIR]      build the check and h2tools images (Dockerfiles from DIR)
#   tools/toolchain.sh volume            fill the build volume once (Rattle tree, compiler, web/)
#   tools/toolchain.sh warm              volume, then build //library/std (antt, Rust, std) into its cache
#   tools/toolchain.sh devbox            volume, then start the rw-dev container used by the trials
# The pin is toolchain/pin.env; RW_JOBS sets Bazel's --jobs (default 6).
set -euo pipefail
tc_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../toolchain/pin.env
source "$tc_root/toolchain/pin.env"
RW_JOBS="${RW_JOBS:-6}"

tc_upstream() {
    local up="$tc_root/upstream"
    if [[ ! -e "$up" && ! -L "$up" ]]; then
        git init -q "$up"
        git -C "$up" remote add origin "$RATTLE_REPO"
    fi
    if ! git -C "$up" cat-file -e "$RATTLE_REV^{commit}" 2>/dev/null; then
        git -C "$up" fetch -q --depth=1 "$RATTLE_REPO" "$RATTLE_REV"
    fi
    git -C "$up" cat-file -e "$RATTLE_REV:rattle"
}

tc_images() { # [DIR holding Dockerfile.prebuilt and tests/h2tools.Dockerfile] [--no-h2]
    local dir="${1:-$tc_root}" args=() k
    # Build arguments for Dockerfile.prebuilt, all from the pin (bash 3.2 on macOS: no mapfile).
    for k in BAZEL_VERSION BAZEL_SHA RATTLE_ARCHIVE_URL RATTLE_ARCHIVE_SHA RATTLE_BINARY_SHA; do
        args+=(--build-arg "$k=${!k}")
    done
    docker build -q "${args[@]}" -t "$CHECK_IMAGE" - < "$dir/toolchain/Dockerfile.prebuilt" >/dev/null
    if [[ "${2:-}" != --no-h2 ]]; then
        docker build -q -t "$H2_IMAGE" -f "$dir/tests/h2tools.Dockerfile" "$dir/tests" >/dev/null
    fi
}

tc_flags=(--rm --mount "type=volume,source=$BUILD_VOLUME,target=/build")

tc_volume() {
    if ! docker run "${tc_flags[@]}" "$CHECK_IMAGE" test -f /build/.ready; then
        tc_upstream
        git -C "$tc_root/upstream" archive "$RATTLE_REV" | docker run "${tc_flags[@]}" -i "$CHECK_IMAGE" tar -xf - -C /build
        docker run "${tc_flags[@]}" -w /build "$CHECK_IMAGE" bash -ec 'install -D /opt/rattle rattle/build/rattle; mkdir -p rattle/web; touch .ready'
    fi
}

tc_warm() {
    tc_volume
    docker run "${tc_flags[@]}" "$CHECK_IMAGE" \
        bazel --batch --output_user_root=/build/cache build --jobs="$RW_JOBS" --define checked=off //library/std
}

tc_devbox() {
    tc_volume
    if [[ "$(docker inspect -f '{{.State.Running}}' rw-dev 2>/dev/null || true)" != true ]]; then
        docker rm -f rw-dev >/dev/null 2>&1 || true
        docker run -d --name rw-dev --platform linux/amd64 \
            --mount "type=volume,source=$BUILD_VOLUME,target=/build" "$CHECK_IMAGE" sleep infinity >/dev/null
    fi
    docker exec rw-dev bash -ec 'install -D /opt/rattle /build/rattle/build/rattle; mkdir -p /build/rattle/web'
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    case "${1:-}" in
        upstream) tc_upstream; echo "Rattle sources ready at $RATTLE_REV" ;;
        images) tc_images "${2:-}" "${3:-}" ;;
        volume) tc_volume ;;
        warm) tc_warm ;;
        devbox) tc_devbox; echo "rw-dev running ($CHECK_IMAGE, volume $BUILD_VOLUME)" ;;
        *) sed -n '2,9p' "$0" >&2; exit 2 ;;
    esac
fi
