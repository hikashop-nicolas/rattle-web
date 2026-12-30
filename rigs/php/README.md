# PHP rig: WordPress and Joomla behind two front servers

A throwaway Docker rig and a differential test. Real WordPress and Joomla sites run on one
PHP-FPM; several front servers share the same docroots and the same FPM socket. `compare.py`
sends the same requests to two fronts and reports every difference in status, headers and
body, after normalising what legitimately changes between runs.

Two fronts are nginx, a third is nginx broken on purpose, and the slot runs tlsweb, the server of this
repository. `./rig.sh accept` is the acceptance test of PHP-PLAN.md (phase P7): both CMSs must behave the
same through tlsweb as through nginx, except for the differences listed in `known.py`. It is not part of
`release.sh`, but `../../tools/site-test.sh` runs it on the binary that `release.sh` built, and no release or deploy goes out
without it (`../../tools/ready.sh`, WORKING.md).

## Needs

Docker with Compose v2, Python 3.9 or later, curl. Host ports 18451 to 18455 on 127.0.0.1.
Nothing is installed on the host outside this folder: `./rig.sh up` makes `.venv/` (git-ignored)
with the HTTP/2 client `compare.py` uses, the pure-Python `h2` 4.3.0, `hpack` 4.1.0 and
`hyperframe` 6.1.0, pinned by SHA-256 in `requirements.txt`. HTTP/1.1 needs only the standard
library; `compare.py` reruns itself under `.venv` when it exists. The browser check needs Node 22 or later and
fetches `playwright-core` (pinned in `browser/package-lock.json`) and its headless Chromium.

## Commands

Run them from `rigs/php/`.

| Command | What it does |
|---|---|
| `./rig.sh up` | From nothing: writes `.env`, builds the FPM image, starts everything, installs and seeds both sites, checks the seed, takes a snapshot. A few minutes the first time (image build and downloads). Run again, it only restarts what is missing. tlsweb goes in the slot when `../../out/tlsweb` (made by `../../tools/tlswebverdict.sh`) or `TLSWEB=path` exists. |
| `./compare.py FRONT_A FRONT_B` | The differential test. FRONT is `nginx-a`, `nginx-b`, `nginx-broken`, `slot`, `slot6` or `HOST:PORT`, optionally with `@h1` or `@h2`. |
| `./rig.sh selftest` | `nginx-a` against `nginx-b` over HTTP/1.1 and HTTP/2, and each against itself h1 against h2, must give no difference; `nginx-a` against `nginx-broken` must give some over each protocol. |
| `./rig.sh accept` | `./compare.py --proto both nginx-a slot`, then the same with `--gzip`: the acceptance test, some 4 minutes. |
| `./rig.sh accept6` | The same against tlsweb over IPv6: `slot6` is a relay that connects to the slot's IPv6 address, some 2 minutes. |
| `./rig.sh browser FRONT [--proto h1\|h2]` | A real Chromium uses both sites through FRONT. See "In a browser". |
| `./rig.sh slot nginx` / `slot tlsweb [CONF]` / `slot stop` | (Re)starts the slot front: the reference nginx, or `../../out/tlsweb` (or `TLSWEB=path`) with `slot/php.conf` or CONF. See "The slot". |
| `./rig.sh reset` | Back to the seeded snapshot (both databases and every folder PHP writes to). `compare.py` does it before each front. |
| `./rig.sh status` | The containers. |
| `./rig.sh down` | Removes containers and volumes. `down --all` also deletes `.env`. |

`compare.py` options:

- `--proto h1|h2|both` (default `h1`). `both` runs each front over each protocol and makes four
  comparisons: A against B over HTTP/1.1, the same over HTTP/2, and A's and B's own HTTP/1.1
  against their HTTP/2. `nginx-a@h1 nginx-a@h2` compares one front across protocols only.
- `--set all|static` (default `all`): the full list, or the static-only subset (see "The slot").
- `--gzip`: every request accepts gzip, as a browser's does. A compressed reply is unpacked by Python's zlib (one that is
  cut short, or has other bytes after it, is an error) and its content compared. Both fronts compress: `compress on` in `slot/php.conf`,
  `gzip on` with the same types in `nginx/conf.d/access.conf`. The summary says how many replies were compressed and how much they shrank.
- `--host-as FRONT=NAME`: send NAME as `Host` (HTTP/1.1) or `:authority` (HTTP/2) to that front,
  SNI unchanged. Only for a server that does not know the sites' names, such as tlsweb with `slot/static.conf`.
- `--only 'wp/*'` (an fnmatch pattern on case names), `--no-reset`, `--out DIR`,
  `--max-diff-lines N`.

## What is in the rig

| Service | Image | Role |
|---|---|---|
| `db` | `mariadb:11.8` by digest | Databases `wp` and `joomla`, user `rig` |
| `fpm` | `php:8.4-fpm` by digest, plus gd, mysqli, pdo_mysql, zip, intl, exif, opcache | Runs both sites; listens on `/run/fpm/php-fpm.sock` only |
| `nginx-a`, `nginx-b` | `nginx:1.29-alpine` by digest | Two identical reference fronts, ports 18451 and 18452 |
| `nginx-broken` | the same | The reference config without its `try_files` fallback, port 18453 |
| `front` (profile `slot`) | `SLOT_IMAGE`, nginx or tlsweb | The slot for a second front server, port 18454 |

WordPress 7.2, Joomla 6.2.2 and wp-cli 3.0.1 are fetched at image build time and checked
against their SHA-256 (`fpm/Dockerfile`). PHP-FPM sits on an internal network that reaches
the database only: no update checks, no outbound mail (`sendmail_path = /bin/true`), WP-Cron
off. The fronts need no network to PHP: they reach FPM through the socket in the shared
`fpmsock` volume and read the code from the `sites` volume, mounted read-only.

Every front serves HTTPS (TLS 1.3, HTTP/1.1 and HTTP/2 by ALPN, a self-signed certificate made
at `up`) for two names,
`wp.localhost` and `joomla.localhost`. The sites' own URLs are `https://wp.localhost/` and
`https://joomla.localhost/`, without a port, so a reply does not depend on which host port it
came through: `compare.py` connects to 127.0.0.1 and the front's port and sends the site's
name in SNI and `Host`. To look at a site in a browser:
`curl -k --resolve wp.localhost:18451:127.0.0.1 https://wp.localhost:18451/`.

### Seeded content

WordPress (`seed/wordpress.sh`, wp-cli): pretty permalinks (`/%postname%/`), categories News
and Guides, tags Alpha and Beta, six published posts with fixed 2024 dates (three per page, so
there is a page 2), a password-protected post, a draft and a post scheduled for 2099, pages
About, About/Team and Contact, an uploaded image as the first post's featured image, two
approved comments. An application password for the REST API is made at `up`.

Joomla (`seed/joomla-install.sh` with Joomla's CLI installer, then `seed/joomla_seed.py`
through the Web Services API): search-engine-friendly URLs without `index.php`, categories
News and Guides, tags, articles with fixed dates, one for registered users only, one
unpublished, one scheduled for 2099, an image uploaded through the media API, menu items News
(category blog), Guides (category list) and About (single article). Basic authentication for
the API is on; the popular-articles admin module is off (it orders equal hit counts at random).

`seed/check_seed.py` then checks on `nginx-a` that public content is shown and that drafts,
scheduled posts and protected content are not, anonymously: pages, feeds, search and REST.

### Passwords

`rig.sh up` writes random passwords to `.env` (git-ignored, mode 600): the database, both
admin accounts (user `admin`), the protected post, the WordPress application password. They
exist only for these local throwaway sites. Nothing prints them, and `compare.py` replaces any
`.env` value with `<secret:NAME>` before writing a report.

## The requests (cases.py)

194 requests, run in order on each front, each on a new TLS connection, over HTTP/1.1 or HTTP/2
(one stream per connection, ALPN `h2` required), with a cookie jar per site (cookies sent to
every path of the site):

- anonymous GET and HEAD of home, posts, pages, child pages, categories, tags, archives,
  authors, search, page 2, RSS and Atom feeds, sitemaps, robots.txt, percent-encoded paths,
  dot segments, PATH_INFO (`/index.php/...`), a query string with encoded characters;
- a feed asked for again with its own tag (304), and a page asked for by another site, with and without cookies;
- redirects: `?p=ID` to the permalink, a missing trailing slash (by WordPress, and by the front
  for a directory such as `/wp-admin`), `/index.php` to `/` in Joomla, admin pages to login;
- configured redirects, the same in `nginx/conf.d/` and `slot/php.conf`: `www` to the main name, a whole old name to one page, old posts,
  folders and scripts, with and without a query, POSTs at 303 and 308, and their neighbours, which go to the CMS;
- access rules and extra fields, the same on both: files, a script and folders refused, by GET, HEAD and POST and percent-encoded, their neighbours, security fields on every reply,
  a month of caching for the files of `/wp-content/`, `/wp-includes/`, `/media/` and `/images/`, a policy for `*.svg`;
- 404s through the CMS (unknown pages, a missing upload) and from the front (a missing `.php`);
- what must stay hidden: draft, scheduled and protected posts by URL, by id and by REST;
  the password form, then the form POST and the unlocked post;
- static files the front serves itself: GET, HEAD, a percent-encoded file name, `If-None-Match` and `If-Modified-Since`
  (304, with that front's own ETag and Last-Modified), ranges (first bytes, suffix, `If-Range`,
  unsatisfiable 416), an uploaded image and a range of it;
- WordPress REST: index, lists, `?rest_route=`, OPTIONS, anonymous POST (401), then with the
  application password (Authorization header): GET drafts, POST, PUT, DELETE a post, a bad JSON
  body (400), a 360 KB raw image upload (POST /wp-json/wp/v2/media); XML-RPC and admin-ajax POSTs;
- a comment POST and the redirected page as its author sees it;
- an admin session: login POST (bad, then good), dashboard, post list, block editor, media,
  comments, settings, a draft preview, a 180 KB multipart upload through the media form, logout;
- Joomla Web Services: anonymous (401), list articles (`/api/index.php/v1/...` and
  `/api/v1/...`), categories, POST, PATCH, trash, DELETE an article, a 480 KB base64 image
  upload through the media API, then the uploaded file;
- a Joomla admin session: login form and POST with the CSRF token, dashboard, articles,
  categories, menu items, media manager and its JSON API, logout.

Each case may carry an expected status. A wrong status on either front is reported as an
expectation failure, so a case that is broken the same way on both fronts is still seen.

## Normalisation

Before comparing, each front's replies are normalised for what differs from run to run:

- headers not compared: `Date`, `Server`, `Connection`, `Keep-Alive`, `Transfer-Encoding`,
  `Content-Length` (framing: the body itself is compared), `Strict-Transport-Security`, `Alt-Svc`.
  `ETag` is compared for presence and for being weak (its format is the front's), `Vary` in any order. `Content-Type` is not
  compared on a 204 (no content: nginx sends one over HTTP/1.1, not over HTTP/2). `Location` is
  resolved against the request URL first, so `/wp-admin/` equals `https://wp.localhost/wp-admin/`
  (tlsweb writes the relative form). `Max-Age` in `Set-Cookie` is rounded to the minute
  (WordPress derives it from an expiry time, one second off when the clock ticks between).
  Every other header is compared, value by value, per name;
- random values learned from the run, then replaced everywhere in it by numbered placeholders
  in order of appearance (`<cookie3>`, `<wpnonce12>`): cookie values of 12 characters or more,
  WordPress nonces (hidden fields, URLs, JSON nonce objects), Joomla CSRF tokens, the comment
  moderation hash, Joomla WebAuthn element ids. Numbered placeholders keep structure: the same
  token used in two places must match in both runs;
- times within 400 days of the run (RFC 1123, cookie dates, ISO 8601, the WordPress and Joomla
  date formats, Unix seconds, "5 mins ago") become `<NOW>`. Seeded content is dated 2024 and
  2099, so its dates are still compared;
- character references (`&#109;`) are decoded: WordPress encodes e-mail addresses at random;
- Joomla's schema.org `userInteractionCount` becomes `<hits>`: from the same snapshot, the same
  request shows 1 or 2 on either protocol and either front. Visible hit counts stay compared;
- bodies the front server writes itself (its 304, 416, directory redirect and missing-file
  pages) are not compared, only status and headers; binary bodies are compared by length and
  SHA-256.

Both fronts start from the same snapshot, so ids, counters and hits match.

## Output

`out/compare-<time>-<A>-vs-<B>[-<proto>][-<set>]/` (git-ignored):

- `summary.txt`: per comparison, counts, then two INFO lines that are reported and never
  counted as differences (`strict-transport-security`: present, absent or on some, with the
  count of replies; `etag format`: the first static file's ETag with its hex runs masked, such as
  `"<8 hex>-<4 hex>"` for nginx and `"<4 hex>-<8 hex>-<8 hex>"` for tlsweb), a FIELDS line (each
  header that differs and in how many cases), then one line per differing case (`DIFF name:
  status 200 vs 404; headers link, x-powered-by; body`) and per expectation failure;
- `diff.txt`: a unified diff of the normalised status, headers and body for each differing case;
- `<front>@<proto>/`: every normalised reply of that run, one file per case, numbered in order.

The exit status is 0 only when no comparison differs and every expectation holds. Between tlsweb and
another front, a case whose differences are all in `known.py` counts apart ("with only known differences"),
with a KNOWN line per rule; anything else in the same case is still a DIFF. A rule that no case needed is a
STALE line and a failure, so the list cannot outlive its reasons.

## HTTP/1.1 against HTTP/2

What legitimately differs between the protocols, and how the comparison treats it:

- HTTP/2 has no reason phrase and no `Connection`, `Keep-Alive` or `Transfer-Encoding` (RFC 9113
  8.2.2): reason phrases are never compared, those fields are ignored;
- field names are lowercase in HTTP/2: names are compared without case, as in HTTP/1.1;
- the request carries `:authority` instead of `Host`; PHP sees `HTTP_HOST` either way, and
  `SERVER_PROTOCOL` is `HTTP/2.0` (no page of either CMS prints it);
- nginx sends `Content-Type` on Joomla's 204 (API DELETE) over HTTP/1.1 and not over HTTP/2:
  ignored on every 204.

Nothing else differs, on nginx or on tlsweb: with these rules each front gives the same replies, case by
case, over both protocols (`slot@h1 vs slot@h2` is 0 with no known difference allowed).

## Self-test (2026-12-21)

From `./rig.sh down` then `./rig.sh up` (6 minutes, image cached) and `./rig.sh selftest`:

- `nginx-a` against `nginx-b`, `--proto both`: 158 requests, 0 differ, 0 expectation failures
  over HTTP/1.1, the same over HTTP/2, and 0 for `nginx-a@h1` against `nginx-a@h2` and
  `nginx-b@h1` against `nginx-b@h2`.
- `nginx-a` against `nginx-broken`: 89 differ, 64 expectation failures over HTTP/1.1, and the
  same 89 and 64 over HTTP/2: every pretty
  permalink, feed, sitemap and `/wp-json/` route is a 404 from nginx, the REST and API writes
  fail, and the comment, login, admin and upload flows break where they follow such a URL.

## The slot and rattle-web

`./rig.sh slot tlsweb [CONF]` (and `up`, when the binary exists) puts tlsweb built from this repository in the
`front` service: `slot/tlsweb.yaml` is a compose file layered on `compose.yaml` that runs `../../out/tlsweb`
(made by `../../tools/tlswebverdict.sh`, or any binary given as `TLSWEB=path`) from a pinned
`debian:bookworm-slim` as user 65534, read-only, without capabilities, with CONF as
`/config/rattle.conf`, listening on 8443 (`SLOT_PORT=8443`, mapped to 18454). `./rig.sh slot nginx`
puts the reference nginx back, `./rig.sh slot stop` removes it, `./rig.sh down` removes it too. A
local variant can still go in a git-ignored `compose.override.yaml`. What tlsweb gets:

- the docroots at the same paths as in PHP-FPM: `/srv/wordpress`, `/srv/joomla` (read-only).
  `SCRIPT_FILENAME` is a path in FPM's filesystem, so the paths must be equal (PHP-PLAN.md D2);
- the FPM socket at `/run/fpm/php-fpm.sock` (one connection per request);
- `/certs` with `fullchain.pem` and `privkey.pem` (a P-256 key) for `wp.localhost` and
  `joomla.localhost` (no ticket key file, which tlsweb accepts).

### slot/php.conf

The two nginx files in `nginx/conf.d/`, said in `rattle.conf` (docs/config.md):

| nginx | tlsweb |
|---|---|
| `server_name`, `root`, `index`, `client_max_body_size 8m` | `host`, `root`, `index`, `body_max 8m` |
| `location / { try_files $uri $uri/ /index.php?$args; }` | `front / /index.php` |
| Joomla's `location /api/ { try_files ... /api/index.php?$args; }` | `front /api /api/index.php` |
| `deny all`, `allow RANGE; deny all` in a `location` | `deny PATH`, `allow PATH RANGE` |
| `add_header` with a `map` per field (`conf.d/access.conf`), so that PHP's own field stays and only files are cached | `header [WHERE] NAME VALUE` |
| the `location ~ [^/]\.php(/\|$)` block | `php /run/fpm/php-fpm.sock` |
| `location = /old { return 301 /new; }`, a `server` with one `return` | `redirect /old 301 /new`, a `host` without `root` and `redirect /* 301 https://NAME/*` |
| `gzip on`, `gzip_vary on`, `gzip_types ...` | `compress on` |
| nothing: nginx runs a `.php` wherever it lies | `static /wp-content/uploads`, `static /images`: never PHP in an upload folder |

`server_port 443` is the port in the sites' addresses. The default site (`localhost`) has an empty folder as its
root: a site without a `php` line would send `.php` files as they are.

## What works, and what differs

The state on 2026-12-24, WordPress 7.2 and Joomla 6.2.2 on PHP 8.4. **Both sites work behind tlsweb over HTTP/1.1
and HTTP/2, for visitors and in the admin.** Links with a raw `[` or `]` in their query, which both admins have,
work since O20 (PHP-PLAN.md).

`./rig.sh accept`: 194 requests over each protocol. Without `Accept-Encoding` 102 replies are the same as nginx's and 92 differ only
as `known.py` allows; with `--gzip` 100 and 94. `slot@h1 vs slot@h2` is 0 in both.

| Rule | Cases | What differs, and why |
|---|---|---|
| `file-headers` | 26 | tlsweb's files have `X-Content-Type-Options: nosniff`, and `Cache-Control: no-cache` where no `header` line says otherwise; nginx sends neither (STATIC-PLAN.md D6) |
| `js-type` | 1 | `text/javascript; charset=utf-8`, where nginx says `application/javascript` |
| `denied-pages` | 9 | each server's own short 403 (ACCESS-PLAN.md A5) |
| `lines-416` (without `--gzip`) | 2 | nginx sends every field of `add_header` twice on its 416, the caching one too; tlsweb sends its own once |
| `css-charset`, `html-charset` | 17 | `; charset=utf-8` on text files (STATIC-PLAN.md D6) |
| `not-modified` | 4 | a 304 has `Cache-Control` and no `Last-Modified`, which is optional there (RFC 9110 15.4.5) |
| `own-pages` | 7 | the server's own 301, 404 and 416: `text/plain` and `no-store` |
| `moved-pages` | 16 | the server's own short page of a configured redirect: `text/plain` (REDIRECTS-PLAN.md R13) |
| `dot-segments` | 1 | `/wp-includes/../readme.html` is a 404 (settled; browsers resolve dot segments themselves) |
| `static-prefix-404` | 1 | a missing file in an upload folder is the server's own short 404, not the theme's page (PHP-PLAN.md D5) |
| `other-status` | 27 | nginx compresses replies of status 200, 403 and 404, tlsweb PHP's of every status but 204, 205 and 304, and names `Vary` on them |
| `own-page-vary` | 4 | tlsweb's own short pages are never compressed (COMPRESSION-PLAN.md Z5) |
| `not-modified-vary` | 4 | a 304 has the `Vary` and the tag of the 200 it stands for (RFC 9110 15.4.5); nginx leaves `Vary` out |
| `ranges` (`--gzip`) | 6 | a part of a file is sent as a part, uncompressed; nginx sends the whole file compressed (Z3) |
| `if-range-weak` (`--gzip`) | 2 | the weak tag of a compressed reply fails in `If-Range` on both; tlsweb then sends the whole file uncompressed |
| `feed-tag` (`--gzip`) | 1 | WordPress gets its own tag back and answers 304; behind nginx it sends the feed again (O7) |
| `cross-site` (`--gzip`) | 1 | a page that another site asks for with the visitor's cookies is not compressed (Z11) |
| `server-software` | 1 | WordPress's permalink settings page: see "Needed by the applications" |

Not in the list of requests, seen by hand: a folder without an index is 404 (nginx 403), `//about/` is 404 (WordPress
would redirect it; an empty segment is refused, STATIC-PLAN.md D3), and a request head over 8 KB
is 431 over both protocols, where nginx still takes 9 KB of cookies over HTTP/2 (over HTTP/1.1 it refuses them too).

### In a browser

`./rig.sh browser slot` starts a headless Chromium (`browser/browser.mjs`) that uses both sites as an editor would,
then puts the rig back to its snapshot. On WordPress: home, post and picture, a missing slash, the 404 page,
login, a post written and published in the block editor then edited, a 1.4 MB picture uploaded in the media library
and its thumbnails, the published post, the REST API with an application password, logout. On Joomla: the same with an
article (TinyMCE), the media manager and the Web Services API at both addresses. It also follows the configured redirects, with a POST
at 303 and 308 and an upload of 7 MB. Any reply of 400 or more, failed
request or script error that a step does not expect is a failure.

On 2026-12-24 every step passes on the slot, with `compress on`, as it did on 2026-12-23 on `nginx-a` and on the slot, over both protocols (over HTTP/1.1 the slot may reset the 7 MB upload to a redirected address, REDIRECTS-PLAN.md O11). Before O20
two failed there: WordPress's Detach link in the media list (`upload.php?...&media[]=15`) and the counters of Joomla's
category list (`?option=com_content&filter[category_id]=2`).

### Needed by the applications

What the two applications use on nginx or Apache and tlsweb does not have. None stops the sites above from working.

| Need | WordPress | Joomla |
|---|---|---|
| Port 80 to HTTPS (tlsweb listens on one port, TLS only; `www` and old addresses are `redirect` lines) | yes | yes |
| `.htaccess` | never read: rewrite rules and plugins' protections written there do nothing | the same |
| `SERVER_SOFTWARE` it knows | with `rattle-web`, the ready-made choices of the permalink settings get an `/index.php/` prefix; a custom structure (`/%postname%/`) works, or the filter `got_url_rewrite` returning true | only shown in the system information |

## Benchmark

`bench/pack.sh DIR NEW_TLSWEB [OLD_TLSWEB]` packs the seeded WordPress site and the binaries from the running rig;
`bench/bench.sh DIR php|static|all|pages` runs on another machine with Docker and 4 cores (never on the development Mac), in
throwaway containers on a private network without a published port, and removes them. DIR holds the rig's throwaway
passwords: delete it afterwards. The images it pulls stay until removed by hand.

2026-12-22, a 4-core virtual server (Haswell), one round, 27 s each after a 2 s warm-up. The front server has one core and one
worker, the same 8 PHP-FPM workers have two cores, the client one; 8 requests at a time; TLS_AES_128_GCM_SHA256; no failed request:

| | nginx h1 | tlsweb h1 | nginx h2 | tlsweb h2 |
|---|---|---|---|---|
| a one-line script, requests per second | 8774 | 8012 | 9889 | 9712 |
| mean time | 0.91 ms | 1.00 ms | 0.78 ms | 0.80 ms |
| CPU of the front server per request | 0.11 ms | 0.12 ms | 0.09 ms | 0.10 ms |
| WordPress's home page, requests per second | 27.5 | 26.7 | 26.7 | 26.6 |
| mean time | 291 ms | 301 ms | 299 ms | 303 ms |
| CPU of the front server per request | 1.8 ms | 7.8 ms | 1.6 ms | 8.0 ms |

PHP decides the time of a WordPress page, so both fronts give the same within 3 %; tlsweb uses about 4 to 5 times nginx's CPU
to send it. The CPU figures include the warm-up's requests, so they are a little high, for both alike.

**How long visitors wait.** `bench/bench.sh DIR pages` times every request and gives the median and the slowest 5 % and 1 %. 25 December 2026, version 0.1.0, same machine
and limits, HTTP/2 unless said, two rounds with the fronts alternating (both shown), 15 to 20 s for a page and 5 to 12 s for the rest, milliseconds:

| | nginx: median | p95 | p99 | tlsweb: median | p95 | p99 |
|---|---|---|---|---|---|---|
| WordPress's home page, 1 visitor | 74, 77 | 142, 141 | 208, 154 | 81, 83 | 149, 151 | 195, 159 |
| the same, 8 visitors | 293, 263 | 476, 408 | 518, 429 | 273, 279 | 403, 413 | 506, 466 |
| the same, 8 visitors, HTTP/1.1 | 277, 282 | 428, 421 | 525, 468 | 292, 283 | 435, 408 | 524, 452 |
| the same, 32 visitors | 1101, 1132 | 1311, 1374 | 1403, 1467 | 1110, 1123 | 1332, 1319 | 1420, 1425 |
| a one-line script, 8 visitors | 0.89, 0.89 | 1.4, 1.4 | 3.3, 2.0 | 0.78, 0.75 | 1.3, 1.2 | 2.3, 2.4 |
| a 59 KB file, 1 visitor | 0.18, 0.22 | 0.29, 0.34 | 0.59, 0.55 | 1.8, 1.9 | 3.1, 2.9 | 4.4, 3.4 |
| a 59 KB file, 32 visitors | 5.8, 5.8 | 6.6, 7.9 | 8.7, 10 | 57, 56 | 74, 72 | 104, 87 |
| a 59 KB file, 100 a second, while 8 visitors load pages | 0.85, 0.88 | 3.0, 3.1 | 6.4, 9.8 | 10, 11 | 26, 25 | 41, 35 |

PHP decides the time of a page: there the two are alike, the slowest pages included. Files are another matter: with one core each, nginx sent 5,300 of these files a second and tlsweb 560, in version 0.3.0; it sends about 4,000 now (next section).
p99 of a page rests on 160 to 590 requests, so it moves from round to round. Neither server failed a request.

### Beside nginx, Caddy and Apache

`bench/servers.sh DIR` compares four servers, on the folder that `bench/pack.sh` makes. 27 December 2026, version 0.4.0 (the programs of commit 035e450), the same machine, each server alone on one core:
nginx 1.29.8, Caddy 2.11.9 and Apache 2.4.72 from their official Alpine images, whose digests are in the script. Two rounds of 5 s after a 2 s warm-up, 12 s for the WordPress page; averages of both.
30 requests at a time for small files, 3 for the 10 MB one, 8 for PHP. No failed request. Each cell: requests a second (MB a second for 10 MB), then processor time of the server for each.

The client offers AES-128-GCM, ChaCha20-Poly1305 and AES-256-GCM, in the order of browsers. Rattle Web picked ChaCha20-Poly1305 each time, the others AES-128-GCM:

| | Rattle Web | nginx | Caddy | Apache |
| --- | ---: | ---: | ---: | ---: |
| WordPress home page, HTTP/2 | 27.2, 1.96 ms | 27.8, 1.53 ms | 26.7, 3.04 ms | 26.3, 2.17 ms |
| one-line script, HTTP/1.1 | 8,000, 0.11 ms | 9,300, 0.09 ms | 3,500, 0.28 ms | 5,200, 0.18 ms |
| one-line script, HTTP/2 | 9,800, 0.09 ms | 10,200, 0.08 ms | 2,600, 0.37 ms | 4,700, 0.20 ms |
| 1 KB, HTTP/1.1 | 15,100, 0.07 ms | 14,800, 0.07 ms | 7,800, 0.13 ms | 9,900, 0.10 ms |
| 1 KB, HTTP/2 | 29,700, 0.03 ms | 27,300, 0.04 ms | 4,300, 0.23 ms | 10,900, 0.09 ms |
| 59 KB, HTTP/1.1 | 3,700, 0.27 ms | 6,000, 0.16 ms | 4,700, 0.21 ms | 3,600, 0.28 ms |
| 59 KB, HTTP/2 | 4,000, 0.24 ms | 5,800, 0.17 ms | 2,600, 0.39 ms | 5,300, 0.19 ms |
| 10 MB, HTTP/1.1 | 267 MB, 39 ms | 668 MB, 16 ms | 712 MB, 15 ms | 690 MB, 15 ms |
| 10 MB, HTTP/2 | 260 MB, 40 ms | 517 MB, 20 ms | 342 MB, 30 ms | 596 MB, 17 ms |
| a new connection | 900, 1.01 ms | 1,010, 0.85 ms | 1,020, 0.79 ms | 800, 1.17 ms |

The client offers only AES-128-GCM:

| | Rattle Web | nginx | Caddy | Apache |
| --- | ---: | ---: | ---: | ---: |
| 1 KB, HTTP/1.1 | 12,200, 0.08 ms | 15,400, 0.06 ms | 7,800, 0.13 ms | 9,200, 0.11 ms |
| 1 KB, HTTP/2 | 25,000, 0.04 ms | 26,800, 0.04 ms | 4,300, 0.23 ms | 10,200, 0.10 ms |
| 59 KB, HTTP/1.1 | 1,900, 0.53 ms | 5,900, 0.17 ms | 4,600, 0.22 ms | 3,500, 0.28 ms |
| 59 KB, HTTP/2 | 1,900, 0.51 ms | 5,700, 0.17 ms | 2,800, 0.35 ms | 5,100, 0.20 ms |
| 10 MB, HTTP/1.1 | 131 MB, 81 ms | 654 MB, 16 ms | 777 MB, 13 ms | 698 MB, 15 ms |
| 10 MB, HTTP/2 | 124 MB, 85 ms | 540 MB, 19 ms | 362 MB, 29 ms | 648 MB, 16 ms |

Version 0.3.0 the day before, with AES-128-GCM over HTTP/2: 14,100 a second for 1 KB, 560 for 59 KB, 34 MB a second for 10 MB, 7.93 ms for a WordPress page. With ChaCha20-Poly1305 0.3.0 sent 53 MB a second for 10 MB.

The processor time includes the warm-up's requests and is divided by the measured rate over the whole time, so it is approximate, for all alike. New connections are full handshakes with one request of 1 KB each, from three
clients. No server had a log of requests or compression on. nginx ran one worker process, Apache its event module with the default number of processes and threads.

### New connections, with and without the post-quantum key exchange

`OTHERS=1 bench/hybrid.sh TLSWEB` measures full handshakes, each with one request for 1 KB over HTTP/1.1, from three clients, the server alone on one core. 30 December 2026, version 0.5.0 (the programs of commit 57bb784), the same machine and images as above,
three rounds of 5 s, averages. The client is OpenSSL 3.5. It offers X25519 alone, then a share for X25519MLKEM768 and one for X25519, as browsers do; every server then picked X25519MLKEM768. Connections a second, then processor time for each:

| | Rattle Web | nginx | Caddy | Apache |
| --- | ---: | ---: | ---: | ---: |
| X25519 | 894, 977 µs | 1,162, 789 µs | 1,163, 729 µs | 810, 1,121 µs |
| X25519MLKEM768 | 764, 1,154 µs | 962, 959 µs | 864, 962 µs | 669, 1,297 µs |
| what the hybrid adds | 177 µs, 18% | 171 µs, 22% | 233 µs, 32% | 176 µs, 16% |

Rounds of Rattle Web differ by up to 3%, so a single one may give 16 to 21% instead of 18; Caddy's differ by up to 20%. These rates are not comparable with the "new connection" row above: `openssl s_time` counts whole seconds and `servers.sh` divides by the
time it asked for, which makes its rates up to a sixth too high; `hybrid.sh` starts each client on a whole second. The processor times do not depend on this.

`bench/redirects.sh OLD_TLSWEB NEW_TLSWEB` measures what `redirect` lines cost, in the same way; the results are in REDIRECTS-PLAN.md.
`bench/access.sh OLD_TLSWEB NEW_TLSWEB` does the same for `allow`, `deny` and `header` lines (ACCESS-PLAN.md K4), and
`bench/gzip.sh TLSWEB FILES` for `compress on`, against nginx (COMPRESSION-PLAN.md, phase 5).

## Limits

- HTTP/2 runs one stream per connection, like HTTP/1.1 runs one request per connection:
  multiplexing, server push (unused) and HTTP/2 flow control under load are not exercised.
- Cookies go to every path of a site (no path scoping), which both CMSs accept.
- The `nginx-broken` front shows one kind of breakage; it is a check of the tool, not a list
  of what a front can get wrong.
- The normalisation was tuned on nginx against nginx. A new legitimate difference from
  tlsweb needs a rule in `known.py` with its reason, and a line in the table above.
