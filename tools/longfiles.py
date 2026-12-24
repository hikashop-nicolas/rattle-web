"""No source file over 1,000 lines (STRUCTURE-PLAN.md T1), except those of tools/longfiles.txt, which may only get shorter.
Usage: python3 tools/longfiles.py [--write]   (from the repository's root; --write lowers the list to today's lengths, and never raises it)"""
import subprocess, sys

LIMIT, LIST = 1000, "tools/longfiles.txt"
KINDS = (".rt", ".antt", ".py", ".sh")
top = {}
for l in open(LIST, encoding="utf-8"):
    if l.strip() and not l.startswith("#"): n, f = l.split(); top[f] = int(n)
files = subprocess.run(["git", "ls-files", "-z"], capture_output=True, text=True, check=True).stdout.split("\0")
long, bad = {}, []
for f in files:
    if not f.endswith(KINDS): continue
    try: n = open(f, "rb").read().count(b"\n")
    except FileNotFoundError: continue
    if n > LIMIT: long[f] = n
    if n > max(LIMIT, top.get(f, 0)): bad.append(f"{f}: {n} lines, at most {max(LIMIT, top.get(f, 0))}")
if "--write" in sys.argv[1:]:
    keep = {f: min(n, top[f]) for f, n in long.items() if f in top}
    head = [l for l in open(LIST, encoding="utf-8") if l.startswith("#")]
    open(LIST, "w", encoding="utf-8").write("".join(head) + "".join(f"{n} {f}\n" for f, n in sorted(keep.items(), key=lambda x: (-x[1], x[0]))))
else:
    bad += [f"{f}: {top[f]} lines in {LIST}, {long.get(f, 'under the limit')} now: run tools/longfiles.py --write" for f in top if long.get(f, 0) < top[f]]
print("\n".join(bad + [f"longfiles: {len(long)} files over {LIMIT} lines, {len(bad)} problem(s)"]))
sys.exit(bool(bad))
