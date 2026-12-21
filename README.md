# ![Rattle Web · HTTP/1.1, HTTP/2 and TLS 1.3](docs/assets/rattle-web.svg)

[![Source and runner checks](https://github.com/hikashop-nicolas/rattle-web/actions/workflows/checks.yml/badge.svg)](https://github.com/hikashop-nicolas/rattle-web/actions/workflows/checks.yml)
[![MIT licence](https://img.shields.io/badge/licence-MIT-126653)](LICENSE)

**A web server with machine-checked proofs, from Linux socket calls to HTTP replies.** Rattle Web implements TLS 1.3, HTTP/1.1 and HTTP/2 in [Rattle](https://github.com/anthropics/rattle). The specifications and proofs live alongside the code, written in AnTT.

[Try the demo](#try-the-demo) · [Read a proof](#read-a-proof) · [Explore the code](#follow-a-request) · [Contribute](CONTRIBUTING.md)

> [!WARNING]
> **Research preview.** Run locally with disposable data. The [Rattle authors](https://github.com/anthropics/rattle#readme) advise against production use.

## Try the demo

The entire page is 15 bytes long. Ask the server for bytes 4 through 9 and you get just the word `Rattle`. That tiny page lets you see exactly what HTTP range handling does.

<details>
<summary><strong>Prerequisites and first build</strong></summary>

Use Git, Bash, Perl, Python 3, tar with `--no-xattrs` support and Docker with Linux amd64 support. Enable amd64 emulation on Apple Silicon. Use an isolated Docker host because the scripts share fixed container and volume names.

The first run downloads dependencies and checks the proofs, which can take a while. The [build image](Dockerfile.prebuilt) uses a checksum-pinned community build of the Rattle compiler and trusts its embedded checker.

</details>

```sh
git clone https://github.com/hikashop-nicolas/rattle-web.git
cd rattle-web
export DOCKER_DEFAULT_PLATFORM=linux/amd64
./bootstrap.sh
./check.sh
./serve.sh
```

The [plain HTTP demo](src/main.rt) listens on the host's loopback interface. Compare the full page with a slice of it.

```console
$ curl -sS http://127.0.0.1:18080/
<h1>Rattle</h1>
$ curl -sS --range 4-9 http://127.0.0.1:18080/
Rattle
```

Add `-i` to the second command to see `206 Partial Content` and `Content-Range: bytes 4-9/15`. When you're done, run `docker stop rattle-web-demo && docker rm rattle-web-demo`.

<details>
<summary><strong>Build and test the HTTPS server</strong></summary>

After bootstrap, run `./release.sh` from a clean Git checkout. It builds both servers, compares their bytes with the verified outputs and runs the socket suites. Inspect `out/release/<commit>/evidence.txt` for the results.

The HTTPS tests use temporary certificates. Use `localhost` or the example hostname `rattle-web.example.com` for local tests. Keep deployment keys out of the checkout. See the [release procedure](WORKING.md#releasing-tlsweb).

</details>

## Read a proof

**What if the socket accepts only half a reply?** On an HTTP/1.1 connection, another request may already be waiting. The server must keep the replies in order across partial writes.

The [order proof](tlsweb/proofs/Order.antt) tracks the bytes already sent, `said`, and the bytes still pending, `owed`. Its key expression joins the two.

```text
InOrder (heard S) (ticks S) (said S ++ owed p)
```

Together those bytes must match the replies to a prefix of the requests received, in order, using the clock readings recorded along the way. This property still holds midway through a write. It leaves open whether the peer will eventually receive every byte.

| What else can you check? | Evidence |
| --- | --- |
| Which system calls may the HTTPS server make? | [Legal traces](tlsweb/specs/Lib.antt) · [Executable guarantee](tlsweb/proofs/Guarantee.antt) |
| Where does one request body end and the next request begin? | [Framing rules and proofs](BODIES-PLAN.md#status) |
| When can TLS send `close_notify` after HTTP/2 sends `GOAWAY`? | [Connection shutdown proof](tlsweb/proofs/Close.antt) |

### Protocol coverage

The [requirements matrix](conformance/requirements.md) tracks **769 requirements across six RFCs**. Each row links a standards section to the project's evidence or explains why it falls outside the current scope.

| Proved | Tested | Not applicable | Excluded |
| ---: | ---: | ---: | ---: |
| 418 | 3 | 310 | 38 |

The [recorded h2spec run](conformance/h2spec.md) passed **146 of 146** HTTP/2 tests. That run exercises a particular build. The proofs establish properties under explicit models and assumptions about the toolchain, Linux and hardware. Neither establishes complete RFC compliance or deployment security.

## Follow a request

```mermaid
flowchart TD
    A["Linux sockets · epoll"] <--> B["TLS 1.3 · ALPN"]
    B <--> C["HTTP/1.1 · parser and framing"]
    B <--> D["HTTP/2 · streams and HPACK"]
    C <--> E["Shared HTTP handler"]
    D <--> E
```

The [HTTPS event loop](tlsweb/src/main.rt) handles up to 256 connections per process. [TLS](tls/) negotiates the protocol. Both the [HTTP/1.1 parser](http/src/lib.rt) and the [HTTP/2 engine](h2/) use the same [HTTP semantics](http/specs/Lib.antt) for conditional requests, ranges and replies.

**Next up** · The [FastCGI client library](fcgi/) is in the repository. [Connecting it to PHP-FPM](FCGI-PLAN.md) is a step toward serving existing CMS applications. The [original proposal](docs/proposal.md) describes the longer-term plans for database adapters and server-rendered administration.

---

[Contributing](CONTRIBUTING.md) · [Security reports](SECURITY.md) · [Development log](HTTP-PLAN.md) · [MIT licence](LICENSE) · [Third-party notices](THIRD_PARTY.md)

Rattle Web is an independent project.
