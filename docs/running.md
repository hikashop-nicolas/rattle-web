# Running the server day to day

How to install tlsweb, keep sites apart, update it, renew certificates and read what it says. [config.md](config.md) explains every line of `rattle.conf`.

> The project is a research preview. The [authors of Rattle](https://github.com/anthropics/rattle#readme) advise against production use. [What the proofs do not cover](#not-covered) is at the end.

## What you need

- Linux 5.6 or later on an x86-64 processor with AVX2 (Intel since 2013, AMD since 2015, but not every cheap one). `grep -c avx2 /proc/cpuinfo` shows 0 where it is missing. The proofs assume such a processor, and nothing checks it at startup.
- The three programs: `tlsweb` (HTTPS), `port80` (plain HTTP, which sends everybody to HTTPS) and `certs` (gets and renews certificates). Each is one file that needs nothing else. [Download them](https://github.com/hikashop-nicolas/rattle-web/releases), or [build them](WORKING.md#releasing-tlsweb).
- A domain name for each site that leads to this machine. Its certificate [comes by itself](#certificates), or you bring one with a P-256 key.
- Ports 443 and 80 open in the firewall, for IPv4 and for IPv6.

## Folders, and who may read them

The programs always look in `/config` and `/certs`. The example gives them their own user, number 65532, and every PHP site a user of its own, here 1001 for a blog.

| Folder on the machine | Seen by tlsweb as | Owner | Rights | What is in it |
|---|---|---|---|---|
| `/srv/rattle/config` | `/config` | root | 0755 | `rattle.conf` |
| `/srv/rattle/certs` | `/certs` | 65532 | 0700 | What `certs` gets, in `acme`. If you have them: `ticketkey`, `privkey.pem` and `fullchain.pem` of the default site, and a folder for each site with a pair that you bring |
| `/srv/rattle/acme` | `/srv/acme` | 65532 | 0755 | For seconds at a time, the answers to Let's Encrypt's checks. port80 sends them |
| `/srv/rattle/sites/blog` | `/srv/blog` | 1001, group 65532 | 2750 | the site's files |
| `/srv/rattle/run/blog` | `/run/blog` | 1001 | 0711 | the socket of the blog's PHP |

```bash
sudo install -d -m 0755 /srv/rattle /srv/rattle/config /srv/rattle/sites /srv/rattle/sites/default /srv/rattle/run
```

```bash
sudo install -d -o 65532 -g 65532 -m 0700 /srv/rattle/certs
```

```bash
sudo install -d -o 65532 -g 65532 -m 0755 /srv/rattle/acme
```

```bash
sudo install -d -o 1001 -g 65532 -m 2750 /srv/rattle/sites/blog
```

```bash
sudo install -d -o 1001 -g 1001 -m 0711 /srv/rattle/run/blog
```

The 2 of `2750` makes new files belong to the folder's group, so tlsweb can read what PHP creates, and nobody else can. tlsweb writes nowhere but into its [log of requests](#requests), if you want one: give it everything else read-only.

**One PHP per site.** Each site has its own PHP-FPM, under its own user, which sees only that site's folder. Somebody who breaks into the blog through a bad plugin is then still outside the
shop. A PHP that serves two sites under one user gives that away, whatever the web server does.

The example's `/srv/rattle/config/rattle.conf`:

```
root /srv/default
connections_per_address 64
acme letsencrypt-staging
acme_terms accepted
acme_webroot /srv/acme

host blog.example.com
root /srv/blog
php /run/blog/php.sock
front / /index.php
static /wp-content/uploads
cert auto
```

`acme_terms accepted` says that you have read and accept [Let's Encrypt's terms](https://letsencrypt.org/repository/). `letsencrypt-staging` is its test service: start with it, because the real one
shuts a name out for some time after five failed checks. Once the certificate comes, write `letsencrypt` instead and restart the three programs.

## With Docker

`Dockerfile`, beside the three programs:

```dockerfile
FROM scratch
COPY tlsweb port80 /
COPY certs /certs-program
USER 65532:65532
```

`fpm.conf`, the same for every site:

```ini
[www]
listen = ${SOCKET}
listen.mode = 0666
pm = dynamic
pm.max_children = 16
pm.start_servers = 4
pm.min_spare_servers = 2
pm.max_spare_servers = 6
request_terminate_timeout = 60s
security.limit_extensions = .php
```

`compose.yaml`:

```yaml
name: rattle
x-tlsweb: &tlsweb
  build: .
  image: rattle:1
  command: ["/tlsweb"]
  network_mode: "service:net"
  restart: unless-stopped
  stop_grace_period: 35s
  read_only: true
  cap_drop: [ALL]
  security_opt: ["no-new-privileges:true"]
  mem_limit: 128m
  volumes:
    - /srv/rattle/config:/config:ro
    - /srv/rattle/certs:/certs:ro
    - /srv/rattle/sites/default:/srv/default:ro
    - /srv/rattle/sites/blog:/srv/blog:ro
    - /srv/rattle/run/blog:/run/blog:ro

services:
  # Holds the network that the others share, and does nothing else, so that it never needs a restart.
  net:
    image: registry.k8s.io/pause:3.10
    restart: unless-stopped
    ports: ["443:8443", "80:8080"]
    networks: [web]
    sysctls: {net.ipv4.tcp_migrate_req: 1}

  tlsweb-1: *tlsweb
  tlsweb-2: *tlsweb

  port80:
    <<: *tlsweb
    command: ["/port80"]
    cpus: 0.25
    volumes: ["/srv/rattle/config:/config:ro", "/srv/rattle/acme:/srv/acme:ro"]

  certs:
    <<: *tlsweb
    command: ["/certs-program"]
    network_mode: bridge
    restart: on-failure
    mem_limit: 64m
    volumes: ["/srv/rattle/config:/config:ro", "/srv/rattle/acme:/srv/acme", "/srv/rattle/certs:/certs"]

  php-blog:
    image: wordpress:php8.4-fpm
    entrypoint: ["php-fpm"]
    user: "1001:1001"
    environment: {SOCKET: /run/blog/php.sock}
    restart: unless-stopped
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    networks: [blog]
    volumes:
      - ./fpm.conf:/usr/local/etc/php-fpm.d/zzz-site.conf:ro
      - /srv/rattle/sites/blog:/srv/blog
      - /srv/rattle/run/blog:/run/blog

networks:
  web:
    enable_ipv6: true
    ipam: {config: [{subnet: "fd52:7763:2::/64"}]}  # any private range that you do not use yet
  blog: {}
```

```bash
docker compose up -d
```

- The site has the same path in tlsweb and in its PHP, here `/srv/blog`. Without that PHP says "File not found".
- `php-blog` has a network of its own. Put the blog's database there and nothing else.
- With another image, `php:8.4-fpm` for example, add the extensions that the application needs.
- A second PHP site is another `php-` service with its own user, folders and network, three more lines under `x-tlsweb`, and a `host` block.

## With systemd

The user and its group need names here:

```bash
sudo groupadd --gid 65532 rattle
```

```bash
sudo useradd --uid 65532 --gid 65532 --no-create-home --shell /usr/sbin/nologin rattle
```

Copy the programs to `/usr/local/bin`. `/etc/systemd/system/tlsweb@.service`:

```ini
[Unit]
Description=tlsweb, copy %i
After=network-online.target
Wants=network-online.target
StartLimitIntervalSec=0

[Service]
ExecStart=/usr/local/bin/tlsweb
ExecReload=/bin/kill -HUP $MAINPID
User=rattle
Group=rattle
Restart=always
RestartSec=5
TimeoutStopSec=35
LimitNOFILE=4096
MemoryMax=128M
NoNewPrivileges=yes
CapabilityBoundingSet=
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
BindReadOnlyPaths=/srv/rattle/config:/config /srv/rattle/certs:/certs /srv/rattle/sites/default:/srv/default /srv/rattle/sites/blog:/srv/blog /srv/rattle/run/blog:/run/blog

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now tlsweb@1 tlsweb@2
```

tlsweb listens on port 8443. This leads 443 there, for IPv4 and IPv6 (put it in `/etc/nftables.conf` to keep it):

```bash
sudo nft 'add table inet rattle; add chain inet rattle in { type nat hook prerouting priority dstnat; }; add rule inet rattle in tcp dport 443 redirect to :8443'
```

`port80` gets a unit of the same kind with `ExecStart=/usr/local/bin/port80` and `BindReadOnlyPaths=/srv/rattle/config:/config /srv/rattle/acme:/srv/acme`, and one more rule that leads 80 to 8080.
`certs` gets one with these lines in the place of the same ones there, and without `ExecReload`:

```ini
Description=certs
ExecStart=/usr/local/bin/certs
Restart=on-failure
RestartSec=60
MemoryMax=64M
BindReadOnlyPaths=/srv/rattle/config:/config
BindPaths=/srv/rattle/acme:/srv/acme /srv/rattle/certs:/certs
```

 For PHP-FPM, use your
distribution's package with one pool per site: its own `user` and `group`, `listen.owner = 65532`, `listen.mode = 0600`, and `opcache.validate_permission=1` in `php.ini`, because the
pools of one PHP-FPM share the memory of compiled scripts. Its sites have the paths of `BindReadOnlyPaths`, so create them in the same place for PHP.

## How many copies

One copy uses one processor core and holds 256 connections. Any number of them share the port, and Linux spreads the visitors over them. **Two is the least**: while one
restarts, the other serves. More than one per core brings nothing, unless `no place` or `open` in the [counters](config.md#counters) says that places run out.

`connections_per_address` counts in each copy: two copies let one address have twice the number.

## Updating, and going back

Try the new program with your configuration first, on another port. The start reads everything and stops at the first mistake:

```bash
docker compose run --rm --no-deps tlsweb-1
```

This joins the running copies as one more; stop it with Ctrl-C if it says nothing. Then change the tag in `compose.yaml` (`rattle:1` to `rattle:2`), build, and replace one copy after the other:

```bash
docker compose build tlsweb-1
```

```bash
docker compose up -d --no-deps tlsweb-1
```

```bash
docker compose up -d --no-deps tlsweb-2
```

Each command waits until the old copy has finished what it was doing, 30 seconds at most. To go back, put the old tag there again and repeat the last two. With systemd, keep the old file, put the new one
in its place with `mv` (not `cp`, which the running program refuses) and restart the units one at a time.

**A changed `rattle.conf`** needs the same: `docker compose restart tlsweb-1`, look at its log, then `tlsweb-2`. If the file has a mistake, the first copy says which line and the second still serves.

## Certificates

`certs` gets one for every site with `cert auto` and renews it when a third of its time is left. Nothing restarts: tlsweb looks once a minute. [config.md](config.md#certificates-by-themselves) has the rules.

After the first start, `docker compose logs certs` (or `journalctl -u certs`) should say within a minute:

```
certs: blog.example.com: a new certificate, until 20270326101500 UTC
```

| It says instead | What to do |
|---|---|
| `no certificate, at reaching the authority: lookup` or `connect` | The program cannot get out: look at the name servers and the firewall |
| `at reaching the authority: proof` | The other end is not Let's Encrypt, the clock of the machine is wrong, or Let's Encrypt has new roots and you need a new version |
| `at the check of a name: ...` | Let's Encrypt did not find its file. Does every name of the `host` line lead here, over IPv6 too, and is port 80 open? [Try the folder by hand](config.md#plain-http-port80-planmd) |
| `at the order: ...` | What Let's Encrypt answered follows: too many requests, or a name that it refuses |
| `at the certificate: its files cannot be written` | May user 65532 write to `/srv/rattle/certs`, and is there room? |

Each such line says when the next try is. The old certificate stays in use meanwhile, and nobody else warns you: Let's Encrypt sends no mail. **To see how long a certificate lasts:**

```bash
echo | openssl s_client -connect blog.example.com:443 -servername blog.example.com 2>/dev/null | openssl x509 -noout -enddate
```

Keep `/srv/rattle/certs` in your backups, or not: without it, `certs` makes a new account and gets new certificates.

**Certificates that you bring.** `/certs/privkey.pem` and `/certs/fullchain.pem` belong to the default site and to every site without a `cert` line. [An example with certbot](config.md#certificates-that-renew-themselves) shows how
they renew themselves. When new files are in place, tell every copy:

```bash
docker compose kill -s HUP tlsweb-1 tlsweb-2
```

With systemd: `systemctl reload 'tlsweb@*'`. Each says `tlsweb: new certificates` in its log, or what is wrong and that the old ones stay. Nobody is cut off.

`ticketkey` lets visitors come back faster, on any copy. [WORKING.md](WORKING.md#rotating-the-ticket-key) says how to make and change it. Without the file it works too, and the
tickets end with the certificate's key.

## What it says

`docker compose logs tlsweb-1`, or `journalctl -u tlsweb@1`. The [log of requests](#requests) is a file of its own. There are:

- the reason when it does not start, below;
- a line about certificates after a HUP, and when a new one has come;
- the [counters](config.md#counters), every 5 minutes and when you ask: `docker compose kill -s USR1 tlsweb-1`. config.md says what each number means and what to do about it.

| Exit code | What happened | What to do |
|---|---|---|
| 0 | It was asked to stop | |
| 1, 2, 3, 4, 8, 9 | It could not open port 8443 | Something else has it, or runs under another user: copies share a port only when they have the same user |
| 5, 6, 7, 10 | Linux refused an event queue or the signals | Look at the limits of the container or unit (open files) |
| 20 | `/certs/privkey.pem` cannot be read, and no site has `cert auto` | Is it there, and may user 65532 read it? |
| 21 | `/certs/fullchain.pem` cannot be read | The same |
| 22 to 25 | The default pair is not one P-256 key and a chain for it; a line says so | Ask certbot for `--elliptic-curve secp256r1`; take both files from the same renewal, the site's own certificate first |
| 26 | `/certs/ticketkey` is not 32 or 64 bytes, or cannot be read | Make it again, or take it away |
| 27 | A mistake in `rattle.conf`, with its line | Correct that line |
| 28 | A site's own certificate, with the line of its `cert` | Look in that folder |
| 29 | `certs` cannot write its folders; a line says which | May user 65532 write there? |
| 137 | It was killed: over 30 seconds at a stop, or out of memory | Is `stop_grace_period` 35 seconds? |

| A visitor sees | Look at |
|---|---|
| 502 | Is PHP running, and may tlsweb use its socket? The log of PHP-FPM |
| 503, 504 | PHP is too slow or has too few processes: `at PHP` and `waiting for PHP` in the counters |
| 421 | The name has no `host` line, or not the certificate's site |
| 403 | A `deny` or `allow` line, or a file that user 65532 may not read |
| "File not found." | The site's folder has another path in PHP than in tlsweb |

## <a id="requests"></a>The log of requests

It is off until `rattle.conf` has a `log` line, because it holds the addresses of your visitors. [config.md](config.md#log) explains the settings and what a line says. A folder for it, beside the sites and
never inside one:

```bash
sudo install -d -o 65532 -g 65532 -m 0750 /srv/rattle/logs
```

With Docker, add `- /srv/rattle/logs:/logs` to the `volumes` under `x-tlsweb`; with systemd, `BindPaths=/srv/rattle/logs:/logs` to the unit. This is the only place where tlsweb may write. Then, above the first `host` line of `rattle.conf`:

```
log /logs/access.log
```

Restart one copy after the other. All of them write to the same file, a whole line at a time.

**How long to keep it.** Two weeks is what nginx keeps on Debian, and enough to look into a problem. Addresses are personal data in many countries, in the whole European Union for example: keep them
no longer than you need, and name the log in the privacy notice of your site. `log_query off` leaves out what follows a `?` in an address, such as the key in a link that resets a password.

**A new file every day,** with `logrotate`. `/etc/logrotate.d/rattle`:

```
/srv/rattle/logs/*.log {
    daily
    rotate 14
    missingok
    notifempty
    compress
    delaycompress
    nocreate
    sharedscripts
    postrotate
        docker kill -s HUP rattle-tlsweb-1-1 rattle-tlsweb-2-1 >/dev/null
    endscript
}
```

With systemd the line in the middle is `systemctl reload 'tlsweb@*'`. The signal makes every copy open its file again; until then they write to the renamed one, so no line is lost, and `delaycompress` leaves
it alone for a day. The signal also reads the certificates again, which does no harm.

**Keep out who guesses passwords,** with `fail2ban`. WordPress answers a wrong password with status 200 and a right one with 302; Joomla answers both the same, so there every attempt counts.
`/etc/fail2ban/filter.d/rattle-login.conf`:

```ini
[Definition]
failregex = ^<ADDR> - - \[[^\]]*\] "POST /(?:[^ "?]*/)?wp-login\.php HTTP/[0-9.]+" 200 [0-9]+ "
            ^<ADDR> - - \[[^\]]*\] "POST /(?:[^ "?]*/)?xmlrpc\.php HTTP/[0-9.]+" [0-9]+ [0-9]+ "
            ^<ADDR> - - \[[^\]]*\] "POST /(?:[^ "?]*/)?administrator/index\.php HTTP/[0-9.]+" [0-9]+ [0-9]+ "
datepattern = ^[^\[]*\[({DATE})
```

`/etc/fail2ban/jail.d/rattle.conf`:

```ini
[rattle-login]
enabled = true
backend = auto
filter = rattle-login
logpath = /srv/rattle/logs/*.log
maxretry = 10
findtime = 10m
bantime = 1h
action = iptables[type=allports, name=rattle, chain=DOCKER-USER]
```

Take the last line away with systemd: the chain `DOCKER-USER` is for what goes to containers. Leave the `xmlrpc` line out of the filter if you use the WordPress app or Jetpack. A visitor cannot get somebody else banned:
the address comes from the connection, and what a visitor sends cannot end a line or a field. Several people behind one address count as one.

**Statistics,** with [GoAccess](https://goaccess.io), into a page to open in a browser. Do not put it into a site's folder:

```bash
sudo goaccess /srv/rattle/logs/access.log -o report.html --date-format=%d/%b/%Y --time-format=%H:%M:%S --log-format='%h - - [%d:%t %^] "%r" %s %b "%R" "%u" "%v" %T'
```

It counts the time of a reply that was `cut` as 0. The files that `logrotate` compressed go in with `zcat -f /srv/rattle/logs/access.log* | goaccess - ...`.

If `log lines lost` in the [counters](config.md#counters) grows, the disk is full, or what reads a `log stdout` is too slow.

## <a id="not-covered"></a>What the proofs do not cover

[PROOFS.md](PROOFS.md) lists what is proved, each time with what is not. For the person who runs it, this matters most:

- **The program `certs`.** The decisions it rests on are proved: whom it trusts, which certificate it accepts, when it tries again. That it follows them, and where it writes, is tested only.
- **PHP and the application.** A hole in a plugin is a hole. That is why each site has its own user.
- **Time and memory.** Nothing is proved about how fast it is, or how much memory it takes. The limits of the container or unit are there for that.
- **Side channels.** That nothing can be learnt from how long a computation takes is not claimed.
- **Linux, the processor, and the tools that build and check the program** are taken as correct.
- **What you write in `rattle.conf`.** The server does what the file says.
