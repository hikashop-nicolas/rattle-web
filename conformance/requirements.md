# Requirements matrix: RFC 9112, RFC 9110, RFC 9111, RFC 9113, RFC 7541 and RFC 7301

This index links requirements to the project’s evidence. Look up the section and keyword in the linked RFC for the normative text. IDs follow document order within each RFC. A row can cover several keywords.

[RFC 9112](https://www.rfc-editor.org/rfc/rfc9112.html) · [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html) · [RFC 9111](https://www.rfc-editor.org/rfc/rfc9111.html) · [RFC 9113](https://www.rfc-editor.org/rfc/rfc9113.html) · [RFC 7541](https://www.rfc-editor.org/rfc/rfc7541.html) · [RFC 7301](https://www.rfc-editor.org/rfc/rfc7301.html)

## Counts

| | Proved | Tested | Not applicable | Excluded | Open | Rows |
|---|---:|---:|---:|---:|---:|---:|
| RFC 9112 | 56 | 1 | 53 | 1 | 0 | 111 |
| RFC 9110 | 172 | 1 | 127 | 16 | 0 | 316 |
| RFC 9111 | 6 | 0 | 69 | 0 | 0 | 75 |
| RFC 9113 | 161 | 1 | 56 | 21 | 0 | 239 |
| RFC 7541 | 16 | 0 | 4 | 0 | 0 | 20 |
| RFC 7301 | 7 | 0 | 1 | 0 | 0 | 8 |
| All | 418 | 3 | 310 | 38 | 0 | 769 |

No Open row is left (HTTP/1.1 since 2026-12-20; HTTP/2 since phase H7, 2026-12-21, branch h2/h7, which classified the last 79: 72 Proved, 1 Tested, 1 Not applicable, 5 Excluded with an open item each, see the gap list). The counts were recomputed from the rows on 2026-12-21, and again after open item O-1 (branch h2/reset-memory) made T-029, T-046, T-047 and T-069 Proved, after O-2 (branch tlsweb/hsts: T-214 stayed Excluded for O-3, its HSTS half Proved), after O-3 (branch tls/ticket-rotation: T-214 Proved, no HTTP/2 row is Excluded for now), and after the close proofs (branch h2/close-proofs) made T-044, T-045, T-120, T-121 and T-211 Proved (T-038 stays Tested: it is about timing), and after request bodies (branch http/request-bodies, `BODIES-PLAN.md` D9) made S-135, S-136, S-137, S-140, S-141, S-143, S-144 and S-158 Proved (S-138, S-139, S-142 and S-250 stay Excluded until the FastCGI handler). Proved rows that also have a socket test name it; "Tested" is used only where no proof covers the row.

## How to read the evidence

- Spec names (`decide`, `framing`, `by_method`, ...) are definitions in `http/specs/Lib.antt`; theorem names (`head-sound`, `chunked-complete`, ...) are in `http/proofs/`; `needs-host` is in the web crate's `proofs/`. Every public function of `http/src/lib.rt` is `#[total]` and its contract equates it with the spec of the same name, so a property of the spec holds for the binary.
- **spec `answer`/`decide` = contract of `answer`**: the reply is `answer xs`, a function of the bytes read; `http::answer`'s contract pins the code to it, and the web crate's trace spec (`Legal`) says that exactly these bytes are written. "Never read" means that `decide` and `framing` look only at the request line and the Host, Content-Length and Transfer-Encoding fields (tlsweb also reads Connection, `conn_ok`).
- **fixed replies (`reply_bytes`, `response_at`, `open_bytes`)**: every reply is one of the constant byte lists `r200` to `r505`, `r413`, `r414`, `r421`, `r431` (closing) or `o200`, `o204`, `o404`, `o405` (tlsweb, kept open), followed for errors by their explanation `t400` to `t431` unless the request was HEAD, so the property is read off those constants. These rows are proved by construction today; Phase 3 replaces the constants with a serializer and has to carry them over with its response-grammar theorem.
- **smoke "name"** is a case in `smoke.py`, **conformance "name"** a case in `tests/conformance.py`; `./check.sh` runs both on the verified `web` binary. `tests/conformance.py` also checks, on every reply: a status line with a reason phrase, no bare CR or LF, no Transfer-Encoding, no repeated field, Date first as an IMF-fixdate, Content-Length unless 204 or 304, `Connection: close`, and that the server closes.
- Two binaries serve HTTP: `web` (plaintext, one request per connection, lingering close) and `tlsweb` (HTTPS, keep-alive and pipelining). Rows about persistence name tlsweb's proofs; the socket tests run on `web` only.
- **Not applicable**: the row binds only a client, user agent, proxy, gateway, intermediary, cache, or registration (IANA, specification authors). Generic "sender" and "recipient" rows always apply to the server.
- **Excluded**: a deliberate gap: no built-in handler serves POST, PUT, DELETE or PATCH (405, the content read and dropped; rows that bind only a handler acting on them are Proved vacuously, those that need an application wait for the FastCGI handler, `BODIES-PLAN.md` D9; the one exception is the test sink, POST or PUT to `/.rattle/sink` on the built-in page only, which reads the content as a stream, keeps nothing and answers 204, 400 or 413, D16, so those rows stay vacuous), TRACE and CONNECT get 405 (D7), no authentication, no Upgrade, no content codings or negotiation, or a statement with no content of its own. For HTTP/2, the Excluded list of `HTTP2-PLAN.md`: server push, h2c (Upgrade and prior knowledge), priorities, CONNECT, and D5 (no 400 before a reset). HTTP/2 rows Excluded "for now" are gaps found while closing the matrix (H7), each with an open item in `HTTP2-PLAN.md` (H7 status) that would lift it: five at first, none since open items O-1 to O-3 were done.
- **HTTP/2 evidence**: spec names (`frame_check`, `our_settings`, `ping_ack`, ...) are in `h2/specs/Lib.antt`, theorems (`err-*`, `sent-*`, `vec-*`, `frame-roundtrip`, ...) in `h2/proofs/Frames.antt`, the end of a connection (`step-shuts`, `client-goaway`, ...) in `h2/specs/Close.antt` (a spec module, so that tlsweb's proofs can use them); ALPN names (`alpn_of`, `ee_h11`, `alpn-h2-h11`, ...) are in `tls/specs/Lib.antt` and `tls/proofs/Lib.antt`, the `refused` move and `refused-stopped` in tlsweb. An **Open** row's evidence starts with its planned status ("planned Proved", "planned Tested") and names the theorem of `HTTP2-PLAN.md` meant to carry it (`one-reply`, `window-respected`, `fields-clean`, ...). Rows of RFC 9110 that HTTP/2 inherits are not repeated: `reply-is-http` (H5) carries the HTTP/1.1 rows' evidence over.

## RFC 9112, HTTP/1.1 (rows M-001 to M-111)

| Id | § | Keyword | Role | Status | Evidence |
|---|---|---|---|---|---|
| M-001 | [2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-2.2) | MUST | recipient | Proved | `parse_head` contract, `head-sound`, `head-complete`: the parser reads bytes (naturals below 256), US-ASCII grammar |
| M-002 | [2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-2.2) | MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no bare CR in any reply |
| M-003 | [2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-2.2) | MUST | recipient | Proved | `parse_head` contract, `head-sound`, `head-complete`, `field_line-no-ctl`; smoke "demo embedded CR" |
| M-004 | [2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-2.2) | MUST NOT | user agent | Not applicable | user agent only |
| M-005 | [2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-2.2) | MUST | user agent | Not applicable | user agent only |
| M-006 | [2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-2.2) | SHOULD | server | Proved | `split_from` (head starts after leading CRLFs), `head-complete`; smoke "leading empty lines" |
| M-007 | [2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-2.2) | MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`) |
| M-008 | [2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-2.2) | MUST | recipient | Proved | `head-sound`, `field_line-sound` (a field line starts with a token): rejected with 400; conformance "whitespace after start-line" |
| M-009 | [2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-2.2) | SHOULD | server | Proved | `reply_of` (no parse is 400), every 400 closes; the reader stops at the first byte no valid head can hold and at the CRLF of the first line no valid head can hold (`stop`, `lstep`, `lend`; `line-dead`: such a head never parses, whatever follows), so the 400 comes without waiting for the end of the head; smoke "double space", smoke "bare LF", conformance "(no half-close)" cases |
| M-010 | [2.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-2.3) | MUST | intermediary | Not applicable | intermediary only |
| M-011 | [2.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-2.3) | SHOULD NOT | intermediary | Not applicable | intermediary downgrades only |
| M-012 | [3](https://www.rfc-editor.org/rfc/rfc9112.html#section-3) | SHOULD | server | Proved | `by_method` (unknown method is 501); smoke "unknown method", conformance "long method" |
| M-013 | [3](https://www.rfc-editor.org/rfc/rfc9112.html#section-3) | MUST | server | Proved | `limit_reply`, `response_at` (414 while the target is read); smoke "demo long target" |
| M-014 | [3](https://www.rfc-editor.org/rfc/rfc9112.html#section-3) | RECOMMENDED | server | Tested | conformance "8000-octet target" (head limit 8192) |
| M-015 | [3.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2) | SHOULD | server | Proved | `reply_of` (no parse is 400); smoke "double space" |
| M-016 | [3.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2) | SHOULD NOT | server | Proved | `head-sound`, `request_line-unique`: only exact grammar is accepted, nothing is corrected |
| M-017 | [3.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2) | MUST | client | Not applicable | client only |
| M-018 | [3.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2) | MUST | client | Not applicable | client only |
| M-019 | [3.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2) | MUST | client | Not applicable | client only |
| M-020 | [3.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2) | MUST | server | Proved | `decide`, `host_ok`; theorem `needs-host` (web); smoke "missing host", smoke "duplicate host", smoke "invalid host" |
| M-021 | [3.2.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2.1) | MUST | client | Not applicable | client only |
| M-022 | [3.2.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2.1) | MUST | client | Not applicable | client only |
| M-023 | [3.2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2.2) | MUST | client | Not applicable | client only |
| M-024 | [3.2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2.2) | MUST | client | Not applicable | client only |
| M-025 | [3.2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2.2) | MUST | proxy | Not applicable | proxy only |
| M-026 | [3.2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2.2) | MUST | proxy | Not applicable | proxy only |
| M-027 | [3.2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2.2) | MUST | server | Proved | `route_path` routes on the target; the Host value is only checked for validity (M-020); smoke "absolute-form" |
| M-028 | [3.2.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2.2) | MUST | server | Proved | `absolute_form`, `route_path`; smoke "absolute-form", smoke "absolute-form IPv6" |
| M-029 | [3.2.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2.3) | MUST | client | Not applicable | client only |
| M-030 | [3.2.4](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2.4) | MUST | client | Not applicable | client only |
| M-031 | [3.2.4](https://www.rfc-editor.org/rfc/rfc9112.html#section-3.2.4) | MUST | proxy | Not applicable | proxy only |
| M-032 | [4](https://www.rfc-editor.org/rfc/rfc9112.html#section-4) | SHOULD | client | Not applicable | client only |
| M-033 | [4](https://www.rfc-editor.org/rfc/rfc9112.html#section-4) | MUST | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): every status line has a reason phrase; conformance: status line checked on every reply |
| M-034 | [5.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-5.1) | MUST | server | Proved | `field_line-sound` (the name is a token); smoke "space before colon" |
| M-035 | [5.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-5.1) | MUST | proxy | Not applicable | proxy only |
| M-036 | [5.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-5.2) | MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`) |
| M-037 | [5.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-5.2) | MUST | server | Proved | `head-sound` (400); smoke "obs-fold", smoke "demo folded header" |
| M-038 | [5.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-5.2) | MUST | proxy | Not applicable | proxy or gateway only |
| M-039 | [5.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-5.2) | MUST | user agent | Not applicable | user agent only |
| M-040 | [6.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.1) | MUST | recipient | Proved | `chunked-complete`, `chunked-sound`, `chunked-no-early` (http/proofs/Chunked.antt); smoke "chunked" |
| M-041 | [6.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.1) | MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no reply uses a transfer coding |
| M-042 | [6.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.1) | MUST | client | Not applicable | request senders only |
| M-043 | [6.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.1) | MUST | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no reply uses a transfer coding |
| M-044 | [6.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.1) | MUST NOT | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no Transfer-Encoding in any reply; conformance: checked on every reply |
| M-045 | [6.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.1) | MUST NOT | server | Proved | `by_method`: CONNECT is never answered 2xx |
| M-046 | [6.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.1) | SHOULD | server | Proved | `framing` (`, chunked` after other codings is 501); smoke "gzip then chunked" |
| M-047 | [6.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.1) | MUST NOT | client | Not applicable | client only |
| M-048 | [6.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.1) | MUST NOT | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no Transfer-Encoding in any reply |
| M-049 | [6.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.1) | MUST | server | Proved | `framing` (Transfer-Encoding in HTTP/1.0 is 400), closing reply; smoke "transfer-encoding in 1.0" |
| M-050 | [6.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.1) | MUST | recipient | Proved | `framing`, as M-049; smoke "transfer-encoding in 1.0" |
| M-051 | [6.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.2) | MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`) |
| M-052 | [6.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.3) | MUST | client | Not applicable | client only |
| M-053 | [6.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.3) | MUST | intermediary | Not applicable | intermediary only |
| M-054 | [6.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.3) | MUST | server | Proved | `framing` (chunked not last is 400, closing); smoke "chunked not last" |
| M-055 | [6.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.3) | MUST | recipient | Proved | `cl_value`: every Content-Length element of every field line must be the same 1*DIGIT (RFC 9110 8.6 lets a recipient accept a list of identical values, D2), else 400, closing; smoke "content-length sign", "content-length list", "content-length list differs"; conformance "Content-Length values written differently are 400", "Content-Length empty element is 400" |
| M-056 | [6.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.3) | MUST | server | Proved | `framing`/`cl_value` (differing Content-Length values are 400, closing); smoke "content-length twice differs"; tlsweb_bodies "smuggling, two different Content-Length: one 400, then close" |
| M-057 | [6.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.3) | MUST | proxy | Not applicable | proxy only |
| M-058 | [6.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.3) | MUST | user agent | Not applicable | user agent only |
| M-059 | [6.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.3) | MUST | recipient | Proved | `after_body` (cut short is 400) and the connection closes; smoke "body cut short", smoke "truncated" |
| M-060 | [6.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.3) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): every reply has Content-Length or is 204 |
| M-061 | [6.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.3) | SHOULD | client | Not applicable | client only |
| M-062 | [6.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.3) | MUST | user agent | Not applicable | user agent only |
| M-063 | [6.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.3) | MUST NOT | client | Not applicable | client only |
| M-064 | [6.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-6.3) | MUST NOT | client | Not applicable | client only |
| M-065 | [7.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.1) | MUST | recipient | Proved | `chunked-complete`, `chunked-sound`, `chunk_line-sound`; smoke "chunked upper" |
| M-066 | [7.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.1) | MUST | recipient | Proved | `hexval`, `hex_from` saturate past 65535 (no overflow); conformance "huge chunk size" |
| M-067 | [7.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.1) | SHOULD | recipient | Proved | `framing`: `chunked` with a parameter is not `chunked`, so 400; conformance "chunked with a parameter" |
| M-068 | [7.1.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.1.1) | MUST | recipient | Proved | `exts`, `abnf-to-exts` (http/proofs/ExtAbnf.antt): extensions parsed and ignored; smoke "chunked ext and trailer" |
| M-069 | [7.1.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.1.2) | MUST | recipient | Proved | `cstep`: trailer lines are checked and dropped, never retained |
| M-070 | [7.1.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.1.2) | MUST NOT | recipient | Proved | `cstep` drops trailers; the reply is decided from the head; conformance "trailer not merged" |
| M-071 | [7.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.2) | SHOULD | recipient | Proved | `framing`: no compression coding is accepted (501 or 400) |
| M-072 | [7.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.3) | MUST | registry | Not applicable | IANA registrations only |
| M-073 | [7.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.3) | MUST NOT | registry | Not applicable | IANA registrations only |
| M-074 | [7.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.3) | SHOULD NOT | registry | Not applicable | IANA registrations only |
| M-075 | [7.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.3) | MUST | registry | Not applicable | IANA registrations only |
| M-076 | [7.4](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.4) | MUST NOT | client | Not applicable | client only |
| M-077 | [7.4](https://www.rfc-editor.org/rfc/rfc9112.html#section-7.4) | MUST | client | Not applicable | TE senders (clients) only |
| M-078 | [8](https://www.rfc-editor.org/rfc/rfc9112.html#section-8) | MUST | client | Not applicable | client only |
| M-079 | [9.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.2) | MUST | client | Not applicable | client only |
| M-080 | [9.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.2) | MUST NOT/SHOULD | client | Not applicable | client only |
| M-081 | [9.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.3) | SHOULD | server | Proved | tlsweb keeps connections open: `keep`, `served` (http/specs/Lib.antt), tlsweb spec `Move`; the plain `web` binary closes after each reply (allowed) |
| M-082 | [9.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.3) | MUST | client | Not applicable | client only |
| M-083 | [9.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.3) | MUST | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): closing replies carry `Connection: close`; conformance: checked on every `web` reply |
| M-084 | [9.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.3) | MUST | server | Proved | `web` closes after every reply (web trace spec `Legal`); tlsweb keeps a connection only after the request was read whole (`keeps_code`, `keep`) |
| M-085 | [9.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.3) | MUST | client | Not applicable | client only |
| M-086 | [9.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.3) | MUST NOT | proxy | Not applicable | proxy only |
| M-087 | [9.3.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.3.2) | MUST | server | Proved | tlsweb: `in-order` (`tlsweb/proofs/Order.antt`): on every run of one connection's state machine, the response bytes sent plus the rest of the one being sent are `replies` of the first n request heads `cut` from the client's opened bytes, one each, in order, the i-th dated by the i-th clock reading (`ticks`). The run is per descriptor, so on the same connection. `web` answers one request per connection |
| M-088 | [9.3.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.3.2) | SHOULD | client | Not applicable | client only |
| M-089 | [9.3.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.3.2) | MUST NOT | client | Not applicable | client only |
| M-090 | [9.3.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.3.2) | SHOULD NOT | user agent | Not applicable | user agent only |
| M-091 | [9.3.2](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.3.2) | SHOULD | intermediary | Not applicable | intermediary only |
| M-092 | [9.5](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.5) | SHOULD | server | Proved | tlsweb: `expire` sends close_notify (`notify`) before shutdown and close once a connection has keys; `Shut` (the only way a slot may end) requires close_notify written for a keyed connection, unless a write failed or no record number is left. Before keys there is nothing to protect. `web` closes idle connections with FIN (smoke "demo idle timeout") |
| M-093 | [9.5](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.5) | SHOULD | server | Proved | tlsweb: every connection is in the epoll set; a read of 0 bytes or an error is the `hangup` move, after which `serve` sends close_notify and the slot ends (`Shut`). Checked by hand on 127.0.0.1 (EOF without close_notify, see `HTTP-PLAN.md` Phase 4 status) |
| M-094 | [9.5](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.5) | SHOULD | server | Proved | Policy (`HTTP-PLAN.md` Phase 4 status): load never ends an established connection. A new connection takes only a free slot (`joined`) or, with all 256 slots busy, is closed at once with no slot changed (`ejected`); `set-keeps` (`tlsweb/proofs/Overload.antt`): filling a free slot keeps every live one |
| M-095 | [9.5](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.5) | SHOULD | client | Not applicable | client only |
| M-096 | [9.5](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.5) | SHOULD | client | Not applicable | client only |
| M-097 | [9.6](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.6) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): closing replies carry `Connection: close` (`served`) |
| M-098 | [9.6](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.6) | MUST NOT/MUST | client | Not applicable | client only |
| M-099 | [9.6](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.6) | MUST | server | Proved | `conn_ok`, `keep` (any Connection value but `keep-alive` closes); `web` always closes; conformance "connection close" |
| M-100 | [9.6](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.6) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): closing replies carry `Connection: close` |
| M-101 | [9.6](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.6) | MUST NOT | server | Proved | `keep` false stops reading; `web` serves one request per connection; conformance "nothing after close" |
| M-102 | [9.6](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.6) | MUST | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`) and `keep`: a reply with `Connection: close` ends the connection |
| M-103 | [9.6](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.6) | MUST NOT | server | Proved | as M-101; conformance "nothing after close" |
| M-104 | [9.6](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.6) | MUST/SHOULD NOT | client | Not applicable | client only |
| M-105 | [9.7](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.7) | MUST | server | Proved | tlsweb spec (`tlsweb/specs/Lib.antt`, `Move`): answers leave only in application data records (`ap_out`) |
| M-106 | [9.8](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.8) | SHOULD | client | Not applicable | client only |
| M-107 | [9.8](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.8) | SHOULD | client | Not applicable | client only |
| M-108 | [9.8](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.8) | MUST | client | Not applicable | client only |
| M-109 | [9.8](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.8) | SHOULD | server | Proved | tlsweb: a client EOF with or without close_notify is the same `hangup` move; the server answers it with its own close_notify and closes, no error. A record that does not open (a forgery, or the client's alert) also gets close_notify |
| M-110 | [9.8](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.8) | MUST | server | Proved | tlsweb: `Shut` replaces `Stopped` as the end of a slot: a connection with keys ends only once close_notify is out (`closable`), after a write that failed, or with no record number left for it; every early end (`req_step` caps, short or bad record, client EOF, read failure, record too long, idle timeout) calls `notify`. 7 negative controls |
| M-111 | [10.1](https://www.rfc-editor.org/rfc/rfc9112.html#section-10.1) | MUST | recipient | Excluded | message/http content is never interpreted |

## RFC 9110, HTTP Semantics (rows S-001 to S-316)

| Id | § | Keyword | Role | Status | Evidence |
|---|---|---|---|---|---|
| S-001 | [2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-2.2) | MUST NOT | sender | Proved | every final response is `out now k close hd` (`answer_on`, `served`), the render of a `Resp`: `http/proofs/Syntax.antt` `out-gram` proves its status-line (`status_code`, `reason_chars`), its field-lines (`fields_wf`) and each field value against that field's ABNF (`field_gram`: Date and Last-Modified IMF-fixdate for every clock reading, `imf-gram`; Cache-Control a list of directives without arguments for every reply, `cc-gram`; ETag entity-tag, Content-Type media-type, Content-Length, Content-Range, Allow, Accept-Ranges, Connection by computation on every reply, `low-gram`, `all-pgram`; any other field name fails); `render-ok` (`Render.antt`) parses the whole message; `r100-gram` for the 100 (Continue) |
| S-002 | [2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-2.2) | MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): replies hold only response elements |
| S-003 | [2.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-2.3) | SHOULD | recipient | Proved | total parser (`#[total]`), head limit `head_max` 8192, body limit `body_max` 16384; `parse_head` contract, `head-sound`, `head-complete` |
| S-004 | [2.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-2.3) | MUST | recipient | Proved | `head_max` (8192) exceeds every element the server generates |
| S-005 | [2.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-2.4) | MUST | recipient | Excluded | umbrella statement; its content is the other rows |
| S-006 | [3.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-3.3) | MUST NOT | server | Proved | spec `answer`/`decide` = contract of `answer`: the reply is a function of that request's bytes only (tlsweb: `served`); no per-connection user state |
| S-007 | [4.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.1) | RECOMMENDED | server | Tested | conformance "8000-octet target" |
| S-008 | [4.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.2.1) | MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no reply contains a URI |
| S-009 | [4.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.2.1) | MUST | recipient | Proved | `has_host`, `abs_path`; smoke "absolute-form no host" |
| S-010 | [4.2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.2.2) | MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no reply contains a URI |
| S-011 | [4.2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.2.2) | MUST | recipient | Proved | `has_host`, `abs_path` (same rule for https) |
| S-012 | [4.2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.2.2) | MUST | client | Not applicable | client only |
| S-013 | [4.2.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.2.3) | SHOULD NOT | server | Proved | one resource: `is_root` maps the empty path and `/` to it, everything else is 404 |
| S-014 | [4.2.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.2.4) | MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no reply contains a URI |
| S-015 | [4.2.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.2.4) | SHOULD | recipient | Proved | `host_chars` refuses `@`, so a target or Host with userinfo is 400; conformance "userinfo in absolute-form" |
| S-016 | [4.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.3.4) | MUST | client | Not applicable | client only |
| S-017 | [4.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.3.4) | MUST | client | Not applicable | client only |
| S-018 | [4.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.3.4) | MUST | client | Not applicable | client only |
| S-019 | [4.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.3.4) | MUST NOT | client | Not applicable | client only |
| S-020 | [4.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.3.4) | MUST | user agent | Not applicable | user agent only |
| S-021 | [4.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.3.4) | MUST/SHOULD | client | Not applicable | automated clients only |
| S-022 | [4.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-4.3.4) | MUST | client | Not applicable | automated clients only |
| S-023 | [5.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.1) | MUST | proxy | Not applicable | proxy only |
| S-024 | [5.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.1) | SHOULD | recipient | Proved | spec `answer`/`decide` = contract of `answer` reads only Host, Content-Length, Transfer-Encoding (and Connection in tlsweb); smoke "demo unknown" |
| S-025 | [5.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.3) | MUST NOT | proxy | Not applicable | proxy only |
| S-026 | [5.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.3) | MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no field name repeats in a reply |
| S-027 | [5.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.3) | MUST NOT | server | Proved | the reply is decided once the head ends (`split_head`, `stop`, `reader-stop`); earlier replies (414, 431) refuse the request |
| S-028 | [5.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.4) | MUST | server | Proved | `limit_reply` (431 past the field limit, 414 in the target); smoke "demo long fields", smoke "demo long target" |
| S-029 | [5.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.5) | MUST | recipient | Proved | `field_line-complete`, `trimmed-value`: leading and trailing OWS removed |
| S-030 | [5.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.5) | SHOULD | registry | Not applicable | field definitions (specification authors) only |
| S-031 | [5.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.5) | SHOULD | recipient | Proved | `field_vchar` accepts obs-text and values are not interpreted; smoke "demo obs-text" |
| S-032 | [5.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.5) | MUST | recipient | Proved | `field_line-no-ctl`, `parse_head` contract, `head-sound`, `head-complete` (400); smoke "demo embedded CR", smoke "demo embedded LF", smoke "NUL" |
| S-033 | [5.6.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.1.1) | MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): `Allow: GET, HEAD, OPTIONS` has no empty element |
| S-034 | [5.6.1.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.1.2) | MUST | recipient | Proved | spec `framing` with `ends_chunked`, `last_elem`, `more_elems` (empty elements and their OWS ignored, `ctrim`); smoke "chunked after empty element", "chunked before empty element", "chunked among empty elements", "gzip, empty, chunked", "only empty elements"; conformance "empty list element before chunked", "empty list element after chunked" |
| S-035 | [5.6.1.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.1.2) | MUST | recipient | Proved | as S-034 |
| S-036 | [5.6.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.3) | SHOULD/SHOULD NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): OWS is generated as one SP (`Allow`) |
| S-037 | [5.6.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.3) | SHOULD | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no RWS generated |
| S-038 | [5.6.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.3) | MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no BWS generated |
| S-039 | [5.6.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.3) | MUST | recipient | Proved | chunk-ext BWS: `abnf-to-exts`, `exts-to-abnf` (http/proofs/ExtAbnf.antt); OWS before `chunked`: `ends_chunked` |
| S-040 | [5.6.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.4) | MUST | recipient | Proved | no quoted-string value is processed; chunk-ext quoted-pairs are parsed as units (`QBody`, ExtAbnf.antt) |
| S-041 | [5.6.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.4) | SHOULD NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no quoted-string generated |
| S-042 | [5.6.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.4) | SHOULD NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no comment generated |
| S-043 | [5.6.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.7) | MUST | recipient | Proved | `http_date` contract: IMF-fixdate, rfc850-date and asctime-date; `http/proofs/Dates.antt` `read-imf`, `read-rfc850`, `read-asctime`; conformance "If-Modified-Since rfc850", "If-Modified-Since asctime" |
| S-044 | [5.6.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.7) | MUST | sender | Proved | every timestamp sent is `imf` (Date) or `w_lm` (Last-Modified, `lm-imf`): IMF-fixdate by construction (`imf_parts`); smoke checks the Date form on every reply |
| S-045 | [5.6.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.7) | MUST NOT | sender | Proved | `imf_parts`: the only spaces are the grammar's SP; `imf-value` (`http/proofs/Render.antt`) |
| S-046 | [5.6.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.7) | MUST | recipient | Proved | `year2`: a two-digit year more than 50 years ahead of the current year is read in the previous century; `http/proofs/Dates.antt` `read-rfc850` (94 is 1994), `read-rfc850-2030` |
| S-047 | [6](https://www.rfc-editor.org/rfc/rfc9110.html#section-6) | MUST | client | Not applicable | client only |
| S-048 | [6.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.2) | SHOULD | client | Not applicable | client only |
| S-049 | [6.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.2) | MUST NOT | client | Not applicable | client only |
| S-050 | [6.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.2) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): every reply is HTTP/1.1; other majors get 505 (`decide`); smoke "http/2.0" |
| S-051 | [6.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.2) | MUST NOT | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): every reply is HTTP/1.1 |
| S-052 | [6.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.2) | SHOULD | recipient | Proved | `decide` reads only the major digit and whether the minor is 0; conformance "higher minor version" |
| S-053 | [6.5.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.5.1) | MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no trailers sent |
| S-054 | [6.5.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.5.1) | MUST NOT | recipient | Proved | `cstep` drops trailers; conformance "trailer not merged" |
| S-055 | [6.5.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.5.1) | SHOULD NOT | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no trailers sent |
| S-056 | [6.5.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.5.2) | MUST | registry | Not applicable | field definitions (specification authors) only |
| S-057 | [6.6.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.6.1) | SHOULD | server | Proved | web and tlsweb read `clock_gettime(CLOCK_REALTIME)` right before each response (`Ticked` in both trace specs, `answered` move in tlsweb) and send `imf (stamp t)`; `stamp` only raises a clock before Last-Modified to it and caps it at year 9999 |
| S-058 | [6.6.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.6.1) | MUST | server | Proved | every final response is `out` = `render (dated (imf (stamp now)) ...)`: Date first, in all statuses (5xx too); `answer-ok`, `served-ok`; conformance checks Date on every reply |
| S-059 | [6.6.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.6.1) | MUST NOT | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no Date field (neither binary reads a real-time clock); revisit in Phase 5 |
| S-060 | [6.6.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.6.1) | MUST | cache | Not applicable | recipients that cache or forward only |
| S-061 | [6.6.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-6.6.2) | SHOULD | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no trailers sent |
| S-062 | [7.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.1) | MUST NOT | server | Proved | `by_method`: `*` only with OPTIONS, authority-form only with CONNECT; smoke "star needs options", smoke "authority needs connect" |
| S-063 | [7.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.2) | MUST | user agent | Not applicable | user agent only |
| S-064 | [7.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.2) | SHOULD | user agent | Not applicable | user agent only |
| S-065 | [7.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.4) | MUST | server | Proved | spec `misdirected false` and `after_on` (plain server: an `https` absolute-form target gets 421 instead of its routed reply) = contract of `answer`; smoke "https target over plaintext", "https target with path", "https target, HEAD"; conformance "https target over plaintext" |
| S-066 | [7.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.4) | MUST | server | Proved | web: as S-065. tlsweb: spec `misdirected true` (the host the request names, from an absolute-form authority or else Host, must be `rattle-web.example.com`, `localhost` (tests) or empty) and `after_on` = contract of `reply`; tests/tlsweb_hosts.py (11 cases, run by hand, not by check.sh) |
| S-067 | [7.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.5) | SHOULD | client | Not applicable | client only |
| S-068 | [7.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6) | MUST | intermediary | Not applicable | intermediary only |
| S-069 | [7.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6) | MUST NOT | intermediary | Not applicable | intermediary only |
| S-070 | [7.6.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6.1) | MUST | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no connection-specific field other than Connection |
| S-071 | [7.6.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6.1) | MUST | intermediary | Not applicable | intermediary only |
| S-072 | [7.6.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6.1) | SHOULD | intermediary | Not applicable | intermediary only |
| S-073 | [7.6.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6.1) | MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): the only connection option sent is `close` |
| S-074 | [7.6.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6.2) | MUST | intermediary | Not applicable | intermediary only |
| S-075 | [7.6.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6.2) | MUST NOT/MUST | intermediary | Not applicable | intermediary only |
| S-076 | [7.6.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6.2) | MUST | intermediary | Not applicable | intermediary only |
| S-077 | [7.6.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6.3) | MUST | proxy | Not applicable | proxy only |
| S-078 | [7.6.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6.3) | MUST | gateway | Not applicable | gateway only |
| S-079 | [7.6.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6.3) | SHOULD NOT | intermediary | Not applicable | intermediary only |
| S-080 | [7.6.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6.3) | SHOULD | intermediary | Not applicable | intermediary only |
| S-081 | [7.6.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6.3) | SHOULD NOT | intermediary | Not applicable | Via senders (intermediaries) only |
| S-082 | [7.6.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.6.3) | MUST NOT | intermediary | Not applicable | Via senders (intermediaries) only |
| S-083 | [7.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.7) | MUST NOT | proxy | Not applicable | proxy only |
| S-084 | [7.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.7) | MUST NOT | proxy | Not applicable | proxy only |
| S-085 | [7.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.7) | MUST NOT | proxy | Not applicable | proxy only |
| S-086 | [7.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.7) | SHOULD NOT | proxy | Not applicable | proxy only |
| S-087 | [7.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.8) | SHOULD | recipient | Excluded | no Upgrade support: HTTP/2 comes by prior knowledge (Phase 7) |
| S-088 | [7.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.8) | MUST | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 101 sent |
| S-089 | [7.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.8) | MUST NOT | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 101 sent, protocol never switched |
| S-090 | [7.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.8) | MUST | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 426 sent |
| S-091 | [7.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.8) | MUST NOT | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): protocol never switched |
| S-092 | [7.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.8) | MUST | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no Upgrade field sent |
| S-093 | [7.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.8) | MUST | server | Proved | spec `answer`/`decide` = contract of `answer`: Upgrade is never read; conformance "upgrade ignored in HTTP/1.0" |
| S-094 | [7.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-7.8) | MUST | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 101 sent |
| S-095 | [8.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.3) | SHOULD | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): the 200 carries Content-Type; no other reply has content; tlsweb with a site (STATIC-PLAN.md D6): every file reply carries Content-Type from `ctype` (`site_head`), tlsweb_static "type ..."; over HTTP/2 the same (`site_resp`, `fanswer`), h2_static "type text/css" |
| S-096 | [8.3.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.3.3) | MUST | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no multipart content |
| S-097 | [8.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.4) | MUST | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no content coding applied |
| S-098 | [8.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.4) | SHOULD NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no Content-Encoding sent |
| S-099 | [8.4.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.4.1.1) | SHOULD | recipient | Excluded | request content codings are never decoded: content goes to the handler as received (D6) |
| S-100 | [8.4.1.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.4.1.3) | SHOULD | recipient | Excluded | as S-099 |
| S-101 | [8.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.6) | SHOULD | user agent | Not applicable | user agent only |
| S-102 | [8.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.6) | SHOULD NOT | user agent | Not applicable | user agent only |
| S-103 | [8.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.6) | MUST NOT | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): HEAD gets `r200`, whose Content-Length 15 is the GET body's length; smoke "head", conformance "HEAD fields equal GET fields" |
| S-104 | [8.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.6) | MUST NOT | server | Proved | 304 (`base_resp 12`) has no Content-Length: `frames_ok`, `resp-wf`; conformance "If-None-Match strong" (no Content-Length) |
| S-105 | [8.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.6) | MUST NOT | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): `r204`/`o204` carry no Content-Length, no 1xx sent; smoke "options star", conformance: checked on every reply |
| S-106 | [8.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.6) | MUST NOT | server | Proved | `by_method`: CONNECT is never answered 2xx |
| S-107 | [8.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.6) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): every reply but 204 carries Content-Length |
| S-108 | [8.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.6) | MUST | recipient | Proved | `dec_from` saturates past 99999 and `framing` compares it with `body_max`; smoke "content-length huge" |
| S-109 | [8.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.6) | MUST NOT | intermediary | Not applicable | forwarding only |
| S-110 | [8.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.6) | MUST NOT | intermediary | Not applicable | forwarding only |
| S-111 | [8.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.7) | MUST | server | Proved | spec `answer`/`decide` = contract of `answer`: Content-Location is never read |
| S-112 | [8.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.7) | MUST NOT | server | Proved | spec `answer`/`decide` = contract of `answer`: Content-Location is never read |
| S-113 | [8.8.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.8.1) | SHOULD | server | Proved | no weak entity tag is ever sent: the only tag is the strong `w_etag`, fixed with the page at build time (HTTP-PLAN.md, conditional requests) |
| S-114 | [8.8.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.8.2.1) | SHOULD | server | Proved | 200 to GET and HEAD carries Last-Modified (`base_resp 0/1`, `f_lm`); conformance "Date on 200", "HEAD carries the validators" |
| S-115 | [8.8.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.8.2.1) | SHOULD | server | Proved | Last-Modified is a build constant of the page, so it is exact whenever Date is generated; tlsweb with a site: the file's modification time from fstat (`stat_info`, `site_head`) |
| S-116 | [8.8.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.8.2.1) | MUST NOT | server | Proved | `stamp`: the time the server states (Date) is never before `lm_secs`, so Last-Modified is never later than it; conformance "Date on 200"; tlsweb with a site: Last-Modified is the file's time, but never later than Date (`file_head`) |
| S-117 | [8.8.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.8.2.1) | MUST | server | Proved | as S-116: the server states a time not before Last-Modified (a clock behind it is raised to it), so no replacement is ever needed |
| S-118 | [8.8.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.8.2.1) | MUST NOT | server | Not applicable | binds a server without a clock; both binaries read CLOCK_REALTIME |
| S-119 | [8.8.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.8.3) | MUST | server | Proved | the page and its tag are build constants: one tag per byte sequence, a strong validator; the tag changes when the page does (HTTP-PLAN.md); tlsweb with a site: the tag is the file's size and modification time in seconds and nanoseconds (`site_head`), so it changes when a write changes either (assumed: a write updates the modification time) |
| S-120 | [8.8.3.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.8.3.1) | SHOULD | server | Proved | ETag on 200 and 304 (`base_resp 0/1/12`); conformance "Date on 200", "If-None-Match strong"; tlsweb with a site: ETag on 200, 206 and 304 of a file (`site_head`), tlsweb_static "validators", "304 on the ETag"; over HTTP/2 the same (`site_resp`, `fanswer`), h2_static "validators", "304 on the ETag" |
| S-121 | [9.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.1) | MUST | server | Proved | `by_method` (GET 200, HEAD 200); smoke "root", smoke "head" |
| S-122 | [9.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.1) | SHOULD | server | Proved | `by_method` (501); smoke "unknown method", smoke "lower-case method" |
| S-123 | [9.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.1) | SHOULD | server | Proved | `by_method` (POST, PUT, DELETE, TRACE, PATCH 405); smoke "post" |
| S-124 | [9.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.2.1) | SHOULD | user agent | Not applicable | user agent only |
| S-125 | [9.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.2.1) | MUST | server | Proved | no unsafe action exists: the server has no state to change |
| S-126 | [9.2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.2.2) | SHOULD NOT | client | Not applicable | client only |
| S-127 | [9.2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.2.2) | MUST NOT | proxy | Not applicable | proxy only |
| S-128 | [9.2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.2.2) | SHOULD NOT | client | Not applicable | client only |
| S-129 | [9.3.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.1) | SHOULD NOT | client | Not applicable | client only |
| S-130 | [9.3.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.1) | SHOULD NOT | server | Proved | content on GET is read and ignored: `by_method` does not depend on it; smoke "content-length body", smoke "chunked" |
| S-131 | [9.3.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.2) | MUST NOT | server | Proved | `reply_bytes` (HEAD is `r200` without `body`); smoke "head" |
| S-132 | [9.3.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.2) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): same head as GET; conformance "HEAD fields equal GET fields" |
| S-133 | [9.3.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.2) | SHOULD NOT | client | Not applicable | client only |
| S-134 | [9.3.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.2) | SHOULD NOT | server | Proved | as S-130 |
| S-135 | [9.3.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.3) | SHOULD | server | Proved | vacuously (D9, `BODIES-PLAN.md`): no built-in handler (page, static files) acts on POST: `by_method` answers it 405 on every resource before anything is done, after its content is read and dropped (`kept-length`, `kept-chunked`, D6); conformance "POST with a Content-Length body is 405" |
| S-136 | [9.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.4) | MUST | server | Proved | vacuously (D9, `BODIES-PLAN.md`): no built-in handler (page, static files) acts on PUT: `by_method` answers it 405 on every resource before anything is done, after its content is read and dropped (`kept-length`, `kept-chunked`, D6); conformance "PUT with a Content-Length body is 405" |
| S-137 | [9.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.4) | MUST | server | Proved | vacuously (D9, `BODIES-PLAN.md`): no built-in handler (page, static files) acts on PUT: `by_method` answers it 405 on every resource before anything is done, after its content is read and dropped (`kept-length`, `kept-chunked`, D6); conformance "PUT with a Content-Length body is 405" |
| S-138 | [9.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.4) | SHOULD | server | Excluded | no built-in handler serves PUT (405, `by_method`); the FastCGI handler will (D9, `BODIES-PLAN.md`) |
| S-139 | [9.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.4) | SHOULD | server | Excluded | no built-in handler serves PUT (405, `by_method`); the FastCGI handler will (D9, `BODIES-PLAN.md`) |
| S-140 | [9.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.4) | SHOULD | server | Proved | vacuously (D9, `BODIES-PLAN.md`): no built-in handler (page, static files) acts on PUT: `by_method` answers it 405 on every resource before anything is done, after its content is read and dropped (`kept-length`, `kept-chunked`, D6); conformance "PUT with a Content-Length body is 405": nothing is saved |
| S-141 | [9.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.4) | MUST NOT | server | Proved | vacuously (D9, `BODIES-PLAN.md`): no built-in handler (page, static files) acts on PUT: `by_method` answers it 405 on every resource before anything is done, after its content is read and dropped (`kept-length`, `kept-chunked`, D6); conformance "PUT with a Content-Length body is 405"; the 405 reply carries no validator (fixed replies) |
| S-142 | [9.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.4) | SHOULD | server | Excluded | binds the design of a service that picks URIs: no built-in handler serves PUT or POST; the FastCGI handler will (D9) |
| S-143 | [9.3.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.4) | MUST | server | Proved | vacuously (D9, `BODIES-PLAN.md`): no built-in handler (page, static files) acts on PUT: `by_method` answers it 405 on every resource before anything is done, after its content is read and dropped (`kept-length`, `kept-chunked`, D6); conformance "PUT with a Content-Length body is 405" |
| S-144 | [9.3.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.5) | SHOULD | server | Proved | vacuously (D9, `BODIES-PLAN.md`): no built-in handler (page, static files) acts on DELETE: `by_method` answers it 405 on every resource before anything is done, after its content is read and dropped (`kept-length`, `kept-chunked`, D6); conformance "DELETE with a Content-Length body is 405" |
| S-145 | [9.3.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.5) | SHOULD NOT | client | Not applicable | client only |
| S-146 | [9.3.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.5) | SHOULD NOT | server | Proved | as S-130 (DELETE content does not change the 405) |
| S-147 | [9.3.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.6) | MUST | client | Not applicable | client only |
| S-148 | [9.3.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.6) | MUST | server | Proved | `authority_form` needs `:port`; an empty port is refused with 405 like every CONNECT; smoke "connect needs port", conformance "connect empty port" |
| S-149 | [9.3.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.6) | MUST | intermediary | Not applicable | tunnel intermediaries only |
| S-150 | [9.3.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.6) | SHOULD | proxy | Not applicable | proxy only |
| S-151 | [9.3.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.6) | MUST NOT | server | Proved | `by_method`: CONNECT is never answered 2xx |
| S-152 | [9.3.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.6) | MUST | client | Not applicable | client only |
| S-153 | [9.3.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.7) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): `r204` carries Allow; smoke "options star" |
| S-154 | [9.3.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.7) | MUST NOT | proxy | Not applicable | proxy only |
| S-155 | [9.3.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.7) | MUST | client | Not applicable | client only |
| S-156 | [9.3.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.8) | SHOULD | server | Excluded | TRACE is 405 on every resource (deliberate: no reflection) |
| S-157 | [9.3.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.8) | MUST NOT | client | Not applicable | client only |
| S-158 | [9.3.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.8) | SHOULD | server | Proved | TRACE is 405 (D7): its reply is the fixed 405 explanation (`t405`), so no request field is ever reflected; conformance "TRACE with a Content-Length body is 405" |
| S-159 | [9.3.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-9.3.8) | MUST NOT | client | Not applicable | client only |
| S-160 | [10.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.1) | MUST NOT | client | Not applicable | client only |
| S-161 | [10.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.1) | MUST | client | Not applicable | client only |
| S-162 | [10.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.1) | SHOULD NOT | client | Not applicable | client only |
| S-163 | [10.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.1) | SHOULD | client | Not applicable | client only |
| S-164 | [10.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.1) | MUST | server | Proved | `expect_bad` is false for HTTP/1.0 (`decide`, `early`): Expect is ignored there; for HTTP/1.1, anything but exactly one `100-continue` is 417, closing (D3); conformance "Expect in HTTP/1.0 is ignored", "Expect other than 100-continue is 417"; tlsweb_bodies "HTTP/1.0 ignores Expect" |
| S-165 | [10.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.1) | MUST | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 100 sent |
| S-166 | [10.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.1) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): early replies close (`Connection: close`; tlsweb keeps only complete requests, `keeps_code`); smoke "early reply, unread body" |
| S-167 | [10.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.1) | MUST | server | Proved | tlsweb: `continued` move: when feeding opened bytes ends a head that `cont` says waits for 100 (HTTP/1.1, exactly one `Expect: 100-continue`, no content yet, and `reads`: no early reply and content announced, Content-Length at least 1 or chunked; otherwise no 100 is sent: `100-continue` without content is answered at once, D3), the next step writes `r100` ("HTTP/1.1 100 Continue" + CRLF CRLF, `ok-r100`: it parses as a response) and nothing more is fed first (`fed` needs `due` false). A head with content already sent gets the final status directly. `web` sends no 100 |
| S-168 | [10.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.1) | MUST NOT | server | Proved | as S-167: from a head that waits, no move feeds content before the 100 is written; socket reads may happen, but their bytes stay outside the request until then. 10 negative controls (5 in tlsweb, 5 in the http crate) |
| S-169 | [10.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.1) | MUST | proxy | Not applicable | proxy only |
| S-170 | [10.1.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.2) | SHOULD NOT | user agent | Not applicable | user agent only |
| S-171 | [10.1.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.2) | SHOULD | user agent | Not applicable | user agent only |
| S-172 | [10.1.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.2) | SHOULD NOT | server | Proved | spec `answer`/`decide` = contract of `answer`: From is never read |
| S-173 | [10.1.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.3) | MUST NOT | user agent | Not applicable | user agent only |
| S-174 | [10.1.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.3) | MUST | user agent | Not applicable | user agent only |
| S-175 | [10.1.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.3) | SHOULD NOT | user agent | Not applicable | user agent only |
| S-176 | [10.1.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.3) | MUST NOT | user agent | Not applicable | user agent only |
| S-177 | [10.1.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.3) | SHOULD NOT | intermediary | Not applicable | intermediary only |
| S-178 | [10.1.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.4) | MUST | client | Not applicable | TE senders (clients) only |
| S-179 | [10.1.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.5) | SHOULD | user agent | Not applicable | user agent only |
| S-180 | [10.1.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.5) | SHOULD/MUST NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no product identifier sent |
| S-181 | [10.1.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.5) | SHOULD NOT | sender | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no product identifier sent |
| S-182 | [10.1.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.1.5) | SHOULD NOT/SHOULD | user agent | Not applicable | user agent only |
| S-183 | [10.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.1) | MUST | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): `r405`/`o405` carry Allow; smoke "post" |
| S-184 | [10.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.1) | MUST NOT | proxy | Not applicable | proxy only |
| S-185 | [10.2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.2) | MUST | user agent | Not applicable | user agent only |
| S-186 | [10.2.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.4) | SHOULD NOT/SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no Server field |
| S-187 | [11.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-11.2) | MUST | sender | Excluded | no authentication (no challenge is sent) |
| S-188 | [11.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-11.4) | SHOULD | server | Excluded | no authentication: no resource is protected |
| S-189 | [11.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-11.4) | SHOULD | proxy | Not applicable | proxy only |
| S-190 | [11.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-11.5) | MUST | sender | Excluded | no authentication |
| S-191 | [11.6.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-11.6.1) | MUST | server | Excluded | no authentication: no 401 sent |
| S-192 | [11.6.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-11.6.1) | MUST NOT | proxy | Not applicable | proxy only |
| S-193 | [11.6.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-11.6.2) | MUST NOT | proxy | Not applicable | proxy only |
| S-194 | [11.7.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-11.7.1) | MUST | proxy | Not applicable | proxy only |
| S-195 | [12.4.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.4.2) | MUST NOT | client | Not applicable | qvalues appear in request fields only |
| S-196 | [12.5.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.5.1) | SHOULD | client | Not applicable | request field senders only |
| S-197 | [12.5.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.5.1) | SHOULD | recipient | Excluded | no content negotiation (decision in `HTTP-PLAN.md`, "If-Range and content negotiation"): one representation, Accept, Accept-Charset, Accept-Encoding and Accept-Language are never read (12.5.1 lets a server disregard them), so no q parameter is processed; conformance "accept with q=0 for html" |
| S-198 | [12.5.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.5.3) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no content coding is ever applied |
| S-199 | [12.5.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.5.3) | MUST NOT | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 415 sent |
| S-200 | [12.5.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.5.4) | MUST NOT | user agent | Not applicable | user agent only |
| S-201 | [12.5.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.5.5) | MUST NOT | proxy | Not applicable | proxy only |
| S-202 | [12.5.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.5.5) | MUST NOT | cache | Not applicable | caches only |
| S-203 | [12.5.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.5.5) | SHOULD | server | Proved | one representation: no reply depends on a negotiation field (the spec reads only the request line, Host, Content-Length, Transfer-Encoding, Connection, the If-* and Range fields), so there is nothing to select and no Vary is sent (`field_gram` names every field the server sends; Vary is not one); conformance "accept another type", "accept-language and encoding" (200, no Vary) |
| S-204 | [13.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.1) | MUST | server | Proved | `any_tag true` (`tag_eq`: strong needs a strong tag); `http/proofs/Conditional.antt` `ex-im-weak`, `ex-im-strong`; conformance "If-Match weak fails" |
| S-205 | [13.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.1) | MUST | server | Proved | `precond` step 1 for GET and HEAD of the page; `http/proofs/Conditional.antt` `if-match-fails` |
| S-206 | [13.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.1) | MUST NOT | server | Proved | `http/proofs/Conditional.antt` `if-match-fails`: 412, the method is not performed; conformance "If-Match other" |
| S-207 | [13.1.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.2) | MUST | recipient | Proved | `any_tag false` (weak comparison); `http/proofs/Conditional.antt` `ex-inm-weak`; conformance "If-None-Match weak compares weakly" |
| S-208 | [13.1.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.2) | SHOULD | client | Not applicable | client only |
| S-209 | [13.1.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.2) | MUST | server | Proved | `inm_step` step 3; `http/proofs/Conditional.antt` `inm-over-ims` |
| S-210 | [13.1.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.2) | MUST NOT/MUST | server | Proved | `inm_step`: 304 for GET and HEAD (the only methods it applies to); `http/proofs/Conditional.antt` `ex-inm-strong`, `ex-inm-star`; conformance "If-None-Match strong", "If-None-Match on HEAD" |
| S-211 | [13.1.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.3) | MUST | recipient | Proved | `http/proofs/Conditional.antt` `inm-over-ims`, `ex-inm-wins`; conformance "If-None-Match wins over If-Modified-Since" |
| S-212 | [13.1.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.3) | MUST | recipient | Proved | `date_field`: one field, a valid HTTP-date, else ignored; `http/proofs/Dates.antt` `not-nov31`, `not-gmt`; `http/proofs/Conditional.antt` `ex-ims-bad`; conformance "If-Modified-Since invalid ignored" |
| S-213 | [13.1.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.3) | MUST | recipient | Proved | the page always has a modification date (`lm_secs`) |
| S-214 | [13.1.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.3) | MUST | recipient | Proved | the date is compared with `lm_secs` in seconds since 1970 GMT, the scale of the server's clock (`ims_false`) |
| S-215 | [13.1.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.3) | SHOULD | server | Proved | `inm_step` step 4; `http/proofs/Conditional.antt` `ims-304`, `ex-ims-same`; conformance "If-Modified-Since equal" |
| S-216 | [13.1.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.3) | SHOULD NOT/SHOULD | server | Proved | `http/proofs/Conditional.antt` `ims-304`: 304 for GET and HEAD; conformance "If-Modified-Since equal" |
| S-217 | [13.1.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.4) | MUST | recipient | Proved | `http/proofs/Conditional.antt` `if-match-over-ius`, `ex-im-over-ius`; conformance "If-Match wins over If-Unmodified-Since" |
| S-218 | [13.1.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.4) | MUST | recipient | Proved | `date_field`, as S-212 |
| S-219 | [13.1.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.4) | MUST | recipient | Proved | as S-213 |
| S-220 | [13.1.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.4) | MUST | recipient | Proved | as S-214 (`ius_false`) |
| S-221 | [13.1.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.4) | MUST | server | Proved | `precond` step 2; `http/proofs/Conditional.antt` `ius-fails` |
| S-222 | [13.1.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.4) | MUST NOT | server | Proved | `http/proofs/Conditional.antt` `ius-fails`: 412; conformance "If-Unmodified-Since earlier" |
| S-223 | [13.1.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.5) | MUST NOT | client | Not applicable | client only |
| S-224 | [13.1.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.5) | MUST | server | Proved | `range_pick` reads If-Range only with exactly one Range field: `http/proofs/Ranges.antt` `if-range-no-range`, `ex-ir-alone`; conformance "if-range without range" |
| S-225 | [13.1.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.5) | MUST | server | Proved | `ranged` changes reply 0 only (the page to GET), so If-Range does nothing elsewhere (`ranged-other`, `range-get-only`); conformance "if-range on HEAD" |
| S-226 | [13.1.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.5) | MUST NOT | client | Not applicable | client only |
| S-227 | [13.1.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.5) | MUST NOT | client | Not applicable | client only |
| S-228 | [13.1.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.5) | MUST | server | Proved | spec `if_range_ok` (13.1.5: our strong ETag by strong comparison, or an HTTP-date equal to Last-Modified, one field) = contract of `if_range_ok`; `range_pick` uses it after the preconditions (`reply_on`); `if-range-true`, `ex-ir-tag`, `ex-ir-date`, `ex-ir-rfc850`; conformance "if-range strong tag", "if-range date equal", "if-range after If-None-Match match" |
| S-229 | [13.1.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.5) | MUST | recipient | Proved | `if-range-false`: a false If-Range makes `range_pick` 0, the page sent whole; `ex-ir-weak`, `ex-ir-other`, `ex-ir-later`, `ex-ir-bad`, `ex-ir-two`; conformance "if-range weak tag", "if-range other tag", "if-range later date" |
| S-230 | [13.1.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.5) | SHOULD | recipient | Proved | spec `reply_on`/`ranged`/`range_pick` = contracts of `reply_on`, `range_pick`; a Range on GET of the page is processed when no If-Range is sent or it is true (`if-range-absent`, `if-range-true`); preconditions come first (`reply_on` applies `ranged` to `final_on`); conformance "range first bytes", "if-range strong tag" |
| S-231 | [13.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.2.1) | MUST | server | Proved | `final_on`: preconditions are evaluated on the reply `after_on` gives (framing, method, route, host checks done); `http/proofs/Conditional.antt` `only-page` |
| S-232 | [13.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.2.1) | MUST | server | Proved | `http/proofs/Conditional.antt` `only-page`: any reply but 200 to GET or HEAD of the page stands; conformance "conditions ignored off the page" |
| S-233 | [13.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.2.1) | MUST NOT/MUST | proxy | Not applicable | servers that are neither origin nor cache only |
| S-234 | [13.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.2.1) | MUST | server | Proved | `http/proofs/Conditional.antt` `only-page`: OPTIONS, CONNECT, TRACE and the rest never evaluate them; conformance "conditions ignored by OPTIONS", "conditions ignored by POST" |
| S-235 | [13.2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.2.2) | MUST | server | Proved | `precond` follows 13.2.2 steps 1 to 4 and 6 (step 5, If-Range, belongs to range requests); `http/proofs/Conditional.antt` `if-match-fails`, `if-match-over-ius`, `ius-fails`, `inm-over-ims`, `ims-304`, `all-pass`; conformance precedence cases |
| S-236 | [14.1.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.1.2) | MUST | recipient | Proved | `byte_pick` reads numbers with `dec_from`, which saturates past 99999 and changes no outcome (exact below the cap, and every comparison is with numbers under 16); `ex-huge`, `ex-huge-first` (40 digits); conformance "range large numerals", "range first-pos too large" (60 digits) |
| S-237 | [14.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.2) | MUST | server | Proved | `ranged` changes reply 0 only (`ranged-other`), the page, which answers GET only (`range-get-only`); conformance "range on HEAD ignored", "range on OPTIONS ignored", "range on another resource ignored" |
| S-238 | [14.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.2) | MUST | server | Proved | `ranges_pick` is 0 (Range ignored) unless the unit is `bytes` in any case (`ex-unit`); conformance "unknown range unit ignored" |
| S-239 | [14.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.2) | SHOULD NOT | client | Not applicable | client only |
| S-240 | [14.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.2) | SHOULD | client | Not applicable | client only |
| S-241 | [14.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.2) | SHOULD | server | Proved | spec `reply_on`/`ranged`/`range_pick` = contracts of `reply_on`, `range_pick`; one satisfiable byte range gives the 206 `part_resp` of exactly those bytes (`part`, `part-reply`, `served-ok`); a set of two or more ranges is answered whole, which 14.2 allows ("MAY ignore"); conformance "range first bytes", "range suffix", "range open end" |
| S-242 | [14.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.2) | SHOULD | server | Proved | spec `reply_on`/`ranged`/`range_pick` = contracts of `reply_on`, `range_pick`; an unsatisfiable range (first-pos at or past 15, or a zero suffix) gives 416 (reply 14, `ok416`); conformance "range past the end", "range zero suffix" |
| S-243 | [14.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.3) | MUST NOT | client | Not applicable | client only |
| S-244 | [14.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.4) | MUST NOT | cache | Not applicable | recipients that recombine stored representations only |
| S-245 | [14.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.4) | SHOULD | proxy | Not applicable | proxy only |
| S-246 | [14.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.4) | MUST | server | Proved | spec `answer`/`decide` = contract of `answer`: Content-Range is never read (PUT, where it is defined, is 405) |
| S-247 | [14.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.4) | SHOULD | sender | Proved | `crange`: Content-Range is `bytes first-last/15`, with the complete length; checked on all 120 ranges (`all-parts`); conformance "range first bytes" |
| S-248 | [14.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.4) | MUST NOT | cache | Not applicable | recipients that recombine stored representations only |
| S-249 | [14.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.4) | SHOULD | server | Proved | `base_resp 14`: the 416 carries `Content-Range: bytes */15` (`render-416`, `resp-wf-416`); conformance "range past the end" |
| S-250 | [14.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-14.5) | SHOULD | server | Excluded | PUT is 405 on every resource (no built-in handler takes PUT, so 405 answers before Content-Range is looked at); the FastCGI handler will (D9) |
| S-251 | [15](https://www.rfc-editor.org/rfc/rfc9110.html#section-15) | MUST | client | Not applicable | client only |
| S-252 | [15](https://www.rfc-editor.org/rfc/rfc9110.html#section-15) | SHOULD | client | Not applicable | client only |
| S-253 | [15.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.2) | MUST NOT | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 1xx sent |
| S-254 | [15.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.2) | MUST | client | Not applicable | client only |
| S-255 | [15.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.2) | MUST | proxy | Not applicable | proxy only |
| S-256 | [15.2.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.2.2) | MUST | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 101 sent |
| S-257 | [15.3.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.1) | SHOULD | server | Proved | 200 to GET and HEAD carries ETag and Last-Modified (`base_resp 0/1`); conformance "Date on 200", "HEAD carries the validators" |
| S-258 | [15.3.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.6) | MUST NOT | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 205 sent |
| S-259 | [15.3.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7) | MUST | client | Not applicable | client only |
| S-260 | [15.3.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7) | MUST | server | Proved | `part_resp`: a 206 carries Date (first, from `out`, as every reply), Cache-Control `no-cache` as the 200 (`out`, `http/proofs/Caching.antt` `cc-206`), ETag and Last-Modified, the fields of that list the 200 carries (no Expires, Content-Location or Vary); conformance "range first bytes" checks the validators and Date, "cache-control on 206" the Cache-Control |
| S-261 | [15.3.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7) | SHOULD NOT | sender | Excluded | a 206 to an If-Range request carries the same fields as any 206 (Content-Type and Last-Modified included, about 70 bytes the client already has): reply numbers have no room for a second set of 120 206s, and the sentence's only reason is saving those bytes (decision in `HTTP-PLAN.md`) |
| S-262 | [15.3.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7) | MUST | sender | Proved | `part_resp`: the 200's representation field Content-Type (`text/html`) is in every 206; checked on all 120 ranges (`all-parts`); conformance "range first bytes" |
| S-263 | [15.3.7.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7.1) | MUST | server | Proved | `part_resp`: every 206 is single-part with one Content-Range for its bytes (`crange`, `all-parts`); conformance "range first bytes" |
| S-264 | [15.3.7.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7.2) | MUST | server | Proved | no 206 carries more than one part: `range_pick` acts only on a set of exactly one range (`ex-two`); conformance "several ranges answered whole" |
| S-265 | [15.3.7.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7.2) | MUST NOT | server | Proved | no multipart response is sent (`part_resp` is the only 206) |
| S-266 | [15.3.7.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7.2) | MUST | server | Proved | no multipart response is sent (`part_resp` is the only 206) |
| S-267 | [15.3.7.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7.2) | SHOULD | server | Proved | no multipart response is sent (`part_resp` is the only 206) |
| S-268 | [15.3.7.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7.2) | MUST NOT | server | Proved | `part_resp` is single-part; a single range never gets multipart content |
| S-269 | [15.3.7.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7.2) | MUST NOT | client | Not applicable | client only |
| S-270 | [15.3.7.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7.2) | SHOULD | server | Proved | no multipart response is sent (`part_resp` is the only 206) |
| S-271 | [15.3.7.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7.2) | MUST | client | Not applicable | client only |
| S-272 | [15.3.7.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7.3) | MUST | client | Not applicable | client only |
| S-273 | [15.3.7.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7.3) | MUST | client | Not applicable | client only |
| S-274 | [15.3.7.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.7.3) | MUST | client | Not applicable | client only |
| S-275 | [15.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4) | SHOULD | user agent | Not applicable | user agent only |
| S-276 | [15.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4) | SHOULD | client | Not applicable | client only |
| S-277 | [15.4.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4.1) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 300 sent |
| S-278 | [15.4.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4.1) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 300 sent |
| S-279 | [15.4.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4.2) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 301 sent; tlsweb with a site: the 301 for a folder without its slash carries Location (`site_head`), tlsweb_static "301 adds the slash"; over HTTP/2 the same (`site_resp`), h2_static "301 adds the slash" |
| S-280 | [15.4.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4.3) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 302 or 303 sent |
| S-281 | [15.4.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4.5) | MUST | server | Proved | 304 carries Date, Cache-Control (`no-cache`, the 200's: `http/proofs/Caching.antt` `cc-304`) and ETag, the fields of the 200 that apply (no Content-Location, Vary or Expires is sent); conformance "If-None-Match strong", "cache-control on 304 as on 200" |
| S-282 | [15.4.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4.5) | SHOULD NOT | sender | Proved | 304 carries no other representation metadata (no Content-Type, Content-Length or Last-Modified): `base_resp 12`; conformance `not_modified` |
| S-283 | [15.4.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4.5) | SHOULD | proxy | Not applicable | proxy only |
| S-284 | [15.4.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4.8) | MUST NOT | user agent | Not applicable | user agent only |
| S-285 | [15.4.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4.8) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 307 sent |
| S-286 | [15.4.9](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.4.9) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 308 sent |
| S-287 | [15.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5) | SHOULD | server | Proved | spec `base_resp` (each 4xx carries a text/plain explanation, `t400` to `t431`, permanent unless the request changes) and `reply_for`/`open_for` (HEAD gets the head only); `render-reply`, `render-open`, `resp-wf`, `served-ok`/`answer-ok` (http/proofs/Response.antt); conformance "400 explained", "404 explained", "HEAD error without content" |
| S-288 | [15.5](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5) | SHOULD | user agent | Not applicable | user agent only |
| S-289 | [15.5.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.2) | MUST | server | Excluded | no authentication: no 401 sent |
| S-290 | [15.5.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.2) | SHOULD | user agent | Not applicable | user agent only |
| S-291 | [15.5.4](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.4) | SHOULD NOT | client | Not applicable | client only |
| S-292 | [15.5.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.6) | MUST | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): `r405` carries `Allow: GET, HEAD, OPTIONS`; smoke "post" |
| S-293 | [15.5.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.7) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 406 sent; revisit with content negotiation |
| S-294 | [15.5.8](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.8) | MUST | proxy | Not applicable | proxy only |
| S-295 | [15.5.10](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.10) | SHOULD | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 409 sent |
| S-296 | [15.5.14](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.14) | SHOULD | server | Proved | the 413 limit is fixed (`body_max`), not temporary, so no Retry-After applies |
| S-297 | [15.5.17](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.17) | SHOULD | server | Proved | `base_resp 14`: `Content-Range: bytes */15`, the page's length (`render-416`); conformance "range past the end" |
| S-298 | [15.5.20](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.20) | MUST NOT | proxy | Not applicable | proxy only |
| S-299 | [15.5.22](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.22) | MUST | server | Proved | fixed replies (`reply_bytes`, `response_at`, `open_bytes`): no 426 sent |
| S-300 | [15.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.6) | SHOULD | server | Proved | as S-287 for 501 and 505 (`t501`, `t505`); conformance "501 explained", "505 names the versions" |
| S-301 | [15.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.6) | SHOULD | user agent | Not applicable | user agent only |
| S-302 | [15.6.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.6.6) | SHOULD | server | Proved | `t505` says the server speaks HTTP/1.1 and HTTP/1.0; conformance "505 names the versions" |
| S-303 | [16.1.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-16.1.1) | MUST | registry | Not applicable | IANA registrations only |
| S-304 | [16.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-16.2.1) | MUST | registry | Not applicable | IANA registrations only |
| S-305 | [16.3.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-16.3.1) | MUST/SHOULD | registry | Not applicable | IANA registrations only |
| S-306 | [16.3.2.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-16.3.2.1) | SHOULD | registry | Not applicable | specification authors only |
| S-307 | [16.4.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-16.4.1) | MUST | registry | Not applicable | IANA registrations only |
| S-308 | [16.4.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-16.4.2) | MUST | registry | Not applicable | authentication scheme definitions only |
| S-309 | [16.4.2](https://www.rfc-editor.org/rfc/rfc9110.html#section-16.4.2) | MUST NOT | registry | Not applicable | authentication scheme definitions only |
| S-310 | [16.5.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-16.5.1) | MUST | registry | Not applicable | IANA registrations only |
| S-311 | [16.6.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-16.6.1) | MUST | registry | Not applicable | IANA registrations only |
| S-312 | [16.6.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-16.6.1) | MUST NOT | registry | Not applicable | IANA registrations only |
| S-313 | [16.6.1](https://www.rfc-editor.org/rfc/rfc9110.html#section-16.6.1) | MUST | registry | Not applicable | IANA registrations only |
| S-314 | [16.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-16.7) | MUST | registry | Not applicable | IANA registrations only |
| S-315 | [16.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-16.7) | MUST | registry | Not applicable | IANA registrations only |
| S-316 | [16.7](https://www.rfc-editor.org/rfc/rfc9110.html#section-16.7) | SHOULD | registry | Not applicable | IANA registrations only |

## RFC 9111, HTTP Caching (rows C-001 to C-075)

RFC 9111 binds caches almost everywhere. The origin server's part is what it sends: one `Cache-Control` on every final response (`no-cache` for the page: 200, 206 and the 304 that stands for them; `no-store` for every other reply), no `Age`, no `Expires`, no `Pragma` (decision in `HTTP-PLAN.md`, "Caching (RFC 9111)"). The server never reads `Cache-Control` or `Pragma` in requests: they ask caches, not the origin, and RFC 9111 gives the origin nothing to do with them.

| Id | § | Keyword | Role | Status | Evidence |
|---|---|---|---|---|---|
| C-001 | [1.2.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-1.2.2) | MUST | cache | Not applicable | caches only; the server reads no Cache-Control in requests (`reply_on` and `served` never look at it); conformance "request cache directives ignored" |
| C-002 | [3](https://www.rfc-editor.org/rfc/rfc9111.html#section-3) | MUST NOT | cache | Not applicable | caches only |
| C-003 | [3.1](https://www.rfc-editor.org/rfc/rfc9111.html#section-3.1) | MUST | cache | Not applicable | caches only |
| C-004 | [3.1](https://www.rfc-editor.org/rfc/rfc9111.html#section-3.1) | MUST NOT | cache | Not applicable | caches only |
| C-005 | [3.1](https://www.rfc-editor.org/rfc/rfc9111.html#section-3.1) | MUST NOT | cache | Not applicable | caches only |
| C-006 | [3.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-3.2) | MUST | cache | Not applicable | caches only |
| C-007 | [3.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-3.2) | SHOULD | cache | Not applicable | caches only |
| C-008 | [3.3](https://www.rfc-editor.org/rfc/rfc9111.html#section-3.3) | MUST NOT | cache | Not applicable | caches only |
| C-009 | [3.3](https://www.rfc-editor.org/rfc/rfc9111.html#section-3.3) | MUST NOT | cache | Not applicable | caches only |
| C-010 | [3.3](https://www.rfc-editor.org/rfc/rfc9111.html#section-3.3) | MUST NOT | cache | Not applicable | caches only; the server itself marks every partial response with 206 (`part_resp`) |
| C-011 | [3.4](https://www.rfc-editor.org/rfc/rfc9111.html#section-3.4) | MUST | cache | Not applicable | caches only |
| C-012 | [3.5](https://www.rfc-editor.org/rfc/rfc9111.html#section-3.5) | MUST NOT | shared cache | Not applicable | shared caches only (and the server has no authentication) |
| C-013 | [4](https://www.rfc-editor.org/rfc/rfc9111.html#section-4) | MUST NOT | cache | Not applicable | caches only |
| C-014 | [4](https://www.rfc-editor.org/rfc/rfc9111.html#section-4) | MUST | cache | Not applicable | caches only; the server sends no Age (`out-gram`: `field_gram` names every field sent, Age is not one) |
| C-015 | [4](https://www.rfc-editor.org/rfc/rfc9111.html#section-4) | MUST | cache | Not applicable | caches only |
| C-016 | [4](https://www.rfc-editor.org/rfc/rfc9111.html#section-4) | MUST | cache | Not applicable | caches only |
| C-017 | [4](https://www.rfc-editor.org/rfc/rfc9111.html#section-4) | MUST | cache | Not applicable | caches only |
| C-018 | [4.1](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.1) | MUST NOT | cache | Not applicable | caches only |
| C-019 | [4.1](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.1) | SHOULD | cache | Not applicable | cache recipients only |
| C-020 | [4.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.2) | SHOULD | cache | Not applicable | cache recipients only |
| C-021 | [4.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.2) | MUST | cache | Not applicable | cache recipients only |
| C-022 | [4.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.2) | MUST NOT | cache | Not applicable | cache recipients only |
| C-023 | [4.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.2) | SHOULD | cache | Not applicable | cache recipients only |
| C-024 | [4.2.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.2.2) | MUST NOT | cache | Not applicable | caches only |
| C-025 | [4.2.3](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.2.3) | MUST | cache | Not applicable | caches only |
| C-026 | [4.2.4](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.2.4) | MUST NOT | cache | Not applicable | caches only |
| C-027 | [4.2.4](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.2.4) | MUST NOT | cache | Not applicable | caches only |
| C-028 | [4.3.1](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.1) | MUST | cache | Not applicable | caches sending a validation request only |
| C-029 | [4.3.1](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.1) | SHOULD | cache | Not applicable | caches sending a validation request only |
| C-030 | [4.3.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.2) | SHOULD | cache | Not applicable | caches only |
| C-031 | [4.3.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.2) | MUST NOT | cache | Not applicable | caches only |
| C-032 | [4.3.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.2) | SHOULD | cache | Not applicable | caches only |
| C-033 | [4.3.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.2) | MUST NOT | cache | Not applicable | caches only |
| C-034 | [4.3.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.2) | MUST | cache | Not applicable | caches only |
| C-035 | [4.3.3](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.3) | MUST | cache | Not applicable | caches only |
| C-036 | [4.3.4](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.4) | MUST NOT | cache | Not applicable | caches only |
| C-037 | [4.3.4](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.4) | MUST | cache | Not applicable | caches only |
| C-038 | [4.3.5](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.5) | SHOULD | cache | Not applicable | caches only |
| C-039 | [4.3.5](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.5) | SHOULD | cache | Not applicable | caches only |
| C-040 | [4.3.5](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3.5) | MUST | cache | Not applicable | caches only |
| C-041 | [4.4](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.4) | MUST | cache | Not applicable | caches only |
| C-042 | [4.4](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.4) | MUST NOT | cache | Not applicable | caches only |
| C-043 | [5.1](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.1) | SHOULD | cache | Not applicable | caches only |
| C-044 | [5.1](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.1) | SHOULD | cache | Not applicable | caches only |
| C-045 | [5.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2) | MUST | proxy | Not applicable | proxies only |
| C-046 | [5.2.1.1](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.1.1) | MUST NOT | client | Not applicable | request directives: only a client sends them; the server sends no request |
| C-047 | [5.2.1.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.1.2) | MUST NOT | client | Not applicable | request directives: only a client sends them; the server sends no request |
| C-048 | [5.2.1.3](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.1.3) | MUST NOT | client | Not applicable | request directives: only a client sends them; the server sends no request |
| C-049 | [5.2.1.5](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.1.5) | MUST NOT | cache | Not applicable | caches only |
| C-050 | [5.2.1.5](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.1.5) | MUST NOT/MUST | cache | Not applicable | caches only |
| C-051 | [5.2.1.7](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.1.7) | SHOULD | cache | Not applicable | caches only |
| C-052 | [5.2.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2) | MUST | cache | Not applicable | caches only |
| C-053 | [5.2.2.1](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.1) | MUST NOT | sender | Proved | the only Cache-Control values sent are `no-cache` and `no-store` (`f_cc`, `cached`, `out`; `http/proofs/Caching.antt` `cc-values`, `cc-once`): max-age is never sent; `Syntax.antt` `out-gram`, `cc-gram` (tokens only, no quoted-string); conformance "cache-control on 200" |
| C-054 | [5.2.2.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.2) | MUST NOT | cache | Not applicable | caches only |
| C-055 | [5.2.2.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.2) | MUST NOT/MUST | cache | Not applicable | caches only |
| C-056 | [5.2.2.2](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.2) | SHOULD | cache | Not applicable | caches only |
| C-057 | [5.2.2.3](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.3) | SHOULD | sender | Proved | the only Cache-Control values sent are `no-cache` and `no-store` (`f_cc`, `cached`, `out`; `http/proofs/Caching.antt` `cc-values`, `cc-once`): must-understand is never sent |
| C-058 | [5.2.2.3](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.3) | SHOULD | cache | Not applicable | caches only |
| C-059 | [5.2.2.4](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.4) | MUST NOT | cache | Not applicable | caches only |
| C-060 | [5.2.2.4](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.4) | SHOULD NOT | sender | Proved | the only Cache-Control values sent are `no-cache` and `no-store` (`f_cc`, `cached`, `out`; `http/proofs/Caching.antt` `cc-values`, `cc-once`): no-cache is sent unqualified, without a field-name argument; conformance "cache-control on 200", "cache-control on 304 as on 200" |
| C-061 | [5.2.2.5](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.5) | MUST NOT | cache | Not applicable | caches only |
| C-062 | [5.2.2.5](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.5) | MUST NOT/MUST | cache | Not applicable | caches only |
| C-063 | [5.2.2.6](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.6) | MUST NOT | intermediary | Not applicable | intermediaries only |
| C-064 | [5.2.2.7](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.7) | MUST NOT | shared cache | Not applicable | shared caches only |
| C-065 | [5.2.2.7](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.7) | MUST NOT | shared cache | Not applicable | shared caches only |
| C-066 | [5.2.2.7](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.7) | SHOULD NOT | sender | Proved | the only Cache-Control values sent are `no-cache` and `no-store` (`f_cc`, `cached`, `out`; `http/proofs/Caching.antt` `cc-values`, `cc-once`): private is never sent |
| C-067 | [5.2.2.8](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.8) | MUST NOT | shared cache | Not applicable | shared caches only |
| C-068 | [5.2.2.10](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.10) | MUST NOT | shared cache | Not applicable | shared caches only |
| C-069 | [5.2.2.10](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.2.10) | MUST NOT | sender | Proved | the only Cache-Control values sent are `no-cache` and `no-store` (`f_cc`, `cached`, `out`; `http/proofs/Caching.antt` `cc-values`, `cc-once`): s-maxage is never sent |
| C-070 | [5.2.3](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.3) | MUST | cache | Not applicable | caches only |
| C-071 | [5.2.4](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.2.4) | MUST | registry | Not applicable | IANA registrations only |
| C-072 | [5.3](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.3) | MUST | cache | Not applicable | cache recipients only |
| C-073 | [5.3](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.3) | MUST | cache | Not applicable | recipients of responses only (caches and clients) |
| C-074 | [5.3](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.3) | MUST | shared cache | Not applicable | shared caches only |
| C-075 | [5.3](https://www.rfc-editor.org/rfc/rfc9111.html#section-5.3) | MUST NOT | server | Proved | the server has a clock (Date on every reply, RFC 9110 6.6.1) and sends no Expires: `Syntax.antt` `out-gram` (`field_gram` refuses every field name it does not list; Expires is not listed); conformance `cc` checks no Expires, Age or Pragma |

## RFC 9113, HTTP/2 (rows T-001 to T-239)

| Id | § | Keyword | Role | Status | Phase | Evidence |
|---|---|---|---|---|---|---|
| T-001 | [3.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-3.2) | MUST NOT | server | Proved | H1 | we select `http/1.1` or, since H6, `h2` (`ee-h11-form`, `ee-h11-name`, `ee-h2-form`, `ee-h2-name`), never `h2c` (`alpn-h2c`: refused) |
| T-002 | [3.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-3.2) | MUST | server | Proved | H6 | tlsweb's part: everything sent on an HTTP/2 connection is the serve layer's output from `cstart`, in order (`h2-in-order`), sent at the first serve step once the client preface is in; that this output starts with our SETTINGS is the engine's (T-006). Tested: h2spec 3.5 |
| T-003 | [3.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-3.3) | MUST | server | Proved | H6 | the only move into tlsweb's HTTP/2 stage is `keyed2`, which needs ALPN `h2` (`alpn_rec rec ≡ 4`); `keyed` needs the other choice; no prior knowledge (D1) |
| T-004 | [3.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-3.3) | MUST | server | Excluded | H0 | in §3.3 (prior knowledge over cleartext TCP): h2c Excluded (D1); the preface over TLS is T-002, T-006 |
| T-005 | [3.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-3.4) | MUST | client | Not applicable | H0 | client only; we check it as T-008 |
| T-006 | [3.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-3.4) | MUST | server | Proved | H5 | `recv`: once the 24-byte client preface is in, the first frame out is `f_settings` (ours, never empty), before any other; `h2-in-order` (tlsweb) makes it the first frame on the wire; `case-prefaces`, h2spec http2/3.5, `tests/tlsweb_h2cases.py` "first frame SETTINGS" |
| T-007 | [3.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-3.4) | MUST | server | Proved | H7 | `recv` sends `f_settings` in the step that reads the preface, so before the client's SETTINGS is read; `on_settings` answers it with `f_ack` (`settings-acked-now`); `case-prefaces`, h2spec http2/6.5.3 |
| T-008 | [3.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-3.4) | MUST | server | Proved | H5 | `recv`: a wrong preface is `P_PREFACE`, a first frame other than SETTINGS `P_FIRST` (`dispatch`), both connection PROTOCOL_ERROR in `err_of`; `case-bad-preface`, `case-first-not-settings`, h2spec http2/3.5; `tests/tlsweb_h2cases.py` case 7 |
| T-009 | [4.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-4.1) | MUST NOT | sender | Proved | H5 | DATA frames come from the engine's `grant`, which never gives more than MAX_FRAME (16384) bytes (`grant_n`, `window-respected`); `flush` sends one frame per grant (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-010 | [4.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-4.1) | MUST | recipient | Proved | H3 | `frame_check` gives "ignore" for every type above 9: `unknown-ignored`, `vec-unknown` |
| T-011 | [4.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-4.1) | MUST | sender, recipient | Proved | H3 | the checks read only PADDED, PRIORITY, ACK, END_STREAM, END_HEADERS (`flag`); our renderers set only those (`sent-*`) |
| T-012 | [4.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-4.1) | MUST | sender, recipient | Proved | H3 | `u31` drops the reserved bit (`vec-reserved`); we send stream ids below 2^31, so the bit is 0 (`fr_ok`, `frame-roundtrip`) |
| T-013 | [4.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-4.2) | MUST | recipient | Proved | H3 | `frame-roundtrip-ok`: any frame with up to 16384 payload bytes is read back; MAX_FRAME is 16384 (D3) |
| T-014 | [4.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-4.2) | MUST | recipient | Proved | H3 | `err-oversize` (any type, from the header), `err-rst-size`, `err-ping-size`, `err-goaway-size`, `err-window-size`, `err-settings-size`, `err-settings-ack-size`, `err-data-no-pad-length`, `err-headers-short`, `err-priority-size`; `vec-oversize`, `vec-ping-7` |
| T-015 | [4.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-4.2) | MUST | recipient | Proved | H3 | every size error is a connection error except PRIORITY's, which §6.3 makes a stream error (`err-priority-size`); oversize is a connection error for every type (`err-oversize`) |
| T-016 | [4.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-4.3) | MUST | sender | Proved | H5 | `answer-head`: the whole block goes in one HEADERS frame with END_HEADERS, so no other frame can come between its parts (a block over 16384 bytes gets RST_STREAM INTERNAL_ERROR instead; our replies never come near) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-017 | [4.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-4.3) | MUST | recipient | Proved | H5 | every field block is decoded (`on_block`, `on_trailers`, `on_refused`, also for refused streams); a failed decode ends the connection with GOAWAY COMPRESSION_ERROR (`case-compression`). The decoder is H4's `hpack::decode`, with the connection's table (HPACK plug) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-018 | [4.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-4.3) | MUST | recipient | Proved | H4 | every decoder failure (`hpack::decode` None, also a table size update over 4096: `case-table-over`) ends the connection with GOAWAY COMPRESSION_ERROR: `on_block`, `on_trailers`, `on_refused` (`case-compression`; HPACK plug, `h2/specs/Serve.antt` `decode`) |
| T-019 | [4.3.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-4.3.1) | MUST | encoder | Proved | H5 | `table-lower`, `block-starts`, `answer-clears`: once the client lowers SETTINGS_HEADER_TABLE_SIZE, the next block we send starts with a size update to the new value, sent once (`case-table-size`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-020 | [4.3.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-4.3.1) | MUST | recipient | Proved | H5 | our SETTINGS_HEADER_TABLE_SIZE stays 4096 (D3), so we never acknowledge a reduction of our own; the encoder side (T-019) is proved (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-021 | [5.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1) | MUST | server | Proved | H5 | `idle-data`, `idle-rst`, `idle-window` (connection PROTOCOL_ERROR, `P_IDLE`); a CONTINUATION with no block is `P_STRAY` (PROTOCOL_ERROR); `case-idle-data`, `case-idle-rst`, `case-idle-window`, h2spec http2/5.1 |
| T-022 | [5.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1) | MUST | server | Proved | H5 | `even-headers`: HEADERS on an even (server) id is `P_EVEN`, connection PROTOCOL_ERROR; `case-even`, h2spec http2/5.1.1 |
| T-023 | [5.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1) | MUST NOT | server | Excluded | H0 | reserved (local) exists only for push: server push Excluded, we never send PUSH_PROMISE |
| T-024 | [5.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1) | MUST | server | Excluded | H0 | reserved (local): server push Excluded |
| T-025 | [5.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1) | MUST NOT | client | Not applicable | H0 | reserved (remote) is the state of a client receiving a push |
| T-026 | [5.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1) | MUST | client | Not applicable | H0 | reserved (remote): clients only |
| T-027 | [5.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1) | MUST | server | Proved | H5 | half-closed (remote): DATA is stream STREAM_CLOSED (`closed-data`); HEADERS is a connection error STREAM_CLOSED (`P_HCLOSED`), which §5.4 allows in place of a stream error and which keeps HPACK in step; WINDOW_UPDATE, PRIORITY and RST_STREAM are accepted; `case-halfclosed-data`, `case-halfclosed-headers`, h2spec http2/5.1 |
| T-028 | [5.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1) | MUST NOT | server | Proved | H5 | `no-idle-frames` (engine frames only on ids the client used); HEADERS go out only from `complete`, on a stream whose END_STREAM was just accepted, and DATA only through `pump`, which drops replies of streams no longer sendable (`live_p`, `live_q`, `grant_n` is 0 then); the one frame we send on a closed stream is the RST_STREAM STREAM_CLOSED that §5.1 and §6.1 ask for; h2spec http2/5.1 |
| T-029 | [5.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1) | MUST | server | Proved | H7 | the engine remembers the last 128 streams it reset (`note_reset` in `drop_strm`, which every RST_STREAM of ours goes through, from the engine's `settle` or the serve layer: `reset-remembered`, `settle-remembers`; at most `MAX_RECENT` = 128, part of `bounded-state`); DATA on such a stream is counted for flow control (the connection WINDOW_UPDATE, `cwu`) and dropped with no other frame (`late-data-quiet`), and trailers in flight (HEADERS and CONTINUATION) are decoded, to keep HPACK in step, and dropped with no error (`late-headers-dropped`; serve's `stale` does not apply to them); a stream reset longer ago is treated as closed (STREAM_CLOSED), as §5.1 allows after some time; `case-late-data`, `case-late-trailers`, `tests/tlsweb_h2cases.py` case 9 (after an engine reset and after a serve reset) (open item O-1, done 2026-12-21, branch h2/reset-memory) |
| T-030 | [5.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1) | SHOULD NOT | server | Proved | H5 | closed streams are known from the highest stream id seen (`look`, field 4 of `St`) and the last 128 new ids (`stale`, `note_seen`); no timer is involved (the only timers are the SETTINGS timeout and the idle deadline) |
| T-031 | [5.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1) | SHOULD | server | Proved | H5 | every frame a state does not allow goes through `err_of`: PROTOCOL_ERROR on idle streams (`P_IDLE`), inside a field block (`P_INBLOCK`), for a stray CONTINUATION (`P_STRAY`) and an even id (`P_EVEN`); STREAM_CLOSED only where §5.1 names it (`P_HCLOSED`, `P_DCLOSED`) |
| T-032 | [5.1.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1.1) | MUST | server | Proved | H5 | we never open a stream (no push): `no-idle-frames` (engine frames only on ids the client used), `answer` and `pump` write only on the request's stream id |
| T-033 | [5.1.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1.1) | MUST | client | Not applicable | H0 | binds the endpoint that opens streams; clients only here, checked as T-034 |
| T-034 | [5.1.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1.1) | MUST | server | Proved | H5 | `stale-goaway`: HEADERS on an odd id at or below the last opened, that no HEADERS opened and not among the last 128 new ids, ends the connection with GOAWAY PROTOCOL_ERROR (h2spec 5.1.1, `case-lower-unused`); a recently used id stays STREAM_CLOSED (`case-lower-used`). Even ids and ids above the last are refused by the engine (H5 part 1) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-035 | [5.1.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1.2) | MUST NOT | server | Excluded | H0 | binds the endpoint that opens streams; we open none: server push Excluded |
| T-036 | [5.1.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.1.2) | MUST | server | Proved | H5 | `hdr_new`: at `MAX_STREAMS` (100, D3) open streams a new one is `P_REFUSED`, stream REFUSED_STREAM, after its block is decoded (`on_refused`); `bounded-state`; h2spec http2/5.1.2 |
| T-037 | [5.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.2.1) | MUST | sender | Proved | H5 | `window-respected`, `window-debited`: DATA goes out only through `grant`, within both send windows |
| T-038 | [5.2.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.2.2) | MUST | server | Tested | H6 | tlsweb steps a connection whenever epoll reports data and keeps stepping while a whole frame or record is in (`h2_step`; a step waits for bytes only when no whole record is in, `ready`). h2spec (146 of 146), h2load (`tests/tlsweb_h2.sh`). Stays Tested: "promptly" is about time on a real socket, which the trace spec does not model (it orders events, not their timing) |
| T-039 | [5.3.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.3.2) | SHOULD | server | Excluded | H0 | priorities Excluded (§5.3 deprecated); streams are served in arrival order with a per-turn budget |
| T-040 | [5.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.4) | SHOULD | server | Proved | H5 | a frame handler gives one answer (`Hr`): no error, one stream error (one RST_STREAM in `settle`) or one connection error (one GOAWAY, then nothing is read: `closed-final`) |
| T-041 | [5.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.4) | SHOULD | server | Proved | H5 | `goaway-last`, `closed-final`: a connection error sends one GOAWAY and the state is closed; `idle` and `expire` send nothing once closed (`idle-quiet`), so a connection carries at most one GOAWAY |
| T-042 | [5.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.4) | MUST | server | Proved | H5 | `settle`: every connection error of the engine sends GOAWAY with its code (`goaway-last`); the serve layer's own ones (COMPRESSION_ERROR, PROTOCOL_ERROR for `stale`, SETTINGS_TIMEOUT) go through `cut`, which does the same (`stale-goaway`, `settings-timeout`) |
| T-043 | [5.4.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.4.1) | SHOULD | server | Proved | H5 | `goaway-last`: the GOAWAY names the highest client stream id seen, which is at least every stream we processed |
| T-044 | [5.4.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.4.1) | MUST | server | Proved | H6 | the trace spec ends an HTTP/2 connection only with a reason (`Quit2`, the argument of `h2notify`), and opens and feeds records only while the serve layer is open (`h2open`, `h2fed`): after the error's GOAWAY nothing more is read, the serve layer gives nothing more (`step-closed`, `run-closed`), and close_notify comes once all it gave is sent, ending with that GOAWAY (`h2-goaway-then-notify`, tlsweb `proofs/Close.antt`); then the slot closes (`Shut`). h2spec cases that expect the connection closed pass |
| T-045 | [5.4.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.4.1) | SHOULD | server | Proved | H6 | every connection error closes the serve layer with a GOAWAY last (`step-shuts`, `expire-shuts`, `recv-shuts` in h2 `specs/Close.antt`; `cut`, `settle`), and close_notify comes only once that GOAWAY was sent (`h2-goaway-then-notify`; the trace spec ends an HTTP/2 connection only with a reason (`Quit2`, the argument of `h2notify`), and opens and feeds records only while the serve layer is open (`h2open`, `h2fed`)). The only ends without GOAWAY are those `Quit2` names while the serve layer is open (`q_open`: the client gone, a record that does not open, unused bytes over 32768, the idle deadline before the preface) or with our record numbers spent (`q_spent`). `tests/tlsweb_h2.sh`, h2spec |
| T-046 | [5.4.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.4.2) | MUST | server | Proved | H7 | as T-029: after our RST_STREAM, DATA in flight is counted and dropped (`late-data-quiet`) and trailers are processed and dropped (`late-headers-dropped`), so the connection goes on; the engine remembers the last 128 streams it reset (`note_reset` in `drop_strm`, which every RST_STREAM of ours goes through, from the engine's `settle` or the serve layer: `reset-remembered`, `settle-remembers`; at most `MAX_RECENT` = 128, part of `bounded-state`); `case-late-data`, `case-late-trailers`, `tests/tlsweb_h2cases.py` case 9 (open item O-1, done 2026-12-21, branch h2/reset-memory) |
| T-047 | [5.4.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.4.2) | SHOULD NOT | server | Proved | H7 | one RST_STREAM per stream within the window: `late-data-quiet` and `late-headers-dropped` (no frame but the connection WINDOW_UPDATE for frames on a stream we reset lately), `rst-quiet` (never one in answer to RST_STREAM), `one-reply`; the engine remembers the last 128 streams it reset (`note_reset` in `drop_strm`, which every RST_STREAM of ours goes through, from the engine's `settle` or the serve layer: `reset-remembered`, `settle-remembers`; at most `MAX_RECENT` = 128, part of `bounded-state`); `case-late-data` and `tests/tlsweb_h2cases.py` case 9 check that only one RST_STREAM is sent (open item O-1, done 2026-12-21, branch h2/reset-memory) |
| T-048 | [5.4.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.4.2) | MUST NOT | server | Proved | H7 | `rst-quiet`: a received RST_STREAM sends no frame and is never a stream error (only connection errors: idle id, flood limit) |
| T-049 | [5.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.5) | MUST | recipient | Proved | H5 | unknown frame types are ignored (`unknown-ignored`, h2spec http2/4.1, http2/5.5); `check_setting` accepts unknown settings and the engine reads ids 1 and 4 only (`init_of`, `hts_of`); the error code of a received RST_STREAM or GOAWAY is never read (`on_rst`, `dispatch`); unknown flags are ignored (`flag` tests known bits only) |
| T-050 | [5.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.5) | MUST | recipient | Proved | H3 | `unknown-ignored`, `vec-unknown` |
| T-051 | [5.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.5) | MUST | recipient | Proved | H5 | `dispatch` checks the field block first: inside one, any frame but a CONTINUATION of the same stream, unknown types included, is `P_INBLOCK`, connection PROTOCOL_ERROR; `case-block-interrupted`, `case-block-other-stream`, h2spec http2/5.5 |
| T-052 | [5.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.5) | SHOULD | spec author | Not applicable | H0 | extension authors only |
| T-053 | [5.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.5) | MUST | extension | Not applicable | H0 | binds endpoints using an extension; we implement none |
| T-054 | [5.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-5.5) | MUST | spec author | Not applicable | H0 | extension authors only |
| T-055 | [6.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.1) | MUST | sender | Proved | H3 | we never pad: `data_frame` sets END_STREAM only (`sent-data`) |
| T-056 | [6.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.1) | MUST | sender, recipient | Proved | H3 | `err-data-stream0`; `sent-data` takes a stream id above 0 |
| T-057 | [6.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.1) | MUST | recipient | Proved | H3 | `err-data-stream0`, `vec-data-stream0` |
| T-058 | [6.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.1) | MUST | recipient | Proved | H5 | `closed-data` (stream STREAM_CLOSED on half-closed (remote) or closed streams), `idle-data` (connection PROTOCOL_ERROR on idle ones); half-closed (local) accepts DATA; `case-halfclosed-data`, `case-closed-data`, h2spec http2/6.1 |
| T-059 | [6.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.1) | MUST | recipient | Proved | H3 | `err-data-pad`, `vec-data-pad` |
| T-060 | [6.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.2) | MUST | sender | Proved | H3 | we never pad: `headers_frame` sets END_HEADERS and END_STREAM only (`sent-headers`) |
| T-061 | [6.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.2) | MUST | sender | Proved | H3 | `headers_frame` always sets END_HEADERS (`sent-headers`), so it is never followed by CONTINUATION |
| T-062 | [6.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.2) | MUST | recipient | Proved | H5 | as T-051 (`P_INBLOCK`); `case-block-interrupted`, `case-block-other-stream`, h2spec http2/6.2 |
| T-063 | [6.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.2) | MUST | sender, recipient | Proved | H3 | `err-headers-stream0`; `sent-headers` takes a stream id above 0 |
| T-064 | [6.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.2) | MUST | recipient | Proved | H3 | `err-headers-stream0` |
| T-065 | [6.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.2) | MUST | recipient | Proved | H3 | `err-headers-pad` |
| T-066 | [6.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.3) | MUST | recipient | Proved | H3 | `err-priority-stream0` |
| T-067 | [6.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.3) | MUST | recipient | Proved | H3 | `err-priority-size` |
| T-068 | [6.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.4) | MUST NOT | server | Proved | H5 | `on_rst` drops the stream (`put s 0 0`), so `pump` drops its waiting reply (`live_p`, `live_q`) and `grant_n` gives it nothing; `no-idle-frames`; `case-client-reset`; the only later frame is the RST_STREAM STREAM_CLOSED §5.1 asks for if the client keeps sending |
| T-069 | [6.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.4) | MUST | server | Proved | H7 | as T-029 (`late-data-quiet`, `late-headers-dropped`, `reset-remembered`, `settle-remembers`; `case-late-data`, `case-late-trailers`, `tests/tlsweb_h2cases.py` case 9) (open item O-1, done 2026-12-21, branch h2/reset-memory) |
| T-070 | [6.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.4) | MUST | sender, recipient | Proved | H3 | `err-rst-stream0`; `sent-rst` |
| T-071 | [6.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.4) | MUST | recipient | Proved | H3 | `err-rst-stream0` |
| T-072 | [6.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.4) | MUST NOT | sender | Proved | H5 | a stream error is only on an id at or below the highest seen (`dispatch` turns a stream error on a higher id into a connection error; `P_DCLOSED`, `P_SWINDOW`, `P_REFUSED` are on used ids), `no-idle-frames`; ids below the highest are closed, not idle (§5.1.1) |
| T-073 | [6.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.4) | MUST | recipient | Proved | H5 | `idle-rst`: connection PROTOCOL_ERROR; `case-idle-rst`, h2spec http2/6.4 |
| T-074 | [6.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.4) | MUST | recipient | Proved | H3 | `err-rst-size` |
| T-075 | [6.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5) | MUST | server | Proved | H5 | as T-006 (`recv`, `f_settings`); SETTINGS from the client at any time are applied and acknowledged (`on_settings`) |
| T-076 | [6.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5) | MUST | server | Proved | H5 | HEADER_TABLE_SIZE lowers our encoder's table (`lower_to`, `table-lower`, `block-starts`); ENABLE_PUSH is checked (`err-enable-push`) and binds pushes we never make; MAX_CONCURRENT_STREAMS binds streams we never open; INITIAL_WINDOW_SIZE moves the stream windows (`shifted`, `case-initial-window`); MAX_FRAME_SIZE is checked (`err-max-frame`) and our frames are at most 16384, its minimum (`grant_n`, `answer`); MAX_HEADER_LIST_SIZE is advisory (§6.5.2) and our reply blocks are far below 8192 |
| T-077 | [6.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5) | MUST | sender | Proved | H3 | `settings_ack` has an empty payload (`sent-settings-ack`, `vec-settings-ack`) |
| T-078 | [6.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5) | MUST | recipient | Proved | H3 | `err-settings-ack-size` |
| T-079 | [6.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5) | MUST | sender | Proved | H3 | `our_settings` and `settings_ack` are on stream 0 (`sent-settings`, `vec-our-settings`) |
| T-080 | [6.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5) | MUST | recipient | Proved | H3 | `err-settings-stream` |
| T-081 | [6.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5) | MUST | recipient | Proved | H3 | a frame is read only once complete (`frame_parse` None, `vec-partial`); bad values are PROTOCOL_ERROR or FLOW_CONTROL_ERROR (`err-enable-push`, `err-max-frame`, `err-initial-window`); bad lengths the FRAME_SIZE_ERROR of T-082 |
| T-082 | [6.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5) | MUST | recipient | Proved | H3 | `err-settings-size` |
| T-083 | [6.5.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.2) | MUST NOT | server | Proved | H5 | we send no PUSH_PROMISE whatever SETTINGS_ENABLE_PUSH says: `no-idle-frames` (engine), `answer` and `pump` write only HEADERS, DATA and RST_STREAM, and `h2/` has no PUSH_PROMISE writer |
| T-084 | [6.5.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.2) | MUST | client | Not applicable | H0 | clients only |
| T-085 | [6.5.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.2) | MUST | recipient | Proved | H3 | `err-enable-push` |
| T-086 | [6.5.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.2) | MUST NOT | server | Proved | H3 | `our_settings` sends ids 3 and 6 only (`vec-our-settings`) |
| T-087 | [6.5.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.2) | MUST | server | Proved | H3 | `our_settings` does not include ENABLE_PUSH (`vec-our-settings`) |
| T-088 | [6.5.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.2) | MUST | client | Not applicable | H0 | clients only |
| T-089 | [6.5.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.2) | SHOULD NOT | server | Proved | H5 | the client's MAX_CONCURRENT_STREAMS is never read (`init_of`, `hts_of` read ids 4 and 1 only), so 0 is not special |
| T-090 | [6.5.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.2) | SHOULD | server | Proved | H3 | we always advertise 100 (`vec-our-settings`, D3) |
| T-091 | [6.5.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.2) | MUST | recipient | Proved | H3 | `err-initial-window`, `vec-settings-window` |
| T-092 | [6.5.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.2) | MUST | sender | Proved | H3 | we do not advertise MAX_FRAME_SIZE, so it stays 16384 (`vec-our-settings`) |
| T-093 | [6.5.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.2) | MUST | recipient | Proved | H3 | `err-max-frame` |
| T-094 | [6.5.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.2) | MUST | recipient | Proved | H5 | `check_setting` accepts unknown ids (H3), and the engine reads ids 1 and 4 only (`init_of`, `hts_of`); h2spec http2/6.5.2 |
| T-095 | [6.5.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.3) | MUST | server | Proved | H5 | a SETTINGS frame takes effect in the step that reads it (`on_settings`, `enc_after`) |
| T-096 | [6.5.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.3) | MUST | server | Proved | H5 | values are walked in order and the last of each id wins (`init_of`, `hts_of`); one frame is processed at a time. One choice: INITIAL_WINDOW_SIZE moves the windows once, by the last value (`HTTP2-PLAN.md`, H5 part 1, Choices) |
| T-097 | [6.5.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.3) | MUST | server | Proved | H5 | as T-094 |
| T-098 | [6.5.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.5.3) | MUST | server | Proved | H7 | `settings-acked-now`: the ACK is in the same step's output; h2spec http2/6.5.3 |
| T-099 | [6.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.6) | MUST | server | Excluded | H0 | server push Excluded: we never send PUSH_PROMISE |
| T-100 | [6.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.6) | MUST | server | Excluded | H0 | server push Excluded |
| T-101 | [6.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.6) | MUST | server | Excluded | H0 | server push Excluded |
| T-102 | [6.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.6) | MUST | client | Not applicable | H0 | receivers of PUSH_PROMISE are clients; a server rejects every PUSH_PROMISE (T-195) |
| T-103 | [6.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.6) | MUST | server | Excluded | H0 | server push Excluded |
| T-104 | [6.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.6) | MUST | recipient | Proved | H3 | every PUSH_PROMISE received is connection PROTOCOL_ERROR (`err-push-promise`), the error this row asks for |
| T-105 | [6.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.6) | MUST NOT | server | Proved | H5 | as T-083 |
| T-106 | [6.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.6) | MUST | client | Not applicable | H0 | clients only |
| T-107 | [6.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.6) | MUST NOT/MUST | server | Excluded | H0 | server push Excluded |
| T-108 | [6.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.6) | MUST | recipient | Proved | H3 | `err-push-promise` (same error for every PUSH_PROMISE) |
| T-109 | [6.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.6) | MUST | client | Not applicable | H0 | clients only |
| T-110 | [6.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.6) | MUST | recipient | Proved | H3 | `err-push-promise` |
| T-111 | [6.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.6) | MUST | recipient | Proved | H3 | `err-push-promise` |
| T-112 | [6.7](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.7) | MUST | sender | Proved | H3 | `ping_ack` echoes the 8 checked bytes (`sent-ping-ack` takes a payload of length 8; `err-ping-size`) |
| T-113 | [6.7](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.7) | MUST | server | Proved | H7 | `ping-answered`: one PING ACK with the same payload (`f_pong p`); `case-ping`, h2spec http2/6.7 |
| T-114 | [6.7](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.7) | SHOULD | server | Proved | H5 | `tail`: in a step, the engine's frames (the PING ACK among them) come before any DATA that step sends (`pump` runs last); bytes already waiting in tlsweb's buffer from earlier steps go first |
| T-115 | [6.7](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.7) | MUST | sender | Proved | H3 | `ping_ack` sets ACK (`sent-ping-ack`) |
| T-116 | [6.7](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.7) | MUST NOT | server | Proved | H7 | `ping-ack-quiet`: a PING with ACK changes nothing and sends nothing; h2spec http2/6.7 |
| T-117 | [6.7](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.7) | MUST | recipient | Proved | H3 | `err-ping-stream` |
| T-118 | [6.7](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.7) | MUST | recipient | Proved | H3 | `err-ping-size`, `vec-ping-7` |
| T-119 | [6.8](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.8) | MUST NOT | client | Not applicable | H0 | binds the endpoint that opens streams (clients); we open none |
| T-120 | [6.8](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.8) | SHOULD | server | Proved | H6 | as T-045; at the idle deadline the GOAWAY is NO_ERROR (`idle-goaway`, `run-shuts`), and it is the last thing sent (`h2-goaway-then-notify`) |
| T-121 | [6.8](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.8) | SHOULD | server | Proved | H7 | a client GOAWAY on an open connection sends nothing and leaves every stream, window and id as they were (`goaway-received`); its event is ignored (`goaway-ignored`), so the step gives what any frame without an event gives and keeps every request entry (`client-goaway`, h2 `specs/Close.antt`): streams already open are still answered. The connection then ends at the idle deadline with our GOAWAY NO_ERROR, then close_notify (T-120); `tests/tlsweb_h2cases.py` case 8 (request, client GOAWAY: reply, our GOAWAY naming stream 1, close_notify) |
| T-122 | [6.8](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.8) | MUST | recipient | Proved | H3 | `err-goaway-stream` |
| T-123 | [6.8](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.8) | MUST NOT | server | Proved | H5 | at most one GOAWAY per connection (T-041), so its last stream id never increases |
| T-124 | [6.8](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.8) | SHOULD | server | Excluded | H6 | decided in H6: one GOAWAY NO_ERROR with the last processed id at the idle deadline, as nginx does; the two-step form protects requests in flight when a server stops on its own, and ours stops a connection only after 10 s with none (`HTTP2-PLAN.md`, H6 status) |
| T-125 | [6.8](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.8) | MUST | server | Proved | H5 | no field block can arrive after our GOAWAY: `recv` reads nothing once closed (`closed-final`) and tlsweb closes after it (`h2-in-order`), so no compression state can go out of step; before it, every block is decoded, refused streams' too (`on_refused`) |
| T-126 | [6.8](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.8) | MUST | server | Proved | H6 | tlsweb's I/O spec (`Allows`) allows no write but to sockets, so no debug data is logged or stored |
| T-127 | [6.9](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9) | MUST | recipient | Proved | H5 | only DATA is checked against windows (`on_data`); `dispatch` handles every other frame whatever the windows are |
| T-128 | [6.9](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9) | MUST | recipient | Proved | H3 | `err-window-zero-stream`, `err-window-zero-conn`, `vec-window-zero` |
| T-129 | [6.9](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9) | MUST NOT | recipient | Proved | H7 | `window-closed-quiet`: WINDOW_UPDATE on a closed stream is ignored; on a half-closed (remote) one it is applied (`on_window`); h2spec http2/6.9 |
| T-130 | [6.9](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9) | MUST | recipient | Proved | H5 | `window-refused`, `window-padding`, `consume-credit`, `once-credit`: every DATA frame's payload, padding included, is counted against the connection window and given back: at once on a closed stream (`cwu` in the `P_DCLOSED` branch) and for padding, and for a request's data when its handler takes it; `step-held` keeps what handlers hold within the 65535-byte window (BODIES-PLAN.md D14, D17) |
| T-131 | [6.9](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9) | MUST | recipient | Proved | H3 | `err-window-size` |
| T-132 | [6.9.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9.1) | MUST NOT | sender | Proved | H5 | `window-respected` |
| T-133 | [6.9.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9.1) | MUST NOT | sender | Proved | H5 | our receive windows start at 65535 (we never send INITIAL_WINDOW_SIZE: `f_settings`) and our WINDOW_UPDATEs give back exactly what a DATA frame took (`cwu`, `swu`), so they never pass 65535 |
| T-134 | [6.9.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9.1) | MUST | sender | Proved | H5 | `over`: past 2^31-1 a connection window is `P_CWINDOW` (connection FLOW_CONTROL_ERROR), a stream window `P_SWINDOW` (stream FLOW_CONTROL_ERROR); `case-window-overflow`, `case-stream-window-overflow`, h2spec http2/6.9.1 |
| T-135 | [6.9.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9.2) | MUST | sender | Proved | H5 | `shifted`: every stream window moves by new - old (windows held as w + 2^31, so they may go negative); `case-initial-window`, h2spec http2/6.9.2 |
| T-136 | [6.9.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9.2) | MUST/MUST NOT | sender | Proved | H5 | `window-respected` with signed windows: `avail` is 0 for a negative window, so no DATA goes until WINDOW_UPDATEs make it positive; `case-window-zero` |
| T-137 | [6.9.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9.2) | MUST | recipient | Proved | H5 | `shift_ok` fails past 2^31-1: `P_INITIAL`, connection FLOW_CONTROL_ERROR; h2spec http2/6.9.2 |
| T-138 | [6.9.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.9.3) | MUST | recipient | Proved | H5 | we never lower our INITIAL_WINDOW_SIZE (`f_settings` holds ids 3 and 6 only), and received DATA is never checked against a receive window, so data past one is accepted |
| T-139 | [6.10](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.10) | MUST | sender | Proved | H5 | we send no CONTINUATION: `answer` sends one HEADERS with END_HEADERS, or RST_STREAM INTERNAL_ERROR when the block would not fit |
| T-140 | [6.10](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.10) | MUST | recipient | Proved | H5 | as T-051 |
| T-141 | [6.10](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.10) | MUST | sender, recipient | Proved | H3 | `err-continuation-stream0`; `sent-continuation` takes a stream id above 0 |
| T-142 | [6.10](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.10) | MUST | recipient | Proved | H3 | `err-continuation-stream0` |
| T-143 | [6.10](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.10) | MUST | sender, recipient | Proved | H5 | we send no CONTINUATION (T-139); received: `on_cont` refuses one with no open block (`P_STRAY`) and `dispatch` one on another stream (`P_INBLOCK`); `case-stray-continuation`, `case-continuation` |
| T-144 | [6.10](https://www.rfc-editor.org/rfc/rfc9113.html#section-6.10) | MUST | recipient | Proved | H5 | `P_STRAY` and `P_INBLOCK` are connection PROTOCOL_ERROR (`err_of`); h2spec http2/6.10 |
| T-145 | [7](https://www.rfc-editor.org/rfc/rfc9113.html#section-7) | MUST NOT | recipient | Proved | H5 | the code of a received RST_STREAM or GOAWAY is never read (`on_rst` takes no payload, `dispatch` gives GOAWAY as event 6, which `on_event` ignores) |
| T-146 | [8.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.1) | MUST NOT | sender | Proved | H5 | as T-139: one HEADERS frame with END_HEADERS, so nothing can come between |
| T-147 | [8.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.1) | MUST NOT | sender | Proved | H5 | we send no trailers: `answer-head` (HEADERS, then the content as DATA) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-148 | [8.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.1) | MUST | server | Proved | H5 | `on_trailers`: trailers must end the stream and pass `regulars` (no pseudo-header field), else RST_STREAM PROTOCOL_ERROR (`case-trailer-pseudo`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-149 | [8.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.1) | MUST | server | Proved | H5 | `on_trailers`: a second HEADERS without END_STREAM makes the request malformed (RST_STREAM PROTOCOL_ERROR) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-150 | [8.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.1) | MUST NOT | client | Not applicable | H0 | clients only |
| T-151 | [8.1.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.1.1) | MUST NOT | intermediary | Not applicable | H0 | intermediaries only |
| T-152 | [8.1.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.1.1) | MUST | server | Proved | H5 | `malformed`: RST_STREAM PROTOCOL_ERROR for every malformed request (D5): `h2_answer` None, bad trailers, Content-Length disagreeing with DATA (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-153 | [8.1.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.1.1) | MUST NOT | client | Not applicable | H0 | clients only |
| T-154 | [8.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2) | MUST | sender | Proved | H5 | `h2_fields`: `:status` and the reply fields with lowercase names (`lname`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-155 | [8.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2.1) | SHOULD | server | Proved | H5 | `fields-clean`, `regular-clean`: names are lowercase tokens, values follow field-value (VCHAR, SP, HTAB, obs-text) without SP or HTAB at either end (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-156 | [8.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2.1) | MUST | server | Proved | H5 | `fields-clean` (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-157 | [8.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2.1) | MUST NOT | server | Proved | H5 | `name-byte-range`: name bytes are tokens (33 to 126) without uppercase (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-158 | [8.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2.1) | MUST NOT | server | Proved | H5 | `name-byte-range`: no colon in regular names; `walk` only takes the four request pseudo-header fields (`case-f-colon`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-159 | [8.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2.1) | MUST NOT | server | Proved | H5 | `value-byte-safe`: no NUL, LF or CR in values (`case-f-cr`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-160 | [8.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2.1) | MUST NOT | server | Proved | H5 | `value_ok` (`edge_ok`): no SP or HTAB at either end of a value (`case-f-lead-space`, `case-f-trail-tab`, `case-f-inner-space`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-161 | [8.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2.1) | MUST | server | Proved | H5 | `fields-clean`: a request whose fields break these rules is malformed (`h2_answer` None, then RST_STREAM PROTOCOL_ERROR, as T-152) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-162 | [8.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2.1) | MUST NOT | intermediary | Not applicable | H0 | intermediaries only |
| T-163 | [8.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2.1) | SHOULD | server | Excluded | H0 | D5: malformed requests get RST_STREAM PROTOCOL_ERROR only, no 400 (§8.1.1 lets a server send a response first; we do not) |
| T-164 | [8.2.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2.2) | MUST NOT | sender | Proved | H5 | `h2_fields`: `:status`, then the reply's fields without Connection; no connection-specific field is sent (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-165 | [8.2.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2.2) | MUST | server | Proved | H5 | `regular-clean` (`conn_name`): Connection, Keep-Alive, Proxy-Connection, Transfer-Encoding, Upgrade make a request malformed (`case-f-connection`, `case-f-transfer-encoding`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-166 | [8.2.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2.2) | MUST NOT | server | Proved | H5 | `regular-clean`: TE only with the value "trailers" (`case-f-te-gzip`, `case-f-te-trailers`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-167 | [8.2.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2.2) | MUST | intermediary | Not applicable | H0 | intermediaries only |
| T-168 | [8.2.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.2.3) | MUST | server | Not applicable | H7 | no Cookie field reaches anything that reads it: `reply_req` reads no Cookie and we pass requests to no other context. If one ever does, `req_h2` must join them, dropping empty values first so that `fields-clean` still holds (`HTTP2-PLAN.md`, HPACK plug status) |
| T-169 | [8.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3) | MUST NOT | sender | Proved | H5 | `h2_fields`: the only pseudo-header field we send is `:status` (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-170 | [8.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3) | MUST NOT | sender, recipient | Proved | H5 | we send `:status` only; a `:status` in a request is malformed (`case-f-status`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-171 | [8.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3) | MUST NOT | sender | Proved | H5 | we send no trailers (T-147) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-172 | [8.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3) | MUST | server | Proved | H5 | `pseudo`: a pseudo-header field other than `:method`, `:scheme`, `:path`, `:authority` makes the request malformed (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-173 | [8.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3) | MUST | sender | Proved | H5 | `h2_fields`: `:status` is the first field (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-174 | [8.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3) | MUST | server | Proved | H5 | `walk`: a pseudo-header field after a regular field is malformed (`case-f-pseudo-late`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-175 | [8.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3) | MUST NOT | sender | Proved | H5 | `h2_fields`: one `:status` (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-176 | [8.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3) | MUST | server | Proved | H5 | `pseudo`: a repeated pseudo-header field is malformed (`case-two-methods`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-177 | [8.3.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3.1) | MUST NOT | server | Proved | H5 | `build`: the authority is `:authority` when present, Host only without it (`case-f-host`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-178 | [8.3.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3.1) | MUST/MUST NOT | client | Not applicable | H0 | clients only |
| T-179 | [8.3.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3.1) | MUST NOT | client | Not applicable | H0 | clients only |
| T-180 | [8.3.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3.1) | SHOULD | server | Proved | H5 | `build`: a Host field differing from `:authority` makes the request malformed (`case-f-host-differs`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-181 | [8.3.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3.1) | MUST | intermediary | Not applicable | H0 | binds servers other than origin servers; we are an origin server |
| T-182 | [8.3.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3.1) | MUST/MUST NOT | intermediary | Not applicable | H0 | intermediaries only |
| T-183 | [8.3.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3.1) | MUST | intermediary | Not applicable | H0 | intermediaries only |
| T-184 | [8.3.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3.1) | MUST NOT | client | Not applicable | H0 | clients only (the authority is checked with the HTTP/1.1 host rules in `reply_req`, which refuse userinfo with 400) |
| T-185 | [8.3.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3.1) | MUST NOT | client | Not applicable | H0 | clients only; an empty `:path` is an invalid pseudo-header (T-188) |
| T-186 | [8.3.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3.1) | MUST | client | Not applicable | H0 | clients only |
| T-187 | [8.3.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3.1) | MUST | client | Not applicable | H0 | clients only |
| T-188 | [8.3.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3.1) | MUST | server | Proved | H5 | `build`: exactly one `:method`, `:scheme` and `:path` (a valid path: "/" first, or "*"), CONNECT only `:method` and `:authority` (`case-no-path`, `case-f-relative-path`, `case-f-connect`, `case-f-connect-path`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-189 | [8.3.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.3.2) | MUST | sender | Proved | H5 | `h2_fields`: every reply starts with `:status` (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| T-190 | [8.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.4) | MUST | server | Excluded | H0 | server push Excluded |
| T-191 | [8.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.4) | MUST | client | Not applicable | H0 | clients only |
| T-192 | [8.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.4) | MUST NOT | cache | Not applicable | H0 | caches only |
| T-193 | [8.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.4) | MUST | server | Excluded | H0 | server push Excluded |
| T-194 | [8.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.4) | MUST | client | Not applicable | H0 | clients only |
| T-195 | [8.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.4) | MUST | server | Proved | H3 | `err-push-promise` |
| T-196 | [8.4.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.4.1) | MUST | server | Excluded | H0 | server push Excluded |
| T-197 | [8.4.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.4.1) | MUST | server | Excluded | H0 | server push Excluded |
| T-198 | [8.4.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.4.1) | MUST | client | Not applicable | H0 | clients only |
| T-199 | [8.4.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.4.1) | SHOULD | server | Excluded | H0 | server push Excluded |
| T-200 | [8.4.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.4.1) | MUST NOT | client | Not applicable | H0 | clients only (a server rejects it, T-195) |
| T-201 | [8.4.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.4.1) | MUST | server | Excluded | H0 | server push Excluded |
| T-202 | [8.4.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.4.2) | SHOULD NOT | client | Not applicable | H0 | clients only |
| T-203 | [8.4.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.4.2) | MUST | client | Not applicable | H0 | clients only |
| T-204 | [8.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.5) | MUST | client | Excluded | H0 | CONNECT Excluded (405, as in HTTP/1.1) |
| T-205 | [8.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.5) | MUST NOT/MUST | server | Excluded | H0 | CONNECT Excluded: no stream is ever connected |
| T-206 | [8.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.5) | MUST | proxy | Not applicable | H0 | proxies only |
| T-207 | [8.7](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.7) | MUST NOT | server | Proved | H5 | REFUSED_STREAM only for `P_REFUSED`, whose block is decoded and dropped (`on_refused`), never passed to `reply_req`; every GOAWAY names the highest stream id seen (`goaway-last`, `idle`), never below a processed one |
| T-208 | [8.7](https://www.rfc-editor.org/rfc/rfc9113.html#section-8.7) | MUST NOT/MUST | server | Proved | H5 | as T-207 |
| T-209 | [9.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.1) | SHOULD NOT | client | Not applicable | H0 | clients only |
| T-210 | [9.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.1) | SHOULD | client | Not applicable | H0 | clients only |
| T-211 | [9.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.1) | SHOULD | server | Proved | H6 | as T-045 |
| T-212 | [9.1.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.1.1) | MUST | client | Not applicable | H0 | binds clients that reuse a connection; our side is the 421 for names outside the certificate (`misdirect` on the Req's authority, H2) |
| T-213 | [9.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2) | MUST | server | Proved | 2b | TLS 1.3 only: `ch_ok` requires supported_versions to list TLS 1.3 (`tls/specs/Lib.antt`) |
| T-214 | [9.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2) | SHOULD | server | Proved | H7 | both SHOULDs of RFC 9325 not followed at H7 are now. Ticket key rotation (§3.4, O-3, branch tls/ticket-rotation): the server holds the current and the previous ticket secrets (`/certs/ticketkey` of 64 bytes, current then previous; 32 bytes or no file as before, `Ticketed`); new tickets are sealed under the current one only (`keys_of`, `ticket-sealed-current`), a ticket opens only under the current or the previous one (`psk_two`, `ticket-opens-two`), and under neither it gets a full handshake, no error (`ticket-other-full`); `tools/rotate-ticketkey.sh` writes a new current key before the old one, so a ticket lives through one rotation, not two; `tests/tlsweb_ticketkey.py` (rotation cases). HSTS (O-2, branch tlsweb/hsts): Strict-Transport-Security (§3.2, RFC 6797) with `max-age=86400` only, exactly once on every tlsweb reply over HTTP/1.1 and HTTP/2 (`secured`, `out_resp`; `http/proofs/Hsts.antt` `tlsweb-sts-once`, `sts-count`; `h2-resp-tls`; HPACK as D4, static name index 56 and a literal value, never indexed, `case-sts-field`), never over plain HTTP (RFC 6797 7.2, `web-no-sts`); `tests/tlsweb_ranges.py` and `tests/tlsweb_h2cases.py` case 10, `tests/tlsweb_h2_run.sh`, conformance "no HSTS ..." on web. Followed: TLS 1.3 only (`ch_ok`, T-213), no compression (T-238), no renegotiation, AEAD suites with 128-bit keys or more (ChaCha20-Poly1305, AES-128-GCM; AES-256 offered alone refused, `tests/tlsweb_suites.py`), forward secrecy (X25519 in every handshake, resumption psk_dhe_ke only), no 0-RTT, tickets live one day, P-256 certificate (128-bit security), SNI accepted (T-215), ALPN (T-001) |
| T-215 | [9.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2) | MUST | server | Proved | 2b | server_name is accepted and skipped like every extension we do not use (`ch_ok`, `ext_in`); one certificate; tests/tlsweb_hosts.py sends SNI |
| T-216 | [9.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2) | MUST | client | Not applicable | H0 | clients only |
| T-217 | [9.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2.1) | MUST | server | Not applicable | H0 | TLS 1.2 only; we speak TLS 1.3, which has no compression |
| T-218 | [9.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2.1) | MUST | server | Not applicable | H0 | TLS 1.2 only; TLS 1.3 has no renegotiation |
| T-219 | [9.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2.1) | MUST | server | Not applicable | H0 | TLS 1.2 only (§9.2.1) |
| T-220 | [9.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2.1) | MUST | server | Not applicable | H0 | TLS 1.2 only (§9.2.1) |
| T-221 | [9.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2.1) | SHOULD | server | Not applicable | H0 | TLS 1.2 only (§9.2.1) |
| T-222 | [9.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2.1) | MUST | server | Not applicable | H0 | TLS 1.2 only (§9.2.1); X25519 is 255 bits anyway |
| T-223 | [9.2.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2.1) | MUST | client | Not applicable | H0 | clients only |
| T-224 | [9.2.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2.2) | SHOULD NOT | server | Not applicable | H0 | TLS 1.2 cipher suites only (§9.2.2) |
| T-225 | [9.2.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2.2) | MUST NOT | server | Not applicable | H0 | TLS 1.2 cipher suites only (§9.2.2); we never send INADEQUATE_SECURITY |
| T-226 | [9.2.2](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2.2) | MUST | server | Not applicable | H0 | TLS 1.2 deployments only |
| T-227 | [9.2.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2.3) | MUST NOT | server | Proved | 2b | the tlsweb trace spec allows only the NewSessionTicket record after the handshake (`keyed`), never a CertificateRequest |
| T-228 | [9.2.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-9.2.3) | MUST | client | Not applicable | H0 | clients only |
| T-229 | [10.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-10.3) | MUST | intermediary | Not applicable | H0 | intermediaries only |
| T-230 | [10.3](https://www.rfc-editor.org/rfc/rfc9113.html#section-10.3) | MUST | intermediary | Not applicable | H0 | intermediaries only |
| T-231 | [10.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-10.4) | MUST | server | Excluded | H0 | server push Excluded (one tenant anyway) |
| T-232 | [10.4](https://www.rfc-editor.org/rfc/rfc9113.html#section-10.4) | MUST NOT | client | Not applicable | H0 | clients and caches only |
| T-233 | [10.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-10.5) | SHOULD | client | Not applicable | H0 | clients only |
| T-234 | [10.5](https://www.rfc-editor.org/rfc/rfc9113.html#section-10.5) | SHOULD | server | Proved | H5 | flood counters for client RST_STREAM, PING, SETTINGS and empty frames, the 1001st is GOAWAY ENHANCE_YOUR_CALM (`MAX_RESETS` ..., `P_RESETS` ...), blocks over 8192 bytes ENHANCE_YOUR_CALM; `bounded-state`; `case-rapid-reset`, `case-ping-flood`, `case-settings-flood`, `case-empty-flood` |
| T-235 | [10.5.1](https://www.rfc-editor.org/rfc/rfc9113.html#section-10.5.1) | MUST | server | Proved | H5 | every field block the engine completes (request, trailers, refused stream) goes through `dec_c`, which keeps the decoder's table in the connection (`case-dynamic-table`); a block over 8192 bytes or HEADERS on a closed stream closes the connection (part 1) |
| T-236 | [10.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-10.6) | MUST NOT | server | Proved | H5 | no content coding (as HTTP/1.1), and our fields never enter a dynamic table (`henc_field`: static indexes and literals without indexing; `hpack-encode-roundtrip` leaves the table unchanged) |
| T-237 | [10.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-10.6) | MUST NOT | server | Proved | H5 | as T-236 |
| T-238 | [10.6](https://www.rfc-editor.org/rfc/rfc9113.html#section-10.6) | MUST NOT | server | Proved | 2b | TLS 1.3 has no compression; `ch_frame` requires the null compression method only |
| T-239 | [10.7](https://www.rfc-editor.org/rfc/rfc9113.html#section-10.7) | SHOULD | intermediary | Not applicable | H0 | intermediaries only |

## RFC 7541, HPACK (rows K-001 to K-020)

| Id | § | Keyword | Role | Status | Phase | Evidence |
|---|---|---|---|---|---|---|
| K-001 | [2.1](https://www.rfc-editor.org/rfc/rfc7541.html#section-2.1) | MUST | encoder | Proved | H4 | `hpack-encode-roundtrip`: decoding our block gives our fields in their order |
| K-002 | [2.1](https://www.rfc-editor.org/rfc/rfc7541.html#section-2.1) | MUST | decoder | Proved | H4 | `hdecode` (`fcons` puts each field before the rest, in block order), code equal to it (`decode`); Appendix C as theorems (`HpackVectors.antt`); the hpack-test-case corpus (`./hpackcorpus.sh`, 43,875 blocks) |
| K-003 | [2.3.2](https://www.rfc-editor.org/rfc/rfc7541.html#section-2.3.2) | MUST NOT | decoder | Proved | H4 | the dynamic table is a list (`tadd`); nothing checks for duplicates |
| K-004 | [2.3.3](https://www.rfc-editor.org/rfc/rfc7541.html#section-2.3.3) | MUST | decoder | Proved | H4 | `entry`: an index past 61 plus the dynamic table's length is None, a decoding error, then connection COMPRESSION_ERROR (`on_block`, T-018); h2spec hpack/2.3.3 |
| K-005 | [3.2](https://www.rfc-editor.org/rfc/rfc7541.html#section-3.2) | MUST | decoder | Proved | H4 | `hdecode`, `hrep` follow §3.2 and §6, code equal to them; `hpack-bounded`; Appendix C (`HpackVectors.antt`); corpus as K-002 |
| K-006 | [4.2](https://www.rfc-editor.org/rfc/rfc7541.html#section-4.2) | MUST | encoder | Proved | H5 | our encoder never inserts (D4); `table-never-grows`: the size we signal only goes down, to the client's SETTINGS_HEADER_TABLE_SIZE (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| K-007 | [4.2](https://www.rfc-editor.org/rfc/rfc7541.html#section-4.2) | MUST | encoder, decoder | Proved | H5 | `block-starts`: the size update goes first in the first block after the change (`case-table-size`) (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| K-008 | [4.2](https://www.rfc-editor.org/rfc/rfc7541.html#section-4.2) | MUST | encoder | Proved | H5 | `lower_to`: several reductions before the next block keep the smallest (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| K-009 | [5.1](https://www.rfc-editor.org/rfc/rfc7541.html#section-5.1) | MUST | decoder | Proved | H4 | `hint`: values of 2^32 or more and more than 5 continuation octets are None, a decoding error |
| K-010 | [5.2](https://www.rfc-editor.org/rfc/rfc7541.html#section-5.2) | MUST | decoder | Proved | H4 | `hfin`, `hpad_ok`: at most 7 bits of padding; `huffman-roundtrip`, `tpad-check`; h2spec hpack/5.2 |
| K-011 | [5.2](https://www.rfc-editor.org/rfc/rfc7541.html#section-5.2) | MUST | decoder | Proved | H4 | `hpad_ok`: the padding must be ones, the top bits of EOS (30 ones); h2spec hpack/5.2 |
| K-012 | [5.2](https://www.rfc-editor.org/rfc/rfc7541.html#section-5.2) | MUST | decoder | Proved | H4 | `hrun`: a complete EOS code (`hfind` gives 256) is None; h2spec hpack/5.2 |
| K-013 | [6.1](https://www.rfc-editor.org/rfc/rfc7541.html#section-6.1) | MUST | decoder | Proved | H4 | `entry`: index 0 is None, a decoding error; h2spec hpack/6.1 |
| K-014 | [6.2.3](https://www.rfc-editor.org/rfc/rfc7541.html#section-6.2.3) | MUST | intermediary | Not applicable | H0 | intermediaries only |
| K-015 | [6.2.3](https://www.rfc-editor.org/rfc/rfc7541.html#section-6.2.3) | MUST | encoder | Proved | H4 | we never use the never-indexed representation, so the rule binds nothing we send: `henc_field` emits only indexed fields and literals without indexing; we forward no field |
| K-016 | [6.2.3](https://www.rfc-editor.org/rfc/rfc7541.html#section-6.2.3) | MUST | intermediary | Not applicable | H0 | forwarding peers (intermediaries) only |
| K-017 | [6.3](https://www.rfc-editor.org/rfc/rfc7541.html#section-6.3) | MUST | encoder | Proved | H5 | `table-never-grows`: the size we signal is the client's SETTINGS_HEADER_TABLE_SIZE, never above it (H5 part 2, `h2/specs/Serve.antt`, `h2/proofs/ServeTheorems.antt`, `ServeCases.antt`) |
| K-018 | [6.3](https://www.rfc-editor.org/rfc/rfc7541.html#section-6.3) | MUST | decoder | Proved | H4 | `hsize`: a size update above 4096 (`MAX_TABLE`, what SETTINGS_HEADER_TABLE_SIZE allows, D3) is None; `hpack-bounded`; `case-table-over`; h2spec hpack/6.3 |
| K-019 | [7.1.3](https://www.rfc-editor.org/rfc/rfc7541.html#section-7.1.3) | MUST NOT | intermediary | Not applicable | H0 | intermediaries only |
| K-020 | [7.1.3](https://www.rfc-editor.org/rfc/rfc7541.html#section-7.1.3) | MUST | intermediary | Not applicable | H0 | re-encoding intermediaries only |

## RFC 7301, ALPN, server side (rows A-001 to A-008)

| Id | § | Keyword | Role | Status | Phase | Evidence |
|---|---|---|---|---|---|---|
| A-001 | [3.1](https://www.rfc-editor.org/rfc/rfc7301.html#section-3.1) | SHALL | sender, recipient | Proved | H1 | our EncryptedExtensions carries a ProtocolNameList (`ee_h11`, `ee-h11-form`); the ClientHello's is read as one (`alpn_walk`, `alpn_in`, `alpn-short-list`, `alpn-empty-list`) |
| A-002 | [3.1](https://www.rfc-editor.org/rfc/rfc7301.html#section-3.1) | MUST NOT | sender, recipient | Proved | H1 | our one name is `http/1.1` (`ee-h11-name`); a client list with an empty name or a name past the list is malformed, choice 3, closed (`alpn-empty-name`, `alpn-overrun`) |
| A-003 | [3.1](https://www.rfc-editor.org/rfc/rfc7301.html#section-3.1) | MUST | server | Proved | H1 | `ee_h11` holds exactly one name (`ee-h11-form`, `ee-h11-name`); without an ALPN extension EncryptedExtensions stays empty (`alpn-none`, `ee-8448`) |
| A-004 | [3.2](https://www.rfc-editor.org/rfc/rfc7301.html#section-3.2) | SHOULD | server | Proved | H1 | `alpn_of`: `h2` whenever offered, else `http/1.1`, whatever their places (`alpn-h2-h11`, `alpn-h11-h2`, `alpn-h2`, H6); tests/tlsweb_alpn.py |
| A-005 | [3.2](https://www.rfc-editor.org/rfc/rfc7301.html#section-3.2) | SHALL | server | Proved | H1 | `alpn_refused`, `alpn_alert` (`21 3 3 0 2 2 120`), tlsweb move `refused`, `refused-stopped`, `refused-shut` (`alpn-h2`, `alpn-h110` give choice 2); tests/tlsweb_alpn.py "h2 only" |
| A-006 | [3.2](https://www.rfc-editor.org/rfc/rfc7301.html#section-3.2) | SHALL | server | Proved | H1 | the choice is made once per handshake, kept in `Conn.alpn` (`hello_step`: `alpn ≡ alpn_rec rec`) and, since H6, decides the trace move after the handshake (`keyed2` for `h2`, `keyed` otherwise); no renegotiation in TLS 1.3 |
| A-007 | [3.2](https://www.rfc-editor.org/rfc/rfc7301.html#section-3.2) | SHALL NOT | server | Proved | H1 | re-checked in H6: `keyed2` (HTTP/2 moves only) needs `h2` chosen and `keyed` (HTTP/1.1 moves only) the other choice, so the moves follow the choice (`in-order`, `h2-in-order`) |
| A-008 | [5](https://www.rfc-editor.org/rfc/rfc7301.html#section-5) | SHOULD NOT/SHOULD | registry | Not applicable | H0 | protocol identifier registrations and their documents only |

## Gap list (Open rows)

Grouped by the phase that should close them. Rows with the same cause are listed together.

### Phase 3, responses

- None left: S-001 proved (`out-gram`, branch http/phase5-rest, 2026-12-20).

### Phase 4, connections

- None left: M-087, M-092, M-093, M-094, M-109, M-110, S-167, S-168 proved in tlsweb (2026-12-20). The plain `web` demo still sends no 100 (Continue).

### Phase 5, semantics

- Date, validators and conditional requests: done (branch http/conditional, 2026-12-20); If-Range done (branch http/phase5-rest): S-224, S-225, S-228, S-229.
- Range requests (RFC 9110 14), 206 and 416: none left (2026-12-20, branch http/ranges).
- Content negotiation basics: S-203 proved, S-197 excluded (no negotiation, branch http/phase5-rest). S-261 moved from Proved to Excluded now that a 206 can answer an If-Range request.

### Caching (RFC 9111)

- None: classified 2026-12-20 (branch http/caching); the 6 rows that bind the server as a sender are Proved, the other 69 bind caches, proxies, clients or IANA.

### HTTP/2 (RFC 9113, 7541, 7301)

Classified 2026-12-20 (branch docs/h2-matrix). Proved: ALPN (H1, 8 rows: the 7 server rows of RFC 7301 and T-001), the frame layer (H3, 48 rows) and 4 TLS rows from track 2b (T-213, T-215, T-227, T-238). Classified here (H0): 60 Not applicable, 20 Excluded. Open, by the phase that should close them (all closed now; the lists stay as the record):

- **H4, HPACK (12)**: K-001 to K-005, K-009 to K-013, K-015, K-018 (decoder equal to the spec, Huffman, integer bound, our encoder's round trip). T-018 proved by the HPACK plug (branch h2/plug).
- **H5, connection engine (66)**: preface and SETTINGS (T-006 to T-008, T-075, T-076, T-089, T-094 to T-098); field block sequencing and decoding (T-051, T-062, T-139, T-140, T-143, T-144, T-146); stream states and ids (T-021, T-022, T-027 to T-032, T-036, T-046 to T-048, T-058, T-068, T-069, T-072, T-073, T-083, T-105); errors and GOAWAY (T-040 to T-043, T-049, T-121, T-123, T-125, T-145, T-207, T-208); PING (T-113, T-114, T-116); flow control (T-037, T-127, T-129, T-130, T-132 to T-138); HTTP semantics over HTTP/2 (T-168, Cookie fields not joined yet); limits and compression (T-234, T-236, T-237). H5 part 2 (branch h2/engine2) proved 37: T-009, T-016, T-017, T-019, T-020, T-034, T-147 to T-149, T-152, T-154 to T-161, T-164 to T-166, T-169 to T-177, T-180, T-188, T-189, K-006 to K-008, K-017. The HPACK plug (branch h2/plug) proved T-235 and T-018.
- **H6, HTTP/2 in tlsweb (9, closed 2026-12-20, branch h2/live)**: Proved T-002, T-003 (preface from the serve layer, ALPN as the only door), T-126 (no debug data stored); Tested T-038 (reading promptly), T-044, T-045, T-120, T-211 (GOAWAY, then close: the trace spec allows close_notify from any HTTP/2 state, so these are tested with h2spec and `tests/tlsweb_h2.sh`); Excluded T-124 (one GOAWAY, decided).
- **H7, last classification (79, closed 2026-12-21, branch h2/h7)**: every H4 and H5 row above that was still Open now names the theorem, spec definition (code equal to it) or case that carries it: 72 Proved (H4: K-001 to K-005, K-009 to K-013, K-015, K-018; H5: the rest), five of them by theorems added in H7 to `h2/proofs/Engine.antt` (`ping-answered` T-113, `ping-ack-quiet` T-116, `rst-quiet` T-048, `settings-acked-now` T-007 and T-098, `window-closed-quiet` T-129); T-121 Tested (new case 8 of `tests/tlsweb_h2cases.py`: a client GOAWAY, our reply, then our GOAWAY and close_notify); T-168 Not applicable (nothing reads Cookie); 5 Excluded for now, each an open item in `HTTP2-PLAN.md` (H7 status): T-029, T-046, T-069, T-047 (O-1: frames the client sent before it saw our RST_STREAM get RST_STREAM again, and trailers end the connection, because the engine forgets streams it reset) and T-214 (O-2 HSTS, O-3 ticket key rotation, the two RFC 9325 points not followed; O-2 done since, branch tlsweb/hsts).
- **Open item O-1 (4, done 2026-12-21, branch h2/reset-memory)**: T-029, T-046, T-047, T-069 are Proved. The engine remembers the last 128 streams it reset; frames the client sent on one before it saw our RST_STREAM are handled quietly: DATA is counted for flow control and dropped, trailers are decoded and dropped (`reset-remembered`, `settle-remembers`, `late-data-quiet`, `late-headers-dropped` in `h2/proofs/Engine.antt`; cases `case-late-data`, `case-late-trailers`; `tests/tlsweb_h2cases.py` case 9). T-214 is the one HTTP/2 row still Excluded for now (O-2, O-3).
- **Open items O-2 and O-3 (1, done 2026-12-21)**: T-214 is Proved. O-2 (branch tlsweb/hsts) sends HSTS; O-3 (branch tls/ticket-rotation) rotates the ticket key: two ticket secrets, current and previous, new tickets under the current one only (`ticket-sealed-current`), tickets accepted under either (`ticket-opens-two`), any other a full handshake (`ticket-other-full`); `tools/rotate-ticketkey.sh`, `tests/tlsweb_ticketkey.py`.
- **Close proofs (5, done 2026-12-21, branch h2/close-proofs)**: T-044, T-045, T-120, T-121, T-211 are Proved. The trace spec now asks a reason for every close_notify on HTTP/2 (`Quit2`: the serve layer still open, everything it gave sent, or our record numbers spent) and reads no record after the serve layer closed; with the h2 lemmas in `h2/specs/Close.antt` (a closing step gives GOAWAY last, a closed state gives nothing, a client GOAWAY changes nothing), `h2-goaway-then-notify` (tlsweb `proofs/Close.antt`) says that close_notify after a GOAWAY comes once everything was sent, ending with that GOAWAY. T-038 stays Tested: it is about timing on a socket.

Points where the RFCs ask for more than the plan says:

- **T-019, T-020 and D4.** §4.3.1 lets a decoder (the client) reject a field block that follows its acknowledged reduction of SETTINGS_HEADER_TABLE_SIZE unless the block starts with a Dynamic Table Size Update, even when the encoder's table is empty. D4's encoder (static indexes and Huffman, no dynamic table) must still emit that update in the first block after we acknowledge a lower value (smallest value if it changed several times, K-008). Done in H5 part 2 (`block-starts`, `lower_to`).
- **T-163 and D5.** §8.2.1 says a server SHOULD answer a request with invalid fields with 400; D5 resets the stream with PROTOCOL_ERROR only. §8.1.1 allows both (a response may come before the reset), so D5 is a choice against a SHOULD; the row is Excluded on D5.
- **T-160 and `fields-clean`.** §8.2.1 also forbids leading or trailing SP and HTAB in field values and a colon in names; the plan's statement of `fields-clean` named only lowercase tokens and CR, LF, NUL. Done in H5 part 2: `value_ok` refuses both ends, `name-byte-range` the colon.
- **T-124.** A server shutting down gracefully SHOULD first send GOAWAY with 2^31-1 and NO_ERROR, then the real last stream id; the plan sends one GOAWAY at the idle deadline. Decided in H6: one GOAWAY (Excluded, reason in the row and in `HTTP2-PLAN.md`).

## External suites

- **HTTP Garden** (differential parsing suite named in the plan): run 2026-12-20 against `garden/`, an echo build of the proved reader and parser, next to nginx, gunicorn, Go net/http and hyper: Garden's 76 known-bug payloads and 3000 mutants (`conformance/garden.md`). No request was read differently from a reference that also accepted it; every refusal they did not share is a strict choice of the plan or an RFC MUST. One bug, fixed on branch http/head-end: a head that never reached CRLFCRLF (bare LF line ends, a stray CR) got no 400, only a close after the receive timeout; the reader now stops at the first byte no valid head can hold and answers 400 (M-009); since branch http/line-early it also stops at the end of the first line no valid head can hold.
- **h2spec** 2.6.0 over TLS, run 2026-12-20 on branch h2/live against a local tlsweb: 146 cases, all pass, none excluded (`conformance/h2spec.md`).

## Keeping the matrix current

- A change that affects a row updates its status and evidence in the same branch.
- Phase 3 touches every row whose evidence is "fixed replies": they stay Proved once the serializer's theorem implies the same property.
- Row ids follow the order of the sentences in each RFC (M for 9112, S for 9110, C for 9111, T for 9113, K for 7541, A for 7301) and do not change.
- An HTTP/2 phase that closes a row sets its status and evidence and keeps the Phase column as the phase that did it.
