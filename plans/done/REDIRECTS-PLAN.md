# Redirects plan · draft of 23 December 2026 (branch http/redirects)

A `redirect FROM CODE TO` line in `/config/rattle.conf` answers an old address with the new one, over
HTTP/1.1 and HTTP/2, held to the standard of STATIC-PLAN.md, MAPPINGS-PLAN.md and PHP-PLAN.md (spec,
code proved equal to it, theorems about the spec, every system call in the order `tlsweb/specs/Lib.antt`
allows). Access rules and extra headers are separate work. `.htaccess` is not read and will not be.
The owner settled O1 to O10 on 2026-12-23, each as recommended; phases 1 to 5 are built on this branch, phase 6 (port 80) is separate work.

## What sites need

| Need | Line |
|---|---|
| `www` to the main name (or the reverse) | in a `host www.example.com` block: `redirect /* 301 https://example.com/*` |
| One old address to a new one | `redirect /old-page 301 /new-page` |
| A folder that moved, the rest of the path kept | `redirect /blog/* 301 /news/*` |
| A folder that is gone, everything to one page | `redirect /shop/* 302 /closed` |
| An old domain to a new one | in a `host old.example.org www.old.example.org` block: `redirect /* 301 https://example.com/*` |
| Plain HTTP on port 80 to HTTPS | not a `redirect` line: see "Port 80" and O10 |

A whole file:

```
root /srv/site

host blog.example.com
root /srv/blog
cert /certs/blog
php /run/fpm/php-fpm.sock
front / /index.php
redirect /2019/old-title/ 301 /new-title/
redirect /category/news/* 301 /news/*
redirect /caf%C3%A9 302 /menu

# Only a redirect: no root (O7), its own certificate
host www.blog.example.com
cert /certs/www-blog
redirect /* 301 https://blog.example.com/*
```

Not covered: an old address told apart by its query (`/?p=12`, `/index.php?id=7`). WordPress and Joomla
answer those themselves; a later step can add it if a site needs it.

What the others do (nginx.org and caddyserver.com, read 2026-12-23):

| | nginx | Caddy |
|---|---|---|
| Line | `return CODE URL`, `rewrite REGEX URL [permanent]` | `redir [MATCHER] TO [CODE]` |
| Codes | `return`: 301, 302, 303, 307, 308 | any 3xx, 302 when none is given |
| Match | `location`: prefix, or exact with `=`; case kept | exact, or prefix with a final `*`; case ignored; `/foo*` also takes `/foobar` |
| Query | `return` sends the URL as written (`$request_uri` has the query); `rewrite` adds the request's arguments unless the URL ends in `?` | sends the target as written (`{uri}` in every example) |
| Order | a `return` of the server block comes before the choice of a location | `redir` comes before rewrites, `php_fastcgi` and `file_server` |

## Decisions taken by this branch

The coordinator or the owner can overturn any of them. Those marked with an O number were settled by the owner
(2026-12-23) and are written here as decided.

### Configuration

- **R1. Syntax.** `redirect FROM CODE TO`, three values, in the default site or a `host` block, any
  number of them, in any order. `redirect` leaves the reserved names.
- **R2. `FROM`** is an address of the site as a browser shows or copies it:
  - an absolute path, read exactly as a request's path is (`path_map`: percent-decoded, safe segments, at
    most 32, at most 1024 bytes as written). So `%` is allowed here, unlike in `location`:
    `/caf%C3%A9`, pasted from an address bar, matches every spelling of that address. No query.
  - `/old/*`: that folder, itself and everything under it (O1). `/*`: the whole site. A `*` anywhere else is refused.
  - without `*`: that address only, and a final `/` counts (O2). `/` alone is the home page.
- **R3. `CODE`** is written, never implied: 301, 302, 303, 307 or 308. `docs/config.md` explains them in
  a line each and says to try a redirect with 302 first, since browsers remember a 301 or 308.
- **R4. `TO`** is one of:
  - `/path`: the same site. Characters of RFC 3986 only, no empty, `.`, `..` or other dot segment, so
    `//host` and a backslash cannot be written;
  - `https://NAME[:PORT][/path]` or `http://...`: `NAME` a DNS name by the rule of `host` lines (no
    wildcard, no address in brackets, no `user@`), `PORT` 1 to 65535, the path as above. `http://` is
    accepted as in nginx and Caddy, for a target that has no HTTPS;
  - its path may end in `/*` when `FROM` does: the rest of the request's path goes there;
  - then an optional `?query`, or a lone `?` (O3). A fragment (`#part`) is refused in this step.
  - At most 2048 bytes. Non-ASCII is refused with a message that says to percent-encode it.
- **R5. Refused at start**, with `rattle.conf:LINE: REASON` and exit code 27: a bad `FROM`, `CODE` or `TO`,
  a `FROM` given twice in a site (compared decoded), a `*` in `TO` without one in `FROM`, a loop (R14).
- **R6. A site without `root`** (O7): a `host` block with a `redirect /* ...` line may leave `root` out. No
  request of it reaches a file: `root` stays empty, and `route` already gives "nothing to open" for a site
  without a valid index name, so the 404 of a refused path needs no system call. Any other block still
  needs its root, the default site too (HOSTS-PLAN.md decision 2).
  Its certificate is chosen as for any host site: `cert FOLDER`, else the default pair. The certificate must
  list the old name, or the browser warns before it ever sees the redirect; `docs/config.md` says so.

### Which requests

- **R7. Order** (O6). A request is redirected after the checks every request passes and before anything
  serves it:
  1. the request line, `Host`, framing and `Expect` checks (400, 417, 505), then the site by host name (421);
  2. the path filter: `//`, a segment that starts with a dot, an encoded slash or NUL are 404, never redirected;
  3. **the site's redirects**;
  4. `location`, `.php`, `static`, files, folders, `front`, as today.

  So a redirect wins over a file, a script or a location of the same address, and is decided without a
  system call beyond the clock.
- **R8. Among the redirects of a site**, the order of the lines does not matter: the exact `FROM` wins, else
  the folder with the most segments, whole segments as `location` (`/old/*` never takes `/older`), compared
  byte for byte after decoding. One site's lines never act on another's.
- **R9. Methods** (O5). Every method except CONNECT and TRACE, and except `OPTIONS *`: the rule PHP already
  has (PHP-PLAN.md D8). The code tells the client what to do next: 307 and 308 keep the method and the
  content, 303 makes it a GET, and browsers turn a POST into a GET on 301 and 302.
- **R10. Content that is still arriving** is never needed for the reply.
  - HTTP/1.1: up to 16384 bytes are read first, as for every request, and the connection stays open. A longer
    one, or one of unknown length past that, is not read: the redirect goes out with `Connection: close`. A 413
    or 411 never hides a redirect.
  - HTTP/2: the reply goes out at once and ends the stream; what is queued is credited back (PHP-PLAN.md D18). This check
    comes before the wait for content without a length (O13 there). No RST_STREAM NO_ERROR follows, as after today's own 413
    and 411: RFC 9113 8.1 says MAY, and the stream's window is not renewed, so a client can send at most 65535 bytes in vain.
  - Known limit, the same as for today's 413: tlsweb closes without reading the rest, so a client that sends a
    large upload over HTTP/1.1 without looking at the reply may see a reset instead of the redirect, before O11 was built. Tested: "Large uploads" below.

### The reply

- **R11. `Location`.** For a folder rule, `TO` without `/*`, then the *raw* bytes of the request's path after
  the segments of `FROM`; for the others `TO` as written; an empty path is written `/`. Raw rather than decoded and
  encoded again, because `%2C` and `,` are not the same address (RFC 3986 2.2). The path is already a valid
  RFC 3986 path when it gets here (`target-split`), so nothing needs encoding.
  A target on the same site is sent as a path, not as `https://name/path`, as the folder 301 does today
  (RFC 9110 10.2.2 allows it). So `server_port` never appears in it, and a wrong one cannot break it.
- **R12. The query** (O3) is added after `?`, or after `&` when `TO` has a query. The eight bytes O20 lets
  in raw are written percent-encoded, in capitals: `[` `%5B`, `]` `%5D`, `|` `%7C`, `\` `%5C`, `^` `%5E`,
  the backtick `%60`, `{` `%7B`, `}` `%7D`. Every other byte is copied, `%` and what follows included. PHP decodes both
  spellings to the same value.
- **R13. The rest.** `Date`, HSTS and `Location`, `Content-Type: text/plain`, one constant line of text (no
  text from the request, so nothing to escape), no content for HEAD; no `Cache-Control` (O4). Conditions and ranges are
  ignored (RFC 9110 13.2.1). The length of `Location` is at most `TO` plus three times the request target.

### Loops

- **R14. Loops the file shows are refused.** After the file is read, each line is tried with its own address
  (for a folder: the folder itself without and with a final `/`), by the same function that answers requests.
  While the reply leads to a site of this file (a path, or a name of the file on the port of `server_port`; `http://`
  counts as `https://`), it is followed. More than 10 redirects in a row refuses the start with the line where the
  walk began. That catches `/a` to `/b` to `/a`, `/x/*` to `/x/y/*`, and `www` to main to `www`, and since it follows real
  replies it never refuses a file whose addresses all settle within 10 steps.
  - Not caught: a loop only some deeper address shows, and loops with something the file does not know: WordPress adding the `/` that a
    redirect removes, a folder's own 301, or another server. `docs/config.md` names the first two.
- **R15. Limits.** No cap on the number of lines: the 64 KiB file bounds them, about 1,000 redirects (O8).

### In the code

- **R16. One more option of a site block.** `redirect` lines are read by the second parser pass
  (`php::pconf`), which already skips what the first pass handles, into one more field of a block's options `Pb`:
  a list of (segments, final `/`, folder or exact, code, target, line). tlsweb's `Site` keeps its shape.
- **R17. The road PHP requests take.** A block with redirects is not `plain`, so its requests take the
  existing path: parked, `Brief` made from the head (path, decoded segments, host, raw target), then
  `decide`. HTTP/2 hands over every method of such a site at the end of the HEADERS, as for PHP. A new pure function
  `redir block brief` runs before the lookups and gives a new kind of decision, "redirect, code, Location";
  `prep` renders it for both versions. Files of such a site go through the same `decide` too, by
  its branch for sites without PHP (today used when `index` has several names): the script-like rule of PHP sites (D7) does
  not apply. One reply changes there: over HTTP/2, content without a length past 16384 bytes gets 411 (O13), not 413.
- **R18. Cost.** Without a `redirect` line in the file, the request path has no new step: `plains` looks at one more
  field per block, and that is all. With some, a request to a site that has none pays what it pays today next to a PHP
  site; one to a site that has some also walks its list once, linear in the lines.
  Measured on the demos box in phase 4: no line against main (expected: within the noise), 10 lines, and 1,000 lines.

## What gets proved

| Name | Statement |
|---|---|
| the `ensures` of `redir.rt` and `loops.rt`, `pconf` (extended) | the code equals the spec: parser, matching, `Location`, dispatch |
| `redir-conf-ok` | an accepted file: every `FROM` safe, given once in its site; every code one of the five; every `TO` in R4's grammar, `*` only with a `*` in `FROM`; a block without `root` has a whole-site redirect |
| `moving-none` | a file without a `redirect` line never redirects (`Stays`), and what follows is today's |
| `redir-exact`, `redir-longest`, `redir-only` | headline 1: the line chosen matches the request; an exact one wins; no longer folder matches; none is chosen only when none matches |
| `redir-order` | the result does not depend on the order of the lines |
| `loc-uri` | headline 2: every `Location` is an RFC 3986 URI reference, so no CR, LF, space, control byte, backslash or byte from 0x80 on, whatever the request |
| `loc-host` | headline 3, no open redirect: with an absolute `TO`, scheme, name and port are exactly those of the file (what follows them is empty or starts with `/` or `?`); with a path, the `Location` starts with one `/` and not two |
| `loc-kept` | for a folder rule, the segments of the new path are those of `TO`, then those of the request after `FROM`, none of them empty, `.` or `..` |
| `loc-query`, `qenc-same` | the query sent is the request's, only the eight bytes of O20 changed; decoded, both are equal |
| `loc-len` | R13's bound |
| `redir-first` | when a line matches, no lookup is made: the I/O spec has no `openat2` and no connection to FPM between the request and its reply |
| `redir-421`, `redir-dot` | a request for another site's name, or with a refused path, is never redirected |
| `redir-settles` | for an accepted file, each address R14 tries leads to one with no redirect, or off this server, in at most 10 steps |
| `rootless-closed` | a site without `root` never opens a file |
| `redir-head`, `redir-grammar`, `redir-sts-once` | HEAD has the fields of GET and no content; the reply is well formed; HSTS once |
| `moved-h1`, `moved-h2` | the three headlines together, for any bytes of a client and any accepted file, over both protocols |
| `folder-h1`, `folder-h2`, `folder-uri` | the 301 of a folder (O9): its query is the request's, encoded as above, and its `Location` a valid URI reference |
| `InOrder`, `H2Order` (restated) | the new reply takes its place in order, with one clock reading |

Two statements changed, and neither is weaker:

- `InOrder` (HTTP/1.1) has one more way to answer a request: a redirect. It fixes that reply byte for byte (`moved_reply` of the clock reading, the code and
  `Location` that `moves` gives), and only for a request that a line matches (`moves site b ≡ Some m`). The ways that look a file up or ask PHP now also
  need `moves site b ≡ None` (`Mine`), so they allow fewer traces than before. Without a `redirect` line `moves` is always `None` (`moving-none`), and the statement is the old one.
- `H2Order` reads as before. The replies it allows for a request that waits have the same addition, with `Mine2`.
- A config that starts: "each host site has a root" became "a root, or a redirect for the whole site", as O7 decided. A site without root opens nothing (`rootless-closed`).

Not proved: that the target exists, or that a chain through PHP or another server ends.

## Tests

- `tests/tlsweb_redirects.py` (HTTP/1.1) and `tests/h2_redirects.py` (HTTP/2, curl and raw frames), each in its
  throwaway container, both required in `release.sh`:
  - the lines of "What sites need"; exact, folder, nested folders, `/older`, final `/` on both sides, `/*`, lines shuffled;
  - encoded spellings of `FROM`; `%2f`, `//evil.example`, `/%5cevil.example`, `/..`, `%0d%0a` in the path (404 or 400, never a
    `Location`) and in the query (stays encoded);
  - the query: none, empty, raw brackets, `TO` with a query, with a lone `?`;
  - all five codes; GET, HEAD, POST, OPTIONS, an unknown method; TRACE and `OPTIONS *` as today;
  - content of 0, 16384 and 16385 bytes, chunked, with `Expect: 100-continue`, 1 GiB declared; the next request on the same connection;
  - a redirect over an existing file, a folder, a `location`, a `.php`, a `front` address; its neighbours untouched;
  - a site without `root`; a wildcard host; server_name and Host that differ (421); a certificate per redirect-only site;
  - every refusal of R5 with its line and exit code 27.
- `tests/tlsweb_php.py`: a redirect in front of a PHP site; FPM sees no connection for it.
- The rig: `www` to the main name, an old post and an old folder on both sites, compared with nginx's `return`; a browser follows them.
- h2spec with a site that has redirects. HTTP Garden is unchanged (its server has no config).

## Negative controls

In `controls.txt`, each refused by proof. Code: a folder that takes `/older`; the shorter folder
wins; a folder before an exact line; the order of lines counts; the file lookup before the redirect; a redirect for a
path the filter refused, or before the 421 check; the decoded rest in `Location`; the rest without its first `/`; the query
dropped, or added after a lone `?`; one of the eight bytes left raw; a second `?` instead of `&`; 302 written for 307;
content sent to HEAD; TRACE redirected; the connection kept after unread content; `Connection: close` missing.
Parser: `//host` accepted; `user@`; code 304; `*` in `TO` alone; the same `FROM` twice in two spellings; a site without
`root` and without `/*`; the walk of R14 stopped after one step.
Spec controls (`phpspec@`, `planspec@`, `sitespec@`): one for each of `loc-uri`, `loc-host`, `loc-kept`, `redir-longest`,
`redir-first`, `redir-settles` and `rootless-closed`, so that each headline is shown able to fail.

## Conformance rows

- Reworded, since they say that no such reply is sent: S-279 (301), S-280 (302 and 303), S-285 (307), S-286 (308): each with
  `Location`. S-277 and S-278 stay (no 300).
- S-008, S-010 and S-014 (no empty host, no userinfo in a URI we send): from "no reply contains a URI of ours" to R4 and `loc-host`.
- S-231, S-232, S-234 (conditions ignored on other replies): cite the redirect too. M-097, M-100 to M-103 (closing): cite R10.
- S-156 (TRACE stays 405) and the rows of RFC 9113 8.1 on a reply before the request ends: checked, reworded if needed.
- No new row and no change of counts expected.

## Port 80

tlsweb listens on one port, with TLS only. Sending `http://example.com/x` to `https://example.com/x` needs a second
listener without TLS. It shares nothing with the lines above except the idea, so it is its own decision (O10).

**What it would do.** Read one head (the http crate already reads and answers without TLS: `tls = false`, no HSTS, as
RFC 6797 7.2 wants), check the host name against the names of the file (unknown: 421, never a redirect to a name the
client made up), answer 308 (as Caddy) to `https://NAME[:server_port]` with the raw path and R12's query, and close.

**What it would change inside tlsweb.**

- *Start-up trace*: a second `socket`, three options, `bind`, `listen` and `epoll_ctl_add` in `Legal`; `Listening`, `Created`, `Polling`
  and `Run` take two listening descriptors instead of one, so every lemma that names `server` is touched (most of
  `tlsweb/proofs/Lib.antt`, 4,648 lines). Without a config line for it, the trace must be today's.
- *Event loop*: a third kind of descriptor in the loop of `main`, a plain accept, and two new stages of a connection (reading a head,
  writing the reply) next to the TLS ones, with their deadline (10 s). Its slots must be its own (for example 64): else anyone could
  fill the 256 places of the HTTPS side with idle connections on port 80.

**Or a second program.** The repository's plain server `web` has its own proved trace, 144 lines, and could learn to redirect
without touching tlsweb. But it serves one connection at a time with 3 s timeouts: a single idle client delays everyone. It would need its own loop.

**What ACME needs from port 80.** The HTTP-01 challenge is a plain GET of `/.well-known/acme-challenge/TOKEN` on port 80.
Today certbot can answer it alone on a free port 80. Once we listen there, it cannot, and our path filter answers 404 to
`/.well-known`. So a port 80 listener must come with one exception: a configured folder for those tokens, names of
letters, digits, `-` and `_` only. A server that gets its own certificates later would answer the
same path from memory. The TLS-ALPN-01 challenge needs only port 443, so that later work may not need port 80 at all.

**Until then** another program does it: `return 308 https://$host$request_uri;` in nginx, or Caddy's automatic redirect.
`docs/config.md` gets the nginx block. HSTS (one day) already keeps returning browsers on HTTPS.

## Phases

| Phase | What | Size | Done when |
|---|---|---|---|
| 1 | Config: `redirect` in the second pass, sites without `root`, refusals, `docs/config.md` | medium | `pconf`, `redir-conf-ok`, `redir-none`, `rootless-closed` |
| 2 | Pure part: matching, `Location`, query, R14's walk, the reply for both versions | large, mostly proof | headlines 1 to 3, `loc-*`, `redir-settles` |
| 3 | tlsweb: the new decision before the lookups, HTTP/1.1 and HTTP/2, content still arriving | medium | `redir-first`, `InOrder`, `H2Order`; both test files pass |
| 4 | Controls, conformance rows, the rig, `tools/release.sh`, four green workflows, one benchmark round | medium | every control refused, R18 measured |
| 5 | The folder 301 keeps its query (O9) | small | `loc-query` for it; a rig case with a query, the same as nginx |
| 6 | Port 80 (O10), only if wanted here | larger than phases 1 to 5 together | its own plan first |

Phase 2 follows 1; 3 needs both; 5 needs 2. `location` lines, a comparable piece without the PHP road,
were planned, built and tested within one day (MAPPINGS-PLAN.md).

## Decisions settled with the owner (2026-12-23)

O1 to O10, each decided as recommended: (a) in all ten.

- **O1. How a whole folder is written.**
  - (a) `/old/*` for the folder and all under it, `/old` for that address alone. Like Caddy, except that `/old` itself is included and `/older` is not.
  - (b) `/old` always means the folder too, like our `location` and nginx's.
  - *Recommended: (a).* The line shows what it does, and one address can be moved without its children.
- **O2. Does a final `/` count in a single address?**
  - (a) Yes: `/about` and `/about/` are two addresses, each with its line. As nginx and Caddy.
  - (b) No: one line covers both. Friendlier, but `redirect /about 301 /about/` becomes a loop and is refused.
  - *Recommended: (a).*
- **O3. What follows the `?` in the old address.**
  - (a) Kept, and added to the new address; a target that ends in `?` drops it. As nginx's `rewrite`.
  - (b) Dropped unless asked for.
  - *Recommended: (a).* It keeps campaign tags and page numbers.
- **O4. How long browsers remember a redirect.**
  - (a) We say nothing, as nginx and Caddy: browsers keep a 301 or 308 for a long time, and ask again each time for 302, 303, 307.
  - (b) `no-store`, as our own folder 301: always asked again, so a mistake is fixed at once, at one extra round trip per visit.
  - *Recommended: (a)*, with the advice to try with 302 first.
- **O5. Forms and other methods.**
  - (a) Redirect them all, except TRACE and CONNECT. As nginx's `return` and Caddy, which make no difference by method.
  - (b) Only GET and HEAD; a form sent to an old address goes on as if the line did not exist.
  - *Recommended: (a).*
- **O6. What wins when the address also exists.**
  - (a) The redirect, over files, folders, locations and PHP. Refused addresses (names that start with a dot) stay 404 even under `/*`. As nginx and Caddy, except for the dot names.
  - (b) The file; the redirect only for what is missing. Costs lookups, and a forgotten file silently turns a redirect off.
  - *Recommended: (a).*
- **O7. A site that only redirects.**
  - (a) `root` may be left out when the block has a `redirect /*` line.
  - (b) `root` stays required: an empty folder must exist for each old domain.
  - *Recommended: (a).*
- **O8. How many redirects.**
  - (a) Keep the 64 KiB file: about 1,000 lines. Measure 1,000 in phase 4.
  - (b) Raise the file to 1 MiB, about 15,000 lines, for shops that moved thousands of products. Each request to that site would walk
    the whole list, so it also wants a faster lookup and its proof: about one more phase of the size of phase 2.
  - *Recommended: (a) now, (b) when a real site needs it.*
- **O9. Our own redirect for a folder without its `/`** drops the query today (`/docs?x=1` goes to `/docs/`).
  - (a) Keep the query there too. nginx does (from its source; its documentation does not say).
  - (b) Leave it.
  - *Recommended: (a)*, as phase 5. It changes what every site answers, the live one included.
- **O10. Port 80.**
  - (a) Its own work, planned with the certificate question, soon after this; another program does it until then.
  - (b) In this work, as phase 6.
  - (c) Never: left to another program for good.
  - *Recommended: (a).* It is the largest piece, it touches the proofs of the event loop, and it is only complete with the challenge folder.

## New decisions

Found while building. Nothing waits on them; each has a recommendation.

- **O11. A large upload over HTTP/1.1 that gets an early reply** (a redirect, but also today's 413 and 411). *Settled 2026-12-23: (b), built; see Progress.*
  - (a) Leave it: the client may see a reset instead of the reply ("Large uploads" below).
  - (b) A lingering close, as nginx has: send the reply and close_notify, shut down our writing side, then read and drop what still comes, up to a
    limit (say 5 s without a byte, 30 s and 64 MiB in all), and close. Nothing dropped is kept or decrypted, so it costs a descriptor and a buffer.
    It adds a state to the event loop, so `Legal` and the bound on open connections change. That state must count against the connection limit, or clients
    could hold more connections than today.
  - *Recommended: (b), as its own work, after redirects*. It helps every early reply, and matters most for 413, where the user should learn why.
- **O12. Pipelined HTTP/1.1 requests on the road of PHP sites.** Several requests sent at once on one connection to a site with PHP, with several index names or with
  redirects are answered about one second apart (6 in 5.0 s): after a reply, what is already in the buffer waits for the next tick. It was so before this branch;
  a site without any of those answers them at once. Browsers do not pipeline.
  - (a) Leave it.
  - (b) After a reply, go round again at once when a whole request is already there.
  - *Recommended: (b)*, small, its own commit: a site gets slower for such clients by adding one `redirect` line. *Settled 2026-12-23: (b), built.*

## Large uploads

What a client sees when it uploads 1 MiB or 20 MiB to a redirected address, and to one that answers 413 (tlsweb in a container on the same host, 5 tries each):

| Client | Redirect | 413 |
|---|---|---|
| HTTP/1.1, curl | the reply or a reset, about as often | the same |
| HTTP/1.1, curl waiting for `100-continue` (its default from 1 MiB) | 20 MiB: always the reply; 1 MiB: the reply or a reset | the same |
| HTTP/1.1, a client that writes everything before it reads | nearly always a reset | the same |
| HTTP/1.1, Chromium, 7 MB (`fetch`, in the rig) | the reply in one run, a reset in the other; nginx: the reply | not tried |
| HTTP/2, Chromium, 7 MB | the reply, as nginx | not tried |
| HTTP/2, curl | always the reply, after at most 65535 bytes sent | the same |

So a redirect behaves as the 413 does. Browsers speak HTTP/2 to tlsweb, so this concerns other clients first. O11 has the remedy.

The table is from before O11 was built. Since then, of 16 clients that write 6 MiB before they read (8 redirected, 8 answered 413), all get the reply; the build
before lost all 16 (`tests/tlsweb_redirects.py`).

## Cost

2026-12-23, on the demos box (4 cores), one round of `rigs/php/bench/redirects.sh`: one core for the server, another for the client, 10 connections (HTTP/2: 10 streams each), 4 s
a line, TLS_AES_128_GCM_SHA256, no failed request. Requests per second, and the server's CPU per request; the first two are means of three, taken in turn:

| | HTTP/1.1 | HTTP/2 |
|---|---|---|
| main, a 1 KB file | 9,460 (130 µs) | 15,445 (80 µs) |
| this branch, no `redirect` line, the same file | 9,444 (129 µs) | 15,492 (80 µs) |
| 10 lines, the file | 9,099 (136 µs) | 14,410 (85 µs) |
| 10 lines, an address the last line redirects | 22,731 (54 µs) | 55,550 (22 µs) |
| 10 lines, a file of a site without any | 9,110 (134 µs) | 15,348 (82 µs) |
| 1,000 lines, the file | 7,200 (171 µs) | 13,630 (91 µs) |
| 1,000 lines, an address the last line redirects | 16,077 (76 µs) | 31,412 (40 µs) |
| 1,000 lines, a file of a site without any | 8,980 (133 µs) | 15,912 (79 µs) |

Without a `redirect` line there is no difference beyond the noise (the three runs of one build differ by up to 10 %). Ten lines cost nothing that shows. A thousand
cost each request of that site 10 to 40 µs of CPU, and nothing to the other sites; a redirect itself is cheaper than a file.

## Progress

- 2026-12-23: plan drafted.
- 2026-12-23: O1 to O10 settled with the owner, all as recommended; the coordinator agreed with R1 to R18.
- 2026-12-23: phases 1 to 3 built and proved over both protocols. Differences from the plan: no RST_STREAM after an early reply (R10); over HTTP/2 a request to another site
  of a file with redirects has its `Brief` made twice (R18: measured); a request whose stream the client already reset is dropped before its redirect is computed.
- 2026-12-23: phase 5: the folder 301 keeps its query. `site_req` gives the request line under an empty name after the fields, and `folder_loc` takes the query from
  there, or from `:path` over HTTP/2.
- 2026-12-23: phase 4: controls for every rule and headline, conformance rows, the rig. nginx's `return` and our `redirect` agree on all 16 redirected requests and on their two
  neighbours, over both protocols, and Chromium follows them on both servers, a POST at 303 and 308 and a 7 MB upload included. Cost measured, see above.
- 2026-12-23: phases 1 to 5 finished: the three verdicts and `tools/release.sh` pass, every new control is refused, the rig's 177 requests differ from nginx only as `known.py`
  allows, and Chromium passes every step over both protocols. Left: O11, O12 and port 80 (phase 6), each its own work.
- 2026-12-23: O11 and O12 built. O11: after close_notify a slot whose request may have content left stays in `writing bye []` and only reads; what it reads is dropped
  unopened (`deafened` in `specs/Lib.antt`, the one new move). It ends when the client closes, after 5 s without a byte, 30 s or 64 MiB, and counts among the 256
  slots. Our side is not shut down first, as planned: close_notify already says that nothing follows. O12: the loop does not wait for events while a parked
  request has not had its turn (`nap`); 6 requests at once took 5 s, now well under one.
