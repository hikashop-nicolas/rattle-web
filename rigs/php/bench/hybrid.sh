#!/usr/bin/env bash
# What X25519MLKEM768 adds to a new connection (PQ-PLAN.md phase 5), on a quiet Linux host with Docker and 4 cores (never the development Mac).
#   TOOL_IMAGE=an image with OpenSSL 3.5 or later and bash  ./hybrid.sh TLSWEB...
# OTHERS=1 adds nginx, Caddy and Apache, from the images that servers.sh names (keep it in the same folder).
# Every connection is a full handshake and one request for 1 KB; the client offers X25519 alone, then a share for both, the hybrid first, as
# browsers do. The last word of each line names the group that the server picked. Throwaway containers
# named rwhy-* on an internal network, no published port, low CPU weight and memory caps; the exit trap removes them and the network.
# Core 3 the server, cores 0 to 2 a client each.
set -euo pipefail
P=rwhy
TOOL="${TOOL_IMAGE:?an image with OpenSSL 3.5 or later and bash}"
D="${DOCKER:-docker}"
work="$(mktemp -d)"
clean() {
  $D ps -aq --filter "name=^$P-" | xargs -r $D rm -f >/dev/null 2>&1 || true
  $D network rm $P >/dev/null 2>&1 || true
}
trap 'clean; rm -rf "$work"' EXIT
clean
$D network create --internal $P >/dev/null
low=(--cpu-shares 128 --pids-limit 512 --network $P --memory 256m)
mkdir -p "$work/srv" "$work/certs" "$work/bin"
head -c 1024 /dev/zero | tr '\0' x > "$work/srv/small.txt"
printf 'connections_per_address 250\nroot /srv\n' > "$work/rattle.conf"
offer() { printf 'openssl_conf = o\n[o]\nssl_conf = s\n[s]\nsystem_default = d\n[d]\nGroups = %s\n' "$2" > "$work/$1.cnf"; }
offer classic X25519
offer hybrid '*X25519MLKEM768:*X25519'
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 2 -subj /CN=localhost -keyout "$work/certs/privkey.pem" -out "$work/certs/fullchain.pem" 2>/dev/null
cat > "$work/nginx.conf" <<'C'
worker_processes 1;
events { worker_connections 1024; }
http { access_log off; server { listen 8443 ssl; root /srv; ssl_certificate /certs/fullchain.pem; ssl_certificate_key /certs/privkey.pem; ssl_protocols TLSv1.3; } }
C
cat > "$work/Caddyfile" <<'C'
{
  admin off
  persist_config off
  auto_https off
  default_sni localhost
}
https://:8443 {
  tls /certs/fullchain.pem /certs/privkey.pem {
    protocols tls1.3
  }
  root * /srv
  file_server
}
C
cat > "$work/httpd.conf" <<'C'
ServerRoot /usr/local/apache2
LoadModule mpm_event_module modules/mod_mpm_event.so
LoadModule unixd_module modules/mod_unixd.so
LoadModule authz_core_module modules/mod_authz_core.so
LoadModule mime_module modules/mod_mime.so
LoadModule ssl_module modules/mod_ssl.so
User www-data
Group www-data
Listen 8443
ServerName localhost
ErrorLog /proc/self/fd/2
LogLevel error
TypesConfig conf/mime.types
SSLEngine on
SSLProtocol TLSv1.3
SSLCertificateFile /certs/fullchain.pem
SSLCertificateKeyFile /certs/privkey.pem
DocumentRoot /srv
C
n=0
for b in "$@"; do n=$((n + 1)); install -m 755 "$b" "$work/bin/$n"; done
chmod -R a+rX "$work"
fronts=($(seq $n))
for i in "${fronts[@]}"; do
  $D run -d --name "$P-$i" "${low[@]}" --cpuset-cpus 3 --user 65534 --read-only --cap-drop ALL -v "$work/srv":/srv:ro \
    -v "$work/certs":/certs:ro -v "$work/bin/$i":/opt/tlsweb:ro -v "$work/rattle.conf":/config/rattle.conf:ro "$TOOL" /opt/tlsweb >/dev/null
done
if [ "${OTHERS:-0}" = 1 ]; then
  eval "$(grep -E '^(NGINX|CADDY|APACHE)="[^"$`]*"$' "$(dirname "$0")/servers.sh")"
  other() { $D run -d --name "$P-$1" "${low[@]}" --cpuset-cpus 3 -v "$work/srv":/srv:ro -v "$work/certs":/certs:ro -v "$work/$2":"$3":ro "$4" >/dev/null; fronts+=("$1"); }
  other nginx nginx.conf /etc/nginx/nginx.conf "$NGINX"
  other caddy Caddyfile /etc/caddy/Caddyfile "$CADDY"
  other apache httpd.conf /usr/local/apache2/conf/httpd.conf "$APACHE"
  sleep 2
fi
ip() { $D inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$P-$1"; }
cpu_us() { $D exec "$P-$1" cat /sys/fs/cgroup/cpu.stat | sed -n 's/^usage_usec //p'; }
picked() { # picked NAME OFFER
  $D run --rm "${low[@]}" -v "$work/$2.cnf":/o.cnf:ro -e OPENSSL_CONF=/o.cnf "$TOOL" \
    sh -c "openssl s_client -connect $(ip "$1"):8443 </dev/null 2>/dev/null" | sed -n 's/^Negotiated TLS1.3 group: //p; s/^Peer Temp Key: \([^,]*\).*/\1/p' | head -1
}
declare -A group
for i in "${fronts[@]}"; do
  for o in classic hybrid; do group[$i $o]="$(picked "$i" $o)"; [ -n "${group[$i $o]}" ] || { echo "$i does not answer" >&2; $D logs "$P-$i" 2>&1 | tail -3 >&2; exit 1; }; done
  $D pause "$P-$i" >/dev/null
done
# s_time stops when the clock's whole seconds pass its limit, so a client that starts on a whole second runs for one second more than asked.
START='n=$(date +%N); sleep "$(printf "0.%09d" $((1000000000 - 10#$n)))"; exec openssl s_time "$@"'
load() { # load NAME OFFER
  local a b c s="${SECS:-4}"
  $D unpause "$P-$1" >/dev/null
  a=$(cpu_us "$1")
  c=$(for core in 0 1 2; do
    $D run --rm "${low[@]}" --cpuset-cpus $core -v "$work/$2.cnf":/o.cnf:ro -e OPENSSL_CONF=/o.cnf "$TOOL" \
      bash -c "$START" - -connect "$(ip "$1"):8443" -new -www /small.txt -time "$s" 2>/dev/null &
  done | awk '/real seconds/ { n += $1 } END { print n + 0 }')
  b=$(cpu_us "$1")
  awk -v l="$1 $2" -v g="${group[$1 $2]}" -v n="$c" -v us=$((b - a)) -v s=$((s + 1)) 'BEGIN { printf "%-20s %6d connections, %7.1f/s, CPU %.1f us each  %s\n", l, n, n / s, n ? us / n : 0, g }'
  $D pause "$P-$1" >/dev/null
}
for r in $(seq "${ROUNDS:-3}"); do
  for i in "${fronts[@]}"; do load "$i" classic; load "$i" hybrid; done
done
