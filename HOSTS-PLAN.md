# Name-based sites plan · draft of 21 December 2026

One server answers several host names, each with its own folder: `host NAME [NAME...]` blocks in
`/config/rattle.conf`, over HTTP/1.1 and HTTP/2, held to the standard of STATIC-PLAN.md and
MAPPINGS-PLAN.md (spec, code proved equal to it, theorems about the spec, every system call in the
order `tlsweb/specs/Lib.antt` allows). One certificate names every host; choosing a certificate by
SNI is a later, separate step. Redirects, access rules, extra headers and FastCGI are out of scope;
per-site options will be more fields of a site block.

## Decisions

- **H1. Syntax.** A `host NAME [NAME...]` line starts a site block; the `root`, `index` and `location`
  lines after it, up to the next `host` line, belong to that site. The lines before the first `host`
  line are the default site, as today. A config without a `host` line is exactly today's config
  (`conf-nohost`, `hroute-plain`, `known-nil` below).
  - In each block: `root` once and required, `index` at most once (default `index.html`),
    `location` lines as MAPPINGS-PLAN.md M1 (a prefix given twice is refused within a block; the same
    prefix in two sites is fine).
  - `NAME`: a DNS name of 1 to 253 bytes, dot-separated labels of 1 to 63 letters, digits and `-`, a
    label neither starting nor ending with `-`; no port, no final dot, no wildcard.
  - Refused at start with `rattle.conf:LINE: REASON` and exit code 27: `host` without a name or with
    more than 8; a bad name; a name given twice, compared case-insensitively across the whole file,
    the built-in names (`rattle-web.example.com`, `localhost`) included since they belong to the
    default site; a 17th `host` line; a site block without `root` (the line of its `host` line);
    a 65th `location` in the whole file (the cap is per file, so the descriptors stay under 16 × 1 +
    64 + 1); and, checked after the whole file is read, a site's root or location folder that does not
    open (the line of its `host` line, resp. of the `location` line).
- **H2. Matching.** The request's host is the authority as the 421 check takes it today: HTTP/1.1 the
  absolute-form target's authority, else `Host`; HTTP/2 `:authority`, else `Host` (the h2 crate already
  refuses the two when they differ). Its name is the part before the first `:` (so a port is ignored,
  and an IP literal in brackets matches no name). Names are compared ASCII case-insensitively.
  - An empty name (HTTP/1.0 without `Host`), `rattle-web.example.com` and `localhost` go to the default site.
  - A name of a `host` line goes to that site (names are unique, so at most one).
  - Anything else is 421 Misdirected Request, as today, on both versions.
- **H3. The 421 check knows the configured names.** The http crate's check (`misdirected_req`, HTTP-PLAN
  phase 9) takes the list `ns` of every configured name: a name is known when it is a built-in one
  (`site_host`, unchanged) or ieq to one of `ns`. Every reply function on the TLS path (`after_on`,
  `final_on`, `reply_on`, `served`, `keep`, `site_req`, `site_route`, `reply_req`) gets `ns` as its
  first argument; the plain web server passes `[]`. So a `POST` to a configured name gets the same 405
  as to `localhost`, not 421, on both versions. With `ns = []` every function is today's (`known-nil`).
- **H4. One descriptor per folder.** At start, after the default site's root and locations, each host
  site's root then its locations are opened once with the root's call (`openat(AT_FDCWD, folder,
  O_RDONLY | O_DIRECTORY | O_NOCTTY | O_CLOEXEC)`), in file order, kept for the life of the process.
  Files are opened with one `openat2` beneath a descriptor of the chosen site, with the same `how`
  as today (STATIC-PLAN.md D4), and reopened per piece (D5) beneath the same site.
- **H5. Representation.** The parser keeps per block `(root, root given, index, index given,
  locations)` and per host site `(names, line, block)`. tlsweb's `Site` becomes `(root fd, index,
  locations, host sites)`, a host site being `(names, root fd, index, locations)`: the default site keeps
  its three fields, so the mappings proofs keep their shape. The pure function `pick hs h` gives the chosen
  host site (none: the default site) and `hroute` is `route` on it; tlsweb's `sway site h q` is `hroute`. The request the site
  answers carries its host name: `site_req`'s result and h2's parked request (`Wq`) get it as one more
  field, and a file reply's source (`Src`, h2's `Fsrc`) keeps it so every piece reopens beneath the
  same site.
- **H6. HTTP/2.** The h2 engine of a site connection keeps `ns` next to its parked requests (`cstart_site ns`);
  `h2_answer` and `h2_want` take it. tlsweb picks the site of a parked request by its host, as for HTTP/1.1.
- **H7. Certificates.** One `/certs/fullchain.pem` and `privkey.pem`, whose certificate lists every name;
  the TLS crate is not touched. SNI is not compared with the host (see the open decisions).
- **H8. Cost.** Picking is linear in the names (at most 16 × 8 = 128 short comparisons) per request and
  per piece. No benchmark asked for; if wanted, one round per build on the benchmark box.

## Proofs

| Name | Where | What |
|---|---|---|
| `conf-code` (extended) | `http/src/site.rt` | the parser equals the spec `conf`, `host` included |
| `conf-ok` (extended) | `http/proofs/Site.antt` | an accepted config: every block has a safe root and index and safe locations without a prefix twice; at most 64 locations in all and 16 host sites; every name a DNS name, no name twice (built-ins included) |
| `conf-nohost` | `http/proofs/Site.antt` | a file with no `host` line gives no host site |
| `known-nil` | `http/proofs/Site.antt` | with no configured name, a known host is exactly today's `site_host` |
| `hroute-builtin`, `hroute-pick`, `pick_in-holds`, `pick_in-none` | `http/proofs/Site.antt` | headline 1: an empty or built-in host name goes to the default site; any other goes to a host site whose names hold it (case-insensitively), and to the default site only when no host site holds it (then the 421 check has refused it already) |
| `pick-unique` (with `ieq-det`, `nd-match`) | `http/proofs/Site.antt` | headline 1, uniqueness: with no name twice, as `conf-ok` gives, the host site whose names hold the host is the one chosen |
| `hroute-plain` | `http/proofs/Site.antt` | with no host site every request goes to the default site: `sway` is today's `route` |
| `hopen-names`, `configured-unique` | `tlsweb/proofs/Lib.antt` | the started server's names are the file's (`HOpen` copies them), so `pick-unique` holds for the running site |
| `open_hosts`, `configure` contracts | `tlsweb/src/main.rt`, `tlsweb/specs/Lib.antt` | each host site's root and locations opened once at start, in file order (`HOpen`), every call of it in the log (`HOpening`), a refusal naming the host line or the location line (`HFailed`) |
| I/O spec | `tlsweb/specs/Lib.antt` | headline 2: every `openat2` of a request or of a file's piece is beneath the descriptor `hroute` gives for the request's host name (`sway site host path`), on HTTP/1.1 and HTTP/2; the host rides in `Req`, the h2 `Wq` and the piece source `Src` |

## Phases

| Phase | What |
|---|---|
| S1 | Parser (`host`), spec, `conf-ok`, `conf-nohost` |
| S2 | `ns` through the 421 check (http, h2), `known-nil`; `pick`, `sway` and their theorems |
| S3 | tlsweb: open every site at start (`Configured`), pick the site per request and piece, H1 and H2 |
| S4 | Socket tests (H1 and H2), negative controls, docs, release |

## Open decisions (for the owner)

1. **SNI and Host.** TLS SNI is not compared with the request's host: a client may open a connection
   for one name and ask for another one the certificate also names. RFC 9110 7.4 allows answering such
   a request (421 is for names the server will not answer on this connection). Default: not checked.
   Checking it would need the TLS crate to hand SNI up; it fits the SNI step.
2. **The default site stays required.** `root` is required before the first `host` line, so `localhost`,
   the example name and an empty Host always have a site. Default: required. The alternative: without a
   default root, those names get 421.
3. **Built-in names cannot be given to a host site.** `localhost` in a `host` line is refused as given twice.
   Default: refused.
4. **Caps.** 16 host sites, 8 names per `host` line, 64 locations in the whole file. Default: these.
5. **No wildcards and no final dot.** `*.example.com` is refused; `www.example.com.` in a request does not
   match `www.example.com`. Default: both.

## Progress

- 2026-12-21: plan drafted (branch site/hosts).
- 2026-12-21: S1 to S4 done. Trials pass (dev, h2dev, tlswebdev). `release.sh` on 04eaaa3: every suite
  passed but h2_hosts_sites, whose one failure was the test reading a Huffman-coded `:status` (its
  digit table fixed after 62b3e15); tlsweb_hosts_sites 87/87, h2spec 146/146. Controls: logs/controls-hosts, 26 of 26 refused by
  proof, 0 survived. Old controls whose code moved re-aimed in controls.txt.
