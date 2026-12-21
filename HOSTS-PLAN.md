# Name-based sites plan · draft of 21 December 2026

One server answers several host names, each with its own folder: `host NAME [NAME...]` blocks in
`/config/rattle.conf`, over HTTP/1.1 and HTTP/2, held to the standard of STATIC-PLAN.md and
MAPPINGS-PLAN.md (spec, code proved equal to it, theorems about the spec, every system call in the
order `tlsweb/specs/Lib.antt` allows). Two phases: sites by Host (phase 1, H1 to H8), then one
certificate per site, chosen by the ClientHello's server_name (phase 2, H9 to H15). Redirects, access rules, extra headers and FastCGI are out of scope;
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
- **H7. Certificates (phase 1).** One `/certs/fullchain.pem` and `privkey.pem`, whose certificate lists
  every name; the TLS crate is not touched. Phase 2 (H9 to H15) gives each site its own.
- **H8. Cost.** Picking is linear in the names (at most 16 × 8 = 128 short comparisons) per request and
  per piece. No benchmark asked for; if wanted, one round per build on the benchmark box.

### Phase 2: a certificate per site, by SNI

- **H9. Syntax (decided: nginx style, files named in the config).** `cert FOLDER` in a host block reads
  `FOLDER/fullchain.pem` and `FOLDER/privkey.pem`, the layout `/certs` already has and the one certbot
  (`/etc/letsencrypt/live/NAME/`) and lego write: one line, one path to check, and no way to give a key
  without its chain or the two in different places. nginx's two lines (`ssl_certificate`,
  `ssl_certificate_key`) would allow that, for no case this server needs. FOLDER is a safe absolute path
  as `root` takes it (error 22 otherwise); `cert` is given at most once per host block (3), only in a
  host block (21: the default site's pair is `/certs`). A host site without `cert` uses the default
  pair, so phase 1 configs keep working (open decision 6).
- **H10. Loading (decided: at start only).** After the sites are opened, each `cert` folder is read in
  file order, key then chain, with the checks `/certs` has: one PEM P-256 key, a chain of at least one
  certificate. A failure stops the start with the line of the `cert` line: 23 the files cannot be read,
  24 not one P-256 key and a chain. The server never obtains or renews a certificate: certbot or lego
  renew outside, then the server is restarted.
- **H11. The choice.** The ClientHello's server_name (RFC 6066 3) is its first entry when that is a
  host_name of 1 to 255 bytes and the list fills the extension (`tls::sni_rec`, the only addition to the
  TLS crate, a reader). The host site whose names hold it, compared as the Host is (H2), gives the chain
  and key; no server_name, an unknown name or a built-in one gives the default pair (decided). The
  handshake (`tls::hello_reply`) is unchanged and takes the chosen pair, so its proofs (signature,
  transcript, key schedule) hold for whichever pair is chosen.
- **H12. SNI and Host must agree (decided: 421, as nginx).** On a connection with a server_name, a
  request whose Host (HTTP/1.1) or `:authority` (HTTP/2) names another site than the server_name gets 421.
  The server_name names a host site when that site's names hold it, else the default site, which answers
  the built-in names only. A connection without server_name is matched by the Host alone, as in phase 1.
  The 421 check takes the connection's names (`cview`): without server_name every configured and built-in
  name (phase 1's `ns`); with one naming host site j only j's names, marked by a leading empty name
  (`allows`); with one naming the default site only the built-in names. An HTTP/1.0 request without Host
  is never misdirected (http's `misdirected_req` needs a Host to compare), so the default site serves it on
  any connection, as in phase 1 (open decision 7).
- **H13. Tickets.** One ticket key for every site, as before. A ticket is only resumed by a client for a
  server_name the first certificate is valid for (RFC 8446 4.6.1, the client's duty); the resumed
  connection still gets H12's check on its own server_name.
- **H14. Representation.** The chains are a list, entry 0 the default site's and entry i + 1 host site i's
  (a copy of entry 0 without `cert`); the secrets are a list in the same order (`Keys`), each entry 96
  bytes: the P-256 key, then the current and the previous ticket secrets, the same for every entry. A list
  of entries, not one buffer cut in 96-byte slices, keeps the proofs free of products. The `req` and `rep`
  stages keep the ClientHello record, so every reply sees the connection's server_name; HTTP/2 gets
  `cview` at its start (`h2first`). The order theorems (`InOrder`, `H2Order`) say "for the connection's
  ClientHello record": they hold for some record, the one the connection read.
- **H15. Cost.** One server_name read per handshake (a walk of the extensions, as ALPN's) and an index
  into the lists; per request the connection's names are built as phase 1 builds `ns`. The handshake is
  a hot path: one benchmark round per build on the benchmark box, asked for when phase 2 is ready.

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

Phase 2 adds:

| Name | Where | What |
|---|---|---|
| `conf-code`, `conf-ok` (extended) | `http/src/site.rt`, `http/proofs/Site.antt` | `cert` parsed as the spec says; an accepted config's cert folders are safe paths, in host sites only |
| `sni_rec` contract | `tls/src/lib.rt`, `tls/specs/Lib.antt` | the server_name read is the spec's `sni_rec` |
| `site_ix-holds`, `site_ix-none`, `site_ix-unique` | `http/proofs/Site.antt` | headline 3: the certificate's site is exactly the host site whose names hold the server_name (with no name twice, as `conf-ok` gives), else the default site |
| I/O spec, hello step, `cert_ix` | `tlsweb/specs/Lib.antt`, `tlsweb/src/main.rt` | the ServerHello flight is `hello_of` with the chain and key of entry `cix` of the lists `Boot` loads (rule `replied`); the TLS crate's theorems apply to that pair unchanged |
| `cload-len`, `boot-cix` | `tlsweb/proofs/Lib.antt` | headline 3 for the running server: the lists hold the default pair then one per host site, so `cix` is always entry `cix0`: `site_ix` of the server_name, 0 without one |
| `conn_names`, rules `answered`, `fanswered`, `keyed2` | `tlsweb/src/main.rt`, `tlsweb/specs/Lib.antt` | every reply's 421 check (HTTP/1.1 and HTTP/2) takes `cview` of the connection's ClientHello record |
| `sni-mismatch`, `sni-match`, `sni-none` | `http/proofs/Site.antt` | headline 4: on a connection with a server_name, a known host of another site is not allowed (421), one of the same site is; without a server_name the check is phase 1's |
| `load_certs` contract, `Boot` | `tlsweb/src/main.rt`, `tlsweb/specs/Lib.antt` | each `cert` folder's two files read once at start in file order, key then chain, with `/certs`' checks (`CLoad`); every read in the log (`CLoading`); a refusal naming the `cert` line (`CFailed`, 23 or 24, exit 28) |

## Phases

| Phase | What |
|---|---|
| S1 | Parser (`host`), spec, `conf-ok`, `conf-nohost` |
| S2 | `ns` through the 421 check (http, h2), `known-nil`; `pick`, `sway` and their theorems |
| S3 | tlsweb: open every site at start (`Configured`), pick the site per request and piece, H1 and H2 |
| S4 | Socket tests (H1 and H2), negative controls, docs, release |
| C1 | Parser (`cert`), spec, `conf-ok`; `tls::sni_rec`; `site_ix`, `cview`, `allows` and their theorems |
| C2 | tlsweb: load the pairs at start (`Boot`), choose by server_name, the connection's names in the 421 check |
| C3 | Socket tests (openssl s_client, curl, HTTP/2), negative controls, docs, release |

## Open decisions (for the owner)

1. **SNI and Host.** Decided by the owner: 421 when they name different sites (H12).
2. **The default site stays required.** `root` is required before the first `host` line, so `localhost`,
   the example name and an empty Host always have a site. Default: required. The alternative: without a
   default root, those names get 421.
3. **Built-in names cannot be given to a host site.** `localhost` in a `host` line is refused as given twice.
   Default: refused.
4. **Caps.** 16 host sites, 8 names per `host` line, 64 locations in the whole file. Default: these.
5. **No wildcards and no final dot.** `*.example.com` is refused; `www.example.com.` in a request does not
   match `www.example.com`. Default: both.
6. **A host site without `cert`.** It uses the default pair (`/certs`), whose certificate must then list its
   names. Default: allowed, so phase 1 configs keep working. The alternative: `cert` required in every
   host block.
7. **No Host with a server_name.** An HTTP/1.0 request without Host on a connection whose server_name
   names a host site. Default: the default site serves it, unchanged from phase 1. The alternatives: 421,
   or serve it from the server_name's site, as nginx does.

## Later

- ACME support: the server obtains and renews its own certificates, as Caddy does. Today certbot or lego
  do it outside and the server is restarted (H10).

## Progress

- 2026-12-21: plan drafted (branch site/hosts).
- 2026-12-21: S1 to S4 done. Trials pass (dev, h2dev, tlswebdev). `release.sh` on 04eaaa3: every suite
  passed but h2_hosts_sites, whose one failure was the test reading a Huffman-coded `:status` (its
  digit table fixed after 62b3e15); tlsweb_hosts_sites 87/87, h2spec 146/146. Controls: logs/controls-hosts, 26 of 26 refused by
  proof, 0 survived. Old controls whose code moved re-aimed in controls.txt.
- 2026-12-21: C1 to C3 done (05bcde4 and the commit after it). Trials pass (tlsdev, dev, h2dev, tlswebdev),
  with `boot-cix` (the running server's handshake takes the server_name's site entry, never a fallback).
  `release.sh` on 05bcde4: every suite passed, tests/tlsweb_sni_certs.py 63/63, h2_hosts_sites 20/20,
  h2spec 146/146. Controls: logs/controls-hosts-sni, 20 of 20 refused (2 only by compile errors, re-aimed);
  logs/controls-hosts-sni-reaim, 9 of 9 refused by proof (the 2 re-aimed and 7 phase 1 controls whose code
  moved). The handshake is a hot path: one benchmark round per build is due on the benchmark box.
