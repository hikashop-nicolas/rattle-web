#!/bin/bash
# GitHub runner setup around tools/toolchain.sh. Steps:
#   tools/ci-setup.sh docker          move Docker's data to the runner's large disk (/mnt)
#   tools/ci-setup.sh restore FILE    fill the build volume from a cached archive (tools/ci-setup.sh save)
#   tools/ci-setup.sh warm FILE       fill the build volume from scratch and archive it to FILE
#   tools/ci-setup.sh save FILE       archive the build volume (the Rattle tree, compiler, Bazel cache)
# The archive's cache key is the hash of toolchain/pin.env and Dockerfile.prebuilt (see the workflows).
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/toolchain.sh
case "${1:-}" in
    docker)
        df -h / /mnt || true
        if [[ -d /mnt && "$(docker info -f '{{.DockerRootDir}}')" != /mnt/docker ]]; then
            sudo systemctl stop docker docker.socket
            cfg=/etc/docker/daemon.json
            { [[ -f $cfg ]] && sudo cat $cfg || echo '{}'; } | jq '. + {"data-root": "/mnt/docker"}' | sudo tee $cfg.new >/dev/null
            sudo mv $cfg.new $cfg
            sudo systemctl start docker
        fi
        docker info -f 'docker root: {{.DockerRootDir}}, {{.NCPU}} cpus, {{.MemTotal}} bytes'
        sudo install -d -o "$(id -u)" -g "$(id -g)" /mnt/rw-cache
        ;;
    restore)
        tc_images . --no-h2
        zstd -dc "$2" | docker run "${tc_flags[@]}" -i -w /build "$CHECK_IMAGE" tar --warning=no-timestamp -xf - -C /build
        docker run "${tc_flags[@]}" "$CHECK_IMAGE" test -f /build/.ready
        echo "build volume restored from $2 ($(du -h "$2" | cut -f1))"
        ;;
    warm|save)
        if [[ $1 == warm ]]; then tc_images . --no-h2; tc_warm; fi
        rm -f "$2"
        docker run "${tc_flags[@]}" -w /build "$CHECK_IMAGE" tar -cf - . | zstd -q -T0 -3 -o "$2"
        echo "build volume archived to $2 ($(du -h "$2" | cut -f1))"
        ;;
    *) sed -n '2,7p' "$0" >&2; exit 2 ;;
esac
