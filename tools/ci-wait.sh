#!/bin/bash
# Wait for the GitHub Actions runs on a pushed branch's head commit and report them.
# Usage: tools/ci-wait.sh [--no-wait] [--timeout MIN] [--expect NAMES] BRANCH|SHA
#   Prints one line per run and per job, then for each failed job the end of its log, and the
#   merged negative-control summary (or each failed shard's). Exit 0 only if every expected
#   workflow has a run on that commit and every run succeeded; 1 if any failed, was cancelled or
#   skipped; 2 on a usage error or when GitHub did not answer; 3 while a run is missing or still
#   going (with --no-wait, or at the timeout). NAMES: workflow names, comma-separated; the
#   default is the four that every push starts.
# Needs gh (authenticated) and the origin remote pointing at the GitHub repository.
set -uo pipefail
usage() { sed -n '2,11p' "$0"; }
wait=1; timeout=360; expect="Release check,Negative controls,Source and runner checks,HTTP Garden"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --no-wait) wait=0; shift ;;
        --timeout) [[ "${2:-}" =~ ^[0-9]+$ ]] || { usage >&2; exit 2; }; timeout="$2"; shift 2 ;;
        --expect) [[ -n "${2:-}" ]] || { usage >&2; exit 2; }; expect="$2"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) break ;;
    esac
done
[[ $# -eq 1 ]] || { usage >&2; exit 2; }
repo="$(gh repo view --json nameWithOwner -q .nameWithOwner)" && [[ -n "$repo" ]] || { echo "ci-wait: gh cannot see the repository" >&2; exit 2; }
if [[ "$1" =~ ^[0-9a-f]{40}$ ]]; then sha="$1"
else
    sha="$(git ls-remote origin "refs/heads/$1" | cut -f1)"
    [[ -n "$sha" ]] || { echo "ci-wait: no branch $1 on origin" >&2; exit 2; }
fi
echo "ci-wait: $repo at ${sha:0:12} ($1)"
deadline=$(( $(date +%s) + timeout * 60 ))
runs() { gh api "repos/$repo/actions/runs?head_sha=$sha&per_page=100" \
    --jq '.workflow_runs[] | [.id, .name, .event, .status, (.conclusion // "-"), .html_url, .run_started_at] | @tsv'; }
# The expected workflows that have no run in $list.
absent() { local IFS=, w; for w in $expect; do awk -F'\t' -v w="$w" '$2 == w { f = 1 } END { exit !f }' <<<"$list" || printf '%s, ' "$w"; done; }
# One answer decides everything below. Runs appear a few seconds after the push, not all at once.
status=0; silent=0
while :; do
    if list="$(runs)"; then
        silent=0
        n=$(grep -c . <<<"$list"); open=$(awk -F'\t' 'NF && $4 != "completed"' <<<"$list" | grep -c .); gone="$(absent)"; gone="${gone%, }"
        [[ $open -eq 0 && -z "$gone" ]] && break
        if [[ $wait -eq 0 || $(date +%s) -ge $deadline ]]; then status=3; break; fi
        printf '\rci-wait: %d of %d runs still going%s (%s)   ' "$open" "$n" "${gone:+, not there: $gone}" "$(date +%H:%M)"
    else
        silent=$((silent + 1))
        if [[ $wait -eq 0 || $silent -ge 5 || $(date +%s) -ge $deadline ]]; then echo "ci-wait: GitHub did not answer" >&2; exit 2; fi
    fi
    sleep "${CI_WAIT_SLEEP:-$(( ${n:-0} ? 60 : 10 ))}"
done
echo
fail=0
while IFS=$'\t' read -r id name event st concl url started; do
    [[ -n "$id" ]] || continue
    echo "== $name ($event): ${concl/-/$st}  $url"
    jobs="$(gh api "repos/$repo/actions/runs/$id/jobs?per_page=100" --paginate \
        --jq '.jobs[] | [.id, .name, .status, (.conclusion // "-"), .started_at, (.completed_at // "")] | @tsv')"
    while IFS=$'\t' read -r jid jname jst jc s e; do
        [[ -n "$jid" ]] || continue
        mins=""; if [[ -n "$e" && -n "$s" ]]; then
            mins=$(python3 -c 'import sys,datetime as d; f=lambda x: d.datetime.fromisoformat(x.replace("Z","+00:00")); print(f"{(f(sys.argv[2])-f(sys.argv[1])).total_seconds()/60:.0f} min")' "$s" "$e"); fi
        printf '   %-40s %s %s\n' "$jname" "${jc/-/$jst}" "$mins"
    done <<<"$jobs"
    if [[ "$st" == completed && "$concl" != success ]]; then
        fail=1
        while IFS=$'\t' read -r jid jname jst jc _; do
            [[ "$jc" == failure || "$jc" == timed_out ]] || continue
            echo "--- $jname: end of the failed steps' log"
            # The failed step: from its "Run" group to its first error line.
            gh run view "$id" -R "$repo" --job "$jid" --log-failed 2>/dev/null | cut -f3- \
                | perl -pe 's/^\xef\xbb\xbf//; s/(\e|\^\[)\[[0-9;]*m//g; s/^[0-9T:.-]*Z //' | awk '/^##\[group\]Run / { n = 0 } { b[n++] = $0 } /^##\[error\]/ { for (i = 0; i < n; i++) print b[i]; exit }' | tail -40
        done <<<"$jobs"
    fi
    if [[ "$name" == "Negative controls" && "$st" == completed ]]; then
        tmp="$(mktemp -d)"
        if gh run download "$id" -R "$repo" -n controls-summary -D "$tmp" 2>/dev/null; then
            echo "--- merged controls summary (compile-only refusals left out; see the artifact)"
            grep -v -e '^compile-only:' -e '^shard:' "$tmp/summary.txt" | head -40
        fi
        rm -rf "$tmp"
    fi
done <<<"$list"
if [[ $fail -ne 0 ]]; then echo "ci-wait: FAILED"; exit 1; fi
if [[ $status -ne 0 ]]; then
    echo "ci-wait: not finished: $open of $n runs still going${gone:+; no run of: $gone}"; exit "$status"
fi
echo "ci-wait: all $n runs passed"
