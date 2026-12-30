# ![Rattle Web · HTTP/1.1, HTTP/2 and TLS 1.3](docs/assets/rattle-web.svg)

[![Source and runner checks](https://github.com/hikashop-nicolas/rattle-web/actions/workflows/checks.yml/badge.svg)](https://github.com/hikashop-nicolas/rattle-web/actions/workflows/checks.yml)
[![MIT licence](https://img.shields.io/badge/licence-MIT-126653)](LICENSE)

**A web server with machine-checked proofs, from Linux socket calls to HTTP replies.** Rattle Web implements TLS 1.3, HTTP/1.1 and HTTP/2 in [Rattle](https://github.com/anthropics/rattle), serves folders of files, runs PHP sites such as WordPress and Joomla through PHP-FPM, and gets its own certificates from Let's Encrypt. The specifications and proofs live alongside the code, written in AnTT.

[Try the demo](#try-the-demo) · [Download](https://github.com/hikashop-nicolas/rattle-web/releases) · [See what works](#what-works-today) · [Speed](#how-fast-it-is) · [Read a proof](#read-a-proof) · [Explore the code](#follow-a-request) · [Contribute](CONTRIBUTING.md)

> [!WARNING]
> **Research preview.** Run locally with disposable data. The [Rattle authors](https://github.com/anthropics/rattle#readme) advise against production use.

## Try the demo

The entire page is 15 bytes long. Ask the server for bytes 4 through 9 and you get just the word `Rattle`. That tiny page lets you see exactly what HTTP range handling does.

<details>
<summary><strong>Prerequisites and first build</strong></summary>

Use Git, Bash, Perl, Python 3, tar with `--no-xattrs` support and Docker with Linux amd64 support. Enable amd64 emulation on Apple Silicon. Use an isolated Docker host because the scripts share fixed container and volume names.

The first run downloads dependencies and checks the proofs, which can take a while. The [build image](toolchain/Dockerfile.prebuilt) uses a checksum-pinned community build of the Rattle compiler and trusts its embedded checker.

</details>

```sh
git clone https://github.com/hikashop-nicolas/rattle-web.git
cd rattle-web
export DOCKER_DEFAULT_PLATFORM=linux/amd64
tools/bootstrap.sh
tools/check.sh
tools/serve.sh
```

The [plain HTTP demo](web/src/main.rt) listens on the host's loopback interface. Compare the full page with a slice of it.

```console
$ curl -sS http://127.0.0.1:18080/
<h1>Rattle</h1>
$ curl -sS --range 4-9 http://127.0.0.1:18080/
Rattle
```

Add `-i` to the second command to see `206 Partial Content` and `Content-Range: bytes 4-9/15`. When you're done, run `docker stop rattle-web-demo && docker rm rattle-web-demo`.

<details>
<summary><strong>Build and test the HTTPS server</strong></summary>

After bootstrap, run `tools/release.sh` from a clean Git checkout. It builds the three servers (this demo, `tlsweb` and `port80`) and compares their bytes with the verified outputs. It also builds `certs`, which gets the certificates, and runs the test suites on all four. Inspect `out/release/<commit>/evidence.txt` for the results.

The HTTPS tests use temporary certificates. Use `localhost` or the example hostname `rattle-web.example.com` for local tests. Keep deployment keys out of the checkout. See the [release procedure](docs/WORKING.md#releasing-tlsweb).

</details>

## What works today

Three programs, [ready to download](https://github.com/hikashop-nicolas/rattle-web/releases) for Linux on x86-64 processors with AVX2 (Intel since 2013, AMD since 2015, but not every cheap one): `tlsweb` is the HTTPS server, `port80` answers plain HTTP, and `certs` gets certificates.

| | |
| --- | --- |
| **HTTPS** | TLS 1.3 with AES-128-GCM and ChaCha20-Poly1305, a [post-quantum key exchange](docs/config.md#encryption) as current browsers use (new since 0.4.0, not in the downloads yet), session resumption, HTTP/2 or HTTP/1.1 chosen by ALPN |
| **Files** | Any number of folders, index files, conditional requests, byte ranges, content sent in pieces however large the file |
| **Sites** | Several sites by host name, wildcards included, each with its own folder and certificate |
| **Rules** | [Redirects](docs/config.md#redirects), [who may come in](docs/config.md#who-may-come-in) by address, [extra header fields](docs/config.md#extra-fields-on-replies), a limit on connections per address |
| **Compression** | [gzip](docs/config.md#compression) for files and PHP's pages, off unless you ask for it |
| **IPv6** | One port for IPv4 and IPv6 visitors, on by default; access rules and PHP see both kinds of address |
| **Plain HTTP** | `port80`: every `http://` address leads to `https://`, and certificate checks are answered |
| **Certificates** | `certs` gets them from Let's Encrypt by itself and renews them (tried with its public test service, not yet with the real one); the server picks them up without a restart. certbot and lego work too |
| **PHP** | Scripts through PHP-FPM over HTTP/1.1 and HTTP/2: front controllers, uploads, streamed replies, folders where PHP never runs |
| **Day to day** | A [log of requests](docs/running.md#requests) for each site, counters, and a clean stop that lets replies finish |

One [configuration file](docs/config.md) describes it all, and a [guide](docs/running.md) says how to install, update and watch it, with Docker or systemd. A PHP site next to a plain one:

```text
root /srv/site
acme letsencrypt-staging
acme_terms accepted
acme_webroot /srv/acme

host blog.example.com
root /srv/blog
cert auto
php /run/fpm/php-fpm.sock
front / /index.php
static /uploads
```

WordPress and Joomla run behind it on the [PHP rig](rigs/php/README.md), which every release must pass: 194 requests per protocol give the same replies as behind nginx, apart from [listed differences](rigs/php/known.py), and a real browser logs in, publishes and uploads.

**Not supported today:** `.htaccess` files, reverse proxying, TLS 1.2, HTTP/3, certificates with keys other than P-256, and automatic certificates for names with `*`.

## How fast it is

Version 0.4.0 beside three well-known servers, 27 December 2026. Each had one processor core, and the same files, PHP and certificate, over HTTP/2. More is better, but for memory.

| | Rattle Web | nginx | Caddy | Apache |
| --- | ---: | ---: | ---: | ---: |
| WordPress home page, pages a second | 27.2 | 27.8 | 26.7 | 26.3 |
| One-line PHP script, requests a second | 9,800 | 10,200 | 2,600 | 4,700 |
| 1 KB file, requests a second | 29,700 | 27,300 | 4,300 | 10,900 |
| 59 KB file, requests a second | 4,000 | 5,800 | 2,600 | 5,300 |
| 10 MB file, MB a second | 260 | 520 | 340 | 600 |
| Memory of its own after the test, MB | 3 | 3 | 41 | 66 |

Here the client offers every cipher, as browsers do, and each server picks: Rattle Web takes ChaCha20-Poly1305, the others AES-128-GCM. For a client that offers only AES-128-GCM:

| | Rattle Web | nginx | Caddy | Apache |
| --- | ---: | ---: | ---: | ---: |
| 1 KB file, requests a second | 25,000 | 26,800 | 4,300 | 10,200 |
| 59 KB file, requests a second | 1,900 | 5,700 | 2,800 | 5,100 |
| 10 MB file, MB a second | 124 | 540 | 360 | 650 |

New connections were measured again on 30 December, with the code after 0.4.0, which can also agree on keys the post-quantum way (X25519MLKEM768), as current browsers ask. All four servers chose it when it was offered:

| | Rattle Web | nginx | Caddy | Apache |
| --- | ---: | ---: | ---: | ---: |
| New connections a second, post-quantum | 760 | 960 | 860 | 670 |
| New connections a second, X25519 alone | 890 | 1,160 | 1,160 | 810 |
| Processor time that post-quantum adds | 18% | 22% | 32% | 16% |

- **PHP sites:** WordPress is as fast behind any of the four, because PHP does nearly all the work. With a tiny script the server itself counts more: there Rattle Web keeps up with nginx.
- **Small files:** as many a second as nginx, more than Apache and Caddy.
- **Larger files:** at 59 KB between Caddy and the other two, at 10 MB half as fast as nginx. The others encrypt with the processor's own AES instructions, and Rattle Web computes its ciphers in ordinary, proved code. ChaCha20 suits that better, so it comes first here. With AES alone Rattle Web is 3 to 5 times slower than the others at 10 MB.
- **Since 0.3.0:** a 10 MB file goes out about 5 times faster to browsers and nearly 4 times faster with AES alone, and a WordPress page costs the server 2 ms of processor time instead of 8.

These are averages of two or three short rounds on one virtual server with 4 cores, with each server's usual settings, without compression or a log. Other machines and settings give other numbers. [All the figures and the method](rigs/php/README.md#beside-nginx-caddy-and-apache).

## Read a proof

**What if the socket accepts only half a reply?** On an HTTP/1.1 connection, another request may already be waiting. The server must keep the replies in order across partial writes.

The [order proof](tlsweb/proofs/Order.antt) tracks the bytes already sent, `said`, and the bytes still pending, `owed`. Its key expression joins the two.

```text
InOrder site peer (heard S) (ticks S) (said S ++ owed p)
```

Together those bytes must match the replies to a prefix of the requests received, in order, given the configured site, the client's address and the clock readings recorded along the way. This property still holds midway through a write. It leaves open whether the peer will eventually receive every byte.

| What else can you check? | Evidence |
| --- | --- |
| Which system calls may the HTTPS server make? | [Legal traces](tlsweb/specs/Table.antt) · [Executable guarantee](tlsweb/proofs/Guarantee.antt) |
| Can a PHP reply that was cut short look complete? | [Reply and upload proofs](tlsweb/proofs/Streams.antt) |
| Where does one request body end and the next request begin? | [Framing rules and proofs](plans/done/BODIES-PLAN.md#status) |
| Does a compressed file unpack to exactly the file? | [Compression proofs](tlsweb/proofs/Zipped.antt) |
| Does a compressed PHP page unpack to exactly what PHP wrote? | [The same for PHP](tlsweb/proofs/ZipPhp.antt) |
| Can a visitor whom the rules refuse get a file, or reach PHP? | [Access proofs](tlsweb/proofs/Access.antt) · [Which rule decides](http/proofs/Access.antt) |
| Can a plain HTTP request choose where it is redirected? | [Redirect and challenge proofs](http/proofs/Plain.antt) · [What the program opens and sends](port80/proofs/Order.antt) |
| Is the post-quantum key exchange the one of the standards? | [Key exchange proofs](tls/proofs/Share.antt) · [NIST's example](tls/proofs/VectorsMlkem.antt) |
| Can a certificate for another name or key be accepted from Let's Encrypt? | [Certificate proofs](tls/proofs/Issued.antt) |
| Can a site serve the folder of the automatic certificates' keys? | [Configuration proofs](http/proofs/Acmeconf.antt) |
| When can TLS send `close_notify` after HTTP/2 sends `GOAWAY`? | [Connection shutdown proof](tlsweb/proofs/Close.antt) |

**[What is proved, and what it rests on](docs/PROOFS.md)** lists 42 major capabilities. For each it gives the claim in plain words, the theorem, the assumptions, and a deliberate bug that the checker catches. The program `certs` is proved in part: what it accepts and when it tries again. The conversation with Let's Encrypt around that is [tested only](docs/running.md#not-covered).

### Protocol coverage

The [requirements matrix](conformance/requirements.md) tracks **790 requirements across eight RFCs**. Each row links a standards section to the project's evidence or explains why it falls outside the current scope.

| Proved | Not applicable | Excluded |
| ---: | ---: | ---: |
| 436 | 313 | 41 |

Proofs only help if they notice mistakes. The project keeps [more than 2,500 deliberate bugs](conformance/controls.txt), and checks that each one makes the build fail.

Every [release build](docs/WORKING.md#releasing-tlsweb) must pass **146 of 146** [h2spec](conformance/h2spec.md) tests for HTTP/2, on top of the project's own socket tests. [HTTP Garden](docs/garden.md) compares how our HTTP/1.1 parser and five other servers read the same requests. [GitHub Actions](docs/ci.md) runs all of these checks.

Tests exercise a particular build. The proofs establish properties under explicit models and assumptions about the toolchain, Linux and hardware. Neither establishes complete RFC compliance or deployment security.

## Follow a request

```mermaid
flowchart TD
    A["Linux sockets · epoll"] <--> B["TLS 1.3 · ALPN"]
    B <--> C["HTTP/1.1 · parser and framing"]
    B <--> D["HTTP/2 · streams and HPACK"]
    C <--> E["Shared HTTP handler"]
    D <--> E
    E <--> F["Files"]
    E <--> G["PHP-FPM · FastCGI"]
```

The [HTTPS event loop](tlsweb/src/main.rt) handles up to 256 connections per process, at most 64 of them from one client address (for IPv6, one /64 network) unless the [config](docs/config.md) says otherwise. When it is full, the connection idle longest makes room. [TLS](tls/) negotiates the protocol. Both the [HTTP/1.1 parser](http/src/lib.rt) and the [HTTP/2 engine](h2/) use the same [HTTP semantics](http/specs/Lib.antt) for conditional requests, ranges and replies. Requests for PHP go to PHP-FPM through the [FastCGI library](fcgi/).

The two other programs stand beside it: [port80](port80/src/main.rt) never opens a key, and [certs](certs/) shares only files with the server.

**Where it stands** · The [plans](plans/README.md) say what is done and what is being prepared; each finished one says what was decided and what was left out. The [original proposal](docs/proposal.md) describes the longer-term plans for database adapters and server-rendered administration.

---

[Contributing](CONTRIBUTING.md) · [Security reports](SECURITY.md) · [Development log](plans/done/HTTP-PLAN.md) · [MIT licence](LICENSE) · [Third-party notices](THIRD_PARTY.md)

Rattle Web is an independent project.
