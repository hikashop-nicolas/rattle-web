# FastCGI plan · draft of 21 December 2026

The next milestone after HTTP/2 is a proved web server that hosts a PHP CMS (WordPress or Joomla) through PHP-FPM. PHP-FPM speaks FastCGI 1.0, so this plan adds a FastCGI client library, `fcgi/`, held to the same standard as `h2/`: a readable spec, code whose contract equals it, theorems about the spec, negative controls, and a test against a real PHP-FPM. Plugging it into tlsweb (which URLs go to PHP, the front-controller rule) is a later step, after the folder-serving work and the URL-mapping config land. Decisions to confirm are at the end (D1 to D10, those marked **owner** need an answer).

Sources: the FastCGI Specification (Open Market, 1996, version 1.0; section numbers below are its own), RFC 3875 (CGI/1.1) for the params and the reply, RFC 9110 for status codes.

## What FastCGI is, in short

The web server opens a connection to the application (PHP-FPM) and sends *records*: an 8-byte header (version, type, request id, content length, padding length), the content, then up to 255 bytes of padding. A request is a BEGIN_REQUEST record (role Responder), the CGI environment as name-value pairs in PARAMS records ended by an empty PARAMS record, then the request body in STDIN records ended by an empty STDIN record. The application answers with STDOUT records (a CGI reply: header lines, a blank line, the body), STDERR records (log text), and one END_REQUEST record with an exit status. Without FCGI_KEEP_CONN the application closes the connection after END_REQUEST.

## Scope

1. **Records** (§3): header, padding, name-value pairs (§3.4), the bodies of BEGIN_REQUEST, END_REQUEST, ABORT_REQUEST, GET_VALUES and its result, UNKNOWN_TYPE.
2. **Request engine** (§5, §6.2, Appendix B): one Responder request per connection. Builds the bytes to send; reads the reply records and turns them into events; enforces limits. Pure: bytes and a state in, an event and a state out, no I/O (as the h2 engine).
3. **CGI params** (RFC 3875 §4.1): the meta-variables built from a request description, header fields as `HTTP_*`, httpoxy closed.
4. **The CGI reply** (RFC 3875 §6): split STDOUT into header lines and body, read `Status`, `Location` and `Content-Type`, refuse malformed or oversized header blocks.
5. **A test against PHP-FPM**: a small Rattle program speaks to a real `php:8.x-fpm` in a throwaway container.

### Excluded, and why

| Feature | Why |
|---|---|
| Multiplexing (several request ids on one connection, §3.3, FCGI_MPXS_CONNS) | PHP-FPM does not multiplex (it answers FCGI_MPXS_CONNS 0). One request per connection keeps the engine's state to one stream. |
| FCGI_KEEP_CONN and connection reuse (§5.1, §3.5) | The application closes after END_REQUEST. Reuse is a later, measured optimization (D3). |
| Authorizer and Filter roles (§6.3, §6.4), the FCGI_DATA stream | WordPress and Joomla run as Responders. |
| The application side (§2: starting applications, FCGI_LISTENSOCK_FILENO, FCGI_WEB_SERVER_ADDRS) | We are the web server; PHP-FPM manages its own processes. |
| NPH scripts, CGI `Script-URI` and `PATH_TRANSLATED` | Not used by PHP-FPM applications. |

## Decisions (all settled with the owner on 2026-12-21)

- **D1. Folder and crate.** `fcgi/` with `src/`, `specs/`, `proofs/`, as `h2/`; it depends on `std` only, not on `http`, so it can be proved and tested alone. `fcgidev.sh` and `fcgiverdict.sh` mirror the h2 scripts. The test program is a separate binary package `fcgiprobe/`.
- **D2. One request id, 1, per connection, Responder role, flags 0** (no FCGI_KEEP_CONN). Management records (request id 0) are not expected during a request and are a protocol error there.
- **D3. No connection reuse (decided 2026-12-21).** A connection per request costs a connect on a Unix socket (microseconds), and nginx also opens one per request by default. Reuse needs FCGI_KEEP_CONN, a pool, and a proof that a reply never bleeds into the next request: later, only if the benchmark box shows connect time matters.
- **D4. Padding.** Every record we send is padded to a multiple of 8 bytes, as §3.3 recommends; padding we receive is skipped unread, whatever its bytes.
- **D5. Chunking.** PARAMS and STDIN are cut into records of at most 65528 bytes (the largest multiple of 8 below 65536), each nonempty, then the empty record that ends the stream.
- **D6. Limits (decided 2026-12-21).** All spec constants with negative controls:
  - no total for STDOUT: the engine hands over each record as it comes, so the caller streams the body and holds nothing but the header block. CMS downloads that need an access check (shop downloads, backups, exports) go through PHP, so a cap would break them; timeouts (D7) bound a stalled reply instead.
  - CGI header block 16384 bytes (nginx's default `fastcgi_buffer_size` is 4 or 8 KiB; WordPress plugins send long CSP and Set-Cookie lines),
  - total STDERR 65536 bytes,
  - one record's content: 65535 (the header's limit).
  A limit hit is an error event; the caller closes the connection (and may send ABORT_REQUEST) and answers 502.
- **D7. Stalls and timeouts belong to the caller (decided 2026-12-21).** The engine has no clock; the caller decides how long to wait, and on a timeout sends ABORT_REQUEST or just closes. For the integration, as nginx does: about 5 s to connect (FPM down or full gives 502 fast), 60 s between reads (then 504), and no total timeout: PHP's `max_execution_time` and FPM's `request_terminate_timeout` bound a script, and slow admin work (imports, backups) must not be cut.
- **D8. Header fields to `HTTP_*`** (RFC 3875 §4.1.18): name upper-cased, `-` to `_`, prefix `HTTP_`. Dropped: `Proxy` (httpoxy, CVE-2016-5385, checked on the converted name, so no case or spelling slips through), `Content-Type` and `Content-Length` (sent as `CONTENT_TYPE`, `CONTENT_LENGTH`), and any name containing `_` (nginx and Apache drop them too: `X_Forwarded_For` would otherwise collide with `X-Forwarded-For`). `Authorization` is forwarded (decided 2026-12-21): RFC 3875 lets a server withhold it, but WordPress application passwords and Joomla's API token need it, and nginx forwards it.
- **D9. Duplicate request fields are merged by the library (decided 2026-12-21).** After the D8 conversion, fields with the same CGI name become one param: values joined in order with `, ` (RFC 9110 §5.3), `HTTP_COOKIE` with `; ` (cookie crumbs, RFC 9113 §8.2.3). Proved: no two params share a name (`merged-uniq`), and each holds exactly the joined values of the fields with its name (`merged-values`). Sending duplicates would let PHP keep only the last one, so a second header could hide the first.
- **D10. The CGI reply.** Lines end in LF or CR LF; the header block ends at the first empty line; a bare CR, a NUL, an obs-fold or a line that is not `token ":" value` refuses the block (502). `Status: NNN reason` gives the status; with no Status, a `Location` that is an absolute URI gives 302 (§6.2.3) and anything else 200. A local redirect (`Location: /path` with no Status, §6.2.2) is reported as such; decided for the integration (2026-12-21): send it to the client as a 302 rather than re-running the request inside the server (no loop to guard). PHP never produces it anyway: `header("Location: /x")` adds `Status: 302` itself.

## Proof strategy

As for `h2/`: one spec definition per rule, the specification's text quoted above it; code proved equal to it (`ensures { result ≡ specs.f ... }`); theorems about the spec in `fcgi/proofs/`; evaluated cases (byte strings checked by `refl`) next to them.

| Theorem | Statement |
|---|---|
| `rec-roundtrip` | Parsing a rendered record gives back its type, id, length and padding; its content reads back; what follows is untouched. |
| `parse-inside`, `parse-extends` | A record the parser accepts lies inside the input; bytes after it change nothing (the parser reads nothing past what it reports). |
| `render-unique` | A byte string is the rendering of at most one list of records. |
| `nv-roundtrip` | A name-value pair (1- or 4-byte lengths) reads back. |
| `request-order` | The request is BEGIN_REQUEST, nonempty PARAMS records, the empty PARAMS, nonempty STDIN records, the empty STDIN, nothing else; the PARAMS contents joined are the params, the STDIN contents joined are the body. |
| `own-id` | Every event the engine delivers (STDOUT, STDERR, END_REQUEST) comes from a record for request id 1. |
| `ends-at-end` | After END_REQUEST the engine is done and consumes nothing more; a reply ends exactly at its END_REQUEST record. |
| `bounded` | The STDERR total never exceeds its limit; a record that would pass it is refused before its bytes are delivered. STDOUT has no total (D6). |
| `merged-uniq`, `merged-values` | After merging (D9) no two HTTP_* params share a name, and each holds the values of the fields with its name, joined in order. |
| `httpoxy` | No parameter named `HTTP_PROXY` is ever sent, whatever the request. |
| `params-exact` | The params are exactly the meta-variables of the description and the converted fields it keeps; the name of each is the RFC 3875 §4.1.18 conversion. |
| `split-exact` | The header block and the body joined are the STDOUT stream; the block ends at the first empty line, and none comes before it. |

## Phases

| Phase | Content | Done when |
|---|---|---|
| F1 | Records, name-value pairs, record bodies | Code equal to spec; round trip, inside, extends, unique |
| F2 | Request bytes and the reply engine, limits | `request-order`, `own-id`, `ends-at-end`, `bounded` |
| F3 | CGI params | `httpoxy`, `params-exact` |
| F4 | CGI reply | `split-exact`, Status and Location cases |
| F5 | PHP-FPM test harness | hello, POST echo, headers and Status, big reply, STDERR, a dying script, FPM limits |
| F6 | Controls, release, matrix | `fcgi*` controls refused; harness decision recorded |
| F7 (later, other session) | tlsweb integration | URL mapping, front controller, 502 and 504 replies |

## Requirements (FastCGI 1.0 and RFC 3875, client side)

Status: **Proved** (a theorem or a code contract equal to the spec), **Tested** (the PHP-FPM harness), **N/A** (application side or not for a client), **Excluded** (see above).

| ID | Source | Requirement | Status |
|---|---|---|---|
| F-001 | §3.3 | Record header: version, type, requestId (2 bytes), contentLength (2 bytes), paddingLength, reserved | Proved |
| F-002 | §3.3 | We send version FCGI_VERSION_1 | Proved |
| F-003 | §3.3 | A record of another version is refused | Proved |
| F-004 | §3.3 | contentLength at most 65535; we never send more | Proved |
| F-005 | §3.3 | The receiver ignores padding (any bytes) | Proved |
| F-006 | §3.3 | Records we send are padded to a multiple of 8 (recommended) | Proved |
| F-007 | §3.3 | Request id 0 is for management records only | Proved |
| F-008 | §3.4 | Name-value pairs: lengths below 128 in one byte, else four bytes with the high bit set | Proved |
| F-009 | §3.4 | Lengths up to 2^31 - 1 | Proved |
| F-010 | §3.5 | Without FCGI_KEEP_CONN the application closes the connection after END_REQUEST | Tested |
| F-011 | §4.1 | FCGI_GET_VALUES with empty values, on request id 0 | Proved |
| F-012 | §4.1 | FCGI_GET_VALUES_RESULT read as name-value pairs | Proved |
| F-013 | §4.1 | FCGI_MAX_CONNS, FCGI_MAX_REQS, FCGI_MPXS_CONNS asked for | Proved (query), Tested (PHP-FPM 8.3 answers only FCGI_MPXS_CONNS=0, as §4.1 allows) |
| F-014 | §4.2 | FCGI_UNKNOWN_TYPE recognized (we send no unknown management type) | Proved |
| F-015 | §5.1 | BEGIN_REQUEST: role (2 bytes), flags, 5 reserved bytes | Proved |
| F-016 | §5.1 | Role FCGI_RESPONDER; flags 0 (no FCGI_KEEP_CONN) | Proved |
| F-017 | §5.2 | PARAMS is a stream ended by an empty PARAMS record | Proved |
| F-018 | §5.3 | STDIN is a stream ended by an empty STDIN record, sent even with no body | Proved |
| F-019 | §5.3 | STDOUT and STDERR from the application are byte streams; an empty record ends them | Proved |
| F-020 | §5.3 | Data on a stream after its end is refused | Proved |
| F-021 | §5.4 | ABORT_REQUEST (empty) to abort a request | Proved |
| F-022 | §5.5 | END_REQUEST: appStatus (4 bytes), protocolStatus, 3 reserved; content exactly 8 bytes | Proved |
| F-023 | §5.5 | protocolStatus REQUEST_COMPLETE, CANT_MPX_CONN, OVERLOADED, UNKNOWN_ROLE reported to the caller | Proved |
| F-024 | §6.2 | Responder flow: BEGIN, PARAMS, STDIN, then STDOUT and STDERR, then END_REQUEST | Proved, Tested |
| F-025 | §6.2 | "the Web server sends up to CONTENT_LENGTH bytes on FCGI_STDIN" | Proved (body sent whole), Tested |
| F-026 | §3.3 | Records for another request id are refused | Proved |
| F-027 | §8 | Type numbers and constants | Proved |
| F-028 | §6.3, §6.4 | Authorizer and Filter roles, FCGI_DATA | Excluded |
| F-029 | §3.3, §4.1 | Multiplexing, FCGI_MPXS_CONNS | Excluded |
| F-030 | §2 | Application start-up (listen socket, FCGI_WEB_SERVER_ADDRS) | N/A |
| C-001 | RFC 3875 §4.1.2 | CONTENT_LENGTH: the body's length; not set without a body | Proved |
| C-002 | §4.1.3 | CONTENT_TYPE: the request's Content-Type; not set without one | Proved |
| C-003 | §4.1.4 | GATEWAY_INTERFACE = CGI/1.1 | Proved |
| C-004 | §4.1.5 | PATH_INFO as given by the URL mapping | Proved (passed through) |
| C-005 | §4.1.7 | QUERY_STRING always set, empty when there is none | Proved |
| C-006 | §4.1.8 | REMOTE_ADDR | Proved (passed through) |
| C-007 | §4.1.12 | REQUEST_METHOD | Proved (passed through) |
| C-008 | §4.1.13 | SCRIPT_NAME | Proved (passed through) |
| C-009 | §4.1.14, §4.1.15, §4.1.16 | SERVER_NAME, SERVER_PORT, SERVER_PROTOCOL | Proved (passed through) |
| C-010 | §4.1.17 | SERVER_SOFTWARE set | Proved |
| C-011 | §4.1.18 | HTTP_* from header fields: upper case, `-` to `_` | Proved |
| C-012 | §4.1.18 | Content-Type and Content-Length not repeated as HTTP_* | Proved |
| C-013 | §4.1.18 | Duplicate fields merged into one | Proved, Tested |
| C-014 | httpoxy | No HTTP_PROXY, whatever the request | Proved |
| C-015 | D8 | Field names with `_` dropped | Proved |
| C-016 | §4.1.1, §4.1.6, §4.1.9 to §4.1.11 | AUTH_TYPE, PATH_TRANSLATED, REMOTE_HOST, REMOTE_IDENT, REMOTE_USER | Excluded (optional, not set) |
| C-017 | PHP | SCRIPT_FILENAME, DOCUMENT_ROOT, REQUEST_URI, HTTPS=on | Proved (passed through), Tested |
| C-018 | §6.2 | Reply: header lines, a blank line, the body | Proved |
| C-019 | §6.3 | A header line is `name ":" value`; malformed blocks refused | Proved |
| C-020 | §6.3.3 | Status: a three-digit code and a reason | Proved, Tested |
| C-021 | §6.2.2 | Local redirect (`Location: /path`, no Status) reported | Proved |
| C-022 | §6.2.3 | Client redirect (absolute Location, no Status) is 302 | Proved |
| C-023 | §6.3.1 | Content-Type passed on | Proved, Tested |
| C-024 | §6.3 | No CR, LF or NUL in a header value we pass on (response splitting) | Proved |
| C-025 | D6 | Header block larger than 16384 bytes refused | Proved, Tested |

## Open items

- O-1: closed; see "Test harness".
- O-4: a FastCGI step in `release.sh`. Only the verdict build of `//fcgi:fcgi` is there now; the PHP-FPM run joins the release when tlsweb serves PHP (F7), since a release proves the server, not a test tool.
- O-2: GET_VALUES at start-up, to size the pool from FCGI_MAX_CONNS, belongs to the integration.
- O-3: the reply's `Content-Length` from PHP and hop-by-hop fields: filtered by the integration, which owns framing.

## Test harness

`tests/fcgi_fpm.py` (host, Python 3 and Docker) starts a throwaway `php:8.3-fpm` container with `--network none`, test scripts mounted read-only and a pool override (`listen` on a Unix socket in a tmpfs, `pm = static`, `request_terminate_timeout = 3s`, `post_max_size = 1M`, `fastcgi.logging = 1` so PHP's log lines reach FCGI_STDERR). Each case runs `fcgiprobe` (built by `./fcgiprobe.sh`) inside the container with `docker exec`: the probe reads its case as name-value pairs on stdin, makes one request through the proved library on the socket, and prints what the reply engine and the CGI split saw. The probe is the only unproved code (`#[unconfined]` I/O); the record bytes, the order, the limits and the parsing are the library's.

Why this shape: no TCP port on the host, no network, nothing left behind (`--rm`), and the probe uses the same build queue and container as the trials. FPM's documented behaviours seen there: a logged warning or fatal error arrives on STDERR with `fastcgi.logging`, a missing script is `Status: 404` with "Primary script unknown" on STDERR, `request_terminate_timeout` closes the connection without END_REQUEST (the probe sees EOF or a reset).

Run: `./fcgiprobe.sh && python3 tests/fcgi_fpm.py out/fcgiprobe` (72 checks since PHP-PLAN.md P1, 126 since P4).

## Progress

- 2026-12-21: plan drafted; F1 records proved (round trip, inside, extends, unique).
- 2026-12-21: F2 to F4 proved (request order, reply engine and its limits, CGI params with httpoxy, reply split, header fields, status and redirects); `./fcgiverdict.sh` passes.
- 2026-12-21: F5 harness: 52 of 52 PHP-FPM checks pass. F6: 36 `fcgi*` controls in `controls.txt`, `release.sh` builds `//fcgi:fcgi`.
- 2026-12-21: decisions settled with the owner. D6: no STDOUT total (streamed); D9: duplicates merged in the library and proved. 53 of 53 PHP-FPM checks pass, 41 `fcgi*` controls refused.
