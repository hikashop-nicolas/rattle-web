"""Every line of controls.txt must still match its source file exactly once, or it breaks nothing and proves nothing.
Takes a second and needs no toolchain, so a stale line fails on its branch, not in the full run after the merge.
Usage: python3 tools/controls-stale.py [FILE]   (from the repository's root; the table of prefixes is the one in controls.sh)"""
import re, sys

files = {m[1]: m[2] for m in re.finditer(r'^(?:targets=\(| +)"(\w*)\|\s+(\S+)\s+tools/', open("tools/controls.sh").read(), re.M)}
text, stale, seen = {}, 0, 0
for i, line in enumerate(open(sys.argv[1] if len(sys.argv) > 1 else "conformance/controls.txt", newline="", encoding="utf-8"), 1):
    line = line.rstrip("\n")
    if line.startswith("#") or " ||| " not in line: continue
    m = re.match(r"(\w+)(@[\w-]+)?: ", line)
    prefix = m[1] if m and m[1] in files else ""
    old = (line[m.end():] if prefix else line).split(" ||| ")[0].replace("\\n", "\n")
    f = files[prefix]
    if f not in text: text[f] = open(f, newline="", encoding="utf-8").read()
    n = text[f].count(old); seen += 1
    if n != 1: stale += 1; print(f"controls.txt:{i}: found {n} times in {f}: {old[:120]!r}")
print(f"{seen} controls, {stale} stale")
sys.exit(stale > 0 or seen == 0)
