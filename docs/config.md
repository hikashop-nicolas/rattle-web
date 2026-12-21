# rattle.conf

tlsweb reads `/config/rattle.conf` once at start. Without the file it serves its built-in page, as before.
With it, it serves the files of one folder, of more folders under URL prefixes, and of other sites by
host name (STATIC-PLAN.md, MAPPINGS-PLAN.md and HOSTS-PLAN.md have the design and the proofs).

```
# The default site: localhost, rattle-web.example.com, and requests without a host
root /srv/site
index index.html
location /docs /srv/docs
location /docs/api /srv/api-reference

# Sites by host name: each host line starts a site, and the lines after it belong to it
host a.example.com www.a.example.com
root /srv/a
location /docs /srv/a-docs

host b.example.org
root /srv/b
index home.html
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
| `location` | a URL prefix, then a folder | Any number up to 64 in the whole file, in any order. The prefix is an absolute path of safe segments without `%` and without a final `/` (`/` alone is not a prefix: `root` is the catch-all), at most 1024 bytes, given once in its site. The folder is a path as for `root`, and must open when the server starts. |
| `host` | one to 8 host names | Starts a site; up to 16. The `root`, `index` and `location` lines after it, up to the next `host` line, are that site's, with the rules above (its `root` is required). A name is letters, digits, `-` and `.`: labels of 1 to 63 bytes that neither start nor end with `-`, at most 253 bytes, no final dot, no port, no wildcard. Names are compared without case, and each is given once in the file; `localhost` and `rattle-web.example.com` belong to the default site and cannot be given. |

The lines before the first `host` line are the default site, which answers `localhost`,
`rattle-web.example.com` and requests without a host name; it needs its `root` even when there are host
sites. A file without a `host` line serves exactly as before.

Reserved for later, refused today with "not supported yet": `redirect`, `allow`, `deny`, `header`. They
will take more values on one line (`redirect /from CODE /to`, `header NAME VALUE`), so today's files stay
valid.

A safe segment is not empty, does not start with `.`, has no `/`, `\`, NUL or other control byte, and
is at most 255 bytes.

## Errors

Anything else refuses to start: an unknown name, a missing or extra value, a second `root` or `index`
in a site, a bad value, a prefix given twice in a site, a 65th `location`, a bad host name or one given
twice, a 17th `host`, a host site without `root`, or a folder that does not open. The server writes one
line to stderr and exits with code 27:

```
rattle.conf:2: unknown directive
rattle.conf: root: the folder cannot be opened
rattle.conf:4: location: prefix given twice
rattle.conf:5: location: the folder cannot be opened
rattle.conf:7: host: name given twice
rattle.conf:9: host: the site has no root
rattle.conf:12: host: the site's root cannot be opened
```

A host site's own errors name the line of its `host` line; `rattle.conf:0: root is missing` is a file
without a default `root`.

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
- Sites: the request's host name (the authority of an absolute target, else `Host`; `:authority` over
  HTTP/2), without its port and compared without case, picks the site, and the rules above apply in that
  site's folders only. `localhost`, `rattle-web.example.com` or no name: the default site. A name of no
  site: 421, as without a config. Every file is opened beneath a folder of the chosen site. All sites
  share the one certificate in `/certs` (the TLS name is not compared with the host name yet).
- The same over HTTP/1.1 and HTTP/2. A file that changes while it is sent is cut short: over HTTP/1.1
  the connection closes, over HTTP/2 the stream is reset and the connection lives on.
