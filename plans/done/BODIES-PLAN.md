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
- **D3. Expect (RFC 9110 10.1.1).** An HTTP/1.1 request whose Expect list has a member other than
  `100-continue` (G1: the fields read as one list, empty members dropped) gets 417 Expectation Failed, decided early (before content, closing; reply number 15).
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
  Since 2026-12-23 the same 30 s hold for the TLS handshake, from its first event (`limit`, an ensures of `on_event`), and for the
  first TLS record of a request: both were cut only after 10 s without a byte, so one byte every 9 s held a slot for hours.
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
| B6 | Tests: `tests/conformance.py` (web) and `tests/tlsweb_bodies.py` (TLS keep-alive), HTTP/2 cases | `tools/check.sh`, `tools/release.sh` |
| B7 | Controls, matrix, docs | `controls.txt` block, `conformance/requirements.md` counts |

## Open items

- **B-1 (owner), done** (streaming plan below, S1 to S4): streaming and backpressure for real. When FastCGI lands: HTTP/1.1 reads into the
  decoder only as far as the handler's credit (the slot stops reading, its deadline still runs);
  HTTP/2 sends the stream's WINDOW_UPDATE when the handler consumed, not when DATA arrived (engine
  `on_data`, `window-replenished` restated on consumption). Then `body_max` can grow.
- **B-2, done** (D15, S2): HTTP/2 had no per-stream body deadline: a stream trickling DATA holds one of 100 stream
  slots for as long as the connection makes progress every 10 s. Needs the request time in the serve
  layer's `Rq`.
- **B-3, done** (branch test/http-garden, `docs/garden.md`): HTTP Garden differential run in CI. The
  `garden/` echo now follows tlsweb's HTTP/1.1 path (reader, 100 Continue, the streaming sink,
  keep-alive); `.github/workflows/garden.yml` builds Garden's nginx, Apache httpd, Go, hyper and
  gunicorn and runs the fixed corpus `conformance/garden-corpus.tsv` against them on `main` and on
  branches that touch `http/`. Every discrepancy is triaged in `conformance/garden-known.tsv`: no
  parser bug; deliberate strictness and leniency with their RFC sections; reference quirks; two
  decisions, G1 and G2 below, which the owner took on 2026-12-22 (branch http/garden-g1g2).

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
- **Checks:** `tools/dev.sh`, `tools/h2dev.sh`, `tools/tlswebdev.sh`; `tools/verdict.sh`, `tools/h2verdict.sh`,
  `tools/tlswebverdict.sh`, `tools/garden.sh`; `tools/check.sh` (301 cases); `tests/tlsweb_bodies.py` (41);
  `tests/tlsweb_h2.sh` (52 checks, h2spec 146 of 146); 27 of 27 new controls refused
  (`logs/controls-bodies`), every older anchor still matches once (one re-aimed: the Content-Length
  digit check moved into `cl_step`). Matrix: 8 rows Proved, 4 stay Excluded; counts recomputed.
- **Still open:** none (B-1 and B-2 closed by the streaming plan below, B-3 by the Garden run in CI;
  its decisions G1 and G2 are at the end of this file).

# Streaming bodies and backpressure · plan of 21 December 2026 (branch http/body-streaming)

Goal: close B-1 and B-2. A handler receives the content in pieces as they arrive (the D6 events Data,
End, Abort), with no whole-body buffer, and says how much it takes; what it does not take stays where it
is and stops the producer. HTTP/1.1 stops reading the socket, HTTP/2 stops giving window. A stream that
is too slow is ended (B-2).

## Decisions

- **D11. Handlers and caps.** The handler of a request is chosen from its head (HTTP/1.1) or its fields
  (HTTP/2) before any content is read. Two kinds: the built-in page and static files (cap `body_max`,
  16384; they discard content, so HTTP/1.1 keeps reading it whole into the head as today, and HTTP/2
  credits it at once), and streaming handlers (cap `stream_max`, 64 MiB, a spec constant until the
  config can set it). Today the one streaming handler is the test sink (D16); the FastCGI handler will be
  the second. A declared length over the handler's cap is 413 before content is read, on both protocols.
  HTTP/1.1 chunked: the running total of the encoding (sizes, extensions, data, trailers, as D4) past the
  cap is 413 and closes, as at `body_max` today. HTTP/2 without content-length: DATA past the cap is
  counted, credited at once and dropped, the handler gets Abort, and the reply at END_STREAM is 413
  (the rule that already holds at `body_max`).
- **D12. HTTP/1.1 producer.** After a full head whose handler streams, the opened bytes (`pend`) go
  through the content decoder only as far as the handler takes them: the handler may take any number of
  bytes at each step, and every theorem holds for every choice. While `pend` holds bytes no new record is
  opened, and while a whole record waits in the inbox no read is made (the premises the `more` move
  already has), so a paused handler stops the socket. The slot then asks epoll for no events
  (EPOLL_CTL_MOD with an empty mask) so a full kernel buffer does not spin the loop; each pass of the loop
  (at most a second, the epoll_wait timeout) offers the handler the bytes again. An event on a paused slot
  can only be a hang-up or an error, and ends it (close_notify). A client's FIN alone raises no event
  there: the sink takes what was sent before it, then reads the end as usual.
- **D13. The streaming decoder.** Content-Length counts down; chunked runs `cstep` (the proved scanner)
  with `dstep`'s output rule. A size line (with its extensions) or a trailer line longer than `line_max`
  (8192 bytes, the head limit) is malformed: the decoder's held state stays bounded whatever the cap.
  The buffered path keeps `cstep` unchanged (there `body_max` bounds every line).
- **D14. HTTP/2 credit on consumption (replaces D10).** Our receive windows stay at their initial 65535
  (we never send SETTINGS_INITIAL_WINDOW_SIZE) and are now tracked. A DATA frame's padding is credited
  at once; its data is credited (connection WINDOW_UPDATE, and the stream's while it is open) when the
  handler takes it. Handlers that consume at once take it in the same step, so on the wire nothing
  changes for them (one connection and one stream WINDOW_UPDATE per frame, as before). DATA beyond a
  receive window is a FLOW_CONTROL_ERROR: a stream error when it overruns the stream's window, a
  connection error when it overruns the connection's (RFC 9113 6.9.1 allows both; refusing is what keeps
  the bound). So a streaming handler that takes nothing holds at most 65535 bytes of DATA per
  connection, whatever the number of streams.
- **D15. Body time limits (B-2), decided by the owner (2026-12-21).** A streamed request's content must arrive within 30 s of its
  head plus one second per 16 KiB already received (a floor of 16 KiB/s past the first 30 s); a 64 MiB
  upload then has up to about 68 minutes. HTTP/1.1: the slot's deadline, then close_notify as D8 (D8's
  30 s still bounds the head and buffered bodies). HTTP/2: the stream's own deadline, checked at every
  serve step and every wake; past it, RST_STREAM CANCEL (RFC 9113 7: "the stream is no longer needed";
  no reply has been sent, as HTTP/1.1 sends none past D8), and its queued DATA is dropped and credited
  to the connection. The idle rule (10 s without progress) and the slow-reader rules are unchanged.
  Time spent paused by our own handler is not excused: the test sink takes 1 MiB/s, far above the floor;
  a handler slower than 16 KiB/s would need the floor lowered.
  Amended for PHP over HTTP/2 (PHP-PLAN.md O14): the time bytes wait for PHP-FPM is not counted.
- **D16. The test sink, decided by the owner (2026-12-21), 204 for PUT included.** POST or PUT to `/.rattle/sink` on a server with no rattle.conf (the
  built-in page; any configured site never has it). It takes at most 1 MiB per second of the loop's
  clock per connection (`SINK_RATE`; on HTTP/2 one sink stream a second takes that share), discards it,
  and answers 204 No Content once the content ended (End); a malformed body is 400, one past the cap
  413. A coding list the server does not implement is not the sink's (G2): the built-in page answers
  it 501 and closes. Over HTTP/1.1 its reply carries `Connection: close` and the connection then closes (D18); on
  Abort the HTTP/1.1 connection closes and the HTTP/2 stream is reset. Over HTTP/1.1 it holds at most
  48 KiB of opened bytes (`SINK_HELD`: the head's leftover plus one record). It exists so the socket
  tests can watch backpressure; once the URL-mapping config lands, it should move behind an explicit
  test directive.
- **D18. After a streamed HTTP/1.1 body, close (decided by the owner, 2026-12-21).** The sink's reply closes the connection
  instead of keeping it: the trace model (`Ans`, `InOrder`) then has one streamed request per
  connection at most, at its end, so the order proofs stay those of the buffered path. Keep-alive after
  a streamed body is left for the FastCGI handler, which will need it.
- **D19. Between events, a paused slot may hold a whole record (decided by the owner, 2026-12-22).** `Calm` (the slot invariant
  between events) no longer says the inbox holds no whole record: a paused sink keeps one there, which
  is what stops the socket. Every path that reads (`more`, `again`, `hangup`) still requires no whole
  record waiting, so the inbox stays one record and one read past it. `serve` takes a waiting record
  first (and a paused sink's event closes, D12).
- **D17. What the proofs say about memory.** HTTP/1.1, between events, a slot holds at most the inbox
  (one record and one read past it), `pend` (one record's plaintext), the head (24576) and the decoder
  line (`line_max`): a fixed amount, proved as a bound on the connection's state whatever the handler
  does. HTTP/2: the queued DATA of a connection is at most 65535 bytes, a stream's at most 65535, and the
  window we advertise never goes below zero (received minus credited stays within the window).

## Phases

| Phase | Content | Evidence |
|---|---|---|
| S1 | Streaming decoder in the http crate: `sframing` with the cap, `bstep`/`bfeed` (bytes in, at most the taken content out); the sink's head check and reply (`sink_head`, `sstart`, `sink_out`) | `feed-split` (any partition and any takes give the same content and the same end), `ball-content`, `ball-ends`, `ball-first` (where the content ends), `feed-take` (never more than taken), `feed-used`, `feed-held` (`bheld`: the line and the total stay within `line_max` and the cap), `sframing-cap`, `feed-dead` |
| S2 | HTTP/2: engine stops granting on arrival; serve tracks receive windows, queues a streaming handler's DATA, credits on `consume`; FLOW_CONTROL_ERROR on overrun; per-stream deadline | `window-padding`, `window-refused`, `stream-held-quiet`, `consume-credit`, `once-credit`, `step-held` (with `expire-held`, `consume-held`: at most 65535 held per connection), `late-reset`, `deadline-cancel`; cases `case-sink-*`, `case-data-padded`; h2spec |
| S3 | tlsweb HTTP/1.1: the `sink` stage and its moves (`sunk`, `sinkfed`, `sinkopen`, `sinkdone`, `sinknotify`), pause and wake, the sink's reply | every function's `Turn`/`Seg` contract with the new moves; `sink-held` (`Sink.antt`: a sink holds at most 48 KiB, whatever the client sends); `InOrder` with a sink at the end (`Inv` of `sink`, `Ans`); `Swept` through the wake turn (`swept-set-at`) |
| S4 | tlsweb HTTP/2: the `h2took` move (a share through `consume`), `h2_wake` from the sweep | `H2Order` with `taken` acts (`gots-taken`, `clocks-taken`) |
| S5 | Tests: `tests/tlsweb_stream.py` (HTTP/1.1 and HTTP/2) | release.sh (required) |
| S6 | Controls at the end of `controls.txt` | `logs/controls-streaming` |
| S7 | Docs, matrix rows, counts, HTTP-PLAN.md progress | |

## Status

2026-12-21: phases S1 to S7 done on branch http/body-streaming; B-1 and B-2 are closed.

- **Proved:**
  - The streaming decoder gives the same content and the same end however the bytes are split and
    however much the handler takes each time (`feed-split`, `ball-content`, `ball-ends`), never more
    than it takes (`feed-take`), and it keeps its line and running total within `line_max` and the cap
    (`feed-held`, `sframing-cap`).
  - HTTP/2:
    - DATA reaching a streaming handler is credited only as the handler takes it, and padding at once
      (`window-padding`, `stream-held-quiet`, `consume-credit`); other DATA is credited at once
      (`window-refused`, `once-credit`).
    - A connection holds at most 65535 bytes of DATA for its handlers, whatever the client sends
      (`step-held`, `consume-held`, `expire-held`).
    - An overdue body is reset with CANCEL and its bytes are credited (`late-reset`,
      `deadline-cancel`).
  - tlsweb, HTTP/1.1:
    - Every step of a sink is a move of the trace model (`sunk`, `sinkfed`, `sinkopen`, `sinkdone`,
      `sinknotify`), so the claim (`Legal`, `InOrder`, the deadline sweep) holds with streamed bodies.
    - A sink holds at most 48 KiB of opened bytes whatever the client sends (`sink-held`).
    - While a record waits the slot reads nothing (the `more` premises).
  - tlsweb, HTTP/2: the sweep's share goes through `consume` (`h2took`, `H2Order` with `taken` acts).
- **Tested only:**
  - The pace (1 MiB/s per connection), that the kernel's receive queue fills while the sink is paused,
    and that a paused slot does not spin.
  - Aborts, the 413 replies on the wire, and the 30 s HTTP/2 deadline in real time.

  These are all in `tests/tlsweb_stream.py`, 25 checks.
- **Checks:**
  - Trials: `tools/dev.sh`, `tools/h2dev.sh`, `tools/tlswebdev.sh`.
  - Verdicts: `tools/verdict.sh`, `tools/h2verdict.sh`, `tools/tlswebverdict.sh`.
  - `tools/check.sh` (301 of 301).
  - `tools/release.sh` on the final commit: every suite, `tlsweb_stream` included; h2spec 146 of 146.
  - Controls: the 17 new ones (end of `controls.txt`) and the 5 older anchors this change moved (re-aimed)
    are all refused by a proof, none by compile errors alone (`logs/controls-streaming`, then
    `logs/controls-streaming-reaim` and `-reaim2` for two re-aimed new ones, whose first form was caught
    only by a renamed proof field).
  - Merged with main (URL mappings) and checked again: the trials, the three verdicts, `tools/check.sh`, and
    `tools/release.sh` on the merge.
  - Merged with main again (the last Tested rows, PHP P1, T-038 with its `h2_step` order): `sink_step`
    now also says it never ends waiting in the HTTP/2 state (result 3, tag 8), which `stage` needs for T-038;
    the trials, the three verdicts, `tools/check.sh` (301) and the 39 controls whose anchors the merge moved
    (`logs/controls-merge2`: all refused, two older ones only by a renamed proof field) pass again.
- **Still open:** none (B-3 closed by the Garden run, `docs/garden.md`).
- **Decided by the owner (2026-12-21):** D15, D16 (204 for PUT included), D18, and `stream_max` fixed at 64 MiB.
- **Decided by the owner (2026-12-22):** D19; G1 and G2 below, both option (b), done on branch
  http/garden-g1g2.

## Open questions for the owner

None. The Garden run (B-3, 2026-12-22) raised G1 and G2, neither a framing question (in both cases every
server refuses or every server reads the same content); the owner took both recommendations.

- **G1. Expect that is not exactly one 100-continue member: decided by the owner, 2026-12-22, option
  (b), done.** `expect_bad` and `expects` read the Expect fields as one list (`ex_join`, `ex_step`,
  `ex_scan`, the pattern of the Content-Length list): 417 only for a member other than 100-continue,
  100 (Continue) when 100-continue is a member and nothing else is. The first version copied
  the member for every byte, so one head of 8 KB held the event loop for 200 to 300 ms; the proofs say
  nothing about cost. The scan now grows the member in place, and `tests/tlsweb_headcost.py` compares
  the server's CPU time for such heads (Expect, Content-Length, Transfer-Encoding, Host and others)
  with a plain head of the same size. Before, we answered 417 to
  two `Expect: 100-continue` lines and to an empty `Expect:`. RFC 9110 10.1.1 allows 417 only for a
  member other than 100-continue, and 5.6.1.2 drops empty list elements, so neither case has such a
  member. gunicorn, Go and hyper accept two lines (nginx 400; Apache sends nothing, which Garden
  counted as agreeing with our 417). nginx, Apache, Go and hyper accept an empty one (gunicorn 417, as
  we do). Options: (a) keep 417, simple and safe, and
  document it; (b) read Expect as a list: no members means no expectation, only `100-continue` members
  mean 100-continue, anything else 417. (b) changes `expect_bad`, `expects`, their specs and the 417
  and 100 proofs (`expect_bad`, `cont`, `reads`). Recommendation: (b), since it is what the RFC grammar
  says, but it is not urgent.
- **G2. The sink's code for a coding it refuses: decided by the owner, 2026-12-22, option (b),
  done.** `sink_head` gives None for the framing (3, 6), so tlsweb answers 501 and closes, as for any
  other target (D16 updated). Before, for `Transfer-Encoding: gzip,
  chunked` or `chunked, chunked` the whole-read path answers 501 (RFC 9112 6.1 SHOULD) and the sink
  answers 400: `sstart` turns every framing refusal except 413 into its malformed state. D16 lists the
  sink's replies as 204, 400 and 413. Options: (a) keep 400 on the sink; (b) `sink_head` gives None for
  a 501 framing, so tlsweb answers it as the built-in page does (501, close). (b) changes `sink_head`
  and its spec. It matters once the FastCGI handler streams, because it will share the sink's path.
  Recommendation: (b) before FastCGI streams.
