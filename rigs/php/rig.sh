#!/usr/bin/env bash
# PHP test rig driver. ./rig.sh up builds, starts, installs, seeds and snapshots from nothing.
#   up      everything (idempotent: an existing install is kept, only missing steps run)
#   reset   back to the seeded snapshot (databases and writable folders)
#   selftest  compare.py nginx-a nginx-b (must find nothing), then nginx-a nginx-broken (must find differences)
#   status  the containers
#   down    stop and remove containers and volumes (the .env stays; --all removes it too)
set -euo pipefail
cd "$(dirname "$0")"
DC=(docker compose --progress quiet)

rand() { LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "${1:-24}"; }

make_env() {
  [ -f .env ] && return 0
  umask 077
  {
    echo "# Throwaway passwords for the local PHP test rig only. Never commit."
    echo "DB_ROOT_PASSWORD=$(rand)"
    echo "DB_PASSWORD=$(rand)"
    echo "WP_ADMIN_PASSWORD=$(rand)"
    echo "JOOMLA_ADMIN_PASSWORD=$(rand)"
    echo "POST_PASSWORD=$(rand 12)"
  } > .env
  echo "wrote .env (git-ignored, mode 600)"
}

set_env() { # set_env NAME VALUE: replace or append, without printing the value
  local tmp; tmp=$(mktemp .env.XXXXXX)
  grep -v "^$1=" .env > "$tmp" || true
  printf '%s=%s\n' "$1" "$2" >> "$tmp"
  chmod 600 "$tmp"; mv "$tmp" .env
}

broken_conf() {
  # The reference config without the try_files fallback to the front controller.
  mkdir -p .state/nginx-broken
  for f in nginx/conf.d/*.conf; do
    grep -v 'try_files \$uri \$uri/ ' "$f" > ".state/nginx-broken/$(basename "$f")"
  done
}

tool() { "${DC[@]}" exec -T fpm rig-tool "$@"; }
wwwexec() { "${DC[@]}" exec -T -u www-data fpm "$@"; }

up() {
  make_env
  broken_conf
  "${DC[@]}" build -q fpm
  "${DC[@]}" up -d db fpm
  tool certs
  if ! "${DC[@]}" exec -T fpm test -f /snap/files.tar; then
    tool unpack
    wwwexec sh /seed/wordpress.sh
    # Application password for the REST API checks (WordPress shows it once; it goes to .env only).
    set_env WP_APP_PASSWORD "$(wwwexec wp --path=/srv/wordpress user application-password create admin rig --porcelain)"
    wwwexec sh /seed/joomla-install.sh
  fi
  "${DC[@]}" up -d nginx-a nginx-b nginx-broken
  wait_front 18451
  if ! "${DC[@]}" exec -T fpm test -f /snap/files.tar; then
    python3 seed/joomla_seed.py
    python3 seed/check_seed.py
    tool snapshot
  fi
  echo "rig is up: nginx-a :18451, nginx-b :18452, nginx-broken :18453 (127.0.0.1, Host wp.localhost or joomla.localhost)"
}

wait_front() {
  for _ in $(seq 1 60); do
    if curl -sk -o /dev/null --resolve "wp.localhost:$1:127.0.0.1" "https://wp.localhost:$1/wp-includes/css/dashicons.min.css"; then return 0; fi
    sleep 1
  done
  echo "front on :$1 did not answer" >&2; return 1
}

case "${1:-}" in
  up) up ;;
  reset) tool reset ;;
  selftest)
    if ./compare.py nginx-a nginx-b; then echo "selftest 1/2: identical fronts, no difference (normalisation holds)"
    else echo "selftest 1/2 FAILED: identical fronts differ" >&2; exit 1; fi
    if ./compare.py nginx-a nginx-broken >/dev/null; then echo "selftest 2/2 FAILED: the broken front was not caught" >&2; exit 1; fi
    echo "selftest 2/2: the broken front is caught: $(head -1 "$(ls -td out/compare-*nginx-broken | head -1)/summary.txt")"
    ;;
  status) "${DC[@]}" ps ;;
  down)
    "${DC[@]}" --profile slot down -v --remove-orphans
    [ -f .env ] && grep -v '^WP_APP_PASSWORD=' .env > .env.tmp && chmod 600 .env.tmp && mv .env.tmp .env
    rm -rf .state
    if [ "${2:-}" = "--all" ]; then rm -f .env; fi
    ;;
  set-env) set_env "$2" "$3" ;;
  *) echo "usage: $0 up|reset|selftest|status|down [--all]" >&2; exit 2 ;;
esac
