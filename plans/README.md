# Plans

Each larger piece of work starts as a plan with its open decisions. When it is built, its plan moves to `done/`, with what was
decided and what was left out. Comments in the code name them (`PHP-PLAN.md D28`): they are all here.

## Open

None at the moment.

## Done

| Plan | What it brought | Left for later |
|---|---|---|
| [MILESTONE-1.md](done/MILESTONE-1.md) | the first server, plain HTTP on the loopback interface | |
| [HTTP-PLAN.md](done/HTTP-PLAN.md) | HTTP/1.1, and the progress log of the whole project | |
| [HTTP2-PLAN.md](done/HTTP2-PLAN.md) | HTTP/2 and HPACK | |
| [BODIES-PLAN.md](done/BODIES-PLAN.md) | request bodies, streamed to a handler | |
| [STATIC-PLAN.md](done/STATIC-PLAN.md) | a site's static files | |
| [MAPPINGS-PLAN.md](done/MAPPINGS-PLAN.md) | several folders under one site | |
| [HOSTS-PLAN.md](done/HOSTS-PLAN.md) | several sites, each with its own certificate | |
| [FCGI-PLAN.md](done/FCGI-PLAN.md) | the FastCGI library | |
| [PHP-PLAN.md](done/PHP-PLAN.md) | WordPress and Joomla through PHP-FPM | grouping many small pieces of a page (O23) |
| [REDIRECTS-PLAN.md](done/REDIRECTS-PLAN.md) | redirect lines in the configuration | |
| [PORT80-PLAN.md](done/PORT80-PLAN.md) | plain HTTP on port 80: redirects and certificate challenges | |
| [ACCESS-PLAN.md](done/ACCESS-PLAN.md) | access rules, extra headers, a limit on connections per address | |
| [COMPRESSION-PLAN.md](done/COMPRESSION-PLAN.md) | gzip for files and PHP pages | |
| [STRUCTURE-PLAN.md](done/STRUCTURE-PLAN.md) | files of at most 1,000 lines, and the generated proof inventory | |
| [IPV6-PLAN.md](done/IPV6-PLAN.md) | IPv6 and IPv4 on one port, in rules, in the connection limit and for PHP | listening on one chosen address |
| [RUNNING-PLAN.md](done/RUNNING-PLAN.md) | a clean stop, counters, new certificates without a restart, a guide and the first download | a log of every request: [LOG-PLAN.md](done/LOG-PLAN.md) |
| [LOG-PLAN.md](done/LOG-PLAN.md) | a log of requests, one line each, with logrotate, fail2ban and GoAccess in the guide | other forms, sending it elsewhere |
| [ACME-PLAN.md](done/ACME-PLAN.md) | certificates that the project gets from Let's Encrypt and renews itself | names with `*`, other authorities |
| [SPEED-PLAN.md](done/SPEED-PLAN.md) | larger files about 5 times faster for browsers, nearly 4 times with AES alone | several records per system call (S7) |
| [PQ-PLAN.md](done/PQ-PLAN.md) | a post-quantum key exchange (X25519MLKEM768) beside X25519, as current browsers offer | the groups with P-256 and P-384, the same for `certs`, vector instructions for more speed |
