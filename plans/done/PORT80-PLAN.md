# Port 80 plan · 23 December 2026 (branch http/port80)

Plain HTTP on port 80 does two things: it sends every visitor to the same address on `https://`, and it answers the
HTTP-01 challenge with which certbot, lego and others prove that a name is ours. Nothing else is ever served without TLS.
Same standard as REDIRECTS-PLAN.md: a spec, code proved equal to it, theorems about the spec, every system call in an allowed order.

This is phase 6 of REDIRECTS-PLAN.md (O10 there). R and O numbers below are this plan's own; "redirects R12" means that plan's.
**O1 to O8 are settled (23 December 2026). What is built is under "Progress".**

**In short.** A second small program, `port80`, in this repository, with its own proofs. It reads the same `rattle.conf` as tlsweb,
never opens a certificate or a key, and cannot take a connection place, memory or a system call of the HTTPS server. tlsweb's code, trace and
proofs stay as they are.

## What sites need

| Need | How |
|---|---|
| `http://example.com/x?y=1` goes to `https://example.com/x?y=1` | run `port80`; no line needed, the names come from the `host` lines |
| certbot or lego renews without a free port 80 | `acme_webroot /srv/acme`, and the same folder given to the client |
| Another server already has port 80 | `http_port 8081`, or do not run `port80` |
| Port 80 without root rights | see "Privileges" |

A whole file. The two new lines come before the first `host` line, and tlsweb accepts them and does nothing with them:

```
root /srv/site
server_port 443
http_port 8080
acme_webroot /srv/acme

host example.com www.example.com
root /srv/example
cert /certs/example
```

## What the others do

nginx and Caddy from their documentation; "source" marks what only their source says (read 2026-12-23).

| | nginx | Caddy |
|---|---|---|
| Redirect to HTTPS | written by hand, `return CODE https://...` in a `listen 80` server | automatic for every site with a certificate |
| Code | whatever is written: 301, 302, 303, 307, 308 | 308, then closes the connection (source, `makeRedirRoute`) |
| Name in `Location` | as written; often `$host`, which is the client's | the client's `Host` (source) |
| Unknown name | the default server of the port, so whatever that one says; the documentation shows `return 444` (close without a reply) for requests without `Host` | redirected too, "blindly" as a comment says (source) |
| Port in `Location` | as written | only when HTTPS is not on the standard or configured port (source) |
| Port to listen on | `listen` | `http_port`, 80 by default, "for internal use only": it does not change what clients use |
| Time to send a head | 60 s | 1 minute (source) |
| Unread content after a reply | keeps reading and dropping it, 30 s in all, 5 s between two reads | not said |
| Connections | 512 per worker process by default | not said |
| ACME | certbot or lego beside it, in webroot mode | built in, HTTP-01 and TLS-ALPN-01 both on by default |

The HTTP-01 rules (RFC 8555 8.3): a `GET` of `http://NAME/.well-known/acme-challenge/TOKEN`, on port 80 only, answered with the "key
authorization": the token, a dot, and a hash of the client's account key. A token is at least 128 bits written in letters, digits, `-` and `_`.
Let's Encrypt asks from several places at once, follows at most 10 redirects (to ports 80 and 443 only, without checking certificates), and
gives no wildcard certificate this way.

## Decisions taken by this branch

The coordinator or the owner can overturn any of them. Those marked with an O number were answered by the owner.

### Which requests, which replies

Checked in this order; the first that applies answers. Every reply ends the connection.

| | Request | Reply |
|---|---|---|
| 1 | malformed, `Host` missing (HTTP/1.1), given twice or invalid, head too long, version other than 1.x | 400, 414, 431 or 505, by today's rules of the http crate |
| 2 | with `acme_webroot`, a path that begins with `/.well-known/acme-challenge/` | the challenge's content, else 404 or 405; never a redirect (R8 to R12) |
| 3 | `CONNECT`, `TRACE`, `OPTIONS *` | today's 400 or 405, and 204 for `OPTIONS *` |
| 4 | an absolute target that is not `http://`, a challenge's path included | 421 |
| 5 | HTTP/1.0 without `Host` | 400: there is no name to send the client to |
| 6 | a name that is not in the file, an IP address included | 421 (O4) |
| 7 | anything else, any method | 308 (O3) to `https://NAME[:PORT]` with the path and the query |

- **R1. The name comes from the file.** The request's name (the target's in absolute form, else `Host`; without port and final dot, any
  case) is looked up as tlsweb looks it up: an exact name, else a built-in one (`localhost`, `rattle-web.example.com`), else a wildcard. `Location` then
  has the file's own spelling. So a client cannot choose where the redirect goes.
  - For a wildcard, the first label is the client's. It must be 1 to 63 letters, digits, `-` or `_`, and is written in lower case; else 421. The
    `Host` grammar also allows `%2F` and `;` there, which some clients could decode into another host.
- **R2. The port** is `server_port` (443 when absent), written only when it is not 443. The port in the request's `Host` is ignored.
- **R3. The path** is copied byte for byte and the query encoded as in redirects R12. No path filter: `/.env` is redirected and tlsweb answers 404.
  `//evil.example/` is harmless here since `Location` always starts with `https://` and a name of the file.
- **R4. Two hops** (O2). `http://www.example.com/x` goes to `https://www.example.com/x`, and there the site's `redirect` line sends it to the main name.
  `redirect` lines have no effect on port 80.
  - Start-up already treats `http://` as leading back to `https://` when it looks for loops (redirects R14). With `port80` that becomes true.
- **R5. Content is not waited for.** The reply goes out as soon as the head is complete. What the client still sends is read and dropped for at
  most 2 s and 64 KiB, only when the request announced content or bytes are left; otherwise the client could see a reset instead of the
  reply. `Expect: 100-continue` gets the 308 at once, without a 100.
- **R6. Reply fields**: `Date`, `Location`, `Content-Type: text/plain`, `Content-Length`, `Connection: close`, one constant line of text (none for `HEAD`).
  No `Strict-Transport-Security`: RFC 6797 7.2 forbids it without TLS. No `Cache-Control` on the 308, as redirects O4.
- **R7. Never a site over plain HTTP.** No line turns that on. Sites without HTTPS stay out of scope.

### The ACME challenge

- **R8. `acme_webroot FOLDER`**, once, before the first `host` line, for all names (O5). It is the folder given to `certbot --webroot -w FOLDER` or
  `lego --http.webroot FOLDER`; both write `FOLDER/.well-known/acme-challenge/TOKEN`, readable by everyone (0644, folders 0755; from their source).
- **R9. The folder is opened at start, the rest anew for each request.** certbot creates `.well-known/acme-challenge` when it is missing and removes it afterwards
  (its source), so a descriptor kept on that inner folder would point to a deleted one at the next renewal. For the same reason a container must
  mount `FOLDER` itself, not a folder inside it. Read-only is enough.
- **R10. The name.** What follows the prefix must be 22 to 128 letters, digits, `-` and `_` (22 of them make 128 bits), compared as sent: no `%`, no second
  `/`. A query is ignored. Anything else is 404 and nothing is opened.
- **R11. Opening and content.** `openat2` beneath the folder with the flags tlsweb uses for sites, so a symbolic link anywhere on the way is refused. A regular
  file of at most 1,024 bytes, whose content is `TOKEN.` and 43 letters, digits, `-` or `_`, then at most blanks and line ends, which are not
  sent (O8). Else 404. So no other file can leave through port 80, whatever ends up in that folder.
- **R12. The reply**: 200, `Content-Type: application/octet-stream` as in the RFC's example, `Cache-Control: no-store`. `GET` and `HEAD`; another method gets 405 with
  `Allow: GET, HEAD`.
- **R13. Whatever the name.** Challenges are answered before the host check. A new site needs its certificate before its `host` block can be in the file, since
  tlsweb refuses to start without the files of a `cert` line. The file exists only if our own client wrote it, and nothing of the request is echoed.
- **R14. Several copies or machines.** Copies on one machine read the same folder, so any of them can answer. With several machines behind one name, all must
  see the folder (Let's Encrypt says the same).
- **R15. Without `acme_webroot`** the path is redirected like any other, and tlsweb's path filter answers 404.

### The configuration

| Line | Value | Default |
|---|---|---|
| `http_port PORT` | the port `port80` listens on, 1 to 65535 except 8443 | 8080 (O6) |
| `acme_webroot FOLDER` | an absolute path of safe segments, as `root` | none: no challenge is answered |
| `http_connections N` | open connections per copy, 16 to 4096 | 512, as nginx |

- **R16. One reader for both programs.** The three lines are read by the second parser pass (`php::pconf`), next to `server_port`, into new last fields of its result. So
  tlsweb and `port80` accept and refuse the same files with the same messages, and a mistake never waits for the other program to start. tlsweb does not
  look at the new fields: a file without the lines starts as today, and `tlsweb/specs/Lib.antt` does not change.
- **R17. Refusals**, exit code 27, as today:

```
rattle.conf:3: http_port: one port, 1 to 65535
rattle.conf:3: http_port: 8443 is the port tlsweb listens on
rattle.conf:3: http_port: given twice
rattle.conf:9: http_port: before the first host line
rattle.conf:4: acme_webroot: the folder is an absolute path of plain names
rattle.conf:4: acme_webroot: given twice
rattle.conf:9: acme_webroot: before the first host line
rattle.conf:5: http_connections: one number, 16 to 4096
rattle.conf:5: http_connections: given twice
rattle.conf:9: http_connections: before the first host line
```

  Only `port80` can say these: `rattle.conf:4: acme_webroot: the folder cannot be opened` (27), and, when it cannot have its port,
  `port80: port 80: no permission` or `port80: port 80: already in use` (exit code 3, as tlsweb's failed bind).
  - Why 8443 is refused: both programs share ports on purpose (R18), so the kernel would let `port80` take part of the HTTPS connections.
- **R18. SO_REUSEPORT, as on 8443.** One copy is enough for redirects, but with the option a new copy can start before the old one stops. The kernel only shares a
  port between processes of the same user that all ask for it, so another server's port still gives "already in use".
- **R19. No configuration file**: names built in, port 8080, no challenge folder, as tlsweb starts with its built-in page.
- **R20. After a change of the file, restart both programs.** If only one was restarted, a new name gets 421 on one side; no request goes to a wrong place.
- The coordinator may rename the program; `port80` says what it is for, even when it listens elsewhere.

## Architecture

| | A: a second listener in tlsweb | B: a separate program (recommended) | C: the plain server `web`, extended |
|---|---|---|---|
| What it is | one more socket and two more states in the HTTPS loop | `port80/`, about 500 lines, its own loop | `src/main.rt` with a new loop |
| tlsweb's trace | start-up and loop change: `Legal`, `Listening`, `Created`, `Polling`, `Step`, `Run`, `Partway` | unchanged | unchanged |
| tlsweb's proofs | every one about the loop or a listener is restated: `server` is on 57 lines of a 4,691-line file, and the goals of `main` are named by position, so they move | none | none |
| New proofs | about as many as B, on top of the above | its own trace and loop, much smaller: no keys, no TLS, one reply per connection | as B |
| What else breaks | the risk of a mistake in the HTTPS server | nothing | the test server of `smoke.py` and `tests/conformance.py`, and the rows of the matrix that cite it |
| A bug or a crash on port 80 | stops HTTPS | HTTPS does not notice | as B |
| A flood on port 80 | shares HTTPS's one thread, descriptors and memory, even with its own slots | another process: the system divides the processor, and a container limit caps it | as B |
| Private keys | in the same memory | never opened, and not even mounted | as B |
| Deployment | nothing new to start | one more container or service, same file | as B |
| Restart for a new certificate | cuts port 80 too | port 80 keeps answering, renewals included | as B |

nginx and Caddy do A. They also have one program for everything, several processes or threads, and no proofs to restate.

**Recommendation: B** (O1). Its price is one more thing to start, and that is what gives the isolation. C is B with a different file name, but it would take away
a small, finished, separately proved program that hundreds of socket tests run on; it also reads with blocking calls, one connection at a time, so nothing
of its loop could stay.

What B takes from the repository unchanged: the http crate's parser, incremental reader and error replies (`tls = false`), the name lookup, the query encoding, the configuration
reader. From tlsweb, as a model to copy and shrink: `slurp`, `tick`, `probe`, the epoll helpers, the slot table, the deadline sweep.

**REDIRECTS-PLAN.md checked against the code.** Its account of the event loop, the slots and the path filter holds. Three things are different:
- "The http crate already answers without TLS" is true of the error replies. The two functions that write a redirect or an own reply for a site (`moved_reply`, `own_reply`) always add
  HSTS, so the 308 needs its own.
- "Larger than phases 1 to 5 together" is for A. B is smaller: see "Phases".
- Unknown names get 421, never a redirect: kept (O4), with the wildcard rule of R1 added.

## Resources and bounds

- **R21. Slots of its own.** 512 connections per copy (`http_connections`). HTTPS loses none.
- **R22. Deadlines** from fixed moments, never pushed back by a byte that arrives: 10 s from the start of the connection for the whole head, 10 s to take the reply, 2 s of R5.
  So a connection lasts at most 22 s, plus the second between two sweeps.
- **R23. When every slot is taken, the oldest connection is closed for the new one.** An honest request is over within a fraction of a second, so what gets old is idle. The same
  when the system has no descriptor left (`EMFILE`, `ENFILE`), which also keeps the loop from spinning.
- **R24. Memory**: a head of at most 8,192 bytes and one read of 4,096, then a reply of at most 347 + 3 times the target (`up-bound`) + 300 bytes instead: about 25 KB per connection,
  13 MB for 512 at worst.
- **R25. No log**, as tlsweb.
- **Not covered**: a limit per client address (none in tlsweb either), a flood that fills the network link, IPv6 (tlsweb is IPv4 only as well; for a name with an `AAAA` record
  something must forward IPv6 to both ports, or Let's Encrypt and visitors may fail there).
- **A proxy in front that ends TLS and speaks plain HTTP to us** gets a redirect to `https://` each time: an endless loop. Such a proxy must use HTTPS towards tlsweb. For `docs/config.md`.

## Privileges

`port80` runs as an unprivileged user without capabilities, like tlsweb. Linux keeps the ports below 1024 for privileged programs
(`net.ipv4.ip_unprivileged_port_start`, 1024 by default, one value per network namespace).

| Where it runs | What to do |
|---|---|
| Container with published ports | keep 8080 and publish `80:8080`: Docker takes port 80, the program needs nothing |
| Container with its own network, port 80 inside | `http_port 80` works: Docker sets the limit to 0 there (its source, `oci_linux.go`) |
| Container on the host's network | Docker does not change the host's value. Either keep `http_port 8080` and forward 80 to 8080 in the firewall, or set `net.ipv4.ip_unprivileged_port_start=80` on the host, which lets every user of the machine take ports from 80 up |
| systemd, no container | `AmbientCapabilities=CAP_NET_BIND_SERVICE`, or 8080 with a forward |

Not advised: `--cap-add NET_BIND_SERVICE` with a non-root user, which does not reach the program unless the file itself is marked, and `no-new-privileges` cancels that mark.

When another server owns port 80, that server can forward to `port80` on another port, keep redirecting by itself (the nginx lines of `docs/config.md`), or serve the challenge
folder itself. Then `port80` need not run at all.

## Certificates: what stays manual

With `acme_webroot`, a renewal needs no free port and no pause. What it still needs:

1. **A client on a timer**: `certbot renew` or lego.
2. **Files tlsweb can read.** certbot keeps private keys for root only (0600), and tlsweb runs as another user. A deploy hook copies `privkey.pem` and `fullchain.pem` to the `cert` folder with
   the right owner.
3. **A restart of tlsweb**, since it reads certificates only at start: the same hook restarts the copies one after the other. Each restart cuts the connections of that copy; the
   other copies take new ones. `port80` is not restarted.

The first certificate, on a new machine: write the configuration, start `port80` alone (it never looks at `cert` folders), run the client, start tlsweb. A new
site: run the client for its name first (R13), then add its block and restart both.

**Later, each its own plan.**
- *Reading renewed certificates without a restart* (O7). In tlsweb's proofs the certificates are fixed for the whole run (`Run chain d site`), so they would become part of the state that changes.
- *A built-in ACME client*: an HTTPS client that checks certificates, JSON, signed requests, an account key and writing to disk. Large, and it would be another separate program too, writing into `acme_webroot`.
- *Wildcard certificates* need the DNS-01 challenge, so a client with access to the DNS provider.

**TLS-ALPN-01 compared.** It needs port 443 only: the certificate authority opens a TLS connection with the protocol name `acme-tls/1`, and the server answers with a special self-signed
certificate that contains the proof (RFC 8737).

| | HTTP-01 with a folder | TLS-ALPN-01 |
|---|---|---|
| Port | 80 | 443 |
| Clients | nearly all | few; Let's Encrypt calls it unsuitable for most people |
| What we would write | this plan | a new ALPN name and a choice of certificate inside the proved handshake, and pairs that appear while the server runs |
| Wildcards | no | no |
| Useful | now | for a built-in client, on machines whose port 80 is closed |

HTTP-01 now, and nothing here stands in the way of the other.

## What gets proved

| Name | Statement |
|---|---|
| the `ensures` of `plain.rt`, `pconf` (extended), `port80/src/main.rt` | the code equals the spec |
| `p80-conf-ok` | an accepted file: port 1 to 65535 and not 8443, 16 to 4096 connections, a folder path the kernel takes |
| `p80-conf-none` | a file without the three lines is read as before, so tlsweb starts as before |
| `up-host` | headline 1, no open redirect: every `Location` is `https://`, a name of the file (for a wildcard: one label of letters, digits, `-`, `_`, then the file's rest), `server_port` unless 443, then a `/` |
| `up-uri` | headline 2, no response splitting: every `Location` is an RFC 3986 URI, without CR, LF, space, control byte or byte from 0x80 on, whatever the request |
| `up-kept` | path and query are the request's; only the eight bytes of redirects R12 are encoded |
| `up-known` | a request that names a host is redirected only if tlsweb, on a connection without a server_name, would accept its name; and always then, except for a wildcard label R1 refuses |
| `up-refused` | a malformed request, an unknown name, `TRACE`, `CONNECT` and `OPTIONS *` never get a redirect |
| `up-len` | the bound of R24 |
| `chal-only` | headline 3: a 200 carries exactly the token asked for, a dot and 43 characters of the base64url alphabet |
| `chal-name`, `chal-first` | a file is opened only for a name R10 accepts, one name beneath the challenge folder; with `acme_webroot` a request under the prefix is never redirected |
| `plain-no-sts`, `plain-grammar`, `plain-head` | no reply has HSTS; every reply is well formed; `HEAD` has the fields of `GET` and no content |
| `Legal`, pinned in `Guarantee.antt` | headline 4: every system call of the program is one the trace allows, and it cannot panic |
| `never-keys` | from `Legal`: the only paths ever opened are the configuration file, the challenge folder and a token beneath it |
| `one-reply` | what a connection is sent is the start of one reply, the spec's for the bytes that connection sent |
| `p80-swept`, `p80-deadline` | after each sweep no connection is past its deadline; a deadline is never moved by bytes that arrive |
| `p80-slots`, `p80-oldest` | never more than `http_connections` open; the one closed for a newcomer is the oldest |
| `p80-closed` | every token file opened is closed before the reply |

Not proved: that HTTPS answers at the target, that the folder is the one the client writes to, how fast the kernel hands out connections, anything about certbot or lego.

## Tests

- `tests/port80.py`, in a throwaway container, required in `release.sh`:
  - every line of the reply table; exact, built-in and wildcard names, other case, final dot, a port in `Host`; `server_port` 443 and other;
  - names: unknown, IPv4, IPv6 in brackets, empty, twice, `a.example.com@evil.example`, `x%2F.c.example.net`, two labels before a wildcard's rest;
  - paths: `//evil.example`, `/..`, `/%0d%0aSet-Cookie:x`, raw brackets in the query, 8,000 bytes; absolute targets with `http`, `https` and another scheme;
  - `POST` with 0, 1 KB, 1 MB, announced 1 GiB, chunked, `Expect: 100-continue`: the 308 arrives; no HSTS anywhere;
  - challenges: a good file, a line end after it, wrong token inside, 1,025 bytes, a FIFO, a folder, symbolic links at each level, missing, a bad name, an encoded name, an unknown host, `HEAD`, `POST`;
    the inner folders deleted and created again while it runs (R9);
  - 600 idle connections: a request is still answered at once; a head sent one byte a second is cut at 10 s; a client that never reads is cut; `ulimit -n 64`;
  - every refusal of R17 with its line, in both programs; port taken, port not allowed; two copies on one port.
- `tests/tlsweb_static.py` and the others stay as they are: a file with the three new lines is added to `tests/tlsweb_hosts_sites.py`, with the same replies.
- `tests/port80_acme.py`: certbot and lego in webroot mode against Pebble, Let's Encrypt's test server, in a closed network; the certificate then loads in tlsweb.
- The rig: port 80 on both sides, nginx with `return 308 https://$host$request_uri`, the same replies but for the differences this plan lists. Chromium follows `http://` to the page.

## Negative controls

In `controls.txt`, prefixes `port80|`, `plain|` and specs `p80model|`, `plainspec|`, each refused by proof.
Pure part: the client's `Host` in `Location`; a wildcard label unchecked, or with `%`; the port missing, or always written; `http://` in `Location`; the query dropped or raw; HSTS added; an unknown name redirected; `TRACE`
redirected; a challenge redirected; a name with `/`, `.` or `%`, or of 21 characters; content sent without its check; content of another token.
Parser: 8443 accepted; port 0; a line after `host`; `acme_webroot` twice; 15 connections.
Program: a symbolic link followed; the token file not closed; two replies; a reply before the head is whole; a deadline moved by a read; the newest closed instead of the oldest; one slot too many; a close without the sweep; a key file opened.
Spec controls (`@NAME`): one each for `up-host`, `up-uri`, `up-known`, `chal-only`, `never-keys`, `one-reply` and `p80-oldest`.

## Conformance rows

- S-065 (a target of another scheme): cites step 4 of the reply table as well.
- M-084 and M-099 (closing), M-097 and M-100 to M-103 (the end of a connection): cite R5.
- S-286 (308): cites this redirect. S-231, S-232, S-234 (conditions ignored) and S-156 (`TRACE`): checked, and cited if they apply.
- "How to read the evidence" says that two binaries serve HTTP: three.
- RFC 6797 and RFC 8555 are not in the matrix, so no new row and no change of counts expected.

## Phases

| Phase | What | Size | Done when |
|---|---|---|---|
| 1 | Configuration: three lines in `pconf`, refusals, `docs/config.md`; tlsweb accepts the lines | small, about 300 lines | `p80-conf-ok`, `p80-conf-none`; tlsweb's trace file unchanged |
| 2 | Pure part, `http/src/plain.rt`: the choice of a reply, `Location`, token name and content, replies without HSTS | medium, about 1,000 lines, two thirds proof | headlines 1 to 3 |
| 3 | The program `port80/`: start-up, loop, slots, deadlines, file lookup; `port80dev.sh`, `port80verdict.sh` | large, about 2,000 lines, two thirds proof | headline 4, `one-reply`, `p80-*`; `tests/port80.py` passes |
| 4 | Controls, conformance rows, `check.sh`, `release.sh`, workflows, the rig, certbot and lego against Pebble | medium, about 800 lines | every control refused, all workflows green |
| 5 | One benchmark round, `docs/config.md` with a full renewal example, README | small | the figures below are in this file |

2 and 3 can run at the same time once the spec of phase 2 is written; the rest follows in order. In all about 4,000 lines, as much as redirects (4,400 added). A would be about the same new code plus the
restated loop of tlsweb, with the risk in the server that is live.

**What the benchmark must show** (demos server, throwaway containers, one round, HTTPS on one core and the client on another):

| Measured | Expected |
|---|---|
| HTTPS requests per second over HTTP/1.1 and HTTP/2, and new handshakes: `port80` not running, running idle, against main | no difference beyond the noise |
| The same while port 80 is flooded (512 idle connections, then as many redirects as it takes), `port80` on another core | no difference beyond the noise |
| The same on HTTPS's core, without and with a processor limit on `port80` | without: HTTPS shares the core; with: it loses at most the limit |
| Redirects per second and CPU per redirect, beside nginx's `return 308` | the same order as nginx; every request is a new connection |
| Memory at 512 idle connections and with 512 long replies waiting | within R24 |

**What it showed** (2026-12-23, `rigs/http/bench.sh`, one round of 4 s for each figure on 4 cores that other sites also use, so differences of up to about 10 % mean nothing;
"main" is the revision this branch starts from):

| HTTPS on one core | HTTP/1.1 requests/s | HTTP/2 requests/s | new handshakes/s | `port80` used |
|---|---|---|---|---|
| main | 9,010 | 15,338 | 780 | |
| this branch, `port80` not running | 9,994 | 15,585 | 799 | |
| `port80` idle on another core | 9,500 | 15,070 | 722 | |
| `port80` flooded on another core | 9,469 | 14,975 | 584 | 56 % of a core |
| `port80` flooded on HTTPS's core | 4,918 | 7,395 | 381 | 48 % |
| the same, `port80` limited to 0.2 core | 7,183 | 12,163 | 587 | 20 % |

- Open connections do not notice a flood of `port80` on another core. New handshakes do: 19 % fewer than with `port80` idle, 27 % fewer than without it. That is more than expected; the likely reason, not
  examined, is the kernel's own work for thousands of new connections a second, which no choice of core for `port80` takes away.
- On a shared core the limit works about as hoped: HTTPS loses 19 % (HTTP/2) to 24 % (HTTP/1.1) with 0.2 core, about half without a limit. So `docs/config.md` advises one.

| Redirects, a new connection each | per second | CPU each |
|---|---|---|
| nginx, one worker | 14,494 and 13,736 | 37.5 and 39.5 us |
| `port80` | 13,705 and 14,761 | 43.1 and 40.8 us |

Memory (resident, without the kernel's socket buffers): 0.6 MB at rest and with 512 idle connections, 9 MB with 512 replies of 24 KB that nobody reads, within the 13 MB of R24. With all 512 places
taken a new request was still answered, in under 1 ms.

## Decisions of the owner (settled on 2026-12-23)

All eight as recommended: O1 (a), O2 (a), O3 (a), O4 (a), O5 (c), which today is one folder for all sites, O6 (a), O7 (a) for this plan with (b) as
later work, O8 (a).

- **O1. One program or two?**
  - (a) A second small program for port 80. A crash or an attack there cannot touch the HTTPS site, and it never sees the private keys. One more thing to start.
  - (b) Inside the HTTPS server, as nginx and Caddy. One thing to start, but trouble on port 80 is trouble on HTTPS, and many finished proofs must be redone.
  - (c) Turn our existing small test server into it. No gain over (a), and the tests that use it must be rebuilt.
  - *Recommended: (a).*
- **O2. `http://www.example.com` when `www` itself redirects to `example.com`: one step or two?**
  - (a) Two: first to `https://www.example.com`, then to `https://example.com`. As Caddy. The browser learns to use HTTPS for `www` too, and the browsers' built-in HTTPS list asks for exactly this order. `www` needs a
    valid certificate, which it already needs today.
  - (b) One: port 80 applies the `redirect` lines itself. It saves the first-time visitor one round trip; `www` never learns HTTPS that way, and port 80 has to know all redirect rules.
  - *Recommended: (a).*
- **O3. Which kind of redirect?**
  - (a) 308, "moved for good": a form that was being sent arrives complete at the new address. As Caddy, and as our documentation already advises for nginx. Very old browsers do not know it.
  - (b) 301, also "moved for good" and known to everything ever made, but a sent form arrives empty. The most common choice with nginx.
  - Both are remembered by browsers, so going back to a site without HTTPS would be hard; that is intended.
  - *Recommended: (a).*
- **O4. A visitor asks for a name we do not have, or types the bare IP address.**
  - (a) An error page (421), as the HTTPS side does. We only ever send people to our own names.
  - (b) Redirect to whatever name they asked for, as Caddy. Friendlier to look at, but the next page is a certificate warning, and the target is the visitor's text.
  - (c) Close without an answer, which nginx's documentation shows for requests without a name. Says the least, and is the hardest to understand when a name was forgotten in the file.
  - *Recommended: (a).*
- **O5. Where do certificate challenges live?**
  - (a) One folder for all sites, outside every site. One line, and nobody who can write into a site's folder (PHP, an upload) can obtain a certificate for its name through it.
  - (b) A folder per site, for people who already run certbot with each site's own folder. More lines, and the risk above.
  - (c) (a) now, (b) added when someone needs it: the per-site line would be the same word inside a `host` block.
  - *Recommended: (c)*, which today is (a).
- **O6. The port when the file says nothing.**
  - (a) 8080, with port 80 forwarded to it. Works without special rights everywhere, like 8443 for HTTPS today.
  - (b) 80, as nginx and Caddy. Nothing to forward, but on many machines the program would refuse to start until it is given rights.
  - *Recommended: (a).* `http_port 80` is one line away.
- **O7. After a renewal, how does HTTPS get the new certificate?**
  - (a) Restart the copies one after the other, from the certificate client's hook. Works today; each restart cuts the connections open on that copy.
  - (b) Teach tlsweb to read new files while it runs, as its own work after this plan. No connection is cut, but it changes the proofs of the HTTPS server.
  - *Recommended: (a) for this plan, then (b)*, after access rules and headers unless restarts turn out to hurt.
- **O8. How strict is the challenge folder?**
  - (a) Only a real challenge answer leaves: the file must contain the token from its own name and a hash. Nothing else can leak, ever. A hand-made test file saying "hello" gets a 404; the documentation shows how to
    write one that works.
  - (b) Any small file with an allowed name, as nginx. Easier to try out; what is in the folder is public.
  - *Recommended: (a).*

## Settled after the plan

- **O9. tlsweb reads P-256 keys only, and says nothing when it gets another kind** (exit code 25, no text). Found with certbot 5.12, whose own choice is now P-384: whoever follows certbot's
  manual gets a certificate tlsweb does not start with. `docs/config.md` names the option to give (`--elliptic-curve secp256r1`).
  - (a) Only that, as now.
  - (b) tlsweb also writes a line that says what is wrong, for the default certificate as for those of `cert` lines. Small, in tlsweb's start-up.
  - (c) tlsweb signs with P-384 as well. Large: a second proved curve.
  - *Recommended: (b)*, as its own small change after this plan. *Settled 2026-12-23: (b), built.* One constant line for the default pair (exit codes 22 to 25), so
    nothing of the key can be in it: `/certs: expected one P-256 key in privkey.pem and a chain in fullchain.pem (certbot: --elliptic-curve secp256r1)`.

## Progress

- 2026-12-23: plan drafted; the owner settled O1 to O8, all as recommended.
- 2026-12-23: phase 1. The three lines are read by `pconf` into one new last field; `p80-conf-ok` and `p80-conf-none` proved. No file of `tlsweb/` changed.
- 2026-12-23: phase 2, `http/src/plain.rt`: the choice of a reply, `Location`, the token's name and content, the replies. Headlines 1 to 3 proved for every byte a client
  can send (`up-safe`, `up-uri`, `chal-only`, `plain-fine`).
- 2026-12-23: phase 3, `port80/`: start-up, the loop, slots, deadlines, challenge files. Headline 4 (`Legal`, no panic) and `never-keys`, `one-reply`, `p80-deadline`, `p80-slots`,
  `p80-oldest`, `p80-closed` proved; `p80-swept` is the condition of the empty function `swept`, which every round of the loop ends with. Two details found on the way: when the
  system cannot give a descriptor and there is no connection to close, the listener is ignored until the next second, so the loop does not spin; and a connection's
  number stops growing at 2^64 - 1, so `p80-oldest` speaks of the runs before that. `tests/port80.py`: 177 checks.
- 2026-12-23: phase 4. 89 controls; `check.sh`, `release.sh` and the workflows build and test `port80`; 13 rows of the matrix. `tests/port80_acme.py`: certbot 5.12 and lego 5.10 get
  certificates from Pebble at the same time, certbot a second time after `.well-known` was deleted, and tlsweb serves both. `rigs/http/rig.py`: 45 requests to `port80` and nginx,
  33 answered alike, 12 differences, each planned; Chromium goes from `http://` to the page and sends a form through the 308.
- 2026-12-23: phase 5. The figures above; `docs/config.md` with a whole renewal example; README.
