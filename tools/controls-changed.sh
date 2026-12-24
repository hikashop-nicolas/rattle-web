#!/bin/bash
# The lines of controls.txt that this commit adds or changes against BASE (default origin/main),
# from their merge base, as a --lines list for controls.sh ("12,40-55"); comments and blank lines
# are left out. Prints nothing when no control changed.
# Usage: tools/controls-changed.sh [BASE] [FILE]
set -euo pipefail
base="${1:-origin/main}"; file="${2:-conformance/controls.txt}"
mb="$(git merge-base "$base" HEAD)"
git diff -U0 "$mb" HEAD -- "$file" | python3 -c '
import re, sys
lines = open(sys.argv[1]).read().split("\n")
keep = []
for l in sys.stdin:
    m = re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", l)
    if not m: continue
    start, count = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
    for n in range(start, start + count):
        t = lines[n - 1] if n <= len(lines) else ""
        if t.strip() and not t.startswith("#"): keep.append(n)
runs = []
for n in keep:
    if runs and runs[-1][1] == n - 1: runs[-1][1] = n
    else: runs.append([n, n])
print(",".join(f"{a}" if a == b else f"{a}-{b}" for a, b in runs))
' "$file"
