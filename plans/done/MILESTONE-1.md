# Milestone 1 · Local Rattle HTTP server

On 19 December 2026 the local Bazel build passed with `--define checked=off`. The socket trace extension passed all 37 socket tests. The live server returns **Rattle** at [http://127.0.0.1:18080/](http://127.0.0.1:18080/). Apache already used port 8080 on the host.

## Use the demo

```sh
cd ~/dev/rattle-web
curl -i http://127.0.0.1:18080/
docker stop rattle-web-demo
docker start rattle-web-demo
```

To build changes, run `tools/check.sh`. This compiles and checks the application and runs the socket tests without publishing ports. After success, replace the existing demo with `docker stop rattle-web-demo && docker rm rattle-web-demo && tools/serve.sh`. For a first launch run only `tools/serve.sh`. The runtime uses a scratch image with the Rattle executable, a non-root identity, read-only filesystem and a loopback-only Docker port mapping. Keep this research preview local.

## Reproduction and trust

The upstream checkout under upstream/ supplies commit 3237c1496bb7566637d2bacf51c67d8c984d4e56. Dockerfile.prebuilt checks the archive and extracted compiler from [the community build](https://github.com/suryarajendhran/rattle-builds/releases/tag/rattle-3237c1496). This setup trusts that compiler and its embedded checker. No third-party proof pack is used. Docker volume rattle-web-local-3237c14 holds the pinned sources, application snapshot, compiler and local Bazel cache. For an independent source bootstrap, overnight.sh remains a separate optional path.

- Compiler SHA-256 — f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0
- Checked Linux binary SHA-256 — e9aed828c9d4ff79f97c30053317b0f2254a5a4f9cc632d621fb6830b7e27650
- Size — 133,824 bytes. The executable matched Bazel’s web.verdict byte for byte. The executable inside the running container matched the same hash.
- logs/socket-final.log records the local proof build and isolated socket tests. logs/socket-controls.log records development checks on deliberately incorrect copies. The stopped rattle-web-before-trace container holds the earlier demo.

## What the proof says

The program now uses low-level Rattle Linux socket calls and descriptor-based I/O. See src/main.rt for the implementation, specs/Lib.antt for the predicates, specs/Allows.antt for allowed calls, and proofs/ for the checked arguments. In proofs/Guarantee.antt a separate equality checks the generated main guarantee itself. Losing either I/O clause or the no-panic claim would break this equality.

**Every modeled application call** must leave an admissible history under Legal. The cases admit a setup attempt, an accept on a ready listener, timeout configuration on its accepted descriptor, transaction traffic, or a close after a finished transaction. Each attempt may fail. Progress to the next stage requires the specified successful result. Ready links prior iterations to the current listener. A new iteration requires demo mode and successful client close. A failed initialization or timeout setup exits and relies on Linux process cleanup.

| Claim | What the checker establishes |
|---|---|
| Open and listen | IPv4 stream socket, reuse address, port 8080, loopback or wildcard within the container, backlog 16. The two address choices are permitted. The claim does not prove which environment launched the process. |
| Accept | The listener and accepted descriptor are at least 3 and distinct. The timeout calls use the accepted descriptor and a three-second timeval. |
| Read | Prefix records a sequence of one-byte reads. Each appended byte equals the byte reported by the model. The program stops on the first CRLF CRLF, EOF, a read failure or the size bound. A failed read does not trigger a response. |
| Filter | The terminating field scanner agrees with the recursive scan predicate. After the fixed request and Host prefix, every nonempty line must use an allowed name, colon and space, printable ASCII and CRLF. A final blank line ends the block. Values are ignored. |
| Write | The exact response follows from the bytes read and the mode. WritesOn permits only writes of the outstanding suffix to the same descriptor. Partial writes advance by the reported count. Success requires an empty remainder. GivesUp describes the unsuccessful final write. |
| Exit | For the one-shot process, status 0 requires a completed transaction and successful client close. A correctly written 400 also counts as a successful transaction. The long-running demo has no termination claim. |

## Wire behavior

One-shot mode accepts exactly this head, shown in escape notation, within 512 bytes.

```text
GET / HTTP/1.1\r\nHost: 127.0.0.1:8080\r\n\r\n
```

The live Docker demo uses 127.0.0.1:18080 in the Host field, permits selected metadata, and limits each head to 4096 bytes. It handles consecutive connections sequentially. The 200 response contains the 15-byte body `<h1>Rattle</h1>`. Rejected heads get 400 and an empty body. Both responses close the connection. Header names are case-sensitive, only the specified order of the request line and Host is supported, and repeated allowed metadata is accepted. Additional data following the terminator is outside the parsed head. No keep-alive, request bodies, TLS or complete HTTP conformance is claimed.

## Evidence and limits

The tests include malformed framing, control characters, exactly 4096 bytes, fragmented input, premature EOF, a client reset, idle timeout and recovery. The development checker rejected separate changes to permit DEL, read from descriptor 1, write to descriptor 1 and change the listen backlog. These controls are supplementary checks. The final Bazel build gives the verdict.

The trace concerns modeled calls and their replies. It does not show that a peer received or displayed bytes, that Linux implements the model perfectly, or that descriptors have real-world ownership beyond the modeled relationships. Runtime activity and allocation are subject to upstream assumptions. Timeouts apply per operation. An uncooperative peer can monopolize this sequential server. The proof does not establish availability, resource bounds for the whole process, timing guarantees or absence of side channels. See upstream/rattle/docs/THREAT_MODEL.md.
