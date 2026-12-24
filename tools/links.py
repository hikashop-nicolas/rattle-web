"""Every relative link of the tracked Markdown and site pages must lead to a file or folder of the repository, also those
to this repository on GitHub. Usage: python3 tools/links.py   (from the repository's root)"""
import os, re, subprocess, sys

files = subprocess.run(["git", "ls-files", "-z", "*.md", "*.html"], capture_output=True, text=True, check=True).stdout.split("\0")
bad = n = 0
for f in filter(None, files):
    if not os.path.exists(f): continue
    text = re.sub(r"^ *```.*?^ *```", lambda m: "\n" * m[0].count("\n"), open(f, encoding="utf-8").read(), flags=re.S | re.M)
    for i, line in enumerate(text.split("\n"), 1):
        links = re.findall(r"\]\(([^()\s]+)\)", re.sub(r"`[^`]*`", "", line)) + re.findall(r'(?:href|src)="([^"]+)"', line)
        for l in links:
            own = re.match(r"https://github\.com/hikashop-nicolas/rattle-web/(?:blob|tree)/main/([^#]*)", l)
            if not own and re.match(r"[a-z]+:|#|/|\{", l): continue
            n += 1; to = own[1] if own else os.path.join(os.path.dirname(f), l.split("#")[0])
            if not os.path.exists(to): bad += 1; print(f"{f}:{i}: no {l}")
print(f"links: {n} checked, {bad} broken")
sys.exit(bad > 0)
