# HTTP/2 plan · draft of 20 December 2026

Phase 7 of `HTTP-PLAN.md`: HTTP/2 (RFC 9113) with HPACK (RFC 7541), held to the same standard as HTTP/1.1. Every requirement is traced to a proof, a test or an explicit exclusion, and the HTTP/2 code is proved the way the http and tls crates are: a readable spec, code whose contract equals it, theorems about the spec. This is a draft to review together. Decisions taken on 2026-12-20 are at the end.

## What HTTP/2 changes, in short

HTTP/1.1 sends one request as text and waits for its answer. HTTP/2 sends the same requests and answers as binary *frames* (a 9-byte header, then a payload) on numbered *streams*, many at once on one connection. Field names and values are compressed with HPACK, which keeps a table of recent fields on each side. Each side tells the other how much data it may send (*flow control windows*) and sets limits with SETTINGS. Errors close one stream (RST_STREAM) or the whole connection (GOAWAY).

What does not change: what a request means. Methods, Host (now `:authority`), conditional requests, ranges, Date, validators and status codes are RFC 9110, which the http crate already implements and proves. HTTP/2 is a new way to carry them.

## Scope

1. **Frames and the connection** (RFC 9113 §3 to §7): the connection preface, the ten frame types, stream states, flow control, SETTINGS, PING, GOAWAY, RST_STREAM, error codes.
2. **HPACK** (RFC 7541): integer and string coding, Huffman coding, the static table, the dynamic table and its size limit. Clients compress with Huffman and the dynamic table from their first request, so the decoder needs all of it. Our encoder uses static indexes and Huffman only (D4).
3. **HTTP semantics over HTTP/2** (RFC 9113 §8): pseudo-header fields, the field rules of §8.2 (lowercase names, no connection-specific fields), malformed requests, mapping to the http crate's existing reply decision.
4. **h2 over TLS with ALPN** (§3.2, RFC 7301): the client lists `h2` and `http/1.1` in its ClientHello and the server picks one in EncryptedExtensions. This is the only way browsers speak HTTP/2. After the handshake the client sends the 24-byte preface `PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n`, then frames. Decided (D1): HTTP/2 goes straight into tlsweb; no plaintext h2c, even as a test door.
5. **The reply decision on a version-neutral request** (decided, D2): the http crate's semantics move from HTTP/1.1 bytes to a request record that both the HTTP/1.1 parser and HTTP/2 produce.

### What ALPN takes in our TLS server

Today `ch_parse` skips every extension except supported_versions and key_share, and `encrypted_extensions` is a constant (empty). ALPN needs:
- A spec and a proved parser for the ALPN extension (type 16) of the ClientHello: a well-formed ProtocolNameList, and our choice: `h2` if offered, else `http/1.1` if offered, else the `no_application_protocol` alert (RFC 7301 §3.2). No ALPN extension at all: HTTP/1.1, as today.
- `encrypted_extensions` becomes a function of the choice: empty when the client sent no ALPN (so every RFC 8448 trace theorem keeps its value), else one ALPN extension with one name.
- The transcript changes with it: `sv_pre`, `sv_flight`, `rs_pre` and the resumed flight take the new EncryptedExtensions; their contracts and proofs follow. Tickets need nothing (ALPN matters for tickets only with 0-RTT, which we do not do).
- `hello_of` in tlsweb's spec gives the chosen protocol, kept in the slot, and the slot's request part branches on it: the HTTP/1.1 moves as now, or the HTTP/2 moves.
- RFC 9113 §9.2 asks for TLS 1.2 or later (we only do 1.3), SNI support (we accept server_name and ignore it; we have one certificate) and no post-handshake CertificateRequest (we never send one). §9.2.2's cipher suite rules are for TLS 1.2 only.

Estimate: a small piece of the TLS track, mostly re-running existing handshake proofs with a new EncryptedExtensions.

### Excluded, and why

| Feature | Why |
|---|---|
| Server push (PUSH_PROMISE, §8.4) | Browsers removed it (Chrome 2022); it adds server-initiated streams and the reserved states to the state machine. We never send PUSH_PROMISE; a client's PUSH_PROMISE is a connection error, as §8.4 says. |
| `Upgrade: h2c` from HTTP/1.1 | RFC 9113 §3.1 deprecates it. HTTP/1.1 already ignores Upgrade (matrix row Excluded). |
| Priorities | RFC 9113 §5.3 deprecates the RFC 7540 priority tree. PRIORITY frames are parsed (size checked) and ignored. RFC 9218 extensible priorities are optional: not done. |
| CONNECT and extended CONNECT (§8.5, RFC 8441, WebSockets) | No proxy, no tunnels; CONNECT gets 405 as in HTTP/1.1. |
| Response trailers, request trailers used for anything | We send none; request trailers are decoded (HPACK state must stay in step) and ignored. |
| ALTSVC, ORIGIN frames (RFC 7838, 8336) | Optional extension frames; unknown frame types are ignored as §4.1 asks. |
| h2c with prior knowledge (§3.3) | Decided (D1): browsers never use it, and the engine is tested over TLS. Adding it later is a small plaintext binary over the same crate. |
| HTTP/3 | Unchanged: still Excluded in `HTTP-PLAN.md`. |

## How the HTTP/1.1 work is reused

Today the http crate's decision is `reply_on tls cur rl fs b`: the request line bytes `rl`, the fields `fs` (name, value), the body `b`, giving a reply number `k`; `sent k close hd` gives that reply as a `Resp` (status code, reason, fields, content), and `out` adds Date and renders it as HTTP/1.1 bytes. Everything proved about replies (preconditions, ranges, If-Range, 421, `out-gram`, `resp-wf`) is a property of `reply_on` and `Resp`.

**Decided (D2): refactor onto a version-neutral request.** A record `Req`: method, path (with query), authority (or none), regular fields, body. The decision becomes `reply_req tls cur r`.
- HTTP/1.1: `req_of_h1 rl fs b` builds it after the parts that only HTTP/1.1 has are decided: request-line syntax, version (505), the HTTP/1.1 Host rule, framing (Content-Length, chunked, 413), Expect, keep-alive. The authority is the absolute-form target's, else Host's. `reply_on` stays as a wrapper and a theorem shows `reply_on tls cur rl fs b ≡ reply_req tls cur (req_of_h1 rl fs b)`, so the bytes HTTP/1.1 clients get do not change (checked again by every socket test, as in Phase 3).
- HTTP/2: `req_of_h2` builds it from a stream whose pseudo-headers and fields passed §8.3 and §8.2: `:method`, `:path`, `:authority` (else `host`; a request with both that differ is malformed, the strict side), the regular fields, the DATA payloads (16384-byte limit and 413, as HTTP/1.1).
- What moves: preconditions, ranges, If-Range, routing, 404/405/501, 421 (now on `Req`'s authority, which also covers §9.1.1 connection reuse: a request for another name on the same connection gets 421) and their theorems are restated on `Req`. This reopens the Phase 5 proofs once; the statements stay the same, only their argument changes. It also prepares HTTP/3, which would only need a `req_of_h3`.
- The reply: the same `Resp`, rendered for HTTP/2 by a new `h2_render`: one HEADERS frame (`:status`, then the fields lowercased, without `Connection`; no reason phrase) and DATA frames for the content, with its own grammar theorem (the HTTP/2 twin of `render-ok`).

Not carried over: the `Connection` header and the keep decision (the connection lives until GOAWAY or the idle deadline), and `Expect: 100-continue`, which is ignored over HTTP/2 (the client sends its body after a short wait).

## Proof strategy

Same three kinds of evidence as `HTTP-PLAN.md`: a spec transcribed from the RFC (one definition per rule, the RFC text quoted above it), code proved equal to it, and theorems about the spec. New crate `h2/` for frames, HPACK and the connection engine, written as pure functions (bytes and state in, bytes and state out) so they can be proved without system calls; tlsweb calls them.

### Frames (§4, §6)

- Spec: the 9-byte header (24-bit length, type, flags, reserved bit, 31-bit stream id), each frame type's payload layout with padding (DATA, HEADERS), and the size rules (SETTINGS a multiple of 6, PING 8, WINDOW_UPDATE and RST_STREAM 4, PRIORITY 5, payload at most SETTINGS_MAX_FRAME_SIZE).
- Code: `frame_parse` and `frame_render`, equal to the spec.
- Theorems: round trip (`parse (render f) ≡ Some f` for every well-formed frame), unambiguity (a byte string splits into frames one way only), and every size violation maps to the error §4.2 and §6 name (FRAME_SIZE_ERROR, or PROTOCOL_ERROR for a wrong stream id).

### HPACK (RFC 7541)

- **Integers** (§5.1, N-bit prefix) and **strings** (§5.2): spec and round trip; a bound on the integer value so a client cannot make us read forever (reject past 2^32).
- **Huffman** (§5.2, Appendix B), decoding and encoding: the spec is the 257-entry code table itself and decoding as "the string is a sequence of codes, then at most 7 bits of padding that are the start of EOS, and no EOS inside". Theorems: the code is prefix-free (by computation over the table), so decoding is unique; `decode (encode s) ≡ Some s`. The code can use a faster table-driven decoder (4 or 8 bits at a time), proved equal to the spec by computation over its states, as the AES S-box circuit was proved over all 256 inputs.
- **Static table** (Appendix A, 61 entries): a constant, checked against the RFC text.
- **Dynamic table** (§2.3, §4): spec as a list with insertion at the front, eviction from the back, entry size = name + value + 32, size updates. Theorems: the table's size never exceeds its maximum (`hpack-bounded`), and the maximum never exceeds the SETTINGS_HEADER_TABLE_SIZE we advertised; a size update above it is a COMPRESSION_ERROR.
- **Header block decoding** (§6): the four representations (indexed, literal with incremental indexing, without indexing, never indexed) and size updates at the start only. Code equal to the spec; any failure is COMPRESSION_ERROR on the connection (§4.3 of 9113).
- Test vectors as theorems: RFC 7541 Appendix C (C.1 integers, C.2 to C.6 request and response sequences, with and without Huffman), evaluated like the RFC 8448 traces.
- Encoder for our replies: static-table indexes and Huffman, no dynamic table (D4), proved by round trip against the decoder spec: decoding what we encode gives back our fields.

### Streams, flow control, SETTINGS (§5, §6)

- **Stream state machine** (§5.1) for a server that never pushes: idle, open, half-closed (remote), closed. The spec is a function `(state, frame) → (state, action)` with each transition taken from §5.1's figure and text, the error for every frame that is not allowed in a state (STREAM_CLOSED or PROTOCOL_ERROR, connection or stream error as the RFC says), client stream ids odd and increasing (§5.1.1), and the limit SETTINGS_MAX_CONCURRENT_STREAMS (REFUSED_STREAM or PROTOCOL_ERROR past it, §5.1.2).
- **Header blocks**: HEADERS then CONTINUATION frames on the same stream with nothing in between (§4.3, §6.10), else PROTOCOL_ERROR; the block is decoded only when complete, and its total size is bounded (see limits).
- **Flow control** (§5.2, §6.9): one window for the connection and one per stream, in both directions. Windows are signed: §6.9.2 lets a SETTINGS_INITIAL_WINDOW_SIZE change make a stream window negative, so the spec uses integers, not naturals. WINDOW_UPDATE of 0 is an error; a window above 2^31 - 1 is FLOW_CONTROL_ERROR.
- **SETTINGS** (§6.5): our SETTINGS first, the client's SETTINGS acknowledged, values checked (ENABLE_PUSH 0 or 1, INITIAL_WINDOW_SIZE at most 2^31 - 1, MAX_FRAME_SIZE between 2^14 and 2^24 - 1), unknown ids ignored. Our own SETTINGS take effect for the client's frames only once acknowledged; until then the decoder accepts the defaults (HPACK table 4096).
- **PING** (§6.7) answered with ACK and the same 8 bytes; **GOAWAY** (§6.8) with the last stream id we processed; **RST_STREAM** (§6.4).
- **Error mapping** (§5.4, §7): a table-driven spec from each detected problem to "connection error with code c" (GOAWAY c, then close) or "stream error with code c" (RST_STREAM c). Every rejection in the code goes through it, so a negative control that changes an error code is refused.

### Theorems worth stating

| Theorem | Statement |
|---|---|
| `one-reply` | Every client stream that is accepted gets exactly one outcome: one response (HEADERS, then DATA, the last frame with END_STREAM), or one RST_STREAM. Never both, never two. |
| `reply-is-http` | The response on stream s is `h2_render` of `sent (reply_req ...)` for the request assembled from stream s's frames, dated by the clock reading taken for it. This is the HTTP/2 form of `in-order`: replies now match by stream id instead of by order. |
| `window-respected` | We never send DATA beyond the client's window (connection and stream), whatever the client's SETTINGS and WINDOW_UPDATEs did, negative windows included. |
| `window-replenished` | The DATA we accept, read or ignored, is given back with WINDOW_UPDATE, so a client is never stuck on a window we forgot. |
| `bounded-state` | A connection's state stays below a fixed size: at most MAX_CONCURRENT_STREAMS streams, a dynamic table of at most 4096 bytes, a header block of at most the advertised list size, request bodies of at most 16384 bytes each, a bounded output queue. No input sequence grows it beyond that. |
| `no-idle-frames` | We send frames only on streams the client opened, and only DATA and HEADERS a stream's state allows. |
| `goaway-last` | After our GOAWAY no new stream is processed, and its last stream id is the highest one we processed. |
| `hpack-bounded`, `hpack-unique` | The dynamic table stays under its maximum; a header block decodes one way only. |
| `fields-clean` (HTTP/2) | Accepted field names are lowercase tokens, values hold no CR, LF or NUL (§8.2.1), and no connection-specific field (§8.2.2) reaches the reply decision. |
| `frame-roundtrip`, `huffman-roundtrip` | Rendering then parsing gives back the same frame, string or integer. |

Like the HTTP/1.1 work, these are safety properties of the trace. Liveness (a stream gets its answer soon, fairness between streams and between connections) stays outside the proofs and is tested.

## Limits and floods

HTTP/2 has known denial-of-service patterns: rapid reset (CVE-2023-44487: open and cancel streams in a loop), CONTINUATION floods (2024: a header block that never ends), and floods of PING, SETTINGS, empty DATA or zero-length HEADERS. Proposed defaults (D3), every one a spec constant with a negative control:
- SETTINGS_MAX_CONCURRENT_STREAMS 100, SETTINGS_MAX_HEADER_LIST_SIZE 8192 (the HTTP/1.1 head limit), SETTINGS_MAX_FRAME_SIZE 16384 (the default), SETTINGS_INITIAL_WINDOW_SIZE 65535 (the default), HPACK table 4096 (the default).
- A header block over the list size: connection error (we cannot skip it without decoding, since HPACK state must stay in step).
- Per connection, counters of streams reset by the client, PINGs, SETTINGS and empty frames; past a limit, GOAWAY ENHANCE_YOUR_CALM. The counters and limits are in the spec, so `bounded-state` covers the work per byte too.
- The 10 s idle deadline and the 256 slots of tlsweb are unchanged; an HTTP/2 connection is one slot. At the deadline the server sends GOAWAY (NO_ERROR) and close_notify before closing.

## Where it runs

- `h2/` crate: frames, HPACK, connection engine, request assembly and `h2_render`. Pure, `#[total]`, no system calls.
- tlsweb: ALPN chooses HTTP/1.1 or HTTP/2 per connection; the HTTP/2 slot runs the `h2/` engine inside TLS records (frames are packed into records of at most 2^14 bytes, and records split into frames; the record layer does not care where frames end). Its trace spec gains the HTTP/2 moves; the HTTP/1.1 moves and their theorems stay as they are.
- The plain `web` server stays HTTP/1.1 only.

Without a plaintext door, failures show up inside TLS. Mitigations: the engine is pure and proved before it meets a socket; `nghttp -v` and h2spec `-v` print every frame on the client side; a local tlsweb with a self-signed certificate (as in Phase 2b) runs the suites before anything is deployed.

## Phases

| Phase | Content | Done when |
|---|---|---|
| H0 | Matrix rows for RFC 9113, 7541 and the server side of 7301 written and classified (planned status per row) | Every row has a planned status and a phase |
| H1 | ALPN in the TLS server: parse the extension, choose, EncryptedExtensions and transcript; tlsweb keeps the choice. Offers only `http/1.1` until H6, so it can be deployed at once | RFC 8448 theorems unchanged, ALPN parser and choice proved, `curl -v` shows ALPN `http/1.1`, a client offering only `h2` gets `no_application_protocol` |
| H2 | Semantics on `Req` (D2): `req_of_h1`, `reply_req`, Phase 5 theorems restated, `reply_on` as a wrapper | Equivalence theorem proved, both servers send the same bytes as before (`./check.sh`, `tests/tlsweb_*.py`), controls moved to the new code |
| H3 | Frames: header, ten frame types, padding, size rules, unknown types ignored | Parser and renderer proved equal to the spec, round trip and unambiguity theorems, error mapping for every size rule |
| H4 | HPACK: integers, strings, Huffman (spec table, fast decoder, encoder), static and dynamic tables, header block decoder, our encoder | Decoder proved equal to the spec, Appendix C vectors as theorems, `hpack-bounded`, `huffman-roundtrip`, encoder round trip, hpack-test-case corpus decoded in a test |
| H5 | Connection engine: preface, SETTINGS and ACK, stream state machine, flow control, PING, GOAWAY, RST_STREAM, limits and flood counters; pseudo-headers and §8.2 rules, `req_of_h2`, `h2_render` | `one-reply`, `window-respected`, `window-replenished`, `bounded-state`, `no-idle-frames`, `goaway-last`, `reply-is-http` proved on the pure engine Part 1 done (engine without HPACK, see H5 part 1 status); part 2 done except the HPACK calls, stubbed until H4 merges (see H5 part 2 status) |
| H6 | HTTP/2 in tlsweb: the HTTP/2 slot, its trace moves, `h2` offered in ALPN | tlsweb trace spec with HTTP/2 moves proved; h2spec `-t` green (except cases for excluded features, each listed); `curl --http2` gets the page, 304, 206, 416 and 421; Chrome and Firefox load it over h2 (DevTools protocol column); h2load runs clean; deployed |
| H7 | Matrix complete, performance pass | No row left unclassified; h2load numbers against our HTTP/1.1 and nginx's HTTP/2 recorded. Done 2026-12-21 (see H7 status); open items O-1 to O-3; proposal P-1 done 2026-12-21 |

H1, H2 and H3 touch different crates (`tls/`, `http/`, the new `h2/`) and can run in parallel worktrees; H4 can start with H3. Each phase ends like the others: trials pass, full verdicts build, new negative controls refused, `./check.sh` and the new suites pass, one log line in `HTTP-PLAN.md`.

### H1 status (2026-12-20, branch tls/alpn)

ALPN is in the TLS server; it offers only `http/1.1` until H6.
- **Spec** (`tls/specs/Lib.antt`, "ALPN (RFC 7301), server side"): `alpn_walk` reads a ProtocolNameList (each name a length byte and at least one byte, the names filling the list exactly), `alpn_in` checks that the list fills the extension and is at least 2 bytes, `alpn_of` gives the choice for a ClientHello: 0 no ALPN extension, 1 `http/1.1` offered, 2 nothing we speak, 3 malformed. `encrypted_extensions ch` is the old empty one unless the choice is 1, then one ALPN extension holding `http/1.1` (`ee_h11`). It takes the ClientHello, so `sv_pre`, `sv_out`, `rs_pre` and `res_out` keep their arguments and the transcript follows by itself, in the full and in the resumed handshake.
- **The decision**: `hello_at` answers only when the choice is 0 or 1, so 2 and 3 get no ServerHello. `alpn_refused` (a well-formed ClientHello with choice 2) is the one case that gets an alert: `alpn_alert`, the plaintext record `21 3 3 0 2 2 120` (no keys exist yet). A malformed ALPN extension closes without an alert, like every other malformed ClientHello.
- **Code equals spec**: `alpn_walk`, `alpn_of`, `alpn_rec`, `alpn_refused`, `alpn_alert`, `encrypted_extensions`, and `hello_reply` with the new gate, all proved; `flight` and `res_flight` now bound EncryptedExtensions by 21 bytes instead of 6.
- **Theorems** (`tls/proofs/Lib.antt`): `ee-8448` (the RFC 8448 ClientHello has no ALPN, so its EncryptedExtensions is exactly the one of the trace; every RFC 8448 theorem keeps its statement), `alpn-none` and `alpn-zero` (no extension if and only if choice 0, and then the old EncryptedExtensions), `ee-h11-form` and `ee-h11-name` (what we send is one extension with one name that our own parser reads as `http/1.1`), and worked cases: h2 then http/1.1 gives 1, h2 alone 2, `http/1.10` 2, an empty name, a name past the list, a list shorter than its extension and an empty list 3.
- **tlsweb**: a new move `refused` in the trace spec (from the hello state, write `alpn_alert`, then the connection ends, `writing bye`), `refuse` writes it, `hello_step` calls it when `hello_reply` refused and `alpn_refused` holds; `in-order` covers the new move. The choice is kept in the connection (`Conn.alpn`, set by `hello_step` with `alpn ≡ alpn_rec rec` proved). H6 moves it into the trace spec's request stage when the HTTP/2 moves come.
- **Resumption**: tickets do not record ALPN; each ClientHello, resumed or not, chooses again and the resumed flight's EncryptedExtensions and transcript use the same `encrypted_extensions ch`. That is what RFC 8446 4.6.1 asks without 0-RTT (it binds ALPN to the ticket only for early data, which we refuse).
- Not done here: the RFC 7301 matrix rows (H0's).

### H5 part 1 status (2026-12-20, branch h2/engine)

The connection engine, without HPACK: a pure function `recv st m` (state and received bytes in; bytes used, bytes to send, an event and the next state out). Files: `h2/specs/Engine.antt` (spec), `h2/src/engine.rt` (code, each function proved equal to its spec), `h2/proofs/Engine.antt` (theorems), `h2/proofs/EngineCases.antt` (h2spec-style cases, evaluated), `h2/proofs/EngineCode.antt` (two code goals answered by hand).
- **Preface and SETTINGS** (§3.4, §6.5): the 24-byte client preface, then our SETTINGS; a wrong preface gets our SETTINGS and GOAWAY PROTOCOL_ERROR. The client's first frame must be SETTINGS. Each client SETTINGS is acknowledged; values were checked in the frame layer (H3). SETTINGS_INITIAL_WINDOW_SIZE moves every stream's send window (§6.9.2), refused past 2^31-1.
- **Streams** (§5.1, no push): open, half-closed (remote), half-closed (local); closed streams are dropped. Client ids odd and above every id seen (§5.1.1); a lower unused id counts as closed. Past MAX_CONCURRENT_STREAMS (100) a new stream gets RST_STREAM REFUSED_STREAM, after its field block is read (§5.1.2). Idle: anything but HEADERS and PRIORITY is PROTOCOL_ERROR. Half-closed (remote) or closed: DATA is a stream error STREAM_CLOSED; HEADERS a connection error STREAM_CLOSED (decoding a block we refuse would be needed to keep HPACK in step, so the connection ends instead). RST_STREAM and WINDOW_UPDATE on closed streams are ignored.
- **Field blocks** (§4.3, §6.10): HEADERS then CONTINUATIONs on the same stream with nothing in between, else PROTOCOL_ERROR; a CONTINUATION with no block is PROTOCOL_ERROR; a block over 8192 bytes (the list size we advertise) is ENHANCE_YOUR_CALM. The block's bytes are opaque here: when END_HEADERS completes it, the event names the stream (kind 1 request, 2 trailers, 3 refused stream to decode and drop) and the state's last field holds the bytes. **HPACK hook:** the comment `HPACK HOOK (part 2)` in `block` (spec and code) is where the decoder plugs in.
- **Flow control** (§5.2, §6.9): send windows, connection and per stream, held as `w + 2^31` so a negative window stays a natural; WINDOW_UPDATE past 2^31-1 is FLOW_CONTROL_ERROR (connection or stream). `grant` gives how much DATA may go on a stream now, `finish` records our END_STREAM. Receiving: every DATA frame's bytes are given back at once (connection always, the stream unless it ended), so our receive windows stay at 65535 and a 16384-byte frame always fits.
- **PING, GOAWAY, RST_STREAM**: PING answered with ACK and the same payload; a client GOAWAY is an event; a client RST_STREAM closes the stream (event). Our GOAWAY carries the highest stream id seen; after it `recv` reads nothing. `shutdown` is the graceful GOAWAY NO_ERROR for the idle deadline.
- **Error table**: every problem the engine detects is a number (`P_*`) and `err_of` maps it to a stream or connection error with its code; the code is proved equal to the table, so a negative control that changes a code is refused.
- **Flood counters** (D3): per connection, client RST_STREAM, PING, SETTINGS and empty frames (DATA, HEADERS or CONTINUATION with nothing in them that end nothing); the 1001st of a kind is GOAWAY ENHANCE_YOUR_CALM.

**Theorems** (`h2/proofs/Engine.antt`): `window-respected` (and `window-debited`): what `grant` allows fits both send windows, a frame and the request, and both windows lose exactly that; `window-replenished` (and `-stream`, `data-dispatched`): every DATA frame that does not end the connection is given back with WINDOW_UPDATE; `bounded-state`: from a bounded state (`start-bounded`) every step keeps at most 100 streams, a block of at most 8192 bytes, counters at their limits, windows at most 2^31-1, and all stream ids at or below the highest seen; `no-idle-frames`: every frame sent is on stream 0 or a stream the client used, and none is DATA, HEADERS or PUSH_PROMISE; `goaway-last` and `closed-final`: a step that closes sends GOAWAY last with the highest id seen, and a closed connection reads nothing more; stream-state facts (`idle-*`, `even-headers`, `closed-data`, `data-ends-stream`). Cases (`EngineCases.antt`, 30, evaluated): both prefaces, wrong preface, first frame not SETTINGS, PING, a request block, even id, idle DATA / RST_STREAM / WINDOW_UPDATE, block interrupted / on another stream / continued, stray CONTINUATION, half-closed DATA and HEADERS, a request body with both WINDOW_UPDATEs, padded DATA's place, END_STREAM, DATA after a client reset, lower stream id, window overflow (connection and stream), INITIAL_WINDOW_SIZE change, and the four flood limits.

**Choices.** SETTINGS_INITIAL_WINDOW_SIZE takes the last value of a frame and moves the windows once (an overflow that only an intermediate value would cause is not refused). HEADERS on a closed stream is a connection error STREAM_CLOSED, also for a lower id never used, which h2spec 5.1.1 (2) expects as PROTOCOL_ERROR (open item below). A PRIORITY or WINDOW_UPDATE stream error on an idle stream becomes a connection error, so we never send RST_STREAM on an idle stream.

**Open for part 2** (after HPACK merges): the decoder at the hook (blocks of all three kinds, COMPRESSION_ERROR as a connection error), pseudo-headers and the §8.2 field rules (D5), `req_of_h2`, `h2_render` and its grammar theorem, `one-reply` and `reply-is-http`, request bodies bounded at 16384 bytes (413), and `no-idle-frames` extended to HEADERS and DATA. Also: remember recently closed ids so a lower never-used id gets PROTOCOL_ERROR (h2spec 5.1.1), and SETTINGS_TIMEOUT if our SETTINGS is never acknowledged (we record the ACK, nothing waits on it yet).
### H4 status (2026-12-20, branch h2/hpack)

HPACK is in `h2/` as its own module: code `h2/src/hpack.rt`, spec `h2/specs/Hpack.antt`, proofs `h2/proofs/Hpack*.antt` and `h2/proofs/Invariants/Hpack.antt`.
- **Spec**: integers (§5.1, `hint`: values of 2^32 or more and more than 5 continuation octets refused), Huffman as the Appendix B table itself (`HUFF`; `hrun` reads bit by bit, `hfin` checks the padding: at most 7 ones, no EOS), string literals (`hstr`), the static table (`STATIC`, Appendix A), the dynamic table (`fit`, `tadd`: newest first, evict from the end, entry size name + value + 32), the four representations (`hrep`; a size update only before the first field, above 4096 an error) and the block decoder `hdecode m t x` (fields, new table, new maximum, or None: a COMPRESSION_ERROR). Our encoder `hencode` (D4): a static index when name and value match, else a static name index and a Huffman value, else two Huffman literals; never indexed.
- **Code equals spec**: `hint`, `hstr`, `hdec`, `decode` (with the `table` clause: size and maximum stay in bounds), `henc`, `encode`. The decoded header list is `Vec<(Vec<u8>, Vec<u8>)>` (name, value), `List (List ℕ × List ℕ)` in the spec. API: `hpack::new_table()`, `hpack::decode(&mut Table, &[u8])` (requires the block below 2^32 bytes and the table invariant that `new_table` and `decode` keep), `hpack::encode(&[(Vec<u8>, Vec<u8>)]) -> Vec<u8>`.
- **Fast decoder**: a binary tree table (`HTREE`, 256 internal nodes, one bit per step), proved equal to the bit-by-bit spec by computation over its states (`tree-check`, `tpad-check`). Not the 4- or 8-bit table the plan mentions: a performance item if h2load shows header decoding matters.
- **Theorems**: `huffman-prefix-free` (by computation over the table), `huffman-roundtrip` (`hdec (henc s) ≡ Some s` for every octet string), `hpack-bounded` (after any block decoded from a table within its maximum, the table is within the new maximum and the maximum within 4096), `hpack-encode-roundtrip` (`hdecode (hencode fs) t x ≡ Some (fs, t, x)` for any table: decoding our block gives our fields and leaves the table alone; fields of octets whose Huffman form is below 2^28 bytes), integer and string round trips (`hint-ienc`, `hstr-lit`), and all of Appendix C as 44 theorems (C.1 integers both ways, C.4 Huffman strings both ways, the 16 blocks of C.2 to C.6 with their tables).
- **Tests**: `./hpackcorpus.sh` decodes every story of http2jp/hpack-test-case (MIT, cloned into `out/`, not in git) with the proved decoder (`h2corpus/`, never deployed): 43,875 header blocks, all equal to the expected fields; the 31 stories whose encoder used a 16,384-octet table are skipped, since refusing them is right for a decoder that advertises 4096. 21 negative controls (`hpack: ` lines in `controls.txt`, `logs/hpack-controls.log`) all refused.
- Not done here: `hpack-unique` (the decoder is a function, so it holds by construction; no separate statement), and the K- matrix rows (H0's).

### H5 part 2 status (2026-12-20, branch h2/engine2)

Requests and replies on top of the part 1 engine. The engine's state already has 11 fields, so part 2 is an outer layer with its own state (`C`: the engine, requests being read, replies waiting for window, the encoder's table size and whether a size update is due, recent new stream ids, when our SETTINGS went, the highest stream that had a request). Files: `h2/specs/Serve.antt` (spec), `h2/src/serve.rt` (code, each function proved equal to its spec), `h2/proofs/ServeTheorems.antt` (theorems), `h2/proofs/ServeCases.antt` (37 cases, evaluated), `h2/proofs/ServeCode.antt` (one code goal by hand), `h2/proofs/Serve.antt` (lemmas and the `serve-default_tactic` ruleset), `h2/proofs/Invariants/Serve.antt` (loop invariants). Entry points: `step c now m` (bytes in, bytes to send out), `pump` (send what the windows now allow), `expire c now` (SETTINGS timeout), `start`.
- **HPACK hook.** Decoded fields are name/value byte pairs, `Fld = List ℕ × List ℕ` (code `(Vec<u8>, Vec<u8>)`), H4's `Field`. Plugged in on branch h2/plug (see HPACK plug status below).
- **Field rules** (§8.2, §8.3, D5): pseudo-header fields first and once each, only `:method`, `:scheme`, `:path`, `:authority`; names lowercase tokens (so no colon after the first byte); values VCHAR, SP, HTAB, obs-text, no SP or HTAB at either end; no Connection, Keep-Alive, Proxy-Connection, Transfer-Encoding, Upgrade; TE only "trailers"; Content-Length must be digits and equal the DATA received. A request breaking any of them gets RST_STREAM PROTOCOL_ERROR, the trailers too (no pseudo-header fields, must end the stream).
- **`req_of_h2`** (`req_h2`, `build`): the version-neutral `Req` with `:method`, the target from `:path` (CONNECT: `:authority`), the authority from `:authority` or else Host; a Host differing from `:authority` is malformed. The reply is `reply_req` as for HTTP/1.1 with the same date, after two HTTP/2 checks: several Host fields or a bad authority give 400, a body over 16384 bytes 413. A decoded list over 8192 bytes gets 431.
- **`h2_render`** (`answer`): one HEADERS frame (`:status` first, then the HTTP/1.1 reply's fields with lowercase names and no Connection), END_STREAM when there is no content; the content follows as DATA frames as the windows allow (`flush`, through the engine's `grant`), the last with END_STREAM. A block over 16384 bytes would get RST_STREAM INTERNAL_ERROR; our replies are far below, so no CONTINUATION is ever sent.
- **Table size** (§4.3.1, RFC 7541 §4.2): when a client SETTINGS lowers SETTINGS_HEADER_TABLE_SIZE, our encoder size drops to it (never rises) and the next block starts with a size update to the smallest value; it is sent once.
- **Open items of part 1, done**: HEADERS on a lower odd id that no HEADERS opened and that is not among the last 128 new ids is GOAWAY PROTOCOL_ERROR (h2spec 5.1.1); a recently used id stays STREAM_CLOSED. Our SETTINGS not acknowledged 5 seconds after it went is GOAWAY SETTINGS_TIMEOUT (`expire`, called by the caller at its deadlines).

**Theorems** (`ServeTheorems.antt`): `fields-clean` (the regular fields of an accepted request all pass `regulars`), with `name-byte-range`, `value-byte-safe`, `regular-clean`; `reply-is-http` (the reply on a stream is `answer` of the Resp that `reply_req` gives for the `Req` of `req_h2`, dated by the step's clock), `reply-big`, `same-resp` (that Resp renders as HTTP/1.1's `out`), `answer-head`; `one-reply` (every step keeps all request entries at or below the highest stream that ever had one, and that top never goes down, so a stream gets at most one entry and one reply or one RST_STREAM), with `answer-one`, `complete-takes`, `event-kept`, `start-kept`, `expire-kept`; `table-lower`, `table-never-grows`, `block-starts`, `answer-clears`; `stale-goaway`; `settings-timeout`, `settings-acked`. Cases (`ServeCases.antt`): GET, missing `:path`, two `:method`, decode failure, POST with body, pseudo-header in trailers, lower unused and used ids, table size update, zero window, SETTINGS timeout early / late / acknowledged, and 24 field lists through `h2_answer`.

**Not done**: Cookie fields are not joined (T-168, Open); the h2 crate now depends on `//http` (`reply_req`), and `h2dev.sh`/`h2verdict.sh` copy both crates. The binary does not speak HTTP/2 yet (H6).

### HPACK plug status (2026-12-20, branch h2/plug)

The serve layer now uses H4's real decoder and encoder in place of the part 2 stubs.
- **Decoder**: the connection's last field holds the decoder's table as `(entries, size, maximum)` (`Hp`), the fields of `hpack::Table`; it starts empty with maximum 4096. `dec_c` decodes the engine's block with it and stores the table after it, for request blocks, trailers and refused streams alike, so the table stays in step across blocks (`case-dynamic-table`). A failed decode ends the connection with GOAWAY COMPRESSION_ERROR and the table is not used again.
- **H4's precondition**: `hpack::decode` needs the block below 2^32 bytes and the table invariant (size right, within its maximum, maximum at most 4096). Instead of carrying that invariant through every function of the layer, `decode` checks it first (`hp_ok`, a size sum capped at 4097 over at most 128 entries; blocks are at most 8192 bytes); `hsz-tsize` and `hp_ok-table` prove the check gives the precondition. The check always passes on a real connection (`hpack-bounded`), and a failed check would count as a COMPRESSION_ERROR.
- **Encoder**: `henc` is `hpack::encode` (static indexes, Huffman literals, never indexed, D4). `encode` and its helpers (`ienc`, `same`, `sfind`, `nfind`, `hlit`, `field`) are now `#[total]`, with loop measures in `Invariants/Hpack.antt`. The size update after a lower SETTINGS_HEADER_TABLE_SIZE stays serve's own `size_update` (the same bytes as H4's `ienc 32 31`); `ienc` stays private.
- **Cases** (`ServeCases.antt`) now run through the real decoder and encoder: the existing blocks were already real static indexes (130 `:method GET`, 132 `:path /`, 135 `:scheme https`); new cases add a Huffman-coded `:path`, a dynamic table entry used by the next request, a table size update over 4096 (COMPRESSION_ERROR), our reply's first byte (`:status 200` is static index 8, 0x88) and our reply block decoding back to our fields.
- **Not done**: Cookie fields are still not joined (T-168). An empty cookie value would leave a SP at the end of the joined value and break `fields-clean`, so joining needs empty values dropped first; `reply_req` reads no Cookie, so nothing observable depends on it today.

### H6 status (2026-12-20, branch h2/live)

tlsweb speaks HTTP/2 when the client offers `h2` in ALPN; nothing is deployed yet.
- **ALPN** (`tls/`): `h2` is preferred when offered, `http/1.1` otherwise (`alpn_pick`; `alpn-h2-h11`, `alpn-h11-h2`, `alpn-h2` give 4); EncryptedExtensions names `h2` (`ee-h2-form`, `ee-h2-name`); `h2c` and other names stay refused with `no_application_protocol` (`alpn-h2c`). A resumed handshake chooses again, as before.
- **The HTTP/2 slot** (`tlsweb/src/main.rt`): `fin_step` gives tag 4 and a fresh serve state (`h2::serve::start`) when the handshake chose `h2`, tag 3 otherwise. On tag 4, `pend` holds the opened bytes the serve layer has not used and `head` what waits to go out. Each move (`h2_step`): once the serve layer has closed, send what waits and then close_notify; with 2^14 bytes waiting, send one record; when a whole frame (or the preface) is in, one serve step at one clock reading, then `serve::expire` at the same reading (the SETTINGS timeout); else open the next record; else send what waits; else wait for bytes. Records carry at most 2^14 bytes and frames may span records. Unused bytes over 32768, a record that does not open, or record numbers running out end the connection with close_notify (no GOAWAY: the peer is broken or the keys are spent).
- **Idle deadline** (`h2_end`, from `expire`): `serve::idle` (one GOAWAY NO_ERROR with the highest stream that had a request, once past the preface), what waits is sent, then close_notify and close. `idle-goaway` and `idle-quiet` (h2 crate) say what `idle` gives.
- **Two-step GOAWAY (T-124), decided: one GOAWAY.** We send a single GOAWAY NO_ERROR at the idle deadline, as nginx does, and do not send the 2^31-1 GOAWAY first. The two-step form protects requests in flight when a server stops on its own; ours stops a connection only when it has been idle 10 s, so no request is in flight and the last stream id is already final. The row is Excluded with this reason.
- **Trace spec** (`tlsweb/specs/Lib.antt`): stage `h2s c s cs ss g buf out` (keys, record numbers, serve state, unused bytes, bytes waiting) and `h2bye`; moves `keyed2` (as `keyed`, when ALPN chose `h2`; `keyed` now needs the other choice), `h2open`, `h2fed` (a serve step and the SETTINGS check at one `Ticked` reading), `h2sent` (`ap_out s ss (take 16384 out)`), `h2back`, `h2idle`, `h2notify`. **Theorem `h2-in-order`** (`proofs/Order.antt`): on a connection that took the HTTP/2 moves, what was sent plus what waits is exactly the serve layer's output (`h2run` from `cstart`) on the opened bytes in order, with the clock readings in order. The HTTP/1.1 moves and `in-order`, `stage-order` are unchanged except for one hypothesis saying the phase is not an HTTP/2 one.
- **Not proved**: `whole` (when to call the serve layer) is a guess with no contract; a step that uses no byte ends the connection, so a wrong guess cannot loop. That the idle deadline sends GOAWAY is tested, not proved: the trace spec allows close_notify from any HTTP/2 state.
- **Cost**: one clock reading per serve step (a `clock_gettime` per frame batch, not per frame).
- **Blocked writes wait for the socket (fixed 2026-12-21, branch tlsweb/drain; was a known limit).** A record the socket cannot take whole stays in its slot (`wb`, the rest of one record, at most 16640 bytes) and the slot waits for EPOLLOUT; it reads nothing until those bytes are out, so a slow reader makes us hold at most one record. Both HTTP/1.1 and HTTP/2 slots. `tests/tlsweb_h2cases.py` case 6 (h2) and the new case 6b (HTTP/1.1, pipelined) get all 1500 replies with 16 KB send buffers. Before, `io::write_all` gave up on EAGAIN and the connection ended. Details in HTTP-PLAN.md, "Blocked writes wait for the socket".
- **Byte-level cases** (`tests/tlsweb_h2cases.py`, from an outside review, run by `tests/tlsweb_h2.sh`): h2 and HTTP/1.1 (and no ALPN) on one server, both open at once; the preface one byte per record and read; preface, SETTINGS and a request in one record; a frame split across writes (bytes after a frame kept for the next); four streams open at once (200, 206, 404, 304, each on its own stream id); first server frame always SETTINGS; a slow reader (above); an HTTP/1.1 request on an h2 connection gets SETTINGS and GOAWAY PROTOCOL_ERROR, the h2 preface on an HTTP/1.1 connection gets an HTTP/1.1 505. The proofs keep the two apart the same way: `keyed` (HTTP/1.1 moves, `in-order`) needs ALPN other than `h2`, `keyed2` (HTTP/2 moves, `h2-in-order`) needs `h2`.
- **Checks**: h2spec 2.6.0 over TLS, 146 of 146, none excluded (`conformance/h2spec.md`); `tests/tlsweb_h2.sh`: `curl --http2` 200, 304, 206, 416, 421, the idle deadline (GOAWAY code 0, then close_notify), `nghttp -v`, h2load 2000 of 2000; the tlsweb hand tests; all trials, the five full builds, `./check.sh` (256 tests); 11 new controls refused. Matrix: T-002, T-003, T-126 Proved; T-038, T-044, T-045, T-120, T-211 Tested; T-124 Excluded.

### H7 status (2026-12-21, branch h2/h7)

**Matrix complete.** No row of `conformance/requirements.md` is Open. The last 79 HTTP/2 rows (H4 and H5's, plus T-214) now name what carries them: 72 Proved, 1 Tested, 1 Not applicable, 5 Excluded for now with an open item each (below). Most were already true of the engine and serve specs, whose code is proved equal to them; each row names the spec definition, theorem, `EngineCases`/`ServeCases` case and h2spec section. Added for it:
- Five theorems in `h2/proofs/Engine.antt` that pin a row's behaviour to the RFC sentence instead of a reading of the spec: `ping-answered` (T-113), `ping-ack-quiet` (T-116), `rst-quiet` (T-048: a received RST_STREAM sends nothing and is never a stream error), `settings-acked-now` (T-007, T-098), `window-closed-quiet` (T-129). Three controls guard the code they rely on (end of `controls.txt`).
- Case 8 of `tests/tlsweb_h2cases.py` (T-121): a request, then a client GOAWAY; the reply comes, then our GOAWAY NO_ERROR naming stream 1 at the idle deadline, then close_notify.
- T-168 (join Cookie fields) is Not applicable: nothing reads Cookie (`reply_req` does not) and requests go to no other context.
- The Counts table was recomputed from the rows; the old one was stale for RFC 9113 and 7541.

**Open items** (the Excluded rows; each lifts its rows when done):
- **O-1. Frames in flight after our RST_STREAM** (T-029, T-046, T-047, T-069). **Done 2026-12-21 (branch h2/reset-memory); the four rows are Proved.** Was: the engine forgot a stream once it was closed, so DATA the client sent before it saw our RST_STREAM got RST_STREAM STREAM_CLOSED again, and trailers in flight ended the connection with STREAM_CLOSED.
  - **State**: a 12th engine field (`St.11`, `Eng.11` in `engine.rt`) holds the ids of the streams we reset most recently, oldest first, at most `MAX_RECENT` = 128 (as serve's `MAX_SEEN`). `drop_strm` adds the id (`note_reset`: past 128 the oldest is forgotten); every RST_STREAM we send goes through it, the engine's stream errors in `settle` and the serve layer's resets (`malformed`, an oversized reply block). `bounded-state` now also says the list stays at most 128 long.
  - **DATA** on a closed stream in the list (`recent`) is no error: the connection WINDOW_UPDATE gives its bytes back (§6.9: it counts for flow control), nothing else is sent, no event; an empty one still counts toward the empty-frame flood limit (`late_st`). DATA on any other closed stream is still a stream error STREAM_CLOSED (`closed-data`, h2spec's client-reset cases).
  - **HEADERS** (trailers) on such a stream starts a block of internal kind 7: decoded with the connection's HPACK table and dropped, as for a refused stream (event kind 3, so the serve layer is unchanged), with no error; its CONTINUATIONs follow the usual rules. The serve layer's `stale` check (a lower id that never had a request) does not apply to a stream in the list.
  - **Theorems** (`h2/proofs/Engine.antt`, O-1 section): `reset-remembered` and `settle-remembers` (a stream we reset is in the list), `late-data-quiet` (DATA on it gives exactly `ret (late_st st fl p) (cwu p) none`) with `late-data-streams` (the stream table, the list and the highest id are unchanged), `late-headers-dropped` (no error, no frame, event kind 3 when the block is complete). `closed-data` and `window-replenished-stream` gained the hypothesis that the stream is not in the list. `recv-dispatched` splits `engine-recv-returns` (`EngineCode.antt`), which the larger spec had pushed past grind's step limit.
  - **Cases**: `case-late-data` (open stream, our RST_STREAM FLOW_CONTROL_ERROR, then DATA and trailers in flight: only `f_wu 0 2` more), `case-late-trailers` (event `(3, 1, 1, 0, 0)`); `tests/tlsweb_h2cases.py` case 9, over TLS, after an engine reset (9a) and after a serve reset (9b): one RST_STREAM, a WINDOW_UPDATE on stream 0 for the DATA, no GOAWAY, and the next stream answered. 9 new controls (end of `controls.txt`), all refused by a failed proof.
  - **Limit**: a stream reset more than 128 resets ago is treated as an ordinary closed stream again (STREAM_CLOSED), which §5.1 allows once "some time" has passed; a client must keep sending on a stream we refused or reset for that to happen.
- **O-2. HSTS** (T-214, RFC 9325 §3.2 SHOULD): done 2026-12-21 (branch tlsweb/hsts). Decided: `Strict-Transport-Security: max-age=86400` (one day as a first step; no includeSubDomains, no preload) on every tlsweb reply, HTTP/1.1 and HTTP/2; never from the plain `web` binary (RFC 6797 7.2). The value is one constant (`HSTS` in `http/src/lib.rt`, served to h2 by `http::hsts()`) and its spec word `w_hsts`: raising it later changes those two lines and the expected bytes of the tests.
  - Spec: `secured tls` puts the field after Date and Cache-Control on TLS only (`out_resp`, `answer_resp`, `served_resp`); `h2_resp` is `out_resp true`. Theorems in `http/proofs/Hsts.antt`: `tlsweb-sts-once` (what tlsweb sends is a reply with exactly one such field), `web-no-sts` (what web sends has none), `sts-count`; `secured-ok`, `out-gram` (`sts_gram`: max-age = delta-seconds) and `cc-once` carry over. HPACK within D4: `case-sts-field` (static name index 56 as a literal without indexing, 0x0f 0x29, then the Huffman value, never added to the table), `case-reply-sts`, and the per-reply round trip `case-reply-decodes` holds with it.
  - Tests: `tests/tlsweb_ranges.py` (once on kept and closing replies, HEAD, 400, 404, 421, HTTP/1.0), `tests/tlsweb_h2cases.py` case 10 (the exact bytes on 200, 404, 206, 304), `tests/tlsweb_h2_run.sh` (curl), and absence on web in `smoke.py` (every case) and `tests/conformance.py` ("no HSTS ..."). 11 new controls (end of `controls.txt`); 9 older ones re-anchored after `render_dated` was split (`put_front`).
- **O-3. Ticket key rotation** (T-214, RFC 9325 §3.4): already open since tls/ticket-key (HTTP-PLAN.md, "Ticket key"). Everything else in RFC 9325 is followed: TLS 1.3 only, no compression or renegotiation, AEAD suites with keys of 128 bits or more, X25519 in every handshake (resumption psk_dhe_ke only), no 0-RTT, one-day tickets, a P-256 certificate, SNI accepted, ALPN.

**Performance (measured 2026-12-21 on the Mac).** Docker Desktop, the server alone on one pinned CPU (the other server paused), h2load on two other pinned CPUs in the server's network namespace, the same throwaway P-256 certificate, TLS 1.3 with X25519, the same 15-byte page (`<h1>Rattle</h1>`), the same client settings for every server: 50 connections, 10 streams each over HTTP/2 (`-m 10`, 200,000 requests), 1 request at a time each over HTTP/1.1 (`--h1 -m 1`, 100,000 requests, keep-alive), after a 20,000-request warm-up. nginx 1.31.0 (nginx:alpine, OpenSSL), one worker, HTTP/2 on, `open_file_cache`, 100 streams, access log off. Server CPU per request is from its cgroup; every server was at 100% of its CPU in every run and every request got a 2xx. Rounds alternated the order; load average 3 to 5 (other sessions' containers were up, builds were held off by the queue lock). Ranges over the rounds, median in brackets:

| ChaCha20-Poly1305, 5 rounds | requests/s | server CPU per request |
|---|---|---|
| tlsweb HTTP/2 | 36,900 to 39,000 (38,200) | 25 to 27 us (26) |
| tlsweb HTTP/1.1 | 35,700 to 45,500 (44,600) | 22 to 27 us (22) |
| nginx HTTP/2 | 60,900 to 63,100 (62,400) | 15 to 16 us |
| nginx HTTP/1.1 (reference) | 44,100 to 47,400 (46,800) | 21 to 22 us |

| AES-128-GCM, 3 rounds | requests/s | server CPU per request |
|---|---|---|
| tlsweb HTTP/2 | 28,800 to 30,200 (29,600) | 33 to 34 us |
| tlsweb HTTP/1.1 | 20,800 to 22,400 (21,000) | 44 to 48 us |
| nginx HTTP/2 | 49,800 to 66,400 (59,300) | 15 to 20 us |
| nginx HTTP/1.1 (reference) | 42,500 to 48,200 (46,500) | 20 to 23 us |

Read: with ChaCha20 (what browsers and curl get) our HTTP/2 costs about 4 us more per request than our HTTP/1.1 (the plan's target, "no worse than our HTTP/1.1 per request", is missed by about 18%), and nginx's HTTP/2 is 1.6 times ours. With AES our HTTP/2 is cheaper than our HTTP/1.1 (10 replies share a TLS record, and our software AES makes the per-record cost high). Our HTTP/1.1 is within 5% of nginx's.

**Where the HTTP/2 time goes.** A perf profile of tlsweb under the HTTP/2 load (ChaCha20, 600,000 requests): `Vec` copies 21%, heap allocation and freeing 23%, `hpack::static_entry` 11%, `sfind` 4%, `nfind` 2%, `same` 2%, `henc` 2%, and ChaCha20 under 4%. The HTTP/1.1 profile has no such block: crypto, the head parser and the kernel. So about half of an HTTP/2 request's server time is our HPACK encoder searching the static table: `sfind` and `nfind` probe up to 61 entries per reply field and `static_entry` copies each probed entry's name and value into two new `Vec`s, so one reply of 8 fields makes several hundred allocations.

**Proposal P-1 (done 2026-12-21, branch h2/hpack-fast, see below): compare against the static table in place.** `sfind` and `nfind` compare the field with the bytes of `SBYTES` between the `SOFF` offsets, without `static_entry`'s copies; their contracts (`sfind_from`, `nfind_from` over `STATIC`) do not change, so `hencode`, `hpack-encode-roundtrip` and everything above stay as they are, and the new proof is one lemma that the in-place comparison equals `leq` on the copied entry. Expected: most of the allocation, copy and lookup time above, about 40% of an HTTP/2 request, which would put our HTTP/2 below our HTTP/1.1. A second, smaller step if needed: start the search at the first entry with the right name length, or encode the fixed fields of each reply number once.


**P-1 done (2026-12-21, branch h2/hpack-fast).** `sfind` and `nfind` now call `sname(x, n)` and `svalue(x, v)`, which run `same` on a slice of `SBYTES` between the `SOFF` offsets: nothing is copied or allocated while searching. Their contracts say the result is `leq` of entry x of `STATIC` with the field, so `sfind`, `nfind`, `field`, `encode` and every theorem above them keep their contracts; the default tactic proves both, and the only proof change is the `sfind` loop step in `HpackCode.antt`, which now reads `sname` and `svalue` instead of `static_entry` and `same`. `static_entry` stays for the decoder (`entry`). 4 controls (the `sfind` one updated, 3 new at the end of `controls.txt`), all refused by a failed proof.

Measured as in H7 (same script, images, certificate, page and h2load settings), the old and new binaries alternating round by round, ChaCha20. Load average was 4 to 5 in the rounds kept; two rounds where it rose to 8 to 10 (nginx itself then took 36 to 71 us per request) are left out: 4 rounds for the old build, 3 for the new one.

| ChaCha20-Poly1305 | requests/s | server CPU per request |
|---|---|---|
| tlsweb HTTP/2, before | 34,100 to 35,800 (34,900) | 28 to 29 us |
| tlsweb HTTP/2, after | 58,100 to 90,700 (82,900) | 11 to 16 us (12) |
| tlsweb HTTP/1.1 (either build) | 36,800 to 44,200 | 22 to 27 us |
| nginx HTTP/2 (same rounds) | 50,800 to 60,900 | 16 to 19 us |

AES-128-GCM, one round at load average 4 (the other two rounds ran at 6 to 12 and agree in ratio): our HTTP/2 31 us per request before, 17 us after; our HTTP/1.1 43 to 46 us; nginx HTTP/2 15 us.

Read: the target is met. Our HTTP/2 now costs about half of our HTTP/1.1 per request (12 against 23 to 25 us with ChaCha20), where it cost about 20% more, and it is level with nginx's HTTP/2 on this machine. A profile under the same HTTP/2 load (600,000 requests, 88,400 req/s): the static-table search (`sfind` 10%, `nfind` 5%, `same` 4%) and Huffman encoding (`henc` 7%) are now the largest items, heap allocation and copies about 14% in all, the ChaCha20 rounds about 6%. The second step of P-1 (start the search at the first entry of the right name length, or encode each reply's fixed fields once) would remove most of the 19% left in the search; not needed for the target.

Not pointed at by the numbers: the D4 dynamic table (header bytes on the wire are not what costs; the encoder's CPU is) and frame batching (one step's frames already share records; the kernel and record writing are a few percent of the HTTP/2 profile). The coordinator's demos-box run is still to be done.

## Test suites

- **h2spec** (about 150 cases over RFC 9113 and 7541, with `-t -k` for TLS and our test certificate): the main external suite, the HTTP/2 counterpart of HTTP Garden. Run by a script like `garden.sh`; results and any classified differences in `conformance/h2spec.md`.
- **hpack-test-case** (the http2jp corpus of encoded header sequences from real implementations): our decoder must give the same fields.
- **Our own cases** in `tests/h2_conformance.py` with Python's `h2` library: each frame error and its code, flow control with a zero window, SETTINGS changes mid-stream, the semantics cases of `tests/conformance.py` replayed over HTTP/2 (304, 206, 416, 412, 421, 405, 413).
- **curl** (`--http2`), **nghttp** (`-v` shows every frame, for debugging), **h2load** (load, many streams per connection), and **browsers** (Chrome and Firefox on the public server).

## Requirements matrix plan

Same method as `conformance/requirements.md`: every keyword sentence of RFC 9113 and RFC 7541, plus the server side of RFC 7301 (ALPN), one row each, the same four statuses and an Evidence column. In a new file `conformance/requirements-h2.md` so the HTTP/1.1 matrix stays as it is. Row ids `T-` for 9113, `K-` for 7541 (HPACK), `A-` for 7301. Many rows bind only clients or intermediaries (Not applicable); push, priorities, CONNECT and Upgrade rows are Excluded with the reasons above. Rows of RFC 9110 that HTTP/2 inherits are not repeated: the HTTP/1.1 matrix covers them, and `reply-is-http` carries its evidence over.

## Performance risks

- **HPACK Huffman decoding** bit by bit is slow; the table-driven decoder (proved by computation over its states) is planned from the start.
- **Copies**: frames inside records inside reads; a byte may be copied three times. Measure before optimizing.
- **Many streams in one slot**: one busy HTTP/2 connection with 100 streams does the work of 100 HTTP/1.1 connections in one slot; the loop must not let it starve others (a per-turn budget, tested, not proved).
- **Small writes**: HEADERS and DATA of several streams should share TLS records; one record per frame would cost an AES-GCM tag and a write each.
- **Proof size**: the connection engine is the largest state machine of the project. Split it like tlsweb's (`Step`, `Partway`) and keep each transition's lemma small; the checker time of tlsweb is the reference.
- **Gain**: with a 15-byte page and keep-alive already fast, HTTP/2 will not be faster on h2load; its value is conformance and browsers using one connection. The target is "no worse than our HTTP/1.1 per request".

## Decisions

Taken on 2026-12-20:
- **D1. Straight to TLS.** HTTP/2 is built for tlsweb with ALPN; no h2c test binary (h2c Excluded, see above). Tested with h2spec over TLS on a local tlsweb.
- **D2. Refactor the semantics onto `Req`.** Both versions build the same request record; the Phase 5 proofs are restated on it once (phase H2).
- **D3. Limits as proposed:** 100 streams (§6.5.2 recommends at least 100; nginx uses 128), 8192-byte header list, 16384-byte frames and bodies, default windows and HPACK table, flood counters ending in GOAWAY ENHANCE_YOUR_CALM, all spec constants.
- **D4. Our reply headers at nginx's level:** static-table indexes and Huffman-coded literals, never added to the dynamic table, proved per reply by round trip against the decoder spec (phase H4). Full HPACK (our fields in the dynamic table, so later replies on a connection refer to them by index, as h2o does) stays a performance item after H7, done only if h2load shows header bytes matter; the proof would then cover the whole connection (our copy of the client's table equals the client's). Note: the first draft wrongly said nginx uses the dynamic table; its encoder does not.
- **D5. Malformed requests get RST_STREAM PROTOCOL_ERROR only** (§8.1.1: bad pseudo-headers, uppercase names, connection-specific fields, Content-Length not matching the DATA), the strict side as in Open decision 2 of `HTTP-PLAN.md`. Everything that passes the HTTP/2 rules gets the same replies as HTTP/1.1 (400 for a bad authority, 404, 405, 413, 421...). `Expect: 100-continue` is ignored over HTTP/2.
