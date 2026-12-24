# Compression · plan of 23 December 2026

Pages, styles and scripts go out compressed with gzip to clients that accept it, over HTTP/1.1 and HTTP/2, held to the standard of the plans before (spec, code proved equal to it, theorems
about the spec, every system call in the order `tlsweb/specs/Lib.antt` allows). The theorem that matters: **what the client unpacks is exactly the file, or exactly what PHP wrote.**

The owner settled O1 to O9 on 2026-12-23, each as recommended.

## What it saves

Sizes and times measured on 2026-12-23 with the proved compressor described below, on one core of the 4-core x86-64 demo server, for pages and files of the WordPress and Joomla test sites (`rigs/php`). Built without the
optimizing compiler setting, as tlsweb is today. "In pieces" is what this plan does (level 2, pieces of 16 KiB, each compressed by itself).

| | Today | In pieces | Time in pieces | As one stream, level 6 |
|---|---|---|---|---|
| a WordPress post page | 115,188 bytes | 22.5 % | 1.0 ms | 17.9 % |
| Joomla's main stylesheet | 253,151 | 20.5 % | 1.8 ms | 15.5 % |
| a large WordPress script (`components.min.js`) | 1,805,380 | 31.3 % | 14.5 ms | 20.6 % |

The slowest single piece took 0.23 ms, so other visitors do not notice a large file being compressed. These figures leave out the CRC-32 and the bytes that join pieces (at most 5 each). Sending less also means encrypting less, which gives some of the time back; phase 5 measures the balance.

What the others do (nginx's documentation and source, Caddy's source, read 2026-12-23):

| | nginx | Caddy | here |
|---|---|---|---|
| Default | off | off | off (O2) |
| Formats | gzip; brotli and zstd by extra modules | gzip and zstd, brotli only from ready-made files | gzip (O1) |
| Types | `text/html` until `gzip_types` adds more | a list of about 30 | a fixed list (O5) |
| Smallest | 20 bytes | 512 bytes | 512 bytes (O5) |
| Level | 1, of 1 to 9 | set per format | 2, can be changed (O4) |
| Ready-made files | `gzip_static` | `precompressed` | no (O3) |
| `Vary: Accept-Encoding` | only with `gzip_vary on` | always | always |
| The file's ETag | made weak | a suffix is added | made weak |
| Pages that hold secrets (BREACH) | a warning in the documentation | nothing found | a rule (O6) |

## The compressor exists already

Rattle's own sources, which we build with, hold a zlib written and proved in Rattle (`examples/zlib`, Apache 2.0). Its contract: a short reference decoder that follows RFC 1951, given the stream `deflate` wrote, returns the input,
whatever comes after. How it looks for repeated text needs no proof, because a match is compared with the input before it is used.

What is missing for a server:

- **It only writes finished streams.** We need a piece that is not the last one. Its block writer already keeps the right invariant (`Decodes false`: blocks so far, more to come), so this is one more way to end: write
  the blocks, then an empty stored block, which ends on a whole byte.
- **The gzip wrapping**: a 10-byte head, CRC-32 and the length at the end (RFC 1952). Rattle's example has zlib's wrapping with Adler-32 instead. No CRC-32 was found in Rattle's tree.
- **Pieces joined**: that pieces written separately decode, one after the other, to the whole.

## Decisions taken here

### Which replies

- **Z1. Syntax.** `compress on`, `compress off` or `compress LEVEL` (1 to 9), once in the default site or a `host` block. `on` is level 2 (O4). Any other value, or a second line in one block, is refused at start with exit code 27.
- **Z2. What the client accepts.** `Accept-Encoding` as RFC 9110 12.5.3 defines it: `gzip` or `x-gzip` with a weight above 0, or `*` when gzip is not named, and `identity` not preferred by a higher weight. No field, or one that cannot be read:
  uncompressed. Never a 406. An HTTP/1.0 client always gets today's reply, since the length is not known before the end.
- **Z3. Files**: a 200 for a file of a listed type and at least 512 bytes (O5). A request with a `Range` field is answered as today, uncompressed, so interrupted downloads can go on.
- **Z4. PHP's replies**: any status that has a body, except 206, when the type is listed and PHP did not
  - compress it itself (any `Content-Encoding`, as with Joomla's own gzip setting),
  - give a `Content-Length` below 512,
  - forbid it with `Cache-Control: no-transform` (a `header` line cannot forbid it: `Cache-Control` lines do not apply to PHP).

  A `Content-Length` from PHP is checked against what PHP sends, as today, and not passed on.
- **Z5. Our own short texts** (errors, refusals, redirects) stay uncompressed. They are below 512 bytes.
- **Z6. HEAD** gets the head a GET would get, without `Content-Length` when the GET would be compressed.

### The fields

- **Z7.** A compressed reply has `Content-Encoding: gzip`, no `Content-Length` and no `Accept-Ranges`. HTTP/1.1 sends it in chunks; HTTP/2 needs nothing new.
- **Z8. `Vary: Accept-Encoding`** on every 200, 206 and 304 of a file that could be compressed, and on every reply of PHP that could be, even when this client gets it uncompressed. Otherwise a shared cache could give compressed bytes to
  a client that cannot read them. When PHP sends a `Vary` of its own, both go out.
- **Z9. A file's ETag becomes weak** when the file is sent compressed: `W/"..."` with the same characters, as in nginx. A strong tag promises the same bytes, and a new version of the server may compress differently. `If-None-Match` is
  already compared weakly, so the browser still gets its 304, with the tag of the reply it would have had.
- **Z10. PHP's ETag** needs more care (O7): WordPress compares the tag of its feeds character by character.

### Pages that hold secrets

- **Z11.** The BREACH attack: another site makes your browser ask for a page again and again with a guess in the address, and watches the length of the encrypted replies. When the page repeats the guess and also holds a secret, a right guess compresses
  better. WordPress and Joomla put form tokens in their pages. Browsers say where a request comes from (`Sec-Fetch-Site`), so the rule is (O6): **a reply from PHP is not compressed when the request carries `Cookie` or `Authorization` and `Sec-Fetch-Site` is there
  and says anything but `same-origin` or `none`.** Without a cookie or a password the page is the one everybody gets. Files are not affected: they hold no visitor's secret.

  What it costs: a visitor with a cookie who follows a link from another site gets that one page uncompressed; its styles and scripts, and the pages after it, are compressed. What it does not stop: old browsers that do not send the field, and an attacker who can already run scripts on the site.
  `Vary` does not name these fields: a cache that keeps either form gives a correct reply to anyone who accepts it.

### How it runs

- **Z12. Separate pieces of at most 16,000 bytes** (O8). Each piece of a file, or of what PHP sent, is compressed by itself. Between pieces the server keeps only the CRC and the length so far, so a compressed download costs some 16 bytes of memory more than today, and nginx's
  buffers per connection are not needed. The working memory is one block for the whole program, given back after each piece.
- **Z13. Nothing is held back.** PHP's bytes are compressed as they are there when the connection has its turn, up to 16,000 at once. A page that PHP sends little by little still arrives little by little; in small pieces it compresses less (27 % in pieces of 4 KiB instead of 23 %).
- **Z14. Slow HTTP/2 clients.** A compressed piece is at most 10 bytes longer than what went in, plus the 18 bytes of the wrapping. So the server takes no more input than the client's window has room for, less these, and never holds compressed bytes that it cannot send.
- **Z15. A file that changes** while it is sent ends as today: the connection or the stream is cut, and the client sees that the reply is not whole. The CRC would show it too.
- **Z16. A site with `compress`** leaves the short road for files, as with a `header` line (3 % to 9 % fewer requests per second for a 1 KB file, ACCESS-PLAN.md K4). A site without it pays nothing.
- **Z17. The source.** The two parts that change, `blocks` and `deflate` (some 9,800 lines, mostly proofs), are copied into this repository with their licence and a note of what changed (O9). So are the parts of two small helpers that they need, `common` and `bytes` (some 1,100 lines): with a statement in each copy that it makes no system call, the server is still proved to make none but its own. The rest is used where it is. The variant with AVX-512 instructions is left out, since not every server has them.

## What gets proved

| Name | Statement |
|---|---|
| the `ensures` of the new code | the code equals the spec: the parser, `Accept-Encoding`, the choice, the fields, CRC-32 |
| `piece` | a piece decodes to its input, wherever it stands in a stream, and is at most 10 bytes longer |
| `joined` | pieces one after the other, then the end, decode to all the inputs one after the other |
| `unzips-file` | headline 1: when a compressed file reply is complete, over both protocols, the reference decoder gives exactly the bytes read from the file, and the CRC and the length are right |
| `unzips-php` | headline 2: the same for what PHP wrote |
| `only-asked` | `Content-Encoding: gzip` goes only to a client that accepts it, and only when the site has `compress` |
| `no-guess` | headline 3: a reply from PHP to a request that falls under Z11 is not compressed |
| `vary-said` | two requests that differ only in `Accept-Encoding` and get different bytes both get `Vary: Accept-Encoding` (files, and PHP given the same output) |
| `never-twice` | what PHP compressed is not compressed again |
| `off-same` | without `compress`: every reply is byte for byte what it was |

The compressor chooses the bytes, so the specs say "some bytes that decode to this", not which. `Reply` in `tlsweb/specs/Upstream.antt` and the file road in `tlsweb/specs/Lib.antt` get one more way to send a piece, tied to its input by `piece`.

Trusted, new: Rattle's reference decoder (about 500 lines of plain code that follow the RFC, tested against zlib by its authors), and our short definition of the gzip wrapping. Not proved: how small the result is, and that the rule of Z11 stops every form of the attack.

## Tests

- `tests/tlsweb_gzip.py` and `tests/h2_gzip.py`, required in `release.sh`. Everything is unpacked by Python's zlib, which is not our code, and compared byte by byte:
  - files of 0, 511, 512, 15,999, 16,000, 16,001 bytes and 14 MB; random bytes, zeros and text; every listed type and some that are not;
  - `Accept-Encoding` in all its forms: weights, `*`, `identity`, two fields, broken ones, none;
  - conditions and ranges with both tags; HEAD; HTTP/1.0; a file that changes or shrinks on the way;
  - PHP: small and large pages, flushed bit by bit, with `Content-Length`, already compressed, 204, 304, 404, 500, stopped half way;
  - Z11: every value of `Sec-Fetch-Site`, with and without a cookie;
  - HTTP/2 windows of 1, 29, 100 and 16,384 bytes; many streams at once.
- The rig with `compress on` on both sites, compared with nginx and `gzip on`: the same content after unpacking, the same fields but for known differences. The browsers go through both sites over both protocols.
- h2spec with and without the line. (The HTTP Garden asks the request parser only, which the line does not touch.)
- One benchmark round on the demo server: requests per second and CPU for a 1 KB file, the post page and the stylesheet, with and without, and the largest delay another visitor sees.

## Negative controls

Each refused by proof: the last-block bit set on a middle piece; the empty block left out; a wrong CRC table entry; the CRC of the compressed bytes; the length of one piece instead of all; `gzip;q=0` accepted; compressed without being asked; `Content-Length` left in;
`Vary` left out of the uncompressed reply or the 304; the tag left strong; a range of a compressed file; PHP's compressed output compressed again; the cookie rule turned round; `same-site` let through; one byte more input than the window allows. Spec controls for each headline.

## Conformance

Rows to write again, because there is now more than one representation: S-197 and S-203 (negotiation, `Vary`), S-260 and S-281 (fields of 206 and 304), S-293 (still no 406), the rows on validators, and "If-Range and content negotiation" and "no `Vary`" in `HTTP-PLAN.md`. New: RFC 1952's rules for a writer.

## Phases

| Phase | What | Size | Done when |
|---|---|---|---|
| 1 (done 2026-12-23) | The compressor in our build: copies, pieces, CRC-32, wrapping | large, in proofs; the risk of this plan | `piece`, `joined`; speed measured again |
| 2 (done 2026-12-23) | Config line, `Accept-Encoding`, the choice, the fields, the cookie rule | medium | the pure part equals its spec, `only-asked`, `no-guess` |
| 3 (done 2026-12-24) | Files over both protocols | medium | `unzips-file`, `vary-said` |
| 4 (done 2026-12-24) | PHP's replies over both protocols | medium | `unzips-php`, `never-twice`, `off-same` |
| 5 (done 2026-12-24) | Controls, conformance, the rig, documentation, benchmark, release check, four green workflows | medium | every control refused, the cost known |

Phase 1 is in [gzip/](../../gzip): `piece` is the contract of `piece` in [gzip/src/lib.rt](../../gzip/src/lib.rt), and `joined` is `unpacks` in [gzip/specs/Joined.antt](../../gzip/specs/Joined.antt). No piece needs to know that it is the last: the end is an empty last block, then the CRC-32 and the length. [tests/gzip_zlib.py](../../tests/gzip_zlib.py) unpacks the results with zlib. Measured again on the same machine at level 2 with everything included, best of 40 runs: the WordPress post page 115,188 bytes to 22.2 % in 0.9 ms, the Joomla stylesheet 253,151 to 20.6 % in 2.1 ms, components.min.js 1,805,380 to 31.4 % in 18.0 ms.

Phase 2 is in [http/src/zip.rt](../../http/src/zip.rt), equal to [http/specs/Zip.antt](../../http/specs/Zip.antt); `only-asked`, `no-guess`, `vary-said`, `never-twice` and `off-same` are proved there about those rules ([http/proofs/Zip.antt](../../http/proofs/Zip.antt)), and phases 3 and 4 carry them to the replies. [tests/zip_rules.py](../../tests/zip_rules.py) compares the rules with a second reading of them, some 10,500 questions. Settled on the way:

- `*` also gives `identity` its weight when that is not named (RFC 9110 12.5.3), so `gzip;q=0.5, *` gets the bytes as they are. A coding named twice has its lower weight.
- A 205 has no content and is not compressed.
- PHP's weak tags get a mark of their own, `W/"x"` as `W/"x-wgz"`, so that PHP is told exactly its own tag again; proved as `own-again`. `If-None-Match` is translated only when it is one tag, as browsers send it; a list goes to PHP as it is, and the page is sent whole.
- PHP's 304 to a translated tag carries the marked tag and `Vary`.

Phase 3: a piece read is turned into what goes out in [tlsweb/src/gz.rt](../../tlsweb/src/gz.rt); the replies' heads are `zip_head` and `zip_resp` in [http/src/zip.rt](../../http/src/zip.rt); the windows are in [h2/src/serve.rt](../../h2/src/serve.rt). `unzips-file` is `unzips-file1` (HTTP/1.1) and `unzips-file2` (HTTP/2) in [tlsweb/proofs/Zipped.antt](../../tlsweb/proofs/Zipped.antt): once the last chunk or END_STREAM went out, the reference decoder gives exactly the bytes read, as many as the file had when it was opened; a reply cut short has neither, so that a client knows. For HTTP/2 this needs that nothing but its own pieces moves a file on, whatever the client sends and other streams do ([h2/specs/FileKeep.antt](../../h2/specs/FileKeep.antt)). `vary-said` is `vary-resp` in [http/proofs/Zip.antt](../../http/proofs/Zip.antt), for two requests that the site answers alike without `compress`. [tests/tlsweb_gzip.py](../../tests/tlsweb_gzip.py) and [tests/h2_gzip.py](../../tests/h2_gzip.py) unpack every reply with zlib. Settled on the way:

- A piece is what one read gives today: 16,384 bytes over HTTP/1.1, and 16,356 over HTTP/2, so that with the 28 bytes of Z14 it fits a frame. (O8 said some 16,000.)
- A file goes out as it is on an HTTP/2 stream whose window is below 1,024 bytes when the reply begins. A compressed piece needs a window of 29 bytes or more, and a client with a tiny one might wait for the window to empty before it opens it again: both would wait for ever. No browser has such a window.

Phase 4: the rules are asked once, with the request ([`flags` in tlsweb/src/plan.rt](../../tlsweb/src/plan.rt)), and again when PHP's head is there ([tlsweb/src/php.rt](../../tlsweb/src/php.rt)); both protocols share that code. `unzips-php` is `unzips-php1` (HTTP/1.1) and `unzips-php2` (HTTP/2) in [tlsweb/proofs/ZipPhp.antt](../../tlsweb/proofs/ZipPhp.antt): once last-chunk or END_STREAM went out, the reference decoder gives exactly the body bytes of FPM's records, and FPM ended the request normally. There too: `rules-php` (`only-asked`, `no-guess` and `never-twice`, tied by `to-asked` and `to-asked2` to the request that is answered), `vary-php` and `off-same-php`. [tests/php_gzip_cases.py](../../tests/php_gzip_cases.py) asks a real PHP-FPM over both protocols and unpacks with zlib; it found that no HTTP/2 request counted as one that may have gzip. Settled on the way:

- A piece is what one record of FPM holds, cut at 16,384 bytes. What PHP flushes goes out at once. Records are not put together: a page of 100,000 one-byte records takes 4 times the CPU time it takes uncompressed, and grows to 7 bytes for each.
- Compressed bytes wait for an HTTP/2 window as uncompressed ones do, at most one piece of them, so nothing has to be left uncompressed for a small window (Z14 is about files).
- PHP's `Content-Length` is still checked against what it sends, and a page that is too short or too long is cut.
- HEAD gets the fields of the GET.

Phase 5: WordPress and Joomla behind tlsweb with `compress on`, compared with nginx and `gzip on` ([rigs/php](../../rigs/php/README.md)): 194 requests over each protocol, with and without `Accept-Encoding`. After unpacking, every page and file is the same as nginx's; what differs in the fields is in [known.py](../../rigs/php/known.py) with its reason. A Chromium went through both sites over both protocols: every step passes, and some 1,310 of 1,360 text replies came compressed. The checklist has the rows of RFC 9110 written again and those of RFC 1952 ([conformance/requirements.md](../../conformance/requirements.md)). Settled on the way:

- `application/vnd.api+json`, in which Joomla's API answers, is one of the types (O5 says JSON). The comparison found that it was missing.
- nginx compresses only replies of status 200, 403 and 404. Here PHP's replies of every status are, so an empty redirect of PHP grows by the 20 bytes of an empty gzip file.
- WordPress's feeds keep their 304 (O7). Behind nginx they are sent whole each time, because WordPress does not know the tag that nginx made weak.

What it costs, on the 4-core demo server, 2026-12-24 ([rigs/php/bench/gzip.sh](../../rigs/php/bench/gzip.sh)): one core for the server, one worker, 10 requests at a time, files only. CPU time per request over HTTP/1.1 and HTTP/2, in ms, and the bytes sent:

| | without | `compress on` | nginx, level 2 |
|---|---|---|---|
| 1 KB of HTML | 0.17 / 0.12, 1,024 bytes | 0.22 / 0.13, 433 bytes | 0.09 / 0.08, 428 bytes |
| a WordPress post page | 5.5 / 5.3, 115,188 | 3.4 / 2.9, 25,994 | 2.2 / 2.2, 24,035 |
| Joomla's main stylesheet | 11.4 / 12.0, 253,151 | 6.6 / 6.1, 51,850 | 4.6 / 4.8, 48,010 |
| `components.min.js` | 82.6 / 86.9, 1,805,380 | 62.2 / 54.1, 564,617 | 40.6 / 38.6, 443,102 |

So the line saves CPU time as well for all but the smallest files: there is a quarter to a third as much to encrypt, and that saves more than compressing costs. The page and the stylesheet go out 1.6 to 2 times as often per second as without it. Another visitor who asks for a small file while four others download the large script waits about as long with the line as without: at most 220 to 250 ms for 99 % of the requests on that day, and some 9 ms since a turn has a limit (below).

**The limit of a turn (hardening round, 2026-12-24).** The server has one thread, so a connection whose client reads as fast as the server writes could keep it until the socket was full, 1 to 4 MB later. Now a connection gives way after two records of a file or of a finished reply (`TURN` and `more` in [tlsweb/src/main.rt](../../tlsweb/src/main.rt)) and goes on in its next turn, which comes at once after the others'. Measured as above: 99 % of the other visitor's requests below 9 ms instead of 220 to 250 (nginx: 104 to 120), half of them below 5 ms instead of 0.3 (they now share each round with the downloads instead of finding long gaps between them), and the same throughput. A request to PHP moves at most 32 steps per turn instead of 256 (`STEPS`). At the deadline of a connection there is no such limit: its last turn goes on until the socket takes nothing (`settle`). Proved: a pause is told from a full socket, nothing is left unsent at one, and it never counts as the end of a connection. Tested, not proved: how long others wait (`tests/tlsweb_turns.py` counts the replies another visitor gets beside a large download).

Phases 1 and 2 touch different files and can run at the same time. If `joined` turns out much harder than it looks, phase 1 stops and says so before anything is built on it.

## Decisions of the owner

| | Question | Recommended | Otherwise |
|---|---|---|---|
| O1 | Which formats? | gzip only. Every browser reads it, and the proved compressor exists | brotli or zstd too: usually smaller, but each needs its own compressor and proofs |
| O2 | On without asking? | off, as in nginx and Caddy; `docs/config.md` shows `compress on` in its examples for WordPress and Joomla | on by default: every site changes with an update |
| O3 | Compress at each request, or keep results? | at each request, as nginx does with `gzip on` | ready-made `style.css.gz` beside the file: no cost per request, but after an update of WordPress an old one would still be sent; or keep results in memory: worth a plan of its own if the benchmark asks for it |
| O4 | How hard to try? | level 2, and a site can write 1 to 9. Level 1 was 20 % to 50 % faster and 1 to 1.3 points larger; level 6 took 2.5 to 3.2 times as long for 1.2 to 2.3 points | a fixed level |
| O5 | What is compressed? | HTML, CSS, JavaScript, JSON, XML (feeds too), SVG, plain text, CSV, subtitles, web manifests, WebAssembly, TTF, OTF, EOT and ICO, from 512 bytes. Not images, video, archives, WOFF: they are compressed already. Not `text/event-stream` | a list in the config, as nginx has |
| O6 | Pages that hold secrets? | the rule of Z11 | compress all, as nginx and Caddy do unless told otherwise; or never compress PHP's replies to a request with a cookie: safest, but logged-in users get nothing |
| O7 | PHP's own ETag? | sent as `W/"...-gz"`, and when the browser sends that back, PHP gets its own tag, so WordPress feeds keep their 304 | made weak only, as nginx: feeds are then sent whole each time |
| O8 | Separate pieces? | yes: nothing to keep per visitor, simpler proofs. At the same level that costs about 1 point on the page and the stylesheet above, 7 on the large script | pieces that look back at the one before: smaller, but up to 32 KiB kept per download and harder proofs. Can come later without changing anything a visitor sees |
| O9 | Copy Rattle's two parts? | yes, with licence and notice, as `THIRD_PARTY.md` does for others | wait for Rattle to offer pieces itself: unknown when |

## Not covered

Compressed request bodies (a `Content-Encoding` on an upload goes to PHP as it is, as today), compression of `port80`'s short replies, and settings per folder (a script can already refuse with `no-transform`).
