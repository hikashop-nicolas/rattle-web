# Static files plan · draft of 21 December 2026

tlsweb serves the files of one configured folder, over HTTP/1.1 and HTTP/2, held to the same standard as the rest: a readable spec, code proved equal to it, theorems about the spec, and every system call in the order `tlsweb/specs/Lib.antt` allows. The plain `web` binary keeps its one page. Later steps (several `location` mappings, redirects, access rules, extra headers, then FastCGI or the native CMS) are out of scope, but the config format and the code leave room for them.

## What changes, in short

Today the reply to a request is a number `k` (`reply_req`), and the content of every reply is a constant: the 15-byte page, or a short explanation. Ranges are numbered too (206 numbers 16 and up, all within 15 bytes). A file has a size and a modification time that are only known after system calls, and its content can be large. So:

1. A **config file** read once at start says whether there is a site, and where.
2. A **path filter** turns the request target into a relative path made of safe segments, or refuses it (404).
3. tlsweb **opens** that path beneath the site's root directory (one `openat2` with `RESOLVE_BENEATH`), reads its size and times (`fstat`), and closes it.
4. A pure **file reply** (in the http crate) decides status and fields from the request and the file's metadata: 200, 206, 304, 412, 416, 301 to the slash form, 403, 404, with ETag and Last-Modified built from the metadata.
5. tlsweb **sends the content in pieces** of at most 2^14 bytes, one per TLS record, read with `pread64` as the socket takes them, so a file is never whole in memory.

## Decisions

Taken on 2026-12-21 by this branch; the ones marked *(owner)* are also listed under Open decisions.

- **D1. Pure parts in the http crate, system calls in tlsweb.** The config parser, the path filter, the content type table, the validators and the file reply are a new module `http/src/site.rt` (spec `http/specs/Site.antt`, proofs `http/proofs/Site*.antt`), pure like the rest of the crate. Only tlsweb makes system calls. No new crate, so no script changes.
- **D2. Config format: one directive per line.** `/config/rattle.conf`, read once at start with the same `slurp` as the certificates (at most 64 KiB). A line is `name value`, separated by spaces or tabs; `#` starts a comment line; blank lines and a CR before LF are allowed. Today's directives:
  - `root PATH`: the site's folder, an absolute path of safe segments (rule of D3), at most 1024 bytes. Required, once.
  - `index NAME`: the file served for a directory, one safe segment. At most once; default `index.html`.

  Names reserved for later steps, refused today with "not supported yet": `location`, `redirect`, `allow`, `deny`, `header`. Any other name, a missing or extra value, a second `root` or `index`, or a bad value refuses to start: the server writes `rattle.conf:LINE: REASON` to stderr and exits with code 27. No config file (ENOENT): today's built-in page, so the live site keeps working unchanged. Any other open or read error: exit 27 too. The parser is proved to terminate, to stay within the file, and to accept exactly the configs the spec `conf` describes (`conf-code`, `conf-sound`). Later directives fit without breaking anything: `location /prefix /folder` and `redirect /from CODE /to` take more values on one line, `header NAME VALUE` the rest of the line.
- **D3. Path filter (the headline proof).** The target's path (origin form, or the path of an absolute-form target; the query is dropped) is split on `/`. Each segment is percent-decoded. The request is refused with 404 if any decoded segment:
  - is empty, except the last one (a trailing slash: the directory form), so `//` is refused;
  - starts with `.`, which covers `.`, `..` and every dotfile (`.git`, `.env`, `.htaccess`);
  - contains a byte below 0x20, 0x7f, `/` (from `%2f`) or `\` (from `%5c` or a raw backslash), so NUL (`%00`) is refused too;
  - is longer than 255 bytes, or the path has more than 32 segments;
  - or a `%` is not followed by two hex digits.

  A raw backslash cannot reach this point (the request-target parser refuses it), so the rule only matters after decoding. The result is a list of segments and whether the path ended with `/`. Theorems: the code equals the spec (`site-path`); every segment it gives is safe (`path-safe`: non-empty, no `/`, no NUL, no `\`, no control byte, does not start with `.`); and the relative path built from them (segments joined with `/`) therefore never contains a `..` or `.` component, never starts with `/`, and contains no NUL (`rel-beneath`). Uniform 404 for every refused path: no difference between "refused" and "missing".
- **D4. Opening beneath the root with openat2.** At start, the root is opened once with `openat(AT_FDCWD, root, O_RDONLY | O_DIRECTORY | O_NOCTTY | O_CLOEXEC)`; the descriptor lives as long as the process. Each file is then opened with one `openat2(rootfd, rel, {O_RDONLY | O_NOCTTY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW, 0, RESOLVE_BENEATH | RESOLVE_NO_SYMLINKS | RESOLVE_NO_MAGICLINKS})`. Why openat2 rather than `O_NOFOLLOW` per component: one call per open instead of one per segment, and the kernel checks the whole walk atomically against concurrent renames; the Rattle library already models it, and its `may_start` accepts these flags. `RESOLVE_NO_SYMLINKS` refuses every symbolic link on the way (inside the root too): a link answers 404. `O_NONBLOCK` keeps a FIFO from blocking the loop; anything that is not a regular file or a directory answers 403. Two guards, each enough alone: our segments cannot climb (D3), and the kernel refuses to leave the root (D4). Assumed, not proved: the kernel implements `RESOLVE_BENEATH` as documented (Linux 5.6 and later). The I/O spec states, for every `openat2` in a trace (`FOpen`, `Probe`, `Piece` in `tlsweb/specs/Lib.antt`): its directory is the root descriptor opened at start, its path is `tpath (target q index)`, which is `rel` of safe segments or a path no file has (`target-string`, `path-safe`), its flags and resolve flags are the constant `how` above, and a descriptor it gave is closed by the same move (`Probe` and `Piece` end with `FClose`). Every call of a move is allowed by `Midway` while the move is under way, so no other call can come between the open and its close. Proofs: `tlsweb/proofs/Files.antt`.
- **D5. Open, use, close within one step; reopen for each piece.** A file descriptor never outlives the function that opened it. The reply step opens, `fstat`s, closes. Each later piece of content opens again, checks with `fstat` that size, modification time and time of the last change (ctime, since the hardening round of 2026-12-24: `cp -p` and rsync can keep the other two) are unchanged (else the connection is closed: the length promised in the head can no longer be kept), reads at most 16384 bytes with `pread64` at its offset, and closes. Cost: three extra calls per 16 KiB record. Gain: no descriptor in the connection table, so nothing to close on the many ways a connection ends (timeouts, EOF, errors), no descriptor exhaustion from slow readers, and a proof of "every file opened is closed" that is local to one function. *(owner: if the benchmark shows the reopen matters, keep the descriptor in the slot instead; the proof then moves to every end of a connection.)*
- **D6. Replies.**
  - Content-Type from the last extension, compared without case: `html` text/html; charset=utf-8, `css` text/css; charset=utf-8, `js` text/javascript; charset=utf-8, `json` application/json, `svg` image/svg+xml, `png` image/png, `jpg` image/jpeg, `gif` image/gif, `webp` image/webp, `ico` image/x-icon, `txt` text/plain; charset=utf-8, `pdf` application/pdf, `woff2` font/woff2, and (owner, 2026-12-21) `htm` as `html`, `mjs` as `js`, `jpeg` image/jpeg, `wasm` application/wasm, and (owner, 2026-12-23) the fonts, media, archives and documents of `ctype_more` (PHP-PLAN.md O21; list in `docs/config.md`); anything else application/octet-stream. Every file reply carries `X-Content-Type-Options: nosniff`.
  - ETag: strong, `"SIZE-SEC-CHANGED"` in lowercase hex of the size, the modification time in seconds and the time of the last change (ctime, seconds and nanoseconds in one number; until 2026-12-24 the modification time's nanoseconds), so two writes in one second of the same size still differ, and so does a copy that keeps the old date. Last-Modified: the modification time, but never later than Date (RFC 9110 8.8.2.1).
  - Conditional requests, If-Range and one byte range as today (RFC 9110 13.2.2 order; 206, 416 with `bytes */SIZE`, several ranges answered whole), with the file's validators and size instead of the page's.
  - Cache-Control `no-cache` on 200, 206 and 304, as the page; HSTS on every reply, as today.
  - A directory without a trailing slash: 301 with `Location: PATH/` (the request's own path, still encoded; the query is dropped). With a trailing slash: the index file in it, else 404 (no listings).
  - Errors: ENOENT, ENOTDIR, ELOOP, EXDEV, ENAMETOOLONG: 404; EACCES, EPERM, or not a regular file: 403; anything else (EMFILE, EIO): 500, and the connection closes. The 404 text no longer says the server has one page when a site is configured.
  - GET and HEAD read files; OPTIONS 204, the other methods 405 or 501 as today.
- **D7. HTTP/2 serves the same files.** The serve layer stays pure. Its connection state gains one field, the site's queue (`Fs` in `h2/specs/Serve.antt`): `None` without a site, so the server without a config behaves and is proved as before. With a site, a complete GET or HEAD that the built-in page would answer is parked as a wanted request (`Wq`: stream, path, HEAD, fields) instead. tlsweb takes it (`next_want`), reads the clock, opens and stats the file as over HTTP/1.1, computes the reply (`site_resp`) and hands it back (`fanswer`): HEADERS, and the stream joins the list of files being sent. For the bytes, the serve layer says which stream may send how much (`want`: at most 16384, within the stream's and the connection's windows and what is left), tlsweb reads that piece (reopened, D5) and gives it back (`give`: DATA, END_STREAM on the last bytes), or resets the stream with INTERNAL_ERROR when the file changed (`freset`); the connection lives on. `H2Order` gains the two moves `h2filed` and `h2piece`. ALPN is unchanged. Long term, the cleaner shape is h2 as protocol only, with one application layer shared by HTTP/1.1 and HTTP/2; this field is the first step towards it (moving the parking decision to the host and the built-in page into a handler is a later refactor).
## Phases

| Phase | What | Proofs and tests |
|---|---|---|
| S1 | Config parser (`http/src/site.rt`), docs in `docs/config.md` | termination, bounds, code equals spec, accepted config satisfies the spec |
| S2 | Path filter, content types, validators, the pure file reply | `site-path`, `path-safe`, `rel-beneath`, reply grammar as `render-ok` |
| S3 | tlsweb startup: config file, root directory, the error message; I/O spec for opening beneath the root | `Legal` extended; `opened-beneath`, `opened-closed` |
| S4 | HTTP/1.1 file replies in tlsweb: stat at reply time, pieces per record with backpressure | `in-order` restated with file replies; slow-reader tests |
| S5 | HTTP/2 file replies: serve layer asks for pieces within the windows | `H2Order` restated; h2spec, nghttp, curl |
| S6 | Socket tests (H1 and H2) in a throwaway folder, negative controls, matrix rows, release | `tests/tlsweb_static.py`, `controls.txt`, `release.sh` |

## Decisions taken by the owner

Settled on 2026-12-21:

1. **D5 reopen per piece**: kept; revisit only if the benchmark shows the reopen matters.
2. **D7 interim**: moot, S5 landed in the same branch; ALPN unchanged.
3. **D6 extensions**: `htm`, `jpeg`, `mjs`, `wasm` added.
4. **D3 double slashes**: refused (404), the strict side.
5. **Errors other than "missing" or "forbidden"**: 500 and close.

## Progress

- 2026-12-21: plan drafted (branch web/static-files).
- 2026-12-21: S1 to S4 done. The connection's `Src` holds the request path, the offset, what is left and the file's size and time; each piece runs `target` again on the path rather than keeping the descriptor (D5). `target` also refuses an index that is not one safe segment (a config cannot give one, but the path proof then needs no premise). A piece at an offset past 2^63 is refused (the stat size is below 2^63, so it never happens). The 301 drops the query. `tests/tlsweb_static.py` (60 checks, HTTP/1.1) and 26 controls added. S5 (HTTP/2) not started: over HTTP/2 the server still answers its built-in page, see open decision 2.
- 2026-12-21: S5 done (D7 as above). Over HTTP/2 a site's 404 no longer speaks of one page (it was the built-in reply). `tests/h2_static.py` (curl, nghttp with small windows and several streams, a file changed mid-reply, h2spec with a site) runs in release.sh in the h2tools image. D6 extended with four types. S6: controls appended to `controls.txt`.
