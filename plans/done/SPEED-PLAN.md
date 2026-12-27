# Speed of larger files · plan of 27 December 2026

**Done 2026-12-27**, all six phases; S7 is left for later. In 0.3.0, with AES for all, a 10 MB file went out 11 to 19 times slower than from nginx, Caddy or Apache, a 59 KB file 5 to 10 times slower. Now, for a client that offers every cipher, it is 1.3 to 2.3 times at 10 MB and at most 1.5 times at 59 KB ([README](../../README.md#how-fast-it-is)). This plan closed most of that gap for browsers, with every proof kept: each new
function is proved equal to the specification that stands today, which does not change.

The owner settled S1 to S6 on 2026-12-27, each as recommended.

## Where the time goes

Measured on 2026-12-27 on the 4-core x86-64 test server, tlsweb 0.3.0 alone on one core, one round of 4 s per case over HTTP/2, 3 connections, a 10 MB file and a 59 KB one. TLS splits a file into records of 16 KB.

- **Encryption is nearly all of it.** One record costs 280 us with ChaCha20-Poly1305 and 482 us with AES-128-GCM, of about 300 and 490 us in all. Reading the file, HTTP/2 and the socket are the small rest.
- **A good part of that is not arithmetic.** A record passes through about ten loops that take one byte at a time and make a new vector: marked secret, copied, encrypted, joined, authenticated, marked public.
- **The cipher matters.** The server prefers ChaCha20-Poly1305 whenever the client offers it, and browsers do. The README's table forces AES for all four servers, which is the others' best case and our worst.

## What is possible

| MB a second, one core | ChaCha20-Poly1305 | AES-128-GCM |
|---|---:|---:|
| **Whole server, 10 MB file** | | |
| 0.3.0 | 53 | 33 |
| the same source with the compiler's O3, every proof checked | 116 | 53 |
| nginx, Caddy, Apache (README) | not measured | 560, 370, 650 |
| **Encryption alone** | | |
| 0.3.0 | 59 | 34 |
| the same source with O3 | 163 | 62 |
| a trial with vectors, usual setting | about 360 | not tried |
| the same trial with O3 | about 840 | not tried |
| OpenSSL 3.5, for comparison | 1,440 | 4,020 |

O3 helps small files too: 1 KB files go from 20,600 to 29,200 a second with ChaCha20, and from 14,900 to 23,500 with AES.

The trial is unproved. It computes eight ChaCha20 blocks at once with Rattle's own vector type (`Simd<u32, 8>`) and reads whole words for Poly1305; its 16 KB of key stream is the same as OpenSSL's, its Poly1305 was only timed.
"About" because the two halves were timed apart and added up.

**Expected at the end:** with ChaCha20 a record would cost about 20 us to encrypt and at most 40 us for the rest, so 250 to 350 MB a second against 53 today: about Caddy's level, half of nginx's. This is an estimate until phase 3 is measured.

## Why not simply use the processor's AES instructions

- **Rattle has no way to them.** An `asm fn` is machine code with a proof, but its list of instructions has "no AES, SHA or ADX" (`logic/assembly/README.md`), and the compiler's carry-less product is not offered to programs. Asked in
  [anthropics/rattle#348](https://github.com/anthropics/rattle/issues/348), open, no answer from its authors.
- **C code with those instructions** would void the theorem about the executable: a foreign function's contract is an axiom.
- **The Linux kernel can encrypt instead** (kernel TLS, with the processor's instructions). It would probably be the fastest, but the claim "what leaves is the encryption of this file" would become "the kernel was given the right key",
  the record layer would exist twice, and the kernel module is not loaded everywhere. The bindings do not exist either.

## Decisions

| | Question | Decided | Instead |
|---|---|---|---|
| S1 | Build with O3? | **yes, all the programs.** The verdict passes with it today (an earlier try, on 2026-12-22, failed) and covers the O3 code as it does the usual code. The binary grows by 14 % | only tlsweb |
| S2 | How to write the fast ChaCha20? | **ordinary Rattle with vectors** (`Simd`): checked like the rest, and already faster than the rest of the server | an `asm fn`: a little faster still, a much longer proof |
| S3 | Vectors and secrets | **a new type `SecretV`** beside `Secret32`, with only additions, xors, rotations by public amounts and fixed shuffles, so that no secret can reach a branch or an index | plain vectors: the type would no longer guard against leaks through timing |
| S4 | Which cipher first? | **ChaCha20-Poly1305**, what browsers get here. AES afterwards, 16 blocks at a time, for clients that offer only AES | both at once |
| S5 | Kernel TLS as an option? | **no** | a setting, off by default, with its weaker claim stated |
| S6 | The README's table | **both ciphers**: the forced AES as now, and what each server picks for a client that offers all | AES only |

## Phases

Each ends with the verdicts, new deliberate bugs, and one round on the test server.

1. **O3** (S1): the build files, `docs/running.md` (the processor must have AVX2, which the compiler assumes already), a full release check. Stack use is looked at, because O3 code can need more.
   **Merged 2026-12-27** (841b9ab): `o3 = True` in the four build files, no change to the code or its proofs. The largest frames are alike (72 KB against 69 KB in tlsweb, of 8 MB), and after 900 mixed requests on
   30 connections tlsweb holds 3.8 MB in all against 3.6 MB. The release script now also compares `certs` with its verdict.
2. **ChaCha20, eight blocks at a time** (S2, S3): `SecretV`, eight blocks proved equal to eight calls of the block function in the specification, then the key stream xored straight into the text.
   **Merged 2026-12-27** (28410b8): [tls/src/wide.rt](../../tls/src/wide.rt) on `Secret32x8`, a register of eight secret words. A record of 16 KB takes about 40 us on the test server instead of 100, before the tag is touched.
   The specification has one new name, `word_at` (a lane of a register). The text is xored 64 bytes at a time, for AES too, into a new buffer: doing it in place goes with the copies of phase 3.
3. **Poly1305 on whole words, and fewer copies:** the tag is computed over the record where it lies instead of over a joined copy, and the record is built in one buffer.
   **Merged 2026-12-27** (56ba7c8), the tag only: `absorb` takes header, text and lengths where they lie, 16 bytes at a time, and the padding is never written. A record of 16 KB: 32 us instead of 40 on the test server.
   Of these 32, the rounds take about 8, turning registers into bytes 5, the tag 12, and all the copies together about 3 with O3: building the record in one buffer would gain little, so it waits for the profile of phase 4.
4. **A new profile,** then the largest thing left outside encryption: probably the copies between file, HTTP/2 frame and record.
   **Merged 2026-12-27** (7e69857). The server itself on the test server, one core, ChaCha20, HTTP/2: a file of 10 MB goes out at 260 MB/s (53 in 0.3.0, 120 after phase 1), one of 59 KB 4,200 times a second (870, 2,020), one of 1 KB 36,000 times (19,700, 31,300).
   A record of 16 KB then costs 58 us: about 30 for the encryption, 20 in the kernel (most of it sending, about a quarter of it opening, checking, reading and closing the file), and only about 8 in the rest of the server. HTTP/2 costs no more than HTTP/1.1.
   So the copies were not the largest thing left. What was cheap is done: buffers get the size they will need at the start, where one byte more used to move all of them, and the key's state is made once per record instead of every 512 bytes. That gives 3 to 5% on large files.
   What remains is to read and send several records per system call. It changes what the proofs say about reading a file and about turns between connections, for 5 to 15% at most, a guess. **S7, left for later, as recommended,** unless the owner wants it.
5. **AES, 16 blocks at a time** (S4), with several blocks of GHASH per reduction. AES stays slower than ChaCha20 here.
   **Merged 2026-12-27** (035e450). A record of 16 KB takes about 91 us on the test server instead of 280; ChaCha20 takes 31.
   The bit planes are now registers of four lanes (`Secret64x4`) of four blocks each. The integrity check takes 64 bytes at a time with the first four powers of its key, and reduces once for the four products.
   The proof that this is the same check rests on the field's algebra, in [tls/proofs/Gfield.antt](../../tls/proofs/Gfield.antt): the product is linear on both sides and associative, for all inputs.
   The whole server with AES, on one core of the test server, HTTP/2, against phase 4: a file of 10 MB goes out at about 129 MB/s instead of 56, one of 59 KB 2,040 times a second instead of 930, one of 1 KB 29,300 times instead of 22,500.
6. **The table in the README again** (S6).
   **Done 2026-12-27.** `rigs/php/bench/servers.sh` now measures files with AES alone and with what each server picks. With its own pick, ChaCha20, Rattle Web sends 10 MB files at 260 MB/s (53 in 0.3.0), half of nginx; with AES alone at 124 (34), and as many files of 1 KB as nginx.
   A WordPress page costs the server 2 ms instead of 8.

## What stays as it is

The specifications, the ciphers offered and their order, the size of records, and how connections take turns: a large download still gives way to the others after its share.
