# A log of requests · plan of 25 December 2026

Today tlsweb only adds up: so many requests, so many PHP failures. When a page fails, nobody can see which one, when, or who asked. This plan adds a log, one line for each request, as nginx writes.
D5 of RUNNING-PLAN.md left it for a plan of its own, because it holds visitors' addresses, grows fast and touches every reply.

Status: D1 to D10 accepted on 25 December 2026, as recommended (D4: a file of one's choice). All five phases are built.

## How it would work

A line in `rattle.conf` turns it on and says where: `log /var/log/rattle-web/access.log`. From then on, each reply adds one line to that file, when it is over:

```
203.0.113.7 - - [25/Dec/2026:14:03:11 +0000] "GET /shop/?page=2 HTTP/2.0" 200 18211 "https://www.example.com/" "Mozilla/5.0 (X11; ...)" "www.example.com" 0.182
```

Visitor's address, two empty fields that the form asks for, date, request, status, bytes of content sent, the page the visitor came from, the browser, the site, seconds taken. Up to the browser this is
the "combined" form of nginx and Apache, which most tools for reading logs know. The last two fields are ours.

**Where it goes.** To the file that the `log` line names, as with nginx's `access_log`. A site can name a file of its own. `log stdout` writes to the standard output instead, for who lets Docker or systemd keep it.
The server opens the files at the start, creates those that are missing, readable by its user and group only, and always adds at the end. Several copies can share one file: Linux adds each write whole, so their lines do not mix.
A file that cannot be opened stops the start, with a line that says which.

**Keeping it small.** The server never cuts or removes a log. `logrotate`, which most Linux systems have, renames the file every day or week and sends HUP; the server then opens the path again. nginx does this on USR1, which here writes
the counters. If the new file cannot be opened, the old one stays in use and a line says so. The guide gets a ready `logrotate` file.

**Without holding visitors up.** The lines are gathered and written together, at most 4,096 bytes at a time: when that many wait, otherwise after a second or so, and at once on a signal and at a stop. Before each write the server asks Linux (`poll`, without waiting)
whether there is room. If whoever reads the log is too slow, or the disk is full, lines are lost, and the counters' line says how many. Today a reader that stops can block the server through the counters' line; they go the same way
afterwards, so that known limit goes too.

**What a visitor can put in it.** The address of the page, the browser and the site's name come from the visitor. Everything but plain printable characters, and `"` and `\`, is written as `\x0A`, as nginx does. So nobody
can start a line of their own or end a field early.

## What will be proved

1. A line is one line: exactly one line end, the last byte, and each field a visitor fills stays between its quotes, whatever was sent.
2. A line is made of the request's first line, its site, `Referer` and `User-Agent`, the visitor's address, the status and numbers. No other header can reach it: no cookie, no password sent in `Authorization`. No key either.
3. No write to a log without the question whether there is room, and never more than 4,096 bytes after a yes. That such a write does not wait on the standard output is what Linux says, an assumption.
4. The only files the server ever writes to are the ones that `log` lines name, and only at their end. Without a `log` line, not one byte more is written than today.

Tested, not proved: that every reply has exactly one line, with the status that the visitor got, and that the bytes and the time are right.

## Decisions

| | Question | nginx, Caddy | Recommended |
|---|---|---|---|
| D1 | On or off unless configured? | nginx: on. Caddy: off | **Off, a `log` line turns it on.** It holds visitors' addresses, which privacy law cares about, and it grows without end if nobody limits it. The guide's example has the line |
| D2 | For all sites or one by one? | both: one by one | **Both:** one line at the top for all; a site can have its own file, or `log off` |
| D3 | Which form? | nginx: combined. Caddy: JSON | **Combined, with the site and the time at the end** |
| D4 | Where to? | nginx: a file, `access_log PATH` (its Docker image sends it to the standard output). Caddy: standard error, or a file | **A file whose path you choose, or `log stdout`.** Opened again on HUP, for `logrotate` |
| D5 | When the reader is too slow? | nginx: waits | **Lose lines and count them.** A visitor matters more than a line |
| D6 | When is the line written? | both: when the reply is over | **The same.** Only then are the size and the time known. A page cut in the middle has the bytes that left and the mark `cut` at the end of the line |
| D7 | The part after `?` in the address | both: written | **Written, and `log_query off` leaves it out,** for the browser's `Referer` too. It is needed to find which page failed, but can hold secrets: the link WordPress sends to reset a password has its key there |
| D8 | How long may a line be? | nginx: no limit of its own | **4,096 bytes.** Longer fields are cut and end in `...`; the address of the page comes first. A line must fit in one write (D5) |
| D9 | Requests that never became one, and port80? | nginx: status 400, and port 80 too | **A broken request gets a line, with what could be read. A failed TLS handshake does not.** port80 stays without a log: it only sends visitors to https, where the line is |
| D10 | How much may it cost? | - | **At most 5% more processor time for a small file, measured on the test server.** If it is more, the form is made cheaper before it is merged |

## Phases

1. **The line** (http): the escaping, the date, the form and the cut, with proofs 1 and 2. Nothing uses it yet. **Built:** `http/src/logline.rt`, `http/proofs/Logline.antt` (`nine-parts`, `one-line`, `line-fits`, `other-fields`, `no-query`, `as-sent`).
   Room for the request's line 2,496 bytes, `Referer` 640, the browser 512, the site 256. What a connection keeps of a request until its reply is over is at most 3,922 bytes. The site is written as the visitor asked for it, with its port if there is one.
2. **Writing it** (tlsweb): gathering, asking, writing, counting what is lost; the counters' line goes the same way. `log`, `log_query` and the sites' own files in `rattle.conf`; opening them at the start and again on HUP. Proofs 3 and 4. **Built:** `http/src/logconf.rt` reads the lines,
   `tlsweb/src/logs.rt` opens, asks and writes. Proof 3 is `asked-first`, proof 4 is `configured-logs`, `life-logs`, `no-lines-no-logs` and `no-logs-no-calls` (`tlsweb/proofs/Logs.antt`), with `log-safe` and `no-log`
   (`http/proofs/Logconf.antt`). At most 64 KiB wait for a log, in 16 pieces of whole lines; a line for which there is no place is lost and counted. The lines that HUP writes on stderr ask first too.
3. **HTTP/1.1**: what a connection must remember of its request until the reply is over: files, redirects, refusals, PHP pages, uploads. **Built:** `http/src/lognote.rt` reads what is kept from the request's head, `tlsweb/src/notes.rt` keeps it in the connection, counts
   what is sent and makes the line when the reply is over. Proved in `tlsweb/proofs/Notes.antt`: `own-lines`, `noted-once`, `one-each`, `no-log-no-note`; tested in `tests/log_lines.py`. A visitor who leaves before any reply has the status 499, as with nginx.
   A connection that ends before its request came whole has no line. A request that ends in the round of the event loop in which it came took 0.000 seconds.
   First measurement on the test server (D10), a 1 KiB file over HTTP/1.1, 7 rounds of each: without a `log` line nothing changes; with one, 155.7 microseconds of processor time became 167.8, 8% more. The limit is 5%. Decided on 25 December 2026: merged as it is, since the log is off by default and not offered yet; it is made cheaper in phase 5, and is not offered before it keeps the limit. Measured with `rigs/php/bench/log.sh`.
4. **HTTP/2**: the same for each of the streams of a connection, up to 100 at a time. The largest part: a stream's status, size and end are known in different places. **Built:** they are read in one place instead, from the frames that leave (`tlsweb/src/streams.rt`), so files, PHP pages and refusals need nothing of their own. The h2 crate tells
   each request that opens (`step`, `Ask`) and reads the status back from the head that it wrote (`first_status`). Proved in `tlsweb/proofs/Flow.antt`: `frame-others`, `frame-own`, `frame-line`, `each-one-line`, `all-told`; in `h2/proofs/Status.antt`: `status-read`. Tested in `tests/log_lines.py`.
   A frame counts when its first byte goes into a record, so for a connection that is lost a line may have up to 32 KiB more than what left. A request that the client gives up before a reply has the status 499. One that the server resets has 400 (malformed), 408 (its content did not come in 30 seconds) or 500; also 500 for an upload to PHP that stops for 10 seconds, although the client is to blame, since the server resets it with INTERNAL_ERROR.
   Streams refused because 100 are open have no line: the client sends them again. Nor has a request whose fields are over 8,192 bytes as they are sent: the connection ends before it is read.
   First measurement (D10), the same file over HTTP/2: without a `log` line nothing changes; with one, 97.8 microseconds became 107.5 (medians of 8 rounds of each), 10% more. It is made cheaper in phase 5 with the rest, and is not offered before it keeps the limit.
5. **Tests, cost and the guide**: a reader that stops, hostile requests, a day with changes and stops; fail2ban and GoAccess on a real log; the cost (D10); how long to keep it. **Built:** `tests/log_day.py` (two copies on one file, renamed and restarted under load, and requests that try to forge a line: one correct line for each whole reply),
   `rigs/log/check.sh` (logrotate, fail2ban and GoAccess on a real log, with the very files of the guide) and the guide itself, `docs/running.md`. Two weeks is the advice for how long to keep it.
   The cost: numbers, dates and copies were made cheaper, and the head of a request is searched once instead of twice. That left HTTP/1.1 between 5 and 7%, most of it the write for each line. So lines now wait for each other:
   they are written once a piece of 4,096 bytes is full, otherwise after a second or so, and at once on a signal and at a stop. This changes what was first planned, a write in every round; nginx does the same if asked to (`buffer`, `flush`).
   Last measurement on the test server, medians of 10 rounds of each: over HTTP/1.1 156.8 microseconds without a `log` line and 155.2 with one, no difference that can be measured; over HTTP/2 92.1 and 94.7, 2.8% more. The limit of 5% is kept.

## Known limits

- A disk that is slow for a moment can hold the server up for that moment, as with nginx: Linux has no "is there room" for files. The question before a write helps for the standard output only.
- A log inside a site's folder could be downloaded by visitors. The start refuses a path that begins with a site's `root`; a link that leads there is not seen.
- Requests on one connection are written in the order they end, and the lines of several copies in the order they are written, so times can be slightly out of order.
- A crash, a kill or a cut of power loses the lines that still wait, those of the last second or so.
- Time is what the server sees: until the last byte was given to Linux, not until it reached the visitor.

## Not in this plan

- Other forms (JSON), choosing the fields, or writing only failures.
- Sending the log elsewhere (syslog).
- The reason why PHP failed: PHP-FPM's own log has it.
