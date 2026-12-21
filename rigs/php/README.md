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

Docker with Compose v2, Python 3.9 or later (standard library only), curl. Nothing is installed
on the host. Host ports 18451 to 18454 on 127.0.0.1.

## Commands

Run them from `rigs/php/`.

| Command | What it does |
|---|---|
| `./rig.sh up` | From nothing: writes `.env`, builds the FPM image, starts everything, installs and seeds both sites, checks the seed, takes a snapshot. A few minutes the first time (image build and downloads). Run again, it only restarts what is missing. |
| `./compare.py FRONT_A FRONT_B` | The differential test. FRONT is `nginx-a`, `nginx-b`, `nginx-broken`, `slot` or `HOST:PORT`. |
| `./rig.sh selftest` | `nginx-a` against `nginx-b` must give no difference; `nginx-a` against `nginx-broken` must give some. |
| `./rig.sh reset` | Back to the seeded snapshot (both databases and every folder PHP writes to). `compare.py` does it before each front. |
| `./rig.sh status` | The containers. |
| `./rig.sh down` | Removes containers and volumes. `down --all` also deletes `.env`. |

`compare.py` options: `--only 'wp/*'` (an fnmatch pattern on case names), `--no-reset`,
`--out DIR`, `--max-diff-lines N`.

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

Every front serves HTTPS (TLS 1.3, a self-signed certificate made at `up`) for two names,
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

156 requests, run in order on each front, each on a new TLS connection, HTTP/1.1, with a cookie
jar per site (cookies sent to every path of the site):

- anonymous GET and HEAD of home, posts, pages, child pages, categories, tags, archives,
  authors, search, page 2, RSS and Atom feeds, sitemaps, robots.txt, percent-encoded paths,
  dot segments, PATH_INFO (`/index.php/...`), a query string with encoded characters;
- redirects: `?p=ID` to the permalink, a missing trailing slash (by WordPress, and by the front
  for a directory such as `/wp-admin`), `/index.php` to `/` in Joomla, admin pages to login;
- 404s through the CMS (unknown pages, a missing upload) and from the front (a missing `.php`);
- what must stay hidden: draft, scheduled and protected posts by URL, by id and by REST;
  the password form, then the form POST and the unlocked post;
- static files the front serves itself: GET, HEAD, `If-None-Match` and `If-Modified-Since`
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
  `Content-Length` (framing: the body itself is compared), `Strict-Transport-Security` (tlsweb
  always sends it), `Alt-Svc`. `ETag` is compared for presence only (its format is the front's).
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
- bodies the front server writes itself (its 304, 416, directory redirect and missing-file
  pages) are not compared, only status and headers; binary bodies are compared by length and
  SHA-256.

Both fronts start from the same snapshot, so ids, counters and hits match.

## Output

`out/compare-<time>-<A>-vs-<B>/` (git-ignored):

- `summary.txt`: counts, then one line per differing case (`DIFF name: status 200 vs 404;
  headers link, x-powered-by; body`) and per expectation failure;
- `diff.txt`: a unified diff of the normalised status, headers and body for each differing case;
- `<A>/` and `<B>/`: every normalised reply, one file per case, numbered in order.

The exit status is 0 only when nothing differs and every expectation holds.

## Self-test (2026-12-21)

From `./rig.sh down` then `./rig.sh up` and `./rig.sh selftest`:

- `nginx-a` against `nginx-b`: 156 requests, 0 differ, 0 expectation failures. The same
  for `nginx-b` against `nginx-a` and `nginx-a` against the slot with its default nginx.
- `nginx-a` against `nginx-broken`: 89 differ, 64 expectation failures: every pretty
  permalink, feed, sitemap and `/wp-json/` route is a 404 from nginx, the REST and API writes
  fail, and the comment, login, admin and upload flows break where they follow such a URL.

## Plugging in rattle-web

Put tlsweb in the `front` service with a `compose.override.yaml` next to `compose.yaml`
(git-ignored here, as it holds a local setup):

```yaml
services:
  front:
    image: rattle-tlsweb:fcgi          # or SLOT_IMAGE=... in the environment
    command: ["/tlsweb"]               # plus its config, once the URL-mapping step defines one
    volumes:
      - ./rattle/site.conf:/etc/rattle/site.conf:ro
```

then `SLOT_PORT=8443 docker compose --profile slot up -d front` and
`./compare.py nginx-a slot`. The slot already mounts what rattle-web needs:

- the docroots at the same paths as in PHP-FPM: `/srv/wordpress`, `/srv/joomla` (read-only).
  `SCRIPT_FILENAME` is a path in FPM's filesystem, so the paths must be equal;
- the FPM socket at `/run/fpm/php-fpm.sock` (one connection per request, FCGI-PLAN.md D3);
- `/certs` with `fullchain.pem` and `privkey.pem` for `wp.localhost` and `joomla.localhost`
  (no ticket key file, which tlsweb accepts). tlsweb's host check must accept both names.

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

- HTTP/1.1 only; an HTTP/2 run of the same cases is a later addition.
- Cookies go to every path of a site (no path scoping), which both CMSs accept.
- The `nginx-broken` front shows one kind of breakage; it is a check of the tool, not a list
  of what a front can get wrong.
- The normalisation was tuned on nginx against nginx. A new legitimate difference from
  rattle-web (header order is already ignored, field case too) may need a rule; add it to
  `compare.py`, rerun the self-test, and say why in the commit.
