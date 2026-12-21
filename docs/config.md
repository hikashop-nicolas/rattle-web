# rattle.conf

tlsweb reads `/config/rattle.conf` once at start. Without the file it serves its built-in page, as before.
With it, it serves the files of one folder (STATIC-PLAN.md has the design and the proofs).

```
# The site
root /srv/site
index index.html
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

Reserved for later, refused today with "not supported yet": `location`, `redirect`, `allow`, `deny`,
`header`. They will take more values on one line (`location /prefix /folder`, `redirect /from CODE /to`,
`header NAME VALUE`), so today's files stay valid.

A safe segment is not empty, does not start with `.`, has no `/`, `\`, NUL or other control byte, and
is at most 255 bytes.

## Errors

Anything else refuses to start: an unknown name, a missing or extra value, a second `root` or `index`,
a bad value, or a root folder that does not open. The server writes one line to stderr and exits with
code 27:

```
rattle.conf:2: unknown directive
rattle.conf: root: the folder cannot be opened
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
- The same over HTTP/1.1 and HTTP/2. A file that changes while it is sent is cut short: over HTTP/1.1
  the connection closes, over HTTP/2 the stream is reset and the connection lives on.
