#!/bin/bash
# Which controls the controls workflow runs, as GitHub outputs (run, lines, count, shards, n).
#   push to main: all of controls.txt
#   workflow_dispatch: the LINES input (empty: all), over the SHARDS input
#   push to another branch: only the lines of controls.txt it adds or changes against origin/main
# Inputs come from the environment: EVENT, REF, CONTROL_LINES, SHARDS (default 20).
set -euo pipefail
cd "$(dirname "$0")/.."
max="${SHARDS:-20}"; [[ -n "$max" ]] || max=20
[[ "$max" =~ ^[0-9]+$ && "$max" -ge 1 && "$max" -le 64 ]] || { echo "shards must be 1..64, got '$max'" >&2; exit 2; }
lines="${CONTROL_LINES:-}"
case "$EVENT" in
    workflow_dispatch) why="on demand" ;;
    push)
        if [[ "$REF" == refs/heads/main ]]; then lines=""; why="push to main: all controls"
        else lines="$(tools/controls-changed.sh origin/main)"; why="branch push: controls added or changed against main"
            [[ -n "$lines" ]] || why="branch push: no control added or changed against main"
        fi ;;
    *) echo "unexpected event $EVENT" >&2; exit 2 ;;
esac
lines="${lines// /}"
[[ -z "$lines" || "$lines" =~ ^[0-9]+(-[0-9]+)?(,[0-9]+(-[0-9]+)?)*$ ]] || { echo "lines must be N or N-M, comma-separated: '$lines'" >&2; exit 2; }
count=$(RW_LINES="$lines" python3 -c '
import os
spec = os.environ["RW_LINES"]; keep = None
if spec:
    keep = set()
    for p in spec.split(","):
        a, _, b = p.partition("-"); keep.update(range(int(a), int(b or a) + 1))
n = 0
for i, l in enumerate(open("conformance/controls.txt").read().split("\n"), 1):
    if l.strip() and not l.startswith("#") and (keep is None or i in keep): n += 1
print(n)')
if [[ "$EVENT" == push && "$REF" != refs/heads/main && -z "$lines" ]]; then count=0; fi
n=$(( count < max ? count : max ))
run=false; [[ $count -gt 0 ]] && run=true
shards="[$(seq 1 "$((n > 0 ? n : 1))" | paste -sd, -)]"
echo "plan: $why; ${lines:-all lines}; $count controls over $n shards"
{
    echo "run=$run"; echo "lines=$lines"; echo "count=$count"; echo "n=$n"; echo "shards=$shards"
} >> "${GITHUB_OUTPUT:-/dev/stdout}"
{
    echo "### Negative controls plan"
    echo "$why: ${lines:-all lines}; $count controls over $n shards"
} >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
