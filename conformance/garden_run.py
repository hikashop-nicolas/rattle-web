#!/usr/bin/env python3
"""Runs HTTP Garden's corpus and mutation fuzzer against the echo server (garden/).

Garden is GPL-3 and is not vendored: pass its checkout, whose tools/ this imports at run time.
The reference servers must be running there (docker compose up), and the echo server at ADDRESS:8080.

usage: garden_run.py GARDEN_DIR ADDRESS OUT.jsonl [--fuzz N] [--seed S] [--refs a,b,c]
"""

import argparse
import base64
import json
import random
import re
import sys
from pathlib import Path


def load_garden(path: Path):
    sys.path.insert(0, str(path / "tools"))
    global targets, fanout, diff, mutations, http1
    import targets, fanout, diff, mutations, http1  # noqa: E402


def echo_origin(address: str):
    """Our server as a Garden origin: one request per connection, Host required in HTTP/1.1."""
    return targets.Origin(
        name="rattle", container=None, address=address, port=8080, requires_tls=False, timeout=0.3,
        allows_http_0_9=False, allows_http_2=False, added_headers=[], requires_length_in_post=False,
        allows_missing_host_header=False, header_name_translation={}, doesnt_support_version=False,
        method_character_blacklist=b"", method_whitelist=None, removed_headers=[], trashed_headers=[],
        doesnt_support_persistence=True, requires_specific_host_header=False,
        joins_duplicate_headers=False, duplicate_header_joiner=b"",
    )


def trophies(path: Path) -> list[tuple[str, list[bytes]]]:
    """Garden's known-bug payloads: each `Payload:` line of TROPHIES.md, as one stream."""
    out = []
    section, n = "", 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## ") or line.startswith("### "):
            section, n = line.lstrip("#").strip(), 0
        if re.match(r"\d+\. ", line):
            n = int(line.split(".")[0])
        m = re.search(r"Payload: `(.+)`\s*$", line)
        if m:
            raw = m.group(1).encode("latin1", "backslashreplace").decode("unicode-escape").encode("latin1")
            out.append((f"{section} {n}", [raw]))
    return out


BASE = [
    b"GET / HTTP/1.1\r\nHost: a\r\n\r\n",
    b"POST / HTTP/1.1\r\nHost: a\r\nContent-Length: 5\r\n\r\nhello",
    b"POST / HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n0\r\n\r\n",
    b"GET /a?b=c HTTP/1.1\r\nHost: a\r\nTest: x\r\nTest: y\r\n\r\n",
    b"GET / HTTP/1.0\r\n\r\n",
]


def show(r) -> dict:
    if isinstance(r, http1.HTTPResponse):
        return {"response": r.code.decode("latin1")}
    b = lambda x: base64.b64encode(x).decode()
    return {"method": b(r.method), "uri": b(r.uri), "version": b(r.version),
            "headers": [[b(k), b(v)] for k, v in r.headers], "body": b(r.body)}


def judge(data: list[bytes], servers) -> dict:
    """Each server's reading, and how ours compares with every reference."""
    results = fanout.fanout(data, servers)
    ours, refs = results[0], results[1:]
    verdict = {}
    for s, r in zip(servers[1:], refs):
        verdict[s.name] = diff.categorize_discrepancy(ours, r, servers[0], s).name
    agree = {}
    for i, (s1, r1) in enumerate(zip(servers[1:], refs)):
        for s2, r2 in list(zip(servers[1:], refs))[i + 1:]:
            agree[f"{s1.name}/{s2.name}"] = diff.categorize_discrepancy(r1, r2, s1, s2).name
    return {
        "payload": [base64.b64encode(d).decode() for d in data],
        "readings": {s.name: [show(x) for x in r[:1]] for s, r in zip(servers, results)},
        "vs_rattle": verdict,
        "refs_among_themselves": agree,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("garden", type=Path)
    ap.add_argument("address")
    ap.add_argument("out", type=Path)
    ap.add_argument("--fuzz", type=int, default=0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--refs", default="")
    a = ap.parse_args()
    load_garden(a.garden)
    refs = [targets.ORIGIN_DICT[n] for n in a.refs.split(",") if n] or list(targets.ORIGIN_DICT.values())
    servers = [echo_origin(a.address), *refs]
    random.seed(a.seed)
    corpus = trophies(a.garden / "TROPHIES.md")
    seeds = [d for _, d in corpus] + [[p] for p in BASE]
    with a.out.open("w") as f:
        for name, data in corpus:
            f.write(json.dumps({"kind": "corpus", "name": name, **judge(data, servers)}) + "\n")
        for i in range(a.fuzz):
            data = random.choice(seeds)
            for _ in range(random.randint(1, 3)):
                data = mutations.mutate(data)
            f.write(json.dumps({"kind": "fuzz", "name": f"fuzz {i}", **judge(data, servers)}) + "\n")
            if (i + 1) % 500 == 0:
                print(f"{i + 1} mutants", file=sys.stderr)


if __name__ == "__main__":
    main()
