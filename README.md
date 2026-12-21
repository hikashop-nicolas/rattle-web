# Rattle Web

An experimental HTTP/1.1 and HTTP/2 server written in [Rattle](https://github.com/anthropics/rattle). The repository includes the server, its specifications and machine-checked proofs in AnTT. The demo serves one fixed page.

> **Research preview.** Run it locally with disposable data. The [Rattle authors](https://github.com/anthropics/rattle#readme) warn against production use. Neither the toolchain nor this server comes with a guarantee of complete security.

## Follow a request

```mermaid
flowchart LR
    A["Linux sockets and epoll"] --> B["TLS 1.3 and ALPN"]
    B --> C["HTTP/1.1 parser"]
    B --> D["HTTP/2 frames and HPACK"]
    C --> E["Shared HTTP handler"]
    D --> E
    E --> F["Protocol-specific reply"]
    F --> G["TLS records and socket writes"]
```

The [HTTPS event loop](tlsweb/src/main.rt) handles up to 256 connections per process. [TLS](tls/) negotiates the protocol. [HTTP/2](h2/) manages streams and header compression. The [HTTP library](http/) handles request semantics, conditional requests and ranges. A separate [plain HTTP demo](src/main.rt) makes it easy to try the parser locally.

## Try it locally

Use a fresh Git clone, Bash, Perl, Python 3, Git, tar with `--no-xattrs` support and Docker with Linux amd64 support. On Apple Silicon enable amd64 emulation. Run these commands from the repository root on an isolated Docker host. The scripts use fixed container and volume names. The first run downloads build tools and dependencies.

```sh
export DOCKER_DEFAULT_PLATFORM=linux/amd64
./bootstrap.sh
./check.sh
./serve.sh
curl -i http://127.0.0.1:18080/
docker stop rattle-web-demo
docker rm rattle-web-demo
```

Expect HTTP 200 and `<h1>Rattle</h1>`. Only the plain demo binds a host port in this example. The [prebuilt toolchain](Dockerfile.prebuilt) uses a checksum-pinned community compiler and trusts its embedded checker. This workflow skips rebuilding the compiler from source.

The HTTPS server accepts `localhost` and the illustrative host `rattle-web.example.com`. This example name is for local tests. No public demo is required.

For the HTTPS build and socket suites, run `./release.sh` from a clean Git checkout after bootstrap. Read the resulting `out/release/<commit>/evidence.txt` and [release procedure](WORKING.md#releasing-tlsweb). Tests use temporary certificates. Keep deployment keys out of this project.

## What the proofs say

| Question | Where to start |
| --- | --- |
| Which system calls can the HTTPS server make? | [Legal trace predicate](tlsweb/specs/Lib.antt) and [executable guarantee](tlsweb/proofs/Guarantee.antt) |
| What does response order mean if a write is unfinished? | [HTTP/1.1 order proof](tlsweb/proofs/Order.antt) includes pending bytes |
| How does the server expire idle connections? | [Deadline proof](tlsweb/proofs/Deadline.antt) |
| Which HTTP requirements have evidence? | [Requirements matrix](conformance/requirements.md) and [HTTP/2 plan](HTTP2-PLAN.md) |

The matrix classifies 769 requirements across six RFCs. It records 400 as proved, 8 as tested, 310 as inapplicable and 51 as deliberately excluded. These classifications describe this server's scope. They do not establish full RFC compliance.

Proofs relate implementation behavior to explicit models. They depend on those models, the toolchain, hardware and operating system. A modeled write does not establish eventual delivery to a peer. Correctness against a TLS specification alone cannot establish the security of an entire deployment.

## Development

Start with [Contributing](CONTRIBUTING.md) and [Security](SECURITY.md). The [HTTP development log](HTTP-PLAN.md) records earlier milestones. The [original proposal](docs/proposal.md) describes future work on content management, database adapters and server-rendered administration. Those features are still proposals.

Rattle Web is an independent project. Original project code and proofs are available under the [MIT licence](LICENSE). See [third-party notices](THIRD_PARTY.md) for external materials.
