# rattle.conf

Installing, updating, separate users for each site and what to do when something is wrong: [running.md](running.md).

tlsweb reads `/config/rattle.conf` once at start. Without the file it serves its built-in page, as before.
With it, it serves the files of one folder, of more folders under URL prefixes, and of other sites by
host name (STATIC-PLAN.md, MAPPINGS-PLAN.md and HOSTS-PLAN.md have the design and the proofs).

```
# The default site: localhost, rattle-web.example.com, and requests without a host
root /srv/site
index index.html
location /docs /srv/docs
location /docs/api /srv/api-reference

# Sites by host name: each host line starts a site, and the lines after it belong to it
host a.example.com www.a.example.com
root /srv/a
location /docs /srv/a-docs

host b.example.org
root /srv/b
index home.html

# A wildcard: one label before .c.example.net (www.c.example.net, not a.b.c.example.net or c.example.net)
host *.c.example.net
root /srv/c

# A site that only redirects: no root
host old.example.com
redirect /* 301 https://a.example.com/*
```

## Format

- One directive per line: a name, then its value, separated by spaces or tabs.
- A line that starts with `#` is a comment. Blank lines are allowed, and so is a CR before the LF.
- The file is at most 64 KiB. There is no other cap on sites, names or locations: the tables are sized
  from the file at start. Each site's root and each location is a descriptor held open for the life of
  the process, so they count against the open-files limit (`ulimit -n`); a folder that cannot be opened,
  for that reason too, stops the start with its line.

## Directives

| Name | Value | Rule |
|---|---|---|
| `root` | the site's folder | Required, once (a `host` site with a `redirect /* ...` line may leave it out). An absolute path of safe segments (see below), at most 1024 bytes. The folder must open when the server starts. |
| `index` | the file served for a folder | At most once; default `index.html`. One safe segment. |
| `location` | a URL prefix, then a folder | Any number, in any order. The prefix is an absolute path of safe segments without `%` and without a final `/` (`/` alone is not a prefix: `root` is the catch-all), at most 1024 bytes, given once in its site. The folder is a path as for `root`, and must open when the server starts. |
| `host` | one or more host names | Starts a site; any number of sites and names. The `root`, `index` and `location` lines after it, up to the next `host` line, are that site's, with the rules above. A name is letters, digits, `-` and `.`: labels of 1 to 63 bytes that neither start nor end with `-`, at most 253 bytes, no final dot, no port. A wildcard is `*.` then such a name, and stands for exactly one label in its place. Names are compared without case, and each is given once in the file (a wildcard too). `localhost` and `rattle-web.example.com` belong to the default site unless a host site is given one: then that site serves it. |
| `cert` | the host site's certificate folder, or `auto` | In a host site only, at most once. `auto`: the certificate [comes by itself](#certificates-by-themselves). Else a path as for `root`. The server reads `FOLDER/privkey.pem` (one PEM P-256 key) and `FOLDER/fullchain.pem` (the chain, leaf first) when it starts and [on HUP](#new-certificates): the layout certbot (`/etc/letsencrypt/live/NAME/`) and lego write. A host site without `cert` uses the default pair. |
| `redirect` | an old address, a code, a new address | Any number, in any order, in the default site or a `host` site: see [Redirects](#redirects). |
| `header` | an optional address, a field's name and its value | Any number, in any order, in the default site or a `host` site: see [Extra fields](#extra-fields-on-replies). |
| `compress` | `on`, `off`, or a level from 1 to 9 | At most once in the default site and in each `host` site; `off` without it: see [Compression](#compression). |

Three lines are about the whole server, each at most once and before the first `host` line:

| Name | Value | Default |
|---|---|---|
| `connections_per_address` | how many connections one client address may have at once, 0 to 4096; `0` is no limit | 64 |
| `ipv6` | `on`: visitors over IPv6 and over IPv4, on the same port. `off`: IPv4 only | `on` |
| `counters` | how many seconds between two lines of [counters](#counters) in the log, 1 to 86400, or `off` | 300 |

**IPv6.** port80 follows the `ipv6` line too. Where Linux has no IPv6, both programs serve IPv4 alone; any other failure to open the port stops the start. **Your firewall has
its own rules for IPv6**: open or close port 443 (and 80) there as you did for IPv4, and in Docker turn IPv6 on for the network. Visitors come over IPv6 once the domain has an AAAA
record. Refusals, with exit code 27: `ipv6: on or off`, `ipv6: given twice` and `ipv6: before the first host line`.

For `connections_per_address`, all the IPv6 addresses with the same first 64 bits are one client: a home or a server usually has that many to itself.

A connection over the limit is closed at once, before the TLS handshake. The count is per process: four copies on one port allow an address up to four
times the number. Everyone behind one address (an office, a mobile operator, a proxy in front of tlsweb) shares it, so raise it or write `0` there. Refusals,
with exit code 27: `connections_per_address: one number, 0 (no limit) to 4096`, `given twice` and `before the first host line`.

A process holds 256 connections. When all places are taken, a new client gets the place of the connection that has been idle longest: its handshake is over and
no request is being sent or answered. It is told so (GOAWAY over HTTP/2, close_notify), and a browser opens another by itself. With none idle, the new one is closed.

The lines before the first `host` line are the default site, which answers `localhost`,
`rattle-web.example.com` and requests without a host name; it needs its `root` even when there are host
sites. A file without a `host` line serves exactly as before.

The default site's certificate and key are `/certs/fullchain.pem` and `/certs/privkey.pem`, as without a
config. If a site has `cert auto`, they may be missing: a name that has no certificate then gets no answer.

<a id="new-certificates"></a>**New certificates.** Those of `cert auto` are noticed within a minute. The others are renewed by something outside (certbot, lego: [an example](#certificates-that-renew-themselves)). Then the signal HUP makes tlsweb
read every pair and the ticket key again, without a restart:

```bash
docker kill -s HUP NAME
```

If all is good, it writes `tlsweb: new certificates` to its log and gives them to the connections that come next; open connections, downloads included, go on with what
they began with. If anything is wrong, nothing changes: one line says what, as at a start (`rattle.conf:5: cert: ...` for the site whose `cert` is on line 5, `/certs: ...` for the default
pair or the ticket key), and the next one says `tlsweb: the old certificates stay`. Send it to every copy. HUP does not read `rattle.conf` again: a new site needs a restart.

Now and at a start, the first certificate in `fullchain.pem` must be for the key beside it, as nginx asks too: a signal that comes when only one of the two files is new
changes nothing. Dates and names are not checked. A change takes about 1 to 2 ms for each pair, during which that copy answers nobody.

**Stopping.** `docker stop`, systemd and Ctrl-C (the signals TERM and INT) end both programs cleanly, with exit code 0. tlsweb takes no new connection from then on
(another copy on the same port, if there is one, gets them), closes connections that wait for nothing, and lets requests in progress finish for up to 30 seconds. What is left
then is cut, and its client sees that the reply is not whole. Docker itself waits only 10 seconds before it kills a program, so give it more: `--stop-timeout 35` with
`docker run`, `stop_grace_period: 35s` in a compose file. `port80` stops the same way and takes 5 seconds at most. If Linux refuses the descriptor for these signals, the start stops with exit code 10.

<a id="counters"></a>**Counters.** tlsweb writes a line of numbers to its log (stderr, so `docker logs`) every 5 minutes, when it stops, and whenever you ask with the signal USR1:

```bash
docker kill -s USR1 NAME
```

```
tlsweb: open 41, at PHP 6, waiting for PHP 0 | since start: accepted 90211, over the limit per address 12, no place 0, idle ones ended to make room 0, timed out 310, requests 412877, PHP failed 3, log lines lost 0
```

| Number | What it is | When it is high |
|---|---|---|
| `open` | connections being served now, 256 at most | Near 256, run more copies |
| `at PHP` | requests PHP-FPM is working on, 64 at most | PHP is what is slow: look at its own log |
| `waiting for PHP` | requests that wait because 64 are there already | The same, and visitors feel it |
| `accepted` | connections taken from Linux, those closed at once included | |
| `over the limit per address` | closed at once because their address had `connections_per_address` already | One client asks for a lot, or many people share an address: see above |
| `no place` | closed at once because all 256 places were busy, so nobody could make room | Run more copies |
| `idle ones ended to make room` | idle connections closed for a new client | Harmless; often, run more copies |
| `timed out` | connections closed in the middle of something because the client was too slow | Scanners do this all day. A jump with real visitors is a network problem |
| `requests` | requests that got a reply, whatever its status: files, PHP pages, redirects, refusals | Its growth between two lines is your traffic |
| `PHP failed` | requests for which PHP could not be reached, died, took too long, or had no free place in time: the visitor got a 502, 503 or 504, or half a page. An error page that PHP itself writes is not one | Any growth: read the log of PHP-FPM, which has the reason |
| `log lines lost` | lines that did not get into a [log](#log), because its reader was too slow or the disk was full | Look at the disk, or at what reads the log |

The numbers are of one process, so each copy writes its own. With `counters off` nothing comes by itself, and USR1 still answers. If nobody reads stderr and its pipe is full, a line is lost
and the server goes on: before each line it asks Linux whether there is room. Refusals, with exit code 27: `counters: off, or 1 to 86400 seconds`, `given twice` and `before the first host line`.

<a id="log"></a>**A log of requests**, as nginx writes one. [How to set it up](running.md#requests), with a new file every day, who guesses passwords kept out, and statistics.

| Name | Value | Default |
|---|---|---|
| `log` | a file as an absolute path of safe segments, `stdout`, or `off`. At most once before the first `host` line, for all sites, and at most once in each `host` site, for that one | `off` |
| `log_query` | `on`, or `off` to leave out the part of an address after `?`. In the same places | `on` |

Several sites, and several copies of tlsweb, may share a file. The server makes a missing one with mode 0640, never the folder, and always writes at the end. On HUP it opens every path again,
so that `logrotate` can rename the files; if one cannot be opened, the old one stays in use and a line on stderr says so. The files lie outside every folder that a site serves, so that no visitor
can download them; a symbolic link that leads into one is not noticed. Refusals, with exit code 27: `log: off, stdout, or the file as an absolute path of plain names`, `log: the file is in a folder that a
site serves`, `log: the file cannot be opened`, `log_query: on or off`, and for both `given twice in a site`.

Lines are written together, once 4,096 bytes wait or after a second or so, so a line can take up to two seconds to appear; the signal USR1 writes them at once. A server that is killed loses those that wait.

One line for each reply, when it is over, in the "combined" form of nginx and Apache with two more fields: the site as the visitor asked for it, and the seconds from the request to the end of the reply.

```
203.0.113.7 - - [25/Dec/2026:10:15:02 +0000] "GET /blog/ HTTP/1.1" 200 18332 "https://example.com/" "Mozilla/5.0 (X11)" "rattle-web.example.com" 0.182
```

The bytes are those of the content, without the head. ` cut` at the end marks a reply that did not leave whole, and the status 499 a visitor who left before any reply, as with nginx. A request that could not be read
has its first line and `-` in the other fields, in the log of the default site. Over HTTP/2 each request of a connection has a line of its own,
with `HTTP/2.0`; one that the server resets before a reply has the mark `cut` and the status 400 (malformed), 408 (its content did not come in time) or 500 (the rest, also an upload to PHP that stopped for 10 seconds). Everything but plain printable characters is written as `\x0A`, and what is too long ends in `...`.

A safe segment is not empty, does not start with `.`, has no `/`, `\`, NUL or other control byte, and
is at most 255 bytes.

## Redirects

`redirect OLD CODE NEW` answers a request for `OLD` with the code and `NEW` in `Location` (REDIRECTS-PLAN.md).

```
redirect /old-page.html 301 /new-page
redirect /blog/* 301 /news/*
redirect /shop/* 302 https://shop.example.com/*
redirect /help 302 /contact?from=help
```

- **`OLD`** is an address of the site, from its first `/`, without a query, written plainly or percent-encoded (`/caf%C3%A9` and `/café` are
  the same line). Alone, it is that one address: `/old` is not `/old/`. With `/*` at its end it is the folder and all that is in it:
  `/blog/*` takes `/blog`, `/blog/` and `/blog/a/b`, never `/blogs`. `/*` is the whole site.
- **`NEW`** is `/path` on the same site, or `http://` or `https://`, a host name, an optional port and an optional path. With `/*` at its end
  (only when `OLD` has it) the rest of the address follows, as the client sent it; without, everything goes to that one address. Characters
  outside ASCII must be percent-encoded, at most 2048 bytes.
- **The query** of the request is kept: added after `?`, or after `&` when `NEW` has a query. A `?` alone at the end of `NEW` drops it.
  `[ ] | \ ^ { }` and the backtick are percent-encoded in `Location`.
- **Which line wins**: the one for exactly this address, else the longest folder. The order of the lines does not matter.
- **Before anything else**: a redirect wins over a file, a `location`, a script and `front`, and nothing is looked up. A request refused
  anyway (400, 404 for `..` or a dotfile, 421 for another site's name) is not redirected.
- Every method is redirected, except `CONNECT`, `TRACE` and `OPTIONS *`.

| Code | Meaning | Browsers remember it | A form's `POST` |
|---|---|---|---|
| 301 | moved for good | yes, for a long time | is sent again as `GET`, without its content |
| 302 | elsewhere for now | no | is sent again as `GET`, without its content |
| 303 | the answer is over there | no | is sent again as `GET`, without its content |
| 307 | elsewhere for now | no | is sent again as it was |
| 308 | moved for good | yes, for a long time | is sent again as it was |

**Try a new line with 302 first.** Browsers keep a 301 and a 308 for months, and a wrong one cannot be taken back from the server. Search
engines move a page's rank with 301 and 308.

**Loops.** At start every line is followed inside the file; more than 10 redirects in a row stop the start with the line. Two kinds are not
seen: a loop through another server (`/a` here to a site that sends back to `/a`), and one that depends on a longer address than the line's own
(`redirect /a/* 302 /a/b/*` is refused, but not every such pair of lines is). Browsers stop those after about 20.

**A site without `root`**: a `host` site with a `redirect /* ...` line needs no folder. A browser checks the certificate before it follows, so
the old name must be in the default certificate, or the site needs its own `cert`.

**A large upload** to a redirected address over HTTP/1.1 may end in a connection error instead of the redirect, as with a 413: the reply is
sent at once and the connection closes while the client still writes. Over HTTP/2 the reply arrives.

**From `http://` to `https://`** is not a `redirect` line: `port80` does it for every name of the file (see "Plain HTTP"). `redirect` lines apply over
HTTPS only, so `http://old.example.com/x` goes to `https://old.example.com/x` first, and from there where the line says.

## Who may come in

`allow` and `deny` say which visitors may have which addresses of a site (ACCESS-PLAN.md). Everybody else gets a 403.

```
allow /wp-admin/* 203.0.113.0/24
allow /wp-login.php 203.0.113.0/24
allow /wp-admin/admin-ajax.php all
deny /xmlrpc.php
deny /* 198.51.100.7 192.0.2.0/24
```

| Line | Meaning |
|---|---|
| `allow PATH WHO...` | only these visitors may have it |
| `allow PATH all` | everybody may, even inside a folder that is closed to most |
| `deny PATH` | nobody may |
| `deny PATH WHO...` | these visitors may not, everybody else may |

- **`PATH`** is written as `redirect`'s `OLD`: `/x` is that one address, `/x/*` the folder and all that is in it, `/*` the whole site. `/x` also covers `/x/`.
- **`WHO`** is an address, IPv4 or IPv6, or a range such as `203.0.113.0/24` or `2001:db8::/32`, or several of them, of both kinds if needed. The address in a range ends in zeros where the range leaves off.
- **`all` is both kinds.** A line that lists only IPv4 addresses lets no IPv6 visitor in, and `deny` with somebody's IPv4 address does not refuse the same person over IPv6: list both.
  An IPv4 address is written with dots, never as `::ffff:203.0.113.7`: a visitor who comes that way is treated as the IPv4 address, everywhere.
- **`deny PATH WHO...` always holds**, there and below, whatever another line allows.
- **Of the other three, the most specific path decides**: the exact address, else the longest folder. Without any, everybody may come in.
  The order of the lines does not matter, and each `host` block has its own.
- **What the reply comes from is checked as well**: `deny /xmlrpc.php` also refuses `/xmlrpc.php/x`, which runs that script, and `deny /private/index.html` also refuses `/private/`.
  So `deny /index.php` closes a whole WordPress or Joomla site, because every page without a file of its own runs `index.php`.
- Two addresses that show the same file, through two `location` lines, need a line each.
- **Redirects come first**: a `redirect` line answers a visitor who would be refused. The address it leads to has its own rules.
- **The visitor's address is the one of the connection.** `X-Forwarded-For` and `Forwarded` are never read, because anyone can write them. Behind a proxy or a CDN every visitor has the
  proxy's address, so these lines cannot tell them apart there.
- The 403 is the same whether the file exists or not. When the address itself is refused, nothing is opened and PHP is not asked.
- Plain HTTP (`port80`) does not read these lines: it holds nothing but redirects to `https://` and certificate challenges.

Refusals at start: `allow and deny: the address is an absolute path without a query, /* only at its end`, `allow and deny: who is all, an address or a range: 203.0.113.0/24, 2001:db8::/32`,
`allow and deny: the range has bits set after its prefix`, `allow and deny: write IPv4 as 203.0.113.7, not inside an IPv6 address`, `allow: all stands alone`,
`deny: to refuse everybody, give the address alone`, and `allow and deny: address given twice in a site` for two lines of the kind where the most specific one decides.

## Extra fields on replies

`header [WHERE] NAME VALUE` adds a field to a site's replies (ACCESS-PLAN.md).

```
header X-Frame-Options SAMEORIGIN
header X-Content-Type-Options nosniff
header Referrer-Policy strict-origin-when-cross-origin
header Strict-Transport-Security max-age=31536000
header /wp-content/* Cache-Control max-age=2592000
header *.svg Content-Security-Policy script-src 'none'
```

- **`WHERE`** is an address of the site (`/page`), a folder and all that is in it (`/wp-content/*`), or the last extension of the address asked for
  (`*.svg`, which also takes `.SVG`). Without it the line is for the whole site.
- **The value** is the rest of the line, up to its end: printable ASCII, spaces and tabs. `#` and quotes are part of it.
- **Lines with different names add up.** For one name, one line counts: the address itself, else the extension, else the longest folder, else the
  whole site. The order of the lines does not matter.
- **On which replies**: all those of the site, files, PHP's, redirects, 403, 404 and 502. Not on a request that is refused before the site's lines are
  read: a malformed one, a name that is not served (421), an address with `..` or a dotfile.
- **When PHP sends the field itself, PHP's stays** and the line does nothing on that reply. The application knows its page better.
- **A line never repeats or changes a field the server sends already**, with two exceptions:
  - `Cache-Control` on a file (200, 206, 304) takes the line's value in place of `no-cache`. PHP's replies, errors and redirects keep theirs: a visitor's
    page must not end up in a cache because of a folder's line.
  - `Strict-Transport-Security` takes the line's value in place of `max-age=86400`, on every reply. It is for the whole site only, and one that PHP sends
    is left out.

**Caching for WordPress and Joomla.** Without a line the browser asks again for each file, and gets a short 304. These lines let it keep them, for 30 days
here; both add the version to the address of their own scripts and styles, so an update is seen at once. A picture replaced under the same name is not,
until the time is over.

```
# WordPress
header /wp-content/* Cache-Control max-age=2592000
header /wp-includes/* Cache-Control max-age=2592000
# Joomla
header /media/* Cache-Control max-age=2592000
header /images/* Cache-Control max-age=2592000
```

**Try a long `Strict-Transport-Security` with a short time first.** Browsers keep it, with `includeSubDomains` for every name below the site's, and it
cannot be taken back before its time.

Refused at start, because these fields describe the message or belong to the server: `Connection`, `Keep-Alive`, `Proxy-Connection`, `Transfer-Encoding`,
`TE`, `Trailer`, `Upgrade`, `Content-Length`, `Content-Type`, `Content-Encoding`, `Content-Range`, `Accept-Ranges`, `Vary`, `ETag`, `Last-Modified`, `Date`, `Location`, `Allow`,
`Status`, `Set-Cookie`, `WWW-Authenticate` and all that begin with `X-Accel-`. Also refused: `X-Content-Type-Options` with another value than `nosniff`, a
name given twice for the same place, and more than 8192 bytes of fields in a site (each counts its name, its value and 8).

A site with one of these lines takes the longer road for its files, as one with a `redirect` does.

## Compression

`compress on` sends a site's files and PHP's pages with gzip to clients that accept it, over HTTP/1.1 and HTTP/2 (COMPRESSION-PLAN.md). `on` is level 2; a higher level makes files smaller and costs more CPU time.

```
root /srv/www
compress on
```

- It takes text-like types of 512 bytes and more: HTML, CSS, JavaScript, JSON, XML, SVG, plain text, CSV, WebAssembly, TTF and OTF fonts and icons. Pictures, videos, WOFF fonts and archives are compressed already and go out as they are.
- Files are compressed again for each request, and nothing is kept on disk.
- A request with a `Range`, or over HTTP/1.0, gets the file as it is. So does an HTTP/2 stream whose window is below 1,024 bytes.
- Every reply about such a file says `Vary: Accept-Encoding`, so that a cache keeps both forms apart. So does every such reply from PHP.
- PHP's replies are compressed when their `Content-Type` is one of these types, whatever the status. Not when PHP says that they are shorter than 512 bytes, has compressed them itself, or sends `Cache-Control: no-transform`. What PHP flushes is sent at once, in a piece of its own.
- A page that may hold a visitor's secret is not compressed when another site asks for it: the request has `Cookie` or `Authorization`, and `Sec-Fetch-Site` says anything but `same-origin` or `none`. Compressed lengths could tell that site something about the page (the BREACH attack).
- PHP's `ETag: "x"` goes out as `W/"x-gz"` on a compressed page. When the browser sends it back, PHP is told its own `"x"`, so that WordPress still answers 304.

Refusals at start: `compress: on, off or a level from 1 to 9` and `compress: given twice in a site`.

## Plain HTTP (PORT80-PLAN.md)

tlsweb speaks TLS only. `port80`, a second small program, answers plain HTTP beside it: a 308 to `https://` with the same name, path and query, or a
certificate client's HTTP-01 challenge. It never serves a site, and holds no key. It reads the same file, `/config/rattle.conf`, whose `host` lines say
which names it redirects; another name gets 421. `server_port`, unless 443, is in the addresses it sends clients to.

Three lines are its own. tlsweb reads them, refuses a mistake in them, and does nothing else with them. (`connections_per_address` and `counters` are tlsweb's alone; `ipv6` is for both.) Each at most once, before the first `host` line:

| Name | Value | Default |
|---|---|---|
| `http_port` | the port for plain HTTP, 1 to 65535 except 8443, which is tlsweb's | 8080 |
| `acme_webroot` | the folder a certificate client writes its HTTP-01 challenges beneath, an absolute path of safe segments as `root`'s. Outside every site. | none |
| `http_connections` | how many plain HTTP connections may be open at once, 16 to 4096 | 512 |

Refusals, with exit code 27: `http_port: one port, 1 to 65535`, `http_port: 8443 is the port tlsweb listens on`, `acme_webroot: the folder is an
absolute path of plain names`, `http_connections: one number, 16 to 4096`, and for each name `given twice` and `before the first host line`.
`port80` alone also refuses a folder it cannot open: `acme_webroot: the folder cannot be opened`. A port it cannot have is exit code 3, and stderr
says why: `port80: port 80: no permission` or `already in use`.

**Port 80 without root.** In a container with published ports, keep 8080 and publish `80:8080`. Elsewhere use `http_port 80` and give the program
the right to it: `AmbientCapabilities=CAP_NET_BIND_SERVICE` with systemd, or `net.ipv4.ip_unprivileged_port_start=80`.

**Limits.** One request per connection; 10 s to send its head, 10 s to take the reply, 2 s for what still comes after it. When every place is taken the
oldest connection makes room. No log.
Give it a processor limit as well (`--cpus 0.25` with Docker), so that a flood of port 80 cannot take HTTPS's share.

**Trying the challenge folder by hand.** Only a real challenge answer leaves it: the file must hold its own name, a dot and 43 letters, digits, `-` or `_`.

```sh
t=test-test-test-test-test; mkdir -p /srv/acme/.well-known/acme-challenge
printf '%s.%043d' "$t" 0 > "/srv/acme/.well-known/acme-challenge/$t"
curl -i "http://example.com/.well-known/acme-challenge/$t"
```

**Behind a proxy that ends TLS** and passes plain HTTP on, `port80` would send the client back to `https://`, so to the same proxy, for ever. Such a proxy must
use HTTPS towards tlsweb. A server that already owns port 80 can redirect by itself, and `port80` then need not run. For nginx:

```
server {
    listen 80 default_server;
    location ^~ /.well-known/acme-challenge/ { root /srv/acme; }
    location / { return 308 https://$host$request_uri; }
}
```

## <a id="certificates-by-themselves"></a>Certificates that come by themselves (ACME-PLAN.md)

`certs`, a third small program, gets the certificates of the sites with `cert auto` from [Let's Encrypt](https://letsencrypt.org) and renews them. [running.md](running.md#certificates) shows how to start it.

```
acme letsencrypt
acme_terms accepted
acme_webroot /srv/acme
root /srv/site

host example.com www.example.com
root /srv/example
cert auto
```

Each at most once, before the first `host` line:

| Name | Value | Default |
|---|---|---|
| `acme` | `letsencrypt`, or `letsencrypt-staging`: its test service, whose certificates no browser accepts | none, needed for `cert auto` |
| `acme_terms` | `accepted`: you have read and accept [Let's Encrypt's terms](https://letsencrypt.org/repository/) | none, needed with `acme` |
| `acme_webroot` | the folder where Let's Encrypt's checks are answered, [by `port80`](#plain-http-port80-planmd) | none, needed with `acme` |
| `acme_folder` | the folder for keys and certificates, an absolute path of plain names | `/certs/acme` |

- **One certificate for each `host` line,** for all of its names. Every one of them must lead to this server, and port 80 must be open: Let's Encrypt looks for a file at each name.
  A name with `*` cannot have one this way.
- **When.** At once for a site without one, and when a third of its time is left. Twice a day `certs` asks Let's Encrypt whether a certificate should be renewed earlier, for example
  because it will be revoked, and does so, but never within two days of the last one. After a failure it waits an hour, then twice as long each time, a day at
  most, because Let's Encrypt allows 5 failed checks of a name in an hour. A restart tries again at once, so do not restart it in a loop.
- **Until the first one is there,** visitors of that name get no answer. The other sites work.
- **Where.** `/certs/acme/AUTHORITY/example.com/example.com.key` and `.crt`, after the first name of the `host` line, and the account's key in `_account`. Only their owner may read
  them. No site may serve that folder: tlsweb then does not start.
- **If something is wrong** with a new certificate, the old one stays: one for another key or name, one that is not valid today, half a file.

It keeps only what it needs: the account has no mail address, and Let's Encrypt learns the names, which it publishes with every certificate.

Refusals, with exit code 27, in each of the three programs: `cert auto: needs a line acme letsencrypt before the first host line`, `acme: needs a line acme_terms accepted`,
`acme: needs an acme_webroot, where the authority's checks are answered`, `cert auto: a site serves the folder of the keys, or one that holds it`,
`cert auto: not for a name with *, which needs a cert folder`, and for each name what it takes, `given twice` and `before the first host line`.

### Certificates that renew themselves

With certbot or lego, for a name with `*`, another authority, or if you have them already. An example with certbot; lego is the same with `--http --http.webroot /srv/acme --key-type EC256`. The file:

```
root /srv/site
acme_webroot /srv/acme

host example.com www.example.com
root /srv/example
cert /certs/example
```

`port80` first. It never looks at `cert` folders, so it starts before the first certificate exists. Mount `/srv/acme` itself, not a folder inside it: certbot
deletes and makes those again.

```sh
docker run -d --name port80 --restart unless-stopped -p 80:8080 --cpus 0.25 --user 65532 --read-only --cap-drop ALL \
  -v /srv/rattle/config:/config:ro -v /srv/acme:/srv/acme:ro IMAGE /port80
```

A deploy hook, `/etc/letsencrypt/renewal-hooks/deploy/tlsweb.sh`, executable. certbot runs it after every new certificate. It is needed because certbot keeps keys for
root only, and because tlsweb reads new certificates only [when it is told to](#new-certificates):

```sh
#!/bin/sh
set -e
case "$RENEWED_LINEAGE" in */example.com) to=/srv/rattle/certs/example ;; *) exit 0 ;; esac
mkdir -p "$to"
for f in privkey.pem fullchain.pem; do
  install -o 65532 -g 65532 -m 0400 "$RENEWED_LINEAGE/$f" "$to/$f.new"
  mv "$to/$f.new" "$to/$f"
done
for c in tlsweb-1 tlsweb-2; do
  if docker inspect "$c" >/dev/null 2>&1; then docker kill -s HUP "$c"; fi
done
```

Then the first certificate, and after it tlsweb:

```sh
certbot certonly --webroot -w /srv/acme --cert-name example.com -d example.com -d www.example.com --key-type ecdsa --elliptic-curve secp256r1
```

`--elliptic-curve secp256r1` matters: tlsweb reads P-256 keys only, and certbot 5.12 makes P-384 ones unless told. With another kind in `/certs`, tlsweb stops at start and
says `/certs: expected one P-256 key in privkey.pem and a chain for it in fullchain.pem (certbot: --elliptic-curve secp256r1)`. certbot remembers all of this for `certbot renew`,
which its package runs on a timer; `certbot renew --dry-run` tries it. To add a site later, run certbot for its name first (challenges are answered for any name), then
add its `host` block and restart both programs. Wildcard certificates need another kind of challenge, DNS-01.

## PHP sites (PHP-PLAN.md)

Served over HTTP/1.1 and HTTP/2, scripts and static files alike.

A site block is the default site (the lines before the first `host` line) or a `host` block. In each:

```
root /srv/wordpress
php /run/fpm/php-fpm.sock
front / /index.php
static /wp-content/uploads
index index.php index.html
compress on
```

| Name | Value | Rule |
|---|---|---|
| `php` | PHP-FPM's Unix socket | At most once per block. An absolute path of safe segments, at most 107 bytes. Not checked at start: a missing socket is a 502 per request. Unix sockets only. The site's root must have the same path in tlsweb and in FPM (`SCRIPT_FILENAME` is the root, then the script). |
| `front` | a URL prefix, then a script | The front controller, used when the path names nothing (nginx `try_files $uri $uri/ /index.php`). At most 16 per block, only with `php`. The prefix is `/` or a prefix as `location`'s; the script an absolute path of safe segments whose last, and only the last, ends in `.php`. The line with the longest whole-segment prefix of the path wins. |
| `static` | a URL prefix | A folder where PHP never runs: a `.php` under it is 404, never run and never sent. At most 16 per block, only with `php`, a prefix as `location`'s. List every upload folder (`/wp-content/uploads`, Joomla's `/images`), and set `security.limit_extensions = .php` in FPM (its default). |
| `index` | one to four file names | Tried in order for a folder. Default `index.php index.html` with `php`, else `index.html`. A name ending in `.php` sends the folder to PHP. |
| `body_max` | a size in bytes | At most once per block, only with `php`. Digits with an optional `k`, `m` or `g` (powers of 1024), at least 1, at most 2^63 - 1 bytes. A request sent to PHP whose length is larger gets 413 before any byte goes to FPM: the declared length, or the decoded length of a small chunked body (at most 16384 bytes as sent, chunk framing included; a longer one gets 411, so an upload whose content is just under 16384 bytes can get 411 too). Without it, php.ini's `post_max_size` decides. Files keep their own limit. |

One more line, before the first `host` line and at most once: `server_port PORT` (1 to 65535, default
443), the port clients use, sent to PHP as `SERVER_PORT` (tlsweb listens on 8443 behind the public port).

Refusals have their own reasons, still with exit code 27: `php: given twice in a site`, `php: the socket
is an absolute path of plain names, at most 107 bytes`, `front: the script is an absolute path of plain
names, only its last ending in .php`, `front: at most 16 in a site`, `static: prefix given twice in a
site`, `index: one to four plain file names`, `front, static and body_max need a php line in the same
site`, `server_port: before the first host line`, `body_max: given twice in a site`, and the like.

What serves a request in a PHP site, in this order:

1. A `location` matches: its files, as today, except that a path with a script-like segment is 404.
   PHP never runs in a location. Its folders get the first index name that is not script-like.
2. A segment ends in `.php` (exactly, with case): the first one is the script, the rest is
   `PATH_INFO` (decoded, with the request's final `/`). Under a `static` prefix: 404. The script must
   be a regular file beneath the root (no symbolic link); missing: 404, never the front controller.
3. A script-like segment anywhere: 404. Script-like means it holds `.php` or ends in `.phtml`, `.phar`
   or `.inc`, case ignored (`wp-config.php.bak`, `x.php~`, `x.PHP`). Their source never leaves the server.
4. Files as today; a folder with `/` tries the index names in order.
5. The path names nothing (not found, not a folder on the way, or a name over 255 bytes, which no file can have) and is not under `static`: the longest
   `front` line's script, with an empty `PATH_INFO`. A 403 or 500 never falls back.

## <a id="encryption"></a>Encryption (PQ-PLAN.md)

There is nothing to set: no line chooses versions, ciphers or key exchanges. The server speaks TLS 1.3 only and picks from what the client offers:

| | First choice | Else |
|---|---|---|
| Key exchange | X25519MLKEM768 | X25519 |
| Cipher | ChaCha20-Poly1305 | AES-128-GCM |
| Certificate | ECDSA with P-256 | none |

**X25519MLKEM768** protects against someone who records a visit today and has a quantum computer one day: it joins X25519 and ML-KEM, so that both would have to be broken. Current versions of Chrome and Firefox and
Apple's systems ask for it by themselves; a client that sends only an X25519 share gets X25519, as before. It is there since version 0.5.0. OpenSSL 3.5 or later shows what a server picks:

```bash
echo | openssl s_client -connect blog.example.com:443 -servername blog.example.com 2>/dev/null | grep "Negotiated TLS1.3 group"
```

It costs about a fifth more processor time for each new connection ([measured](../rigs/php/README.md#new-connections-with-and-without-the-post-quantum-key-exchange)), and nothing after that. The client's first message is about 1,200 bytes longer and no longer
fits one network packet. If a few visitors cannot connect at all, look for a firewall in front that expects it to.

## Errors

Anything else refuses to start: an unknown name, a missing or extra value, a second `root` or `index`
in a site, a bad value, a prefix given twice in a site, a bad host name or one given twice (in two host
sites), a `host` line without a name, a host site without `root` nor `redirect /* ...`, a bad redirect or a loop, or a folder that does not open. The server writes one
line to stderr and exits with code 27 (28 for a `cert` folder whose files fail, below):

```
rattle.conf:2: unknown directive
rattle.conf: root: the folder cannot be opened
rattle.conf:4: location: prefix given twice
rattle.conf:5: location: the folder cannot be opened
rattle.conf:7: host: name given twice
rattle.conf:9: host: the site has no root, nor a redirect for /*
rattle.conf:12: host: the site's root cannot be opened
rattle.conf:3: cert: only in a host site; the default site's is /certs
rattle.conf:6: cert: auto, or the folder as an absolute path of plain names
rattle.conf:14: redirect: expected an address, a code and a new address
rattle.conf:14: redirect: the address is an absolute path without a query, /* only at its end
rattle.conf:14: redirect: the code is 301, 302, 303, 307 or 308
rattle.conf:14: redirect: the new address is /path or http(s)://NAME[:PORT][/path], with an optional ?query
rattle.conf:14: redirect: the new address has a character outside ASCII: percent-encode it
rattle.conf:14: redirect: /* in the new address needs /* in the old one
rattle.conf:14: redirect: address given twice in a site
rattle.conf:14: redirect: more than 10 redirects in a row, a loop
```

Then every host site's pair is loaded and checked in file order; the first that fails stops the start with
the line of its `cert` line and exit code 28:

```
rattle.conf:8: cert: the files cannot be read
rattle.conf:8: cert: expected one P-256 key and a chain for it
```

A host site's own errors name the line of its `host` line; `rattle.conf:0: root is missing` is a file
without a default `root`.

## What is served

The checks of the request come first (400, 421), then the site's redirects, then its files and scripts as below.

- `GET` and `HEAD` of a path under the root. The path is percent-decoded segment by segment; a segment
  that is empty (`//`), starts with `.` (`..`, `.env`, `.git`), or holds `/`, `\`, NUL or a control byte
  after decoding answers 404, and so does a symbolic link anywhere on the way.
- In the query, the part after the first `?`, `[ ] | \ ^ { }` and the backtick may come as they are, as browsers send them,
  beside what RFC 3986 allows; in the path they are a 400 unless percent-encoded. A space, a control byte, `"`, `<`, `>`, `#` and
  bytes from 0x80 on are refused in both. PHP gets the query as it came; a `Location` has it with the eight percent-encoded.
- A folder: its index file with a trailing slash, a 301 to the slashed path, with the query, without one, 404 without
  an index (no listings).
- Missing: 404. Not a regular file (a FIFO, a device): 403. Unreadable: 403.
- Content-Type by extension (html, htm, css, js, mjs, json, svg, png, jpg, jpeg, gif, webp, ico, txt,
  pdf, woff2, wasm; images avif, bmp, heic; fonts woff, ttf, otf, eot; video mp4, m4v, webm, ogv, mov, mpg, mpeg; audio mp3,
  m4a, aac, ogg, oga, opus, wav, flac; archives zip, gz, tar, 7z, rar; documents doc, xls, ppt, docx, xlsx, pptx, odt, ods, odp;
  xml, csv, vtt, map, webmanifest; anything else, xhtml and xsl included, application/octet-stream), with `X-Content-Type-Options: nosniff`; Last-Modified is the
  modification time and the ETag the size, that time and the time of the last change (ctime), so 304, 206 and 416 work per file; HSTS on every reply.
- Locations: the request's path is decoded and split into segments first (the rules above), then the
  location whose prefix is made of the path's first whole segments, with the most segments, serves the
  rest of the path from its folder; with none, `root` does. So `/docs` serves `/docs` and `/docs/x`, not
  `/docsx`; `/docs/api/x` goes to the longer `/docs/api`; `/do%63s/x` is `/docs/x`. A request for the
  prefix itself answers 301 to the prefix with a `/`, which answers the folder's index file. A location
  hides a file or folder of the same name under `root`.
- Sites: the request's host name (the authority of an absolute target, else `Host`; `:authority` over
  HTTP/2), without its port and without one final dot (`a.example.com.` is `a.example.com`), compared
  without case, picks the site, and the rules above apply in that site's folders only. In this order: the
  host site that has the name itself; else `localhost` or `rattle-web.example.com`, the default site;
  else the host site with a wildcard for it. A name of no site: 421, as without a config. Every file is
  opened beneath a folder of the chosen site.
- Certificates: the TLS server_name (SNI) picks the pair of its site, by the same rules (one final dot
  dropped, exact name, built-in name, wildcard); no server_name, an unknown name, a built-in one or a site
  without `cert` gets the default pair. On a connection with a server_name, a request whose host name
  belongs to another site (the default site included) gets 421. A connection without a server_name is
  matched by the host name alone.
- A request without a host name (HTTP/1.0 without `Host`) is served by the site of the connection's
  server_name; without one, or for a name of no site, by the default site.
- The same over HTTP/1.1 and HTTP/2. A file that changes while it is sent is cut short: over HTTP/1.1
  the connection closes, over HTTP/2 the stream is reset and the connection lives on.
- Updating files on a running site: write the new version beside the old one and rename it into place, as
  `rsync` does without `--inplace`. A client then gets one version or the other, or a reply cut short, never a
  mix, even if both have the same size and modification time: every piece is read only from a file whose size,
  modification time and time of last change (ctime) are still those of the reply's head. A file written over in
  place is noticed the same way, but for a write that lands between that look and the read right after it, or
  within the clock tick of the write before it. The ETag holds the ctime too, so a copy, a `chmod` or a restored
  backup gives a file a new tag, and two machines give the same file different ones.
