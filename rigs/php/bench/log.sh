#!/usr/bin/env bash
# What the log of requests costs (LOG-PLAN.md D10), on a quiet Linux host with Docker and 4 cores (never the development Mac).
#   TOOL_IMAGE=an image with h2load, openssl and curl  ./log.sh OLD_TLSWEB NEW_TLSWEB
# OLD is a build from before the log. Throwaway containers named rwlg-* on an internal network, no published port, low
# CPU weight and memory caps; the exit trap removes the containers and the network. Core 3 the server, core 0 the client.
set -euo pipefail
P=rwlg
TOOL="${TOOL_IMAGE:?an image with h2load, openssl and curl}"
D="${DOCKER:-docker}"
work="$(mktemp -d)"
clean() {
  $D ps -aq --filter "name=^$P-" | xargs -r $D rm -f >/dev/null 2>&1 || true
  $D network rm $P >/dev/null 2>&1 || true
}
trap 'clean; rm -rf "$work"' EXIT
clean
$D network create --internal $P >/dev/null
low=(--cpu-shares 128 --pids-limit 256 --network $P --memory 256m)
mkdir -p "$work/srv/dir" "$work/certs"
install -m 755 "$1" "$work/old"; install -m 755 "$2" "$work/new"
head -c 1024 /dev/zero | tr '\0' x > "$work/srv/small.txt"
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2 -subj /CN=a.localhost \
  -addext "subjectAltName=DNS:a.localhost,DNS:b.localhost" -keyout "$work/certs/privkey.pem" -out "$work/certs/fullchain.pem" 2>/dev/null
mkdir -m 777 "$work/logs"
printf 'root /srv\nhost a.localhost\nroot /srv\n' > "$work/none.conf"
printf 'root /srv\nlog /logs/access.log\nhost a.localhost\nroot /srv\n' > "$work/log.conf"
chmod -R a+rX "$work"

front() { # front NAME BINARY LINES
  $D run -d --name "$P-$1" "${low[@]}" --cpuset-cpus 3 --user 65534 --read-only --cap-drop ALL -v "$work/srv":/srv:ro \
    -v "$work/certs":/certs:ro -v "$work/logs":/logs -v "$work/$2":/opt/tlsweb:ro -v "$work/$3.conf":/config/rattle.conf:ro "$TOOL" /opt/tlsweb >/dev/null
}
ip() { $D inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$P-$1"; }
client() { $D run --rm "${low[@]}" --cpuset-cpus 0 "$TOOL" "$@"; }
cpu_us() { $D exec "$P-$1" sh -c 'cat /sys/fs/cgroup/cpu.stat' | sed -n 's/^usage_usec //p'; }
want() { # want FRONT HOST PATH CODE
  local got=
  for _ in $(seq 20); do
    got="$(client curl -sk --http2 -o /dev/null -w '%{http_code}' --connect-to "$2:443:$(ip "$1"):8443" "https://$2$3")" || true
    [ "$got" = "$4" ] && return 0; sleep 0.5
  done
  echo "$1 answers $got to $2$3, not $4" >&2; exit 1
}
load() { # load LABEL FRONT HOST PATH h2load-options
  local label=$1 f=$2 h=$3 path=$4 a b out; shift 4
  a=$(cpu_us "$f")
  out=$(client h2load -t1 -D "${SECS:-4}" --warm-up-time=1 --tls13-ciphers=TLS_AES_128_GCM_SHA256 --connect-to "$(ip "$f"):8443" "$@" "https://$h$path" 2>&1) || true
  b=$(cpu_us "$f")
  awk -v l="$label" -v us=$((b - a)) '
    /^finished in/ { rps = $4 } /^requests:/ { ok = $8; bad = $10 + $12 } /^status codes:/ { s2 = $3; s3 = $5; s4 = $7; other = $9 }
    /^time for request:/ { mean = $6 } /^Application protocol:/ { p = $3 }
    END { printf "%-34s %-9s %10s req/s  mean %-8s failed %s  2xx %s 3xx %s 4xx %s other %s  CPU %.1f us/req\n", l, p, rps, mean, bad, s2, s3, s4, other, (s2 + s3 + s4 ? us / (s2 + s3 + s4) : 0) }' <<<"$out"
}
h1=(--h1 -c10); h2=(-c10 -m10)
front old old none; front new new none; front log new log
for f in old new log; do want $f a.localhost /small.txt 200; done
$D pause $P-old $P-new $P-log >/dev/null
at() { local f=$1; shift; $D unpause $P-$f >/dev/null; "$@"; $D pause $P-$f >/dev/null; }
for i in 1 2 3; do for f in old new log; do
  at $f load "$f, file #$i" $f a.localhost /small.txt "${h1[@]}"
done; done
for i in 1 2 3; do for f in old new log; do
  at $f load "$f, file #$i" $f a.localhost /small.txt "${h2[@]}"
done; done
