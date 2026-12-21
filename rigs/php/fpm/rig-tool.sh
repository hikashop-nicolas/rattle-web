#!/bin/sh
# Runs inside the fpm container (as root), called by rig.sh. Never prints a password.
set -eu
WP=/srv/wordpress
JO=/srv/joomla
as_www() { runuser -u www-data -- "$@"; }

case "${1:-}" in
certs)
  # Throwaway self-signed certificate for wp.localhost and joomla.localhost.
  if [ ! -s /certs/rig.crt ]; then
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 365 \
      -subj /CN=wp.localhost -addext "subjectAltName=DNS:wp.localhost,DNS:joomla.localhost" \
      -keyout /certs/rig.key -out /certs/rig.crt 2>/dev/null
    chmod 0644 /certs/rig.key /certs/rig.crt
  fi
  # The names tlsweb reads.
  cp /certs/rig.crt /certs/fullchain.pem
  cp /certs/rig.key /certs/privkey.pem
  ;;
unpack)
  # A fresh install: empty databases and freshly unpacked code.
  for db in wp joomla; do
    mariadb -hdb -urig -p"$DB_PASSWORD" -e "DROP DATABASE IF EXISTS $db; CREATE DATABASE $db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
  done
  rm -rf "$WP" "$JO"
  mkdir -p "$WP" "$JO"
  tar -xzf /opt/dist/wordpress.tar.gz -C /srv
  tar -xzf /opt/dist/joomla.tar.gz -C "$JO"
  chown -R www-data:www-data /srv
  ;;
snapshot)
  mariadb-dump -hdb -urig -p"$DB_PASSWORD" --single-transaction --skip-dump-date wp > /snap/wp.sql
  mariadb-dump -hdb -urig -p"$DB_PASSWORD" --single-transaction --skip-dump-date joomla > /snap/joomla.sql
  tar -C /srv -cf /snap/files.tar wordpress/wp-content \
    joomla/images joomla/cache joomla/administrator/cache joomla/tmp joomla/administrator/logs
  ;;
reset)
  # Back to the seeded state: both databases and every folder PHP writes to.
  for db in wp joomla; do
    mariadb -hdb -urig -p"$DB_PASSWORD" -e "DROP DATABASE IF EXISTS $db; CREATE DATABASE $db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
    mariadb -hdb -urig -p"$DB_PASSWORD" "$db" < "/snap/$db.sql"
  done
  rm -rf "$WP/wp-content" "$JO/images" "$JO/cache" "$JO/administrator/cache" "$JO/tmp" "$JO/administrator/logs"
  tar -C /srv -xpf /snap/files.tar
  ;;
*)
  echo "usage: rig-tool certs|unpack|snapshot|reset" >&2
  exit 2
  ;;
esac
