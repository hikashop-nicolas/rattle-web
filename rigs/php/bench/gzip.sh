#!/usr/bin/env bash
# What compression costs and saves (COMPRESSION-PLAN.md phase 5), on a quiet Linux host with Docker and 4 cores (never the
# development Mac).
#   TOOL_IMAGE=an image with h2load, openssl and curl  ./gzip.sh TLSWEB FILES
# FILES holds post.html, style.css and script.js, saved from the rig. Files only: PHP's time would hide the difference.
# Throwaway containers named rwgz-* on an internal network, no published port, low CPU weight and memory caps; the exit
# trap removes the containers and the network. Core 3 the server (nginx: one worker), core 0 the clients.
set -euo pipefail
P=rwgz
TOOL="${TOOL_IMAGE:?an image with h2load, openssl and curl}"
NGINX="nginx:1.29-alpine@sha256:5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de"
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
mkdir -p "$work/srv" "$work/certs"
install -m 755 "$1" "$work/tlsweb"
cp "$2/post.html" "$2/style.css" "$2/script.js" "$work/srv/"
head -c 1024 "$2/post.html" > "$work/srv/small.html"
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2 -subj /CN=a.localhost \
  -addext "subjectAltName=DNS:a.localhost" -keyout "$work/certs/privkey.pem" -out "$work/certs/fullchain.pem" 2>/dev/null
printf 'root /srv\nhost a.localhost\nroot /srv\n' > "$work/off.conf"
printf 'root /srv\nhost a.localhost\nroot /srv\ncompress on\n' > "$work/on.conf"
cat > "$work/nginx.conf" <<'C'
worker_processes 1;
events { worker_connections 1024; }
http {
  include /etc/nginx/mime.types;
  access_log off;
  sendfile on;
  keepalive_requests 10000000;
  gzip on; gzip_vary on; gzip_min_length 512; gzip_comp_level 2; gzip_types text/css application/javascript;
  server {
    listen 8443 ssl;
    http2 on;
    server_name a.localhost;
    root /srv;
    ssl_certificate /certs/fullchain.pem;
    ssl_certificate_key /certs/privkey.pem;
    ssl_protocols TLSv1.3;
  }
}
C
chmod -R a+rX "$work"

front() { # front NAME nginx|CONF
  if [ "$2" = nginx ]; then
    $D run -d --name "$P-$1" "${low[@]}" --cpuset-cpus 3 -v "$work/srv":/srv:ro -v "$work/certs":/certs:ro \
      -v "$work/nginx.conf":/etc/nginx/nginx.conf:ro "$NGINX" >/dev/null
  else
    $D run -d --name "$P-$1" "${low[@]}" --cpuset-cpus 3 --user 65534 --read-only --cap-drop ALL -v "$work/srv":/srv:ro \
      -v "$work/certs":/certs:ro -v "$work/tlsweb":/opt/tlsweb:ro -v "$work/$2.conf":/config/rattle.conf:ro "$TOOL" /opt/tlsweb >/dev/null
  fi
}
ip() { $D inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$P-$1"; }
client() { $D run --rm "${low[@]}" --cpuset-cpus 0 "$TOOL" "$@"; }
cpu_us() { $D exec "$P-$1" sh -c 'cat /sys/fs/cgroup/cpu.stat' | sed -n 's/^usage_usec //p'; }
size() { # size FRONT PATH: the body's bytes as they are sent
  local got=
  for _ in $(seq 20); do
    got="$(client curl -sk --http2 -H 'Accept-Encoding: gzip' -o /dev/null -w '%{http_code} %{size_download}' --connect-to "a.localhost:443:$(ip "$1"):8443" "https://a.localhost$2")" || true
    [ "${got%% *}" = 200 ] && { echo "${got#* }"; return 0; }; sleep 0.5
  done
  echo "$1 answers $got to $2" >&2; exit 1
}
load() { # load FRONT PATH LABEL h2load-options
  local f=$1 path=$2 label=$3 a b out; shift 3
  a=$(cpu_us "$f")
  out=$(client h2load -t1 -D "${SECS:-3}" --warm-up-time=1 --tls13-ciphers=TLS_AES_128_GCM_SHA256 -H 'accept-encoding: gzip' --connect-to "$(ip "$f"):8443" "$@" "https://a.localhost$path" 2>&1) || true
  b=$(cpu_us "$f")
  awk -v l="$f $path $label" -v us=$((b - a)) '
    /^finished in/ { rps = $4 } /^requests:/ { bad = $10 + $12 } /^status codes:/ { ok = $3; other = $5 + $7 + $9 } /^time for request:/ { mean = $6 }
    END { printf "%-24s %10s req/s  mean %-8s failed %s other %s  CPU %.0f us/req\n", l, rps, mean, bad, other, (ok ? us / ok : 0) }' <<<"$out"
}
fronts=(off on nginx)
front off off; front on on; front nginx nginx
for path in /small.html /post.html /style.css /script.js; do
  line="$path:"; for f in "${fronts[@]}"; do n="$(size "$f" "$path")"; line+="  $f $n bytes"; done; echo "$line"
done
for f in "${fronts[@]}"; do $D pause "$P-$f" >/dev/null; done
for path in /small.html /post.html /style.css /script.js; do
  for proto in h1 h2; do for f in "${fronts[@]}"; do
    if [ $proto = h1 ]; then opt=(--h1 -c10); else opt=(-c5 -m2); fi
    $D unpause "$P-$f" >/dev/null; load "$f" "$path" "$proto" "${opt[@]}"; $D pause "$P-$f" >/dev/null
  done; done
done
echo "== another visitor asks for a small file 500 times on one connection, while 4 visitors keep downloading script.js"
for f in "${fronts[@]}"; do
  $D unpause "$P-$f" >/dev/null
  client h2load --h1 -c4 -t1 -D 8 -H 'accept-encoding: gzip' --connect-to "$(ip "$f"):8443" https://a.localhost/script.js >/dev/null 2>&1 & bg=$!
  sleep 1.5; printf '%-6s ' "$f"
  $D run --rm "${low[@]}" --cpuset-cpus 1 "$TOOL" curl -sk --http1.1 -o /dev/null -w '%{num_connects} %{time_starttransfer} %{time_total}\n' \
    --connect-to "a.localhost:443:$(ip "$f"):8443" "https://a.localhost/small.html?[1-500]" | awk '$1 == 0 { print $3 * 1000 }' | sort -n |
    awk '{ t[NR] = $1 } END { printf "half below %.2f ms, 99 %% below %.2f ms, longest %.2f ms, %d requests\n", t[int((NR + 1) / 2)], t[int(NR * 0.99)], t[NR], NR }'
  wait $bg || true; $D pause "$P-$f" >/dev/null
done
