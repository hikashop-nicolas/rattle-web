# The readers of the log that docs/running.md names, as Debian has them.
FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends fail2ban goaccess iptables logrotate python3 && rm -rf /var/lib/apt/lists/*
