#!/usr/bin/env bash
# PHP test rig driver. ./rig.sh up builds, starts, installs, seeds and snapshots from nothing.
#   up      everything (idempotent: an existing install is kept, only missing steps run), and tlsweb in
#           the slot with slot/php.conf when ../../out/tlsweb (or TLSWEB=path) exists
#   reset   back to the seeded snapshot (databases and writable folders)
#   selftest  nginx-a against nginx-b over HTTP/1.1 and HTTP/2 (must find nothing, h1 against h2 too),
#             then nginx-a against nginx-broken over each protocol (must find differences)
#   slot nginx|tlsweb [CONF]|stop  (re)start the slot front: the reference nginx, or ../../out/tlsweb
#   accept  nginx-a against the slot over both protocols, without and with gzip: only the differences of known.py are allowed
#   browser FRONT [--proto h1|h2]  a real Chromium logs in, publishes and uploads on both sites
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

venv() {
  # compare.py's HTTP/2 client, pinned by hash in requirements.txt.
  if [ ! -x .venv/bin/python3 ] || ! .venv/bin/python3 -c 'import h2' 2>/dev/null; then
    python3 -m venv .venv
    .venv/bin/python3 -m pip install -q --disable-pip-version-check --require-hashes --only-binary=:all: -r requirements.txt
  fi
}

slot() {
  case "${1:-}" in
    nginx)
      "${DC[@]}" --profile slot up -d --force-recreate front ;;
    tlsweb)
      local bin="${TLSWEB:-../../out/tlsweb}" conf="${2:-./slot/php.conf}"
      [ -x "$bin" ] || { echo "no tlsweb binary at $bin: run ../../tools/tlswebverdict.sh, or set TLSWEB" >&2; return 1; }
      TLSWEB="$bin" SLOT_CONF="$conf" SLOT_PORT=8443 \
        "${DC[@]}" -f compose.yaml -f slot/tlsweb.yaml --profile slot up -d --force-recreate front six
      wait_slot ;;
    stop)
      "${DC[@]}" --profile slot rm -sf front six ;;
    *) echo "usage: $0 slot nginx|tlsweb [CONF]|stop" >&2; return 2 ;;
  esac
}

wait_slot() {
  # Any reply means it is up: with static.conf the sites' names get a 421.
  for _ in $(seq 1 30); do
    if curl -sk -o /dev/null --resolve "wp.localhost:18454:127.0.0.1" "https://wp.localhost:18454/"; then return 0; fi
    sleep 1
  done
  echo "the slot on :18454 did not answer: docker compose logs front" >&2; return 1
}

tool() { "${DC[@]}" exec -T fpm rig-tool "$@"; }
wwwexec() { "${DC[@]}" exec -T -u www-data fpm "$@"; }

up() {
  make_env
  venv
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
  local slot_msg="the slot is empty: run ../../tools/tlswebverdict.sh, then ./rig.sh slot tlsweb"
  if [ -x "${TLSWEB:-../../out/tlsweb}" ]; then
    slot tlsweb
    slot_msg="slot (tlsweb, slot/php.conf) :18454"
  fi
  echo "rig is up: nginx-a :18451, nginx-b :18452, nginx-broken :18453, $slot_msg (127.0.0.1, Host wp.localhost or joomla.localhost)"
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
    if ./compare.py --proto both nginx-a nginx-b; then
      echo "selftest 1/3: identical fronts, no difference over h1, h2, or h1 against h2 (normalisation holds)"
    else echo "selftest 1/3 FAILED: identical fronts differ" >&2; exit 1; fi
    for p in h1 h2; do
      if ./compare.py --proto "$p" nginx-a nginx-broken >/dev/null; then
        echo "selftest FAILED: the broken front was not caught over $p" >&2; exit 1; fi
      echo "selftest $([ "$p" = h1 ] && echo 2 || echo 3)/3: the broken front is caught over $p:" \
        "$(sed -n 3p "$(ls -td out/compare-*nginx-broken* | head -1)/summary.txt")"
    done
    ;;
  slot) shift; slot "$@" ;;
  accept)
    rc=0
    ./compare.py --proto both nginx-a slot || rc=1
    ./compare.py --proto both --gzip nginx-a slot || rc=1
    exit "$rc" ;;
  accept6) ./compare.py --proto both nginx-a slot6 ;;
  browser)
    shift
    # The driver is pinned in browser/package-lock.json; its Chromium goes to Playwright's own cache.
    [ -d browser/node_modules/playwright-core ] || npm --prefix browser ci --silent
    browser/node_modules/.bin/playwright-core install chromium-headless-shell >/dev/null
    tool reset
    rc=0; node browser/browser.mjs "$@" || rc=$?
    tool reset
    exit "$rc" ;;
  status) "${DC[@]}" ps ;;
  down)
    "${DC[@]}" -f compose.yaml -f slot/tlsweb.yaml --profile slot down -v --remove-orphans
    [ -f .env ] && grep -v '^WP_APP_PASSWORD=' .env > .env.tmp && chmod 600 .env.tmp && mv .env.tmp .env
    rm -rf .state
    if [ "${2:-}" = "--all" ]; then rm -f .env; fi
    ;;
  set-env) set_env "$2" "$3" ;;
  *) echo "usage: $0 up|reset|selftest|slot|accept|accept6|browser|status|down [--all]" >&2; exit 2 ;;
esac
