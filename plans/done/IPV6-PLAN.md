# IPv6 plan · 24 December 2026

tlsweb and port80 listen on IPv4 only. A visitor with only IPv6 cannot reach them, and a domain with an `AAAA` record fails for
visitors and for certificate challenges. This plan makes both programs answer on both, with the same proofs as today.

Status: built, 24 December 2026, D1 to D8 as recommended; see "Progress". The text above and "Today" describe the state before.

## Today

| Place | What it assumes |
|---|---|
| the listening socket (`startup.rt`, port80's `address`) | an IPv4 socket on every address of the machine |
| the visitor's address (`turns.rt`) | the first 16 bytes that `accept4` wrote; an IPv6 address takes 28 |
| the limit per visitor (`table.rt`, `same_host`) | bytes 4 to 7 |
| `allow` and `deny` (`access.rt`) | a 32-bit number; an IPv6 address is refused at start |
| PHP (`REMOTE_ADDR`, `SERVER_ADDR`) | four numbers with dots |

Names in requests (`Host: [::1]`) and `https://[...]` targets are read already. PHP-FPM is reached through a file socket, so nothing changes there.

## How it would work

- **One socket for both** (D1). Linux gives an IPv4 visitor of such a socket the address `::ffff:203.0.113.5`.
- **One place turns addresses into ours.** Right after `accept4`, a visitor becomes either an IPv4 address (also when written `::ffff:`) or an IPv6 one. The rules, the limit and
  PHP see only that. So an IPv4 visitor gets exactly what they get today, and no rule for an IPv4 address can be walked around by arriving as `::ffff:`.
- **Every system call stays in the proved order.** The start gains one call (`setsockopt` with `IPV6_V6ONLY`, already in Rattle's list) and a second way to go (D2).

## What will be proved

1. An IPv4 visitor through the new socket is the same visitor as through the old one: same rules, same count, same `REMOTE_ADDR`.
2. An IPv6 range matches exactly the addresses with its first N bits, as for IPv4.
3. The address given to PHP reads back as the address it came from.
4. The limit still holds: never more than `connections_per_address` from one visitor (D4).
5. A configuration without IPv6 addresses in its `allow` and `deny` lines means what it means today for every IPv4 visitor.

Each gets a negative control and a line in the proof inventory.

## Decisions

| | Question | nginx, Caddy | Recommended |
|---|---|---|---|
| D1 | One socket for both, or two? | nginx: two, one `listen` line each. Caddy: one | **One.** Half the system calls to prove, and the event loop does not change |
| D2 | A machine where IPv6 is switched off? | nginx: refuses to start if told to listen on it. Caddy: IPv4 only | **IPv4 only, as today**, when the kernel has no IPv6 sockets. Any other error stops the start |
| D3 | On without a line in the configuration? | nginx: only if asked. Caddy: yes | **Yes**, with a line `ipv6 off`. A firewall that only knows IPv4 would not filter these visitors, so `docs/config.md` says so |
| D4 | What is one visitor, for the limit? | nginx: whatever the line names, usually the whole address. Caddy: no such limit found | **The first 64 bits.** A home or a rented server commonly gets that many addresses at least, so counting whole ones would limit nobody |
| D5 | IPv6 in `allow` and `deny`? | both: yes | **Yes**, addresses and ranges, mixed with IPv4 on one line. `::ffff:1.2.3.4` is refused with "write the IPv4 address" |
| D6 | Does `all` cover both? | yes | **Yes.** A line that lists only IPv4 addresses lets no IPv6 visitor in, and a `deny` for one IPv4 address does not stop the same person over IPv6. `docs/config.md` says both |
| D7 | How is it written for PHP? | nginx: short form, `2001:db8::1` | **The same** (RFC 5952), and an IPv4 visitor always with dots, never `::ffff:` |
| D8 | port80 too, now? | - | **Yes, as the last phase.** Certificate services may try the `AAAA` address first, and a certificate then fails to renew if nothing answers there |

## Phases

1. **Addresses** (http): the visitor's address as a value, ranges, the text for PHP, the new forms in `allow` and `deny`. No change for a running server.
2. **tlsweb**: the socket, the way back to IPv4, `ipv6 off`, the limit by 64 bits.
3. **port80**: the same socket and the same line.
4. **Tests**: every suite that connects runs over both, and WordPress and Joomla are opened over IPv6 in the rig. Speed is measured before and after on the test server, as the
   accept path changes.

## Not in this plan

- Listening on one chosen address only. Neither program can do that today for IPv4.
- Link-local addresses with a zone (`fe80::1%eth0`) in `allow` and `deny`.
- Putting it live: a separate decision, with the server's firewall and the domain's `AAAA` record.

## Progress

- Phase 1 (addresses): `http/src/addr.rt`, specs/Addr.antt, proofs/Addr.antt and Addrtext.antt. `allow` and `deny` take IPv6 addresses and ranges, and what PHP gets is
  written in the short form. Proved: `client-same`, `range-in`, `range-of`, `addr-back`, `run-longest` (`::` stands for the longest run of zeros). An address that says an IPv4 one in IPv6's
  form is refused in a line, also in hexadecimal, and an IPv6 address with dots in it is refused as well.
- Phase 2 (tlsweb): `tlsweb/src/listen.rt`, specs/Listen.antt, proofs/Listen.antt. The kind of socket, its address and its options are in main's contract, with the fall back to IPv4 when
  Linux answers "no such address family". Line `ipv6 on|off`. The limit goes by `net`, the first 64 bits: `one-net`, `fair`.
- Phase 3 (port80): the same socket and the same line. A copy of the code, since the two programs share no system calls.
- Phase 4: tests/tlsweb_ipv6.py, with visitors from several networks, a kernel that refuses IPv6, and two copies; port80.py has its own. In the PHP rig `./rig.sh accept6` sends the
  requests of the comparison with nginx over IPv6, part of site-test.sh: the only difference is the visitor's address in WordPress's list of comments, as it should be. Speed
  (rigs/php/bench/connect.sh, demos box, one full handshake and one request each, three rounds): 2.2 ms of processor time over IPv4 before, 2.1 ms now, 2.0 ms over IPv6, and the same with 200
  other connections open; rounds differ by more than that.
