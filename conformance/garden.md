# HTTP Garden run

The run below is the first, one-off one (2026-12-20). Garden now runs in CI on a fixed corpus, against
an echo that follows tlsweb's HTTP/1.1 path: see `docs/garden.md`. The echo described here has since
changed (keep-alive, the streaming sink, 100 Continue).

Run on 2026-12-20, branch `test/garden`. HTTP Garden is a differential suite: it sends the same bytes to several servers, each answering with how it parsed them, and it compares the answers.

## What ran

- **Garden:** github.com/narfindustries/http-garden at `b417e806` (2026-05-27), GPL-3. It is not vendored: it was cloned and built outside the repo, and `conformance/garden_run.py` (ours) imports its `tools/` at run time.
- **Our server:** `garden/`, a separate echo binary (`tools/garden.sh` builds it, all goals proved, copies it to `out/garden`; sha256 `9e1174d0d3f9d76f...`). It reads with the web server's proved reader (`http::reader`, `http::advance`), takes the reply `http::answer` would send, and if that reply is a refusal (400, 413, 414, 421, 431, 505, or a 501 from framing) sends it unchanged. Otherwise it answers 200 with Garden's JSON: method, target, version, the fields from `parse_head`, and the body framed by `framing` (Content-Length bytes, or chunk data decoded with the proved `cstep` scanner). The writer functions are `#[total]` and proved total; their output has no proof. One request per connection, port 8080, never deployed.
- **References, built from source by Garden:** nginx `d4420528`, gunicorn `9bc5891b`, Go net/http (go_stdlib) `9da73fb7`, hyper `cad38b7b`, each with Garden's quirks file.
- **Inputs:** the 76 payloads of Garden's `TROPHIES.md` (bugs Garden found in other servers), then 3000 mutants from Garden's own mutator (`mutations.mutate`, 1 to 3 mutations each, seed 20261220) over those payloads and five plain requests. Each payload was compared between us and each reference with Garden's `categorize_discrepancy`, with our persistence quirk set (only the first request of a stream is compared).
- **Raw results:** `logs/garden-corpus.jsonl`, `logs/garden-fuzz.jsonl` (not in git).

To run again: build Garden's images (`docker compose build nginx gunicorn go_stdlib hyper` in its checkout, after its `http-garden-soil` image), start them with `docker compose -p http-garden up -d`, run `out/garden` in any container whose IP the host can reach, then
`python3 conformance/garden_run.py GARDEN_DIR ECHO_IP out.jsonl --refs nginx,gunicorn,go_stdlib,hyper --fuzz 3000` (Python with `docker`, `pyyaml`, `tqdm`).

## Numbers

3076 payloads, 4 comparisons each: 11297 agree, 583 both refuse with different codes, 370 one refuses and the other accepts, 48 one answers and the other does not, 6 both accept with different readings.

No payload was accepted by us and read differently (other method, target, framing or body) by a reference that also accepted it. The 6 "different readings" are all on the reference's side: nginx drops field names with `_`, `+` or `$` and lower-cases Host, gunicorn drops field names that contain `_`, Go drops an empty Host field.

## Our bugs

1. **A head that never ends gets no reply** (fixed on branch http/head-end, see below). Our reader decides only once it has the whole head (the first CRLFCRLF), at 8192 bytes, or at end of input. A head with bare LF line ends, a stray CR, or garbage never contains CRLFCRLF, so the server keeps reading until its receive timeout and then closes without sending anything. Smoke tests see a 400 only because they half-close their side. Failing request (Garden transducer bug 16): `GET / HTTP/1.1\nHost: whatever\nConnection: close\n\n`. Others seen: `GET / HTTP/1.1\r\nHost: whatever\r\nHeader: va\rlue\r\r\n`, `GET ! HTTP/1.1\r\r\n`. We sent no reply to 171 of the 3076 payloads; for 143 of them at least one reference answered, usually 400 at once. Garden scores "no answer" against an error as agreement, so this only shows in the raw readings. Nothing is accepted, so it is not a smuggling risk, but RFC 9112 2.2 (M-009) asks for a 400, and the client waits 3 s (web) for a close. Seen on the echo binary; web and tlsweb use the same reader and `receive` loop, so they are expected to behave the same (not run against them). Not fixed here: the reader's state and its proofs (`rstate`, `reader-step`) have to learn to stop at the first byte that no valid head can contain. Filed in HTTP-PLAN.md.

### Fix (branch http/head-end)

The reader now stops at the first byte no valid head can hold at that point (a bare LF, a CR not followed by LF, a control byte other than HTAB, or DEL) and the server answers 400 at once; `head-dead` proves such a head never parses, whatever follows. Garden's references were not rerun (Garden's checkout was gone); instead the 3076 saved payloads were replayed against the new `out/garden` alone, sending without half-closing and waiting 0.3 s like Garden: no answer for 41 (was 171); the 130 others now get 400, and none that got an answer before lost it. The 41 left: 17 bodies shorter than their Content-Length (waiting is right) and 24 heads cut short. Some of those 24 are already invalid by the grammar (`GET \x95/`, a line `:`) and only a line-level check could refuse them before the head ends; the rest could still become valid requests.

Line-level follow-up (branch http/line-early): the reader also checks each completed head line when its CRLF arrives (`request_line`, then `field_line`; `line-dead` proves a refused line never belongs to a valid head) and answers 400 at once. The same 3076 payloads replayed the same way (no half-close, 0.3 s; the replay script gives 41 on the previous binary, as before): no answer for 31; the 10 others now get 400, and no other reply changed. The 31 left: 17 bodies shorter than their Content-Length and 14 heads cut off inside a line. Twelve of the 14 are the start of a valid request (`GET / H`, `GET / HTTP/1.1\r\na:b`). Two are already invalid inside the unfinished line (`POST /  HTTP/1.1\r`, `GET / HGET / H`): a check made when a line ends cannot see them.

## Deliberate strictness (plan choices and RFC MUSTs)

| What we refuse | We answer | References | Why |
|---|---|---|---|
| Bare LF in the head, once it ends (`Useless:\n\n`) | 400 | nginx, Go, hyper accept | Plan: reject bare LF (9112 2.2 allows either) |
| Two `Transfer-Encoding` fields | 400 | Go 501, hyper accepts | Plan: one TE field |
| `Transfer-Encoding` with `Content-Length` | 400 | Go, hyper accept (TE wins) | Plan: never both (9112 6.1 allows rejecting) |
| A coding list not ending in `chunked` (`blegh`, `\xa0chunked\xa0`, `\xffchunked\xff`) | 400 | nginx, gunicorn, Go 501 | 9112 6.3 rule 4: MUST 400 |
| `Transfer-Encoding` in HTTP/1.0 | 400 | gunicorn, Go accept | Plan: TE in 1.0 is 400 |
| Version not `HTTP/` DIGIT `.` DIGIT (`HTTP/4294967295.255`, `HTTP/11`) | 400 | nginx 505 | Grammar (9112 2.3) |
| `PRI * HTTP/2.0` (the HTTP/2 preface) | 505 | nginx, gunicorn 400; Go reads it as an HTTP/1 request | Both refuse; 505 names the version |
| Non-token bytes in a field name (`\x85`), a field line without a colon | 400 | nginx accepts | Grammar; nginx's acceptance is Garden server bug 20 |
| Missing, repeated or invalid Host in HTTP/1.1 | 400 | gunicorn, hyper accept a missing one | 9112 3.2: MUST 400 |
| Bytes outside the grammar in a chunk extension (`2;\xecbc=123`, `1;\x00abc`) | 400 | all four accept and decode the same body | Plan: chunk-ext parsed by its grammar |
| Non-ASCII byte in the target (`/\x97login`) | 400 | nginx, Go accept | Grammar (9112 3.2) |

The 501 against 400 rows are not parsing disagreements: everyone refuses.

## What we accept and some reference refuses

| What | Us | References | Classification |
|---|---|---|---|
| `Transfer-Encoding: ,chunked` alone | chunked, as hyper | nginx, gunicorn, Go 501 | Theirs stricter; 9110 5.6.1.2 says to ignore empty list elements |
| Short or non-letter methods (`GE`, `GiT`, `*`, `7OST`) | any token | nginx, gunicorn 400 | Their choice (Garden quirk "requires alphabetical method"); 9110 9.1: method = token |
| Empty lines before the request line | skipped | gunicorn, Go 400 | 9112 2.2 SHOULD ignore at least one |
| Empty `Host:` | accepted | nginx 400 | 9110 7.2 allows an empty Host |
| A complete request where a reference gave no answer within Garden's 0.05 s | answered | gunicorn 12, nginx 8, hyper 5 | Their timeout in the harness; our reading equals the others' |

## Limits of this run

- One request per connection: pipelined and keep-alive streams are compared on their first request only (tlsweb keeps connections open; this binary does not).
- Four references, no proxies (Garden's transducers test forwarding, which we do not do), no HTTP/0.9 or HTTP/2.
- The references run with Garden's 0.05 s read timeout, so a slow reference sometimes counts as "no answer".
