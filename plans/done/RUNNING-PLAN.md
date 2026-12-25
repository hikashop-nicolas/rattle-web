# Running the server day to day · plan of 24 December 2026

tlsweb can host WordPress and Joomla, but whoever looks after it has little to go by: it says nothing once it runs, it is stopped by force, and a renewed certificate needs a restart.
This plan adds a clean stop, counters, new certificates without a restart, and a guide.

Status: D1 to D10 accepted as recommended on 24 December 2026. What is built is under "Progress".

## Today

| What | What happens now |
|---|---|
| Stopping in Docker | The server ignores the request to stop and goes on serving. After 10 seconds Docker kills it, and what was being sent is cut. Measured: 11 s, exit code 137 |
| Stopping elsewhere (systemd, `docker run --init`) | It ends at once, and what was being sent is cut. Measured: under 1 s, exit code 143 |
| A renewed certificate | Read only at start, so the hook in `docs/config.md` restarts each copy, with one of the two stops above |
| "The site is slow" | No numbers at all: not how many visitors are connected, waiting for PHP or turned away |
| Errors | One line and an exit code when it does not start; nothing after that |
| Instructions | `docs/config.md` explains each line. How to install, update, go back a version, or keep sites apart is spread over plans |

## How it would work

**Signals.** Linux tells a program things by signals: `docker stop` and systemd send TERM, and `docker kill -s HUP` sends HUP. Rattle's library can receive them as something to read, so they become
one more thing that the event loop waits for. No code runs in the middle of other code.

- **TERM or INT: a clean stop.** The server takes the visitors already waiting at its door, closes the door, ends idle connections politely (GOAWAY over HTTP/2, `close_notify`), lets
  requests in progress finish, and exits with code 0. What is not finished after a limit (D2) is cut.
- **USR1: the counters now**, as one line.
- **HUP: the certificates again** (D6).

**Counters.** One line on stderr, where the start's errors go already, so `docker logs` or the systemd journal keeps it. Two kinds of number, for this copy only:

```
tlsweb: open 41, at PHP 6, waiting for PHP 0 | since start: accepted 90211, over the limit per address 12, idle ones ended to make room 0, timed out 310, requests 412877, PHP failed 3
```

**Certificates.** On HUP the server reads every pair and the ticket key again, with the checks of the start. All good: new connections use them, and each open connection keeps what it began with.
Anything wrong: nothing changes, and one line says which site's pair failed.

**The guide**, `docs/running.md`: installing with Docker or systemd; folders and who may read or write them; one PHP-FPM pool and one system user per site, so that a break-in at one site does not reach
the next; how many copies; updating one copy after the other, and going back; renewing certificates; what each counter means and what to do about it; the exit codes; what the proofs do not cover.

## What will be proved

1. Every system call stays in the proved order, with the signals, the stop and the new reads in it.
2. After the stop begins, no new connection is taken once the door is closed, and the program ends within the limit of D2, counted in the server's own clock readings. As today, nothing is claimed about how long a step takes.
3. A reply cut by the stop never looks complete, as for a deadline today.
4. The counters are true: "accepted", "over the limit" and "open" equal what the record of system calls says.
5. The counters' line holds numbers and fixed words only, so nothing of a visitor, a request or a key can be in it.
6. A connection uses one pair from its first byte to its last, a pair the server read and checked. A reload that fails changes nothing.

Each gets a deliberate bug and a line in the proof inventory.

## Decisions

| | Question | nginx, Caddy | Recommended |
|---|---|---|---|
| D1 | What does TERM do? | nginx: stops at once on TERM, cleanly on QUIT | **A clean stop.** TERM is what Docker and systemd send without being told |
| D2 | How long may requests in progress take at a stop? | nginx: no limit unless configured | **30 seconds.** Docker kills after 10 unless told, so the guide starts containers with `--stop-timeout 35` |
| D3 | Where do the counters appear? | nginx: a page (`stub_status`). Caddy: a page on a local port (`/metrics`) | **A line in the log.** With four copies on one port, a page would show a random copy's numbers, and it is one more thing to protect. A page can come later |
| D4 | When is the line written? | - | **On USR1, and every 5 minutes by itself**, so that yesterday's numbers are there when someone asks. About 60 KB a day per copy. A line `counters N` sets the seconds, `counters off` stops it |
| D5 | A log of every request, too? | nginx: on by default. Caddy: only if asked | **Not in this plan.** It holds visitors' addresses, grows fast, and writing it touches every reply. It is useful (tools such as fail2ban read it), so it deserves its own plan |
| D6 | How does the server learn of a new certificate? | nginx: HUP. Caddy: by itself for those it obtains | **HUP**, sent by the renewal hook, which knows when both files are in place |
| D7 | Does HUP read `rattle.conf` again too? | nginx: yes. Caddy: `caddy reload` | **No.** Opening other folders and sites while requests run is a much larger proof. A changed configuration needs a restart, which cuts no one off any more when there are two copies |
| D8 | port80 too? | - | **The clean stop, yes.** It holds no certificates, and its counters would say little |
| D9 | PHP pages: say more when PHP fails? | nginx: an error line per failure | **Only the count.** PHP-FPM's own log has the reason. The guide says where to look |
| D10 | Offer built programs for download? | both: yes | **Yes, on GitHub, once the guide exists:** the two programs of a release with their checksums and evidence. Today everyone must build them. You approve the first one before it is published |

## Phases

1. **The clean stop** (tlsweb and port80): signals, closing the door, ending idle connections, the limit. Useful at once: with it, a certificate change with two copies cuts no one off who finishes in time.
2. **Counters of the table**: open, waiting, accepted, turned away, ended, timed out; the line, USR1 and `counters`.
3. **Counters of requests**: requests answered, PHP failures. Apart, because they reach into the code of each protocol.
4. **Certificates on HUP.** The largest proof: today the specs say that the pair never changes while the server runs, in more than 100 places.
5. **The guide, and tests of a whole day**: an upload, a long download and an HTTP/2 connection while certificates change and the copies restart one by one. Speed before and after on the test server.

If phase 4 turns out too costly, phases 1 to 3 and 5 stand without it.

## Known limits

- **One copy, restarted**: between the old one's closed door and the new one's open door, new visitors are refused. Two copies avoid it; the guide shows how.
- **A visitor who arrives in the instant the door closes** may be refused although other copies are there, because Linux gives each copy its own queue. The server empties its queue first; the
  Linux setting `net.ipv4.tcp_migrate_req=1` closes the rest of the gap.
- **A log that nobody reads**: if whatever collects stderr stops reading, a write there can block the server. One short line every 5 minutes makes that unlikely, not impossible.

## Not in this plan

- A log of every request (D5), a page or graphs for the counters (D3), numbers per site.
- Reading `rattle.conf` again without a restart (D7).
- Obtaining certificates: certbot or lego does that.

## Progress

- Phase 1, the clean stop: built 24 December 2026, in both programs. `tests/stop.py` runs it. Decided on the way: an idle connection less than 2
  seconds old is not ended at once, because its first request may be on its way (nginx lets those finish too); port80 gets 5 seconds, not 30, because its
  replies take milliseconds. Since phase 5, a client that asks again and again is told to go between two requests once the stop is 2 seconds old; before, it held the copy for 30.
  Known limit: one that always has an HTTP/2 request open is served until the 30 seconds are over.
- Phase 2, the counters of the table: built 24 December 2026. `tests/counters.py` runs them, `docs/config.md` explains each number. Decided on the way: a number
  of its own for connections that found no place, so that every one closed at once is explained; "timed out" leaves out idle connections that reach their normal
  end, which would hide the slow ones; a line at a clean stop too. "Requests" and "PHP failed" come with phase 3.
- Phase 3, the counters of requests: built 24 December 2026. Each place of the table keeps its own two totals, which go on from one connection to the next, and the
  line adds them up, so the loop and its proofs did not change. Over HTTP/2 a reply is counted by its HEADERS frame. "PHP failed" is a 502, 503 or 504 of
  the server's own, or a page cut in the middle; an error page that PHP writes is not one. What the two numbers say is tested, not proved.
- Phase 4, new certificates on HUP: built 24 December 2026. `tests/new_certs.py` runs it. It cost less than feared: a pair is used in one step of a connection only, the
  answer to its ClientHello, so the record of the loop's life got two more events (a change, and a change that failed) and the proofs of the connections did not change.
  Not checked, at a start either: that a certificate belongs to the key beside it. nginx refuses such a pair. It needs the public key of the certificate, so it is work of its own. Done on 25 December 2026 (`tls/src/pairs.rt`, `life-fits`): at a start such a pair is refused, on HUP the old ones stay.
- Phase 5, the guide and the day: `docs/running.md`, whose Docker and systemd halves were followed step by step on a fresh Debian 13. `tests/whole_day.py` runs two copies for a
  minute with visitors, uploads, slow downloads and an HTTP/2 connection while certificates change and copies are replaced: nothing is lost. It found the busy client that held up a stop (phase 1).
  Speed before the plan and after it, on the test server, CPU time per request, mean of 3 runs: a 1 KB file over HTTP/1.1 164 and 166 µs, over HTTP/2 95 and 101 µs; a new
  connection 1,757 and 1,728 µs. Runs of one program differ by about 5%, so only HTTP/2 may have become a little slower.
- D10, the download: `tools/download.sh` packs the two programs of a checked release with their evidence, the guide and the licences. The first one, [0.1.0](https://github.com/hikashop-nicolas/rattle-web/releases/tag/v0.1.0), was published on 2026-12-25.
