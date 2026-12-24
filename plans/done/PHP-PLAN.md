# PHP through FastCGI plan · draft of 21 December 2026 (branch plan/php-fastcgi)

tlsweb hands the requests of a site to PHP-FPM through the proved FastCGI library (`fcgi/`,
FCGI-PLAN.md), over HTTP/1.1 and HTTP/2, so WordPress and Joomla run behind the proved server.
This is FCGI-PLAN.md phase F7. It is held to the standard of STATIC-PLAN.md and MAPPINGS-PLAN.md: a
spec, code proved equal to it, theorems about the spec, every system call in the order
`tlsweb/specs/Lib.antt` allows, negative controls, and a test against a real PHP-FPM. The acceptance
test is the PHP rig (`rigs/php/README.md`): `./compare.py --proto both nginx-a slot` with tlsweb in
the slot.

It builds on two branches that are not merged yet, and starts once both are:

- `site/hosts` (HOSTS-PLAN.md): `host NAME...` blocks with their own `root`, `index`, `location`;
  `pick` chooses the site of a request; the 421 check knows the configured names.
- `http/body-streaming` (BODIES-PLAN.md D11 to D17): streaming handlers chosen from the head, content
  handed over as Data/End/Abort only as fast as the handler takes it (HTTP/1.1 stops reading,
  HTTP/2 credits on consumption), the 64 MiB `stream_max`, the body deadline of D15. The FastCGI
  handler is the second streaming handler, after the test sink.

Every decision was settled with the owner on 2026-12-21.

## What a request to PHP looks like, in short

1. The head is complete. The site is picked by host (HOSTS-PLAN.md H2); the path goes through the D3
   filter of STATIC-PLAN.md (decoded, safe segments, else 404).
2. A pure **dispatch** (http crate) says what serves it: a file (today's reply), a PHP script with its
   `SCRIPT_NAME` and `PATH_INFO`, the site's front controller, a redirect, or an error. It needs one
   or two facts from the filesystem, which tlsweb gets with today's `openat2` beneath the site's
   root, then closes.
3. For PHP, tlsweb opens a non-blocking Unix socket to the site's PHP-FPM, sends BEGIN_REQUEST and
   PARAMS (`fcgi::cgi::params`), then the content as STDIN records as the producer hands it over,
   then the empty STDIN record at End.
4. Reply records are read by `fcgi::client::step` as the client can take them; the CGI header block is
   split and checked (`split`, `fields_of`, `kind_of`), turned into an HTTP head, and the body streams
   out: chunked or close-delimited over HTTP/1.1, DATA frames within the windows over HTTP/2.
5. The reply ends normally only after END_REQUEST with REQUEST_COMPLETE; anything else is a 502, a
   504, or an aborted reply that cannot be mistaken for a complete one.

## Decisions

### Configuration

- **D1. `php SOCKET` in a site block.** One line per site block (the default site, before the first
  `host` line, or a `host` block), at most once each. `SOCKET` is the absolute path of PHP-FPM's Unix
  socket, safe segments (STATIC-PLAN.md D3), at most 107 bytes (`sun_path` holds 108 with the NUL).
  A site without `php` behaves and is proved exactly as today (`conf-nophp`, `dispatch-plain`).
  Unix sockets only (decided 2026-12-21): no TCP, so the server never opens a network connection of its own,
  and a non-blocking `connect` on a Unix socket finishes at once (no EINPROGRESS state to model).
  Refused at start with `rattle.conf:LINE: REASON`, exit code 27: a second `php` in a block, a bad
  path. The socket is not checked at start (FPM may start after tlsweb): a missing socket is a 502
  per request.
- **D2. Same paths in both filesystems** (decided 2026-12-21). `SCRIPT_FILENAME` is a path in FPM's filesystem;
  tlsweb sends `root ++ "/" ++ script`. The site's root must therefore be mounted at the same path in
  tlsweb and in FPM, as the rig does (`/srv/wordpress`, `/srv/joomla`). A translation
  (`php SOCKET FPM_ROOT`) is a later option.
- **D3. PHP runs beneath the site's root only.** A request that a `location` routes (MAPPINGS-PLAN.md
  M2) is always served as files, never by PHP, even in a PHP site (decided 2026-12-21). Locations are where a site
  puts folders it did not write; keeping them static is the safe default. Per-location `php` fits
  later as a location option (MAPPINGS-PLAN.md M5).
- **D4. `front PREFIX SCRIPT`: the front controller.** In a PHP site, at most 16 per block. `PREFIX`
  is `/` or a prefix as `location`'s (M1); `SCRIPT` an absolute path of safe segments whose last
  ends in `.php`. When the request's path, under the root, names nothing (D8), the request goes to the
  `SCRIPT` of the `front` line with the longest whole-segment prefix of the path (M2's rule; `/`
  matches every path). This is nginx's `try_files $uri $uri/ /index.php?$args`. The rig's sites:
  WordPress `front / /index.php`; Joomla `front / /index.php` and `front /api /api/index.php`.
  Without a `front` line, a missing path is a 404 as today. `front` outside a PHP site refuses the start.
- **D5. `static PREFIX`: folders where PHP never runs.** In a PHP site, at most 16 per block, a prefix
  as `location`'s. A request whose path lies under a `static` prefix is served as files only: a `.php`
  there is a 404, never PHP and never its source (D7). For the rig: WordPress
  `static /wp-content/uploads`, Joomla `static /images`. The default is "no static prefix", since
  the server cannot know where a CMS lets users upload; `docs/config.md` says to list every upload
  folder, and that FPM should also set `security.limit_extensions = .php` (it is PHP-FPM's default).
  Under a `static` prefix every file is served as usual (images, PDFs, archives: no list of allowed
  extensions), except script-like ones (D7), which are 404. Decided 2026-12-21.
- **D6. `index` takes 1 to 4 names**, tried in order (nginx `index index.php index.html`). In a PHP
  site the default is `index.php index.html`, else `index.html` as today. An index name ending in `.php`
  sends the directory request to PHP. HOSTS-PLAN.md H1's "at most once" stays.

  WordPress in the rig, whole:

  ```
  host wp.localhost
  root /srv/wordpress
  php /run/fpm/php-fpm.sock
  front / /index.php
  static /wp-content/uploads
  ```

### Which requests go to PHP

- **D7. Source never leaves the server.** In a PHP site a segment that *contains* `.php`, or ends in
  `.phtml`, `.phar` or `.inc`, compared without case, is a *script-like* segment (decided
  2026-12-21: this list, in PHP sites only, so nothing changes for the live site). A path with a script-like segment is never opened as a file to send: it goes to
  PHP if D8 says so, else 404. That covers `wp-config.php` and also `wp-config.php.bak`,
  `wp-config.php~`, `x.php5`, `x.PHP` (which FPM would refuse anyway, and an unwary front would send
  as `application/octet-stream`).
- **D8. Dispatch** (pure, `dispatch` in `http/src/site.rt`), on the site picked by host and the D3
  segments `s`, in this order:
  1. a `location` matches: files from its folder, as today (D3), with D7's rule;
  2. the first segment of `s` that ends in `.php`, exactly (case-sensitive, as FPM's
     `security.limit_extensions` compares): the script is `s[0..=k]`, `PATH_INFO` is `/` and the rest
     joined (with the trailing `/` when the request had one), empty when nothing follows. If the
     script lies under a `static` prefix: 404. Else tlsweb opens the script beneath the root
     (today's `openat2`, `RESOLVE_BENEATH | RESOLVE_NO_SYMLINKS`), `fstat`s and closes it: a regular
     file goes to PHP; ENOENT or ENOTDIR: 404 *without* the front controller (as nginx's
     `try_files $fastcgi_script_name =404`, and the rig expects a front 404 for a missing `.php`);
     any other kind or error: as files today (403, 500). Note: when the first `.php` segment is not
     the one that ends the path, every later one is PATH_INFO, never a script;
  3. else a script-like segment anywhere (D7): 404;
  4. else files as today: a regular file is sent; a directory without `/` is 301; a directory with
     `/` tries the index names in order (D6), the first that exists wins, a `.php` one goes to PHP with
     `SCRIPT_NAME` the directory plus the name and empty `PATH_INFO`; a directory without an index is
     404 as today (nginx says 403; the rig lists it as "to decide");
  5. if step 4 found nothing (ENOENT, ENOTDIR on the path, not on an index name) and the path is not
     under a `static` prefix, the longest matching `front` line: PHP with `SCRIPT_NAME` its script and
     empty `PATH_INFO`. The front script is itself opened and stat'ed as in step 2 (missing: 404).
     403 and 500 never fall back.

  Amendment (owner, 2026-12-22, O7): a name too long for the kernel is missing, as ENOENT, in every step above. That
  is ENAMETOOLONG from `openat2`, and any segment over 255 bytes, which is never opened at all: dispatch reads the
  path with the D3 filter but without its 255-byte limit (`path_map true`), every other rule kept, and `beneath`
  refuses such a segment. So it goes to the front controller by step 5, a script name (step 2) is a 404, and a long
  segment after a script is `PATH_INFO`. Files are still sent by the strict filter. ELOOP and EXDEV stay a plain
  404, and so does a path of more than 32 segments.

  Methods: a request that dispatch sends to PHP goes there with every method except TRACE and CONNECT
  (405 as BODIES-PLAN.md D7) and `OPTIONS *` (the server's own 204); OPTIONS on a path goes to PHP (the
  WordPress REST cases send it). Files keep today's method rules (GET and HEAD, else 405).
  Dot segments stay 404 (D3), as do encoded slashes; the rig lists `/wp-includes/../readme.html` as
  "to decide" (nginx removes them).
- **D9. The upload trap is closed three times.** `/wp-content/uploads/x.jpg/y.php`: the first `.php`
  segment is `y.php`, the script would be `.../x.jpg/y.php`, which does not open (ENOTDIR): 404. If it
  existed, it would lie under `static`: 404. And `x.jpg` itself can never be the script, since the
  script's last segment always ends in `.php` and is a regular file we just opened; PHP's own
  `cgi.fix_pathinfo` has nothing to fix, because `SCRIPT_FILENAME` names an existing file and
  `PATH_INFO` is sent separately. `x.jpg%00.php`: NUL is refused by D3. `.php` alone starts with a dot:
  refused by D3.
- **D10. What is assumed, not proved.** FPM opens `SCRIPT_FILENAME` itself, by path, later than our
  check: someone who can write the docroot can swap the file in between, or put a symbolic link that
  FPM follows and we refused. The plan assumes the docroot is writable only by the CMS (through PHP,
  under its upload folders, which D5 covers). Same as nginx.

### The CGI variables

- **D11. The description grows from 14 to 18 values.** `fcgi::cgi::params` takes a fixed description
  (FCGI-PLAN.md, C-001 to C-017). Phase P1 adds `REQUEST_SCHEME`, `SERVER_ADDR`, `DOCUMENT_URI`
  and `REDIRECT_STATUS` (nginx's `fastcgi_params`; `REDIRECT_STATUS=200` keeps `cgi.force_redirect`
  happy) and restates `params-exact`. What tlsweb passes, for `GET /news?x=1` on Joomla:

  | Param | Value | From |
  |---|---|---|
  | `REQUEST_METHOD` | `GET` | the request |
  | `SCRIPT_FILENAME` | `/srv/joomla/index.php` | root ++ `SCRIPT_NAME` (D2) |
  | `SCRIPT_NAME`, `DOCUMENT_URI` | `/index.php` | dispatch, decoded segments joined |
  | `PATH_INFO` | empty (omitted); `/news` for `/index.php/news` | dispatch, decoded |
  | `QUERY_STRING` | `x=1`, raw (not decoded); empty when none | the target |
  | `REQUEST_URI` | `/news?x=1`, raw | origin-form target, the path and query of an absolute-form one, `:path` over HTTP/2 |
  | `DOCUMENT_ROOT` | `/srv/joomla` | the site's root |
  | `SERVER_NAME` | `joomla.localhost` | the request's host name as matched (lowercase, no port; HOSTS-PLAN.md H2); `localhost` when the request has none |
  | `SERVER_PORT` | `443` | `server_port PORT` (D30), default 443: tlsweb listens on 8443 but is reached on the public port |
  | `SERVER_PROTOCOL` | `HTTP/1.0`, `HTTP/1.1` or `HTTP/2.0` | the connection |
  | `REMOTE_ADDR`, `REMOTE_PORT` | the client's IPv4 address and port | `accept4` with an address (new, P4) |
  | `SERVER_ADDR` | the local address | `getsockname` once at accept (new, P4) |
  | `HTTPS`, `REQUEST_SCHEME` | `on`, `https` | always (TLS only) |
  | `CONTENT_TYPE`, `CONTENT_LENGTH` | from the request, only with content | the request; the length is the decoded content's (D14) |
  | `GATEWAY_INTERFACE`, `SERVER_SOFTWARE`, `REDIRECT_STATUS` | `CGI/1.1`, `rattle-web`, `200` | constants |
  | `HTTP_*` | every field as received (library D8, D9: `Proxy` and `_` names dropped, duplicates merged, cookies with `; `) | the request; over HTTP/2, `:authority` is passed as `Host` when no `host` field came, other pseudo-fields never |

- **D12. `HTTP_HOST` is always a name the config knows.** A request reaches dispatch only past the 421
  check, so `HTTP_HOST` (what both CMSs build their links from, password-reset mails included) is a
  configured or built-in name, with an optional port. Proved (`host-known`: `allows ns` holds for its
  name, the 421 check with the connection's names, so wildcard matches included).

### Request bodies

- **D13. PHP is a streaming handler** (BODIES-PLAN.md D11). Dispatch runs on the head, before any
  content, so the handler is known in time. A declared length over the cap is 413 before content,
  without connecting to FPM. Cap (decided 2026-12-21): none by default, as Caddy: php.ini's
  `post_max_size` and `upload_max_filesize` decide, and memory does not depend on the size since the
  body is streamed (lengths up to 2^63 - 1; the rate floor of BODIES-PLAN.md D15 still ends a stalled
  upload). D31's optional `body_max SIZE` line in a site block sets one, so a site can refuse a
  too-large upload with 413 before any byte is sent or an FPM worker is taken.
- **D31. `body_max SIZE`.** In a PHP site block, at most once: a decimal number of bytes with an
  optional `k`, `m` or `g` suffix (powers of 1024), at least 1. Applies to requests dispatch sends
  to PHP; files keep `body_max` 16384 of BODIES-PLAN.md D1.
- **D14. Unknown lengths get 411** (decided 2026-12-21; amended by the owner, 2026-12-22, O5 and O13). PHP-FPM reads `CONTENT_LENGTH` bytes of STDIN and
  ignores a body without it, so a chunked HTTP/1.1 body, or HTTP/2 DATA without `content-length` and
  without END_STREAM on HEADERS, cannot be streamed. Default: 411 Length Required before content, on
  both protocols (HTTP/2: the stream gets a 411 reply and the rest of its DATA is counted, credited and
  dropped, as at the cap today). Browsers and curl send a length for forms, `fetch` and uploads; nginx
  instead buffers the whole body to a file. The alternative is buffering in memory up to a small cap
  (for example 1 MiB) to learn the length.
  Amendment: an HTTP/1.1 chunked body of at most 16384 bytes, which the reader already holds whole, goes to PHP
  decoded, with its decoded length as `CONTENT_LENGTH` (0 for an empty one); 411 stays only for a chunked body over
  16384 bytes. The 16384 bytes are counted as sent, chunk sizes, CRLFs and trailers included, since that is where
  the reader stops (`body_max` of the http crate): in one chunk that is 16371 bytes of content, and 16384 bytes of
  content get 411. The site's own `body_max` still applies, to the decoded length: over it the reply is 413, also
  when `body_max` is below 16384 (`len-cap`). A chunked body that does not end within 16384 bytes gets 411
  whatever `body_max` is, since its length is never known. A malformed one gets 400.
  Amendment (O13): the same over HTTP/2 for DATA without `content-length`: at most 16384 bytes of content are held to
  their END_STREAM and go to PHP with that length, 16385 get 411, and `body_max` still gives 413.
- **D15. STDIN in step with the client.** `fcgi::client::request(p, b)` renders the whole request at
  once; P1 splits it into `opening(p)` (BEGIN_REQUEST and the PARAMS stream), `stdin(c)` (one
  STDIN record, `0 < |c| ≤ 16384`) and `stdin_end` (the empty one), and restates `request-order` over
  any cut of the body into nonempty records (`request-order-streamed`). The handler's credit is the
  room in the connection's upstream buffer: it takes content only when that buffer is empty, at most
  16384 bytes, wraps them as one STDIN record and writes as much as the socket takes. While FPM does
  not read, the buffer stays full, the handler takes nothing, and the producer pauses (HTTP/1.1 stops
  reading the socket, HTTP/2 stops crediting; BODIES-PLAN.md D12, D14). Memory: one record.
- **D16. End and Abort.** End sends `stdin_end`. Abort (the client's body cut short, malformed, over
  the cap, an HTTP/2 RST_STREAM, the body deadline of BODIES-PLAN.md D15) closes the FPM connection
  without the empty STDIN record, so PHP never runs a script on a truncated body as if it were whole
  (`no-truncated-body`). PHP then sees an error reading STDIN; FPM ends the request.
- **D17. Expect: 100-continue.** The 100 is sent once the FPM connection is open and the opening
  written, not on the head: a down FPM gets its 502 before the client uploads. Amendment (owner, 2026-12-22, O8):
  for a body of at most 16384 bytes the 100 still goes out on the head, before FPM is tried.
- **D18. A reply before the body ends.** FPM may answer before reading all of STDIN (a script that
  ignores its body). STDOUT is read while STDIN is still written. When END_REQUEST arrives first:
  HTTP/1.1 sends the reply with `Connection: close` and closes after it (the rest of the body is never
  read, so nothing is mistaken for a next request); HTTP/2 ends the stream, then RST_STREAM NO_ERROR
  (RFC 9113 8.1) and the stream's queued DATA is credited back.

### Responses

- **D19. Status.** From `kind_of` (library D10): `Status: NNN` gives NNN; no Status and an absolute
  `Location` give 302; a local redirect (`Location: /path`, no Status) is sent as a 302 with that
  Location; no Status, no Location: 200. A status outside 200 to 599 (1xx included, so no `101` and no
  interim replies) or a malformed block is 502. The code is always PHP's (a 404 from the CMS is a 404). The
  reason phrase (HTTP/1.1 only; HTTP/2 has none) is PHP's when its `Status` line gives one that is
  `*( HTAB / SP / VCHAR / obs-text )` (RFC 9112 4), else the server's table, empty for codes it does
  not know (decided 2026-12-21).
- **D20. Fields.** PHP's fields are passed in order, names as received over HTTP/1.1 and lowercased
  over HTTP/2, with these dropped: `Status` (consumed), `Connection`, `Keep-Alive`, `Proxy-Connection`,
  `Transfer-Encoding`, `TE`, `Trailer`, `Upgrade`, `Date` and `Server`
  (the server's own), `Strict-Transport-Security` (the server sends its own once,
  `tlsweb-sts-once`), and `X-Accel-*` (nginx's internal fields, which nginx hides too). Then the
  server adds `Date` and HSTS, nothing else: no `Cache-Control` or `nosniff`, which PHP decides. Each
  `Set-Cookie` stays its own field (never merged). The library already refuses CR, LF and NUL in a
  value and non-token names (C-019, C-024), so no response splitting.
- **D21. Header block limits.** PHP's block is at most 16384 bytes (library D6); past it, 502. Over
  HTTP/2 the encoded block can still exceed the peer's 16384-byte frame: the h2 crate gains sending
  CONTINUATION frames (P5; it already receives them), rather than a second, lower limit for HTTP/2.
- **D22. Framing.** The body is STDOUT after the header block, as it comes:
  - With PHP's `Content-Length` (D32): that length, on both versions, and no chunking.
  - Else, HTTP/1.1 client: `Transfer-Encoding: chunked`, one chunk per TLS record (at most 16384 bytes of
    plaintext a record, chunk size and CRLFs included), the last chunk only after D24's normal end;
    keep-alive as today.
  - Else, HTTP/1.0 client: no framing field, `Connection: close`, the body ends at close_notify.
  - HTTP/2: DATA frames within the stream's and the connection's send windows, END_STREAM only after
    D24's normal end.
  - HEAD, 204 and 304: the head only; the body bytes are read and dropped. PHP sees
    `REQUEST_METHOD=HEAD` and decides its own fields.

- **D32. PHP's `Content-Length` is kept and enforced** (decided 2026-12-21, as nginx and Caddy), so
  downloads served by PHP show their size. One field, one value of 1*DIGIT (RFC 9110 8.6), else 502.
  The reply then frames with it: no chunking over HTTP/1.1 (keep-alive as today), the field passed
  over HTTP/2. If STDOUT gives more bytes than it says, or END_REQUEST comes with fewer, the reply is
  cut (D24), never padded or trimmed into looking complete. HEAD and 304 pass it unchecked
  (it describes the GET's body; RFC 9110 8.6). Amendment (owner, 2026-12-22, O6): a 204 drops it, since
  RFC 9110 8.6 forbids it there (`no-length-204`).
- **D23. Backpressure on output.** FPM's socket is read only when what was read before has gone to
  the client: HTTP/1.1 when no record waits in the write buffer, HTTP/2 when the serve layer `want`s
  bytes for that stream (as file pieces, STATIC-PLAN.md D7). A slow client stops FPM (whose output
  then waits in the kernel and in FPM's own buffer), not the server's memory.
- **D24. How a reply ends.** Normal end: END_REQUEST with REQUEST_COMPLETE after the STDOUT stream
  ended (its empty record) or at least after the header block; the application status is ignored.
  Before any head was sent: EOF, a reset, an engine failure (reasons 1 to 7), a block over 16384, a
  malformed block, protocol status CANT_MPX_CONN or UNKNOWN_ROLE are 502; OVERLOADED is 503; a timeout
  (D27) is 504. After the head was sent the status is gone, so the reply is cut so that no client can
  take it as complete: HTTP/1.1 closes without the last chunk and without close_notify (RFC 8446
  6.1: a truncation the client can detect), HTTP/1.0 the same (a close-delimited body has no other
  way to say it was cut), HTTP/2 sends RST_STREAM INTERNAL_ERROR.
  The 502, 503 and 504 replies are the server's own short `text/plain` pages with `no-store`.
- **D25. STDERR** is read and dropped (at most 64 KiB a request, library D6), decided 2026-12-21:
  PHP's log belongs to PHP. FPM sends log lines on FCGI_STDERR only while `error_log` is unset and
  `fastcgi.logging` is on (its default); `docs/config.md` says to set `error_log` in php.ini.
- **D30. `server_port PORT`.** One line, before the first `host` line, at most once: the port the
  clients use (1 to 65535), sent as `SERVER_PORT`; default 443. Decided 2026-12-21.

### The event loop

- **D26. One FPM connection per request** (FCGI-PLAN.md D3), a non-blocking `socket(AF_UNIX,
  SOCK_STREAM | SOCK_NONBLOCK | SOCK_CLOEXEC)` and `connect` to the site's path, registered in the same
  epoll as the clients. An event's descriptor is looked up among clients, then among upstreams, which
  belong to a client slot (one for HTTP/1.1, up to 4 per HTTP/2 connection). The upstream state
  lives in the slot: descriptor, phase, the out buffer (opening or one STDIN record), the in buffer
  (at most one FastCGI record: 65535 + 255 + 8 bytes), the engine state `St`, the header block until
  it is split, the deadline. `connect` results: 0 goes on; ENOENT, ECONNREFUSED, EACCES: 502;
  EAGAIN (FPM's backlog is full): 502 at once, as nginx; anything else: 502. No retry.
  Closing the connection is the abort (no FCGI_KEEP_CONN, so no ABORT_REQUEST record is needed); when
  the client goes away mid-request, the upstream is closed with it.
- **D27. Timeouts.** As FCGI-PLAN.md D7: 60 s without progress on the FPM socket (a read that gives
  bytes, a write that takes some) ends the upstream: 504 before the head, D24's cut after it. No
  total. While an upstream works, the client's 10 s no-progress rule does not apply to the waiting
  (the slot's deadline is the upstream's); once PHP's output flows, today's slow-reader rules apply to
  the client again. HTTP/2's idle GOAWAY ignores a connection with a stream at PHP. The body deadline
  (BODIES-PLAN.md D15) still runs while FPM is slow to read STDIN; PHP reads POST bodies before it
  runs the script, so this binds only a stalled FPM.
- **D28. Limits on concurrency** (decided 2026-12-21). At most 64 upstreams per process (tlsweb runs several
  copies on the port, so per copy) and 4 per HTTP/2 connection. A request over a limit waits: an
  HTTP/1.1 slot keeps its head with nothing read past it, an HTTP/2 stream stays parked; places go by
  slot, not by arrival (amended by the owner, 2026-12-22, O10); after 5 s of waiting it gets 503. Descriptors: 256 clients + 64 upstreams + the listening
  socket and epoll stay far under the default 1024.
- **D29. Memory per connection.** BODIES-PLAN.md D17's bound, plus, per upstream: the PARAMS
  (at most 32768 bytes: they come from a head of at most 8192 bytes, each field costing at most 13
  bytes more, plus the fixed values and paths), the in buffer (65798), the header block (16384), one
  STDIN record (16392). About 131 KiB per upstream, 8.2 MiB for 64; HTTP/2 four per connection.
  Proved as a bound on the slot's state (`php-bounded`), whatever FPM and the client do.

## What gets proved

Pure (http and fcgi crates):

| Theorem | Statement |
|---|---|
| `conf-code`, `conf-ok` (extended) | the parser equals the spec with `php`, `front`, `static`, several index names; an accepted config has safe socket paths of at most 107 bytes, `front` and `static` only in PHP sites, front scripts ending in `.php` |
| `conf-nophp`, `dispatch-plain` | a block without `php` gives no PHP option, and dispatch on it is today's `sway`/`route`: the server without PHP is unchanged |
| `only-php` | headline 1: when dispatch says PHP, the script's segments are safe (`path-safe`), its last ends in `.php`, it lies under no `static` prefix and no `location`, and the site has `php` |
| `split-sound` | the script and `PATH_INFO` joined are the decoded path (script cases), the script holds exactly one segment ending in `.php`, its last; for the front controller, the script is the `front` line's and `PATH_INFO` is empty |
| `front-only-missing` | the front controller is chosen only when the path's lookup said ENOENT or ENOTDIR, never for a file that exists, a 403, a `.php` path, or under `static` |
| `no-source` | headline 2: in a PHP site, a path with a script-like segment (D7) is never a file reply |
| `host-known` | `HTTP_HOST` and `SERVER_NAME` are known names (HOSTS-PLAN.md H3) |
| `params-exact` (restated) | the 18 values and the converted fields, as FCGI-PLAN.md |
| `request-order-streamed` | opening, any number of nonempty STDIN records, the empty one: the order of FCGI-PLAN.md `request-order`, STDIN contents joined being the content |
| `pass-fields` | the reply's fields are PHP's minus D20's set, plus `Date` and HSTS once; none hop-by-hop |
| `status-range` | the status sent is 200 to 599, or 502/503/504 of the server's |

I/O (`tlsweb/specs/Lib.antt`, `tlsweb/proofs/`):

| Theorem | Statement |
|---|---|
| `connect-configured` | every `connect` is to the `php` path of the site the request was picked for |
| `script-checked` | headline 3: the `SCRIPT_FILENAME` of every request sent is root ++ `/` ++ the path of an `openat2` beneath that site's root, with today's `how`, whose `fstat` said regular file, earlier in the same move (D10 says what this leaves to trust) |
| `stdin-exact`, `no-truncated-body` | the STDIN records written to an upstream, joined, are a prefix of the request's content (`feed-content`); the empty STDIN record is written once, only after End, so never after Abort |
| `reply-length` | with PHP's `Content-Length`, the reply ends normally only when the body sent has exactly that length |
| `reply-exact`, `no-truncated-reply` | the body sent (chunks joined, DATA joined) is STDOUT after the header block; the last chunk, END_STREAM and (for a close-delimited HTTP/1.0 body) close_notify come only after END_REQUEST with REQUEST_COMPLETE; HEAD, 204 and 304 send none |
| `upstream-closed` | every upstream descriptor is closed exactly once, on every way the request or the client connection ends (timeouts, EOF, errors, RST_STREAM, GOAWAY): unlike files (STATIC-PLAN.md D5) an upstream outlives a move, so this proof is at every end |
| `php-bounded` | D29's bound on the slot, and at most 64 upstreams |
| `upstream-deadline` | an upstream without progress for 60 s is ended (`Deadline.antt`) |
| `InOrder`, `H2Order` (restated) | the PHP moves in the allowed order; reads and writes on an upstream descriptor only within them |

Assumed: the kernel's `RESOLVE_BENEATH` (as today), that FPM speaks FastCGI 1.0 as tested in
FCGI-PLAN.md, and D10.

## What is tested

- `tests/tlsweb_php.py` (HTTP/1.1) and `tests/h2_php.py` (HTTP/2: curl, nghttp with small windows and
  several streams), one throwaway container each with tlsweb and `php:8.4-fpm` by digest sharing a
  socket in a tmpfs, no network, a fixture docroot. Cases:
  - dispatch: an existing `.php`; a missing `.php` (404 from the server); `/index.php/a/b`
    (`PATH_INFO`); pretty URLs to the front controller, `/api/...` to the second one; directory
    index `index.php`; `/x.PHP`, `/wp-config.php.bak`, `/x.phtml`: 404 with no source in the body; a
    symlinked `.php`: 404; a `.php` under `static`: 404; an image under `static` whose bytes are
    `<?php echo "ran"; ?>` asked as `/up/x.jpg/y.php` and `/up/x.jpg`: never "ran"; POST to a
    static file: 405; OPTIONS on a path: PHP's reply;
  - params: a script that prints `$_SERVER` as JSON, each value of D11 checked, `HTTP_PROXY` absent,
    duplicate fields merged, HTTP/2 cookie crumbs joined, `:authority` as `HTTP_HOST`;
  - bodies: 0, 1, 16383, 16384, 16385 bytes, 1 MiB, 8 MiB (SHA-256 echoed by PHP); chunked (D14): a
    small one, an empty one (`CONTENT_LENGTH` 0) and exactly 16384 bytes as sent reach PHP decoded, 16385: 411,
    over a `body_max` below 16384: 413; over a site's `body_max`: 413 without FPM seeing a request; a 100 MiB body with no `body_max` reaches PHP; `Expect: 100-continue` with FPM down: 502 and no
    100; a client cut mid-body: PHP never logs a complete request; a script that answers without
    reading a 4 MiB body;
  - backpressure: PHP reading STDIN slowly (the client's sends stall, the server's memory stays flat),
    a client reading a 32 MiB PHP output slowly (FPM's writes stall);
  - replies: Status, absolute and local Location, three `Set-Cookie`, every D20 field set by PHP and
    dropped, PHP's `Content-Length` (exact: kept-alive; too short or too long: cut; two values: 502), a 16384-byte block (ok) and 16385 (502), a long block over HTTP/2 (CONTINUATION), 204,
    304, HEAD;
  - failures: no socket (502), FPM stopped (502), a script killed by `request_terminate_timeout`
    before and after output (502; cut reply: no last chunk, RST_STREAM), a script sleeping 61 s (504),
    `pm.max_children` exhausted with a small backlog, five PHP streams on one HTTP/2 connection (the
    fifth waits);
  - a stub FastCGI responder (`tests/fcgi_stub.py`) for replies PHP cannot produce: bad records,
    a bare CR, a 1xx Status, a record of 65535 bytes, STDERR past 64 KiB, END_REQUEST OVERLOADED.
- `release.sh`: both suites join the release (FCGI-PLAN.md O-4), the FPM image pinned by digest.
- The rig, the acceptance test: `rigs/php/slot/php.conf` with both sites (WordPress and Joomla blocks
  as D4 to D6), `./rig.sh slot tlsweb slot/php.conf`, `./compare.py --proto both nginx-a slot`
  without `--host-as`. Goal: 0 differences on all 158 requests over both protocols, except the
  differences already listed as by design (Cache-Control, `nosniff` and `charset` on files, the
  server's own pages, no Last-Modified on 304) and the two the owner chose (dot segments and a directory
  without index, both 404); `slot@h1` against `slot@h2`: 0. A new legitimate difference gets a rule in
  `compare.py` and a line in its README, as the README asks.
- Benchmarks: the owner runs them on the demos box, one round per build: a WordPress home page and a
  REST GET through tlsweb and through nginx, HTTP/1.1 and HTTP/2, and a 64 MiB upload. Never on the Mac.

## Negative controls

At the end of `controls.txt`, each refused by proof: dispatch takes the *last* `.php` segment instead
of the first; the `.php` comparison without case for execution; no `static` check; the front
controller on 403; the front controller for a missing `.php`; a location routed to PHP; D7's
script-like rule dropped for `.php~`; `SCRIPT_FILENAME` from the raw (encoded) path; `HTTP_HOST`
before the 421 check; `HTTPS` off; the empty STDIN record written on Abort; a STDIN record of 16385
bytes; credit given before the upstream buffer is empty; `Transfer-Encoding` or `Strict-Transport-Security`
from PHP passed; a reply ended normally one byte short of PHP's `Content-Length`; a 1xx status accepted; the last chunk without END_REQUEST; an upstream not closed on
RST_STREAM; `connect` to a path other than the site's; the 60 s timeout raised; the per-process cap
raised past the descriptor bound.

## Phases

All start once `site/hosts` and `http/body-streaming` are merged. P1 and P2 to P3 are independent and
can run in parallel; P4 needs P1 to P3; P5 needs P4; P6 and P7 follow.

| Phase | What | Done when |
|---|---|---|
| P1 | fcgi crate: `opening`, `stdin`, `stdin_end`; the 18-value description; `pass_field` and the status range | `request-order-streamed`, `params-exact`, `pass-fields`, `status-range`; `tests/fcgi_fpm.py` passes with the streamed request |
| P2 | http crate config: `php`, `front`, `static`, several index names, in site blocks; `docs/config.md` | `conf-code`, `conf-ok`, `conf-nophp` |
| P3 | http crate dispatch: `php_split`, `dispatch` over the filesystem facts as inputs | `only-php`, `split-sound`, `front-only-missing`, `no-source`, `dispatch-plain`, `host-known` |
| P4 | tlsweb HTTP/1.1: `accept4` with address and `getsockname`; the upstream in the slot; `socket`, `connect` and the upstream fd in `Allows.antt` and `Lib.antt`; dispatch on the head; STDIN as a streaming handler; reply head and chunked body; 502/503/504; deadlines; caps | `connect-configured`, `script-checked`, `stdin-exact`, `no-truncated-body`, `reply-exact`, `no-truncated-reply`, `upstream-closed`, `php-bounded`, `upstream-deadline`, `InOrder`; `tests/tlsweb_php.py` |
| P5 | h2 crate and tlsweb HTTP/2: parked PHP streams, 4 upstreams per connection, CONTINUATION on send, DATA from STDOUT within the windows, RST_STREAM paths, idle rule | `H2Order` with the PHP moves; `tests/h2_php.py`, h2spec with a PHP site |
| P6 | Controls, matrix rows (FCGI-PLAN.md C-004, C-006, C-008, C-009, C-017 from "passed through" to proved end to end; RFC 3875 server rows), `release.sh` | every control refused, `tools/release.sh` passes |
| P7 | Rig: `slot/php.conf`, the acceptance run, the README's slot section; the owner's benchmark round | the comparison above; HTTP-PLAN.md progress line |

## Decisions settled with the owner (2026-12-21)

Unix socket only (D1); same paths in tlsweb and FPM (D2); the script-like segment list in PHP sites
only (D7); 411 for bodies of unknown length (D14); `server_port` line, default 443 (D11, D30);
PHP's reason phrase when it gives a valid one, else the table (D19); STDERR dropped, PHP logs through
php.ini (D25); 64 upstreams per process, 4 per HTTP/2 connection, 5 s wait then 503 (D28).

## Decisions settled with the owner, second round (2026-12-21)

- PHP never runs in `location` folders (D3).
- `static PREFIX` for upload folders (D5).
- No server cap on PHP bodies by default, optional `body_max` (D13, D31).
- PHP's `Content-Length` kept and enforced (D32).
- A directory without an index stays 404, as Caddy (RFC 9110 15.5.4 allows 404 to hide what exists).
- Dot segments stay 404. Relative references such as `url(../../img/x.jpg)` in a stylesheet are
  resolved by the browser against the stylesheet's URL (RFC 3986 5.2) before it sends the request, so
  the server receives `/img/x.jpg`: that use is not affected. Only hand-made requests carry `..`.

## Decisions settled with the owner, third round (2026-12-22)

Raised by P2 and P3; each decided by the owner, 2026-12-22, as proposed. The code applies them.

- **O1. HTTP_HOST with an absolute-form target.** D11 passes every field as received, but the 421 check
  (and so D12's `host-known`) looks at the target's authority, not at the Host field, when the target is
  in absolute form (RFC 9112 3.2.2: the server then ignores Host). Decided: `HTTP_HOST` is the checked
  authority (`req_host`, specs/Php.antt), replacing the Host field's value; `SERVER_NAME` is its name.
  Passing the Host field as received would let an unchecked name reach PHP.
- **O2. Index names in a location of a PHP site.** D3 serves locations as files only; with the PHP
  default `index.php index.html` the first name is script-like. Decided: a location's folders use the
  first index name that is not script-like (`index.html` if none).
- **O3. A front script under a location or a static prefix.** Decided: refused per request (404, with
  `only-php` proved), not at start.
- **O4. `server_port` (D30) and `body_max` (D31)** are config lines but in no phase's list. Decided:
  P4 reads them with the wiring, in the same separate pass as the PHP lines.

## Decisions settled with the owner (2026-12-22)

O5: a chunked body of at most 16384 bytes, which the reader already holds whole, goes to PHP with its decoded
length as `CONTENT_LENGTH`; 411 stays only for a chunked body over 16384 bytes (D14, amended).
The 16384 bytes are counted as sent, chunk framing included, so an upload whose content is just under 16384 bytes
can get 411.

O6: PHP's `Content-Length` is dropped on a 204 only; HEAD and 304 keep it (D32, amended).

O7: a name too long for the kernel (ENAMETOOLONG) counts as a missing path: the front controller where the site has
one, else a plain 404 (D8, amended). Joomla aliases may be up to 400 characters, so a long title can pass 255 bytes,
and no file can have such a name. ELOOP and EXDEV stay a plain 404. A too-long name ending in `.php` is a missing
script, never sent to PHP. This is not what P4 had recommended (a plain 404 for all three).

## Decisions settled with the owner after P4 (2026-12-22)

All as recommended (O13 during P5):

- **O8. `Expect: 100-continue` with a small body.** The reader holds a body of at most 16384 bytes whole before it
  looks at the site, so that 100 goes out on the head, before FPM is tried (D17, amended); D17 holds above that size.
  The client loses at most 16 KiB of upload when FPM is down.
- **O9. A streamed body closes the connection.** After a body over 16384 bytes the reply says `Connection: close`,
  so nothing is ever mistaken for a next request. HTTP/1.1 only; HTTP/2 has no such cost.
- **O10. Waiting for a place at PHP goes by slot, not by arrival** (D28, amended). The wait is at most 5 s either way.
- **O11. PHP sites over HTTP/2 until P5** (over: P5 serves them, see its progress notes). Every request to a site with PHP gets 404 over HTTP/2, its static files
  too, so no source can leak and no page comes without its files. No `php` line on a live site before P5.
- **O12. A client that half-closes its side** (FIN after the request) while PHP runs ends the request, as D25 of
  FCGI-PLAN.md has it for a client that goes away.
- **O13. A small HTTP/2 body without `content-length`** (D14, amended). Decided: as O5 for HTTP/1.1. At most 16384 bytes
  are held until END_STREAM, before the lookups, and go to PHP with their number as `CONTENT_LENGTH`; past 16384
  bytes the answer is 411, whether or not the body came whole, so it does not depend on timing. The wait is under the body
  deadline (30 s, plus 1 s per 16 KiB; then RST_STREAM) and takes no place at PHP. What a connection can hold this way:
  at most 65535 bytes over all its streams, since the connection's window is given back only as PHP takes the
  bytes (`Held` in `h2/proofs/ServeStream.antt`, proved); so not streams times 16384.
- **O14. The time an HTTP/2 body has, when PHP is the slow one** (2026-12-22). Decided: the time a stream's bytes wait at the
  server for FPM does not count against the client's body deadline (30 s plus 1 s per 16 KiB, BODIES-PLAN.md D15); the 60 s
  of D27 bound it. The time counts when nothing of the stream waits for FPM, as over HTTP/1.1, and also while the request
  waits for its end without `content-length` (O13) or for a place at PHP (at most 5 s, D28). Before, the deadline ran whatever FPM
  did: a script that read nothing for 47 s lost its upload (FPM's socket takes about 280 KB meanwhile). It takes a pool
  with `enable_post_data_reading` off, or every PHP worker busy: else PHP reads the content before the script runs.

## Decisions settled with the owner after P6 and P7 (2026-12-23)

O15 to O17 came from P6, O20 to O22 from P7; each decided as recommended.

- **O15. REMOTE_ADDR from the socket.** The params carry the peer and local addresses the connection's state holds
  (`php-reads`), but no theorem says that these are the ones `accept4` and `getsockname` gave. Decided: tested now (the
  suites use a client address that differs from the server's), the proof later: both addresses in the contracts of `start` and
  of the accept loop and in `Settled`, so that `php-reads` starts at the system call, with no change of code. Since 2026-12-23
  the loop's state holds the client's address as `accept4` gave it (`peer-kernel`, ACCESS-PLAN.md phase 1); `Settled` is still to follow.
- **O16. How long a client can stay, over a whole connection.** One number does not exist: a connection may ask
  again as long as it finishes its requests, and each one renews the 10 s of idle time. Decided: limits per step only. Each step
  proves that no deadline is set more than 60 s ahead while PHP works (`bound`), that a request past its deadline ends in that
  step (`late`), that the wait for a place is not renewed (`waits`), and that the sweep leaves no slot past its deadline
  (`sweep-done`).
- **O17. The Script-URI asked for again** (RFC 3875 §3.3, FCGI-PLAN.md C-027). `SCRIPT_NAME`, `PATH_INFO` and
  `QUERY_STRING` should name a URL that runs the same script with the same values. Decided: test only, over HTTP/1.1 and HTTP/2, no
  theorem.
- **O20. Raw `[ ] | \ ^ ` { }` in a query.** RFC 3986 allows these only percent-encoded; browsers send them raw in a query (WHATWG
  URL, query percent-encode set), pages of WordPress and Joomla have such links, and nginx passes them on. Decided: accepted in the query
  only, for every site, over HTTP/1.1 and HTTP/2, and passed to PHP as received. The path stays strict, and a space, controls, `"`, `<`,
  `>`, `#` and bytes from 0x80 on stay refused everywhere. It is a stated step away from RFC 3986 (RFC 9112 3.2 says a server SHOULD
  answer an invalid request-line with 400).
  - Specs (`http/specs/Lib.antt`): `uri_chars` is RFC 3986's grammar, as `target_chars` was; `query_raw` the eight; `query_chars` a
    query with them; `target_chars` is strict up to the first `?` and `query_chars` after it. Origin form and absolute form both use it.
  - Proved (`http/proofs/Query.antt`): a target is an RFC 3986 path, then a query (`target-split`; without `?`, `target-path`); all that RFC 3986
    allows is accepted (`uri-target`); each of the eight is refused before the first `?` (`raw-path-refused`, `raw-bare-refused`)
    and accepted at any place between two parts of a query (`raw-accepted`); the bytes named above are in no accepted target (`never-in`).
  - What takes the query further: `REQUEST_URI` and `QUERY_STRING` have it byte for byte (`uri-origin`, `from_q`). The `Location` we write, the
    301 of a folder, was made of the path alone; since REDIRECTS-PLAN.md O9 it keeps the query, the eight percent-encoded, and stays a valid URI (`folder-h1`). tlsweb logs no target.
- **O21. More content types.** Decided: the common fonts, images, video, audio, archives and documents (`ctype_more`; the
  list is in `docs/config.md`), still with `nosniff`; anything else stays `application/octet-stream`. What could run script:
  - `svg` is `image/svg+xml` and `html` is `text/html`, as before.
  - `xml` is `text/xml`, as nginx has it. **This is more permissive than before**: it was a download, and now a browser that opens
    the file shows it as a document, where an element in the XHTML or SVG namespace can hold a script. It gives nobody more than the `svg` and
    `html` files of the same folder already do, and feeds, sitemaps and other readers want the type. Without a charset, so that
    the file's own XML declaration counts (RFC 7303). An upload folder open to strangers must refuse `xml` as it must `svg` and `html`;
    WordPress and Joomla refuse `xml` and `svg` uploads by default.
  - `xhtml`, `xht`, `xsl`, `shtml`, `mhtml` and `swf` stay downloads (`downloads` in `http/proofs/Site.antt`).
- **O22. `SERVER_SOFTWARE`.** WordPress offers clean addresses among its ready-made permalink choices only for servers it knows
  by name (nginx, Apache, Caddy, IIS). Decided: keep `rattle-web` (D11) rather than claim to be another server; the
  README of the rig says what to do (a custom structure, or the filter `got_url_rewrite`).

## Open decisions from P7 (2026-12-22)

- **O23. Many small flushed pieces** (left for later, 2026-12-23). Since TCP_NODELAY each piece PHP flushes leaves in its own packet over HTTP/1.1: a script
  that flushes 2,000 pieces of 100 bytes went from 51 to 53 replies a second to 34 to 35 (4 connections, demos box), at 37 ms of
  CPU a reply instead of 24; over HTTP/2 nothing changed. Pages that flush a few times do not notice. Idea for later: put
  the pieces already waiting on the FastCGI socket into one record and one write, never waiting for more. The head and the
  body of a small reply in one write is the same kind of gain.

## Progress

- 2026-12-21: plan drafted (branch plan/php-fastcgi), against `site/hosts` (plan drafted, no code yet)
  and `http/body-streaming` (phases done, not merged).
- 2026-12-21: owner's answers: D1, D2, D7, D14, D28 as drafted; `server_port` line (D30); PHP's
  reason phrase when valid (D19); STDERR dropped (D25). Still open: PHP in locations, upload folders,
  body cap, PHP's Content-Length, dot segments and directories without an index.
- 2026-12-21: second round: all settled (D3, D5, D13 with D31, D32, both 404s); no open decision left.
- 2026-12-21: P1 done in the fcgi crate. `opening`, `stdin` (0 < length ≤ 16384, a precondition) and
  `stdin_end` (`request-order-streamed`, `streamed-ok`; `request` is now the opening, then the body
  stream: `request-split`); the description has 18 values, the four new ones slots 14 to 17, always
  sent, the caller giving `https` and `200` (`params-exact` restated, `metas-18`); `pass_field` and
  `passed` (`pass-fields`), `status_of` (`status-range`), `reason_of` (PHP's phrase only when Status
  has a nonempty valid one, D19), `clen_of` (D32, `clen-one`). `tools/fcgiverdict.sh` passes, 72 of 72
  PHP-FPM checks with the streamed request, 21 new `fcgi*` controls refused.
- 2026-12-22: P2 and P3 done in the http crate (branch php/config-dispatch, from main 5cf1ff1, before
  `site/hosts` merged). New module `http/src/php.rt` with `specs/Php.antt`, `proofs/Php.antt`: the PHP
  lines are a second pass over the file (`pconf`), run once the site parser accepted it, with its own
  errors (41 to 55); block 0 is the default site, block i the i-th `host` line's, so it needs nothing of
  `site/hosts` and the merge touches only three `pub`s in site.rt. Until P4, the site parser still
  refuses `php`, `front`, `static` and several index names, so no server serves `.php` source in the
  meantime. Proved: `conf-code` (pconf equals its spec), `conf-ok`, `conf-nophp`; `dispatch` over the
  lookups' kinds as inputs (kp, kix, kf) with `only-php`, `split-sound` (and `split-front`),
  `front-only-missing`, `no-source` (and `no-source-index`), `dispatch-plain`, `host-known` (HTTP/1.1 and
  HTTP/2, on main's names; restated with `known ns` when `site/hosts` merges). Open decisions O1 to O4.
  Checks on 725da8e (GitHub Actions): Release check green (trials, `check.sh`, `release.sh` with the
  verdicts and every suite), 17 of 17 `php:` controls refused by proof (one survivor on the first run
  showed a redundant static check in dispatch, removed). For P4: kind 4 is ENOENT/ENOTDIR only; give ELOOP its own kind (dispatch answers
  any other kind 404 without the front controller).
- 2026-12-22: the owner accepted O1 to O4 as proposed; no open decision left.
- 2026-12-22: merged main b2ac181 (name-based sites, keep-alive) into php/config-dispatch; only
  controls.txt conflicted (both sides kept). `pconf`'s blocks still match the site parser's (block i is
  the i-th `host` line's). `host-core`, `host-known` and `host-known-h2` restated over the sites names:
  `site_req ns` / `site_route ns` imply `allows ns (host_name a)` (not `known ns`, which misses wildcard
  matches; an empty name is the server_name, `rhost`, so P4 builds `SERVER_NAME` from `hname`).
- 2026-12-22: P4 started (branch php/p4-tlsweb, from main f7e6fab), in slices that each pass. Done:
  `admit` calls `accept4` with an address buffer, then `getsockname` on the new connection, and the slot
  keeps both addresses (cf397e8; `Accepted` in specs/Lib.antt is now accept4 then getsockname, one more
  `Partway` state; 2 controls refused by proof). `pconf` reads `server_port` (D30) and `body_max` (D31) as
  O4 decided (f95370c; errors 56 to 60; `conf-ok` also gives a body_max of at least one byte, new
  `conf-port`; 7 controls refused by proof, one equivalent mutant found and its redundant check removed).
  Left for P4, in this order: the site parser accepting the PHP lines together with tlsweb running `pconf`
  and keeping each site's options; a `php_req` in the http crate (every method but TRACE and CONNECT,
  raw target and query, framing, `req_host` for O1, `hname` for `SERVER_NAME`); ELOOP as its own lookup
  kind; the description of D11 and the HTTP/1.1 reply head and chunks as pure functions; then the
  upstream in the trace model: a PHP stage of the slot holding the upstream descriptor, new `Move`s for
  socket, connect, epoll_ctl_add, its writes, reads and close, PHP stages not `closable` (so every end
  closes the upstream first: `upstream-closed`), upstream descriptors in `holds`/`Unheld`, the event
  lookup among upstreams, `Ans` gaining PHP's reply for `InOrder`, the 60 s deadline in Deadline.antt,
  the 64-upstream cap; and `tests/tlsweb_php.py`. The fcgi crate joins tlsweb's deps (BUILD, the dev and
  verdict scripts, release.sh). Open decision O5.
- 2026-12-22: P4, the pure parts (before the upstream). New modules, each function proved equal to its spec:
  `http/src/preq.rt` (`php_req`: which requests may go to PHP, every method but TRACE and CONNECT; `php_len`:
  413 over the cap, 411, 400, 501; `desc`: D11's 18 values; `php_fields`: O1's Host) with `php-host`, `len-cap`,
  `uri-origin`, `desc-18`, `no-host`, `one-host`, `no-chunked`; `http/src/prep.rt` (`rframe`, `php_head`, `chunk`,
  `last_chunk`, `own_reply` for 400 to 504) with `head-wf`, `te-once`, `te-only`, `close-ends`, `chunks-exact` (the
  chunks decode to exactly PHP's bytes), `chunks-done`, `chunks-open` (without the last chunk the body has not
  ended). O5 is one constant, `preq::HELD` (false: 411, as D14); the proofs cover both values. The refused lookups
  (EXDEV, ENAMETOOLONG, ELOOP) are kind 6, their 404 unchanged. `fcgi::cgi::heads` merges fields in place instead of
  copying the list for every field. The site parser leaves the PHP lines to `pconf`; tlsweb runs it at start and
  keeps each site's options (`Site`'s fifth part), and `pready` refuses a config with a `php` line or several index
  names until PHP is served (`ready-plain`: what starts is dispatched as before). `tests/fcgi_fpm.py` sends raw
  HTTP/1.x requests through these functions to a real PHP-FPM and reads the replies with Python's `http.client`,
  18 MiB in chunks included: 126 of 126 checks. Left for P4: the upstream in the trace model with its goals, the
  lookups `dispatch` needs (the path, each index name, the front script), the `pready` gate's removal, the fcgi crate in
  tlsweb's deps, `tests/tlsweb_php.py`. Open decisions O5, O6, O7.
- 2026-12-22: O5 decided by the owner (D14 amended) and in the code: `preq::HELD` is gone, `php_len` gives a chunked
  body the reader holds whole its decoded length, under the site's cap. `chunked-whole` (it goes to PHP only when read
  to its end, `CONTENT_LENGTH` being the length of the decoded bytes) and `chunked-late` (411 otherwise) replace
  `no-chunked`; `len-cap` covers it. `tests/fcgi_fpm.py` has the sizes against PHP-FPM through the probe;
  `tests/tlsweb_php.py` gets the same cases with the upstream. Open decisions: O6, O7.
- 2026-12-22: P4, the reply side as a pure engine, `fcgi/src/up.rt` (no I/O, not in tlsweb yet): `reply` takes one
  record and says what the client gets (nothing, the header block, body bytes, whole, failed with 502 or 503, cut),
  `frame` takes the framing chosen for that block. Proved: `head-exact` (the block and the bytes kept are STDOUT, cut
  at its first empty line), `reply-exact` (the body given is STDOUT after the block; none for HEAD, 204, 304),
  `reply-length` (a whole reply has exactly PHP's `Content-Length`), `whole-end` (whole only on END_REQUEST with
  REQUEST_COMPLETE, in the body), `no-early-body`, `fail-status`, `held-small` (the block held is under 16384 bytes),
  `reply-ok`. These are the pure halves of `reply-exact`, `reply-length`, `no-truncated-reply` and `php-bounded`; the
  I/O halves come with the upstream. The search for the block's end resumes where it stopped, so a block in small
  records is read once. `tests/fcgi_fpm.py` runs every HTTP reply through it (141 checks: a worker killed before and
  after the head, `Content-Length` too short and too long, 300 small records, reads of 1 and 7 bytes).
- 2026-12-22: main 4223153 merged (request costs, Expect as a list). P4, the sending side, pure, in `fcgi/src/up.rt`:
  `opened` (the opening), `wrote`, `room` (no content while bytes wait, D15), `give` (one STDIN record), `finish` (the
  empty record, once). Proved over any order of these and any partial writes: `stdin-exact` (once ended and all taken,
  the socket got exactly `streamed` of the pieces given), `no-truncated-body` (until `finish` it got no more than the
  opening and the pieces' records), `stdin-size`. The probe sends through it, at most 5000 bytes a write (141 checks).
  tlsweb now depends on the fcgi crate and its scripts sync it; no code of it is called there yet.
  Next, the I/O half in tlsweb, HTTP/1.1 only: a stage `php` of the slot (client keys and record numbers, the upstream
  descriptor, `T`, `R`, the bytes read from FPM, the content decoder, what waits for the client); moves for the lookups,
  `socket`, `connect`, `epoll_ctl` add, a write of `T`'s bytes, a read, a record taken by `reply`, a client record sealed,
  and the close; a `php` stage is never `closable`, so every end goes through the upstream's close (`upstream-closed`).
  D17: `continued` is held back when the head is for PHP, and sent by the `php` stage once the opening is written.
  An event on an upstream steps its slot at once, found by a lookup among upstreams, never through the once-a-second
  `wake`; the 60 s deadline (D27) stays in the slot's `until`, which `expire` checks on every round.
- 2026-12-22: P4, HTTP/1.1 requests are served by PHP-FPM. `tlsweb/src/plan.rt` (where a request goes, pure),
  `tlsweb/src/php.rt` (the state of a request at PHP, pure) and `tlsweb/src/upstream.rt` (its system calls). A request
  to a site with PHP is parked, and the sweep of the same round makes its lookups, then sends the file, the server's
  own reply, or a FastCGI request. Only a request that needs PHP waits for one of the 64 places; files and the
  server's own replies go on. The start-up refusal (`pready`, error 61) is gone. In the model: moves for the lookups
  and `connect` (`pfile`, `pserved`, `pown`, `pdown`, `pwait`, `pgo`), one move per call on the connection to FPM, and
  its close; the reply is in `InOrder`; the static move asks that the request is not PHP's. Named theorems
  (`tlsweb/proofs/Goals.antt`): `connect-configured`, `script-checked`, `upstream-closed`. The contract of
  `upstream::aim` bounds every wait at 60 s. `tests/tlsweb_php.py`: 126 checks with PHP-FPM 8.3 and a stub responder
  (100 MiB up, 32 MiB down to a slow reader, FPM killed before and after the head, 64 silent requests, 503 after 5 s,
  504 after 60 s, no descriptor left). Two bugs it found: a 100 sent when FPM was down, and files refused with 503
  while the places were taken. At most 64 slots have a request at PHP: main's loop invariants
  carry it (`fpm_count`), from the contracts of `links`, `start`, `touch`, `admit` and `depart`. Left in P4: the image moved to PHP 8.4 as planned, the benchmark on the demos box. Open decisions: O6 to O12.
- 2026-12-22: O5 (its detail), O6 and O7 decided by the owner; D8 and D32 amended. O7 needed more than the error's kind:
  the path filter refused a segment over 255 bytes before dispatch, so such an address never reached the front
  controller. Dispatch now has its own reading of the path (`path_map`). Open decisions: O8 to O12.
- 2026-12-22: both PHP tests run on `php:8.4-fpm` (8.4.29), the digest the rig pins: `tests/tlsweb_php.py` 159 checks,
  `tests/fcgi_fpm.py` 142. Left in P4: the benchmark on the demos box.
- 2026-12-22: what many small FPM records cost (review of P4). `php::next` copies what is left of a 16 KiB read for every
  record it takes. Measured in Docker on the development Mac (small runs, not a load test), CPU of tlsweb per reply:

  | 100000 body bytes, in records of | 16000 | 1000 | 100 | 16 | 4 | 1 |
  |---|---|---|---|---|---|---|
  | CPU, ms | 2.7 | 2.9 | 5.8 | 22 | 79 | 292 |

  So 2.9 us for a one-byte record. The same copying with nothing sent, 30000 one-byte STDERR records, costs at most
  0.25 us a record, parsing included: the copying is at most 9 %, and the rest is mostly one TLS record sealed and
  written for each. The code stays. A turn of 256 steps (32 since the hardening round of 2026-12-24) is 128 such records, about 0.4 ms. Another
  connection's request beside that load took 0.8 ms at the median and 3.2 ms at worst, against 1.0 and 3.5 ms beside
  16000-byte records. `tests/tlsweb_php.py` bounds both ratios (161 checks). Not done: records already read could share one
  TLS record, which would cut most of this cost; it would also lift a limit, since a reply of more than 1048576 small
  records is cut at the connection's record limit.
- 2026-12-22: P4 merged; O8 to O12 decided by the owner, all as recommended, so no code changed for them. The release
  check passes on the branch (159 PHP checks, h2spec 146 of 146), and all 74 controls of P4 are refused by a proof. On
  the demos box, sites without PHP, against the build before it: HTTP/1.1 keep-alive 25,500 req/s (25,700), with
  AES-128-GCM forced 25,500 (23,600), full handshakes 249/s (222), resumed 1,164/s (1,280). HTTP/2 was low in that round
  (48,700 against 57,700), so it was run again with the builds alternating, five runs each: 62,400 req/s against 63,900,
  less than the spread between runs of one build. PHP itself is not benchmarked yet (P7). Not deployed.
  Left for P5: a contract for the slot's `wait` flag. Without one, a mutant that clears it renews the 5 s wait (D28)
  without end and is caught only by the 503 check of `tests/tlsweb_php.py`.
- 2026-12-22: P5 started. The wait for a place at PHP (D28) has a contract: `begin` says a request that finds none keeps
  its deadline, `aim` and `start` keep it while the request waits, and `on_event` leaves it alone at an event of the
  client. Before, every event of a waiting client gave it 5 more seconds, so a client that went on sending could wait
  without end. Four controls, one per function, each refused by a proof. `tests/tlsweb_php.py` runs its four parts at the
  same time, each with its own server and PHP-FPM, and can run one of them alone.
- 2026-12-22: P5, the pure half: what the `h2` and `http` crates need for PHP over HTTP/2. tlsweb does not use it yet:
  it tells `h2` that no site has PHP, so PHP sites still answer 404 over HTTP/2 (O11).
  - Requests: `start_site` takes one flag per site. A request to a site with PHP is handed to the host at its HEADERS, with
    the fields HTTP/1.1 would have (request line with `HTTP/2.0`, `Host` from `:authority`), so the
    dispatch and description of P4 can be used as they are; `fcgi` already joins separate cookie fields with `; `. Its body is kept and credited only as it is taken (D15),
    without the 64 MiB cap of other bodies (D13); one that does not match its `content-length` is reset
    (`php-parked`, `php-body-short`, `php-body-whole`, and evaluated cases on real frames).
  - Replies: a head of any length with CONTINUATION frames, content cut to both windows and the frame size, an end, an
    early end (D18) and a broken reply (`ServePhp.antt`): only the end carries END_STREAM, and what is sent is what was given.
  - O13 is decided (as O5) and not in the code at this point: a small body without `content-length`.
  Left in P5: the PHP streams in tlsweb with `H2Order` restated and the goals of P4 for them, the end of the 404
  stopgap, `tests/h2_php.py`, h2spec with a PHP site, and `release.sh`.
- 2026-12-22: P5, the tlsweb half. Requests to a site with PHP that come over HTTP/2 go through the same lookups and
  the same description as over HTTP/1.1, its static files too, and reach PHP-FPM.
  - How: a connection (tag 4) keeps two lists, the requests at PHP (at most 4) and those that wait. Each at PHP has its
    own connection to FPM and moves one step at a time, in turn, at most 32 steps per turn of the connection (256 until 2026-12-24). A request
    waits at most 5 s for a place, then gets 503; the 64 places are shared with HTTP/1.1. A body without
    `content-length` waits for its end first (O13).
  - The 404 of O11 is gone. One line of it stays on purpose: on a site with PHP, only paths the dispatch refuses reach
    the plain file code, which answers 404, so that code cannot send a source file even by mistake.
  - Proved. `H2Order` has the PHP moves (`Pm`, `Hstep`). `connect-configured2` and `script-checked2`: the socket is the
    site's own and the script was found just before. `streams-exact`, over a whole connection: every stream at PHP follows
    `Trip`, from which `reply-exact2` (its DATA is the start of what PHP's records gave, after exactly one head, and END_STREAM
    comes only with all of it and after END_REQUEST with REQUEST_COMPLETE) and `stdin-exact2` (FPM's socket got the records of
    the client's content and nothing else, the empty one only after all of it). `upstream-closed` covers up to four
    connections to FPM per client. `php-bounded`: at most 4 per connection and 64 in total. `upstream-deadline`: contracts on
    every step (a deadline never later than 60 s from now, a request past its deadline is ended in that step) and on the
    wait (5 s, never renewed).
  - Only tested: the deadlines in real time, fairness between streams and connections, the costs, what PHP itself does, and
    events for a descriptor closed or reused within one epoll batch.
  - `tests/h2_php.py`, 191 checks against PHP-FPM 8.4 and the stub, h2spec 146 of 146 on a file and on a script of a PHP
    site. Its client sends no frame a test did not ask for, so a reply that waits for the client's next frame fails.
    100000 one-byte records of PHP over HTTP/2 cost 200 to 360 ms of CPU, as over HTTP/1.1. `release.sh` runs and requires
    the suite.
  - No assumption added and no contract weakened. Open: O14. Left for P6 and P7 as planned.
- 2026-12-22: O14, on its own branch after P5.
  - Rule (`h2/specs/Serve.antt`): a body has a start and, while it is stopped, the time since when. A stopped one is never overdue;
    when it goes on, its start moves by the time it was stopped (`stop_clk`). tlsweb stops it when FPM would not take
    all the bytes it was given, and lets it go on once FPM has them all (`hstop` in `Hstep`), in a step of its own that is taken
    only when the two disagree: an upload FPM keeps up with never asks for it.
  - Proved (`h2/proofs/BodyTime.antt`): after a stop from a to t a body is overdue exactly t - a later than it would have been
    (`stop-uncounted`); asked twice changes nothing; a body never stopped has the old rule (`running-as-before`); and nothing
    a client sends, no sweep and no other call of the host stops one (`step-clear` and its like), so sites without PHP and the
    test sink keep their rule. In tlsweb: a request with nothing left to do has its time as its bytes for FPM say (`timed` of
    `step`), and stopping it leaves FPM's own deadline alone (`clock`).
  - So a client cannot stay by it: a byte it sends is taken by FPM, and its time runs, or is not, and FPM's 60 s run, which only
    progress renews (FPM takes or gives bytes, or the client takes output of PHP), never more bytes from the client. Not proved: that bound over a whole connection in one theorem.
  - Specs changed: `overdue` (D15) has the new condition, `Hstep` one more move. No assumption added, no other contract changed.
  - Tested against PHP-FPM (`slow` in `tests/h2_php.py`): 1 MiB to a script that reads nothing for 52 s arrives whole; one that reads
    nothing for 60 s is 504; a client that stops sending is cut off after 10 s, one that sends a byte a second after 30 s; and
    20 s of PHP are given back once. The build before fails the first, the second and the last of these. The part takes 80 s beside
    `places`, which takes as long. Eleven new controls, each refused by a proof.
- 2026-12-22: P6, controls, matrix rows and release evidence.
  - Controls: 114 new, 1261 in all. Until now most mutated the code, which shows only that the code is its spec; `prefix@NAME`
    mutates a spec and is refused only when the proof of NAME, a theorem of the goals or a lemma that carries it, is
    what fails. One control had survived on main (what epoll watches when a slot starts to write): `on_event` now says it
    (`Watched`), with no change of code.
  - Proved: the params are the encoding of the request's own values (`params-sent`), over HTTP/1.1 (`php-reads`) and HTTP/2
    (`php-reads2`); and over HTTP/1.1 FPM's socket gets the start of the request made for the client's bytes, each once and in
    order (`request-exact`, `stdin-exact1` in `tlsweb/proofs/Http1.antt`), which P5 had for HTTP/2 only. So the values of
    C-004, C-007, C-008, C-009 and C-017 go from the request to FPM's socket. `own-h2` names the two fields we add.
  - Not proved: the address of the client from `accept4` (O15), one bound on a connection's life (O16), the Script-URI (O17,
    tested), the rows of RFC 3875 marked Excluded in FCGI-PLAN.md.
  - Not covered by a control of its own: `php-bounded`, `upstream-deadline` and `conf-code` have no theorem; they are contracts
    of the code, and controls of the code break those.
  - `release.sh` now builds `fcgiprobe` and requires `tests/fcgi_fpm.py` (FCGI-PLAN.md O-4), and requires the HTTP/2 file, mapping and
    host suites and the SNI suite, which ran only if present. The PHP suites call from an address that is not the server's.
  - Contracts: `on_event` stronger, none weaker. No assumption added.
- 2026-12-22: P7, WordPress 7.2 and Joomla 6.2.2 behind tlsweb on the rig (branch php/p7-rig).
  - `rigs/php/slot/php.conf` has both sites, and `./rig.sh up` puts tlsweb in the slot. `./rig.sh accept` (158 requests over each protocol against
    nginx) passes: 121 replies are the same, 37 differ only as `rigs/php/known.py` lists, each rule with its decision; any other difference, or a
    rule no case needs, fails. tlsweb over HTTP/1.1 against itself over HTTP/2: 0. The broken nginx is still caught (89 cases), and so is
    tlsweb without its `front` lines (88).
  - `./rig.sh browser slot`: Chromium logs in, publishes, uploads and reads on both sites over both protocols. Two steps fail, both for O20.
  - Found with the rig, fixed on main: the last small write of an HTTP/1.1 reply waited for the client's delayed ACK (`HTTP-PLAN.md`, TCP_NODELAY).
    A one-line script with 8 connections went from about 180 req/s to about 7500. Two checks in `tests/tlsweb_php.py` that the build before fails.
  - Benchmark (rigs/php/README.md): a one-line script 8012 req/s over HTTP/1.1 and 9712 over HTTP/2, nginx 8774 and 9889; WordPress's home page 26.7
    and 26.6, nginx 27.5 and 26.7. Static files over HTTP/2 against 21a9025, before O14, three alternating runs each: 1 KB 14922 req/s against
    15132, 59 KB 541 against 557, 1 % and 3 % less, runs of one build being up to 4 % apart.
  - What the applications need and tlsweb lacks is listed in the rig's README. Open: O20 to O23.
- 2026-12-23: O15, O16, O17, O20, O21 and O22 decided by the owner, all as recommended (branch php/o20-o21); O23 stays for later.
  - O20 and O21 are in the code; both change what a site without PHP answers. Theorems and types: see the decisions above.
  - `target_chars` accepts more than before, which is O20 itself. No other contract changed and no assumption added.
  - Row M-015 of `conformance/requirements.md` (400 for an invalid request-line, a SHOULD) goes from Proved to Excluded, for O20.
  - `rigs/php/known.py` has no rule for O20 any more: `./rig.sh accept` passes, 122 replies the same as nginx's and 36 with only listed
    differences, and `./rig.sh browser slot` has no failed step over either protocol. `tools/release.sh` passes.
- 2026-12-23: O15 closed for the visitor's address: `REMOTE_ADDR` is the address `accept4` gave with the connection, carried through the specification (ACCESS-PLAN.md phase 3).
