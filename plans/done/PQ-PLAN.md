# Post-quantum key exchange · plan of 30 December 2026

Someone can record encrypted traffic today and read it later, if a large enough quantum computer is ever built: that computer would undo X25519, the key exchange this server uses. The answer that browsers, OpenSSL and Caddy have
settled on is to run a second key exchange beside it, ML-KEM ([FIPS 203](https://doi.org/10.6028/NIST.FIPS.203)), and to mix both results. An attacker then has to break both. In TLS 1.3 the pair is called X25519MLKEM768
([RFC 10024](https://datatracker.ietf.org/doc/rfc10024/), August 2026). This plan adds it to `tlsweb`, with the calculation proved equal to the standard's.

The owner settled Q1 to Q8 on 2026-12-30, each as recommended.

## What changes on the wire

| | X25519 today | X25519MLKEM768 |
|---|---:|---:|
| The client's share | 32 bytes | 1,216: an ML-KEM key of 1,184, then X25519's 32 |
| The server's share | 32 bytes | 1,120: an ML-KEM ciphertext of 1,088, then X25519's 32 |
| What the key schedule takes in | 32 bytes | 64: ML-KEM's 32, then X25519's 32 |

Everything after that stays the same: the key schedule, the certificate, the records, resumption. Browsers send both shares in their first message, so a connection needs no extra round trip.

## What has to be written

The server needs one of ML-KEM's three operations, **encapsulation**. The client makes the key and opens the ciphertext.

1. **Keccak**, with SHA3-256, SHA3-512, SHAKE128 and SHAKE256. One encapsulation runs its permutation about 45 to 60 times.
2. **Polynomials modulo 3329:** the transform of the standard (NTT) and its inverse, the product, packing and rounding. No division: rounding with a division instruction is how several Kyber programs leaked their secrets through timing (KyberSlash).
3. **Sampling:** the public 3 x 3 matrix from the client's seed, and the small secret polynomials.
4. **The check of the client's key** (FIPS 203, 7.2): its length, and every number below 3329.
5. **The handshake:** find the share of group 4588, check it, answer it, and put the two secrets together. For a first visit and for a resumed one.

## What would be claimed

- For every key that passes the check and every 32 random bytes, the function returns, and the ciphertext and the secret are the ones that Algorithm 17 of FIPS 203 gives. The definition in `tls/specs/` follows the standard line by line.
- The random bytes and everything made from them stay in the `Secret` types until the ciphertext is finished, so none of them can reach a branch or an index.
- The server's hello and its handshake secret are the ones RFC 10024 describes, whenever the client sent a usable hybrid share.

**What would not be claimed:** that ML-KEM is hard to break (an assumption, added to A5), nor that a client gets the same secret back: that is a property of the standard, which allows failure with a tiny probability, and here it is tested. The certificate's signature
stays ECDSA. A quantum computer could forge it, but only from the day it exists: it does not help to read old recordings.

## Why not take rattle-tls's ML-KEM

[rattle-tls](https://github.com/danieljohnmorris/rattle-tls) has all three operations, and proofs about them. Read on 2026-12-30, version 0.5.9: for encapsulation its contract gives the length of the ciphertext and how the secret is hashed, not what the ciphertext contains. It is also proved only
for runs that return, and its secrets are plain integers. It is Apache-2.0, this project MIT. It is useful as a second implementation to compare with.

## Decisions

| | Question | Decided | Instead |
|---|---|---|---|
| Q1 | Whose code? | **our own**, on the `Secret` types, proved to return and to match the standard. rattle-tls and OpenSSL to compare with | rattle-tls's as it is: sooner, with the weaker claim above |
| Q2 | Which groups? | **X25519MLKEM768 only**, beside X25519 | the two others of RFC 10024 (with P-256 and P-384), which would first need those curves for key exchange |
| Q3 | Which one when a client sends both shares? | **the hybrid.** A client that sends only X25519 gets X25519, as today | X25519 first, which would leave browsers without protection |
| Q4 | A client that knows the hybrid but sent only an X25519 share? | **answer with X25519 at once** | ask it to start again (HelloRetryRequest): one more round trip and a new state in the handshake |
| Q5 | A setting to turn it off? | **no.** Old clients are served as before | a line in the config, for busy servers |
| Q6 | The loop that draws the matrix has no limit in the standard, but our functions must be proved to return | **stop after 280 rounds and refuse the connection.** That is the lowest limit the standard permits; reaching it has a probability of 2 to the power -261 | a higher limit, which costs nothing but changes nothing either |
| Q7 | How far do the proofs go? | **equal to the standard's algorithms**, which are written with the transform | also that the transform is a true multiplication of polynomials: a statement about the standard, possible later |
| Q8 | `certs`, our client to Let's Encrypt? | **stays with X25519:** what it sends is public or short-lived | the hybrid there too, which needs the two other operations |

## Phases

Each ends with the verdicts and new deliberate bugs. The server itself does not change before phase 4.

1. **Keccak and the four hashes**, on `Secret64`, against NIST's vectors. This phase also tells whether the checker can compute a whole encapsulation as a theorem in reasonable time; if not, the small parts become theorems and the whole is tested.
   **Done 2026-12-30:** [tls/src/keccak.rt](../../tls/src/keccak.rt), proved equal to [the definition](../../tls/specs/Keccak.antt) for every message. Ten published or recomputed values are theorems, one of them a message as long as a client's key.
   All ten take the checker seconds, so a whole encapsulation as a theorem looks within reach. Nothing in the server calls this code yet.
2. **Arithmetic modulo 3329:** additions, the product without division, the transform and its inverse, packing and rounding. The proofs that no number overflows are here.
   **Done 2026-12-30:** [tls/src/poly.rt](../../tls/src/poly.rt) and [tls/src/packing.rt](../../tls/src/packing.rt), proved equal to [the definition](../../tls/specs/Poly.antt) for every polynomial whose numbers are below 3329.
   Numbers are always fully reduced, by a product and a shift that give the exact remainder. The tables are proved to be the powers of 17 that the standard asks for, and one example compares the product through the transform with one computed term by term.
   Each pass writes a new list; phase 5 decides whether it goes on vectors.
3. **Encapsulation:** sampling, the matrix, the key check, and Algorithm 17 as a whole. Tested with NIST's 25 vectors for ML-KEM-768 encapsulation and its 10 for the key check, and by letting OpenSSL open what we send.
   **Done 2026-12-30:** [tls/src/mlkem.rt](../../tls/src/mlkem.rt), proved equal to [the definition](../../tls/specs/Mlkem.antt) of Algorithm 17 for every key and every 32 random bytes. NIST's first example is a theorem: the checker computes the whole operation from the definition.
   The code checks a key by asking that every number in it is below 3329. A [theorem](../../tls/proofs/Keycheck.antt) says that this is the standard's own check, which encodes the key again and compares.
   [The test](../../tests/mlkem_openssl.py) agrees with NIST on all 35 examples and with OpenSSL 3.5 on 40 keys of its own and 60 keys at the limit. One encapsulation takes about 2 ms on the development machine, much more than such code needs: work for phase 5.
4. **The handshake:** 96 random bytes per connection instead of 64, the hybrid share for full and resumed handshakes, and RFC 10024's checks: the client's key, and an X25519 result that is not all zero. A share that fails gets the alert `illegal_parameter`.
   Tests with OpenSSL 3.5 and 4.1, curl and real browsers, and with shares that are wrong in one place at a time.
   **Done 2026-12-30:** [tls/src/share.rt](../../tls/src/share.rt), proved equal to [the definition](../../tls/specs/Share.antt) for every ClientHello. [Theorems](../../tls/proofs/Share.antt) say that the hybrid is taken whenever its share is there, and that a share that fails gets no answer but the alert.
   [The test](../../tests/tlsweb_hybrid.py) makes 41 checks with OpenSSL 3.5: first visits, tickets from one key exchange to the other, and wrong shares, which OpenSSL's own server refuses in the same way.
   By hand, OpenSSL 4.1, curl 8.23, Chrome 159, Firefox 162 and Apple's network library all got the hybrid, and clients without it still get X25519.
5. **Speed.** One round on the test server: new connections a second and processor time for each, with and without the hybrid. The aim is at most a fifth more processor time for a full handshake. If it costs more, the transform and Keccak go on vectors, as ChaCha20 did.
   The README's table then also names the key exchange each server picked: a client that offers the hybrid may already get it from the others.
   **Done 2026-12-30:** the hybrid adds 18% of processor time to a full handshake, 977 to 1,154 µs, against 22% for nginx, 32% for Caddy and 16% for Apache, which all pick it too ([figures and method](../../rigs/php/README.md#new-connections-with-and-without-the-post-quantum-key-exchange)).
   At first it was about 25%. Two changes brought it down, both proved to give the same results: the two hellos are hashed once instead of four times, and the matrix is drawn from 504 bytes of SHAKE128, from 840 only when those are not enough, about once in a hundred.
   Nothing went on vectors, as the aim is met, though not by much. The transform and Keccak remain the places to look if more is wanted.
6. **The documents:** A5 and the inventory, the requirements matrix with RFC 10024's rows, README, `docs/config.md`.
   **Done 2026-12-30:** A5 names ML-KEM-768 and SHA-3, and says that one of the two exchanges is enough where both are used. The [inventory](../../docs/PROOFS.md) has two new capabilities, [the exchange](../../docs/PROOFS.md#the-post-quantum-key-exchange)
   and [ML-KEM itself](../../docs/PROOFS.md#ml-kem-768-the-servers-half), with 14 theorems. [The matrix](../../conformance/requirements.md) has RFC 10024's 13 rows, and [the configuration guide](../../docs/config.md#encryption) says what is chosen and how to see it.
   The pages in `site/` describe the server that serves them, so they change when it does.

## Costs and risks

- **Phase 2 is the uncertain one:** hundreds of steps where a number must be shown to stay in range. The curve proofs are the closest thing done here.
- **More bytes per new connection:** about 1,200 each way. The client's first message no longer fits one network packet; the server already waits for a whole record of up to 16 KB.
- **More work for each connection that a stranger opens.** Phase 5 measures it. The connection limit per address applies as before.

## What stays as it is

The ciphers, the certificates, tickets, the configuration file, and every client that works today.
