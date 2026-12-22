#!/usr/bin/env bash
# Writes the folder bench.sh needs, from the running rig: ./pack.sh DIR NEW_TLSWEB [OLD_TLSWEB]
# It holds the rig's throwaway passwords (wp-config.php, wp.sql.gz): delete it after the run.
set -euo pipefail
cd "$(dirname "$0")/.."
out="$1"; umask 077; mkdir -p "$out/new" "$out/old"
./rig.sh reset
docker compose exec -T fpm tar -C /srv -cf - wordpress | gzip -1 > "$out/srv.tar.gz"
docker compose exec -T fpm cat /snap/wp.sql | gzip > "$out/wp.sql.gz"
install -m 755 "$2" "$out/new/tlsweb"
[ -z "${3:-}" ] || install -m 755 "$3" "$out/old/tlsweb"
install -m 755 bench/bench.sh "$out/bench.sh"
