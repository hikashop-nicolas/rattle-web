#!/bin/bash
# Fetch only the pinned source tree needed by check.sh and release.sh.
set -euo pipefail
cd "$(dirname "$0")"
rev=3237c1496bb7566637d2bacf51c67d8c984d4e56
for tool in git perl python3 tar docker; do
    command -v "$tool" >/dev/null || { echo "Missing tool: $tool" >&2; exit 1; }
done
mkdir -p logs out
if [[ ! -e upstream && ! -L upstream ]]; then
    git init -q upstream
    git -C upstream remote add origin https://github.com/anthropics/rattle.git
fi
git -C upstream rev-parse --show-toplevel | grep -Fxq "$(cd upstream && pwd -P)" || {
    echo 'Expected a separate Git repository at upstream/' >&2; exit 1;
}
if ! git -C upstream cat-file -e "$rev^{commit}" 2>/dev/null; then
    git -C upstream fetch --depth=1 https://github.com/anthropics/rattle.git "$rev"
fi
git -C upstream cat-file -e "$rev:rattle"
echo "Rattle sources ready at $rev. Run ./check.sh next."
