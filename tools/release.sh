#!/bin/bash
# Release build of tlsweb and port80 from one committed revision, with the evidence that its exact bytes passed.
#   tools/release.sh          HEAD, refused if the working tree is dirty
#   tools/release.sh REV      any commit (the working tree is not read)
#   --controls FILE       the negative-control summary to cite (controls.sh's summary.txt)
#   --controls none       cite none (CI: the controls workflow runs them and gates on its own)
#   (no --controls)       the newest logs/controls-*/summary.txt of this checkout
# A summary counts only if it is of this very revision and has every control of its controls.txt; a suite only with
# as many passing checks as tests/suite-counts.txt asks (tools/evidence.sh).
# Output: out/release/<rev>/tlsweb, web, port80, logs/ and evidence.txt (written only when everything passed).
# The same script runs on the Mac (one Docker host, behind lock.sh) and on a GitHub runner.
# Toolchain: toolchain/pin.env through tools/toolchain.sh; RW_JOBS sets Bazel's --jobs (default 6).
set -euo pipefail
cd "$(dirname "$0")/.."
usage() { echo "usage: $0 [--controls SUMMARY|none] [REV]" >&2; exit 2; }
while [[ $# -gt 0 ]]; do
    case "$1" in
        --controls) [[ $# -ge 2 ]] || usage; RW_CONTROLS="$2"; shift 2 ;;
        -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
        -*) usage ;;
        *) break ;;
    esac
done
if [[ $# -gt 1 ]]; then usage; fi
if [[ -n "${RW_CONTROLS:-}" && "$RW_CONTROLS" != none ]]; then
    [[ -f "$RW_CONTROLS" ]] || { echo "release: no controls summary at $RW_CONTROLS" >&2; exit 2; }
    RW_CONTROLS="$(cd "$(dirname "$RW_CONTROLS")" && pwd)/$(basename "$RW_CONTROLS")"
fi
export RW_CONTROLS="${RW_CONTROLS:-}"
if [[ $# -eq 0 && -n "$(git status --porcelain)" ]]; then
    echo "release: the working tree is dirty; commit first or name a revision" >&2; exit 2
fi
rev="$(git rev-parse --verify "${1:-HEAD}^{commit}")"
# Pin the revision now: the queued rerun gets it as its argument (and --controls through RW_CONTROLS).
set -- "$rev"
source tools/lock.sh

source tools/toolchain.sh
source tools/evidence.sh
toolchain=$RATTLE_REV
image=$CHECK_IMAGE
# Suites that need /certs empty and writable (they make their own keys); the others get a fresh cert.
empty_certs=" tlsweb_ticketkey "
# Must exist at the revision; any other tests/tlsweb_*.py there runs too, but for those that
# need a running server and are run by another script (not_alone).
required="tlsweb_cost tlsweb_hosts tlsweb_ranges tlsweb_alpn tlsweb_suites tlsweb_ticketkey tlsweb_bodies tlsweb_static tlsweb_mappings tlsweb_stream tlsweb_headcost tlsweb_hosts_sites tlsweb_redirects tlsweb_share tlsweb_access tlsweb_access_lines tlsweb_headers tlsweb_gzip tlsweb_turns"
# Run by their own steps below, just as necessary.
others="stop.py counters.py new_certs.py logs.py log_lines.py log_day.py whole_day.py tlsweb_ipv6.py ipv6_kernel.py tlsweb_h2_run.sh h2_static.py h2_mappings.py h2_hosts_sites.py h2_redirects.py redirect_cases.py h2_access.py access_cases.py h2_headers.py header_cases.py h2_gzip.py gzip_cases.py gzip_zlib.py zip_rules.py p384_openssl.py chain_openssl.py client_openssl.py csr_openssl.py acme_words.py mlkem_openssl.py mlkem_nist.json tlsweb_hybrid.py acme_pebble.py tls13.py certs384.py p384.py letsencrypt_chain.pem port80.py port80_acme.py tlsweb_sni_certs.py tlsweb_php.py h2_php.py fcgi_fpm.py"
not_alone=" tlsweb_ipv6 tlsweb_h2cases tlsweb_sni_certs tlsweb_php tlsweb_hybrid "
# HTTP/2 (H6): tests/tlsweb_h2_run.sh in the h2tools image; h2spec must pass all of at least this many.
h2spec_min=146
h2image=$H2_IMAGE
pqimage=$PQ_IMAGE

dir="out/release/$rev"
work="out/release/.work-$$"
mkdir -p "$dir/logs" "$work/snap"
rm -f "$dir/evidence.txt" "$dir/evidence.failed.txt"
trap 'rm -rf "$work"' EXIT
ev="$work/evidence"
fail=0
note() { echo "$*" | tee -a "$ev"; }
bad() { note "FAILED: $*"; fail=1; }

note "release: tlsweb"
note "git_revision: $rev"
note "git_subject: $(git log -1 --format=%s "$rev")"
note "started: $(date -u +%Y-%m-%dT%H:%M:%SZ)"

# Clean snapshot of the revision; everything below reads only this.
git archive "$rev" | tar -xf - -C "$work/snap"
for t in $required; do [[ -f "$work/snap/tests/$t.py" ]] || bad "tests/$t.py missing at $rev"; done
for t in $others; do [[ -f "$work/snap/tests/$t" ]] || bad "tests/$t missing at $rev"; done
[[ -f "$work/snap/tests/suite-counts.txt" ]] || bad "tests/suite-counts.txt missing at $rev"
for d in h2 fcgi acme authority certs fcgiprobe port80 gzip gzprobe tlsprobe; do [[ -d "$work/snap/$d" ]] || bad "$d/ missing at $rev"; done
[[ $fail -eq 0 ]] || { mv "$ev" "$dir/evidence.failed.txt"; exit 1; }

# Build in the pinned check image, as check.sh does, plus //tlsweb:tlsweb.
docker exec rw-dev bash -c 'cd /build/rattle && bazel --output_user_root=/build/cache shutdown' >/dev/null 2>&1 || true
tc_images "$work/snap"
tc_volume
flags=("${tc_flags[@]}")
# fcgi: the FastCGI library, which tlsweb uses for PHP; fcgiprobe: its test tool, never released.
# gzip: the compressor (COMPRESSION-PLAN.md), in tlsweb; gzprobe: its test tool, never released. tlsprobe: the same for tls/ and acme/.
pkgs=(http tls h2 fcgi acme authority certs fcgiprobe gzip gzprobe tlsprobe tlsweb port80)
for p in "${pkgs[@]}"; do
    (cd "$work/snap" && COPYFILE_DISABLE=1 tar --no-xattrs -cf - "$p") | docker run "${flags[@]}" -i "$image" bash -ec "rm -rf $p; tar -xf - -C ."
done
(cd "$work/snap" && COPYFILE_DISABLE=1 tar --no-xattrs -cf - -C web src specs proofs BUILD.bazel smoke.py -C .. tests/conformance.py) | \
    docker run "${flags[@]}" -i "$image" bash -ec 'if test -d web; then mv web "previous-$(date +%s%N)"; fi; mkdir web; tar -xf - -C web; install -D /opt/rattle build/rattle'
targets="//http:http //tls:tls //web:web //tlsweb:tlsweb //h2:h2 //fcgi:fcgi //acme:acme //authority:authority //certs:certs //fcgiprobe:fcgiprobe //gzip:gzip //gzip/common:common //gzip/bytes:bytes //gzip/blocks:blocks //gzip/deflate:deflate //gzprobe:gzprobe //tlsprobe:tlsprobe //port80:port80"
docker run "${flags[@]}" --name rw-release "$image" bash -ec "
bazel --batch --output_user_root=/build/cache build --jobs=$RW_JOBS --define checked=off $targets
cmp bazel-bin/web/web bazel-bin/web/web.verdict
cmp bazel-bin/tlsweb/tlsweb bazel-bin/tlsweb/tlsweb.verdict
cmp bazel-bin/port80/port80 bazel-bin/port80/port80.verdict
cmp bazel-bin/certs/certs bazel-bin/certs/certs.verdict" > "$dir/logs/build.log" 2>&1 \
    || { tail -20 "$dir/logs/build.log"; bad "build or verdict comparison (logs/build.log)"; mv "$ev" "$dir/evidence.failed.txt"; exit 1; }
note "verdict: tlsweb, web, port80 and certs are byte-identical to their .verdict outputs"
note "compiler_sha256: $(docker run --rm "$image" sha256sum /opt/rattle | cut -d' ' -f1)"
note "toolchain_revision: $toolchain"
note "check_image: $image $(docker image inspect -f '{{.Id}}' "$image")"
note "h2tools_image: $h2image $(docker image inspect -f '{{.Id}}' "$h2image")"

# Export through a temp file and an atomic rename; the copy must hash like the build output.
for b in tlsweb web port80 certs; do
    want="$(docker run "${flags[@]}" "$image" sha256sum "bazel-bin/$b/$b" | cut -d' ' -f1)"
    tmp="$dir/.$b.$$"
    docker run "${flags[@]}" "$image" cat "bazel-bin/$b/$b" > "$tmp"
    chmod 755 "$tmp"
    got="$(shasum -a 256 "$tmp" | cut -d' ' -f1)"
    [[ "$got" == "$want" ]] || { rm -f "$tmp"; bad "$b export hashes $got, build has $want"; mv "$ev" "$dir/evidence.failed.txt"; exit 1; }
    if [[ -f "$dir/$b" && "$(shasum -a 256 "$dir/$b" | cut -d' ' -f1)" != "$got" ]]; then
        note "note: $dir/$b of an earlier run had other bytes (build not reproducible?)"
    fi
    mv -f "$tmp" "$dir/$b"
    note "${b}_sha256: $got"
done
sha="$(shasum -a 256 "$dir/tlsweb" | cut -d' ' -f1)"
docker run "${flags[@]}" "$image" cat bazel-bin/fcgiprobe/fcgiprobe > "$work/fcgiprobe"
chmod 755 "$work/fcgiprobe"
docker run "${flags[@]}" "$image" cat bazel-bin/gzprobe/gzprobe > "$work/gzprobe"
chmod 755 "$work/gzprobe"
docker run "${flags[@]}" "$image" cat bazel-bin/tlsprobe/tlsprobe > "$work/tlsprobe"
chmod 755 "$work/tlsprobe"

# Each suite: its own container, no network, a fresh /certs, the exported bytes read-only.
abs="$PWD"
counts="$work/snap/tests/suite-counts.txt"
suite() { # name, binary, certs mode (cert|empty|none), image, docker flags (one a line), command...
    local name=$1 bin=$2 mode=$3 img=$4 extra=$5 certs="$work/certs-$1" log="$dir/logs/$1.log" mounts code said x from
    shift 5
    # A test tool stays in the work folder.
    [[ -f "$dir/$bin" ]] && from="$dir/$bin" || from="$work/$bin"
    mounts=(-v "$abs/$from:/rel/$bin:ro" -v "$abs/$work/snap:/t:ro")
    while IFS= read -r x; do [[ -z "$x" ]] || mounts+=("$x"); done <<< "$extra"
    if [[ $mode != none ]]; then
        mkdir -p "$certs"; mounts+=(-v "$abs/$certs:/certs")
        if [[ $mode == cert ]]; then
            docker run --rm --network none -v "$abs/$certs:/certs" "$image" bash -ec '
                openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out /certs/privkey.pem 2>/dev/null
                openssl req -x509 -new -key /certs/privkey.pem -subj /CN=localhost -days 2 -out /certs/fullchain.pem'
        fi
    fi
    set +e
    docker run --rm --network none "${mounts[@]}" -w /tmp "$img" timeout 900 "$@" > "$log" 2>&1
    code=$?
    set -e
    rm -rf "$certs"
    if said="$(suite_verdict "$name" "$code" "$log" "$counts")"; then
        note "suite $name: pass ($said) on $bin, logs/$name.log"
    else
        bad "suite $name: $said on $bin, logs/$name.log"
        grep -E '^FAIL|Error|Traceback' "$log" | head -5 || true
    fi
}
py() { suite "$1" "$2" "$3" "$image" "" python3 "/t/$4" "/rel/$2"; }
py smoke web none web/smoke.py
py conformance web none tests/conformance.py
for f in "$work"/snap/tests/tlsweb_*.py; do
    n="$(basename "$f" .py)"
    [[ "$not_alone" != *" $n "* ]] || continue
    if [[ "$empty_certs" == *" $n "* ]]; then py "$n" tlsweb empty "tests/$n.py"; else py "$n" tlsweb cert "tests/$n.py"; fi
done
# IPv6 (IPV6-PLAN.md): visitors from several networks, so lo gets their addresses.
suite tlsweb_ipv6 tlsweb cert "$image" "--cap-add=NET_ADMIN" python3 /t/tests/tlsweb_ipv6.py /rel/tlsweb
# Plain HTTP (PORT80-PLAN.md): ports below 1024 refused to its user, and a small TCP send buffer.
suite port80 port80 none "$image" "--sysctl=net.ipv4.ip_unprivileged_port_start=1024
--sysctl=net.ipv4.tcp_wmem=4096 8192 16384" python3 /t/tests/port80.py /rel/port80
# The clean stop (RUNNING-PLAN.md phase 1), of both programs; --init, so that what the suite starts is not process 1.
suite stop tlsweb cert "$image" "--init
--sysctl=net.ipv4.ip_unprivileged_port_start=1024
-v
$abs/$dir/port80:/rel/port80:ro" python3 /t/tests/stop.py /rel/tlsweb /rel/port80
# The counters (RUNNING-PLAN.md phase 2).
suite counters tlsweb cert "$image" "--init" python3 /t/tests/counters.py /rel/tlsweb
# New certificates on HUP (RUNNING-PLAN.md phase 4).
suite new_certs tlsweb cert "$image" "--init" python3 /t/tests/new_certs.py /rel/tlsweb
# The logs' files (LOG-PLAN.md phase 2).
suite logs tlsweb cert "$image" "--init" python3 /t/tests/logs.py /rel/tlsweb
# Its lines (LOG-PLAN.md phase 3).
suite log_lines tlsweb cert "$image" "--init" python3 /t/tests/log_lines.py /rel/tlsweb
# A day of it (LOG-PLAN.md phase 5): files renamed, copies stopped and started, requests that try to forge a line.
suite log_day tlsweb cert "$image" "--init
--sysctl=net.ipv4.tcp_migrate_req=1" python3 /t/tests/log_day.py /rel/tlsweb
# A day in a minute (RUNNING-PLAN.md phase 5): certificates change and copies are replaced while visitors come.
suite whole_day tlsweb cert "$image" "--init
--sysctl=net.ipv4.tcp_migrate_req=1" python3 /t/tests/whole_day.py /rel/tlsweb
# HTTP/2: curl, idle GOAWAY, tests/tlsweb_h2cases.py, nghttp, h2load and h2spec, with a small TCP
# send buffer as tests/tlsweb_h2.sh has. A "KNOWN LIMIT" line is neither PASS nor FAIL.
suite tlsweb_h2 tlsweb cert "$h2image" "--sysctl=net.ipv4.tcp_wmem=4096 8192 16384" bash /t/tests/tlsweb_h2_run.sh /rel/tlsweb
h2s="$(grep -E '^[0-9]+ tests, [0-9]+ passed' "$dir/logs/tlsweb_h2.log" | tail -1 || true)"
if [[ "$h2s" =~ ^([0-9]+)\ tests,\ ([0-9]+)\ passed,\ ([0-9]+)\ skipped,\ ([0-9]+)\ failed ]] \
   && (( BASH_REMATCH[2] == BASH_REMATCH[1] && BASH_REMATCH[1] >= h2spec_min && BASH_REMATCH[3] == 0 && BASH_REMATCH[4] == 0 )); then
    note "h2spec: ${BASH_REMATCH[2]} of ${BASH_REMATCH[1]} passed (at least $h2spec_min required)"
else
    bad "h2spec: '${h2s:-no summary line}', want all of at least $h2spec_min passed"
fi
# A site's files over HTTP/2 (STATIC-PLAN.md S5), in the h2tools image for curl, nghttp and h2spec.
suite h2_static tlsweb cert "$h2image" "--sysctl=net.ipv4.tcp_wmem=4096 8192 16384" python3 /t/tests/h2_static.py /rel/tlsweb
# Locations over HTTP/2 (MAPPINGS-PLAN.md), the same way.
suite h2_mappings tlsweb cert "$h2image" "--sysctl=net.ipv4.tcp_wmem=4096 8192 16384" python3 /t/tests/h2_mappings.py /rel/tlsweb
# Sites by host name over HTTP/2 (HOSTS-PLAN.md), the same way.
suite h2_hosts_sites tlsweb cert "$h2image" "--sysctl=net.ipv4.tcp_wmem=4096 8192 16384" python3 /t/tests/h2_hosts_sites.py /rel/tlsweb
# Redirects over HTTP/2 (REDIRECTS-PLAN.md), with h2spec against a site that has them.
suite h2_redirects tlsweb cert "$h2image" "--sysctl=net.ipv4.tcp_wmem=4096 8192 16384" python3 /t/tests/h2_redirects.py /rel/tlsweb
# Access rules over HTTP/2 (ACCESS-PLAN.md), with h2spec against a site that has them.
suite h2_access tlsweb cert "$h2image" "--sysctl=net.ipv4.tcp_wmem=4096 8192 16384" python3 /t/tests/h2_access.py /rel/tlsweb
suite h2_headers tlsweb cert "$h2image" "--sysctl=net.ipv4.tcp_wmem=4096 8192 16384" python3 /t/tests/h2_headers.py /rel/tlsweb
# Compressed files over HTTP/2 (COMPRESSION-PLAN.md phase 3); tests/tlsweb_gzip.py ran with the others above.
suite h2_gzip tlsweb cert "$h2image" "--sysctl=net.ipv4.tcp_wmem=4096 8192 16384" python3 /t/tests/h2_gzip.py /rel/tlsweb
# A certificate per site by server_name (HOSTS-PLAN.md H9 to H13): openssl s_client and curl, HTTP/1.1 and HTTP/2.
suite tlsweb_sni_certs tlsweb cert "$h2image" "--sysctl=net.ipv4.tcp_wmem=4096 8192 16384" python3 /t/tests/tlsweb_sni_certs.py /rel/tlsweb
# A suite that runs on the host and starts its own containers, with a real PHP-FPM pinned by digest in the test.
host_suite() { # name, what it tests, arguments...
    local name=$1 on=$2 log="$dir/logs/$1.log" code said
    shift 2
    set +e; python3 "$work/snap/tests/$name.py" "$@" > "$log" 2>&1; code=$?; set -e
    if said="$(suite_verdict "$name" "$code" "$log" "$counts")"; then
        note "suite $name: pass ($said) on $on, logs/$name.log"
    else
        bad "suite $name: $said on $on, logs/$name.log"
        grep -E '^FAIL|Error|Traceback' "$log" | head -5 || true
    fi
}
# The fcgi crate alone (FCGI-PLAN.md F5), then PHP through tlsweb over HTTP/1.1 (PHP-PLAN.md P4) and HTTP/2 (P5, with h2spec).
host_suite fcgi_fpm fcgiprobe "$work/fcgiprobe"
# The compressor against zlib, and its rules against a second reading of them (COMPRESSION-PLAN.md phases 1 and 2).
suite gzip_zlib gzprobe none "$image" "" python3 /t/tests/gzip_zlib.py /rel/gzprobe
suite zip_rules gzprobe none "$image" "" python3 /t/tests/zip_rules.py /rel/gzprobe
# SHA-384 and P-384 signatures against hashlib and openssl (ACME-PLAN.md phase 1).
suite p384_openssl tlsprobe none "$image" "" python3 /t/tests/p384_openssl.py /rel/tlsprobe
# Certificates of others, up to a root, against openssl (ACME-PLAN.md phase 2).
suite chain_openssl tlsprobe none "$image" "" python3 /t/tests/chain_openssl.py /rel/tlsprobe
# The client's side of TLS 1.3, against openssl and against a server that lies (ACME-PLAN.md phase 3).
suite client_openssl tlsprobe none "$image" "" python3 /t/tests/client_openssl.py /rel/tlsprobe
# Signed messages and certificate requests, read by openssl (ACME-PLAN.md phase 4).
suite csr_openssl tlsprobe none "$image" "" python3 /t/tests/csr_openssl.py /rel/tlsprobe
# ML-KEM-768's encapsulation against NIST's examples and an OpenSSL that knows it (PQ-PLAN.md phase 3).
suite mlkem_openssl tlsprobe none "$pqimage" "" python3 /t/tests/mlkem_openssl.py /rel/tlsprobe
# X25519MLKEM768 in the handshake, with an OpenSSL that knows it and with shares that are wrong (PQ-PLAN.md phase 4).
suite tlsweb_hybrid tlsweb cert "$pqimage" "" python3 /t/tests/tlsweb_hybrid.py /rel/tlsweb
# The words of ACME, against Python's JSON and base64.
suite acme_words tlsprobe none "$image" "" python3 /t/tests/acme_words.py /rel/tlsprobe
host_suite tlsweb_php tlsweb "$dir/tlsweb" "" "$image"
host_suite h2_php tlsweb "$dir/tlsweb" "" "$h2image"
# certbot and lego, webroot mode, against Pebble in a closed network; tlsweb then loads what they got.
host_suite port80_acme port80 "$dir/port80" "$dir/tlsweb" "$image"
# Our own client gets certificates from the same test authority (ACME-PLAN.md phase 4).
host_suite acme_pebble tlsprobe "$work/tlsprobe" "$dir/port80" "$image"
# The program certs: first certificates, a renewal, a restart, and what it refuses (phase 5).
host_suite certs_pebble certs "$work/tlsprobe" "$dir/certs" "$dir/port80" "$dir/tlsweb" "$image"
# The same program with an authority that lies, stops or answers nonsense, and half a year of renewals (phase 6).
host_suite certs_lies tlsprobe "$work/tlsprobe" "$image"
note "h2_known_limits: $(grep -c '^KNOWN LIMIT' "$dir/logs/tlsweb_h2.log" || true) (not failures; logs/tlsweb_h2.log)"

# Negative controls: the summary named by --controls, none, or the newest logs/controls-*/summary.txt.
if [[ "$RW_CONTROLS" == none ]]; then
    ctl=""
    note "controls_summary: none (--controls none: not part of this run)"
elif [[ -n "$RW_CONTROLS" ]]; then
    ctl="$RW_CONTROLS"
else
    ctl="$(ls -t logs/controls-*/summary.txt 2>/dev/null | head -1 || true)"
    [[ -n "$ctl" ]] || bad "controls: no logs/controls-*/summary.txt; name one with --controls, or --controls none"
fi
if [[ -n "$ctl" ]]; then
    if said="$(controls_verdict "$ctl" "$rev" "$work/snap/conformance/controls.txt")"; then
        note "controls_summary: ${ctl#"$PWD/"} ($said, written $(date -r "$ctl" -u +%Y-%m-%dT%H:%M:%SZ))"
    else
        bad "controls in $ctl: $said"
    fi
fi

# Every field must be there before the evidence counts.
for k in git_revision toolchain_revision compiler_sha256 check_image verdict tlsweb_sha256 web_sha256 port80_sha256 controls_summary \
         "suite smoke" "suite conformance" "suite tlsweb_h2" "suite h2_static" "suite h2_mappings" "suite h2_hosts_sites" "suite h2_redirects" "suite h2_access" "suite h2_headers" "suite h2_gzip" "suite tlsweb_sni_certs" "suite fcgi_fpm" "suite tlsweb_php" "suite h2_php" "suite stop" "suite counters" "suite new_certs" "suite logs" "suite log_lines" "suite log_day" "suite whole_day" "suite port80" "suite port80_acme" h2spec h2tools_image $(for t in $required; do echo "suite_$t"; done); do
    grep -q "^${k//_/[ _]}:" "$ev" || bad "evidence has no '$k' line"
done
if [[ $fail -ne 0 ]]; then
    note "result: FAIL"; mv "$ev" "$dir/evidence.failed.txt"
    echo "release: FAILED, see $dir/evidence.failed.txt" >&2; exit 1
fi
note "result: PASS"
note "finished: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
mv "$ev" "$dir/evidence.txt"
echo "release: $dir/tlsweb sha256 $sha (evidence in $dir/evidence.txt)"
