#!/usr/bin/env bash
# PHP and static-file benchmark, on a quiet Linux host with Docker and 4 cores (never the development Mac).
#   ./bench.sh DIR php|static|all|pages [SECONDS]
# pages: how long visitors wait, tlsweb beside nginx, with the median, p95 and p99 of every request (ROUNDS=2, fronts alternating).
# DIR (made by pack.sh) holds new/tlsweb, old/tlsweb (static only), srv.tar.gz and wp.sql.gz.
# Everything runs in throwaway containers named rwp7-* on an internal network, with no published port, low CPU weight
# and memory caps; the exit trap removes the containers, volumes and network.
# Cores: 3 the front server, 1 and 2 PHP-FPM and the database, 0 the client. One worker per front, no access log,
# the same cipher for both (TLS_AES_128_GCM_SHA256).
set -euo pipefail
dir="$(cd "$1" && pwd)"; what="${2:-all}"; secs="${3:-25}"
P=rwp7
FPM="${FPM_IMAGE:-rwphp-fpm:rig}"
DB="mariadb:11.8@sha256:2b25eed044d8a905fc485627cd479a424b44561ae5f5a39b63cc3e89edbb20d8"
NGINX="nginx:1.29-alpine@sha256:5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de"
TOOL="${TOOL_IMAGE:?an image with h2load, openssl and curl}"
D="${DOCKER:-docker}"
clean() {
  $D ps -aq --filter "name=^$P-" | xargs -r $D rm -f >/dev/null 2>&1 || true
  $D volume rm -f $P-srv $P-sock $P-certs >/dev/null 2>&1 || true
  $D network rm $P >/dev/null 2>&1 || true
}
trap clean EXIT
clean
$D network create --internal $P >/dev/null
low=(--cpu-shares 128 --pids-limit 512 --network $P)
$D run --rm --network none -v $P-certs:/certs "$TOOL" sh -c '
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2 -subj /CN=wp.localhost \
    -addext "subjectAltName=DNS:wp.localhost" -keyout /certs/privkey.pem -out /certs/fullchain.pem 2>/dev/null
  chmod 644 /certs/*.pem'
$D run --rm --network none -v $P-srv:/srv -v "$dir":/in:ro "$FPM" sh -c '
  tar -C /srv -xzf /in/srv.tar.gz
  echo "<?php echo \"hello from php\";" > /srv/wordpress/hello.php
  head -c 1024 /dev/zero | tr "\0" x > /srv/wordpress/small.txt'

mkdir -p "$dir/conf"
sed 's/^  //' > "$dir/conf/rattle.conf" <<'C'
  root /mnt
  host wp.localhost
  root /srv/wordpress
  php /run/fpm/php-fpm.sock
  index index.php index.html
  front / /index.php
  static /wp-content/uploads
  body_max 8m
C
sed 's/^  //' > "$dir/conf/static.conf" <<'C'
  root /mnt
  host wp.localhost
  root /srv/wordpress/wp-includes
C
cat > "$dir/conf/nginx.conf" <<'C'
worker_processes 1;
events { worker_connections 1024; }
http {
  include /etc/nginx/mime.types;
  access_log off;
  sendfile on;
  keepalive_requests 10000000;
  server {
    listen 8443 ssl;
    http2 on;
    server_name wp.localhost;
    root /srv/wordpress;
    ssl_certificate /certs/fullchain.pem;
    ssl_certificate_key /certs/privkey.pem;
    ssl_protocols TLSv1.3;
    client_max_body_size 8m;
    index index.php index.html;
    location / { try_files $uri $uri/ /index.php?$args; }
    location ~ [^/]\.php(/|$) {
      fastcgi_split_path_info ^(.+?\.php)(/.*)$;
      try_files $fastcgi_script_name =404;
      set $path_info $fastcgi_path_info;
      include fastcgi_params;
      fastcgi_param PATH_INFO $path_info;
      fastcgi_param SERVER_PORT 443;
      fastcgi_param SCRIPT_FILENAME $document_root$fastcgi_script_name;
      fastcgi_pass unix:/run/fpm/php-fpm.sock;
    }
  }
}
C

front() { # front NAME nginx|BINARY CONF
  local vol=(-v $P-srv:/srv:ro -v $P-sock:/run/fpm -v $P-certs:/certs:ro)
  if [ "$2" = nginx ]; then
    $D run -d --name "$P-$1" "${low[@]}" --cpuset-cpus 3 --memory 256m "${vol[@]}" \
      -v "$dir/conf/nginx.conf":/etc/nginx/nginx.conf:ro "$NGINX" >/dev/null
  else
    $D run -d --name "$P-$1" "${low[@]}" --cpuset-cpus 3 --memory 256m --user 65534 --read-only --cap-drop ALL "${vol[@]}" \
      -v "$2":/opt/tlsweb:ro -v "$dir/conf/$3":/config/rattle.conf:ro "$TOOL" /opt/tlsweb >/dev/null
  fi
}
ip() { $D inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$P-$1"; }
client() { $D run --rm "${low[@]}" --cpuset-cpus 0 --memory 256m "$TOOL" "$@"; }
cpu_us() { $D exec "$P-$1" sh -c 'cat /sys/fs/cgroup/cpu.stat' | sed -n 's/^usage_usec //p'; }
wait_up() { # wait_up FRONT PATH WANT
  for _ in $(seq 60); do
    [ "$(client curl -sk --http2 -o /dev/null -w '%{http_code}' --connect-to "wp.localhost:443:$(ip "$1"):8443" "https://wp.localhost$2")" = "$3" ] && return 0
    sleep 1
  done
  echo "$1 does not answer $2 with $3" >&2; return 1
}
load() { # load LABEL FRONT PATH SECONDS h2load-options: one result line
  local label=$1 f=$2 path=$3 s=$4 a b out; shift 4
  a=$(cpu_us "$f")
  out=$(client h2load -t1 -D "$s" --warm-up-time=2 --tls13-ciphers=TLS_AES_128_GCM_SHA256 --connect-to "$(ip "$f"):8443" "$@" "https://wp.localhost$path" 2>&1) || true
  b=$(cpu_us "$f")
  awk -v l="$label" -v us=$((b - a)) '
    /^finished in/ { rps = $4 } /^requests:/ { ok = $8; bad = $10 + $12 } /^status codes:/ { s2 = $3; other = $5 + $7 + $9 }
    /^time for request:/ { mean = $6; max = $5 } /^Cipher:/ { c = $2 } /^Application protocol:/ { p = $3 }
    END { printf "%-34s %10s req/s  mean %-8s max %-8s ok %-8s failed %s non-2xx %s  front CPU %.0f us/req  %s %s\n", l, rps, mean, max, ok, bad, other, (ok ? us / ok : 0), p, c }' <<<"$out"
}

spread() { # spread LABEL FRONT PATH SECONDS h2load-options: how the waits are spread, in ms, without what the end cuts (status 0)
  local label=$1 f=$2 path=$3 s=$4 out; shift 4
  out=$(client sh -c 'h2load -t1 --warm-up-time=2 --tls13-ciphers=TLS_AES_128_GCM_SHA256 --log-file=/tmp/log "$@" >/tmp/out 2>&1; grep "^requests:" /tmp/out
    echo waits; cut -f2,3 /tmp/log | sort -n -k2' sh -D "$s" --connect-to "$(ip "$f"):8443" "$@" "https://wp.localhost$path") || true
  awk -v l="$label" -v s="$s" '
    /^requests:/ { bad = $10 + $12 } /^waits/ { on = 1; next } on && $1 == 0 { next } on { n++; w[n] = $2 / 1000; if ($1 != 200) other++ }
    function at(q,  i) { i = int(n * q + 0.999999); return w[i < 1 ? 1 : i] }
    END { if (!n) { print l " no answers"; exit }
      printf "%-40s %8.1f req/s  p50 %8.2f  p95 %8.2f  p99 %8.2f  max %8.2f ms  n %-6d failed %d non-200 %d\n", l, n / s, at(.5), at(.95), at(.99), w[n], n, bad, other }' <<<"$out"
}

if [ "$what" != static ]; then
  # The seeded site's own throwaway database password, from its config; never printed.
  pw="$(tar -xzOf "$dir/srv.tar.gz" wordpress/wp-config.php | sed -n "s/.*'DB_PASSWORD', *'\([^']*\)'.*/\1/p")"
  umask 077; printf 'MARIADB_RANDOM_ROOT_PASSWORD=1\nMARIADB_DATABASE=wp\nMARIADB_USER=rig\nMARIADB_PASSWORD=%s\n' "$pw" > "$dir/conf/db.env"; umask 022
  chmod 644 "$dir/wp.sql.gz" # the database server reads it as its own user; the folder stays closed
  $D run -d --name $P-db "${low[@]}" --network-alias db --cpuset-cpus 1,2 --memory 512m --env-file "$dir/conf/db.env" \
    -v "$dir/wp.sql.gz":/docker-entrypoint-initdb.d/wp.sql.gz:ro "$DB" >/dev/null
  for _ in $(seq 90); do $D exec $P-db healthcheck.sh --connect --innodb_initialized >/dev/null 2>&1 && break; sleep 1; done
  $D exec $P-db healthcheck.sh --connect --innodb_initialized >/dev/null || { echo "the database does not start" >&2; exit 1; }
  $D run -d --name $P-fpm "${low[@]}" --cpuset-cpus 1,2 --memory 900m -v $P-srv:/srv -v $P-sock:/run/fpm "$FPM" >/dev/null
  if [ "$what" = pages ]; then
    css=/wp-includes/css/dashicons.min.css
    for f in nginx tlsweb; do
      if [ $f = nginx ]; then front $f nginx; else front $f "$dir/new/tlsweb" rattle.conf; fi
      wait_up $f / 200; wait_up $f $css 200
    done
    for i in $(seq "${ROUNDS:-2}"); do for f in nginx tlsweb; do
      spread "$f, page, 1 visitor #$i" $f / 15 -c1 -m1
      spread "$f, page, 8 visitors #$i" $f / "$secs" -c8 -m1
      spread "$f, page, 32 visitors #$i" $f / "$secs" -c32 -m1
      spread "$f, page, 8 visitors, HTTP/1.1 #$i" $f / "$secs" --h1 -c8
      spread "$f, one-line script, 8 visitors #$i" $f /hello.php 6 -c8 -m1
      spread "$f, 59 KB file, 1 visitor #$i" $f $css 5 -c1 -m1
      spread "$f, 59 KB file, 32 visitors #$i" $f $css 6 -c32 -m1
      spread "$f, page beside files, 8 visitors #$i" $f / 20 -c8 -m1 > "$dir/beside" & beside=$!
      sleep 3; spread "$f, 59 KB file beside pages #$i" $f $css 12 -c4 -m1 --rps 25
      wait $beside; cat "$dir/beside"
    done; done
    exit 0
  fi
  echo "== PHP: 8 FPM workers on 2 cores, 8 requests at a time (HTTP/1.1: 8 connections; HTTP/2: 2 connections of 4 streams), $secs s each"
  for path in /hello.php /; do
    for f in nginx tlsweb; do
      if [ $f = nginx ]; then front $f nginx; else front $f "$dir/new/tlsweb" rattle.conf; fi
      wait_up $f "$path" 200
      load "$f $path h1" $f "$path" "$secs" --h1 -c8
      load "$f $path h2" $f "$path" "$secs" -c2 -m4
      $D rm -f $P-$f >/dev/null
    done
  done
fi
if [ "$what" != php ]; then
  echo "== static files without PHP over HTTP/2: 10 connections of 10 streams, builds alternating, 8 s each"
  $D run --rm --network none -v $P-srv:/srv "$FPM" sh -c 'cp /srv/wordpress/small.txt /srv/wordpress/wp-includes/'
  for b in old new; do front $b "$dir/$b/tlsweb" static.conf; wait_up $b /small.txt 200; $D pause $P-$b >/dev/null; done
  for i in 1 2 3; do
    for b in old new; do
      $D unpause $P-$b >/dev/null
      load "$b 1 KB #$i" $b /small.txt 8 -c10 -m10
      load "$b 59 KB #$i" $b /css/dashicons.min.css 8 -c10 -m10
      $D pause $P-$b >/dev/null
    done
  done
fi
