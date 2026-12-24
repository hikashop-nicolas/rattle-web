# Checks on GitHub Actions

GitHub runs the same checks as the Mac's single Docker container, on its own runners and in
parallel. A session can push a branch, let GitHub do the long work, and keep the Mac's build
queue for fast trials. Pushing a rattle-web branch to `origin` is allowed. Never push `deploy` or
`local-history`.

## What runs

| Workflow | When | What |
|---|---|---|
| `checks.yml` (Source and runner checks) | every push and pull request | shell and Python syntax, the fixture tests of `tests/`, that [the proof inventory](PROOFS.md) is complete and current (`tools/inventory.py --check`), and that no source file grows past 1,000 lines (`tools/longfiles.py`) (about 1 min) |
| `release.yml` (Release check) | every push; pull requests from forks | three parallel jobs on the pinned toolchain: the trials (`dev.sh`, `webdev.sh`, `tlsdev.sh`, `h2dev.sh`, `fcgidev.sh`, `tlswebdev.sh`, `port80dev.sh`), `tools/check.sh`, and `tools/release.sh --controls none` (verified builds, verdicts, byte-identical binaries, every suite, h2spec, `evidence.txt`) |
| `controls.yml` (Negative controls) | push to `main`: all of `conformance/controls.txt`; push to another branch: only the `conformance/controls.txt` lines that branch adds or changes against `main`; on demand: any ref and any lines | `controls.sh --slice K/N` on up to 20 shards, then a `merge` job that fails if a control survived, was refused elsewhere than by the proof it names, hit a harness error, or a shard is missing |
| `garden.yml` (HTTP Garden) | push to `main`; a branch push that changes `http/`, `garden/` or the Garden files against `main`; on demand | the `garden/` echo against Garden's reference servers (nginx, Apache httpd, Go, hyper, gunicorn) on the fixed corpus; fails on a discrepancy `conformance/garden-known.tsv` does not triage (see `docs/garden.md`) |

All of them run on the commit that was pushed. Branch pushes cancel the older runs of the same
branch. Runs on `main` are never cancelled.

### Toolchain and cache

`toolchain/pin.env` is the only pin: the Rattle revision, the community compiler build (archive
and binary sha256), and Bazel 9.3.1 (sha256). It is the same pin as rattle-tls. Docker builds
`toolchain/Dockerfile.prebuilt` with these values as build arguments, and every download is checked against
them. `tools/toolchain.sh` is the shared entry point for the Mac and the runners. It fetches the
Rattle tree, builds the images, fills the build volume and starts `rw-dev`.

On a runner, `tools/ci-setup.sh` moves Docker to the large disk. It also archives the warmed build
volume, which holds the Rattle tree, the compiler, Bazel's install base and repository cache, and
the checked standard library. The archive is cached under a key made from the hash of `pin.env` and
`toolchain/Dockerfile.prebuilt`. Changing either file starts a fresh warm-up, which the first `toolchain`
job saves. The warm-up takes about 16 minutes and produces an archive of about 2.4 GB. A restore
takes about 1.5 minutes.

GitHub shows a branch only its own caches and those of `main`. Until a run on `main` has saved the
cache, each new branch warms its own in its first run, which adds about 16 minutes. After that,
every branch restores the cache from `main`.

### Evidence

The `release` job writes the evidence into the run's summary page. It also uploads the artifact
`release-<sha>`, which holds `out/release/<sha>/` with `evidence.txt` (or `evidence.failed.txt`),
`logs/` and the three binaries. The `trials` and `check` jobs upload their logs as `trials-<sha>` and
`check-<sha>`. Each controls shard uploads `controls-shard-K`, which holds the per-control logs,
`results.tsv` and `summary.txt`. The merge job uploads `controls-summary`, which holds the merged
`results.tsv` and `summary.txt`.

`release.sh` now names its controls summary explicitly with `--controls FILE` or `--controls none`.
CI passes `none`, because the controls workflow does its own gating. To cite a CI controls run in a
release on the Mac, download its summary and pass it in:

```sh
gh run download RUN_ID -n controls-summary -D logs/controls-ci-RUN_ID
tools/release.sh --controls logs/controls-ci-RUN_ID/summary.txt
```

Without `--controls`, `release.sh` takes the newest `logs/controls-*/summary.txt`, and fails if there is
none. A summary counts only if it is of the very revision being released, holds every control of its
`conformance/controls.txt` and has them all refused; `none` has to be asked for. A suite counts only with at least
the passes that `tests/suite-counts.txt` asks of it. The rules are in `tools/evidence.sh`, and
`tests/evidence_test.sh` tests them.

## How a session uses it

1. Commit on your branch, then run the leak check. It must print nothing:

   ```sh
   git diff origin/main..HEAD | grep -nE '^\+' | grep -iE '/Users/|@[a-z0-9-]+\.(com|net|org|fr)' 
   ```

   The repository uses only `rattle-web.example.com`. Never commit the live host name, the
   benchmark box or a private path.

2. Push: `git push -u origin BRANCH`.

3. Wait and read the results:

   ```sh
   tools/ci-wait.sh BRANCH            # waits (up to 6 h), then reports
   tools/ci-wait.sh --no-wait BRANCH  # report now
   ```

   The script prints each run and job with its result and duration. For each failed job it also
   prints the end of the job's log. For the controls workflow it prints the merged summary, which
   names any survivor, `elsewhere` or harness error by id (`L<line>-<hash>`). It exits 0 only if each of the
   four workflows has a run on that commit and every run succeeded; 1 if one failed, was cancelled or
   skipped; 3 while one is missing or still going; 2 when GitHub did not answer. For a single shard's full logs, run `gh run download RUN_ID -n controls-shard-K`.

4. Run controls other than the changed ones on demand. This works on any ref that contains this CI:

   ```sh
   gh workflow run controls.yml --ref BRANCH -f lines=120-180     # some lines
   gh workflow run controls.yml --ref BRANCH                      # all, about 20 shards
   gh workflow run controls.yml --ref main -f ref=SHA -f shards=10
   ```

   Then `tools/ci-wait.sh BRANCH` (or the SHA) reports the run.

5. After the branch is merged into `main`, delete the remote branch:
   `git push origin --delete BRANCH`. The push of `main` runs the full controls.

## Times

These are wall-clock times from the first runs, on 2026-12-21, at the same sources as `main`
6d31181. They are not benchmarks.

| Check | Mac (one container, behind the lock) | GitHub |
|---|---|---|
| `tools/release.sh` | about 20 min of building and suites, plus however long it waits in the queue (about 50 min with other jobs) | about 10 min for the whole Release check: three parallel jobs (`trials` 6 to 7 min, `check` 5 to 7 min, `release` 10 min) on a cached toolchain; add about 16 min on a branch's first run |
| all 828 controls | hours, with other jobs in the queue between trials | 22 min: 20 shards of 6 to 21 min each, then a merge |
| controls a branch changed | minutes per control, in the queue | 3 to 4 min for a few controls |

Both hosts built the same `tlsweb` and `web` bytes: `tlsweb` sha256 `793f7d41…`, `web` `2684f582…`.

## What stays on the Mac

The fast proof loop stays on the Mac: `dev.sh`, `tlsdev.sh` and the other trial scripts in `rw-dev`
behind `lock.sh`. A run of `tools/release.sh` before a deploy also stays there, because deploys use the
Mac's binaries. Use CI for the long checks. A branch push gives you the full release check. Use
`controls.yml` for many controls. Neither needs the Mac's queue.

Benchmarks never run in CI or on the Mac. They run on the demos box. CI times are not benchmarks:
the runners are shared 4-core machines.

## Locally

The same scripts work without GitHub:

```sh
tools/controls.sh --slice 3/20                  # one shard's share of controls.txt
tools/controls.sh --lines 12,40-55              # some lines
tools/controls-merge.sh --expect 2 --out logs/controls-merged logs/controls-a logs/controls-b
tools/controls-changed.sh origin/main       # the lines CI would run for this branch
```
