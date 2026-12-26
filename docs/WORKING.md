# Working on rattle-web

How to change the code and its proofs, alone or with several people (or agents) at once.
HTTP-PLAN.md is the plan and the progress log; README.md describes the project.

## Setup

- The checker runs in the `rw-dev` Docker container (Bazel and the Rattle compiler under `/build/rattle`).
  Every script below copies this checkout's files into it, so the container holds whatever ran last.
- In a new git worktree, run `tools/setup-worktree.sh` once: it links `upstream/` (the compiler checkout,
  953 MB, not in git) from the main checkout and makes `logs/` and `out/`.

## Serving a folder

tlsweb serves the files of one folder when `/config/rattle.conf` exists; its format is in
`docs/config.md`, the design and proofs in `STATIC-PLAN.md`. `tests/tlsweb_static.py` writes a config
and a site under `/srv`, so it runs only in a throwaway container (release.sh does that).

## The build queue

All scripts that use Docker source `lock.sh` and take turns on one lock (`.git/build.lock`, shared by
every worktree). A script that has to wait prints `build queue: waiting for another container job`
and starts when the lock is free. Never run container commands by hand (`docker exec rw-dev ...`)
outside these scripts: they would bypass the queue and see another worktree's files.

`controls.sh` takes the lock per trial, not for its whole run, so other jobs get turns in between.

## The loop

| Script | What it does |
|---|---|
| `tools/tlsdev.sh` | fast proof trial of the tls crate; ends with "tls passes its trial" |
| `tools/tlswebdev.sh` | the same for http + tls + tlsweb |
| `tools/port80dev.sh`, `tools/port80verdict.sh` | trial and full verified build of http + port80 (plain HTTP); port80verdict copies the binary to `out/port80` |
| `tools/dev.sh`, `tools/webdev.sh` | the same for http, and http + the plain web server |
| `tools/tlsverdict.sh`, `tools/tlswebverdict.sh`, `tools/verdict.sh` | full verified builds (the verdict); tlswebverdict copies the binary to `out/tlsweb` |
| `tools/h2dev.sh`, `tools/h2verdict.sh` | trial and full verified build of the h2 crate (HTTP/2 and HPACK) |
| `tools/garden.sh` | verified build of the HTTP Garden echo server (`garden/`, test only); copies it to `out/garden` (`conformance/garden.md`) |
| `tools/controls.sh [--log-dir DIR] FILE` | negative controls: each mutation in FILE must be refused (see below) |
| `tools/check.sh` | the end-to-end tests (`web/smoke.py`, `tests/conformance.py`) |
| `tools/release.sh [REV]` | release build of tlsweb and port80 with evidence (see "Releasing tlsweb") |

Keep trial output in a file (`tools/tlsdev.sh > logs/t1.log 2>&1`) and read the `error:` lines; a function
with unproved goals is reported as "`fn` has goals that its tactic doesn't prove", with each goal and
its known facts listed.

Before a change is done: the trial passes, the verdict builds, new controls are added to `conformance/controls.txt`
and refused (run just them: put them in a file and pass it to `controls.sh`), and `tools/check.sh` passes.

## Releasing tlsweb

`tools/release.sh` (HEAD, refused if the tree is dirty) or `tools/release.sh REV` builds one committed revision
from a `git archive` snapshot, never from the working tree. Under the build queue it:
- builds http, tls, h2, web, tlsweb, port80 and certs in the pinned check image, as `check.sh` does, and checks that
  `tlsweb`, `web` and `port80` are byte-identical to their `.verdict` outputs (same `rattle_binary` rule);
- exports them through a temp file and a rename to `out/release/<rev>/` after checking the copy's SHA-256;
- runs `web/smoke.py` and `tests/conformance.py` on that `web`, and every `tests/tlsweb_*.py` of the revision
  (those of its `required` list must exist) on that `tlsweb`: one container each, no network, the binary mounted
  read-only, a fresh throwaway P-256 certificate in /certs (an empty writable /certs for
  `tlsweb_ticketkey`). Real certificates are never mounted;
- runs the HTTP/2 checks (`tests/tlsweb_h2_run.sh`: curl, idle GOAWAY, `tests/tlsweb_h2cases.py`,
  nghttp, h2load, h2spec) on that `tlsweb` in the `rattle-h2tools` image, the same way, with the
  small TCP send buffer of `tests/tlsweb_h2.sh`; h2spec must pass all of at least 146 cases, and a
  `KNOWN LIMIT` line is recorded but is not a failure;
- runs `tests/port80.py` on that `port80`, and `tests/port80_acme.py`: certbot and lego (pinned by digest) get certificates
  from Pebble, a test certificate authority, in a network with no way out, and tlsweb serves them;
- runs `certs` against Pebble with tlsweb beside it (`tests/certs_pebble.py`), and against an authority of our own that lies, stops or answers nonsense,
  through half a year of renewals too (`tests/certs_lies.py`);
- writes `out/release/<rev>/evidence.txt` only if every suite passed and every field is there: git
  revision, toolchain revision, compiler and image ids, both SHA-256s, each suite's result and counts,
  and the negative controls: the summary given with `--controls`, or the newest `logs/controls-*/summary.txt`. It must be
  of this very revision and complete (docs/ci.md); `--controls none` leaves them out, and then the revision is not ready.
  A suite that passes fewer checks than `tests/suite-counts.txt` asks for fails: raise its number there when you add checks.
  Otherwise it writes `evidence.failed.txt` and exits 1. Suite logs are in `out/release/<rev>/logs/`.

Before a revision is released or deployed, `tools/ready.sh REV` must exit 0. It asks for:
1. GitHub's four workflows on it, all green (`tools/ci-wait.sh`), and a full run of the negative controls there:
   `gh workflow run controls.yml --ref BRANCH`, then `gh run download RUN_ID -n controls-summary -D logs/controls-ci-RUN_ID`;
2. `tools/release.sh --controls logs/controls-ci-RUN_ID/summary.txt REV`;
3. `tools/site-test.sh REV`: WordPress and Joomla on the binary of step 2, compared with nginx and used by a real browser
   (`rigs/php`). It writes `site.txt` beside `evidence.txt`.
All of them must be about the same revision, and 2 and 3 about the same binary. `--no-ci` leaves out GitHub, for a fix that
is deployed before it is published.

New socket tests: a `tests/tlsweb_*.py` that starts the binary it is given runs on its own with a
fresh certificate (add it to `empty_certs` in `release.sh` if it makes its own, and to `required` once
it must never be missing). One that needs a server already running goes in `not_alone` and is called
from a runner script such as `tests/tlsweb_h2_run.sh`, which takes the binary path.

A download for others: `tools/download.sh VERSION REVISION` packs `tlsweb`, `port80` and `certs` of a revision that is ready, with their evidence, the guide and the licences, in
`out/download/`. It publishes nothing.

## Rotating the ticket key

tlsweb reads `/certs/ticketkey` at start and on the signal HUP: 32 bytes (the current key) or 64 (the current key, then the
previous one); new tickets are sealed under the current key and tickets under either key resume (RFC 9325 3.4).
To rotate, on the machine that holds the certificate folder (the one mounted as `/certs`):

    tools/rotate-ticketkey.sh /path/to/certs

It writes a new random key followed by the old current key to a temp file in that folder and renames it over
`ticketkey` (atomic), mode 0400, with the old file's owner and group (run it as root or as that owner); it never
prints key bytes, and refuses a file that is not 32 or 64 bytes. With no file yet it writes the new key alone.
Then send HUP to every server copy (`docker kill -s HUP NAME`); each reads the new file, and the certificates, at once. A ticket lives through
one rotation, not two, so rotate at most once a day (the ticket lifetime). Never read, print or copy the file.

## Negative controls

`controls.sh` copies this checkout (tracked and untracked sources, not `logs/` or `out/`) to a temp
snapshot and mutates only the snapshot, running the snapshot's copies of the trial scripts. Editing,
committing or merging here during a run is safe (`controls.sh` itself included), and Ctrl-C (or a kill) removes the snapshot and stops
the running trial; the container keeps whatever the trial last copied into it, as with any trial.
It first runs each needed trial once unmutated and stops (exit 2) if one does not pass, then runs each
mutant once. Every control ends as exactly one of:

- **refused**: the trial failed with an `error:` diagnostic located in the mutated crate, and a proof is what failed: an
  unproved goal or a failed tactic ("has goals that ...", "this hole needs", "found no proof", "the goal does not follow")
  or another error in a `.antt` proof that is not about a name or a type. Or, for `prefix@types` only (kind **types**):
  type or privacy errors in the mutated file. That is for secrets, whose type alone keeps the code from looking at them.
- **unproved**: only naming and typing errors (a missing field or name, privacy, arity), so no proof was tried and nothing is
  shown. Most often the new text lost a call or a condition that a proof names: keep it, and change what is in it.
- **survived**: the trial passed ("passes its trial").
- **elsewhere** (only for `prefix@NAME`, below): the trial failed, but not in the proof of NAME.
- **harness**: anything else: missing source, a mutation that does not apply, lock or Docker failure,
  timeout (`CONTROLS_TIMEOUT`, default 3600 s per trial), no diagnostic, or diagnostics only in other crates.

A control of the code is refused where its contract says "the code is the spec", which does not show that a theorem
about the spec could fail. So `prefix@NAME: old ||| new` mutates a spec (prefixes `phpspec`, `servespec`, `model` and
others; the table is at the top of `controls.sh`) and counts as refused only when the proof of NAME, a theorem or a
lemma that carries it, is what fails. A spec cannot be mutated without a NAME. The checker stops at the first module
that fails, so NAME is in the first one; when it is a lemma, the comment above says for which theorem.

Survivors, `elsewhere`, unproved and harness errors fail the run (exit 1); a missing or empty control file, a failed
baseline or a missing trial script fail the setup (exit 2). Results go to `logs/controls-<time>/`
(or `--log-dir`): one log per control named by its ID (`L<line>-<hash of the line>`), with the
source revision (`+dirty` and `source.diff` when the checkout had changes) and the outcome at its
end (with the trial's exit status); `results.tsv` (one row per control) and `summary.txt` (counts, then every one that is not
refused). `tests/controls_runner_test.sh` checks the runner with fake
trials and no Docker (about 2 minutes); run it after changing `controls.sh`.

## The proof inventory and long files

`docs/PROOFS.md` is generated: after a change to a theorem that it lists, to a control that names one, or to
`conformance/inventory.txt`, run `python3 tools/inventory.py` and commit the page. A theorem in the inventory needs a control
that names it, or a step that its proof uses. `python3 tools/longfiles.py` refuses a source file over 1,000 lines. The older
ones are in `tools/longfiles.txt`, whose numbers only go down: `--write` lowers them. `tests/inventory_test.sh` tests both.

## AnTT proof notes

- Rewrite: `rw (eq) term`, `rw eq at h`. Results of functions with io: `record { plain = ...; io = ... }`.
- Branches: `elim k.X.branch [inl b ↦ ... | inr b ↦ ...]`. Always-goals: `own_steps λ _ e. ...`.
- Typed lets: `let X : T = ... in`. `grind (facts)`; `grind tt` for a trivially true goal.
- `unfoldable` specs are opaque to tactics unless the proof has `unfolding NAME ...` under its signature
  (the error message says which line to add).
- `×` is flat: `(a , b , c)` is one triple; project with `.0 .1 ...`, never field names.
- Named `requires NAME { ... }` clauses give goals `...-requires-clause-NAME-goal`; unnamed ones next to
  them become `clause-unnamed-1`. The proof reads them as `k.requires.NAME`, `k.requires.unnamed-1`.
- A hole `?name` prints the goal and the facts in reach; `let P : ℕ = k in` prints a fact's full type.
- Implicit arguments of indexed data come parameters first. Constructor names (like `sent`) can't be binders.
- Keep code comments short (one line, two at most).

## Branches and merging

Each piece of work gets its own branch and worktree. To keep merges easy:
- Add new controls in a block of their own with a `#` comment, at the end of `conformance/controls.txt`.
- Add one log line to HTTP-PLAN.md and edit only the item you worked on.
- Commit messages follow Conventional Commits (`perf(tls): ...`), no AI attribution lines.
- Before merging, run the affected trials, full builds, negative controls and release suites. Record the revision tested.
