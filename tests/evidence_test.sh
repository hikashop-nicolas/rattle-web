#!/bin/bash
# Fixture tests for what counts as evidence: tools/evidence.sh (release.sh) and tools/ci-wait.sh with a fake gh.
# Usage: tests/evidence_test.sh   (prints one line per check, exits nonzero on a failure)
set -uo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)"
top="$(mktemp -d "${TMPDIR:-/tmp}/evidence-test.XXXXXX")"
trap 'rm -rf "$top"' EXIT
fails=0
want() { # what, expected exit code, actual, output, text it must have
    if [[ "$2" == "$3" && "$4" == *"$5"* ]]; then echo "ok   $1"; else echo "FAIL $1: exit $3, want $2 with '$5': $4"; fails=$((fails + 1)); fi
}
source "$src/tools/evidence.sh"

# --- suites ---
printf '# counts\nalpha 3\n' > "$top/counts"
log() { printf '%b' "$1" > "$top/log"; }
sv() { local o; o="$(suite_verdict "$2" "$3" "$top/log" "$top/counts")"; want "$1" "$4" "$?" "$o" "$5"; }
log 'PASS a\nPASS b\nPASS c\n'; sv "a suite with every check passes" alpha 0 0 "3 passed, 0 failed"
log 'PASS a\nPASS b\nPASS c\nPASS d\n'; sv "more checks than asked pass" alpha 0 0 "4 passed"
log 'PASS a\nPASS b\n'; sv "a suite that ran fewer checks fails" alpha 0 1 "at least 3 required"
log ''; sv "an empty log fails" alpha 0 1 "0 passed"
log 'PASS a\nPASS b\nPASS c\nFAIL d\n'; sv "a FAIL line fails" alpha 0 1 "1 failed"
log 'PASS a\nPASS b\nPASS c\n'; sv "a nonzero exit fails" alpha 1 1 "exit 1"
sv "a suite without a count fails" beta 0 1 "has no count"
required="$(sed -n 's/^required="\(.*\)"/\1/p' "$src/tools/release.sh")"
[[ -n "$required" ]] || { echo "FAIL no list of required suites in tools/release.sh"; exit 1; }
for t in $required; do
    grep -qE "^$t [1-9][0-9]*$" "$src/tests/suite-counts.txt" || want "$t has a count" 0 1 "" "a count"
done

# --- negative controls ---
A=$(printf 'a%.0s' {1..40}); B=$(printf 'b%.0s' {1..40})
printf '# comment\nx ||| y\n\nhttp: p ||| q\n' > "$top/controls"
sum() { printf 'controls: %s from 2 shards at %s\nrefused: %s\nsurvived: %s\nelsewhere: %s\nharness: %s\n' "$1" "$2" "$3" "$4" "$5" "$6" > "$top/sum"; }
cv() { local o; o="$(controls_verdict "$top/sum" "$A" "$top/controls")"; want "$1" "$2" "$?" "$o" "$3"; }
sum 2 "$A" 2 0 0 0; cv "a full run of this revision counts" 0 "2 refused of 2"
sum 2 "$B" 2 0 0 0; cv "a run of another revision does not" 1 "not at $A"
sum 2 "$A+dirty" 2 0 0 0; cv "a run of a dirty tree does not" 1 "+dirty"
sum 1 "$A" 1 0 0 0; cv "a run of some controls does not" 1 "the revision has 2"
sum 0 "" 0 0 0 0; cv "a run of none does not" 1 "unknown revision"
sum 2 "$A" 1 1 0 0; cv "a survivor does not" 1 "1 refused"
sum 2 "$A" 2 0 0 1; cv "a harness error does not" 1 "1 harness"
sum 2 "$A" 2 0 0 0; echo "missing shard: shard-2" >> "$top/sum"; cv "a missing shard does not" 1 "missing shard"
: > "$top/sum"; cv "an empty summary does not" 1 "unknown revision"
rm "$top/sum"; cv "no summary does not" 1 "no summary"

# --- ready.sh's rule ---
R="$top/rel"
rel() { # a release that passes
    rm -rf "$R"; mkdir "$R"; echo binary > "$R/tlsweb"; local s; s="$(sha_of "$R/tlsweb")"
    printf 'git_revision: %s\ntlsweb_sha256: %s\ncontrols_summary: x (2 refused of 2, at y)\nresult: PASS\n' "$A" "$s" > "$R/evidence.txt"
    printf 'git_revision: %s\ntlsweb_sha256: %s\nresult: PASS\n' "$A" "$s" > "$R/site.txt"
}
rv() { local o; o="$(ready_verdict "$R" "$A")"; want "ready: $1" "$2" "$?" "$o" "$3"; }
swap() { sed "$1" "$2" > "$2.n"; mv "$2.n" "$2"; }
rel; rv "all there" 0 "site test passed"
rel; rm "$R/evidence.txt"; rv "no evidence" 1 "run tools/release.sh"
rel; swap 's/^result: PASS/result: FAIL/' "$R/evidence.txt"; rv "failed evidence" 1 "not a pass"
rel; swap "s/$A/$B/" "$R/evidence.txt"; rv "evidence of another revision" 1 "not a pass of $A"
rel; swap 's/^controls_summary.*/controls_summary: none/' "$R/evidence.txt"; rv "no negative controls" 1 "cites no negative controls"
rel; echo other > "$R/tlsweb"; rv "another binary" 1 "not the binary"
rel; rm "$R/tlsweb"; rv "no binary" 1 "not the binary"
rel; rm "$R/site.txt"; rv "no site test" 1 "run tools/site-test.sh"
rel; swap 's/^result: PASS/result: FAIL/' "$R/site.txt"; rv "a failed site test" 1 "not a pass"
rel; swap 's/^tlsweb_sha256: ./tlsweb_sha256: z/' "$R/site.txt"; rv "a site test of another binary" 1 "another binary"

# --- ci-wait.sh, with a gh that answers from files: answer 1, then 2, ... and the last one from then on ---
mkdir "$top/bin"
cat > "$top/bin/gh" <<'GH'
#!/bin/bash
case "$*" in
    "repo view"*) echo owner/repo ;;
    *"/actions/runs?"*)
        n=$(( $(cat "$GH_FAKE/n" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$GH_FAKE/n"
        while [[ ! -f "$GH_FAKE/$n" && $n -gt 1 ]]; do n=$((n - 1)); done
        [[ -f "$GH_FAKE/$n.down" ]] && exit 1
        cat "$GH_FAKE/$n" ;;
esac
GH
chmod +x "$top/bin/gh"
run() { printf '%s\t%s\tpush\t%s\t%s\turl\t2026-01-01T00:00:00Z\n' "$RANDOM" "$1" "$2" "$3"; }
all() { run "Release check" completed "${1:-success}"; run "Source and runner checks" completed success; run "HTTP Garden" completed success; }
new() { rm -rf "$top/gh"; mkdir "$top/gh"; }
cw() { # what, exit, text, options...
    local o w=$1 x=$2 t=$3; shift 3
    o="$(GH_FAKE="$top/gh" CI_WAIT_SLEEP=0 PATH="$top/bin:$PATH" bash "$src/tools/ci-wait.sh" "$@" "$A" 2>&1)"; want "ci-wait: $w" "$x" "$?" "$o" "$t"
}
new; { all; run "Negative controls" completed success; } > "$top/gh/1"
cw "every expected run passed" 0 "all 4 runs passed" --no-wait
new; : > "$top/gh/1"; cw "no run at all is not a pass" 3 "no run of: Release check" --no-wait
new; all > "$top/gh/1"; cw "a missing workflow is not a pass" 3 "no run of: Negative controls" --no-wait
new; : > "$top/gh/1"; touch "$top/gh/1.down"; cw "no answer is not a pass" 2 "did not answer" --no-wait
cw "no answer while waiting gives up" 2 "did not answer"
new; { all; run "Negative controls" in_progress -; } > "$top/gh/1"; cw "a run still going is not a pass" 3 "1 of 4 runs still going" --no-wait
cw "the timeout is not a pass" 3 "not finished" --timeout 0
new; { all failure; run "Negative controls" completed success; } > "$top/gh/1"; cw "a failed run fails" 1 FAILED --no-wait
new; { all skipped; run "Negative controls" completed success; } > "$top/gh/1"; cw "a skipped run fails" 1 FAILED --no-wait
new; { all cancelled; run "Negative controls" queued -; } > "$top/gh/1"; cw "a cancelled run fails, though another still goes" 1 FAILED --no-wait
new; all > "$top/gh/1"; { all; run "Negative controls" in_progress -; } > "$top/gh/2"; { all; run "Negative controls" completed success; } > "$top/gh/3"
cw "waiting goes on until the late run is there and done" 0 "all 4 runs passed"
new; all > "$top/gh/1"; cw "other expectations" 0 "all 3 runs passed" --no-wait --expect "Release check,HTTP Garden"
new; cw "a bad option is a usage error" 2 Usage --timeout soon

[[ $fails -eq 0 ]] && echo "all evidence tests pass" || echo "$fails evidence test(s) failed"
exit $((fails > 0))
