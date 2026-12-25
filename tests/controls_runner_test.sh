#!/bin/bash
# Fixture tests for controls.sh: fake trial scripts in a throwaway git repo, no Docker.
# Usage: tests/controls_runner_test.sh   (prints one line per check, exits nonzero on a failure)
set -uo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)"
top="$(mktemp -d "${TMPDIR:-/tmp}/controls-test.XXXXXX")"
[[ -n "${KEEP:-}" ]] && echo "keeping $top" || trap 'rm -rf "$top"' EXIT
fails=0
ok() { echo "ok   $1"; }
bad() { echo "FAIL $1"; fails=$((fails + 1)); }
check() { if eval "$2"; then ok "$1"; else bad "$1"; fi; }

# A repo with the real runner and lock.sh, and a fake dev.sh whose output depends on lib.rt.
make_repo() {
    local r="$top/$1"; mkdir -p "$r/http/src" "$r/tmp" "$r/state"
    mkdir -p "$r/tools" "$r/conformance"; cp "$src/tools/controls.sh" "$src/tools/lock.sh" "$r/tools/"
    mkdir -p "$r/http/specs" "$r/http/proofs"; printf 'spec base\n' > "$r/http/specs/Php.antt"
    printf 'pub lemma-a : A\nlemma-a = refl\n\n-- the lemma\npub lemma-b : (n : B)\n    → C\nlemma-b n = refl\n' > "$r/http/proofs/Named.antt"
    mkdir -p "$r/web/src"; printf 'fn base\n' > "$r/http/src/lib.rt"; printf 'fn base\n' > "$r/web/src/main.rt"
    cat > "$r/tools/dev.sh" <<'EOF'
#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/lock.sh
c=$(cat http/src/lib.rt web/src/main.rt http/specs/Php.antt)
echo "$PWD" >> "$FIXTURE_STATE/trial-dirs"
case "$c" in
  *SLOW*) touch "$FIXTURE_STATE/started"; sleep 3; c="$(cat http/src/lib.rt) GOAL" ;;
  *SLEEP*) touch "$FIXTURE_STATE/started"; sleep 30; echo "http passes its trial."; exit 0 ;;
esac
case "$c" in
  *GOAL*) printf 'error: `f` has goals that its tactic doesn'"'"'t prove\n    --> http/src/lib.rt:1:1\n\nfound 1 error\n'; exit 1 ;;
  *PROOFEQ*) printf 'error: expected type `a ≡ b`, but this has type `a ≡ a`\n   --> http/proofs/Lib.antt:4:9\n'; exit 1 ;;
  *WEBPROOF*) printf 'error: `grind` found no proof.\n   --> web/proofs/Lib.antt:201:7\n'; exit 1 ;;
  *TACTIC*) printf 'error: change the statement — `grind`: the goal does not follow.\n   --> http/proofs/Lib.antt:7:2\n'; exit 1 ;;
  *FIELD*) printf 'error: record `k` has no field `call-2`\n   --> http/proofs/Lib.antt:8:3\n'; exit 1 ;;
  *SPECLEMMA*) printf 'error: `grind` found no proof.\n   --> http/proofs/Named.antt:6:2\n\nerror: `f` has goals that its tactic doesn'"'"'t prove\n    --> http/src/lib.rt:1:1\n'; exit 1 ;;
  *SPECSYNTAX*) printf 'error: this is neither a signature nor a definition\n   --> http/specs/Php.antt:1:1\n'; exit 1 ;;
  *TYPE*) printf 'error: record `R` has no field `x`\n   --> http/src/lib.rt:3:5\n'; exit 1 ;;
  *WEBSECRET*) printf 'error: a field here is private\n   --> web/src/main.rt:3:5\n'; exit 1 ;;
  *ELSEWHERE*) printf 'error: `g` has goals that its tactic doesn'"'"'t prove\n   --> tls/src/lib.rt:9:1\n'; exit 1 ;;
  *NOOUT*) echo "Error response from daemon: No such container: rw-dev" >&2; exit 1 ;;
  *UNAVAIL*) echo unavailable >&2; exit 125 ;;
  *EXIT0*) echo "nothing to say"; exit 0 ;;
  *BROKEN*) echo "unavailable" >&2; exit 125 ;;
esac
echo "http passes its trial. Only a build checks the rest, and gives a verdict."
EOF
    cp "$r/tools/dev.sh" "$r/tools/h2dev.sh"   # h2/ sources are absent: h2 controls cannot apply
    cp "$r/tools/dev.sh" "$r/tools/webdev.sh"
    chmod +x "$r/tools/dev.sh" "$r/tools/h2dev.sh" "$r/tools/webdev.sh" "$r/tools/controls.sh"
    printf 'tmp/\nstate/\nlogs/\n' > "$r/.gitignore"
    (cd "$r" && git init -q && git add -A && git -c commit.gpgsign=false -c user.name=t -c user.email=t@t commit -qm "test: fixture")
}
run() {  # run REPO ARGS...: sets rc, output in $r/out.txt
    local r="$top/$1"; shift
    (cd "$r" && TMPDIR="$r/tmp" FIXTURE_STATE="$r/state" CONTROLS_LOCK="${LOCK:-$r/state/lock}" \
        tools/controls.sh --log-dir "$r/logs/run" "$@") > "$r/out.txt" 2>&1
    rc=$?
}
outcome() { awk -F'\t' -v t="$2" 'NR > 1 && index($1, "L" t "-") == 1 { print $2 "/" $3 }' "$top/$1/logs/run/results.tsv"; }
pristine() { [[ "$(cat "$top/$1/http/src/lib.rt")" == "fn base" && -z "$(git -C "$top/$1" status --porcelain -- http)" ]]; }
notmp() { [[ -z "$(ls -A "$top/$1/tmp")" ]]; }

# 1. The review's fixture: a trial that cannot run is never a refusal.
mkdir -p "$top/review/http/src"
mkdir -p "$top/review/tools" "$top/review/conformance"; cp "$src/tools/controls.sh" "$top/review/tools/"
echo original > "$top/review/http/src/lib.rt"; echo 'original ||| changed' > "$top/review/conformance/controls.txt"
printf '#!/bin/bash\necho unavailable >&2\nexit 125\n' > "$top/review/tools/dev.sh"; chmod +x "$top/review/tools/dev.sh"
(cd "$top/review" && bash tools/controls.sh) > /dev/null 2>&1; rc=$?
check "review fixture (no git, trial unavailable) fails the run" '[[ $rc -ne 0 ]]'
make_repo unavail
printf 'fn base\nBROKEN\n' > "$top/unavail/http/src/lib.rt"; git -C "$top/unavail" commit -qam "test: broken"
echo "BROKEN ||| BROKEN2" > "$top/unavail/controls.txt"
run unavail controls.txt
check "trial that fails unmutated is a setup failure (exit 2)" '[[ $rc -eq 2 ]] && grep -q "does not pass unmutated" "$top/unavail/out.txt"'

# 2. Each classification, in one run.
make_repo cls
cat > "$top/cls/ctl.txt" <<'EOF'
# one of each
fn base ||| fn base GOAL
fn base ||| fn base PROOFEQ
fn base ||| fn base TYPE
fn base ||| fn base SURVIVE
fn base ||| fn base ELSEWHERE
fn base ||| fn base NOOUT
fn base ||| fn base EXIT0
fn base ||| fn base UNAVAIL
not there ||| anything
h2: x ||| y
web: fn base ||| fn base WEBPROOF
fn base ||| fn base TACTIC
fn base ||| fn base FIELD
web@types: fn base ||| fn base WEBSECRET
web@types: fn base ||| fn base WEBPROOF
EOF
run cls ctl.txt
check "mixed run exits 1" '[[ $rc -eq 1 ]]'
check "goal failure is refused/proof" '[[ $(outcome cls 2) == refused/proof ]]'
check "failed equation in a proof file is refused/proof" '[[ $(outcome cls 3) == refused/proof ]]'
check "type error in the source is unproved" '[[ $(outcome cls 4) == unproved/- ]]'
check "passing trial is survived" '[[ $(outcome cls 5) == survived/- ]]'
check "diagnostic in another crate is a harness error" '[[ $(outcome cls 6) == harness/- ]]'
check "Docker failure without diagnostics is a harness error" '[[ $(outcome cls 7) == harness/- ]]'
check "exit 0 without the pass line is a harness error" '[[ $(outcome cls 8) == harness/- ]]'
check "unavailable checker (exit 125) is a harness error" '[[ $(outcome cls 9) == harness/- ]]'
check "mutation that does not apply is a harness error" '[[ $(outcome cls 10) == harness/- ]]'
check "missing source file for a prefix is a harness error" '[[ $(outcome cls 11) == harness/- ]]'
check "web/ diagnostic for web/src/main.rt is refused/proof" '[[ $(outcome cls 12) == refused/proof ]]'
check "failed tactic in a proof file is refused/proof" '[[ $(outcome cls 13) == refused/proof ]]'
check "missing name in a proof file is unproved" '[[ $(outcome cls 14) == unproved/- ]]'
check "prefix@types: a type error in the file is refused/types" '[[ $(outcome cls 15) == refused/types ]]'
check "prefix@types: a proof failure is elsewhere" '[[ $(outcome cls 16) == elsewhere/- ]]'
check "summary lists the unproved and the survivors" 'grep -q "^unproved: L4-" "$top/cls/logs/run/summary.txt" && grep -q "^survived: L5-" "$top/cls/logs/run/summary.txt"'
check "one log per control, with revision and outcome" '[[ $(ls "$top/cls/logs/run"/L*.log | wc -l) -eq 15 ]] && grep -q "^status: 1$" "$top/cls/logs/run/L2-"*.log && grep -q "^revision: [0-9a-f]\{40\}+dirty" "$top/cls/logs/run/L2-"*.log'
check "each mutant runs its trial once (3 baselines + 13 trials)" '[[ $(wc -l < "$top/cls/state/trial-dirs") -eq 16 ]]'
check "trials run in the snapshot, not the checkout" '! grep -qx "$top/cls" "$top/cls/state/trial-dirs"'
check "checkout untouched, snapshot removed" 'pristine cls && notmp cls'

# 2b. prefix@NAME: the named proof has to fail; a spec mutation must name one.
make_repo named
cat > "$top/named/ctl.txt" <<'EOF'
phpspec@lemma-b: spec base ||| spec base SPECLEMMA
phpspec@lemma-a: spec base ||| spec base SPECLEMMA
phpspec@lemma-b: spec base ||| spec base SPECSYNTAX
phpspec@lemma-b: spec base ||| spec base SURVIVE
EOF
run named ctl.txt
check "a spec mutation that fails the named proof is refused/proof" '[[ $(outcome named 1) == refused/proof ]]'
check "one that fails only another proof is elsewhere" '[[ $(outcome named 2) == elsewhere/- ]]'
check "a syntax error in the spec is not a refusal" '[[ $(outcome named 3) == elsewhere/- ]]'
check "a spec mutation nothing catches is survived" '[[ $(outcome named 4) == survived/- ]]'
check "elsewhere fails the run and is listed" '[[ $rc -eq 1 ]] && grep -q "^elsewhere: 2$" "$top/named/logs/run/summary.txt" && grep -q "^elsewhere: L2-" "$top/named/logs/run/summary.txt"'
printf 'phpspec: spec base ||| spec base SPECLEMMA\n' > "$top/named/ctl2.txt"
run named ctl2.txt
check "a spec mutation that names no proof fails the setup (exit 2)" '[[ $rc -eq 2 ]]'

# 3. All refused: success.
make_repo good
printf 'fn base ||| fn base GOAL\nfn base ||| fn base TACTIC\n' > "$top/good/ctl.txt"
run good ctl.txt
check "all refused exits 0" '[[ $rc -eq 0 ]] && grep -q "^refused: 2" "$top/good/logs/run/summary.txt"'

# 4. Empty and missing control files, missing trial script, unusable lock.
make_repo empty
printf '# only a comment\n\n' > "$top/empty/ctl.txt"
run empty ctl.txt
check "control file with no controls fails (exit 2)" '[[ $rc -eq 2 ]]'
run empty nosuch.txt
check "missing control file fails (exit 2)" '[[ $rc -eq 2 ]]'
printf 'web: fn base ||| fn base GOAL\n' > "$top/empty/ctl3.txt"
rm "$top/empty/tools/webdev.sh"
run empty ctl3.txt
check "missing trial script fails the setup (exit 2)" '[[ $rc -eq 2 ]] && grep -q "webdev.sh does not pass unmutated" "$top/empty/out.txt"'
printf 'fn base ||| fn base GOAL\n' > "$top/empty/ctl2.txt"
LOCK="$top/empty/no/such/dir/lock" run empty ctl2.txt
check "unusable build lock fails the setup (exit 2)" '[[ $rc -eq 2 ]]'

# 5. Timeout.
make_repo slow
printf 'fn base ||| fn base SLEEP\n' > "$top/slow/ctl.txt"
CONTROLS_TIMEOUT=8 run slow ctl.txt
check "trial over the time limit is a harness error" '[[ $rc -eq 1 && $(outcome slow 1) == harness/- ]] && grep -q timeout "$top/slow/logs/run/results.tsv"'

# 6. Interruption: the checkout and temp dir are left clean, the trial is stopped.
make_repo intr
printf 'fn base ||| fn base SLEEP\n' > "$top/intr/ctl.txt"
(cd "$top/intr" && TMPDIR="$top/intr/tmp" FIXTURE_STATE="$top/intr/state" CONTROLS_LOCK="$top/intr/state/lock" \
    exec tools/controls.sh --log-dir "$top/intr/logs/run" ctl.txt) > "$top/intr/out.txt" 2>&1 &
pid=$!
for _ in $(seq 100); do [[ -e "$top/intr/state/started" ]] && break; sleep 0.1; done
kill -TERM "$pid"; wait "$pid"; rc=$?
sleep 3
check "interrupt (TERM) exits 130" '[[ $rc -eq 130 ]]'
check "interrupt leaves the checkout untouched and no snapshot" 'pristine intr && notmp intr'
check "interrupt stops the running trial" '! pgrep -f "$top/intr/tmp" > /dev/null'

# 7. Editing the checkout during a run is safe.
make_repo edit
printf 'fn base ||| fn base SLOW\n' > "$top/edit/ctl.txt"
(cd "$top/edit" && TMPDIR="$top/edit/tmp" FIXTURE_STATE="$top/edit/state" CONTROLS_LOCK="$top/edit/state/lock" \
    exec tools/controls.sh --log-dir "$top/edit/logs/run" ctl.txt) > "$top/edit/out.txt" 2>&1 &
pid=$!
for _ in $(seq 100); do [[ -e "$top/edit/state/started" ]] && break; sleep 0.1; done
printf 'fn base\nfn edited during the run\n' > "$top/edit/http/src/lib.rt"
wait "$pid"; rc=$?
check "edit during a run: the run still judges the snapshot" '[[ $rc -eq 0 && $(outcome edit 1) == refused/proof ]]'
check "edit during a run: the edit is kept" 'grep -q "edited during the run" "$top/edit/http/src/lib.rt"'

# 8. Rewriting controls.sh in place during a run (an edit, a merge) does not disturb the run.
make_repo self
printf 'fn base ||| fn base SLOW\n' > "$top/self/ctl.txt"
(cd "$top/self" && TMPDIR="$top/self/tmp" FIXTURE_STATE="$top/self/state" CONTROLS_LOCK="$top/self/state/lock" \
    exec tools/controls.sh --log-dir "$top/self/logs/run" ctl.txt) > "$top/self/out.txt" 2>&1 &
pid=$!
for _ in $(seq 100); do [[ -e "$top/self/state/started" ]] && break; sleep 0.1; done
python3 -c 'import sys; p = sys.argv[1]; s = open(p).read(); open(p, "w").write("#!/bin/bash\n# " + "x" * 300 + "\n" + s.split("\n", 1)[1])' "$top/self/tools/controls.sh"
wait "$pid"; rc=$?
check "rewriting controls.sh during a run is safe" '[[ $rc -eq 0 && $(outcome self 1) == refused/proof ]] && grep -q "^refused: 1" "$top/self/out.txt"'

# 9. Slices and line selections cover each control once; the merge tool joins and judges them.
make_repo slice
printf '# head\nfn base ||| fn base GOAL\nweb: fn base ||| fn base WEBPROOF\nfn base ||| fn base TACTIC\nweb: fn base ||| fn base WEBPROOF again\nfn base ||| fn base TACTIC two\n' > "$top/slice/ctl.txt"
for k in 1 2 3 4; do
    run slice --slice "$k/4" ctl.txt; src_rc[$k]=$rc
    mv "$top/slice/logs/run" "$top/slice/logs/s$k"
done
check "every slice of an all-refused file exits 0" '[[ ${src_rc[1]}${src_rc[2]}${src_rc[3]}${src_rc[4]} == 0000 ]]'
check "slices cover each control exactly once" '[[ "$(cat "$top/slice/logs"/s*/results.tsv | grep -o "^L[0-9]*" | sort | tr "\n" " ")" == "L2 L3 L4 L5 L6 " ]]'
check "a slice runs only the trials it needs" '! grep -q "webdev" "$top/slice/logs/s1/"baseline-* 2>/dev/null && ls "$top/slice/logs/s1" | grep -q "^baseline-dev.log$" && ! ls "$top/slice/logs/s1" | grep -q webdev'
tools="$src/tools"
"$tools/controls-merge.sh" --expect 4 --out "$top/slice/logs/merged" "$top/slice/logs"/s* > /dev/null; rc=$?
check "merge of complete all-refused shards exits 0" '[[ $rc -eq 0 ]] && grep -q "^refused: 5$" "$top/slice/logs/merged/summary.txt" && grep -q "^survived: 0$" "$top/slice/logs/merged/summary.txt"'
"$tools/controls-merge.sh" --expect 5 --out "$top/slice/logs/m2" "$top/slice/logs"/s* "$top/slice/logs/nosuch" > /dev/null; rc=$?
check "merge with a missing shard fails" '[[ $rc -ne 0 ]] && grep -q "^missing shard: nosuch" "$top/slice/logs/m2/summary.txt"'
run slice --slice 1/9 ctl.txt
check "an empty slice exits 0 with a zero summary" '[[ $rc -eq 0 ]] && grep -q "^refused: 0$" "$top/slice/logs/run/summary.txt"'
rm -rf "$top/slice/logs/run"
printf 'fn base ||| fn base GOAL\nfn base ||| fn base SURVIVE\nfn base ||| fn base TACTIC\n' > "$top/slice/ctl2.txt"
run slice --lines 1,3 ctl2.txt
check "--lines runs only the listed lines" '[[ $rc -eq 0 && $(outcome slice 1) == refused/proof && $(outcome slice 3) == refused/proof && -z "$(outcome slice 2)" ]]'
mv "$top/slice/logs/run" "$top/slice/logs/l1"
run slice --lines 2 ctl2.txt
mv "$top/slice/logs/run" "$top/slice/logs/l2"
"$tools/controls-merge.sh" --expect 2 --out "$top/slice/logs/m3" "$top/slice/logs/l1" "$top/slice/logs/l2" > /dev/null; rc=$?
check "merge with a survivor fails and names it" '[[ $rc -ne 0 ]] && grep -q "^survived: L2-" "$top/slice/logs/m3/summary.txt"'
run slice --lines x ctl2.txt
check "bad --lines fails the setup (exit 2)" '[[ $rc -eq 2 ]]'
run slice --slice 5/4 ctl2.txt
check "bad --slice fails the setup (exit 2)" '[[ $rc -eq 2 ]]'

# 10. controls-changed lists the control lines a commit adds or changes against its base.
make_repo changed
(cd "$top/changed" && printf '# c\nfn base ||| fn base GOAL\nfn base ||| fn base TYPE\n' > conformance/controls.txt && git add conformance/controls.txt \
    && git -c commit.gpgsign=false -c user.name=t -c user.email=t@t commit -qm "test: controls" && git branch -q base \
    && printf '# c\nfn base ||| fn base GOAL\n# new\nfn base ||| fn base FIELD\nfn base ||| fn base TYPE2\n' > conformance/controls.txt \
    && git -c commit.gpgsign=false -c user.name=t -c user.email=t@t commit -qam "test: change")
got="$(cd "$top/changed" && "$tools/controls-changed.sh" base)"
check "controls-changed lists added and changed control lines only" '[[ "$got" == "4-5" ]]'
got="$(cd "$top/changed" && "$tools/controls-changed.sh" HEAD)"
check "controls-changed prints nothing without changes" '[[ -z "$got" ]]'

[[ $fails -eq 0 ]] && echo "all controls runner tests pass" || echo "$fails controls runner test(s) failed"
exit $((fails > 0))
