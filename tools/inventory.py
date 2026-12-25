"""The proof inventory (STRUCTURE-PLAN.md): docs/PROOFS.md from conformance/inventory.txt, the proofs and controls.txt.
Fails when a theorem is gone, or when no control names it or a step that its proof uses.
Usage: python3 tools/inventory.py [--check]   (from the repository's root; --check writes nothing and fails when the page is out of date)"""
import glob, re, sys

PAGE, SOURCE = "docs/PROOFS.md", "conformance/inventory.txt"
bad = []

# ---- The declarations of every proof file: name -> [statement lines, comment above, whole text] ----
HEAD = re.compile(r"(?:pub )?(?:(?:abbrev|unfoldable) )?(?:pub )?(?:data )?([^\s:(){}]+)")
decls, where, brought = {}, {}, {}
for f in sorted(glob.glob("**/proofs/*.antt", recursive=True)):
    if f.split("/")[0] in ("out", "logs", "upstream", "rigs"): continue
    here, now, signature, above = decls.setdefault(f, {}), None, False, []
    text = open(f, encoding="utf-8").read()
    brought[f] = {t: m[1].split(".") for m in re.finditer(r"^(?:pub )?from (\S+) use (.*(?:\n .*)*)", text, re.M) for t in re.findall(r"[^\s,()]+", m[2])}
    for l in text.split("\n"):
        if l.startswith("--"): above.append(l); continue
        if not l.strip(): above = []; signature = False; continue
        if not l.startswith((" ", "}")):
            m = HEAD.match(l); name = m[1] if m else None
            if name in ("from", "use", "mod", "open", "unfolding"): signature = False; now = None if name != "unfolding" else now; continue
            if name not in here: here[name] = [[], above, ""]; where.setdefault(name, []).append(f); signature = True
            else: signature = False
            now, above = name, []
        if now:
            here[now][2] += l + "\n"
            if signature: here[now][0].append(l)

# ---- The controls that name a theorem ----
files = {m[1]: m[2] for m in re.finditer(r'^(?:targets=\(| +)"(\w*)\|\s+(\S+)\s+tools/', open("tools/controls.sh").read(), re.M)}
crate = lambda f: f.split("/")[0]
lines = [l.rstrip("\n") for l in open("conformance/controls.txt", newline="", encoding="utf-8") if " ||| " in l and not l.startswith("#")]
named = {}
for l in lines:
    m = re.match(r"(\w+)@([^\s:]+): (.*)", l)
    if m: named.setdefault((crate(files[m[1]]), m[2]), []).append((files[m[1]], m[3]))

def steps(f, name):
    """The declarations that the text of this one mentions: of its file, or brought in by name. Names it gives itself are not."""
    text = decls[f][name][2]
    n = r"([^\s(){}\[\],.;λ:=]+)"
    own = set(re.findall(rf"\blet {n}", text) + re.findall(rf"^ +{n} (?::|=) ", text, re.M))
    for g in re.findall(r"[({]([^(){}:=]+) : ", text) + re.findall(r"λ ([^.()]+)\.", text) + re.findall(r"\(([^():=]+)\) =", text): own |= set(re.split(r"[\s,]+", g))
    for t in dict.fromkeys(re.findall(r"[^\s(){}\[\],.;λ]+", text)):
        if t == name or t in own or t not in where: continue
        if t in decls[f]: yield f, t
        elif "proofs" in brought[f].get(t, []):
            # Rattle.CRATE.crate.proofs.FILE; without a FILE it is Lib.
            last = brought[f][t][-1]; near = [g for g in where[t] if g.endswith(f"/{'Lib' if last == 'proofs' else last}.antt")]
            near = [g for g in near if crate(g) in brought[f][t]] or near
            if len(near) == 1: yield near[0], t

def way(f, name):
    """The shortest way from a theorem to a declaration that a control names."""
    todo, seen = [[(f, name)]], {(f, name)}
    while todo:
        path = todo.pop(0); g, n = path[-1]
        if (crate(g), n) in named: return path
        for s in steps(g, n):
            if s not in seen: seen.add(s); todo.append(path + [s])

# ---- The page ----
def code(s): return "\n".join("  " + x for x in ["```text"] + s.split("\n") + ["```"])
def bug(f, c):
    old, new = (x.replace("\\n", "\n").strip("\n") for x in c.split(" ||| "))
    return f"In [{f}](../{f}), this line\n\n{code(old)}\n\n  is changed to\n\n{code(new or '(nothing)')}"

assumed, rows = [], []
for n, l in enumerate(open(SOURCE, encoding="utf-8"), 1):
    l = l.rstrip("\n")
    if not l or l.startswith("#"): continue
    key, _, rest = l.partition(" ")
    if key == "assume":
        i, _, text = rest.partition(" "); title, _, text = text.partition(" | "); assumed.append((i, title, text))
    elif key == "==": rows.append({"title": rest, "proof": [], "needs": []})
    elif key in ("claim", "not") and rows: rows[-1][key] = rest
    elif key == "needs" and rows: rows[-1]["needs"] = rest.split()
    elif key in ("theorem", "types") and rows: rows[-1]["proof"].append((key, rest, n))
    else: bad.append(f"{SOURCE}:{n}: not understood: {l[:80]}")

known = [a[0] for a in assumed]
total, direct, body = 0, 0, []
for r in rows:
    if not (r.get("claim") and r.get("not") and r["proof"]): bad.append(f"{r['title']}: needs a claim, a not and a theorem")
    for a in r["needs"]:
        if a not in known: bad.append(f"{r['title']}: no assumption {a}")
    needs = ["A1", "A2", "A3"] + r["needs"]
    body += [f"## {r['title']}", "", f"**Claimed.** {r.get('claim')}", "", f"**Not claimed.** {r.get('not')}", "",
             "**Assumes** " + ", ".join(f"[{a}](#what-is-assumed)" for a in needs) + ".", ""]
    for kind, rest, n in r["proof"]:
        at = f"{SOURCE}:{n}"
        if kind == "types":
            prefix, _, text = rest.partition(" ::: ")
            hit = [l for l in lines if l.startswith(prefix + "@types: ") and text in l]
            if len(hit) != 1: bad.append(f"{at}: {len(hit)} controls match: {rest}"); continue
            body += ["<details><summary>A deliberate bug that the type checker refuses</summary>", "", "  " + bug(files[prefix], hit[0].split(": ", 1)[1]), "", "</details>", ""]
            continue
        f, _, name = rest.partition(" ")
        if name not in decls.get(f, {}): bad.append(f"{at}: no {name} in {f}"); continue
        path = way(f, name); total += 1
        if not path: bad.append(f"{at}: no control names {name}, nor a step that its proof uses"); continue
        direct += len(path) == 1
        g, last = path[-1]; statement, above, _ = decls[f][name]
        said = " ".join(x.lstrip("- ").strip() for x in above)
        body += [f"**Theorem** `{name}` in [{f}](../{f})", "", "\n".join(["```text"] + statement + ["```"]), ""]
        if said: body += [f"Its comment in the source: {said}", ""]
        caught = "makes this very theorem fail" if len(path) == 1 else \
            f"makes `{last}` fail, a step of its proof (" + " uses ".join(f"`{x[1]}`" for x in path) + ")"
        body += [f"<details><summary>The deliberate bug that shows the checker would notice</summary>", "",
                 f"  It {caught}. " + bug(*named[(crate(g), last)][0]), "", "</details>", ""]

if bad:
    print("\n".join(bad)); print(f"inventory: {len(bad)} problem(s)"); sys.exit(1)
top = f"""# What is proved, and what it rests on

This page is generated by [tools/inventory.py](../tools/inventory.py). Edit [conformance/inventory.txt](../conformance/inventory.txt) instead. It answers four questions for each of the server's {len(rows)} major capabilities: what is claimed, which theorem establishes it, what that assumes, and which deliberate bug shows that the checker would notice a mistake.

The theorems' statements and the bugs are copied from the source. Of the {total} theorems, {direct} have a bug that makes that very theorem fail. For the other {total - direct}, the bug makes a step of the proof fail, and the page names the steps between them. [Every bug is tried](ci.md) before a release.

The claims in plain words and the lists of assumptions are written by people: the checker has no command that lists what a theorem depends on. Where the words and a statement differ, the statement counts. Many theorems are about the definitions in the specs/ folders. What ties the program to those definitions is the contract of each function: a build that does not meet one fails, and most of the [deliberate bugs](../conformance/controls.txt) aim at exactly that. [The requirements matrix](../conformance/requirements.md) goes through the standards line by line.

| Capability | Theorems | Assumes |
| --- | --- | --- |
"""
for r in rows:
    anchor = re.sub(r"[^\w\- ]", "", r["title"].lower()).replace(" ", "-")
    names = ", ".join(f"`{x[1].split(' ')[1]}`" for x in r["proof"] if x[0] == "theorem") or "the type checker"
    top += f"| [{r['title']}](#{anchor}) | {names} | {' '.join(['A1', 'A2', 'A3'] + r['needs'])} |\n"
top += "\n## What is assumed\n\n| | | |\n| --- | --- | --- |\n" + "".join(f"| {i} | **{t}** | {x} |\n" for i, t, x in assumed)
top += "\nRattle's own list is its [threat model](https://github.com/anthropics/rattle/blob/main/rattle/docs/THREAT_MODEL.md).\n\n"
page = top + "\n".join(body).rstrip("\n") + "\n"
if "--check" in sys.argv[1:]:
    try: same = open(PAGE, encoding="utf-8").read() == page
    except OSError: same = False
    if not same: print(f"{PAGE} is out of date: run python3 tools/inventory.py"); sys.exit(1)
else: open(PAGE, "w", encoding="utf-8").write(page)
print(f"inventory: {len(rows)} capabilities, {total} theorems, {direct} named by a control themselves")
