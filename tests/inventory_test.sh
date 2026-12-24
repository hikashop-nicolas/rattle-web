#!/bin/bash
# What tools/inventory.py and tools/longfiles.py must refuse, on a small made-up tree. No toolchain needed.
# Usage: tests/inventory_test.sh
set -uo pipefail
src="$(cd "$(dirname "$0")/.." && pwd)"
top="$(mktemp -d "${TMPDIR:-/tmp}/inventory-test.XXXXXX")"; trap 'rm -rf "$top"' EXIT
fails=0; cd "$top"; git init -q .
new() {
    rm -rf ./*; mkdir -p a/proofs a/specs b/proofs conformance docs tools
    printf 'targets=("|     a/src/lib.rt   tools/dev.sh"\n         "aspec| a/specs/Lib.antt tools/dev.sh")\n' > tools/controls.sh
    printf 'aspec@low: x = 1 ||| x = 2\n' > conformance/controls.txt
    printf 'from Rattle.a.crate.proofs.Low use low\n\n-- Said of high.\npub high : (n : N)\n    → P n\nhigh n = low n\n\npub local : P 0\nlocal =\n  let low : P 0 = refl in\n  low\n\npub bare : P 1\nbare = refl\n' > a/proofs/High.antt
    printf 'pub low : (n : N) → P n\nlow n = refl\n' > a/proofs/Low.antt
    printf 'pub low : Q\nlow = refl\n\npub other : Q\nother = low\n' > b/proofs/Lib.antt
    printf 'assume A1 One | first\n== Title\nclaim It holds.\nnot All.\nneeds A1\ntheorem a/proofs/High.antt high\n' > conformance/inventory.txt
}
t() { # NAME WANT-EXIT WANT-TEXT COMMAND...
    local name="$1" want="$2" text="$3" got; shift 3
    out="$("$@" 2>&1)"; got=$?
    if [[ $got -eq $want && "$out" == *"$text"* ]]; then echo "ok   $name"
    else echo "FAIL $name (exit $got): $out"; fails=$((fails + 1)); fi
}
inv() { python3 "$src/tools/inventory.py" "$@"; }
page() { grep -qF -- "$1" docs/PROOFS.md; }

new; t "a theorem with a control on a step of its proof" 0 "1 theorems, 0 named" inv
t "the page has the whole statement" 0 "" page "    → P n"
t "the page has the comment" 0 "" page "Said of high."
t "the page names the steps" 0 "" page '`high` uses `low`'
t "the page that was just written is current" 0 "" inv --check
sed -i.bak 's/→ P n/→ P (n + 1)/' a/proofs/High.antt; t "a statement that changed makes the page old" 1 "out of date" inv --check
new; t "no page at all" 1 "out of date" inv --check
new; sed -i.bak 's/ high$/ gone/' conformance/inventory.txt; t "a theorem that is gone" 1 "no gone in" inv
new; sed -i.bak 's/ high$/ bare/' conformance/inventory.txt; t "a theorem without a control" 1 "no control names bare" inv
new; sed -i.bak 's/ high$/ local/' conformance/inventory.txt; t "a local name is not the theorem of that name" 1 "no control names local" inv
new; sed -i.bak 's|a/proofs/High.antt high|b/proofs/Lib.antt other|' conformance/inventory.txt; t "nor is one of another crate" 1 "no control names other" inv
new; sed -i.bak 's/^needs A1/needs A7/' conformance/inventory.txt; t "an assumption that is not listed" 1 "no assumption A7" inv
new; sed -i.bak '/^not/d' conformance/inventory.txt; t "a claim that does not say what it leaves out" 1 "needs a claim, a not" inv

long() { python3 "$src/tools/longfiles.py" "$@"; }
lines() { yes x | head -n "$1" > "$2"; git add -A; }
new; printf '# list\n1200 a/old.rt\n' > tools/longfiles.txt; lines 1200 a/old.rt; lines 1000 a/new.rt; t "1,000 lines, and a listed file as it was" 0 "0 problem" long
lines 1001 a/new.rt; t "a new file over the limit" 1 "a/new.rt: 1001 lines, at most 1000" long
lines 9 a/new.rt; lines 1201 a/old.rt; t "a listed file that grew" 1 "a/old.rt: 1201 lines, at most 1200" long
long --write > /dev/null; t "--write does not raise the list" 1 "at most 1200" long
lines 1100 a/old.rt; t "a listed file that shrank must be written down" 1 "run tools/longfiles.py --write" long
long --write > /dev/null; t "and is" 0 "0 problem" long
lines 1150 a/old.rt; t "after which it cannot grow back" 1 "at most 1100" long

[[ $fails -eq 0 ]] && echo "all inventory tests pass" || echo "$fails inventory test(s) failed"
exit $((fails > 0))
