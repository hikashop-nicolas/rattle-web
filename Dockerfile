FROM debian:bookworm-slim@sha256:8fc23199a66929a35c183c2592c022cd5a99f07fd512fc0e1b9cee4b7329fe2c
RUN apt-get update && apt-get install -y --no-install-recommends build-essential curl ca-certificates git python3 unzip zip file pkg-config libssl-dev clang lld cmake && apt-get clean
RUN curl -fsSL https://github.com/bazelbuild/bazelisk/releases/download/v1.27.0/bazelisk-linux-amd64 -o /usr/local/bin/bazel && chmod +x /usr/local/bin/bazel
RUN curl -fsSL https://sh.rustup.rs -o /tmp/install.sh && sh /tmp/install.sh -y --profile minimal --default-toolchain none
ENV PATH="/root/.cargo/bin:$PATH" CARGO_BUILD_JOBS=5
WORKDIR /build
RUN rustup toolchain install nightly-2026-08-15 --profile minimal --component clippy,rustfmt --target x86_64-unknown-linux-musl
RUN USE_BAZEL_VERSION=9.3.1 bazel --version
