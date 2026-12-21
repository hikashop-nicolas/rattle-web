#!/usr/bin/env python3
"""Differential check of two front servers on the PHP rig.

    ./compare.py [options] FRONT_A FRONT_B

FRONT is nginx-a, nginx-b, nginx-broken, slot, or HOST:PORT. Each front gets the same
requests (cases.py) on a freshly reset rig, then the replies are normalised (what
legitimately differs between two runs) and compared: status, headers, body.
Writes out/compare-<time>-<A>-vs-<B>/{summary.txt,diff.txt,A/,B/}; exit 0 when nothing differs
and every expectation holds, 1 otherwise.
"""
import argparse
import datetime as dt
import difflib
import email.utils
import fnmatch
import hashlib
import os
import re
import subprocess
import sys
import time

import riglib
from cases import CASES

# Hop-by-hop and framing fields, and fields a front writes about itself.
IGNORED_HEADERS = {"date", "server", "connection", "keep-alive", "transfer-encoding", "content-length",
                   "strict-transport-security", "alt-svc"}
TEXT_TYPES = ("text/", "application/json", "application/vnd.api+json", "application/xml", "application/rss+xml",
              "application/atom+xml", "application/javascript", "application/rsd+xml", "image/svg+xml")
WINDOW = dt.timedelta(days=400)

# Values that are random per run. Group 1 is learned, then replaced everywhere in that run.
TOKEN_PATTERNS = [
    ("wpnonce", re.compile(r"(?:_wpnonce|_ajax_nonce|nonce|Nonce)(?:\"|&quot;|')?\s*(?::|=|=>)\s*(?:\"|&quot;|')?"
                           r"([0-9a-f]{10})\b")),
    ("wpnonce", re.compile(r"name=\"[\w-]*nonce[\w-]*\"\s+value=\"([0-9a-f]{10})\"")),
    ("wpnonce", re.compile(r"createNonceMiddleware\(\s*\"([0-9a-f]{10})\"")),
    ("wpnonce", re.compile(r"_wpnonce(?:=|%3D)([0-9a-f]{10})")),
    ("wpnonce", re.compile(r"type=[\"']hidden[\"'][^>]*?value=[\"']([0-9a-f]{10})[\"']")),
    ("jtoken", re.compile(r"name=\"([0-9a-f]{32})\" value=\"1\"")),
    ("jtoken", re.compile(r"\"csrf\.token\":\"([0-9a-f]{32})\"")),
    ("modhash", re.compile(r"moderation-hash=([0-9a-f]{6,})")),
    ("webauthn", re.compile(r"plg_system_webauthn-([A-Za-z0-9_-]{16,24})(?=[\"'])")),
]
# Objects of nonces: "nonce":{"sendToEditor":"d36bfcb0a8",...}
NONCE_OBJECT = re.compile(r"[Nn]onces?\"\s*:\s*\{([^{}]*)\}")
TEN_HEX = re.compile(r"\"([0-9a-f]{10})\"")
NUMERIC_REF = re.compile(r"&#(?:(\d{1,7})|[xX]([0-9a-fA-F]{1,6}));")
COOKIE_VALUE = re.compile(r"^\s*([^=;\s]+)=([^;]*)")

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
SHORT = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"
DATE_PATTERNS = [
    # RFC 1123 and the cookie variant: Mon, 21 Dec 2026 12:52:56 GMT / Mon, 21-Dec-2026 12:52:56 GMT
    (re.compile(rf"\b\w{{3}}, \d{{2}}[ -](?:{SHORT})[ -]\d{{4}} \d{{2}}:\d{{2}}:\d{{2}}(?: GMT| [+-]\d{{4}})?"),
     lambda s: email.utils.parsedate_to_datetime(s[:4] + s[4:].replace("-", " "))),
    # ISO 8601, with or without zone: 2026-12-21T12:52:56+00:00, 2026-12-21 12:52:56
    (re.compile(r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?"),
     lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))),
    # WordPress: December 21, 2026 (at 12:52 pm)
    (re.compile(rf"\b(?:{MONTHS}) \d{{1,2}}, \d{{4}}(?: at \d{{1,2}}:\d{{2}}\s?[ap]m)?"),
     lambda s: dt.datetime.strptime(s.split(" at ")[0], "%B %d, %Y")),
    # Joomla: 21 December 2026 (12:52)
    (re.compile(rf"\b\d{{1,2}} (?:{MONTHS}) \d{{4}}(?: \d{{1,2}}:\d{{2}})?"),
     lambda s: dt.datetime.strptime(" ".join(s.split()[:3]), "%d %B %Y")),
    # Day, month and year with slashes: 2026/12/21
    (re.compile(r"\b\d{4}/\d{2}/\d{2}\b(?: at \d{1,2}:\d{2}\s?[ap]m)?"),
     lambda s: dt.datetime.strptime(s[:10], "%Y/%m/%d")),
    # Unix seconds
    (re.compile(r"\b1[5-9]\d{8}\b"), lambda s: dt.datetime.fromtimestamp(int(s), dt.timezone.utc)),
]
REL_TIME = re.compile(r"\b(?:Today|Yesterday), \d{1,2}:\d{2}\s?[ap]m|\b\d+ (?:secs?|mins?|seconds?|minutes?|hours?)"
                      r" ago\b", re.I)


class Run:
    """One front's replay: its address, cookie jars, learned variables and replies."""

    def __init__(self, label, addr, env):
        self.label, self.addr, self.env = label, addr, env
        self.vars = {}
        self.jars = {site: {} for site in riglib.SITES}
        self.results = []  # (case, response or None, error or None, request line)


def run_cases(run, cases):
    for case in cases:
        site = case["site"]
        try:
            path = case["path"](run) if callable(case["path"]) else case["path"].format(**run.vars)
            headers = [(k, v.format(**run.vars)) for k, v in case.get("headers", [])]
            body = case.get("body")
            if callable(body):
                body = body(run)
        except (KeyError, StopIteration) as e:
            run.results.append((case, None, f"needs variable {e} from an earlier reply", case["path"]))
            continue
        auth = case.get("auth")
        if auth == "wp-app":
            headers.append(("Authorization", riglib.basic("admin", run.env["WP_APP_PASSWORD"])))
        elif auth == "joomla":
            headers.append(("Authorization", riglib.basic("admin", run.env["JOOMLA_ADMIN_PASSWORD"])))
        use_jar = case.get("cookies", True)
        jar = run.jars[site]
        if use_jar:
            if site == "wp" and "wordpress_test_cookie" not in jar:
                jar["wordpress_test_cookie"] = "WP%20Cookie%20check"
            if jar:
                headers.append(("Cookie", "; ".join(f"{k}={v}" for k, v in jar.items())))
        method = case.get("method", "GET")
        line = f"{method} {path}"
        try:
            r = riglib.request(run.addr, riglib.SITES[site], method, path, headers, body)
        except OSError as e:
            run.results.append((case, None, f"connection: {e}", line))
            continue
        if use_jar:
            for sc in r.all("Set-Cookie"):
                m = COOKIE_VALUE.match(sc)
                if not m:
                    continue
                name, value = m.groups()
                if value in ("", "deleted") or cookie_expired(sc):
                    jar.pop(name, None)
                else:
                    jar[name] = value
        if "save" in case:
            case["save"](run, r)
        run.results.append((case, r, None, line))


def cookie_expired(set_cookie):
    if re.search(r";\s*max-age=(?:0|-\d+)\b", set_cookie, re.I):
        return True
    m = re.search(r";\s*expires=([^;]+)", set_cookie, re.I)
    if not m:
        return False
    v = m.group(1).strip()
    try:
        when = email.utils.parsedate_to_datetime(v[:4] + v[4:].replace("-", " "))
    except (TypeError, ValueError):
        return False
    return when < dt.datetime.now(dt.timezone.utc)


def is_text(ctype):
    return any(ctype.lower().startswith(t) for t in TEXT_TYPES)


def learn_tokens(run):
    """Random values of this run, in order of first appearance, each with a placeholder."""
    tokens = {}
    counts = {}

    def add(kind, value):
        if value and value not in tokens:
            counts[kind] = counts.get(kind, 0) + 1
            tokens[value] = f"<{kind}{counts[kind]}>"
    for _, r, _, _ in run.results:
        if r is None:
            continue
        for sc in r.all("Set-Cookie"):
            m = COOKIE_VALUE.match(sc)
            if m and len(m.group(2)) >= 12:
                add("cookie", m.group(2))
        texts = [v for _, v in r.headers]
        if is_text(r.header("Content-Type") or ""):
            texts.append(r.text())
        for t in texts:
            for kind, pat in TOKEN_PATTERNS:
                for m in pat.finditer(t):
                    add(kind, m.group(1))
            for m in NONCE_OBJECT.finditer(t):
                for h in TEN_HEX.findall(m.group(1)):
                    add("wpnonce", h)
    return tokens


def decode_numeric_refs(text):
    """WordPress writes e-mail addresses with random character references (antispambot)."""
    def repl(m):
        try:
            return chr(int(m.group(1)) if m.group(1) else int(m.group(2), 16))
        except (ValueError, OverflowError):
            return m.group(0)
    return NUMERIC_REF.sub(repl, text)


def normalise_text(text, tokens, now):
    if tokens:
        pat = re.compile("|".join(re.escape(t) for t in sorted(tokens, key=len, reverse=True)))
        text = pat.sub(lambda m: tokens[m.group(0)], text)
    for pat, parse in DATE_PATTERNS:
        def repl(m):
            try:
                d = parse(m.group(0))
            except (ValueError, TypeError, IndexError):
                return m.group(0)
            if d.tzinfo is None:
                d = d.replace(tzinfo=dt.timezone.utc)
            return "<NOW>" if abs(d - now) <= WINDOW else m.group(0)
        text = pat.sub(repl, text)
    # WordPress writes "1 min ago" or the date, depending on the second: both are <NOW>.
    return REL_TIME.sub("<NOW>", text)


def normalise(run, now):
    """Per case: (status, {header: [values]}, body text or digest, error)."""
    tokens = learn_tokens(run)
    # The rig's own test passwords never reach a report (WordPress shows post passwords to admins).
    for k, v in run.env.items():
        if len(v) >= 8:
            tokens[v] = f"<secret:{k}>"
    out = {}
    for case, r, err, line in run.results:
        if r is None:
            out[case["name"]] = dict(line=line, error=err)
            continue
        hdrs = {}
        for k, v in r.headers:
            k = k.lower()
            if k in IGNORED_HEADERS:
                continue
            if k == "etag":
                v = "<etag present>"
            else:
                v = normalise_text(v, tokens, now)
            hdrs.setdefault(k, []).append(v)
        ctype = r.header("Content-Type") or ""
        if case.get("body_cmp") == "ignore":
            body = "<body written by the front server: not compared>"
        elif not r.body:
            body = ""
        elif is_text(ctype):
            body = normalise_text(decode_numeric_refs(r.text()), tokens, now)
        else:
            body = f"<{len(r.body)} bytes, sha256 {hashlib.sha256(r.body).hexdigest()}>"
        out[case["name"]] = dict(line=line, status=r.status, headers=hdrs, body=body, error=None)
    return out


def expectation(case, n):
    if n.get("error"):
        return n["error"]
    want = case.get("expect")
    if want is None or n["status"] in (want if isinstance(want, tuple) else (want,)):
        return None
    return f"status {n['status']}, expected {want}"


def render(n):
    if n.get("error"):
        return [f"ERROR {n['error']}"]
    lines = [f"status {n['status']}"]
    for k in sorted(n["headers"]):
        lines += [f"{k}: {v}" for v in n["headers"][k]]
    return lines + [""] + n["body"].splitlines()


def reset_rig():
    subprocess.run([os.path.join(riglib.HERE, "rig.sh"), "reset"], check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("front_a")
    ap.add_argument("front_b")
    ap.add_argument("--only", help="fnmatch pattern on case names, e.g. 'wp/*' or '*static*'")
    ap.add_argument("--no-reset", action="store_true", help="do not reset the rig before each front")
    ap.add_argument("--out", help="report folder (default out/compare-<time>-A-vs-B)")
    ap.add_argument("--max-diff-lines", type=int, default=120)
    args = ap.parse_args()

    env = riglib.load_env()
    cases = [c for c in CASES if not args.only or fnmatch.fnmatch(c["name"], args.only)]
    names = [c["name"] for c in cases]
    assert len(names) == len(set(names)), "duplicate case names"

    labels = [args.front_a, args.front_b]
    if labels[0] == labels[1]:
        labels = [labels[0] + "#1", labels[1] + "#2"]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    safe = [re.sub(r"[^\w.-]", "_", x) for x in labels]
    outdir = args.out or os.path.join(riglib.HERE, "out", f"compare-{stamp}-{safe[0]}-vs-{safe[1]}")
    os.makedirs(outdir, exist_ok=True)

    now = dt.datetime.now(dt.timezone.utc)
    norm = []
    for label, spec, sub in zip(labels, (args.front_a, args.front_b), safe):
        if not args.no_reset:
            reset_rig()
        run = Run(label, riglib.front_addr(spec), env)
        print(f"{label}: {len(cases)} requests")
        run_cases(run, cases)
        n = normalise(run, now)
        norm.append(n)
        os.makedirs(os.path.join(outdir, sub), exist_ok=True)
        for i, c in enumerate(cases):
            fn = f"{i:03d}-{c['name'].replace('/', '_')}.txt"
            with open(os.path.join(outdir, sub, fn), "w") as f:
                f.write(n[c["name"]]["line"] + "\n" + "\n".join(render(n[c["name"]])) + "\n")

    diffs, expects, summary, detail = 0, 0, [], []
    for c in cases:
        a, b = norm[0][c["name"]], norm[1][c["name"]]
        what = []
        if a.get("error") or b.get("error"):
            if a.get("error") != b.get("error"):
                what.append("error")
        else:
            if a["status"] != b["status"]:
                what.append(f"status {a['status']} vs {b['status']}")
            hk = sorted(k for k in set(a["headers"]) | set(b["headers"]) if a["headers"].get(k) != b["headers"].get(k))
            if hk:
                what.append("headers " + ", ".join(hk))
            if a["body"] != b["body"]:
                what.append("body")
        for label, n in zip(labels, (a, b)):
            e = expectation(c, n)
            if e:
                expects += 1
                summary.append(f"EXPECT {c['name']} on {label}: {e}  ({n['line']})")
        if what:
            diffs += 1
            summary.append(f"DIFF   {c['name']}: {'; '.join(what)}  ({a['line']})")
            ud = list(difflib.unified_diff(render(a), render(b), labels[0], labels[1], n=2, lineterm=""))
            if len(ud) > args.max_diff_lines:
                ud = ud[:args.max_diff_lines] + [f"... {len(ud) - args.max_diff_lines} more lines (see the A/ and B/ dumps)"]
            detail.append(f"=== {c['name']}  {a['line']}\n" + "\n".join(ud) + "\n")

    head = [f"{labels[0]} vs {labels[1]}: {len(cases)} requests, {diffs} differ, {expects} expectation failures",
            f"report: {outdir}"]
    with open(os.path.join(outdir, "summary.txt"), "w") as f:
        f.write("\n".join(head + summary) + "\n")
    with open(os.path.join(outdir, "diff.txt"), "w") as f:
        f.write("\n".join(detail) if detail else "no differences\n")
    print("\n".join(head + summary[:60]))
    if len(summary) > 60:
        print(f"... {len(summary) - 60} more lines in summary.txt")
    return 0 if diffs == 0 and expects == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
