#!/usr/bin/env python3
"""Differential check of two front servers on the PHP rig.

    ./compare.py [options] FRONT_A FRONT_B

FRONT is nginx-a, nginx-b, nginx-broken, slot, slot6, or HOST:PORT, optionally followed by @h1 or @h2
to fix its protocol. Each front gets the same requests (cases.py) on a freshly reset rig, then
the replies are normalised (what legitimately differs between two runs) and compared: status,
headers, body. With --proto both, each front runs over HTTP/1.1 and HTTP/2: A against B on
each protocol, and each front's HTTP/1.1 against its own HTTP/2. With --gzip every request accepts
gzip as a browser does, and a compressed reply is unpacked by zlib before it is compared.
Writes out/compare-<time>-<A>-vs-<B>/{summary.txt,diff.txt,<run>/}; exit 0 when nothing differs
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
import urllib.parse
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
VENV_PY = os.path.join(HERE, ".venv", "bin", "python3")
# HTTP/2 needs the pinned h2 package from .venv (./rig.sh up makes it): rerun under it.
if os.path.exists(VENV_PY) and os.path.realpath(sys.prefix) != os.path.realpath(os.path.join(HERE, ".venv")):
    os.execv(VENV_PY, [VENV_PY, os.path.abspath(__file__)] + sys.argv[1:])

import known  # noqa: E402
import riglib  # noqa: E402
from cases import CASE_SETS  # noqa: E402

# Hop-by-hop and framing fields, and fields a front writes about itself. HSTS is not compared
# value by value: tlsweb always sends it and nginx here never does; the summary counts it per run.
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
# WordPress derives Max-Age from an expiry time, so it is off by one when a second ticks between: minutes.
SCHEMA_HITS = re.compile(r"(\"userInteractionCount\":)\d+")
MAX_AGE = re.compile(r"(?i)\bMax-Age=(\d{3,})")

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
    """One front's replay over one protocol: its address, cookie jars, learned variables and replies."""

    def __init__(self, label, addr, env, proto="h1", host=None, gzip=False):
        self.label, self.addr, self.env, self.proto, self.host, self.gzip = label, addr, env, proto, host, gzip
        self.packed = [0, 0, 0]  # compressed replies, their bytes, the bytes they hold
        self.vars = {}
        self.jars = {site: {} for site in riglib.SITES}
        self.results = []  # (case, response or None, error or None, request line)


def unpack(run, method, r):
    """The content of a compressed reply in place of its bytes, or what is wrong with it."""
    coding = r.header("Content-Encoding")
    if coding is None:
        return None
    if coding != "gzip" or not run.gzip:
        return f"Content-Encoding {coding!r} was not asked for"
    if method == "HEAD" or r.status == 304:
        return "a reply without a body has one" if r.body else None
    d = zlib.decompressobj(wbits=31)
    try:
        data = d.decompress(r.body)
    except zlib.error as e:
        return f"gzip: {e}"
    if not d.eof or d.unused_data:
        return "gzip: cut short, or followed by other bytes"
    run.packed = [run.packed[0] + 1, run.packed[1] + len(r.body), run.packed[2] + len(data)]
    r.body = data
    return None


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
        if run.gzip:
            headers.append(("Accept-Encoding", "gzip, deflate, br, zstd"))
        method = case.get("method", "GET")
        line = f"{method} {path}"
        try:
            r = riglib.request(run.addr, riglib.SITES[site], method, path, headers, body,
                               proto=run.proto, host=run.host)
        except (OSError, ImportError) as e:
            run.results.append((case, None, f"connection: {e}", line))
            continue
        wrong = unpack(run, method, r)
        if wrong:
            run.results.append((case, None, wrong, line))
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
    # Joomla's schema.org block shows a hit count that is 1 or 2 on the same request from the same
    # snapshot, whatever the front or protocol (seen 2026-12-21); visible hit counts stay compared.
    text = SCHEMA_HITS.sub(r"\1<hits>", text)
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
            # A 204 has no content, so no type to compare: nginx sends one over HTTP/1.1, not over HTTP/2.
            if k == "content-type" and r.status == 204:
                continue
            if k == "etag":
                v = "<weak etag present>" if v.startswith("W/") else "<etag present>"
            elif k == "location":
                # Relative or absolute, the same target (RFC 9110 10.2.2): tlsweb writes "/wp-admin/".
                v = normalise_text(urllib.parse.urljoin(f"https://{riglib.SITES[case['site']]}{line.split(' ', 1)[1]}", v),
                                   tokens, now)
            else:
                v = normalise_text(v, tokens, now)
                if k == "set-cookie":
                    v = MAX_AGE.sub(lambda m: f"Max-Age={round(int(m.group(1)) / 60) * 60}", v)
            hdrs.setdefault(k, []).append(v)
        # A list, in any order (RFC 9110 5.3): nginx puts its Vary before PHP's, tlsweb after it.
        hdrs.get("vary", []).sort()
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


def expectation(case, n, tlsweb, gzip):
    if n.get("error"):
        return n["error"]
    want = case.get("expect_gzip", case.get("expect")) if gzip else case.get("expect")
    # Where a rule of known.py gives the two servers different statuses, each must give its own.
    rule = known.known_status(case["name"], tlsweb, gzip)
    want = want if rule is None else rule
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
    subprocess.run([os.path.join(HERE, "rig.sh"), "reset"], check=True)


def parse_front(spec, proto):
    """FRONT[@h1|@h2] into (name, protocols)."""
    name, _, p = spec.partition("@")
    if p and p not in ("h1", "h2"):
        raise SystemExit(f"bad protocol in {spec!r}: use @h1 or @h2")
    riglib.front_addr(name)
    return name, ([p] if p else (["h1", "h2"] if proto == "both" else [proto]))


def compare(cases, a, b, max_lines):
    """(summary lines, diff text, number of failures, expectation failures) for runs a, b.

    Between tlsweb and another front, what known.py allows is counted apart and is not a failure."""
    la, lb = a["label"], b["label"]
    diffs, expects, summary, detail, tally = 0, 0, [], [], {}
    mixed, used, allowed = a["tlsweb"] != b["tlsweb"], {}, 0
    for c in cases:
        x, y = a["norm"][c["name"]], b["norm"][c["name"]]
        what = []
        if x.get("error") or y.get("error"):
            if x.get("error") != y.get("error"):
                what.append("error")
        else:
            found = [w for w in ("status", "body") if x[w] != y[w]]
            found += sorted(k for k in set(x["headers"]) | set(y["headers"]) if x["headers"].get(k) != y["headers"].get(k))
            if mixed and found:
                left = known.explain(c["name"], found, *((y, x) if a["tlsweb"] else (x, y)), used, a["gzip"])
                allowed += not left
                found = left
            if "status" in found:
                what.append(f"status {x['status']} vs {y['status']}")
            hk = [k for k in found if k not in ("status", "body")]
            if hk:
                what.append("headers " + ", ".join(hk))
                for k in hk:
                    tally[k] = tally.get(k, 0) + 1
            if "body" in found:
                what.append("body")
        for label, n, t in ((la, x, a["tlsweb"]), (lb, y, b["tlsweb"])):
            e = expectation(c, n, t, a["gzip"])
            if e:
                expects += 1
                summary.append(f"EXPECT {c['name']} on {label}: {e}  ({n['line']})")
        if what:
            diffs += 1
            summary.append(f"DIFF   {c['name']}: {'; '.join(what)}  ({x['line']})")
            ud = list(difflib.unified_diff(render(x), render(y), la, lb, n=2, lineterm=""))
            if len(ud) > max_lines:
                ud = ud[:max_lines] + [f"... {len(ud) - max_lines} more lines (see the run dumps)"]
            detail.append(f"=== {la} vs {lb}: {c['name']}  {x['line']}\n" + "\n".join(ud) + "\n")
    if mixed:
        summary += [f"KNOWN  {rid}: {len(used[rid])} cases ({why})" for rid, why in {r[0]: r[3] for r in known.rules(a["gzip"])}.items() if rid in used]
        for rid in known.unused(used, [c["name"] for c in cases], a["gzip"]):
            diffs += 1
            summary.append(f"STALE  {rid}: a rule of known.py that no case needed")
    head = f"{la} vs {lb}: {len(cases)} requests, {diffs} differ, {expects} expectation failures"
    if mixed:
        head += f", {allowed} with only known differences"
    if tally:
        summary.insert(0, "FIELDS " + ", ".join(f"{k} {n}" for k, n in sorted(tally.items(), key=lambda t: (-t[1], t[0]))))
    return [head] + [f"  {s}" for s in info_lines(a, b)] + summary, "\n".join(detail), diffs, expects


def info_lines(a, b):
    """What is known to differ and is reported, not compared: HSTS and the ETag format."""
    out = []
    parts = []
    for r in (a, b):
        n, total = r["hsts"], r["replies"]
        parts.append(f"{r['label']} {'present' if n == total and total else 'absent' if n == 0 else 'on some'} "
                     f"({n}/{total})")
    out.append("INFO   strict-transport-security: " + ", ".join(parts))
    if a["gzip"]:
        out.append("INFO   compressed: " + ", ".join(
            f"{r['label']} {r['packed'][0]} replies, {r['packed'][2]} bytes sent as {r['packed'][1]}" for r in (a, b)))
    out.append("INFO   etag format: " + ", ".join(f"{r['label']} {r['etag'] or 'none'}" for r in (a, b)))
    return out


def is_tlsweb(replies):
    """Whether tlsweb answered, whatever the front is called: it alone sends HSTS on every reply here."""
    return bool(replies) and all(r.header("Strict-Transport-Security") for r in replies)


def etag_shape(v):
    """An ETag's format: "6745a1b2-1f0e" becomes "<8 hex>-<4 hex>"."""
    return re.sub(r"[0-9a-fA-F]+", lambda m: f"<{len(m.group(0))} hex>", v)


def until_quiet(now):
    """Seconds to wait, so that no nonce of WordPress (it lasts for 12 hours of UTC) changes between two replies: a run takes 2 minutes."""
    left = 43200 - int(now) % 43200
    return left + 2 if left < 300 else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("front_a")
    ap.add_argument("front_b")
    ap.add_argument("--proto", choices=("h1", "h2", "both"), default="h1",
                    help="HTTP/1.1, HTTP/2, or both (A vs B on each, and each front h1 vs h2)")
    ap.add_argument("--set", choices=sorted(CASE_SETS), default="all",
                    help="the request list: all, or static (files a front serves without PHP)")
    ap.add_argument("--only", help="fnmatch pattern on case names, e.g. 'wp/*' or '*static*'")
    ap.add_argument("--host-as", action="append", default=[], metavar="FRONT=NAME",
                    help="send NAME as Host and :authority to FRONT (SNI stays the site's)")
    ap.add_argument("--gzip", action="store_true", help="accept gzip, and compare the unpacked content")
    ap.add_argument("--no-reset", action="store_true", help="do not reset the rig before each run")
    ap.add_argument("--out", help="report folder (default out/compare-<time>-A-vs-B)")
    ap.add_argument("--max-diff-lines", type=int, default=120)
    args = ap.parse_args()

    env = riglib.load_env()
    cases = [c for c in CASE_SETS[args.set] if not args.only or fnmatch.fnmatch(c["name"], args.only)]
    names = [c["name"] for c in cases]
    assert len(names) == len(set(names)), "duplicate case names"
    hosts = dict(h.split("=", 1) for h in args.host_as)

    fronts = [parse_front(args.front_a, args.proto), parse_front(args.front_b, args.proto)]
    known.IPV6 = "slot6" in (fronts[0][0], fronts[1][0])
    # The runs, each a (front, protocol) once, and the pairs to compare.
    runs, pairs = [], []

    def run_of(i, p):
        if (i, p) not in runs:
            runs.append((i, p))
        return runs.index((i, p))
    for p in [p for p in ("h1", "h2") if p in fronts[0][1] and p in fronts[1][1]]:
        pairs.append((run_of(0, p), run_of(1, p)))
    if not pairs:  # explicit and different protocols: nginx-a@h1 nginx-a@h2
        pairs.append((run_of(0, fronts[0][1][0]), run_of(1, fronts[1][1][0])))
    for i in (0, 1):
        if len(fronts[i][1]) == 2 and (i == 0 or fronts[1] != fronts[0]):
            pairs.append((run_of(i, "h1"), run_of(i, "h2")))

    labels = []
    for i, p in runs:
        lab = f"{fronts[i][0]}@{p}"
        labels.append(lab + "#2" if lab in labels else lab)
    safe = [re.sub(r"[^\w.@#-]", "_", x) for x in labels]
    wait = until_quiet(time.time())
    if wait:
        print(f"waiting {wait} s: WordPress changes its nonces at noon and midnight UTC", file=sys.stderr, flush=True)
        time.sleep(wait)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    tag = "-vs-".join(re.sub(r"[^\w.@-]", "_", f) for f in (args.front_a, args.front_b))
    tag += ("" if args.proto == "h1" else f"-{args.proto}") + ("" if args.set == "all" else f"-{args.set}") + ("-gzip" if args.gzip else "")
    outdir = args.out or os.path.join(HERE, "out", f"compare-{stamp}-{tag}")
    os.makedirs(outdir, exist_ok=True)

    now = dt.datetime.now(dt.timezone.utc)
    done = []
    for (i, p), label, sub in zip(runs, labels, safe):
        name = fronts[i][0]
        if not args.no_reset:
            reset_rig()
        run = Run(label, riglib.front_addr(name), env, p, hosts.get(name), args.gzip)
        print(f"{label}: {len(cases)} requests")
        run_cases(run, cases)
        replies = [r for _, r, _, _ in run.results if r is not None]
        # The ETag format from the first static file, else the first reply that has one.
        etags = [r.header("ETag") for c, r, _, _ in run.results if r is not None and r.header("ETag")
                 and c["name"].endswith("/static-get")]
        etags += [r.header("ETag") for r in replies if r.header("ETag")]
        done.append(dict(label=label, gzip=args.gzip, packed=run.packed, norm=normalise(run, now), replies=len(replies),
                         tlsweb=is_tlsweb(replies), hsts=sum(1 for r in replies if r.header("Strict-Transport-Security")),
                         etag=etag_shape(etags[0]) if etags else None))
        os.makedirs(os.path.join(outdir, sub), exist_ok=True)
        for i, c in enumerate(cases):
            fn = f"{i:03d}-{c['name'].replace('/', '_')}.txt"
            n = done[-1]["norm"][c["name"]]
            with open(os.path.join(outdir, sub, fn), "w") as f:
                f.write(n["line"] + "\n" + "\n".join(render(n)) + "\n")

    lines, details, bad = [], [], False
    for x, y in pairs:
        s, d, diffs, expects = compare(cases, done[x], done[y], args.max_diff_lines)
        lines += s + [""]
        if d:
            details.append(d)
        bad = bad or diffs or expects
    head = [f"report: {outdir}", ""]
    with open(os.path.join(outdir, "summary.txt"), "w") as f:
        f.write("\n".join(head + lines))
    with open(os.path.join(outdir, "diff.txt"), "w") as f:
        f.write("\n".join(details) if details else "no differences\n")
    shown = head + lines
    print("\n".join(shown[:80]))
    if len(shown) > 80:
        print(f"... {len(shown) - 80} more lines in summary.txt")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
