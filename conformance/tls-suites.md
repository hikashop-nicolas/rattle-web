# Requirements matrix: RFC 8439 (ChaCha20-Poly1305) and the cipher suite rules of RFC 8446

Branch tls/chacha, 2026-12-20. Same columns as `requirements.md`: one row per requirement that binds
our server, the RFC section, the keyword (or "def" where the RFC defines the algorithm without a
keyword: the definition is what we must compute; "advice" where the RFC gives guidance in lower case), the status and the evidence. A separate file so
the large matrix stays untouched; fold it in when the TLS track gets its own rows.

Evidence names: specs are in `tls/specs/` (`Chacha.antt`, `Sealing.antt`, `Server.antt`), theorems and proofs in
`tls/proofs/Chacha.antt` (the algorithms and the RFC 8439 vectors) and `tls/proofs/Records.antt` (the suite choice). Every code
function named below is proved equal to the spec of the same name. Hand test: `tests/tlsweb_suites.py`.

## Counts

| | Proved | Tested | Not applicable | Excluded | Rows |
|---|---:|---:|---:|---:|---:|
| RFC 8439 | 13 | 0 | 2 | 1 | 16 |
| RFC 8446, suites | 9 | 1 | 0 | 0 | 10 |

## RFC 8439, ChaCha20 and Poly1305 for IETF Protocols (rows P-01 to P-16)

| Row | Section | Keyword | Requirement (paraphrased) | Status | Evidence |
|---|---|---|---|---|---|
| P-01 | 2.1 | def | The quarter round: add, xor, rotate left by 16, 12, 8, 7 on 32-bit words. | Proved | spec `qhalf`, `qround` (`rotl32`); code `qround` on `Secret32` (`add`, `xor`, `rotl`); `qround-8439` (2.1.1 vector) |
| P-02 | 2.2, 2.3 | def | The state: four constants, eight key words, the block counter, three nonce words, all little-endian; 20 rounds as 10 double rounds (column then diagonal); the input added back. | Proved | `cc_init`, `col_round`, `diag_round`, `drounds`, `add_st`, `chacha_block`; code `rounds20` (loop invariant on `drounds`), `cc_block`; `block-8439` (2.3.2), `block-a1` (A.1 #1) |
| P-03 | 2.3 | def | The 32-bit block counter and 96-bit nonce layout (the IETF variant). | Proved | `cc_init` reads the counter as one word, the nonce as three (`le32`); `chacha20` requires a counter below 2^31 and a length below 2^36 so the counter never wraps |
| P-04 | 2.4 | def | Encryption: xor with the key stream of consecutive blocks, counter increasing by one; the last partial block uses only the needed bytes. | Proved | `cc_stream`, `chacha20` (`xorl`); `chacha20-8439` (2.4.2, 114 bytes) |
| P-05 | 2.5 | def | Poly1305: r clamped (top four bits of bytes 3, 7, 11, 15 and bottom two bits of 4, 8, 12 cleared), s the second half, each 16-byte block read little-endian with a 1 byte appended, accumulator (a + n) r mod 2^130 - 5, tag (a + s) mod 2^128. | Proved | `clamp_r`, `pblk`, `poly_from`, `poly1305`; code `p_clamp` (one mask), `p_block`, `p_step` (three 44/44/42-bit limbs, lazy reduction, proved mod `P1305` by `p-fold` and `p-carry`), `p_full` (final reduction, constant time by `select`), `p_tag`; `poly1305-8439` (2.5.2), `poly1305-a3-5/6/8/9/11` (A.3 edge cases: carries past 2^130 - 5) |
| P-06 | 2.5 | advice | Implementations should not depend on secret data in their timing. | Proved | as for AES: secrets are `Secret*` values (`tls/src/secret.rt`) that code cannot branch on, compare or index with; the final reduction picks by mask (`Secret64::select`) |
| P-07 | 2.6 | def | The one-time Poly1305 key: the first 32 bytes of the ChaCha20 block with counter 0 under the AEAD key and nonce. | Proved | `poly_key`, code `cp_tag` (`cc_stream(key, 0, nonce, 1)`, `take_s`); `poly-key-8439` (2.6.2) |
| P-08 | 2.6 | advice | The one-time key must not be reused: a nonce must not repeat under one key. | Proved | TLS gives each record its own nonce: `rec_nonce iv seq`, the record number counted per direction and per key (`tlsweb` keeps `cs`, `ss`; `seq_cap` 2^20 stops a connection long before 2^64) |
| P-09 | 2.8 | def | AEAD: ciphertext from ChaCha20 with counter 1; the MAC input is AAD, zero padding to 16, ciphertext, zero padding, both lengths as 64-bit little-endian; the tag is Poly1305 of that under the one-time key. | Proved | `pad16`, `mac_data`, `cp_tag`, `cp_seal`; code `mac_data`, `cp_seal`; `aead-8439` (2.8.2) |
| P-10 | 2.8 | def | Decryption checks the tag before any plaintext is released; a wrong tag gives nothing. | Proved | `cp_open` (None unless the tag matches and is 16 bytes); code `cp_open` compares with `diff_sum` (no early exit) and decrypts only on a match; `aead-a5` opens A.5, `aead-a5-forged` (one tag bit changed) is refused |
| P-11 | 2.8 | def | Plaintext at most 2^38 - 64 bytes, AAD at most 2^64 - 1. | Proved | TLS records are at most 2^14 + 256 bytes (`rec_open_c`), far inside; the code's `requires` (length below 2^32) are discharged from that |
| P-12 | 3 | def | Implementation advice (limbs, lazy reduction) is not normative. | Not applicable | n/a (we follow it: 44/44/42-bit limbs) |
| P-13 | 4 | advice | Poly1305 keys must be unpredictable and used once. | Proved | P-07 and P-08: derived per record from the traffic key (HKDF, RFC 8446 7.3) and the record nonce |
| P-14 | 4 | advice | Constant-time tag comparison. | Proved | `diff_sum` sums the xors of all 16 bytes; only the sum is declassified |
| P-15 | 2.7 | def | The ChaCha20-based Poly1305 key generation for other protocols. | Not applicable | covered by P-07 for AEAD; nothing else uses it |
| P-16 | 2.3.1 | def | Big-endian or other counter layouts (the original 64-bit counter variant). | Excluded | only the IETF layout of RFC 8439 is implemented |

## RFC 8446, cipher suites (rows Q-01 to Q-10)

| Row | Section | Keyword | Requirement (paraphrased) | Status | Evidence |
|---|---|---|---|---|---|
| Q-01 | 4.1.3 | def | ServerHello.cipher_suite is the single suite the server selected from ClientHello.cipher_suites. | Proved | `cs_of` (3 when the client lists 0x1303, else 1), code `cs_pick`; `server_hello_q q g` writes 0x13, q; `sh_of`, `shp_of` use `cs_of ch` |
| Q-02 | 4.1.1 | MUST | If the server finds no acceptable suite it aborts with handshake_failure. | Tested (no alert) | `ch_frame` accepts the hello only when it lists 0x1301 or 0x1303; otherwise no ServerHello. Hand test "AES-256-GCM only (not ours): refused" (the connection is closed; the alert itself is not sent, as for every malformed hello) |
| Q-03 | 9.1 | MUST | TLS_AES_128_GCM_SHA256 must be implemented. | Proved | the AES-GCM record layer (unchanged), `server_hello` = `server_hello_q 1 29`, the RFC 8448 theorems |
| Q-04 | 9.1 | SHOULD | TLS_CHACHA20_POLY1305_SHA256 should be implemented. | Proved | `rec_seal_c`, `rec_open_c` (RFC 8439 AEAD under the record header as AAD), selected as suite 3 |
| Q-05 | 7.3 | def | The traffic key length is the AEAD's: 32 bytes for ChaCha20-Poly1305, 16 for AES-128-GCM; the IV is 12 bytes for both. | Proved | `klen`, `tkey_q`, `Keyed_q`; code `traffic_q` (`expand_label(s, "key", "", 32)` for suite 3) |
| Q-06 | 5.2, 5.3 | def | Records are sealed with the negotiated AEAD; the nonce is the IV xor the record number; the header is the additional data. | Proved | `rec_seal_q`, `rec_open_q`, `sv_rec_q` (handshake flight), `ap_out_t`, `ap_in_t`, `ap_alert_t`, `tk_out_t`, `fin_of q` (client Finished); code `seal_k`, `open_k` (dispatch on the key length, `KeysOk`, lemmas `keyed-ok`, `seal-lq`, `open-lq`) |
| Q-07 | 7.1 | def | Both suites use SHA-256 for the transcript and key schedule. | Proved | the key schedule is unchanged and suite-independent; only the record keys differ |
| Q-08 | 4.2.11, 4.6.1 | MUST | A resumed handshake may use another suite only if it has the same hash as the ticket's. | Proved | both our suites use SHA-256, so any ticket resumes under either: `hello_res` picks `cs_of ch` afresh; hand test resumes a ChaCha20 ticket under AES-128-GCM and back |
| Q-09 | 5.5 | def | Key usage limits: 2^24.5 records for AES-GCM; ChaCha20-Poly1305 has none below the 2^64 record numbers. | Proved | `seq_cap` (2^20 records per direction) is below both |
| Q-10 | 4.1.3 | def | The server's suite is kept for the rest of the connection. | Proved | the suite byte is carried with the kept secrets (`kept q`, 65 bytes) and tags the application secrets (`q ∷ secret`, `cs_q`, `cs_s`); `Keyed` is `Keyed_q (cs_q ts) (cs_s ts)` |

The RFC 8448 example handshake uses AES-128-GCM; its theorems (`sh-8448`, the key schedule and
record vectors) keep their statements: `server_hello` is `server_hello_q 1 29` (29 is X25519; the hybrid's rows
are in [requirements.md](requirements.md)) and `ap_in`, `ap_out`,
`sv_rec` are unchanged.
