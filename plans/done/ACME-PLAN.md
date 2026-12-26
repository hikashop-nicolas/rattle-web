# Automatic certificates · plan of 25 December 2026

Today certbot or lego obtains the certificates, a script copies them, and a signal tells tlsweb to read them. This plan makes it two lines in `rattle.conf`: the project gets and renews its certificates itself, as Caddy does.
HOSTS-PLAN.md and RUNNING-PLAN.md left it for later. The protocol is ACME (RFC 8555).

Status: C1 to C10 accepted on 25 December 2026, as recommended. C11 to C13, which phase 5 brought up, decided on 26 December 2026: as Caddy does. Finished on 26 December 2026. Built: SHA-384, the check of a P-384 signature, the check of another server's certificates up to a root, the client's side of TLS 1.3, ACME itself, and the program `certs` with tlsweb's side, tried together against Pebble. A real certificate from Let's Encrypt's test service came at the first try.

## How it would work

```
acme letsencrypt
acme_terms accepted
acme_webroot /srv/acme

host example.com www.example.com
root /srv/example
cert auto
```

A third small program, `certs`, runs beside `tlsweb` and `port80` and reads the same file. For each site with `cert auto` that has no certificate, or whose certificate should be renewed, it:

1. makes a new key and asks Let's Encrypt for a certificate for the site's names;
2. writes the answer to the challenge into the `acme_webroot` folder, where `port80` already serves it;
3. waits until Let's Encrypt has read it, sends the request and fetches the certificate;
4. checks it, and puts the key and the certificate in place, both at once (C11, C12).

tlsweb sees the new pair within a minute and uses it for new connections. Nothing restarts. certbot and lego keep working as today, for sites with a `cert` folder.

## What the others do

Read on 25 December 2026, from their documentation.

| | nginx | Caddy | Here, as proposed |
|---|---|---|---|
| Where | a module of its own, inside the server | inside the server | a program of its own |
| Turned on by | `acme_issuer` and `acme_certificate` | any site with a name | `acme` and `cert auto` |
| Challenges | HTTP-01, TLS-ALPN-01 | both, and DNS-01 with a plugin | HTTP-01 |
| Authority | the address one gives | Let's Encrypt, then ZeroSSL | Let's Encrypt, or its test service |
| Terms of service | `accept_terms_of_service` | not found in the page read | `acme_terms accepted` |
| Advice on when to renew (ARI, RFC 9773) | yes | yes, by its library | yes |

## What Let's Encrypt asks for

- **P-384 and SHA-384.** Its service signs with P-384 keys only: tried on 25 December 2026 on the real and the test service, which both refuse P-256 and RSA. Every signature up to `ISRG Root X2` is P-384 with SHA-384.
  So the client needs one new curve and one new hash, and no RSA. X25519, AES-128-GCM and TLS 1.3 are accepted, and those exist here. Signing with P-256, which the account key needs, exists too.
- **ZeroSSL needs RSA**, tried the same day.
- **Shorter lives.** Certificates last 90 days today, 64 from 10 February 2027 and 45 from 16 February 2028. Nobody will renew by hand.
- **Limits.** 5 failed checks for each name in an hour, 5 certificates for the same names in a week, 50 for each registered domain in a week. A client that repeats a mistake quickly locks its owner out.
- **No mail** any more when a certificate is about to expire (since June 2025). The program has to say it.

## What would be proved

1. The keys, of the account and of the sites, reach their own file and the signature, nothing else: no request, no line on stderr.
2. Nothing is sent to the authority, beyond the TLS handshake, before its certificate was checked: the chain to a root in the program, the name, the dates, and the handshake's signature.
3. The program writes only to the challenge folder, the account's folder and the folders of sites with `cert auto`.
4. A certificate is put in place only if it is for the new key and for the names of the site. Otherwise the old pair stays.
5. The time between two attempts keeps below the limits, whatever the authority answers.
6. tlsweb still never opens a connection to anyone but PHP, and uses a pair only if its certificate is for its key, as today.
7. SHA-384 is the standard's. For P-384: the check accepts exactly what the standard's equation accepts, in the way it is proved for P-256 today.

Tested, not proved: the whole exchange with Pebble, Let's Encrypt's own test server, and once by hand with the test service. That a certificate which was refused really was wrong.

## Decisions

| | Question | Choices | Recommendation |
|---|---|---|---|
| C1 | A program of its own, or inside tlsweb? | own / inside, as Caddy and nginx | **Own.** It talks to the outside, reads JSON and certificates of others, and may write keys. tlsweb does none of that today, and its proofs say so. One more program to start; the guide's Docker and systemd files do it |
| C2 | Which authorities? | Let's Encrypt / others too | **Let's Encrypt, and its test service (`acme letsencrypt-staging`).** Others need RSA, which can come later. Caddy has a second one if the first fails; here certbot remains the way out |
| C3 | Which challenge? | HTTP-01 / TLS-ALPN-01 / DNS-01 | **HTTP-01.** `port80` answers it already, with proofs. It needs port 80 open. No certificates for `*.example.com`: that needs DNS-01 and access to each DNS provider |
| C4 | On by itself, as with Caddy? | by itself / by a line | **By a line for each site**, `cert auto`. Nothing changes for who has certificates, and nobody contacts an outside service without knowing |
| C5 | Let's Encrypt's terms? | the `acme` line counts as a yes / a line of its own | **A line of its own**, `acme_terms accepted`, as nginx has. Without it `certs` does not start and says why |
| C6 | How does tlsweb learn of a new certificate? | HUP / it looks by itself | **It looks at the files once a minute**, only for sites with `cert auto`. In containers one program cannot signal another. HUP keeps working |
| C7 | A site whose first certificate is not there yet? | tlsweb does not start / it starts without | **It starts, and refuses connections for that name until the certificate comes**, some seconds later as a rule. The other sites work. A missing `cert` folder still stops the start |
| C8 | When to renew? | a fixed time / ask the authority | **Ask twice a day (ARI)**, and if there is no answer, when a third of the time is left. A new key each time |
| C9 | After a failure? | - | **Wait an hour, then twice as long each time, one day at most.** Each failure writes a line that says what the authority answered; a certificate with less than a week left writes one every day |
| C10 | Which roots does the program trust? | the system's list / its own | **Two of its own: `ISRG Root X2` (until 2035) and `Root YE`.** A few lines instead of 150 authorities, none of which should speak for Let's Encrypt. If Let's Encrypt changes roots, renewing stops until an update, with a month's warning on stderr, and certbot can take over |
| C11 | Where do the certificates that `certs` gets live? | in each site's own folder / in one folder for all | **One folder, `/certs/acme`, laid out as Caddy's**: a folder for each authority, and in it one for each site, named after its first name, as in `/certs/acme/AUTHORITY/example.com/example.com.key` and `.crt`. So a certificate of the test service is never taken for a real one. `certs` may write there and in the challenge folder, nowhere else; tlsweb only reads it. Another place with a line `acme_folder PATH` |
| C12 | How does tlsweb never use a new key with an old certificate? | two files, checked against each other / one file with both | **Two files, as Caddy.** Each is written under another name and then renamed: the key first, then the certificate. If the second fails, the old key is put back. Caddy's server has its pair in memory; ours is another program, so it can look in between. It then finds that the two do not belong together, keeps the pair it has, and looks again a minute later. If `certs` stops in between, it finds the same at its next start and asks for a new certificate |
| C13 | Must there still be a certificate in `/certs` for the default site, which answers unknown names? | yes, as today / no | **No, if a site has `cert auto`, as Caddy.** Without one, connections for unknown names, or with no name, are refused at the handshake. With files in `/certs`, nothing changes |

## Phases

1. **SHA-384 and P-384** (tls): the hash and the check of a signature, with proofs 7 and the standards' test vectors.
2. **Certificates of others** (tls): reading a chain, its names and dates, and checking it to a root. The largest risk, since these bytes come from outside.
   Built as `server_key` in `tls/src/chain.rt`. It takes the one kind of certificate that Let's Encrypt's service sends, and refuses every other: P-384 with SHA-384, exact names, no wildcard, nine authorities above the server's at most, each in its order.
   Proved: a key comes out only for a chain that is valid at that time, names the server and leads by signatures to a root (`server-key-sound`), and every item is the one encoding of its content (`item-exact`).
   Tried against OpenSSL with 6,000 certificates damaged before they were signed: it accepts nothing that OpenSSL refuses, but for damage in what nobody reads (the server's subject, serial numbers, unknown identifiers) and in the server's key, which the signature check of the handshake refuses.
   Left out: revocation (Let's Encrypt has no OCSP any more, and its service's certificates live 90 days), and the end dates of the two roots.
3. **The client's side of TLS 1.3** (tls): the handshake seen from the other end, tried against OpenSSL and nginx.
   Built as `tls/src/client.rt`. It offers one suite (AES-128-GCM), one group (X25519) and one signature algorithm (P-384 with SHA-384), so that a server's hello can only differ in its random bytes, its key and the order of two extensions.
   Proved: keys come out only once the server signed the whole exchange with the key of a certificate for the name asked, up to a root (`client-finish-sound`).
   Tried: OpenSSL, nginx, a server of our own that lies in 51 ways (`tests/client_openssl.py`), and on 26 December 2026 Let's Encrypt's own service, whose public directory it read, up to ISRG Root X2.
   It does not speak with tlsweb, whose own signatures are P-256: Let's Encrypt's service is what it is for.
   Left out: resumption, a change of keys during a connection, HelloRetryRequest and certificates for the client. Each is refused.
4. **ACME itself**: a small JSON reader, the signed requests, the certificate request, name lookup, and proofs 1, 2 and 5. Tried against Pebble.
   In four steps, each with its proofs before the next:
   - **Keys** (tls): signing a message with P-256, and the certificate request for a site's names. The keys stay secret values up to the signature, which is what proof 1 rests on. OpenSSL reads the requests and checks them. Built: `tls/src/sign.rt`.
   - **Words** (a new library, `acme`): base64 for addresses, the signed envelope of a request (RFC 7515), and a JSON reader that finds one named value. It refuses a name that stands twice, and a text with an escape where an address or a token is expected. The token must be made of the letters that RFC 8555 allows, since it becomes the name of a file. Built: `acme/`, but for the check of the token, which belongs to the steps.
   - **Steps** (`acme`): what to send next, as a function of what was answered, with no network in it: directory, account, order, challenge, request, certificate. The number of requests in one attempt is limited, a "busy" answer waits, and the time of the next attempt follows C9 (proof 5). Built: `acme/src/steps.rt`, with the check of the token.
   - **The conversation** (a test program): name lookup, the connection of phase 3, and Pebble with a P-384 certificate of our own making. Every address that the authority names must be at the host that we asked first, so no answer can send us elsewhere. Built: `tlsprobe/src/talk.rt` and `tests/acme_pebble.py`.
   Proof 1 is so far a matter of types: the library that writes the requests is never given a key, and a key is a secret value whose only ways out are its public key and its signatures. That the program of phase 5 puts a key into its own file and nowhere else is for that phase.
   Requests go out as HTTP/1.0, one to a connection. So a body has no chunks, and ends where the server signs that it ends.
5. **The program and tlsweb's side**: the lines of `rattle.conf`, writing files, looking once a minute, starting without a certificate; proofs 3, 4 and 6.
   Built: the library `authority/` (the conversation, the files, the program's loop), the program `certs/`, `tls/src/issued.rt` (is this certificate for this key and these names), `http/src/acmeconf.rt` (the lines), and `tlsweb/src/renew.rt`.
   Proved: a certificate is accepted only for the key and the names that were asked for (`issued-sound`); a key file reads back as its key (`key-back`); no site serves the folder of the keys (`keys-apart`); tlsweb uses a pair only if its certificate is for its key (`life-fits`), a renewal never takes a certificate away (`renewed-keeps`), and a name without a certificate gets no answer (`replied`, `specs/Requests.antt`).
   Not proved: that `certs` writes only where proof 3 says, and in the right order. Its parts are proved and the whole is tested (`tests/certs_pebble.py`), since it is a program with a clock, a network and files, and none of it runs inside the server.
   Tried: 26 checks with Pebble and certificates that live a minute: the first certificates, renewals, a restart, files that do not belong together, and tlsweb beside it from before the first certificate.
6. **Hostile answers, a year in a minute, the guide**: an authority that lies, stops or answers nonsense; renewals with a clock that runs fast; the Docker and systemd files; a real certificate from the test service.
   Built:
   - **An authority that lies** (`tests/certs_lies.py`): 38 lies all along the conversation, and 7 wrong certificates. Each attempt ends in time, no challenge file stays, and the certificates that were there stay.
     It brought up one weakness: an authority that sends a byte now and then could hold `certs` up for ever. An attempt now has a limit of 5 minutes, and 30 seconds more for each name.
   - **A year of renewals** (the same test, which now goes through 190 days), with a clock that jumps: a certificate every two months, five days without an authority, and files that are deleted. No moment without a good certificate, but for the deleted files.
   - `certs` looks at its files in every round, so it replaces deleted ones and pairs that do not belong together; after a certificate it waits an hour at least, whatever becomes of the files. tlsweb takes a certificate as new only with its key.
   - **Advice on when to renew** (C8, RFC 9773): asked twice a day. It can only bring a renewal forward, never put it off, and never to less than two days (or a third of the time) after the last one: proved, `advice-waits`.
     So an authority that always says "now" does not lead a site into its limits. The order names the certificate it replaces, except after a failure. Tried with nine kinds of advice, good and bad.
   - **The guide** (`docs/running.md`, `docs/config.md`), with its Docker and systemd files, both started as written.
   - **A real certificate** from Let's Encrypt's test service, on 26 December 2026, on a public server: there 16 seconds after `certs` started, at the first try, for one name, valid for 64 days.
     tlsweb took it within a minute. A restart kept the account and the certificate. The service advised a renewal with 21 days left, and `certs` chose a moment in the time it named.
     Another server had port 80 there, and passed `/.well-known/acme-challenge/` on to `port80`. The real service was not asked: it has the same protocol, addresses of its own and stricter limits.
     It brought up one flaw: as the first process of a container `certs` did not hear that it should stop, so Docker killed it after a while. Now it ends at once, whatever it is doing.

Each phase is merged on its own. Nothing is offered in the guide before phase 6.

## Not in this plan

- Certificates for a visitor's name on demand, as Caddy can.
- Wildcards (DNS-01), addresses instead of names, other authorities.
- Several machines sharing one account. Several copies of tlsweb on one machine are fine: one `certs` serves them all.
- Revoking a certificate. certbot can do it with the site's key.
