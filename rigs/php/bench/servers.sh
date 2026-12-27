#!/usr/bin/env bash
# tlsweb beside nginx, Caddy and Apache, on a quiet Linux host with Docker and 4 cores (never the development Mac).
#   TOOL_IMAGE=an image with h2load, openssl and curl  ./servers.sh DIR [ROUNDS]
# DIR is made by pack.sh. One line per measurement: server, case, requests a second, MB a second, mean time, CPU per request, failures.
# Every server alike: core 3 alone, no log of requests, no compression, TLS 1.3, a P-256 certificate,
# the same files and the same PHP-FPM (8 workers on cores 1 and 2). Else their settings are the usual ones.
# The cipher: TLS_AES_128_GCM_SHA256 for all where the case ends in "aes"; where it ends in "own", what the server picks for a
# client that offers all three in the order of browsers (AES-128, ChaCha20, AES-256). The last word of each line names the one used.
# The client has core 0 when PHP works, and cores 0 to 2 for files and new connections, so that it is not what is measured.
# Throwaway containers named rwsv-* on an internal network, no published port, low CPU weight and memory caps; the exit trap
# removes the containers, the volumes and the network.
set -euo pipefail
dir="$(cd "$1" && pwd)"; rounds="${2:-2}"
P=rwsv
FPM="${FPM_IMAGE:-rwphp-fpm:rig}"
DB="mariadb:11.8@sha256:2b25eed044d8a905fc485627cd479a424b44561ae5f5a39b63cc3e89edbb20d8"
NGINX="nginx:1.29-alpine@sha256:5616878291a2eed594aee8db4dade5878cf7edcb475e59193904b198d9b830de"
CADDY="caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0"
APACHE="httpd:2.4-alpine@sha256:5f1037c652aeef1cba075073b478cccb3427c3926acf939f838f3eba33425b34"
TOOL="${TOOL_IMAGE:?an image with h2load, openssl and curl}"
D="${DOCKER:-docker}"
clean() {
  $D ps -aq --filter "name=^$P-" | xargs -r $D rm -f >/dev/null 2>&1 || true
  $D volume rm -f $P-srv $P-sock $P-certs >/dev/null 2>&1 || true
  $D network rm $P >/dev/null 2>&1 || true
  rm -f "$dir/conf/db.env"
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
  cd /srv/wordpress
  echo "<?php echo \"hello from php\";" > hello.php
  head -c 1024 /dev/zero | tr "\0" x > small.txt
  head -c 10485760 /dev/urandom > big.zip'

mkdir -p "$dir/conf"
cat > "$dir/conf/rattle.conf" <<'C'
root /srv/wordpress
host wp.localhost
root /srv/wordpress
php /run/fpm/php-fpm.sock
index index.php index.html
front / /index.php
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
    index index.php index.html;
    location / { try_files $uri $uri/ /index.php?$args; }
    location ~ \.php$ {
      include fastcgi_params;
      fastcgi_param SERVER_PORT 443;
      fastcgi_param SCRIPT_FILENAME $document_root$fastcgi_script_name;
      fastcgi_pass unix:/run/fpm/php-fpm.sock;
    }
  }
}
C
cat > "$dir/conf/Caddyfile" <<'C'
{
  admin off
  persist_config off
  auto_https off
  default_sni wp.localhost
}
https://wp.localhost:8443, https://:8443 {
  tls /certs/fullchain.pem /certs/privkey.pem {
    protocols tls1.3
  }
  root * /srv/wordpress
  php_fastcgi unix//run/fpm/php-fpm.sock {
    env SERVER_PORT 443
  }
  file_server
}
C
cat > "$dir/conf/httpd.conf" <<'C'
ServerRoot /usr/local/apache2
LoadModule mpm_event_module modules/mod_mpm_event.so
LoadModule unixd_module modules/mod_unixd.so
LoadModule authz_core_module modules/mod_authz_core.so
LoadModule mime_module modules/mod_mime.so
LoadModule dir_module modules/mod_dir.so
LoadModule ssl_module modules/mod_ssl.so
LoadModule http2_module modules/mod_http2.so
LoadModule proxy_module modules/mod_proxy.so
LoadModule proxy_fcgi_module modules/mod_proxy_fcgi.so
User www-data
Group www-data
Listen 8443
ServerName wp.localhost
ErrorLog /proc/self/fd/2
LogLevel error
TypesConfig conf/mime.types
MaxKeepAliveRequests 0
Protocols h2 http/1.1
SSLEngine on
SSLProtocol TLSv1.3
SSLCertificateFile /certs/fullchain.pem
SSLCertificateKeyFile /certs/privkey.pem
DocumentRoot /srv/wordpress
DirectoryIndex index.php index.html
<Directory /srv/wordpress>
  AllowOverride None
  Require all granted
  FallbackResource /index.php
</Directory>
<FilesMatch \.php$>
  SetHandler "proxy:unix:/run/fpm/php-fpm.sock|fcgi://localhost/"
</FilesMatch>
C

front() { # front NAME
  local run=($D run -d --name "$P-$1" "${low[@]}" --cpuset-cpus 3 --memory 512m -v $P-srv:/srv:ro -v $P-sock:/run/fpm -v $P-certs:/certs:ro)
  case $1 in
    tlsweb) "${run[@]}" --user 65534 --read-only --cap-drop ALL -v "$dir/new/tlsweb":/opt/tlsweb:ro \
              -v "$dir/conf/rattle.conf":/config/rattle.conf:ro "$TOOL" /opt/tlsweb ;;
    nginx) "${run[@]}" -v "$dir/conf/nginx.conf":/etc/nginx/nginx.conf:ro "$NGINX" ;;
    caddy) "${run[@]}" -v "$dir/conf/Caddyfile":/etc/caddy/Caddyfile:ro "$CADDY" ;;
    apache) "${run[@]}" -v "$dir/conf/httpd.conf":/usr/local/apache2/conf/httpd.conf:ro "$APACHE" ;;
  esac >/dev/null
}
ip() { $D inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$P-$1"; }
client() { $D run --rm "${low[@]}" --cpuset-cpus "$cores" --memory 256m "$TOOL" "$@"; }
stat() { $D exec "$P-$1" cat "/sys/fs/cgroup/$2"; }
cpu_us() { stat "$1" cpu.stat | sed -n 's/^usage_usec //p'; }
get() { client curl -sk --http2 -o /dev/null -w '%{http_code} %{size_download} %{http_version}' --connect-to "wp.localhost:443:$(ip "$1"):8443" "https://wp.localhost$2"; }
AES=TLS_AES_128_GCM_SHA256
OWN=TLS_AES_128_GCM_SHA256:TLS_CHACHA20_POLY1305_SHA256:TLS_AES_256_GCM_SHA384
cipher=$AES
load() { # load CASE FRONT PATH SECONDS h2load-options
  local label=$1 f=$2 path=$3 s=$4 a b out; shift 4
  a=$(cpu_us "$f")
  out=$(client h2load -D "$s" --warm-up-time=2 --tls13-ciphers="$cipher" --connect-to "$(ip "$f"):8443" "$@" "https://wp.localhost$path" 2>&1) || true
  b=$(cpu_us "$f")
  awk -v f="$f" -v l="$label" -v us=$((b - a)) -v s="$s" '
    /^finished in/ { rps = $4 } /^requests:/ { bad = $10 + $12 } /^status codes:/ { other = $5 + $7 + $9 } /^time for request:/ { mean = $6 }
    /^traffic:/ { gsub(/[()]/, "", $3); mb = $3 / s / 1e6 } /^Cipher:/ { c = $2 } /^Application protocol:/ { p = $3 }
    END { printf "%-7s %-16s %9.1f req/s %7.1f MB/s  mean %-8s CPU %6.0f us/req  failed %s other %s  %s %s\n", f, l, rps, mb, mean, (rps ? us / rps / (s + 2) : 0), bad, other, p, c }' <<<"$out"
}
connect() { # connect FRONT: full handshakes, each with one request for 1 KB, from three clients with an address each
  local f=$1 a b n i at out; at=$(ip "$f"); out="$(mktemp -d)"
  a=$(cpu_us "$f")
  for i in 0 1 2; do
    $D run --rm "${low[@]}" --cpuset-cpus $i "$TOOL" openssl s_time -connect "$at:8443" -new -www /small.txt -time 6 > "$out/$i" 2>/dev/null &
  done; wait || true
  b=$(cpu_us "$f")
  n=$(cat "$out"/? | awk '/real seconds/ { n += $1 } END { print n + 0 }'); rm -rf "$out"
  awk -v f="$f" -v n="$n" -v us=$((b - a)) 'BEGIN { printf "%-7s %-16s %9.1f a second            CPU %6.0f us each\n", f, "new connections", n / 6, n ? us / n : 0 }'
}

# The seeded site's own throwaway database password, from its config; never printed.
pw="$(tar -xzOf "$dir/srv.tar.gz" wordpress/wp-config.php | sed -n "s/.*'DB_PASSWORD', *'\([^']*\)'.*/\1/p")"
(umask 077; printf 'MARIADB_RANDOM_ROOT_PASSWORD=1\nMARIADB_DATABASE=wp\nMARIADB_USER=rig\nMARIADB_PASSWORD=%s\n' "$pw" > "$dir/conf/db.env")
chmod 644 "$dir/wp.sql.gz" # the database server reads it as its own user; the folder stays closed
$D run -d --name $P-db "${low[@]}" --network-alias db --cpuset-cpus 1,2 --memory 512m --env-file "$dir/conf/db.env" \
  -v "$dir/wp.sql.gz":/docker-entrypoint-initdb.d/wp.sql.gz:ro "$DB" >/dev/null
for _ in $(seq 90); do $D exec $P-db healthcheck.sh --connect --innodb_initialized >/dev/null 2>&1 && break; sleep 1; done
$D exec $P-db healthcheck.sh --connect --innodb_initialized >/dev/null || { echo "the database does not start" >&2; exit 1; }
$D run -d --name $P-fpm "${low[@]}" --cpuset-cpus 1,2 --memory 900m -v $P-srv:/srv -v $P-sock:/run/fpm "$FPM" >/dev/null

css=/wp-includes/css/dashicons.min.css
all=(tlsweb nginx caddy apache)
cores=0
for f in "${all[@]}"; do
  front $f
  for _ in $(seq 60); do case "$(get $f / || true)" in "200 "*) break;; esac; sleep 0.5; done
  case "$(get $f / || true)" in "200 "*) ;; *) $D logs $P-$f 2>&1 | tail -5; echo "$f does not answer" >&2; exit 1;; esac
  echo "$f: page $(get $f /)  script $(get $f /hello.php)  1 KB $(get $f /small.txt)  59 KB $(get $f $css)  10 MB $(get $f /big.zip)"
done
for f in "${all[@]}"; do $D pause $P-$f >/dev/null; done
S="${SECS:-5}"
for i in $(seq "$rounds"); do
  echo "== round $i"
  for f in "${all[@]}"; do
    $D unpause $P-$f >/dev/null
    cores=0-2
    for c in aes own; do
      case $c in aes) cipher=$AES ;; own) cipher=$OWN ;; esac
      load "1 KB h1 $c" $f /small.txt "$S" -t3 --h1 -c30
      load "1 KB h2 $c" $f /small.txt "$S" -t3 -c6 -m5
      load "59 KB h1 $c" $f $css "$S" -t3 --h1 -c30
      load "59 KB h2 $c" $f $css "$S" -t3 -c6 -m5
      load "10 MB h1 $c" $f /big.zip "$S" -t3 --h1 -c3
      load "10 MB h2 $c" $f /big.zip "$S" -t3 -c3 -m1
    done
    connect $f
    cores=0
    load "script h1" $f /hello.php "$S" -t1 --h1 -c8 # with the cipher the server picks, as are the next two
    load "script h2" $f /hello.php "$S" -t1 -c2 -m4
    load "page h2" $f / $((S * 5 / 2)) -t1 -c2 -m4
    echo "$f memory of its own: $(stat $f memory.stat | awk '$1 == "anon" { printf "%.1f MB", $2 / 1e6 }')"
    $D pause $P-$f >/dev/null
  done
done
