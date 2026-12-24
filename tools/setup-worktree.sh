#!/bin/bash
# Run once in a new git worktree: links the compiler checkout and makes logs/.
set -euo pipefail
cd "$(dirname "$0")/.."
main="$(dirname "$(cd "$(git rev-parse --git-common-dir)" && pwd)")"
if [[ ! -e upstream ]]; then ln -s "$main/upstream" upstream; fi
mkdir -p logs out
echo "worktree ready (upstream -> $main/upstream)"
