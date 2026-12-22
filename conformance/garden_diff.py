#!/usr/bin/env python3
"""HTTP Garden differential run of a fixed corpus: tlsweb's HTTP/1.1 parser (the garden/ echo) against
Garden's reference servers. Reports every discrepancy and checks it against the triage table.

Garden is GPL-3 and is not vendored: pass its checkout, whose tools/ this imports at run time. The
reference servers must be running there (docker compose up), and the echo server at ADDRESS:8080.

usage: garden_diff.py GARDEN_DIR ADDRESS OUTDIR [--refs a,b] [--timeout S] [--corpus F] [--known F]

Writes OUTDIR/readings.jsonl (every case, every server), OUTDIR/discrepancies.tsv and
OUTDIR/report.md. Exits 1 when a discrepancy is not in the known table (docs/garden.md says how to
triage one), 2 when a server never answered anything.
"""

import argparse
import base64
import codecs
import json
import re
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_garden(path: Path):
    sys.path.insert(0, str(path / "tools"))
    global targets, fanout, diff, http1
    import targets, fanout, diff, http1  # noqa: E402


INTERIM = re.compile(rb"\AHTTP/1\.[01] 1(?!01)\d\d[^\r\n]*\r\n(?:[^\r\n]+\r\n)*\r\n")
interim: dict[str, bool] = {}
interim_lock = threading.Lock()


def strip_interim():
    """Garden's response parser reads a 1xx response without Content-Length to the end of the stream,
    which swallows the final response behind a 100 (Continue). Interim responses (RFC 9110 15.2) at the
    start of a server's answer are cut off before parsing and noted in `interim`."""
    base = targets.Origin.unparsed_roundtrip

    def roundtrip(self, data):
        raw = b"".join(base(self, data))
        cut = False
        while (m := INTERIM.match(raw)) is not None:
            raw, cut = raw[m.end():], True
        with interim_lock:
            interim[self.name] = cut
        return [raw] if raw else []

    targets.Origin.unparsed_roundtrip = roundtrip


def echo_origin(address: str, timeout: float):
    """The garden/ echo as a Garden origin. It keeps connections open as tlsweb does."""
    return targets.Origin(
        name="rattle", container=None, address=address, port=8080, requires_tls=False, timeout=timeout,
        allows_http_0_9=False, allows_http_2=False, added_headers=[], requires_length_in_post=False,
        allows_missing_host_header=False, header_name_translation={}, doesnt_support_version=False,
        method_character_blacklist=b"", method_whitelist=None, removed_headers=[], trashed_headers=[],
        doesnt_support_persistence=False, requires_specific_host_header=False,
        joins_duplicate_headers=False, duplicate_header_joiner=b"",
    )


def corpus(path: Path) -> list[tuple[str, bytes]]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        name, flags, payload = line.split("\t", 2)
        raw = codecs.escape_decode(payload.encode("latin1"))[0]
        out.append((name, raw))
        if "sink" in flags.split(","):
            assert raw.startswith(b"POST / "), name
            out.append((name + "@sink", b"POST /.rattle/sink " + raw[len(b"POST / "):]))
    names = [n for n, _ in out]
    assert len(names) == len(set(names)), "duplicate case names"
    return out


def known(path: Path) -> dict[tuple[str, str, str, str], str]:
    """(case, ref, ours, theirs) -> triage id."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        case, ref, ours, theirs, gid = line.split("\t")[:5]
        out[(case, ref, ours, theirs)] = gid
    return out


def sig(rs) -> str:
    """A short signature of one server's readings: status codes, req:<body length> for an echo, + between."""
    parts = []
    for r in rs:
        if isinstance(r, http1.HTTPResponse):
            parts.append(r.code.decode("latin1"))
        else:
            parts.append(f"req:{len(r.body)}")
    return "+".join(parts) or "none"


def show(r) -> dict:
    b = lambda x: base64.b64encode(x).decode()
    if isinstance(r, http1.HTTPResponse):
        return {"response": r.code.decode("latin1")}
    return {"method": b(r.method), "uri": b(r.uri), "version": b(r.version),
            "headers": [[b(k), b(v)] for k, v in r.headers], "body": b(r.body)}


def detail(r1, r2, s1, s2) -> str:
    """For two echoes that differ: which parts differ (after Garden's normalisation)."""
    a, b = diff.normalize_request(r1, s1, s2), diff.normalize_request(r2, s2, s1)
    what = [k for k in ("method", "uri", "version", "headers", "body") if getattr(a, k) != getattr(b, k)]
    return ",".join(what)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("garden", type=Path)
    ap.add_argument("address")
    ap.add_argument("outdir", type=Path)
    ap.add_argument("--refs", default="nginx,apache_httpd")
    ap.add_argument("--timeout", type=float, default=0.5)
    ap.add_argument("--corpus", type=Path, default=HERE / "garden-corpus.tsv")
    ap.add_argument("--known", type=Path, default=HERE / "garden-known.tsv")
    a = ap.parse_args()
    load_garden(a.garden)
    strip_interim()
    refs = []
    for n in a.refs.split(","):
        if n not in targets.ORIGIN_DICT:
            print(f"reference {n} is not running", file=sys.stderr)
            return 2
        r = targets.ORIGIN_DICT[n]
        r.timeout = max(r.timeout, a.timeout)  # ASan builds on a shared runner: Garden's 0.05 s is too short
        refs.append(r)
    servers = [echo_origin(a.address, a.timeout), *refs]
    table = known(a.known) if a.known.exists() else {}
    a.outdir.mkdir(parents=True, exist_ok=True)

    seen_answer = {s.name: 0 for s in servers}
    found, new = [], []
    with (a.outdir / "readings.jsonl").open("w") as f:
        for name, raw in corpus(a.corpus):
            interim.clear()
            results = fanout.fanout([raw], servers)
            cont = {s.name: interim.get(s.name, False) for s in servers}
            for s, r in zip(servers, results):
                seen_answer[s.name] += bool(r)
            ours = results[0]
            rec = {"case": name, "payload": base64.b64encode(raw).decode(), "interim": cont,
                   "readings": {s.name: [show(x) for x in r] for s, r in zip(servers, results)}, "vs_rattle": {}}
            for s, r in zip(servers[1:], results[1:]):
                cat = diff.categorize_discrepancy(ours, r, servers[0], s)
                rec["vs_rattle"][s.name] = cat.name
                if cat == diff.ErrorType.OK:
                    continue
                d = ""
                if cat == diff.ErrorType.REQUEST_DISCREPANCY:
                    pairs = [(x, y) for x, y in zip(ours, r) if isinstance(x, http1.HTTPRequest) and isinstance(y, http1.HTTPRequest)]
                    d = ";".join(filter(None, (detail(x, y, servers[0], s) for x, y in pairs)))
                key = (name, s.name, sig(ours), sig(r))
                gid = table.get(key)
                row = (*key, cat.name, d, gid or "NEW")
                found.append(row)
                if gid is None:
                    new.append(row)
            f.write(json.dumps(rec) + "\n")

    keys = {r[:4] for r in found}
    stale = sorted(k for k in table if k not in keys and k[1] in {s.name for s in refs})
    with (a.outdir / "discrepancies.tsv").open("w") as f:
        f.write("case\tref\tours\ttheirs\tcategory\tdiffers\tid\n")
        for r in found:
            f.write("\t".join(r) + "\n")
    cases = len(corpus(a.corpus))
    with (a.outdir / "report.md").open("w") as f:
        f.write(f"### HTTP Garden differential\n\n{cases} cases, references {', '.join(s.name for s in refs)}: "
                f"{len(found)} discrepancies, {len(new)} not triaged, {len(stale)} known ones no longer seen.\n\n")
        if found:
            f.write("| case | ref | ours | theirs | category | differs | id |\n|---|---|---|---|---|---|---|\n")
            for r in found:
                f.write("| " + " | ".join(x.replace("|", "\\|") or "-" for x in r) + " |\n")
        if stale:
            f.write("\nKnown, no longer seen (remove from conformance/garden-known.tsv):\n\n")
            for k in stale:
                f.write(f"- {' / '.join(k)}\n")
    sys.stdout.write((a.outdir / "report.md").read_text())
    dead = [n for n, c in seen_answer.items() if c == 0]
    if dead:
        print(f"no answer at all from {', '.join(dead)}", file=sys.stderr)
        return 2
    return 1 if new else 0


if __name__ == "__main__":
    sys.exit(main())
