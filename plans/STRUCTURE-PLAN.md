# Smaller files and a proof inventory

Status: T1 to T5 accepted on 2026-12-24. The inventory comes first, then the split, crate by crate, then IPv6.

## Why

The sources are 91,000 lines in 315 files, but 14 files have more than 1,000 lines and the five largest hold almost a
quarter of everything. A reader cannot tell from such a file what it promises, and two changes at once collide in it.

| File | Lines | What it mixes |
|---|---:|---|
| tls/proofs/Lib.antt | 5,444 | hashes, ciphers, certificates, the handshake |
| tlsweb/proofs/Lib.antt | 4,991 | 48 sections: the handshake steps, replies, HTTP/2, the event loop |
| tls/src/lib.rt | 4,597 | the same as its proofs |
| http/src/lib.rt | 3,003 | the head parser, framing, chunked bodies, replies |
| tlsweb/src/main.rt | 2,666 | one connection, HTTP/2 steps, files, the event loop, startup |
| http/specs/Lib.antt | 2,142 | the specs of http/src/lib.rt |
| tlsweb/specs/Lib.antt | 2,101 | the trace of system calls, sites, PHP, shutdown, order |

Then h2/src/serve.rt, http/src/site.rt, tlsweb/proofs/Upstream.antt, tls/specs/Lib.antt, http/src/php.rt,
http/specs/Site.antt, tlsweb/proofs/H2php.antt and h2's serve specs (955).

## The split

- **By responsibility, not by size.** Each new file does one job, and its proofs and specs carry the same name.
- **A header in every module**, in plain words: what it guarantees (with the theorem's name), what it assumes, what it
  leaves to its caller.
- **Moves only.** A commit that moves text changes nothing else. `git diff --color-moved` and a script that compares the
  sorted lines before and after show it.
- **Proofs first.** The checker finds the answer to a goal by its name anywhere in `proofs/`, so splitting a proof file
  touches no code, and the binary must stay byte for byte the same.
- **Specs next.** `specs/Lib.antt` keeps re-exporting the names, so their users do not change. The binary stays the same too.
- **Code last.** A function in a module has goals named after the module (`push` in `upstream` gives `upstream-push-...`),
  so its proofs are renamed in the same commit. The binary may change its layout: all suites and the site test run.
- **The deliberate bugs follow.** Each names its file by a prefix; the prefixes move with the text, and
  `tools/controls-stale.py` proves that every one still matches exactly once. A full run ends each crate.
- **A check keeps it so:** CI refuses a source file over the limit, except those on a list that may only get shorter.

Order: tlsweb (it changes most), tls, http, h2.

## Progress

- 2026-12-24: the inventory is in main (`docs/PROOFS.md`), with 33 new controls.
- 2026-12-24: tlsweb is cut. Its proofs (18 new files) and specs (6) with the same binary, then `main.rt` from 2,730 to under 900
  lines and eight modules. The root is tidied as well: plans, scripts and the plain HTTP demo have their folders.
- 2026-12-24: tls is cut: 16 proof files, 12 spec files and 13 modules, none over 750 lines.
- 2026-12-24: http is cut: 17 spec files and 15 modules, none over 750 lines. Its proofs were cut already.
- 2026-12-24: h2 is cut: serve.rt became seven modules. No source file is over 1,000 lines, so the list of long files is empty.

## The inventory

One page, `docs/PROOFS.md`, generated. For each major capability it answers four questions:

1. **What is claimed**, in one plain sentence, and what is not claimed.
2. **Which theorem establishes it**: its name, its file, and its statement copied from the source. No line number: it would be out of date
   after every edit above it.
3. **Which assumptions it depends on**, from a short numbered list explained once at the top: the checker, the CPU, the
   models of Linux's system calls, the hardness assumptions of cryptography, the operator's part (such as replacing files whole).
4. **Which deliberate bug shows that the checker would notice**: a control that names this very theorem as what must fail
   (`prefix@THEOREM` in controls.txt), or names a step that its proof uses. The checker stops at the first thing that fails,
   which is often such a step. The page then shows how the theorem uses it.

The sentences and the choice of assumptions are written by hand in `conformance/inventory.txt`. `tools/inventory.py` adds the
rest from the sources. CI fails when a theorem no longer exists, when no control names it or a step of its proof, or when the page is out of date.

What it cannot do: the checker has no command that lists what a theorem depends on, so the assumptions are a reviewed statement,
not a computed one. The page says so.

First list, about 25 rows: replies in order; only legal system calls; every client gets its turn; request framing (no smuggling);
paths stay in the site; access rules; the right site and certificate for a name; redirects; compression; PHP replies cut short;
uploads; HTTP/2 stream states, flow control and HPACK; limits per client; TLS records, key schedule, SHA-256, ChaCha20-Poly1305,
AES-GCM, X25519, constant time; session tickets; shutdown; plain HTTP.

## Decisions (accepted 2026-12-24)

| | Question | Decision |
|---|---|---|
| T1 | How long may a source file be? | **1,000 lines.** Long enough for a job with its contracts, and 300 files already fit. |
| T2 | When? | **After the hardening round, before IPv6**, which would otherwise add to the largest files. |
| T3 | All at once, or crate by crate? | **Crate by crate**, one branch each, merged when its checks pass. |
| T4 | The inventory before or after the split? | **Before.** It says which theorems matter, and it proves that the split lost none. |
| T5 | Must every theorem of the inventory have a control that names it? | **Yes**, or a step that its proof uses. Without one, question 4 has no answer. Missing ones are written. |
