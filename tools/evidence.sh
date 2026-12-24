# What release.sh accepts as evidence; sourced by it and by tests/evidence_test.sh.
# Each function prints one line: why it refuses (exit 1), or what it saw (exit 0).

# A suite: exit code 0, no FAIL line, and at least as many PASS lines as COUNTS (tests/suite-counts.txt) asks of it.
suite_verdict() { # name, exit code, log, counts file
    local pass failn want
    pass=$(grep -c '^PASS' "$3" || true); failn=$(grep -c '^FAIL' "$3" || true)
    want=$(awk -v n="$1" '$1 == n { print $2 }' "$4")
    if [[ "$2" != 0 || "$failn" != 0 ]]; then echo "exit $2, $pass passed, $failn failed"; return 1; fi
    if [[ ! "$want" =~ ^[1-9][0-9]*$ ]]; then echo "$pass passed, but $(basename "$4") has no count for it"; return 1; fi
    if (( pass < want )); then echo "$pass passed, at least $want required"; return 1; fi
    echo "$pass passed, 0 failed"
}

# A negative-control summary: of exactly this revision, over every control of its controls.txt, all refused.
controls_verdict() { # summary, revision, controls file
    local head r s e h n at want
    [[ -f "$1" ]] || { echo "no summary at $1"; return 1; }
    head="$(head -1 "$1")"
    n=$(sed -n '1s/^controls: \([0-9][0-9]*\) from .*/\1/p' "$1"); at="${head##* at }"
    r=$(sed -n 's/^refused: \([0-9]*\)$/\1/p' "$1"); s=$(sed -n 's/^survived: \([0-9]*\)$/\1/p' "$1")
    e=$(sed -n 's/^elsewhere: \([0-9]*\)$/\1/p' "$1"); h=$(sed -n 's/^harness: \([0-9]*\)$/\1/p' "$1")
    want=$(grep -v '^#' "$3" | grep -c '[^[:space:]]' || true)
    if [[ "$at" != "$2" ]]; then echo "a run at ${at:-an unknown revision}, not at $2"; return 1; fi
    if [[ "$want" == 0 || "$n" != "$want" || "$r" != "$want" ]]; then echo "${n:-no} controls run, ${r:-none} refused; the revision has $want"; return 1; fi
    if [[ "$s" != 0 || "$e" != 0 || "$h" != 0 ]]; then echo "${s:-?} survived, ${e:-?} elsewhere, ${h:-?} harness errors"; return 1; fi
    if grep -qE '^(missing shard|repeated ids): ' "$1"; then echo "an incomplete merge: $(grep -m1 -E '^(missing shard|repeated ids): ' "$1")"; return 1; fi
    echo "$r refused of $want, 0 survived, 0 elsewhere, 0 harness errors, at $at"
}

# A field of an evidence file ("name: value").
field() { sed -n "s/^$1: //p" "$2" 2>/dev/null | tail -1; }
sha_of() { if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi 2>/dev/null | cut -d' ' -f1; }

# A release that may go out: DIR holds what release.sh and tools/site-test.sh wrote about revision REV, both passed,
# both about the very binary that lies there, and the negative controls are cited.
ready_verdict() { # DIR, REV
    local e="$1/evidence.txt" t="$1/site.txt" sha
    [[ -f "$e" ]] || { echo "no $e: run tools/release.sh"; return 1; }
    [[ "$(field result "$e")" == PASS && "$(field git_revision "$e")" == "$2" ]] || { echo "$e is not a pass of $2"; return 1; }
    [[ "$(field controls_summary "$e")" == *" refused of "* ]] || { echo "$e cites no negative controls: run release.sh --controls SUMMARY"; return 1; }
    sha="$(sha_of "$1/tlsweb")"
    [[ -n "$sha" && "$sha" == "$(field tlsweb_sha256 "$e")" ]] || { echo "$1/tlsweb is not the binary of $e"; return 1; }
    [[ -f "$t" ]] || { echo "no $t: run tools/site-test.sh"; return 1; }
    [[ "$(field result "$t")" == PASS && "$(field git_revision "$t")" == "$2" ]] || { echo "$t is not a pass of $2"; return 1; }
    [[ "$(field tlsweb_sha256 "$t")" == "$sha" ]] || { echo "$t is about another binary"; return 1; }
    echo "release checks, negative controls and site test passed on tlsweb $sha"
}
