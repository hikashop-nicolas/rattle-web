# URL mappings plan · draft of 21 December 2026

One site serves several folders under different URL prefixes: `location /prefix /folder` in
`/config/rattle.conf`, over HTTP/1.1 and HTTP/2, held to the standard of STATIC-PLAN.md (spec, code
proved equal to it, theorems about the spec, every system call in the order `tlsweb/specs/Lib.antt`
allows). The next config steps (redirects, access rules, extra headers) are out of scope; the
representation below leaves room for them.

## Decisions

Taken on 2026-12-21 by this branch; the ones marked *(owner)* are also listed under Open decisions.

- **M1. Syntax.** `location PREFIX FOLDER`, one per line, any order, at most 64 *(owner: the cap)*.
  - `PREFIX`: an absolute path of safe segments (the rule of STATIC-PLAN.md D3, as for `root`), at
    most 1024 bytes, no final `/`, and no `%` *(owner)*: a prefix is matched byte for byte against the
    decoded request, so a `%` in it would be ambiguous. `/` alone is not a prefix: `root` is the catch-all.
  - `FOLDER`: an absolute path of safe segments, as `root`.
  - Refused at start with `rattle.conf:LINE: REASON` and exit code 27: not exactly two values, a bad
    prefix, a bad folder, a prefix given twice (byte for byte), a 65th location, and a folder that
    does not open (checked after the whole file is read, still with the location's line).
  - `root` stays required *(owner)*.
- **M2. Matching on decoded segments.** The request path goes through the D3 filter first (percent
  decoding, unsafe segments refused with 404, `%2f` refused). The location chosen is the one whose
  prefix segments are the first segments of the request, byte for byte, with the most segments;
  none: `root`. So `/docs` matches `/docs` and `/docs/x` but not `/docsx`, and `/do%63s/x` is
  `/docs/x` (an encoded spelling cannot bypass a location, which matters for access rules later).
  Prefixes are compared case-sensitively, like file names. The segments after the prefix are opened
  beneath that location's folder exactly as a path is beneath `root` today (same `openat2`, same flags).
- **M3. The prefix itself.** `/docs` (no final `/`) answers 301 with `Location: /docs/` without any
  system call: the folder was opened with `O_DIRECTORY` at start. `/docs/` answers the folder's index
  file, as `/` does for `root`. A location shadows a file or folder of the same name under `root`.
- **M4. One descriptor per folder.** At start, after the root, each location's folder is opened once
  with the root's call (`openat(AT_FDCWD, folder, O_RDONLY | O_DIRECTORY | O_NOCTTY | O_CLOEXEC)`),
  in file order, and kept for the life of the process. Files are opened with one `openat2` beneath the
  chosen folder's descriptor with the same `how` as today (D4), and reopened per piece (D5).
- **M5. Representation.** The parser keeps `(prefix, folder, line)` per location. tlsweb's `Site`
  becomes `(root fd, index, locations)` with a location as `(prefix segments, fd)`. One pure function
  `route root locs q index` (http crate) gives the folder's descriptor, what to open beneath it (as
  `target` does today) and whether the request is the prefix itself (M3). Per-location options
  (index, access rules, headers) will be more fields of a location and of the parser's entry; the
  index stays global for now.
- **M6. HTTP/2 needs no change in the h2 crate.** A parked request carries its path; tlsweb routes it
  with the same `route` for the head and for every piece.
- **M7. Cost.** Routing is linear in the locations (at most 64) and the segments (at most 32), per
  request and per piece (pieces reopen, D5). No benchmark asked for; if wanted, one round per build on
  the benchmark box.

## Proofs

| Name | Where | What |
|---|---|---|
| `conf-code` (extended) | `http/src/site.rt` | the parser equals the spec `conf`, `location` included |
| `conf-ok` (extended) | `http/proofs/Site.antt` | an accepted config: safe root and index; every location's prefix and folder safe, no `%` in a prefix, at most 64, no prefix twice |
| `conf-plain` | `http/proofs/Site.antt` | a file with no `location` line gives no location |
| `best-match`, `best-longest`, `best-none` | `http/proofs/Site.antt` | headline 1: the chosen location's prefix is a whole-segment prefix of the request, no matching location has a longer one, and none is chosen only when none matches |
| `route-safe`, `route-string` | `http/proofs/Site.antt` | the path opened beneath the chosen folder is made of safe segments (no `..`, `.`, empty, `/`-leading component, NUL) and is a C string |
| `route-plain` | `http/proofs/Site.antt` | headline 3: with no location, `route` gives the root, today's `target`, and never M3 |
| I/O spec | `tlsweb/specs/Lib.antt` | headline 2: every `openat2` has the chosen location's descriptor (`route`'s, which `Configured` ties to an `openat` of that folder at start) and a path from `route` |

## Phases

| Phase | What |
|---|---|
| L1 | Parser (`location` out of "reserved"), spec, `conf-ok`, `conf-plain` |
| L2 | `best`, `route`, `sinf` and their theorems |
| L3 | tlsweb: open the folders at start (`Configured`), route every lookup and piece, H1 and H2 |
| L4 | Socket tests (H1 and H2), negative controls, docs, release |

## Open decisions (for the owner)

1. **Cap**: 64 locations.
2. **`%` in a prefix**: refused (the strict side); the alternative is to decode it like the request.
3. **A final `/` in a prefix** (`location /docs/ ...`): refused like `root`'s; the alternative is to drop it.
4. **`root` required** even when locations cover everything: kept.
5. **Shadowing** (M3): a location hides the same name under `root`; the alternative is to refuse at start when that name exists, which would need a check of the root folder.

## Progress

- 2026-12-21: plan drafted (branch site/mappings).
- 2026-12-21: L1-L4 done: trials and verdicts of http, tlsweb and h2 pass, `./check.sh` passes, 15 new controls and the 2 re-aimed ones refused with kind proof (`logs/controls-mappings/`).
