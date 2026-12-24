#!/usr/bin/env bash
# What a new connection costs, over IPv4 and IPv6 (IPV6-PLAN.md), on a quiet Linux host with Docker and 4 cores (never the development Mac).
#   TOOL_IMAGE=an image with openssl, curl and bash  ./connect.sh OLD_TLSWEB NEW_TLSWEB
# Every connection is a full handshake and one request. "200 open": beside 200 connections that say nothing, all of them counted for
# the limit per address. Throwaway containers named rwco-* on an internal network, no published port, low CPU weight and memory
# caps; the exit trap removes the containers and the network. Core 3 the server, core 0 the client.
set -euo pipefail
P=rwco
TOOL="${TOOL_IMAGE:?an image with openssl, curl and bash}"
D="${DOCKER:-docker}"
work="$(mktemp -d)"
clean() {
  $D ps -aq --filter "name=^$P-" | xargs -r $D rm -f >/dev/null 2>&1 || true
  $D network rm $P >/dev/null 2>&1 || true
}
trap 'clean; rm -rf "$work"' EXIT
clean
$D network create --internal --ipv6 --subnet fd52:7763::/64 $P >/dev/null
low=(--cpu-shares 128 --pids-limit 512 --network $P --memory 256m)
mkdir -p "$work/srv" "$work/certs"
install -m 755 "$1" "$work/old"; install -m 755 "$2" "$work/new"
echo ok > "$work/srv/small.txt"
printf 'connections_per_address 250\nroot /srv\n' > "$work/rattle.conf"
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2 -subj /CN=localhost -keyout "$work/certs/privkey.pem" -out "$work/certs/fullchain.pem" 2>/dev/null
chmod -R a+rX "$work"
for f in old new; do
  $D run -d --name "$P-$f" "${low[@]}" --cpuset-cpus 3 --user 65534 --read-only --cap-drop ALL -v "$work/srv":/srv:ro \
    -v "$work/certs":/certs:ro -v "$work/$f":/opt/tlsweb:ro -v "$work/rattle.conf":/config/rattle.conf:ro "$TOOL" /opt/tlsweb >/dev/null
done
ip4() { $D inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$P-$1"; }
ip6() { echo "[$($D inspect -f '{{range .NetworkSettings.Networks}}{{.GlobalIPv6Address}}{{end}}' "$P-$1")]"; }
cpu_us() { $D exec "$P-$1" cat /sys/fs/cgroup/cpu.stat | sed -n 's/^usage_usec //p'; }
client() { $D run --rm "${low[@]}" --cpuset-cpus 0 "$TOOL" "$@"; }
$D pause $P-old $P-new >/dev/null
load() { # load LABEL FRONT ADDRESS OPEN
  local a b n
  $D unpause "$P-$2" >/dev/null
  a=$(cpu_us "$2")
  n=$(client bash -c 'exec 3>/dev/null; for i in $(seq '"$4"'); do exec {f}<>/dev/tcp/'"${3//[\[\]]/}"'/8443; done
    openssl s_time -connect '"$3"':8443 -new -www /small.txt -time '"${SECS:-4}"' 2>/dev/null' | awk '/real seconds/ { print $1 }')
  b=$(cpu_us "$2")
  awk -v l="$1" -v n="${n:-0}" -v us=$((b - a)) -v s="${SECS:-4}" 'BEGIN { printf "%-28s %6d connections, %7.1f/s, CPU %.1f us each\n", l, n, n / s, n ? us / n : 0 }'
  $D pause "$P-$2" >/dev/null
}
for i in 1 2 3; do
  load "old, IPv4 #$i" old "$(ip4 old)" 0
  load "new, IPv4 #$i" new "$(ip4 new)" 0
  load "new, IPv6 #$i" new "$(ip6 new)" 0
  load "old, IPv4, 200 open #$i" old "$(ip4 old)" 200
  load "new, IPv4, 200 open #$i" new "$(ip4 new)" 200
  load "new, IPv6, 200 open #$i" new "$(ip6 new)" 200
done
