#!/bin/bash
# Join the results of controls.sh slices (CI shards) into one results.tsv and summary.txt, in the
# format controls.sh writes, so release.sh --controls can cite it.
# Usage: tools/controls-merge.sh --expect N --out DIR SHARD_DIR...
#   Each SHARD_DIR is one slice's --log-dir. A slice without summary.txt and results.tsv (it did
#   not finish, or its setup failed) counts as a missing shard.
# Exit 0 only if all N shards are there, no control id repeats, and every control was refused.
set -uo pipefail
expect=""; out=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --expect) expect="$2"; shift 2 ;;
        --out) out="$2"; shift 2 ;;
        -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
        *) break ;;
    esac
done
[[ "$expect" =~ ^[0-9]+$ && -n "$out" ]] || { echo "usage: $0 --expect N --out DIR SHARD_DIR..." >&2; exit 2; }
mkdir -p "$out"
missing=(); found=0; heads=()
printf 'id\toutcome\tkind\tfile\ttrial\trevision\treason\n' > "$out/results.tsv"
for d in "$@"; do
    if [[ -f "$d/summary.txt" && -f "$d/results.tsv" ]]; then
        found=$((found + 1))
        tail -n +2 "$d/results.tsv" >> "$out/results.tsv"
        heads+=("$(head -1 "$d/summary.txt")")
    else
        missing+=("$(basename "$d")")
    fi
done
[[ $found -eq $expect ]] || missing+=("expected $expect shards, found $found with results")
dups=$(awk -F'\t' 'NR > 1 { n[$1]++ } END { for (i in n) if (n[i] > 1) print i }' "$out/results.tsv" | sort | tr '\n' ' ')
total=$(($(wc -l < "$out/results.tsv") - 1))
revs=$(awk -F'\t' 'NR > 1 { print $6 }' "$out/results.tsv" | sort -u | tr '\n' ' ')
{
    echo "controls: $total from $found shards at ${revs% }"
    for o in refused survived elsewhere harness; do
        echo "$o: $(awk -F'\t' -v o="$o" 'NR > 1 && $2 == o' "$out/results.tsv" | wc -l | tr -d ' ')"
    done
    echo "refused by compile errors only: $(awk -F'\t' 'NR > 1 && $3 == "compile"' "$out/results.tsv" | wc -l | tr -d ' ')"
    for o in survived elsewhere harness; do
        awk -F'\t' -v o="$o" 'NR > 1 && $2 == o { print o ": " $1 " " $4 ": " $7 }' "$out/results.tsv"
    done
    awk -F'\t' 'NR > 1 && $3 == "compile" { print "compile-only: " $1 " " $4 ": " $7 }' "$out/results.tsv"
    for m in "${missing[@]+"${missing[@]}"}"; do echo "missing shard: $m"; done
    [[ -z "$dups" ]] || echo "repeated ids: $dups"
    for h in "${heads[@]+"${heads[@]}"}"; do echo "shard: $h"; done
} > "$out/summary.txt"
cat "$out/summary.txt"
bad=$(awk -F'\t' 'NR > 1 && $2 != "refused"' "$out/results.tsv" | wc -l | tr -d ' ')
[[ $bad -eq 0 && ${#missing[@]} -eq 0 && -z "$dups" && $(wc -w <<<"$revs") -le 1 ]]
