#!/bin/bash
# HPACK corpus test: builds h2corpus (h2's proved decoder behind stdin and stdout) and decodes every
# story of http2jp/hpack-test-case (MIT licence), fetched into out/ and never committed.
set -euo pipefail
cd "$(dirname "$0")/.."
corpus=out/hpack-test-case
if [ ! -d "$corpus" ]; then
    mkdir -p out
    git clone --quiet --depth 1 https://github.com/http2jp/hpack-test-case "$corpus"
fi
source tools/lock.sh
COPYFILE_DISABLE=1 tar --no-xattrs -cf - h2 h2corpus | docker exec -i rw-dev bash -ec 'rm -rf /build/rattle/h2 /build/rattle/h2corpus; tar -xf - -C /build/rattle'
docker exec rw-dev bash -ec 'cd /build/rattle; bazel --output_user_root=/build/cache build --jobs=6 --define checked=off //h2corpus:h2corpus'
python3 tests/hpack_corpus.py "$corpus" docker exec -i rw-dev /build/rattle/bazel-bin/h2corpus/h2corpus
