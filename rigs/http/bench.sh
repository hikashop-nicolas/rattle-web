#!/usr/bin/env bash
# What port80 costs HTTPS, and one redirect beside nginx's (PORT80-PLAN.md phase 5), on a quiet Linux host with Docker and 4 cores
# (never the development Mac).
#   TOOL_IMAGE=an image with h2load, openssl, curl and python3  ./bench.sh MAIN_TLSWEB NEW_TLSWEB PORT80
# PART=https or PART=plain runs one half: what HTTPS loses, or port80 beside nginx and its memory.
# Throwaway containers named rwp80-* on an internal network, no published port, low CPU weight and memory caps; the exit trap removes the
# containers and the network. Core 3 HTTPS, core 0 its client, core 2 port80 (or core 3 where said), core 1 the clients of port 80.
set -euo pipefail
P=rwp80
TOOL="${TOOL_IMAGE:?an image with h2load, openssl, curl and python3}"
AB="httpd:2.4-alpine@sha256:5f1037c652aeef1cba075073b478cccb3427c3926acf939f838f3eba33425b34"
NGINX="nginx:1.29-alpine@sha256:5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de"
SECS="${SECS:-4}"
work="$(mktemp -d)"
clean() { docker ps -aq --filter "name=^$P-" | xargs -r docker rm -f >/dev/null 2>&1 || true; docker network rm $P >/dev/null 2>&1 || true; }
trap 'clean; rm -rf "$work"' EXIT
clean
docker network create --internal $P >/dev/null
low=(--cpu-shares 128 --pids-limit 256 --network $P --memory 256m)
mkdir -p "$work/srv" "$work/certs"
install -m 755 "$1" "$work/main"; install -m 755 "$2" "$work/new"; install -m 755 "$3" "$work/port80"
head -c 1024 /dev/zero | tr '\0' x > "$work/srv/small.txt"
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2 -subj /CN=a.localhost \
  -keyout "$work/certs/privkey.pem" -out "$work/certs/fullchain.pem" 2>/dev/null
printf 'root /srv\nhost a.localhost\nroot /srv\n' > "$work/main.conf"
printf 'http_port 80\nhttp_connections 1024\nroot /srv\nhost a.localhost\nroot /srv\n' > "$work/new.conf"
printf 'worker_processes 1;\nevents { worker_connections 1024; }\nhttp { access_log off; server { listen 80 default_server; return 308 https://$host$request_uri; } }\n' > "$work/nginx.conf"
cat > "$work/hold.py" <<'PY'
# hold.py IP N KIND SECONDS: keeps N connections open; idle: sends half a head; full: asks for a long reply and reads none of it.
import socket, sys, time
ip, n, kind = sys.argv[1], int(sys.argv[2]), sys.argv[3]
req = b"GET /" if kind == "idle" else b"GET /?" + b"[" * 7900 + b" HTTP/1.1\r\nHost: a.localhost\r\n\r\n"
hold, told, end = [], False, time.time() + int(sys.argv[4])
while time.time() < end:
    while len(hold) < n:
        s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 2048); s.connect((ip, 80)); s.sendall(req); hold.append((time.time(), s))
    if not told: told = True; print("held", flush=True)
    # port80 closes them after 10 s: replace each before that.
    while hold and hold[0][0] < time.time() - 8: hold.pop(0)[1].close()
    time.sleep(.05)
PY
chmod -R a+rX "$work"

run() { docker run -d --name "$P-$1" "${low[@]}" --read-only --cap-drop ALL --user 65534 "${@:2}" >/dev/null; }
https() { run "$1" --cpuset-cpus 3 -v "$work/srv":/srv:ro -v "$work/certs":/certs:ro -v "$work/$1":/opt/tlsweb:ro -v "$work/$1.conf":/config/rattle.conf:ro "$TOOL" /opt/tlsweb; }
port80() { # port80 CORE docker-options...
  docker rm -f $P-port80 >/dev/null 2>&1 || true
  run port80 --cpuset-cpus "$1" --sysctl net.ipv4.ip_unprivileged_port_start=80 --sysctl "net.ipv4.tcp_wmem=4096 8192 16384" --ulimit nofile=4096 "${@:2}" \
    -v "$work/port80":/opt/port80:ro -v "$work/new.conf":/config/rattle.conf:ro "$TOOL" /opt/port80
  sleep .5
}
ip() { docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$P-$1"; }
cpu_us() { docker exec "$P-$1" cat /sys/fs/cgroup/cpu.stat | sed -n 's/^usage_usec //p'; }
rss() { docker exec "$P-$1" sh -c 'sed -n "s/^VmRSS: *//p" /proc/1/status'; }
ab() { # ab CORE options...: failed requests and requests per second
  docker run --rm "${low[@]}" --cpuset-cpus "$1" "$AB" ab -q -r -t "$SECS" -n 10000000 "${@:2}" 2>&1
}
h2() { docker run --rm "${low[@]}" --cpuset-cpus 0 "$TOOL" h2load -t1 -D "$SECS" --warm-up-time=1 --tls13-ciphers=TLS_AES_128_GCM_SHA256 --connect-to "$(ip "$1"):8443" "${@:2}" https://a.localhost/small.txt 2>&1 \
  | awk '/^finished in/ { r = $4 } /^status codes:/ { s = $3 } END { printf "%s req/s (%s ok)", r, s }'; }
hs() { ab 0 -c 8 -f TLS1.3 -H "Host: a.localhost" "https://$(ip "$1"):8443/small.txt" | awk '/^Requests per second/ { r = $4 } /^Failed/ { f = $3 } /^Non-2xx/ { n = $3 } END { printf "%s handshakes/s (%s failed, %d other)", r, f, n }'; }
row() { # row LABEL FRONT
  local a b c; a=$(h2 "$2" --h1 -c10); b=$(h2 "$2" -c10 -m10); c=$(hs "$2")
  printf '%-46s h1 %s | h2 %s | %s\n' "$1" "$a" "$b" "$c"
}
flood() { # 512 connections that never finish their head, and as many redirects as core 1 can ask for, until unflood
  docker run -d --name $P-hold "${low[@]}" --cpuset-cpus 1 -v "$work/hold.py":/hold.py:ro "$TOOL" python3 /hold.py "$(ip port80)" 512 idle 600 >/dev/null
  docker run -d --name $P-ab "${low[@]}" --cpuset-cpus 1 "$AB" ab -q -r -t 600 -n 100000000 -c 64 -H "Host: a.localhost" "http://$(ip port80)/a/page?x=1" >/dev/null
  sleep 1; F0=$(cpu_us port80); T0=$(date +%s%N)
}
unflood() {
  local b t; b=$(cpu_us port80); t=$(date +%s%N)
  awk -v u=$((b - F0)) -v n=$((t - T0)) 'BEGIN { printf "%-46s port80 used %.0f %% of a core meanwhile\n", "", u * 100000 / n }'
  docker rm -f $P-hold $P-ab >/dev/null
}

echo "host: $(nproc) cores, kernel $(uname -r), load $(cut -d' ' -f1-3 /proc/loadavg)"
if [ "${PART:-https}" = https ]; then
https main; https new; sleep 1; docker pause $P-new >/dev/null
row "main" main
docker rm -f $P-main >/dev/null; docker unpause $P-new >/dev/null
row "new, port80 not running" new
port80 2; row "new, port80 idle on core 2" new
flood; row "new, port80 flooded on core 2" new; unflood
port80 3; flood; row "new, port80 flooded on HTTPS's core" new; unflood
port80 3 --cpus 0.2; flood; row "the same, port80 limited to 0.2 core" new; unflood
docker rm -f $P-new >/dev/null
fi
[ "${PART:-plain}" = plain ] || exit 0

run nginx --cpuset-cpus 2 --user 0 --cap-add NET_BIND_SERVICE --cap-add SETUID --cap-add SETGID --cap-add CHOWN --tmpfs /var/cache/nginx --tmpfs /run \
  -v "$work/nginx.conf":/etc/nginx/nginx.conf:ro "$NGINX"
port80 2; sleep 1
for f in nginx port80 nginx port80; do
  a=$(cpu_us $f); out=$(ab 1 -c 32 -H "Host: a.localhost" "http://$(ip $f)/a/page?x=1"); b=$(cpu_us $f)
  awk -v f=$f -v us=$((b - a)) '/^Complete/ { n = $3 } /^Failed/ { bad = $3 } /^Non-2xx/ { r = $3 } /^Requests per second/ { s = $4 }
    END { printf "%-46s %s redirects/s, a new connection each (%d of %d are 308, %d failed), CPU %.1f us each\n", f, s, r, n, bad, us / n }' <<<"$out"
done
port80 2; echo "port80 memory at rest: $(rss port80)"
for k in idle full; do
  docker run -d --name $P-hold "${low[@]}" --cpuset-cpus 1 -v "$work/hold.py":/hold.py:ro "$TOOL" python3 /hold.py "$(ip port80)" 512 $k 60 >/dev/null
  for _ in $(seq 100); do [ -n "$(docker logs $P-hold 2>&1)" ] && break; sleep .1; done; sleep 1
  echo "port80 memory, 512 connections, $k: $(rss port80); a request is still answered: $(docker run --rm "${low[@]}" --cpuset-cpus 0 "$TOOL" curl -s -o /dev/null -w '%{http_code} in %{time_total} s' -H 'Host: a.localhost' "http://$(ip port80)/x")"
  docker rm -f $P-hold >/dev/null
done
