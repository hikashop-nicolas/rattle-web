#!/bin/bash
# Wait for the GitHub Actions runs on a pushed branch's head commit and report them.
# Usage: tools/ci-wait.sh [--no-wait] [--timeout MIN] BRANCH|SHA
#   Prints one line per run and per job, then for each failed job the end of its log, and the
#   merged negative-control summary (or each failed shard's). Exit 0 if every run succeeded,
#   1 if any failed or was cancelled, 2 on a usage error, 3 on timeout.
# Needs gh (authenticated) and the origin remote pointing at the GitHub repository.
set -uo pipefail
wait=1; timeout=360
while [[ $# -gt 0 ]]; do
    case "$1" in
        --no-wait) wait=0; shift ;;
        --timeout) timeout="$2"; shift 2 ;;
        -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
        *) break ;;
    esac
done
[[ $# -eq 1 ]] || { sed -n '2,8p' "$0" >&2; exit 2; }
repo="$(gh repo view --json nameWithOwner -q .nameWithOwner)" || { echo "ci-wait: gh cannot see the repository" >&2; exit 2; }
if [[ "$1" =~ ^[0-9a-f]{40}$ ]]; then sha="$1"
else
    sha="$(git ls-remote origin "refs/heads/$1" | cut -f1)"
    [[ -n "$sha" ]] || { echo "ci-wait: no branch $1 on origin" >&2; exit 2; }
fi
echo "ci-wait: $repo at ${sha:0:12} ($1)"
deadline=$(( $(date +%s) + timeout * 60 ))
runs() { gh api "repos/$repo/actions/runs?head_sha=$sha&per_page=50" \
    --jq '.workflow_runs[] | [.id, .name, .event, .status, (.conclusion // "-"), .html_url, .run_started_at] | @tsv'; }
# Runs appear a few seconds after the push; then wait until none is queued or in progress.
seen=0
while :; do
    list="$(runs)"
    n=$(grep -c . <<<"$list"); open=$(awk -F'\t' '$4 != "completed"' <<<"$list" | grep -c .)
    [[ $n -gt 0 ]] && seen=1
    if [[ $seen -eq 1 && $open -eq 0 ]] || [[ $wait -eq 0 ]]; then break; fi
    if [[ $(date +%s) -ge $deadline ]]; then echo "ci-wait: timeout after $timeout min" >&2; status=3; break; fi
    [[ $seen -eq 1 ]] && printf '\rci-wait: %d of %d runs still going (%s)   ' "$open" "$n" "$(date +%H:%M)"
    sleep $(( seen ? 60 : 10 ))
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
    if [[ "$st" == completed && "$concl" != success && "$concl" != skipped ]]; then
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
    [[ "$st" == completed ]] || fail=1
done <<<"$(runs)"
[[ -n "${status:-}" ]] && exit "$status"
[[ $wait -eq 0 && -n "$(runs | awk -F'\t' '$4 != "completed"')" ]] && { echo "ci-wait: still running"; exit 3; }
[[ $fail -eq 0 ]] && echo "ci-wait: all runs passed" || echo "ci-wait: FAILED"
exit $fail
