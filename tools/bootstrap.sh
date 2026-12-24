#!/bin/bash
# Fetch only the pinned source tree needed by check.sh and release.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
for tool in git perl python3 tar docker; do
    command -v "$tool" >/dev/null || { echo "Missing tool: $tool" >&2; exit 1; }
done
mkdir -p logs out
source tools/toolchain.sh
if [[ -e upstream && "$(git -C upstream rev-parse --show-toplevel 2>/dev/null)" != "$(cd upstream && pwd -P)" ]]; then
    echo 'Expected a separate Git repository at upstream/' >&2; exit 1
fi
tc_upstream
echo "Rattle sources ready at $RATTLE_REV. Run tools/check.sh next."
