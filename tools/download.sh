#!/usr/bin/env bash
# Packs the three programs of a checked release for download (RUNNING-PLAN.md D10): tools/download.sh VERSION REVISION
# The revision must be ready (tools/ready.sh, docs/WORKING.md). Writes out/download/; publishes nothing.
set -euo pipefail
cd "$(dirname "$0")/.."
version=${1:?a version, such as 0.1.0}; rev=$(git rev-parse --verify "${2:?a revision}^{commit}")
from=out/release/$rev; name=rattle-web-$version-linux-x86_64; to=out/download/$name
tools/ready.sh "$rev"
for p in tlsweb port80 certs; do
    [[ "$(shasum -a 256 "$from/$p" | cut -d' ' -f1)" == "$(sed -n "s/^${p}_sha256: //p" "$from/evidence.txt")" ]] || { echo "download: $p is not the one that was checked" >&2; exit 1; }
done
up=$(git rev-parse --git-common-dir)/../upstream
[[ "$(git -C "$up" rev-parse HEAD)" == "$(sed -n 's/^toolchain_revision: //p' "$from/evidence.txt")" ]] || { echo "download: upstream/ is another revision" >&2; exit 1; }
rm -rf "$to" "$to.tar.gz"; mkdir -p "$to/licences/gzip" "$to/licences/rattle"
install -m 755 "$from/tlsweb" "$from/port80" "$from/certs" "$to/"
cp "$from/evidence.txt" "$from/site.txt" "$to/"
for f in LICENSE THIRD_PARTY.md docs/running.md docs/config.md; do git show "$rev:$f" > "$to/$(basename "$f")"; done
cp gzip/licenses/* "$to/licences/gzip/"
cp "$up/LICENSE" "$up/NOTICE" "$to/licences/rattle/"; cp "$up/rattle/NOTICE" "$to/licences/rattle/NOTICE-rattle"
# The licences of what Rattle's library took from other projects; the programs hold parts of it.
(cd "$up/rattle" && find library -path '*third_party*' -type f \( -iname 'LICENSE*' -o -iname 'COPYING*' -o -iname 'NOTICE*' -o -iname 'UNLICENSE*' \)) | while IFS= read -r f; do
    mkdir -p "$to/licences/rattle/$(dirname "$f")"; cp "$up/rattle/$f" "$to/licences/rattle/$f"
done
chmod -R u+w,go+rX "$to"
# The evidence may name the folder of this checkout: a download names no folder of the computer that made it.
sed "s|$PWD/||g" "$from/evidence.txt" > "$to/evidence.txt"
if grep -rIlE "/(Users|home)/[a-z]" "$to"; then echo "download: the files above name a folder of a user" >&2; exit 1; fi
(cd "$to" && find . -type f ! -name SHA256SUMS | LC_ALL=C sort | sed 's|^\./||' | tr '\n' '\0' | xargs -0 shasum -a 256 > SHA256SUMS)
COPYFILE_DISABLE=1 tar --no-xattrs -C out/download --uid 0 --gid 0 --uname root --gname root -czf "$to.tar.gz" "$name"
(cd out/download && shasum -a 256 "$name.tar.gz" | tee "$name.tar.gz.sha256")
