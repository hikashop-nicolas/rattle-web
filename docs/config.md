# rattle.conf

tlsweb reads `/config/rattle.conf` once at start. Without the file it serves its built-in page, as before.
With it, it serves the files of one folder, and of more folders under URL prefixes (STATIC-PLAN.md and
MAPPINGS-PLAN.md have the design and the proofs).

```
# The site
root /srv/site
index index.html
location /docs /srv/docs
location /docs/api /srv/api-reference
```

## Format

- One directive per line: a name, then its value, separated by spaces or tabs.
- A line that starts with `#` is a comment. Blank lines are allowed, and so is a CR before the LF.
- The file is at most 64 KiB.

## Directives

| Name | Value | Rule |
|---|---|---|
| `root` | the site's folder | Required, once. An absolute path of safe segments (see below), at most 1024 bytes. The folder must open when the server starts. |
| `index` | the file served for a folder | At most once; default `index.html`. One safe segment. |
| `location` | a URL prefix, then a folder | Any number up to 64, in any order. The prefix is an absolute path of safe segments without `%` and without a final `/` (`/` alone is not a prefix: `root` is the catch-all), at most 1024 bytes, given once. The folder is a path as for `root`, and must open when the server starts. |

Reserved for later, refused today with "not supported yet": `redirect`, `allow`, `deny`, `header`. They
will take more values on one line (`redirect /from CODE /to`, `header NAME VALUE`), so today's files stay
valid.

A safe segment is not empty, does not start with `.`, has no `/`, `\`, NUL or other control byte, and
is at most 255 bytes.

## PHP sites (PHP-PLAN.md)

Not served yet: until PHP-PLAN.md phase P4 wires them into tlsweb, the server refuses `php`, `front` and
`static` as unknown directives, and `index` with more than one name. The http crate already reads and
checks them (P2) and decides what serves each request (P3); this section is the format they will have.

A site block is the default site (the lines before the first `host` line) or a `host` block. In each:

```
root /srv/wordpress
php /run/fpm/php-fpm.sock
front / /index.php
static /wp-content/uploads
index index.php index.html
```

| Name | Value | Rule |
|---|---|---|
| `php` | PHP-FPM's Unix socket | At most once per block. An absolute path of safe segments, at most 107 bytes. Not checked at start: a missing socket is a 502 per request. Unix sockets only. The site's root must have the same path in tlsweb and in FPM (`SCRIPT_FILENAME` is the root, then the script). |
| `front` | a URL prefix, then a script | The front controller, used when the path names nothing (nginx `try_files $uri $uri/ /index.php`). At most 16 per block, only with `php`. The prefix is `/` or a prefix as `location`'s; the script an absolute path of safe segments whose last, and only the last, ends in `.php`. The line with the longest whole-segment prefix of the path wins. |
| `static` | a URL prefix | A folder where PHP never runs: a `.php` under it is 404, never run and never sent. At most 16 per block, only with `php`, a prefix as `location`'s. List every upload folder (`/wp-content/uploads`, Joomla's `/images`), and set `security.limit_extensions = .php` in FPM (its default). |
| `index` | one to four file names | Tried in order for a folder. Default `index.php index.html` with `php`, else `index.html`. A name ending in `.php` sends the folder to PHP. |

Refusals have their own reasons, still with exit code 27: `php: given twice in a site`, `php: the socket
is an absolute path of plain names, at most 107 bytes`, `front: the script is an absolute path of plain
names, only its last ending in .php`, `front: at most 16 in a site`, `static: prefix given twice in a
site`, `index: one to four plain file names`, `front and static need a php line in the same site`, and
the like.

What serves a request in a PHP site, in this order:

1. A `location` matches: its files, as today, except that a path with a script-like segment is 404.
   PHP never runs in a location. Its folders get the first index name that is not script-like.
2. A segment ends in `.php` (exactly, with case): the first one is the script, the rest is
   `PATH_INFO` (decoded, with the request's final `/`). Under a `static` prefix: 404. The script must
   be a regular file beneath the root (no symbolic link); missing: 404, never the front controller.
3. A script-like segment anywhere: 404. Script-like means it holds `.php` or ends in `.phtml`, `.phar`
   or `.inc`, case ignored (`wp-config.php.bak`, `x.php~`, `x.PHP`). Their source never leaves the server.
4. Files as today; a folder with `/` tries the index names in order.
5. The path names nothing (not found, not a folder on the way) and is not under `static`: the longest
   `front` line's script, with an empty `PATH_INFO`. A 403 or 500 never falls back.

## Errors

Anything else refuses to start: an unknown name, a missing or extra value, a second `root` or `index`,
a bad value, a prefix given twice, a 65th `location`, or a folder that does not open. The server writes
one line to stderr and exits with code 27:

```
rattle.conf:2: unknown directive
rattle.conf: root: the folder cannot be opened
rattle.conf:4: location: prefix given twice
rattle.conf:5: location: the folder cannot be opened
```

## What is served

- `GET` and `HEAD` of a path under the root. The path is percent-decoded segment by segment; a segment
  that is empty (`//`), starts with `.` (`..`, `.env`, `.git`), or holds `/`, `\`, NUL or a control byte
  after decoding answers 404, and so does a symbolic link anywhere on the way.
- A folder: its index file with a trailing slash, a 301 to the slashed path without one, 404 without
  an index (no listings).
- Missing: 404. Not a regular file (a FIFO, a device): 403. Unreadable: 403.
- Content-Type by extension (html, htm, css, js, mjs, json, svg, png, jpg, jpeg, gif, webp, ico, txt,
  pdf, woff2, wasm; anything else application/octet-stream), with `X-Content-Type-Options: nosniff`; ETag and Last-Modified from the
  size and modification time, so 304, 206 and 416 work per file; HSTS on every reply.
- Locations: the request's path is decoded and split into segments first (the rules above), then the
  location whose prefix is made of the path's first whole segments, with the most segments, serves the
  rest of the path from its folder; with none, `root` does. So `/docs` serves `/docs` and `/docs/x`, not
  `/docsx`; `/docs/api/x` goes to the longer `/docs/api`; `/do%63s/x` is `/docs/x`. A request for the
  prefix itself answers 301 to the prefix with a `/`, which answers the folder's index file. A location
  hides a file or folder of the same name under `root`.
- The same over HTTP/1.1 and HTTP/2. A file that changes while it is sent is cut short: over HTTP/1.1
  the connection closes, over HTTP/2 the stream is reset and the connection lives on.
