# Access rules, extra headers and a fair share of connections · draft of 23 December 2026

Three additions, over HTTP/1.1 and HTTP/2, held to the standard of the plans before (spec, code proved equal to it, theorems about the
spec, every system call in the order `tlsweb/specs/Lib.antt` allows):

1. `allow` and `deny` lines say who may ask for which addresses of a site.
2. `header` lines add fields to a site's replies, or change the few of ours that a site may want otherwise.
3. One visitor can no longer take all the places for connections.

They share a plan because the first and the third both rest on one fact that is not proved yet: that the address we hold is the one the kernel
gave (PHP-PLAN.md O15). Compression comes after, with its own plan. `.htaccess` is not read and will not be.
The owner settled O1 to O10 on 2026-12-23, each as recommended.

## What sites need

| Need | Line |
|---|---|
| The admin pages for one office only | `allow /wp-admin/* 203.0.113.0/24` and `allow /wp-login.php 203.0.113.0/24` |
| ... but the one address there that visitors' pages call | `allow /wp-admin/admin-ajax.php all` |
| A script nobody should reach | `deny /xmlrpc.php` |
| Folders that are not for browsers | `deny /administrator/logs/*` |
| A visitor who misbehaves | `deny /* 198.51.100.7` |
| A site being built | `allow /* 203.0.113.0/24` |
| Not shown inside another site's frame | `header X-Frame-Options SAMEORIGIN` |
| Browsers keep images, styles and scripts for a month | `header /wp-content/* Cache-Control max-age=2592000` |
| No script in an SVG image opened by itself (Joomla's `htaccess.txt` has this) | `header *.svg Content-Security-Policy script-src 'none'` |
| HTTPS remembered for a year | `header Strict-Transport-Security max-age=31536000` |

The caching line matters most for speed. Today every file goes out with `Cache-Control: no-cache`, so a browser asks again for each image, style and script on each
page. The answer is a small 304, but it is a round trip per file.

What the others do (their documentation, nginx's and Joomla's source, read 2026-12-23):

| | nginx | Caddy |
|---|---|---|
| Who may come in | `allow` and `deny` in a `location`; the first line that matches decides; 403 | matcher `remote_ip`, with `respond`, `abort` or another directive |
| Lines at two levels | an inner level with any line of its own forgets the outer ones | every matcher that applies |
| Extra fields | `add_header`: only on 200, 201, 204, 206 and redirects unless `always`; an inner level with a line forgets the outer ones; a field the application sent too goes out twice | `header`: sets, adds, removes, or gives a default (`?`) for a field that is absent |
| Password | `auth_basic` | `basic_auth` |
| Connections of one address | `limit_conn`, off unless configured, 503; over HTTP/2 each request counts as one | nothing built in found |
| All places taken | closes connections that wait between two requests, the oldest first | not looked at |

Not covered: rules on the query. Joomla's `htaccess.txt` refuses four patterns there (`base64_encode(...)`, `<script>`, `GLOBALS=`, `_REQUEST=`). They
guess at attacks, and a search for one of these words is refused too. Nor `wp-config.php.bak` and its like, `.env`, `.git`: always 404 already (`docs/config.md`).

## Decisions taken here

### Who may come in

- **A1. Syntax.** `allow PATH WHO...` and `deny PATH [WHO...]`, in the default site or a `host` block, any number, in any order.
  `PATH` is written as in `redirect` lines: `/x` for that address, `/x/*` for the folder and all under it, `/*` for the site, percent-encoding allowed, a `*`
  nowhere else. `WHO` is `all`, an IPv4 address, or a range `203.0.113.0/24` whose bits after the prefix are zero.
- **A2. Two kinds of line** (O1).
  - *Blocks*: `deny PATH WHO...`. Whoever is listed is refused there and below, whatever other lines say. Blocks add up.
  - *Keys*: `allow PATH WHO...`, or `deny PATH` alone, which lets nobody in. The most specific one that matches the address decides, as for
    redirects: the exact path, else the folder with the most segments. With none, everybody may come in.

  So the order of lines never matters, and a line for a folder keeps working when another is added for a page inside it. A path has at most one key.
- **A3. Every address the reply comes from is checked, not only the one asked for.** Otherwise a rule could be walked around:
  - `/xmlrpc.php/x` runs `/xmlrpc.php` (the rest is `PATH_INFO`): the rules of the script are checked too;
  - `/private/` sends `/private/index.html`: the rules of the index file are checked too;
  - an address that names nothing runs the `front` script: the rules of that script are checked too, so `deny /index.php` closes a WordPress site. `docs/config.md` says so.

  The path is compared decoded, in the segments that the file is then opened by (`path_map`), so `/%77p-admin/` is `/wp-admin/`. Two addresses that show the same file, through
  two `location` lines, need a line each.
- **A4. Order.** The checks every request passes (400, 417, 421), the path filter (404), the site's redirects, **then access**, then files and PHP. A redirect
  goes out to anyone, as in nginx, and shows only what the file says; where it leads has its own rules.
- **A5. A refusal is a 403** (O2), for every method, with `Cache-Control: no-store` and one constant line of text. For a refusal of the address asked for, nothing is
  opened and PHP-FPM is not contacted, so the reply is the same whether the file exists or not. When only the index file or the script is refused (A3), the lookups that
  found it have been made.
  Content that is still arriving is handled as for a redirect (REDIRECTS-PLAN.md R10, O11): the reply does not wait for it, and no `100 (Continue)` is sent.
- **A6. The visitor's address is the one of the connection.** `X-Forwarded-For` and `Forwarded` are never read: anyone can write them. Behind another proxy, every visitor
  has the proxy's address, and these rules cannot tell them apart; `docs/config.md` says so (O8).
- **A7. IPv4 only**, because tlsweb listens on IPv4 only. An IPv6 address is refused at start with that reason (O9).
- **A8. Refused at start**, with `rattle.conf:LINE: REASON` and exit code 27: a bad path, address or range, `all` next to an address, `deny PATH all` (write `deny PATH`), a second key for a
  path (compared decoded).
- **A9. Certificates are not affected.** `port80` answers certificate challenges and redirects before tlsweb is asked, and does not read these lines.

### Extra fields

- **H1. Syntax.** `header [WHERE] NAME VALUE`. `WHERE` is a path as in A1 or `*.EXT` (the last extension of the address asked for, without case); without it, the whole site.
  A name never starts with `/` or `*`, so there is no doubt. The value is the rest of the line, inner spaces kept, without quotes.
- **H2. Which line wins.** Lines with different names add up. For one name, the most specific `WHERE` wins: an exact path, `*.EXT`, the longest folder, the site. The same `WHERE` and
  name twice is refused. A field goes out once, never twice.
- **H3. Which replies.** Every reply of the site: files, 304, errors, 403, redirects, PHP's (O4). Not those made before the site is known (400, 421, 431). Three fields have their own rule:
  - `Cache-Control` takes the place of our `no-cache` on a file's 200, 206 and 304, and is never put on an error, a redirect or a reply from PHP. So a caching line over a
    folder that also holds scripts cannot make a private page cacheable;
  - `Strict-Transport-Security` replaces ours on every reply of the site. Whole site only, and the value must be `max-age=N`, then optionally `; includeSubDomains`, then `; preload`;
  - `X-Content-Type-Options` can only be `nosniff`: on files we send it already, and the line adds it to the other replies.
- **H4. When PHP sends the same field, PHP's stays** (O3), and ours is left out. The application knows the page: WordPress sets its own `X-Frame-Options` on the login page, and
  Joomla has a plugin for such fields. Names are compared without case. (`Strict-Transport-Security` from PHP is dropped today and still is.)
- **H5. Names that are refused**, because they describe the message itself or are ours: `Connection`, `Keep-Alive`, `Proxy-Connection`, `Transfer-Encoding`, `TE`, `Trailer`, `Upgrade`, `Content-Length`,
  `Content-Type`, `Content-Encoding`, `Content-Range`, `Accept-Ranges`, `Vary`, `ETag`, `Last-Modified`, `Date`, `Location`, `Allow`, `Status`, `Set-Cookie`, `WWW-Authenticate`, and `X-Accel-*`. A name is a
  token (RFC 9110 5.6.2); over HTTP/2 it is sent in lower case.
- **H6. Values** are printable ASCII, spaces and tabs. The names and values of a site are at most 8192 bytes together, so a file's reply still fits one HTTP/2 frame.
- **H7. No field is removed by a line.** The one people remove, `X-Powered-By`, is PHP's: `expose_php = Off` in php.ini.
- **H8. No default changes.** Without a `header` line, every reply is byte for byte today's.

### A fair share of connections

Each copy of tlsweb holds 256 connections. A request or a handshake must arrive within 30 s, and an idle connection is closed after 10 s. But one visitor who opens 256 connections and sends a small
valid request on each every few seconds, or an HTTP/2 PING, keeps them all, and everybody else is turned away.

- **C1. A limit per address** (O5): `connections_per_address N`, before the first `host` line, default 64, `0` for no limit. A new connection from an address that has `N` already is
  closed at once, before the TLS handshake, as one that finds no place today. The count is per copy: with four copies sharing the port, one address can have up to four times `N`.
- **C2. When all places are taken, the oldest idle connection makes room** (O6), as in nginx. Idle: the handshake is over, nothing is left to send, no request is being read or answered, no HTTP/2 stream
  is open. Oldest: the longest since its last request ended, so a PING does not make it young. It is closed as at its deadline (GOAWAY over HTTP/2, close_notify). A browser opens a new connection by itself. With
  no idle one, the new connection is closed, as today.
- **C3. What this does not stop**: many addresses at once. That is for a firewall or a provider in front.

### In the code

- **K1.** `allow`, `deny` and `header` lines are read by the second pass of the parser, into the options of a block (`Pb`), as `redirect` lines are.
- **K2.** A block with such lines is not `plain`, so its requests take the road of PHP and redirects: parked, `Brief`, `decide`. A new pure function `admits block peer segments`
  is asked after `redir` and before the lookups, and once more for the script or index file chosen.
- **K3.** One pure function, `dressed`, puts a site's fields into a list of fields. Each renderer of a site's replies calls it (files, errors, redirects, PHP; both versions), so H2 to H4 are
  stated once.
- **K4.** The caching line is what makes a site leave the short road for its files. Measured for redirects: 4% fewer requests per second for a 1 KB file over HTTP/1.1, 7% over HTTP/2
  (REDIRECTS-PLAN.md, "Cost"). A site without any of these lines pays nothing on its requests. The two new checks at accept are one walk over 256 slots per connection.

  Measured on 2026-12-23 with `rigs/php/bench/access.sh`: a 4-core virtual server, one core for tlsweb, a 1 KB file, 10 connections (10 streams each over HTTP/2), TLS_AES_128_GCM_SHA256, three rounds of 3 s in turn.
  "Before" is the build without these lines. The mean of the three rounds (the server's CPU per request beside it):

  | | HTTP/1.1 requests per second | HTTP/2 requests per second |
  |---|---|---|
  | before | 9182 (141 us) | 14779 (89 us) |
  | now, a site without lines | 9052 (144 us) | 14893 (89 us) |
  | one caching line | 8219 (159 us), 9 % fewer | 14447 (92 us), 3 % fewer |
  | six `header` and five access lines, as a WordPress site has | 7191 (185 us), 21 % fewer | 12818 (103 us), 14 % fewer |
  | 1,000 `deny` lines, one round | 6799 (194 us) | 11350 (118 us) |
  | a refused request on the site with eleven lines, one round | 17164 (74 us) | 41653 (31 us) |
  | a file of a site without lines, beside the one with eleven, one round | 8761 (144 us) | 15767 (85 us) |

  Without lines nothing changed that can be measured: rounds of the same build differ by up to 13 %. One of the three HTTP/1.1 rounds of the WordPress-like site was much slower than the other two; without it that site is 15 % below. So the cost is
  above the 4 to 7 % of redirects. It is some 3 to 40 microseconds per request, against a round trip for each file that a browser with the caching line no longer asks for. Where the time goes was not looked at; the lines that
  apply are copied for each request, which is the first place to look.

## What gets proved

| Name | Statement |
|---|---|
| the `ensures` of the new code | the code equals the spec: parser, ranges, matching, fields, the choice of a connection |
| `peer-kernel` | the address a connection holds, which the rules, the limit and `REMOTE_ADDR` use, is the one `accept4` gave (closes PHP-PLAN.md O15 for the visitor's address) |
| `shut-out` | headline 1: a visitor whom the rules refuse for an address gets no byte of its file, and PHP is not asked, over both protocols, whatever the bytes sent. The refusal is checked for the address asked for and for the script or index file behind it (A3) |
| `blocks-hold` | someone listed in a block is refused everywhere below its path, whatever other lines the file has |
| `key-longest`, `key-order` | the most specific key decides; the order of lines does not matter |
| `range-ok` | an address is in `a.b.c.d/n` exactly when its first `n` bits are those of the range |
| `no-lookup` | between a request refused by its own address and its 403 there is no `openat2` and no connection to PHP-FPM |
| `field-once` | headline 2: no field given by a line goes out twice in a reply |
| `field-safe` | no value holds CR, LF or NUL, and no line changes a field of H5: the framing of every reply is what it was |
| `cache-files` | a `Cache-Control` line changes only a file's 200, 206 and 304 |
| `php-wins` | a field PHP sent, other than those we drop today, goes out with PHP's value |
| `fair` | headline 3: in every state of the loop, at most `N` of the 256 connections have the same address |
| `room` | a connection closed to make room was idle, none was idle for longer, and nothing it was owed is lost |
| `lines-none` | a file without these lines: every reply is byte for byte what it was |

Changed: `InOrder` and `H2Order` have one more way to answer, a 403, only for a request the rules refuse, and the ways that open a file or ask PHP now also need the rules to let it in, so
they allow less than before. Conformance row M-094 ("load never ends an established connection") becomes "ends only an idle one, the oldest": RFC 9112 9.5 lets either side close an idle
connection at any time.

Not proved: that an address belongs to a person, or that a visitor has only one.

## Tests

- `tests/tlsweb_access.py` and `tests/h2_access.py`, each in its throwaway container with clients on several addresses of 127.0.0.0/8, both required in `release.sh`:
  - the lines of "What sites need"; ranges /0, /8, /24, /31, /32 and their edges; blocks with an exception below them;
  - the ways around: `/xmlrpc.php/x`, `/%78mlrpc.php`, `/x/../xmlrpc.php`, `//xmlrpc.php`, a folder and its index file, an absolute target, a `front` address, `X-Forwarded-For`, another method, `HEAD`;
  - a missing and an existing file behind a refusal: the same reply, but for the date; uploads of 16384 and 16385 bytes, 6 MiB, with `Expect`;
  - fields on every kind of reply of H3, PHP's own field kept, `Cache-Control` never on a script, a 404 or a 403, every name of H5 refused, a value that looks like a second line;
  - every refusal at start, with its line.
- `tests/tlsweb_share.py`: `N` and `N + 1` connections from one address while another is served; 256 idle ones and a new visitor; PINGs; a slow download that must survive while idle ones are closed; no idle one left.
- The rig: the WordPress and Joomla lines above on both sites, compared with nginx, and a browser through the admin pages, media library included.
- h2spec and the HTTP Garden with and without the lines.

## Negative controls

Each refused by proof. Access: the script not checked behind `PATH_INFO`; the index file not checked; a block lifted by a key below it; the shorter folder wins; `/wp-admins` taken by `/wp-admin/*`; the comparison before
decoding; one bit more or less in a range; the lookup before the rules; a 403 that says whether the file exists; the address read from a field. Fields: PHP's replaced; a field twice; `Cache-Control` on PHP's reply or a 404;
`Content-Length` accepted; a CR accepted; the size limit dropped. Connections: `N + 1` accepted; a busy one closed; the youngest idle one closed; close without close_notify. Spec controls for each headline.

## Phases

| Phase | What | Size | Done when |
|---|---|---|---|
| 1 | The address of a connection proved to be the kernel's (O15), the limit per address, room for a new visitor | medium, in the proofs of the event loop | `peer-kernel`, `fair`, `room` |
| 2 | Config: the three lines, refusals, `docs/config.md` | medium | the parser equals its spec |
| 3 | Access: pure part, then both protocols | medium | headline 1, `no-lookup`, `InOrder`, `H2Order` |
| 4 | Fields: pure part, then every renderer | medium, wide rather than deep | headline 2, `cache-files`, `php-wins`, `lines-none` |
| 5 | Controls, conformance rows, the rig, `tools/release.sh`, four green workflows, one benchmark round | medium | every control refused, K4 measured |

Phase 1 touches other files than 2 to 4 for the most part, and can run beside them in a second session. 3 and 4 need 2. Phase 1 is useful to the live site by itself.

## Decisions settled with the owner (2026-12-23)

O1 to O10, each decided as recommended: (a) in all ten.

- **O1. How lines combine.**
  - (a) As in A2: a `deny` that lists addresses always holds; else the most specific path decides; order never matters, as for redirects.
  - (b) As nginx inside one `location`: from top to bottom, the first line that matches decides. Known to nginx users, but moving a line can open a door.
  - *Recommended: (a).*
- **O2. What a refused visitor sees.**
  - (a) 403, "Forbidden", as nginx.
  - (b) 404, as if there were nothing. Hides that the address exists, but an owner locked out by a wrong range would look for a missing file.
  - *Recommended: (a).*
- **O3. PHP and a `header` line give the same field.**
  - (a) PHP's stays.
  - (b) The line's wins: one place for the whole site, but it can break pages that need their own value.
  - (c) Both go out, as nginx. Browsers treat the pair differently from field to field.
  - *Recommended: (a).*
- **O4. Which replies carry extra fields.**
  - (a) All of the site's, errors too, as Caddy.
  - (b) Only successes and redirects, as nginx without `always`. A known trap: error pages are left unprotected.
  - *Recommended: (a).*
- **O5. The limit per address.**
  - (a) 64 per copy unless configured. A browser needs one connection over HTTP/2 and about six over HTTP/1.1, so a whole office fits. Behind another proxy it must be raised or turned off: all
    visitors come from one address there.
  - (b) Off unless configured, as nginx.
  - *Recommended: (a)*: safe without reading the manual, and one line changes it.
- **O6. All places taken.**
  - (a) Close the oldest idle connection, as nginx.
  - (b) Turn the new visitor away, as today.
  - *Recommended: (a).*
- **O7. Name and password in front of a site** (`auth_basic`), often used for a site being built.
  - (a) Not now. `allow` by address covers part of it. A safe one needs a slow password hash, which would hold up everyone else in a server that does one thing at a time, and which has to be written and proved.
  - (b) In this plan, as a phase 6.
  - *Recommended: (a).*
- **O8. tlsweb behind another proxy or a CDN**: reading the visitor's address from what the proxy says.
  - (a) Not now: visitors reach tlsweb directly, and trusting a field needs a list of proxies to believe.
  - (b) Now, with a `trusted_proxy ADDRESS` line.
  - *Recommended: (a)*, until a site needs it.
- **O9. IPv6.** tlsweb listens on IPv4 only, so a visitor with only IPv6 cannot reach it unless something in front translates. Found while planning; it is not in the README's list of limits.
  - (a) Its own piece of work after compression, listed in the README now. The lines here then learn IPv6 ranges, and the limit counts a /64 as one visitor.
  - (b) Before this plan, so that rules are written once for both.
  - *Recommended: (a).* Hosts with an IPv4 address reach everybody today, and the syntax here leaves room for it.
- **O10. Caching of files without any line.**
  - (a) Keep `no-cache`: always right, one round trip per file. `docs/config.md` shows the caching lines for WordPress and Joomla.
  - (b) A default of some hours for images, styles and scripts. Faster without reading the manual, but a changed file is seen late.
  - *Recommended: (a).*

## Progress

- 2026-12-23: plan drafted; O1 to O10 settled with the owner, all as recommended. Phase 1 started.
- 2026-12-23: phase 1 done: `connections_per_address` (C1) and room for a new client (C2).
  - The loop's specification carries the client's address beside each slot. A step sets it when a connection joins, from the bytes `accept4` wrote, and no other step changes a live slot's.
  - `peer-kernel` (`tlsweb/proofs/Fair.antt`): a live slot's address is the one `accept4` gave with its descriptor, at a point of that very run. Left for phase 3: the same address in `Settled`,
    so that the rules and `REMOTE_ADDR` start at the system call too (PHP-PLAN.md O15).
  - `fair` (the same file): in every state of the loop, for every address, at most `N` live connections. A connection joins only below the limit, which is part of what a legal run is.
  - `room`: the contract of `spare`. The connection it ends was idle and none was idle for longer, no other slot changes, and afterwards a slot is free or none was idle (the clock must have answered).
  - The oldest idle connection ends before `accept4` is called, not after: an address at its limit then costs the others one idle connection, not one per try. An address whose own connection
    is the oldest replaces it.
  - Tested, not proved: that a PING does not make an HTTP/2 connection younger, and that the server makes room before it accepts.
  - `tests/tlsweb_share.py`, 20 checks. `tests/tlsweb_cost.py` now connects from eight addresses. 19 negative controls.
- 2026-12-23: phase 2 done: the three lines are read (`http/specs/Access.antt`, `http/specs/Extra.antt`), and the code equals its specification.
  - They have no effect yet, so tlsweb still refuses them at start as "not supported yet". `allow` and `deny` open with phase 3, `header` with phase 4, each with its part of `docs/config.md`:
    a `deny` that is taken and does nothing would be worse than none.
  - `rules-conf-ok` (`http/proofs/Lines.antt`): in every site of an accepted file the paths are safe, no range has a bit after its prefix, no path has two keys, every field is a token
    that is not the server's, with a printable value, given once for one place, and all fit in 8192 bytes. Worked examples beside it.
  - Decided while writing:
    - the final `/` of a path says nothing here: `deny /x` also refuses `/x/`, and the two are the same key. For redirects they differ, but a rule that `/x/` walks around would be a trap;
    - an octet with a zero before it (`010.0.0.1`) is refused: some programs read it as octal;
    - `header NAME` and `header /* NAME` are the same place;
    - an extension is letters and digits, and `*.svg` and `*.SVG` are the same;
    - each field counts 8 bytes more than its name and value towards H6's 8192, which is what it costs at most on the wire, so that many tiny fields cannot outgrow a frame.
  - `tests/access_lines.py`: 202 good and bad lines, run on a build that takes them; it joins the suites with phase 3. 28 negative controls.
- 2026-12-23: phase 3 done: `allow` and `deny` lines take effect over both protocols, and `docs/config.md` describes them.
  - The address `accept4` gave runs through the whole specification: a connection carries it beside its descriptor, and the decision, the 403 and `REMOTE_ADDR` all use that one. This closes PHP-PLAN.md O15 for the
    visitor's address.
  - `shut-out` (`tlsweb/proofs/Access.antt`): over HTTP/1.1, on a whole connection, the reply to each request that the lines refuse is exactly the server's 403 (`shut-out-h1`). Over HTTP/2, a step that ends such a
    request gives that 403 after one reading of the clock, unless the client reset the stream (`shut-out-h2`).
  - `no-lookup`: for such a request the model has no `openat2`, no file read and no connection to PHP-FPM. To state it, the ways to answer with a file now also need that no line is about the request, so they allow less than before.
  - `source-open`: whatever is answered with a file, with PHP or with 405 and 204, the lines let the client have both the address it asked for and the script or index file behind it. `source-shut`: when they do not, it is the 403.
  - `blocks-hold`, `key-longest`, `key-order` and the ranges (`range-in`, `range-of`) are in `http/proofs/Access.antt`. `key-order` needs that no path has two keys, which the parser checks.
  - Tested, not proved: that a refused request with content still arriving gets no `100 (Continue)`.
  - `tests/tlsweb_access.py` (208 checks), `tests/h2_access.py` (223), `tests/tlsweb_access_lines.py` (98). All three are required in `release.sh`. 41 negative controls.
  - Three older controls no longer matched the code after a fix of the same day, so the full run on main failed on them (none survived). They are repaired, and `tools/controls-stale.py` now finds such lines on the branch.
- 2026-12-23: phase 4 done: `header` lines take effect on every kind of reply over both protocols, PHP's included, and `docs/config.md` describes them.
  - Which lines count and what they do to a reply is in `http/specs/Dress.antt`; the code (`http/src/dress.rt`) equals it. The site's lines are chosen once, from the address asked for, and stay with the request until its reply.
  - `http/proofs/Dress.antt`: `closest-wins` and `one-line` (one line for each name, the most specific), `field-once` (no line makes a field appear twice), `php-wins` (a field PHP sent stays as it is), `cache-files` (a caching
    line changes nothing but a file's 200, 206 and 304), `field-safe` (the reply stays well formed: names are tokens, values have no CR or LF), `lines-none` (without lines, today's reply).
  - `tlsweb/proofs/Headers.antt`: `to-lines` and `reply-lines` over HTTP/1.1, `stream-lines` over HTTP/2: while PHP works, a request keeps the lines of its own address, so a 502 or PHP's head goes out with those.
  - Accepted: a request refused before its site's lines are read (400, 421, a path with `..`) carries none. Over HTTP/2, a redirect to an address of some 7,000 bytes or more on a site with nearly 8192 bytes of lines does not fit
    one HEADERS frame: that stream is reset with INTERNAL_ERROR, and the connection goes on.
  - `tests/tlsweb_headers.py` (238 checks) and `tests/h2_headers.py` (85) compare each reply with the same site's without the lines, in two orders of the lines, with h2spec against a site that has them. `tests/tlsweb_access_lines.py`
    now has the `header` lines too (202). 60 negative controls.
  - Left for phase 5: what the longer road costs a site's files (K4).
- 2026-12-23: phase 5 done, and with it this plan.
  - Conformance (`conformance/requirements.md`): no new row and no change of counts. The rows on repeated fields and on what a file's 206 and 304 say cite `field-once` and `cache-files`; those on the text of a value claim the server's own values only. M-094 was
    reworded with phase 1.
  - The rig has lines of all three kinds on both sites, and nginx the same rules (`rigs/php/slot/php.conf`, `rigs/php/nginx/conf.d/`): 190 requests
    over each protocol differ only as `known.py` allows, HTTP/1.1 and HTTP/2 agree, and Chromium logs in, publishes and uploads on both sites, over both protocols.
  - nginx's `add_header ... always` puts each field twice on its 416, the caching one included. It also needs a `map` for each field to leave PHP's own alone, and to cache files only.
  - K4 measured, see above.
  - Not done as planned: the HTTP Garden with these lines. It compares request parsers, on a server without a config file, so lines cannot be given to it. h2spec does run with them (`tests/h2_access.py`, `tests/h2_headers.py`).
