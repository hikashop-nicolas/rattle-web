# Clients for the HTTP/2 hand test (tests/tlsweb_h2.sh): curl and nghttp2 (nghttp, h2load) from Debian,
# h2spec from its GitHub release, pinned by checksum. Built locally, never pushed or deployed.
FROM debian:bookworm-slim@sha256:8fc23199a66929a35c183c2592c022cd5a99f07fd512fc0e1b9cee4b7329fe2c
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates nghttp2-client openssl python3 && apt-get clean
RUN curl --retry 3 -fsSL https://github.com/summerwind/h2spec/releases/download/v2.6.0/h2spec_linux_amd64.tar.gz -o /tmp/h2spec.tgz && \
    echo '157ee0de702e01ad40e752dbf074b366027e550c8e7504f9450da2809e279318  /tmp/h2spec.tgz' | sha256sum -c - && \
    tar -xzf /tmp/h2spec.tgz -C /usr/local/bin h2spec && rm /tmp/h2spec.tgz
