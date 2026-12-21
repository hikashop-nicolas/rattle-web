# Request bodies · plan of 21 December 2026 (branch http/request-bodies)

Goal: the server reads request bodies correctly and safely for every method, over HTTP/1.1 and HTTP/2,
and hands each body to a handler through an interface a later FastCGI step can stream into STDIN.
The next milestone (PHP-FPM behind tlsweb) needs POST, PUT, PATCH and DELETE with bodies.

## Where we start

Most of the reading side exists already, proved (HTTP-PLAN.md, Phase 2 and 4):
- HTTP/1.1 framing is RFC 9112 6.3 with the strict choices (`framing` in `http/specs/Lib.antt`): both
  Content-Length and Transfer-Encoding 400, Transfer-Encoding in HTTP/1.0 400, chunked not last 400,
  other codings before chunked 501, a Content-Length that is not 1*DIGIT 400, over `body_max` 413.
- The reader (`advance`, `step`, spec `rstate`, `stop`) reads one byte at a time and stops at the end of
  the head, the declared length, the end of the chunked body, or `body_max` (16384) bytes of content.
  `chunked-complete`, `chunked-sound` and `chunked-no-early` (`http/proofs/Chunked.antt`) tie the chunked
  scanner to the RFC 9112 7.1 grammar, extensions (`ExtAbnf.antt`) and trailers included.
- Reading is already method-generic: `enter` and `stop_after` look at the version, Host and framing,
  never at the method. A body on GET, POST or an extension method is read the same way, then the
  route answers (405, 501...). tlsweb keeps the connection after 405 with the body consumed.
- tlsweb answers `Expect: 100-continue` with 100 before reading content (S-167).
- HTTP/2 counts DATA per stream, checks content-length against the total (T-152, malformed is
  RST_STREAM PROTOCOL_ERROR), 413 past 16384, and gives the window back as each DATA frame arrives.

What this branch adds is listed under the phases below.

## Decisions

- **D1. Bodies stay buffered, bounded by `body_max` (16384).** The whole request (head 8192 + content)
  is held by the connection, as today. Streaming (no buffer, backpressure to the socket) needs a
  consumer that can say "not now", which only the FastCGI handler will have; the interface (D6) is
  already shaped for it, so that step changes the producer only. `body_max` stays a spec constant;
  the config file (web/static-files) will set it once streaming exists. **Owner:** 16 KiB is too small
  for uploads to a CMS; raising it means streaming, not a bigger buffer (each slot would hold it).
- **D2. Identical duplicate Content-Length values are accepted (RFC 9110 8.6).** Every Content-Length
  field line is split into list elements (commas, OWS trimmed); when every element is 1*DIGIT and all
  are byte-for-byte the same, that is the length. Anything else stays 400 and closes: differing values,
  an empty element, a sign, "05" next to "5" (same number, different bytes: strict side). HTTP/2 keeps
  one plain value (RFC 9113 8.1.1 has no list form): unchanged.
- **D3. Expect (RFC 9110 10.1.1).** An HTTP/1.1 request whose Expect fields are not exactly one
  `100-continue` gets 417 Expectation Failed, decided early (before content, closing; reply number 15).
  HTTP/1.0 requests ignore Expect entirely (the MUST for 100-continue, and the strict side would refuse
  a field 1.0 clients never send). 100 (Continue) is sent only when the content will be read: the
  request is not answered early and its framing announces content (Content-Length above 0, or chunked).
  Over HTTP/2 Expect stays ignored (HTTP2-PLAN.md D5).
- **D4. Trailers are parsed, bounded and dropped.** Each trailer line must be a field-line
  (`field_line`), the whole chunked encoding (sizes, extensions, data, trailers) counts against
  `body_max`, and no trailer reaches the handler or the reply (9110 6.5.1 lets a recipient discard
  them; CGI/FastCGI has no place for them).
- **D5. Chunk sizes.** A size that is not 1*HEXDIG, or a bad extension, is 400 and closes. A size past
  what `body_max` allows is 413 and closes once the limit is reached (it is too large, which is what 413
  says; 9112 7.1 asks for overflow to be handled, and `hex_from` saturates, so nothing overflows). No
  separate bound on a size line or a trailer line: each is part of the encoding, which `body_max` bounds.
- **D6. Handler interface.** A handler gets the method, target, authority and fields (`Req`), then the
  content as a sequence of events: `Data(bytes)`, then `End` (the framing said the content is complete)
  or `Abort` (cut short, over the limit, malformed: the connection closes). For HTTP/1.1 the events are
  the decoded content (`content_of`: the first n bytes, or the chunk data without sizes, extensions and
  trailers), produced by a proved streaming decoder (`dstep`: one byte in, at most one content byte
  out). For HTTP/2 they are the DATA payloads without padding. Backpressure: a handler returns how many
  bytes it consumed; the producer reads (HTTP/1.1) or grants window (HTTP/2) only as far as that.
  The built-in page (and static files after the merge) consume everything at once and ignore it, so
  today the producer never waits. FastCGI will map Data to FCGI_STDIN records, End to the empty one.
- **D7. TRACE and CONNECT stay 405** (with `Allow: GET, HEAD, OPTIONS`), not 501: 501 says the server
  does not recognize the method (9110 15.6.2), and these are known methods we choose not to serve.
  TRACE would echo the request, cookies and credentials included (cross-site tracing); CONNECT would
  open tunnels, which an origin server for a CMS has no use for. A CONNECT target that is not
  authority-form stays 400. Both read and discard any content first, like every method.
- **D8. Slow bodies (tlsweb).** A request must arrive whole within 30 s of the moment its connection
  was last idle with nothing buffered (the end of the previous reply, or the handshake), on top of the
  10 s rule for a connection that makes no progress. A body trickled at one byte every 9 s used to hold
  a slot for hours; now 30 s. The deadline sweep (`Deadline.antt`) ends the slot with close_notify.
  HTTP/2 streams: see open item B-2.
- **D9. Matrix.** Rows Excluded because the server was read-only are reclassified one by one: where
  the statement binds what the server does with a state-changing method and every built-in handler
  answers that method 405 before acting, the row is Proved (vacuously, with the theorem that pins
  405); where it needs an application, it stays Excluded with the reason moved to "no built-in handler
  serves it; the FastCGI handler will".
- **D10. HTTP/2 flow control stays "grant on arrival"** while no handler can refuse bytes: granting
  on arrival is granting on consumption for handlers that consume at once (D6). The engine's grant
  moves behind the handler's credit with FastCGI (open item B-1); the HPACK lookups are untouched.

## Phases

| Phase | Content | Evidence |
|---|---|---|
| B1 | `framing` with identical duplicate Content-Length (D2) | spec + contract; socket tests; matrix M-055, S-106..S-108 |
| B2 | 417 and the 100 rule (D3): reply 15 in the serializer, `expect_bad` in `decide`/`early`, `cont` needs content | `out-gram`, `render-ok`, `resp-wf` extended to 15; socket tests (web and tlsweb) |
| B3 | Headline theorems: on a kept connection the body ends exactly where framing says (`kept-length`: head plus n bytes; `kept-chunked`: the last byte ends the chunked body and no shorter prefix does), so the bytes left over are the next request's and nothing is read twice or skipped; method-generic framing (`framing-method-free`, `early-method-free`, `reads-method-free`) | proofs in `http/proofs/Bodies.antt`; pipelining socket tests |
| B4 | Content decoder (`content_of`, `dstep`) and its theorem: for a chunked body built from chunks, the content is their data concatenated (`content-chunks`) | proofs in `Bodies.antt` |
| B5 | tlsweb slow-body deadline (D8) | `until` within 30 s of `born` while a head is read, sweep unchanged; socket test |
| B6 | Tests: `tests/conformance.py` (web) and `tests/tlsweb_bodies.py` (TLS keep-alive), HTTP/2 cases | `./check.sh`, `./release.sh` |
| B7 | Controls, matrix, docs | `controls.txt` block, `conformance/requirements.md` counts |

## Open items

- **B-1 (owner):** streaming and backpressure for real. When FastCGI lands: HTTP/1.1 reads into the
  decoder only as far as the handler's credit (the slot stops reading, its deadline still runs);
  HTTP/2 sends the stream's WINDOW_UPDATE when the handler consumed, not when DATA arrived (engine
  `on_data`, `window-replenished` restated on consumption). Then `body_max` can grow.
- **B-2:** HTTP/2 has no per-stream body deadline: a stream trickling DATA holds one of 100 stream
  slots for as long as the connection makes progress every 10 s. Needs the request time in the serve
  layer's `Rq`.
- **B-3:** HTTP Garden differential run of the new cases (duplicate Content-Length, Expect) through
  `garden/`, if its echo binary is rebuilt on this branch.

## Status

2026-12-21: phases B1 to B7 done on branch http/request-bodies.

- **Proved:** Content-Length lists and repeated lines accepted only when every element is the same
  1*DIGIT (`cl_value`, D2); 417 and the 100 rule (`expect_bad`, `reads`, `cont`; reply 15 in
  `out-gram`, `render-ok`, `resp-wf`, h2 `status`); where a kept request ends (`kept-length`,
  `kept-chunked`, `kept-done`, `kept-gate`) and that framing ignores the method
  (`framing-method-free`, `early-method-free`, `reads-method-free`); the handler's content
  (`content_bytes`, `dstep`, `body_events`, `content-chunks`); the 30 s bound itself (`cap`).
- **Tested only:** that tlsweb's `on_event` applies `cap` while a request is read (slow-body socket
  test, cut at about 30 s); HTTP/2 DATA counting, the content-length check and grant on arrival
  (`tests/tlsweb_h2cases.py` case 11; their proofs predate this branch).
- **Checks:** `./dev.sh`, `./h2dev.sh`, `./tlswebdev.sh`; `./verdict.sh`, `./h2verdict.sh`,
  `./tlswebverdict.sh`, `./garden.sh`; `./check.sh` (301 cases); `tests/tlsweb_bodies.py` (41);
  `tests/tlsweb_h2.sh` (52 checks, h2spec 146 of 146); 27 of 27 new controls refused
  (`logs/controls-bodies`), every older anchor still matches once (one re-aimed: the Content-Length
  digit check moved into `cl_step`). Matrix: 8 rows Proved, 4 stay Excluded; counts recomputed.
- **Still open:** B-1, B-2, B-3 (Garden's reference servers are not built here; `out/garden`
  builds with the new framing).
