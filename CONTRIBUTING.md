# Contributing to Rattle Web

Start with the [local demo](README.md#try-it-locally). A small contribution could connect a matrix row to a clearer proof explanation, add a socket test or reproduce a build on another host.

## Local checks

Run `bash tests/controls_runner_test.sh` to test the mutation runner with temporary Git repositories and fake trials. It requires Bash, Git, Perl, Python 3 and pgrep. The lightweight GitHub workflow runs these fixtures and syntax checks. It does not check Rattle proofs.

After `tools/bootstrap.sh` and a successful `tools/check.sh`, start the optional incremental development container on the same isolated Docker host. Do this once, while no builds are running.

```sh
docker run -d --name rw-dev --platform linux/amd64 \
  -v rattle-web-local-3237c14:/build rattle-web-check:3237c14 sleep infinity
tools/dev.sh
```

See [the build queue](docs/WORKING.md#the-build-queue) before starting additional jobs. Use a single clone with worktrees per Docker daemon. The fast trials share a container. Run the full release from the commit being reviewed.

## Pull requests

Explain the behavior change and link the relevant matrix rows. Include the specification, proof, focused tests and a negative control where applicable. Explain any changes in assumptions or scope. List the checks that ran and their results, including anything skipped. Use disposable fixtures and exclude keys, private logs and deployment details.

Contributions are accepted under the [MIT licence](LICENSE). Identify any third-party material and its terms. Use the [private reporting process](SECURITY.md) for suspected security issues.
