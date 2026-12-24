#!/usr/bin/env bash
# The site test of a release: WordPress and Joomla (rigs/php) through the tlsweb that release.sh built.
# Usage: tools/site-test.sh [REV]     after tools/release.sh REV; some 9 minutes
#   Compares every request of the rig with nginx's answer, over HTTP/1.1 and HTTP/2, without and with gzip, and over IPv6, then lets a
#   real browser use both sites over each protocol. Writes out/release/<rev>/site.txt, or site.failed.txt and exits 1.
#   tools/ready.sh asks for site.txt.
set -uo pipefail
cd "$(dirname "$0")/.."
source tools/evidence.sh
rev="$(git rev-parse --verify "${1:-HEAD}^{commit}")" || exit 2
dir="$PWD/out/release/$rev"; bin="$dir/tlsweb"
[[ -f "$dir/evidence.txt" && "$(field result "$dir/evidence.txt")" == PASS ]] || { echo "site-test: no passing release evidence in out/release/$rev; run tools/release.sh first" >&2; exit 2; }
sha="$(sha_of "$bin")"
[[ "$sha" == "$(field tlsweb_sha256 "$dir/evidence.txt")" ]] || { echo "site-test: tlsweb is not the binary of evidence.txt" >&2; exit 2; }
# The rig itself comes from this checkout: only as committed, and named in the result.
[[ -z "$(git status --porcelain -- rigs/php)" ]] || { echo "site-test: rigs/php has uncommitted changes" >&2; exit 2; }
rm -f "$dir/site.txt" "$dir/site.failed.txt"; mkdir -p "$dir/logs"
out="$(mktemp)"; fail=0; trap 'rm -f "$out"' EXIT
note() { echo "$*" | tee -a "$out"; }
note "git_revision: $rev"; note "tlsweb_sha256: $sha"; note "rig_tree: $(git rev-parse HEAD:rigs/php)"; note "started: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
step() { # NAME, command...: run in rigs/php, its log kept
    local n="$1" l="$dir/logs/site_$1.log"; shift
    if (cd rigs/php && "$@") > "$l" 2>&1; then note "$n: pass, logs/site_$n.log"
    else note "$n: FAILED, logs/site_$n.log"; tail -5 "$l" >&2; fail=1; fi
}
export TLSWEB="$bin"
step up ./rig.sh up
if [[ $fail == 0 ]]; then
    in="$(cd rigs/php && docker compose --progress quiet --profile slot exec -T front sha256sum /opt/rattle/tlsweb 2>/dev/null | cut -d' ' -f1)"
    [[ "$in" == "$sha" ]] || { note "slot: FAILED, it runs ${in:-nothing}"; fail=1; }
fi
if [[ $fail == 0 ]]; then
    step accept ./rig.sh accept
    step accept_ipv6 ./rig.sh accept6
    step browser_h1 ./rig.sh browser slot --proto h1
    step browser_h2 ./rig.sh browser slot --proto h2
fi
(cd rigs/php && docker compose --progress quiet --profile slot stop) >/dev/null 2>&1
note "finished: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
if [[ $fail == 0 ]]; then note "result: PASS"; mv "$out" "$dir/site.txt"; echo "site-test: out/release/$rev/site.txt"
else note "result: FAIL"; mv "$out" "$dir/site.failed.txt"; echo "site-test: FAILED, out/release/$rev/site.failed.txt" >&2; exit 1; fi
