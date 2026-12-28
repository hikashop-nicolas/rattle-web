# HTTP Garden differential

HTTP Garden (github.com/narfindustries/http-garden, GPL-3, not vendored) sends the same bytes to several
HTTP servers, each built to answer with how it parsed the request, and compares the answers. The
workflow `.github/workflows/garden.yml` runs it on GitHub against tlsweb's HTTP/1.1 parser. It is our
check that the parser's grammar and framing match what other servers read. Proofs show that the code
matches the spec. They cannot show that the spec matches the RFC and the rest of the web.

## What runs

- **Ours:** `garden/`, an echo binary over plain TCP, never deployed (`tools/garden.sh` builds it with all
  goals proved). It follows tlsweb's HTTP/1.1 path with the same `http` functions. It reads with the
  proved reader (`http::advance`) as tlsweb's `absorb` does, sends 100 (Continue) when `http::cont`
  says the head waits for it, and streams `POST`/`PUT /.rattle/sink` through `sink_head`, `sstart` and
  `bfeed` under `STREAM_MAX`, as the test sink does. Every other request is read whole and answered
  as `http::reply` decides. A refusal (400, 413, 414, 417, 421, 431, 505, or 501 from framing) is sent
  unchanged. Otherwise the reply is Garden's JSON: the fields from `parse_head` and the content from
  `content_bytes`, or the sink's decoded bytes. The connection stays open while `reply` keeps it, and
  the sink always closes. One echo-only choice: the echo names its one site after the request's own
  Host, lower-cased, so host routing (421) never answers in place of the parser.
- **References:** Garden's images, built from source at Garden commit `b417e806` with Garden's quirks
  file: nginx, Apache httpd, Go net/http (`go_stdlib`), hyper and gunicorn. nginx and Apache answer
  through PHP-FPM, the way a FastCGI site of ours will.
- **Corpus:** `conformance/garden-corpus.tsv`, 142 fixed requests. A case flagged `sink` also runs
  against the sink path, which makes 214 cases. They cover request smuggling (Content-Length and
  Transfer-Encoding conflicts, pipelines behind a body), duplicate and listed Content-Length, signs,
  huge values and values that wrap 2^64, Transfer-Encoding lists and spellings, chunk sizes,
  extensions and trailers, bare LF and CR, obs-fold, odd whitespace, control bytes, request-line forms,
  Host oddities, Expect, and keep-alive. Garden's own `TROPHIES.md` and its mutator ran once on
  2026-12-20 (`conformance/garden.md`). They are not part of this fixed run.
- **Comparison:** `conformance/garden_diff.py` compares our reading with each reference's
  (`diff.categorize_discrepancy`, whole streams, so a pipelined second request counts). Interim
  responses (100) are cut before parsing, because Garden's parser would read a 100 without a length to
  the end of the stream. Timeouts are 0.5 s, because the references are ASan builds on shared runners.
  Our echo waits 3 s for the rest of a request before it answers 400: well over the 0.5 s, so that a
  runner that stalls for a moment still records silence.
  Each discrepancy is looked up in `conformance/garden-known.tsv` by case, reference, our reading and
  theirs. The job fails on one it does not find. Outputs are in the artifact `garden-<sha>`
  (`report.md`, `discrepancies.tsv`, every reading in `readings.jsonl`) and in the run's summary.

A reading is a status code, or `req:N` for an echoed request with N bytes of content, joined by `+`
for a stream (`req:5+req:0` is two requests).

## When it runs, and its cost

Every push to `main`, and every branch push that changes `http/`, `garden/`, `garden.sh`, the Garden
files under `conformance/` or this workflow against `main`. It also runs on demand:
`gh workflow run garden.yml --ref BRANCH`. A `scope` job of a few seconds decides. Other branches skip
the job.

Wall-clock times of the first runs (2026-12-22, ubuntu-24.04 runners; not benchmarks):

| Step | Cache hit (usual) | Cache miss (new Garden commit or list of references) |
|---|---|---|
| Toolchain restore (`.github/actions/toolchain`, rw-dev) | about 2 min | the same (it shares `release.yml`'s cache) |
| Reference images | 2.5 min: 2.6 GB from the cache, then `docker load` | 6 min to build all five from source in parallel, plus the save |
| Echo (`tools/garden.sh`, all goals proved) | 1 min | 1 min |
| Start and wait for the servers | 1 min | 1 min |
| Corpus (214 cases, 0.5 s timeouts, 6 servers) | 4 min | 4 min |
| Whole job | about 11 min | about 17 min |

The image cache takes 2.6 GB of the repository's 10 GB cache, next to the toolchain's 2.4 GB. The
first run on a new Garden commit saves it. A branch sees only its own cache and `main`'s, so other
branches restore it once `main` has run the job.

## Triaging a new discrepancy

1. Find the case in `report.md` and read both readings in `readings.jsonl`. A run on the Mac works the
   same way (Garden's checkout, `docker compose -p http-garden up -d`, `out/garden` in a container on
   `http-garden_default` with the label `com.docker.compose.service=rattle-echo`, and the script run
   from a container on that network).
2. Ours is wrong: fix the parser, with its proofs and controls as usual. The row disappears.
3. Ours is a deliberate choice, or the reference's quirk: add the row to `garden-known.tsv` with an id
   from the table below, or a new id described here.
4. A change of behaviour that is a judgement call is not made here. It goes into the plan as an open
   decision for the owner, and the row gets an `O` id until the owner decides (G1 and G2 below went
   that way).

### A known flake

`chunk-size-huge` failed once, on 2026-12-22, and passed on the next run of the same server code: our reading was a
400 where it is otherwise empty. `expect-100-head-only` had flipped the same way once before. The likely cause is
in the harness: we answer and close while Garden still sends, and whether it sees the reply is a race. Run the
job again; if one case keeps failing, it is a discrepancy to triage.

## The discrepancies, triaged

Run of 2026-12-22 on `http/garden-g1g2`: 214 cases, five references, 265 discrepancies (278
before G1 and G2), all triaged. RFC sections are from RFC 9110 (semantics) and RFC 9112 (HTTP/1.1).

### We refuse what some reference accepts (deliberate)

| Id | What | Cases | We | They | Why |
|---|---|---|---|---|---|
| S1 | Bare LF line ends in the head | `bare-lf-head`, `bare-lf-mixed`, `ws-leading-lf` | 400 | nginx, Go, hyper accept | 9112 2.2 lets a recipient accept a bare LF. The plan chose CRLF only (`head-dead`) |
| S2 | obs-fold in a field or a trailer | `obs-fold`, `obs-fold-tab`, `te-obs-fold`, `chunk-trailer-fold` | 400 | Go and Apache unfold (nginx too, in trailers) | 9112 5.2: a server MUST reject with 400 or replace each fold with SP. We reject |
| S3 | A chunk line outside the chunk-ext grammar: `5;`, a NUL in the extension, a space after the size | `chunk-ext-bare-semicolon`, `chunk-ext-nul`, `chunk-size-space` | 400 | every reference accepts the NUL; nginx, Apache, Go and hyper accept `5;` and the space (gunicorn refuses them) | 9112 7.1.1: `chunk-ext = *( BWS ";" BWS chunk-ext-name [ BWS "=" BWS chunk-ext-val ] )`. A name is required, and BWS comes only before `;` |
| S4 | Transfer-Encoding with Content-Length | `te-and-cl`, `te-and-cl-after`, `te-and-cl-zero` | 400 | Apache, Go and hyper drop Content-Length and read chunked | 9112 6.1: a server MAY reject such a request. It is the classic smuggling vector |
| S5 | Two Transfer-Encoding fields, or Transfer-Encoding in HTTP/1.0 | `te-dup`, `te-dup-identity`, `te-http10` | 400 | Go 501 for two fields and accepts TE in 1.0; Apache and hyper accept two fields; Apache decodes chunked in 1.0 | Plan: one TE field, none in 1.0 (9112 6.1 lets a 1.0 message with TE be treated as faulty) |
| S6 | A coding list whose last coding is not `chunked` | `te-identity`, `te-quoted`, `te-xchunked`, `te-vtab`, `te-chunked-gzip` | 400 | nginx, Go, gunicorn 501 (gunicorn reads `identity` as no body) | 9112 6.3 rule 4: for a request, the server MUST answer 400 and close. Everyone refuses |
| S7 | `chunked` last, after other codings (`gzip, chunked`, `chunked, chunked`), on both paths (G2) | `te-gzip-chunked`, `te-chunked-twice` (and `@sink`) | 501 | Apache and hyper ignore the other codings and accept; gunicorn 400 for `chunked, chunked`, accepts `gzip, chunked` | 9112 6.1: SHOULD 501 for a coding the server does not understand. 9112 7: chunked is applied once. nginx and Go agree with us |
| S8 | Invalid or repeated Host | `host-bad-port`, `host-dup`, `host-dup-same`, `host-ipv6-unbracketed`, `host-list`, `host-slash`, `host-space`, `host-userinfo` | 400 | gunicorn, hyper (and Go for some) accept | 9112 3.2: MUST 400 for more than one Host line or an invalid value. 9110 7.2: `uri-host [ ":" port ]` |
| S9 | Bytes outside the field grammar: DEL or VT in a value, a non-token name | `ctl-del-value`, `ws-vtab-value`, `name-nontoken` | 400 | nginx accepts | 9110 5.5 field-vchar, 5.1 token. nginx's leniency is Garden's known nginx behaviour |
| S10 | Request lines outside the grammar | `ws-double-space-line`, `ws-trailing-space-line`, `line-version-two-digits`, `line-target-hash`, `line-target-nonascii`, `line-target-relative`, `line-asterisk-get` | 400 | nginx accepts most; Apache and Go accept a non-ASCII target; Go and hyper accept `GET *`; hyper accepts `GET a`; all accept `#` | 9112 3: single SP; 9112 2.3: `HTTP/` DIGIT `.` DIGIT; 9112 3.2: the four target forms, no fragment, asterisk only for OPTIONS. A lenient parse on whitespace is a MAY |
| S11 | An expectation other than 100-continue | `expect-unknown`, `expect-100-params` | 417 | nginx and hyper ignore it; gunicorn and Go answer 417 as we do | 9110 10.1.1: MAY 417 for a member other than 100-continue. `100-continue;a=b` is not in the grammar |
| S12 | A Content-Length too large, or one that wraps 2^64 | `cl-huge`, `cl-wraps-2-64` | 413 | nginx, Apache, Go, hyper 400 | Both refuse. Ours is the cap's code (9110 15.5.14). Nothing reads a wrapped value |
| S13 | No second request after the sink, or after HTTP/1.0 `keep-alive` | `*-then-get@sink`, `conn-http10-keepalive` | first request only | the references answer both | Plan: the sink always closes (D16, D18), and tlsweb keeps only HTTP/1.1 connections (9112 9.3; keep-alive in 1.0 is optional, 9112 C.2.2). Nothing is read past the first request |
| S14 | The HTTP/2 preface, and HTTP/2.0 on HTTP/1.1 | `line-h2-preface`, `line-version-20` | 505 | nginx, Apache, gunicorn, hyper 400; Go reads the preface as a request | Everyone refuses except Go. 505 names the version (9110 15.6.6) |

### We accept what some reference refuses (deliberate)

| Id | What | Cases | They | Why we accept |
|---|---|---|---|---|
| L1 | Identical Content-Length repeated or listed (`5, 5`) | `cl-dup-same`, `cl-list-same` | nginx, Apache and gunicorn 400 (Go and hyper too for a list) | 9110 8.6: a recipient MAY accept identical values. Proved (`cl_value`, BODIES-PLAN D2): any other list is 400 |
| L2 | `Transfer-Encoding: ,chunked` | `te-leading-comma` | nginx, gunicorn, Go 501 | 9110 5.6.1.2: empty list elements are ignored |
| L3 | Empty lines before the request line | `ws-leading-crlf`, `ws-two-leading-crlf` | gunicorn, Go 400 | 9112 2.2: SHOULD ignore at least one |
| L4 | OWS where the grammar has it: around a chunk extension's `;` and `=`, a tab around Content-Length | `chunk-ext-ows`, `cl-tabs` | Go 400 (extension), nginx 400 (tab) | 9112 7.1.1 BWS; 9110 5.5 OWS includes HTAB |
| L5 | `HTTP/1.2` | `line-version-12` | hyper 400 | 9110 2.5: a higher minor version is answered as the highest one supported |
| L6 | Methods that are tokens but not upper-case letters; `OPTIONS *` | `line-lower-method`, `line-symbol-method`, `line-asterisk` | nginx, gunicorn 400 (nginx also refuses `OPTIONS *`; Go gives no reply) | 9110 9.1: method = token, case-sensitive; 9112 3.2.4 asterisk-form |
| L7 | Content-Length in a trailer | `chunk-trailer-cl` | gunicorn 400 | 9110 6.5.1: framing fields are not used from trailers. We ignore it. The content is the 5 chunked bytes, as nginx, Go and hyper read it |
| L8 | Empty Host | `host-empty` | nginx and Apache 400; Go drops the field | 9112 3.2: an empty Host when the target has no authority. Known from the first run |
| L9 | Host with an empty port, `a:` | `host-empty-port` | Apache 400 (nginx drops the colon, R2) | 9110 7.2 `uri-host [ ":" port ]` with RFC 3986 3.2.3 `port = *DIGIT`: an empty port is valid |
| L10 | Expect read as a list (G1): 100-continue on two lines, or an empty `Expect:` | `expect-100-dup`, `expect-empty` | two lines: nginx 400 (Apache sends nothing, R4). Empty: gunicorn 417. Go and hyper accept both, Apache an empty one | 9110 10.1.1: 417 is for a member other than 100-continue; 5.3: field lines combine into one list; 5.6.1.2: empty members are ignored |

### Reference quirks

| Id | What | Cases |
|---|---|---|
| R1 | A reference accepts bytes outside the grammar that we and the others refuse: nginx with a trailer line without a colon, gunicorn with an LF inside a chunk extension | `chunk-trailer-bad`, `chunk-ext-lf` |
| R2 | A reference rewrites what it passes on, so the echoed request differs though the framing agrees. nginx lower-cases Host, cuts `:` and a final dot, keeps trailing whitespace in values, drops names with `_`, and passes an absolute-form target's authority as Host. Apache also drops names with `_` and takes Host from the target. nginx and gunicorn pass only the path of an absolute-form target, gunicorn drops names with `_`, and Go drops an empty Host | `host-upper`, `host-empty-port`, `host-trailing-dot`, `ws-value-trailing`, `name-underscore`, `line-absolute-form`, `line-absolute-other-host` |
| R3 | CONNECT: nginx 405, gunicorn and Go rewrite the target, hyper sends nothing. We echo `a:443` (authority-form, 9112 3.2.3) | `line-connect` |
| R4 | Apache sends nothing within the timeout for `OPTIONS *`, for `HTTP/1.2` and for 100-continue on two Expect lines (its PHP backend has no script for `*`; the others go unanswered). Garden counts silence against a refusal as agreement, so the third showed only once we accepted it (G1) | `line-asterisk`, `line-version-12`, `expect-100-dup` |

### Decided by the owner (BODIES-PLAN.md G1 and G2, 2026-12-22)

The first run left two open decisions. The owner took both recommendations, done on branch
`http/garden-g1g2`. Their rows left the table where we now read as the references do.

- **G1 (was O1):** Expect is read as one list (RFC 9110 10.1.1, 5.6.1.2). 417 is only for a member
  other than 100-continue. Two `100-continue` lines and an empty `Expect:` are now accepted, as
  most references do. The servers that still differ are under L10.
- **G2 (was O2):** a coding list the server does not implement is no longer the sink's. The sink
  path answers 501 and closes, as the whole-read path does. Its rows are now S7's.

No discrepancy is a reading in which we and a reference both accept a request and frame it differently.
That would be the smuggling case: other content, or another place where the next request starts. Every
accept/accept difference is R2 or R3, where the reference changes a field or the target it passes on.
