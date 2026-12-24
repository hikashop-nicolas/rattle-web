#!/usr/bin/env bash
# May this revision be released or deployed? Exit 0 only if everything asked for is there and passed:
# release.sh's evidence with its negative controls, the site test, both about the same binary, and GitHub's runs.
# Usage: tools/ready.sh [--no-ci] [REV]     --no-ci: for a revision that is not public yet (a fix deployed first)
set -uo pipefail
cd "$(dirname "$0")/.."
source tools/evidence.sh
ci=1; [[ "${1:-}" == --no-ci ]] && { ci=0; shift; }
rev="$(git rev-parse --verify "${1:-HEAD}^{commit}")" || exit 2
fail=0
if said="$(ready_verdict "out/release/$rev" "$rev")"; then echo "ready: $said"; else echo "NOT ready: $said"; fail=1; fi
if [[ $ci == 0 ]]; then echo "ready: GitHub's runs not asked for (--no-ci)"
elif said="$(tools/ci-wait.sh --no-wait "$rev" 2>&1)"; then echo "ready: $(tail -1 <<<"$said")"
else echo "NOT ready: $(tail -1 <<<"$said")"; fail=1; fi
[[ $fail == 0 ]] && echo "READY: $rev" || { echo "NOT READY: $rev"; exit 1; }
