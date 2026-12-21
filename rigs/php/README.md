# PHP rig: WordPress and Joomla behind two front servers

A throwaway Docker rig and a differential test. Real WordPress and Joomla sites run on one
PHP-FPM; several front servers share the same docroots and the same FPM socket. `compare.py`
sends the same requests to two fronts and reports every difference in status, headers and
body, after normalising what legitimately changes between runs.

Today the fronts are nginx. When tlsweb gains FastCGI (FCGI-PLAN.md, phase F7), rattle-web
goes in the slot and `./compare.py nginx-a slot` shows whether both CMSs behave the same
through it as through nginx. That run is the integration check for the FastCGI step. It is not
part of `release.sh` yet.

## Needs

Docker with Compose v2, Python 3.9 or later, curl. Host ports 18451 to 18454 on 127.0.0.1.
Nothing is installed on the host outside this folder: `./rig.sh up` makes `.venv/` (git-ignored)
with the HTTP/2 client `compare.py` uses, the pure-Python `h2` 4.3.0, `hpack` 4.1.0 and
`hyperframe` 6.1.0, pinned by SHA-256 in `requirements.txt`. HTTP/1.1 needs only the standard
library; `compare.py` reruns itself under `.venv` when it exists.

## Commands

Run them from `rigs/php/`.

| Command | What it does |
|---|---|
| `./rig.sh up` | From nothing: writes `.env`, builds the FPM image, starts everything, installs and seeds both sites, checks the seed, takes a snapshot. A few minutes the first time (image build and downloads). Run again, it only restarts what is missing. |
| `./compare.py FRONT_A FRONT_B` | The differential test. FRONT is `nginx-a`, `nginx-b`, `nginx-broken`, `slot` or `HOST:PORT`, optionally with `@h1` or `@h2`. |
| `./rig.sh selftest` | `nginx-a` against `nginx-b` over HTTP/1.1 and HTTP/2, and each against itself h1 against h2, must give no difference; `nginx-a` against `nginx-broken` must give some over each protocol. |
| `./rig.sh slot nginx` / `slot tlsweb [CONF]` / `slot stop` | (Re)starts the slot front: the reference nginx, or `../../out/tlsweb` (or `TLSWEB=path`) with `slot/static.conf` or CONF. See "The slot". |
| `./rig.sh reset` | Back to the seeded snapshot (both databases and every folder PHP writes to). `compare.py` does it before each front. |
| `./rig.sh status` | The containers. |
| `./rig.sh down` | Removes containers and volumes. `down --all` also deletes `.env`. |

`compare.py` options:

- `--proto h1|h2|both` (default `h1`). `both` runs each front over each protocol and makes four
  comparisons: A against B over HTTP/1.1, the same over HTTP/2, and A's and B's own HTTP/1.1
  against their HTTP/2. `nginx-a@h1 nginx-a@h2` compares one front across protocols only.
- `--set all|static` (default `all`): the full list, or the static-only subset (see "The slot").
- `--host-as FRONT=NAME`: send NAME as `Host` (HTTP/1.1) or `:authority` (HTTP/2) to that front,
  SNI unchanged. Only for today's tlsweb, which answers 421 to `wp.localhost` (see "The slot").
- `--only 'wp/*'` (an fnmatch pattern on case names), `--no-reset`, `--out DIR`,
  `--max-diff-lines N`.

## What is in the rig

| Service | Image | Role |
|---|---|---|
| `db` | `mariadb:11.8` by digest | Databases `wp` and `joomla`, user `rig` |
| `fpm` | `php:8.4-fpm` by digest, plus gd, mysqli, pdo_mysql, zip, intl, exif, opcache | Runs both sites; listens on `/run/fpm/php-fpm.sock` only |
| `nginx-a`, `nginx-b` | `nginx:1.29-alpine` by digest | Two identical reference fronts, ports 18451 and 18452 |
| `nginx-broken` | the same | The reference config without its `try_files` fallback, port 18453 |
| `front` (profile `slot`) | `SLOT_IMAGE`, nginx by default | The slot for a second front server, port 18454 |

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

158 requests, run in order on each front, each on a new TLS connection, over HTTP/1.1 or HTTP/2
(one stream per connection, ALPN `h2` required), with a cookie jar per site (cookies sent to
every path of the site):

- anonymous GET and HEAD of home, posts, pages, child pages, categories, tags, archives,
  authors, search, page 2, RSS and Atom feeds, sitemaps, robots.txt, percent-encoded paths,
  dot segments, PATH_INFO (`/index.php/...`), a query string with encoded characters;
- redirects: `?p=ID` to the permalink, a missing trailing slash (by WordPress, and by the front
  for a directory such as `/wp-admin`), `/index.php` to `/` in Joomla, admin pages to login;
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
  `ETag` is compared for presence only (its format is the front's). `Content-Type` is not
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

The exit status is 0 only when no comparison differs and every expectation holds.

## HTTP/1.1 against HTTP/2

What legitimately differs between the protocols, and how the comparison treats it:

- HTTP/2 has no reason phrase and no `Connection`, `Keep-Alive` or `Transfer-Encoding` (RFC 9113
  8.2.2): reason phrases are never compared, those fields are ignored;
- field names are lowercase in HTTP/2: names are compared without case, as in HTTP/1.1;
- the request carries `:authority` instead of `Host`; PHP sees `HTTP_HOST` either way, and
  `SERVER_PROTOCOL` is `HTTP/2.0` (no page of either CMS prints it);
- nginx sends `Content-Type` on Joomla's 204 (API DELETE) over HTTP/1.1 and not over HTTP/2:
  ignored on every 204.

Nothing else differs on nginx: with these rules each nginx front gives the same replies, case by
case, over both protocols. For rattle-web, `--proto both nginx-a slot` therefore also checks
its own h1/h2 consistency: the `slot@h1 vs slot@h2` comparison must give 0.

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

`./rig.sh slot tlsweb [CONF]` puts tlsweb built from this repository in the `front` service:
`slot/tlsweb.yaml` is a compose file layered on `compose.yaml` that runs `../../out/tlsweb`
(made by `../../tlswebverdict.sh`, or any binary given as `TLSWEB=path`) from a pinned
`debian:bookworm-slim` as user 65534, read-only, without capabilities, with CONF (default
`slot/static.conf`) as `/config/rattle.conf`, listening on 8443 (`SLOT_PORT=8443`, mapped to
18454). `./rig.sh slot nginx` puts the reference nginx back, `./rig.sh slot stop` removes it,
`./rig.sh down` removes it too. A local variant can still go in a git-ignored
`compose.override.yaml`. The slot mounts what rattle-web needs:

- the docroots at the same paths as in PHP-FPM: `/srv/wordpress`, `/srv/joomla` (read-only).
  `SCRIPT_FILENAME` is a path in FPM's filesystem, so the paths must be equal;
- the FPM socket at `/run/fpm/php-fpm.sock` (one connection per request, FCGI-PLAN.md D3);
- `/certs` with `fullchain.pem` and `privkey.pem` (a P-256 key) for `wp.localhost` and
  `joomla.localhost` (no ticket key file, which tlsweb accepts).

### What tlsweb needs for the site names

tlsweb answers 421 to any `Host` or `:authority` other than `localhost` and its example name
(`site_host` in `http/src/lib.rt`), so today every request for `wp.localhost` is a 421.
Until it accepts configured names, `--host-as slot=localhost` sends it `localhost` (SNI stays the
site's; tlsweb does not check SNI). That is enough for files, but not for PHP: WordPress and
Joomla build their URLs from `HTTP_HOST`, so the FastCGI step needs tlsweb to accept
`wp.localhost` and `joomla.localhost` themselves, for example a `host NAME` line in
`rattle.conf` (one per site once `location` exists), and to pick the site's root by host.
Drop `--host-as` then.

### Static only: the first real-site check of folder serving

Until FastCGI lands, tlsweb serves one folder and no PHP, so `slot/static.conf` is
`root /srv/wordpress` and nothing else, and `--set static` sends only what a front answers from
that folder: 19 WordPress requests (the static-file cases above, `readme.html`, dot segments,
the `/wp-admin` directory redirect, a missing upload and a missing stylesheet, and a directory
without an index file). On nginx the two 404s still go through WordPress's `index.php`.

```sh
./rig.sh slot tlsweb
./compare.py --proto both --set static --host-as slot=localhost nginx-a slot
```

Never send the full list to a static-only tlsweb: it would serve `.php` files as source
(`wp-config.php` included). The FastCGI step must route `.php` before files.

Result on 2026-12-21 (tlsweb from this branch's sources, the static-files merge), the same over
HTTP/1.1 and HTTP/2:

- **Matches.** Status on 17 of 19 requests, and every body tlsweb sends from a file: the GET,
  HEAD, a query string, a percent-encoded name, both ranges and `If-Range`, the image and a range
  of it are byte-identical to nginx's. 304 for both `If-None-Match` and `If-Modified-Since`
  (with tlsweb's own validators), 200 for a non-matching ETag, 416 past the end, the `/wp-admin`
  301 to the same target (tlsweb writes it relative), 404 for missing files. `slot@h1 vs slot@h2`:
  0 differences, so tlsweb answers the same over both protocols.
- **Differs, by design or harmless.** `Cache-Control: no-cache` on every reply (nginx sends
  none on files; `no-store` on tlsweb's own 3xx/4xx), `X-Content-Type-Options: nosniff`,
  `charset=utf-8` on text types (nginx: `text/css`, `text/html`), `text/plain` for tlsweb's own
  301/404/416 (nginx: `text/html`), no `Last-Modified` on 304 (RFC 9110 15.4.5 does not require
  it), HSTS on every reply (INFO line), ETag `"size-sec-nsec"` (INFO line). Bodies of the 404s
  differ because nginx hands them to WordPress (theme page) and tlsweb answers itself: that goes
  away with the `index.php` fallback.
- **Differs, to decide.** `/wp-includes/../readme.html` is 200 on nginx (it removes dot segments,
  RFC 3986 5.2.4) and 404 on tlsweb (STATIC-PLAN.md D3 refuses `.` and `..` segments). Browsers
  never send dot segments, so this only matters for hand-made requests. A directory without an
  index file (`/wp-content/uploads/2024/03/`) is 403 on nginx, 404 on tlsweb (D6: no listings,
  404).

The slot back on nginx (`./rig.sh slot nginx`), the same command gives 0 differences on all four
comparisons.

## Plugging in FastCGI

What the config must express, per site (the nginx files in `nginx/conf.d/` are the reference):

| Site | Host | Root | Rule |
|---|---|---|---|
| WordPress | `wp.localhost` | `/srv/wordpress` | a file or directory that exists is served (directory: its `index.php`); otherwise `/index.php` |
| Joomla | `joomla.localhost` | `/srv/joomla` | the same, except that under `/api/` the fallback is `/api/index.php` |

Any path whose first segment ending in `.php` names a file that exists goes to FPM, with the
rest as `PATH_INFO` (`/index.php/news`); a `.php` that does not exist is a 404 from the front.
A request for a directory without its trailing slash gets a 301 to the slashed path.
The FastCGI params, as nginx's `fastcgi_params` plus the PHP block, for `GET /news?x=1` that
falls back to Joomla's front controller:

| Param | Value |
|---|---|
| `SCRIPT_FILENAME` | `/srv/joomla/index.php` (root plus `SCRIPT_NAME`) |
| `SCRIPT_NAME`, `DOCUMENT_URI` | `/index.php` |
| `DOCUMENT_ROOT` | `/srv/joomla` |
| `REQUEST_URI` | `/news?x=1` (the original target, unchanged) |
| `QUERY_STRING` | `x=1` (the original query; empty string when none) |
| `PATH_INFO` | empty here; `/news` for `/index.php/news` |
| `REQUEST_METHOD`, `CONTENT_TYPE`, `CONTENT_LENGTH` | from the request; the last two only with a body |
| `SERVER_PROTOCOL` | `HTTP/1.1` or `HTTP/2.0` |
| `REQUEST_SCHEME`, `HTTPS` | `https`, `on` (WordPress and Joomla build their URLs from these) |
| `SERVER_NAME`, `SERVER_PORT` | `joomla.localhost`, `443` as the client sees it (the slot maps 18454 to the listening port, but the sites' URLs have no port: send 443) |
| `SERVER_ADDR`, `REMOTE_ADDR`, `REMOTE_PORT` | the socket's addresses |
| `GATEWAY_INTERFACE`, `SERVER_SOFTWARE`, `REDIRECT_STATUS` | `CGI/1.1`, the server's name, `200` |
| `HTTP_*` | every request field (FCGI-PLAN.md D8 and D9), `HTTP_AUTHORIZATION` included: WordPress application passwords and Joomla's API need it |

Request bodies up to 8 MB must reach PHP (nginx `client_max_body_size 8m`, PHP
`post_max_size 8M`); the largest in `cases.py` is about 480 KB.

## Limits

- HTTP/2 runs one stream per connection, like HTTP/1.1 runs one request per connection:
  multiplexing, server push (unused) and HTTP/2 flow control under load are not exercised.
- Cookies go to every path of a site (no path scoping), which both CMSs accept.
- The `nginx-broken` front shows one kind of breakage; it is a check of the tool, not a list
  of what a front can get wrong.
- The normalisation was tuned on nginx against nginx. A new legitimate difference from
  rattle-web (header order is already ignored, field case too) may need a rule; add it to
  `compare.py`, rerun the self-test, and say why in the commit.
