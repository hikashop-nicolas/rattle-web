#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
# The dev server's memory is needed here.
docker exec rw-dev bash -c 'cd /build/rattle && bazel --output_user_root=/build/cache shutdown' >/dev/null 2>&1 || true
source tools/toolchain.sh
image=$CHECK_IMAGE
mkdir -p logs
tc_images . --no-h2
tc_volume
flags=("${tc_flags[@]}")
COPYFILE_DISABLE=1 tar --no-xattrs -cf - http | docker run "${flags[@]}" -i "$image" bash -ec 'rm -rf http; mkdir http; tar -xf - -C . '
COPYFILE_DISABLE=1 tar --no-xattrs -cf - tls acme authority certs tlsprobe | docker run "${flags[@]}" -i "$image" bash -ec 'rm -rf tls acme authority certs tlsprobe; mkdir tls; tar -xf - -C . '
COPYFILE_DISABLE=1 tar --no-xattrs -cf - h2 | docker run "${flags[@]}" -i "$image" bash -ec 'rm -rf h2; mkdir h2; tar -xf - -C . '
COPYFILE_DISABLE=1 tar --no-xattrs -cf - port80 | docker run "${flags[@]}" -i "$image" bash -ec 'rm -rf port80; mkdir port80; tar -xf - -C . '
COPYFILE_DISABLE=1 tar --no-xattrs -cf - gzip gzprobe | docker run "${flags[@]}" -i "$image" bash -ec 'rm -rf gzip gzprobe; tar -xf - -C . '
COPYFILE_DISABLE=1 tar --no-xattrs -cf - -C web src specs proofs BUILD.bazel smoke.py Dockerfile.demo -C .. tests/conformance.py tests/gzip_zlib.py tests/zip_rules.py tests/p384_openssl.py tests/chain_openssl.py tests/client_openssl.py tests/csr_openssl.py tests/acme_words.py tests/mlkem_openssl.py tests/mlkem_nist.json tests/tls13.py tests/certs384.py tests/p384.py tests/letsencrypt_chain.pem | docker run "${flags[@]}" -i "$image" bash -ec 'if test -d web; then mv web "previous-$(date +%s%N)"; fi; mkdir web; tar -xf - -C web; install -D /opt/rattle build/rattle'
docker run "${flags[@]}" --name rw-check -e RW_JOBS="$RW_JOBS" "$image" bash -ec '
bazel --batch --output_user_root=/build/cache build --jobs=$RW_JOBS --define checked=off //http:http //tls:tls //acme:acme //authority:authority //certs:certs //h2:h2 //web:web //port80:port80 //gzip:gzip //gzip/common:common //gzip/bytes:bytes //gzip/blocks:blocks //gzip/deflate:deflate //gzprobe:gzprobe //tlsprobe:tlsprobe
cmp bazel-bin/web/web bazel-bin/web/web.verdict
cmp bazel-bin/port80/port80 bazel-bin/port80/port80.verdict
install -m755 bazel-bin/web/web web/server
install -m755 bazel-bin/gzprobe/gzprobe web/gzprobe
install -m755 bazel-bin/tlsprobe/tlsprobe web/tlsprobe'
docker run "${flags[@]}" --network none "$image" bash -ec '
cd web
python3 smoke.py ./server
python3 tests/conformance.py ./server
python3 tests/gzip_zlib.py ./gzprobe
python3 tests/zip_rules.py ./gzprobe
python3 tests/p384_openssl.py ./tlsprobe
python3 tests/chain_openssl.py ./tlsprobe
python3 tests/client_openssl.py ./tlsprobe
python3 tests/csr_openssl.py ./tlsprobe
python3 tests/acme_words.py ./tlsprobe
cp Dockerfile.demo Dockerfile
sha256sum server Dockerfile > verified.sha256
cat verified.sha256'
docker run "${flags[@]}" --network none -w /build/rattle/web "$PQ_IMAGE" python3 tests/mlkem_openssl.py ./tlsprobe
