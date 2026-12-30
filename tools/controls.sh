#!/bin/bash
# Negative controls: each mutation must make the checker refuse.
# Usage: tools/controls.sh [--log-dir DIR] [--lines SPEC] [--slice K/N] [FILE]   (FILE defaults to controls.txt)
#   --lines SPEC  only the controls on these lines of FILE, e.g. "12,40-55" (ids stay L<line>-<hash>)
#   --slice K/N   only the K-th of N slices (1 <= K <= N) of the selected controls, after a stable
#                 sort by trial so that a slice needs few trials; the N slices cover every control
#                 once (CI shards; tools/controls-merge.sh joins their results.tsv)
# Lines in FILE: [prefix: ]<old text> ||| <new text> ("\n" for a newline). The prefix picks the
# file and the trial (table below); no prefix means http/src/lib.rt with dev.sh.
# To add a source file, add one row to the table.
# prefix@NAME: the proof named NAME (in another .antt file) must be among what fails. A mutation of a spec (specs/*.antt) needs it: it shows that the theorem can fail, not only
# that the code no longer meets the spec.
# prefix@types: no proof is reached, on purpose: the type of a secret is what refuses it.
#
# Every control ends as exactly one of:
#   refused   the trial failed with a checker diagnostic in the mutated crate
#             (kind "proof": unproved goals or a failed equation; kind "types", with prefix@types only:
#             type or privacy errors in the mutated file)
#   survived  the trial passed: the contract does not catch this mutation
#   elsewhere (prefix@NAME only) refused, but NAME itself did not fail
#   unproved  only type or name errors: no proof was tried, so this shows nothing. Often the new text
#             lost a name that a proof mentions: keep the call or the condition, and change what is in it
#   harness   anything else (missing script, lock or Docker failure, timeout, no diagnostic,
#             diagnostics only in other crates, a mutation that does not apply)
# Survivors, elsewhere, unproved, harness errors and setup failures make the run fail.
#
# Mutations go to a disposable snapshot of this checkout (tracked and untracked sources), never
# to the checkout itself: editing or merging here during a run is safe, and an interruption
# removes the snapshot. Each needed trial first runs once unmutated and must pass. Each trial
# takes the shared build lock on its own, so other jobs get turns in between.
# Results: DIR (default logs/controls-<time>/) gets one log per control, results.tsv and summary.txt.
# Knobs: CONTROLS_TIMEOUT (seconds per trial, default 3600), CONTROLS_LOCK (lock file, for tests).
set -uo pipefail
{  # bash reads scripts as it goes: parse all of it first, so edits during a run are safe
#        prefix      file                  trial
targets=("|          http/src/lib.rt       tools/dev.sh"
         "httpsyntax|     http/src/syntax.rt tools/dev.sh"
         "httpheads|      http/src/heads.rt tools/dev.sh"
         "httpreplies|    http/src/replies.rt tools/dev.sh"
         "httptarget|     http/src/target.rt tools/dev.sh"
         "httpreading|    http/src/reading.rt tools/dev.sh"
         "httpbodies|     http/src/bodies.rt tools/dev.sh"
         "httpnames|      http/src/names.rt tools/dev.sh"
         "httprequest|    http/src/request.rt tools/dev.sh"
         "httpdates|      http/src/dates.rt tools/dev.sh"
         "httpconditions| http/src/conditions.rt tools/dev.sh"
         "httpranges|     http/src/ranges.rt tools/dev.sh"
         "httpstreams|    http/src/streams.rt tools/dev.sh"
         "web|       web/src/main.rt         tools/webdev.sh"
         "site|      http/src/site.rt      tools/dev.sh"
         "siteconf|       http/src/siteconf.rt tools/dev.sh"
         "sitehead|       http/src/sitehead.rt tools/dev.sh"
         "php|       http/src/php.rt       tools/dev.sh"
         "phpconf|        http/src/phpconf.rt tools/dev.sh"
         "httpplan|  http/src/plan.rt      tools/dev.sh"
         "preq|      http/src/preq.rt      tools/dev.sh"
         "prep|      http/src/prep.rt      tools/dev.sh"
         "redir|     http/src/redir.rt     tools/dev.sh"
         "access|    http/src/access.rt    tools/dev.sh"
         "extra|     http/src/extra.rt     tools/dev.sh"
         "zip|       http/src/zip.rt       tools/dev.sh"
         "zipspec|   http/specs/Zip.antt   tools/dev.sh"
         "dress|     http/src/dress.rt     tools/dev.sh"
         "accessspec| http/specs/Access.antt tools/dev.sh"
         "addr|      http/src/addr.rt      tools/dev.sh"
         "addrspec|  http/specs/Addr.antt  tools/dev.sh"
         "dressspec| http/specs/Dress.antt tools/dev.sh"
         "extraspec| http/specs/Extra.antt tools/dev.sh"
         "loops|     http/src/loops.rt     tools/dev.sh"
         "plain|     http/src/plain.rt     tools/dev.sh"
         "port80|    port80/src/main.rt    tools/port80dev.sh"
         "tls|       tls/src/lib.rt        tools/tlsdev.sh"
         "tlssha|      tls/src/sha.rt tools/tlsdev.sh"
         "tlssha384|   tls/src/sha384.rt tools/tlsdev.sh"
         "tlskeccak|   tls/src/keccak.rt tools/tlsdev.sh"
         "tlspoly|   tls/src/poly.rt tools/tlsdev.sh"
         "tlspacking|   tls/src/packing.rt tools/tlsdev.sh"
         "tlsmlkem|   tls/src/mlkem.rt tools/tlsdev.sh"
         "tlsp384|     tls/src/p384.rt tools/tlsdev.sh"
         "tlsder|      tls/src/der.rt tools/tlsdev.sh"
         "tlscerts|    tls/src/certs.rt tools/tlsdev.sh"
         "tlschain|    tls/src/chain.rt tools/tlsdev.sh"
         "tlsclient|   tls/src/client.rt tools/tlsdev.sh"
         "tlssign|     tls/src/sign.rt tools/tlsdev.sh"
         "tlssignspec| tls/specs/Sign.antt tools/tlsdev.sh"
         "tlsissued|   tls/src/issued.rt tools/tlsdev.sh"
         "tlsissuedspec| tls/specs/Issued.antt tools/tlsdev.sh"
         "acmewords|   acme/src/words.rt tools/acmedev.sh"
         "acmejson|    acme/src/json.rt tools/acmedev.sh"
         "acmesteps|   acme/src/steps.rt tools/acmedev.sh"
         "acmestepsspec| acme/specs/Steps.antt tools/acmedev.sh"
         "acmeanswer|  acme/src/answer.rt tools/acmedev.sh"
         "acmewordsspec| acme/specs/Words.antt tools/acmedev.sh"
         "acmejsonspec| acme/specs/Json.antt tools/acmedev.sh"
         "tlsaes|      tls/src/aes.rt tools/tlsdev.sh"
         "tlsplanes|   tls/src/planes.rt tools/tlsdev.sh"
         "tlsgcm|      tls/src/gcm.rt tools/tlsdev.sh"
         "tlscurve|    tls/src/curve.rt tools/tlsdev.sh"
         "tlsschedule| tls/src/schedule.rt tools/tlsdev.sh"
         "tlsecdsa|    tls/src/ecdsa.rt tools/tlsdev.sh"
         "tlsmessages| tls/src/messages.rt tools/tlsdev.sh"
         "tlsserver|   tls/src/server.rt tools/tlsdev.sh"
         "tlsshare|    tls/src/share.rt tools/tlsdev.sh"
         "tlskeyfiles| tls/src/keyfiles.rt tools/tlsdev.sh"
         "tlspairs|    tls/src/pairs.rt tools/tlsdev.sh"
         "tlsconn|     tls/src/conn.rt tools/tlsdev.sh"
         "tlsresume|   tls/src/resume.rt tools/tlsdev.sh"
         "tlschacha|   tls/src/chacha.rt tools/tlsdev.sh"
         "tlswide|     tls/src/wide.rt tools/tlsdev.sh"
         "secret|    tls/src/secret.rt     tools/tlsdev.sh"
         "tlsweb|    tlsweb/src/main.rt    tools/tlswebdev.sh"
         "webfiles|   tlsweb/src/files.rt tools/tlswebdev.sh"
         "webstartup| tlsweb/src/startup.rt tools/tlswebdev.sh"
         "webhandshake| tlsweb/src/handshake.rt tools/tlswebdev.sh"
         "webhttp1|   tlsweb/src/http1.rt tools/tlswebdev.sh"
         "webhttp2|   tlsweb/src/http2.rt tools/tlswebdev.sh"
         "webtable|   tlsweb/src/table.rt tools/tlswebdev.sh"
         "stop|       tlsweb/src/stop.rt tools/tlswebdev.sh"
         "stopspec|   tlsweb/specs/Stop.antt tools/tlswebdev.sh"
         "tally|      tlsweb/src/tally.rt tools/tlswebdev.sh"
         "lognote|    http/src/lognote.rt tools/dev.sh"
         "notes|      tlsweb/src/notes.rt tools/tlswebdev.sh"
         "streams|    tlsweb/src/streams.rt tools/tlswebdev.sh"
         "notesspec|  tlsweb/specs/Notes.antt tools/tlswebdev.sh"
         "logs|       tlsweb/src/logs.rt tools/tlswebdev.sh"
         "logsspec|   tlsweb/specs/Logs.antt tools/tlswebdev.sh"
         "tallyspec|  tlsweb/specs/Tally.antt tools/tlswebdev.sh"
         "listen|     tlsweb/src/listen.rt tools/tlswebdev.sh"
         "listenspec| tlsweb/specs/Listen.antt tools/tlswebdev.sh"
         "webturns|   tlsweb/src/turns.rt tools/tlswebdev.sh"
         "renew|      tlsweb/src/renew.rt tools/tlswebdev.sh"
         "webrecords| tlsweb/src/records.rt tools/tlswebdev.sh"
         "upstream|  tlsweb/src/upstream.rt tools/tlswebdev.sh"
         "stage|     tlsweb/src/php.rt     tools/tlswebdev.sh"
         "h2php|     tlsweb/src/h2php.rt   tools/tlswebdev.sh"
         "plan|      tlsweb/src/plan.rt    tools/tlswebdev.sh"
         "gz|        tlsweb/src/gz.rt      tools/tlswebdev.sh"
         "h2|        h2/src/lib.rt         tools/h2dev.sh"
         "h2engine|  h2/src/engine.rt      tools/h2dev.sh"
         "hpack|     h2/src/hpack.rt       tools/h2dev.sh"
         "h2serve|   h2/src/serve.rt       tools/h2dev.sh"
         "h2fields|  h2/src/fields.rt tools/h2dev.sh"
         "h2answers| h2/src/answers.rt tools/h2dev.sh"
         "h2requests| h2/src/requests.rt tools/h2dev.sh"
         "h2sending| h2/src/sending.rt tools/h2dev.sh"
         "h2files|   h2/src/files.rt tools/h2dev.sh"
         "h2parts|   h2/src/parts.rt tools/h2dev.sh"
         "fcgi|      fcgi/src/lib.rt       tools/fcgidev.sh"
         "fcgiclient| fcgi/src/client.rt   tools/fcgidev.sh"
         "fcgicgi|   fcgi/src/cgi.rt       tools/fcgidev.sh"
         "fcgiup|    fcgi/src/up.rt        tools/fcgidev.sh"
         "gzip|      gzip/src/lib.rt       tools/gzipdev.sh"
         "gzdeflate| gzip/deflate/src/lib.rt tools/gzipdev.sh"
         "gzblocks|  gzip/blocks/src/lib.rt tools/gzipdev.sh"
         "gzblock|   gzip/blocks/src/block.rt tools/gzipdev.sh"
         "gzipspec|  gzip/specs/Lib.antt   tools/gzipdev.sh"
         "target|    http/proofs/Target.antt tools/dev.sh"
         "h2size|    h2/proofs/Size.antt   tools/h2dev.sh"
         "httpspec|  http/specs/Lib.antt   tools/dev.sh"
         "syntaxspec|  http/specs/Syntax.antt tools/dev.sh"
         "authorityspec| http/specs/Authority.antt tools/dev.sh"
         "targetspec|  http/specs/Target.antt tools/dev.sh"
         "headsspec|   http/specs/Heads.antt tools/dev.sh"
         "fixedspec|   http/specs/Fixed.antt tools/dev.sh"
         "decidingspec| http/specs/Deciding.antt tools/dev.sh"
         "readingspec| http/specs/Reading.antt tools/dev.sh"
         "namesspec|   http/specs/Names.antt tools/dev.sh"
         "rangesspec|  http/specs/Ranges.antt tools/dev.sh"
         "persistspec| http/specs/Persist.antt tools/dev.sh"
         "datesspec|   http/specs/Dates.antt tools/dev.sh"
         "conditionsspec| http/specs/Conditions.antt tools/dev.sh"
         "requestsspec| http/specs/Requests.antt tools/dev.sh"
         "responsesspec| http/specs/Responses.antt tools/dev.sh"
         "answersspec| http/specs/Answers.antt tools/dev.sh"
         "streamsspec| http/specs/Streams.antt tools/dev.sh"
         "phpspec|   http/specs/Php.antt   tools/dev.sh"
         "sitespec|  http/specs/Site.antt  tools/dev.sh"
         "siteconfspec| http/specs/Siteconf.antt tools/dev.sh"
         "preqspec|  http/specs/Preq.antt  tools/dev.sh"
         "prepspec|  http/specs/Prep.antt  tools/dev.sh"
         "redirspec| http/specs/Redir.antt tools/dev.sh"
         "loopsspec| http/specs/Loops.antt tools/dev.sh"
         "httpplanspec| http/specs/Plan.antt tools/dev.sh"
         "plainspec| http/specs/Plain.antt tools/dev.sh"
         "logline|   http/src/logline.rt   tools/dev.sh"
         "loglinespec| http/specs/Logline.antt tools/dev.sh"
         "logconf|   http/src/logconf.rt   tools/dev.sh"
         "logconfspec| http/specs/Logconf.antt tools/dev.sh"
         "acmeconf|  http/src/acmeconf.rt  tools/dev.sh"
         "acmeconfspec| http/specs/Acmeconf.antt tools/dev.sh"
         "p80model|  port80/specs/Lib.antt tools/port80dev.sh"
         "clientspec| fcgi/specs/Client.antt tools/fcgidev.sh"
         "cgispec|   fcgi/specs/Cgi.antt   tools/fcgidev.sh"
         "upspec|    fcgi/specs/Up.antt    tools/fcgidev.sh"
         "servespec| h2/specs/Serve.antt   tools/h2dev.sh"
         "enginespec| h2/specs/Engine.antt tools/h2dev.sh"
         "hpackspec| h2/specs/Hpack.antt   tools/h2dev.sh"
         "framespec| h2/specs/Lib.antt     tools/h2dev.sh"
         "tlsspec|   tls/specs/Lib.antt    tools/tlsdev.sh"
         "tlsshaspec|      tls/specs/Sha.antt tools/tlsdev.sh"
         "tlssha384spec|   tls/specs/Sha384.antt tools/tlsdev.sh"
         "tlskeccakspec| tls/specs/Keccak.antt tools/tlsdev.sh"
         "tlspolyspec| tls/specs/Poly.antt tools/tlsdev.sh"
         "tlsmlkemspec| tls/specs/Mlkem.antt tools/tlsdev.sh"
         "tlsecdsa384spec| tls/specs/Ecdsa384.antt tools/tlsdev.sh"
         "tlsderspec|   tls/specs/Der.antt tools/tlsdev.sh"
         "tlscertsspec| tls/specs/Certs.antt tools/tlsdev.sh"
         "tlschainspec| tls/specs/Chain.antt tools/tlsdev.sh"
         "tlsclientspec| tls/specs/Client.antt tools/tlsdev.sh"
         "tlsaesspec|      tls/specs/Aes.antt tools/tlsdev.sh"
         "tlsgcmspec|      tls/specs/Gcm.antt tools/tlsdev.sh"
         "tlscurvespec|    tls/specs/Curve.antt tools/tlsdev.sh"
         "tlsschedulespec| tls/specs/Schedule.antt tools/tlsdev.sh"
         "tlschachaspec|   tls/specs/Chacha.antt tools/tlsdev.sh"
         "tlssealingspec|  tls/specs/Sealing.antt tools/tlsdev.sh"
         "tlsecdsaspec|    tls/specs/Ecdsa.antt tools/tlsdev.sh"
         "tlsmessagesspec| tls/specs/Messages.antt tools/tlsdev.sh"
         "tlsserverspec|   tls/specs/Server.antt tools/tlsdev.sh"
         "tlssharespec|    tls/specs/Share.antt tools/tlsdev.sh"
         "tlskeyfilesspec| tls/specs/Keyfiles.antt tools/tlsdev.sh"
         "tlspairsspec| tls/specs/Pairs.antt tools/tlsdev.sh"
         "tlsresumespec|   tls/specs/Resume.antt tools/tlsdev.sh"
         "connspec|   tlsweb/specs/Conn.antt tools/tlswebdev.sh"
         "reqspec|    tlsweb/specs/Requests.antt tools/tlswebdev.sh"
         "closespec|  tlsweb/specs/Closing.antt tools/tlswebdev.sh"
         "startspec|  tlsweb/specs/Startup.antt tools/tlswebdev.sh"
         "tablespec|  tlsweb/specs/Table.antt tools/tlswebdev.sh"
         "replyspec|  tlsweb/specs/Replies.antt tools/tlswebdev.sh"
         "planspec|  tlsweb/specs/Plan.antt tools/tlswebdev.sh"
         "stagespec| tlsweb/specs/Php.antt tools/tlswebdev.sh")

die() { echo "controls: setup failed: $*" >&2; exit 2; }
here="$(cd "$(dirname "$0")" && pwd)"
logdir=""; lines=""; slice=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --log-dir) [[ $# -ge 2 ]] || die "--log-dir needs a directory"; logdir="$2"; shift 2 ;;
        --lines) [[ $# -ge 2 ]] || die "--lines needs a list"; lines="$2"; shift 2 ;;
        --slice) [[ $# -ge 2 ]] || die "--slice needs K/N"; slice="$2"; shift 2 ;;
        -h|--help) sed -n '2,34p' "$0"; exit 0 ;;
        *) break ;;
    esac
done
[[ $# -le 1 ]] || die "too many arguments"
[[ -z "$lines" || "$lines" =~ ^[0-9]+(-[0-9]+)?(,[0-9]+(-[0-9]+)?)*$ ]] || die "--lines takes N or N-M, comma-separated: $lines"
if [[ -n "$slice" ]]; then
    [[ "$slice" =~ ^([0-9]+)/([0-9]+)$ ]] || die "--slice takes K/N: $slice"
    sk=${BASH_REMATCH[1]}; sn=${BASH_REMATCH[2]}
    [[ $sn -ge 1 && $sk -ge 1 && $sk -le $sn ]] || die "--slice needs 1 <= K <= N: $slice"
fi
root="$(git -C "$here" rev-parse --show-toplevel 2>/dev/null)" || die "$here is not in a git checkout"
ctl="${1:-conformance/controls.txt}"
[[ -f "$ctl" || "$ctl" == /* ]] || ctl="$root/$ctl"
[[ -f "$ctl" ]] || die "no control file: $ctl"
ctl="$(cd "$(dirname "$ctl")" && pwd)/$(basename "$ctl")"
timeout="${CONTROLS_TIMEOUT:-3600}"
[[ "$timeout" =~ ^[0-9]+$ && "$timeout" -gt 0 ]] || die "CONTROLS_TIMEOUT must be a positive number of seconds"
lock="${CONTROLS_LOCK:-}"
if [[ -z "$lock" ]]; then
    common="$(cd "$root" && git rev-parse --git-common-dir)" || die "no git common dir"
    lock="$(cd "$root" && cd "$common" && pwd)/build.lock"
fi
rev="$(git -C "$root" rev-parse HEAD 2>/dev/null)" || die "no HEAD revision"
dirty="$(git -C "$root" status --porcelain --untracked-files=normal 2>/dev/null)"
[[ -n "$dirty" ]] && rev="$rev+dirty"
[[ -n "$logdir" ]] || logdir="$root/logs/controls-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$logdir" || die "cannot make $logdir"
logdir="$(cd "$logdir" && pwd)"

# --- snapshot ------------------------------------------------------------------------------
work="$(mktemp -d "${TMPDIR:-/tmp}/rattle-controls.XXXXXX")" || die "mktemp failed"
child=""
cleanup() { [[ -n "$child" ]] && kill -TERM "$child" 2>/dev/null; rm -rf "$work"; }
trap cleanup EXIT
trap 'echo "controls: interrupted; snapshot removed, checkout untouched" >&2; cleanup; trap - EXIT; exit 130' INT TERM HUP
cp "$ctl" "$work/controls.txt" || die "cannot read $ctl"
(cd "$root" && git ls-files -z -co --exclude-standard) | python3 -c '
import os, shutil, sys
root, dst = sys.argv[1], sys.argv[2]
for rel in sys.stdin.buffer.read().decode().split("\0"):
    if not rel or rel.startswith(("logs/", "out/")): continue
    src = os.path.join(root, rel)
    if not os.path.lexists(src): continue
    out = os.path.join(dst, rel); os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.islink(src): os.symlink(os.readlink(src), out)
    elif os.path.isfile(src): shutil.copy2(src, out)
' "$root" "$work/tree" || die "snapshot failed"
[[ -d "$work/tree" ]] || die "snapshot is empty"
if [[ -n "$dirty" ]]; then
    { git -C "$root" diff HEAD; printf '\n# untracked\n'; git -C "$root" ls-files -o --exclude-standard; } > "$logdir/source.diff"
fi
for t in "${targets[@]}"; do
    read -r f _ <<<"${t#*|}"
    [[ -f "$work/tree/$f" ]] || continue
    mkdir -p "$work/base/$(dirname "$f")"; cp "$work/tree/$f" "$work/base/$f"
done

# --- trials ------------------------------------------------------------------------------
# run_trial SCRIPT LOG: run the snapshot's copy of SCRIPT under the shared lock, with a timeout.
run_trial() {
    local script="$work/tree/${1#./}" log="$2" status
    if [[ ! -x "$script" ]]; then
        echo "controls-runner: trial script missing: $1" > "$log"; return 127
    fi
    RW_LOCK_HELD=1 perl -MFcntl=:flock -MPOSIX=:sys_wait_h -e '
        my ($lock, $limit, @cmd) = @ARGV;
        open(my $f, ">>", $lock) or do { print "controls-runner: lock unavailable: $!\n"; exit 125 };
        unless (flock($f, LOCK_EX | LOCK_NB)) {
            print STDERR "build queue: waiting for another container job\n";
            flock($f, LOCK_EX) or do { print "controls-runner: lock unavailable: $!\n"; exit 125 };
        }
        my $pid = fork() // do { print "controls-runner: fork failed: $!\n"; exit 125 };
        if (!$pid) { setpgrp(0, 0); exec @cmd or do { print "controls-runner: exec failed: $!\n"; exit 125 } }
        my $stop = sub { kill "TERM", -$pid; sleep 2; kill "KILL", -$pid; waitpid($pid, 0); exit 130 };
        $SIG{TERM} = $SIG{INT} = $SIG{HUP} = $stop;
        $SIG{ALRM} = sub { kill "TERM", -$pid; sleep 2; kill "KILL", -$pid; waitpid($pid, 0);
                           print "\ncontrols-runner: timeout after ${limit}s\n"; exit 124 };
        alarm $limit;
        waitpid($pid, 0);
        exit($? & 127 ? 128 + ($? & 127) : $? >> 8);' "$lock" "$timeout" "$script" < /dev/null > "$log" 2>&1 &
    child=$!
    wait "$child"; status=$?
    child=""
    return $status
}

# classify STATUS LOG FILE NAME TREE -> "outcome<TAB>kind<TAB>reason"
classify() {
    python3 - "$@" <<'PY'
import re, sys
status, log, f, name, tree = int(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
text = open(log, errors="replace").read()
lines = text.splitlines()
def out(o, k, r): print(f"{o}\t{k}\t{' '.join(r.split())[:300]}"); sys.exit(0)
for m in ("controls-runner: timeout", "controls-runner: lock", "controls-runner: trial script missing",
          "controls-runner: exec failed", "controls-runner: fork failed"):
    for l in lines:
        if l.startswith(m): out("harness", "-", l[len("controls-runner: "):])
passed = re.search(r"^\S+ passes its trial", text, re.M)
if status == 0:
    if passed: out("survived", "-", "trial passed")
    out("harness", "-", "trial exited 0 without 'passes its trial'")
# Checker diagnostics: "error: msg" then, within a few lines, "--> path:line:col".
diags = []
for i, l in enumerate(lines):
    m = re.match(r"error(\[\w+\])?: (.*)", l)
    if not m: continue
    loc = None
    for l2 in lines[i + 1:i + 4]:
        m2 = re.match(r"\s*--> (\S+?):(\d+):(\d+)\s*$", l2)
        if m2: loc = f"{m2.group(1)}:{m2.group(2)}"; break
        if l2.startswith("error"): break
    diags.append((m.group(2), loc))
comp = (f.split("/")[0] + "/",)
# Proof failures: unproved goals and failed tactics anywhere, and any error in a .antt proof
# except naming and typing ones (a missing field or name, privacy, arity).
goal = re.compile(r"has goals that|this hole needs|found no proof|goal does not follow|limit of splits")
typing = re.compile(r"has no field|has no `|can be named from here|is private|field here is private"
                    r"|doesn't implement|not in scope|argument\(s\) but has|is not a constructor|components but its type")
mine = [(m, l) for m, l in diags if (l and l.startswith(comp)) or (not l and goal.search(m))]
if not mine:
    if diags:
        locs = sorted({l or "?" for _, l in diags})
        out("harness", "-", f"exit {status}; diagnostics only outside {comp[0]}: " + ", ".join(locs[:5]))
    tail = next((l for l in reversed(lines) if l.strip()), "")
    out("harness", "-", f"exit {status}; no checker diagnostic; last line: {tail}")
proof = [(m, l) for m, l in mine if goal.search(m) or (l and l.split(":")[0].endswith(".antt") and not typing.search(m))]
if name == "types":
    if proof: out("elsewhere", "-", f"a proof refuses it, not the types: {proof[0][0]} @ {proof[0][1] or 'no location'}")
    here = [(m, l) for m, l in mine if l and l.split(":")[0] == f]
    if not here: out("unproved", "-", f"{mine[0][0]} @ {mine[0][1] or 'no location'}")
    out("refused", "types", f"{here[0][0]} @ {here[0][1]}")
if name != "-":
    # The declaration a diagnostic is in: the last line at or above it that starts in column 0.
    def within(l):
        path, n = l.split(":")[0], int(l.split(":")[1])
        if path == f or not path.endswith(".antt"): return None
        src = open(f"{tree}/{path}").read().split("\n")[:n]
        for t in reversed(src):
            d = re.match(r"(?:pub )?(?:abbrev )?(?:pub )?(?:data )?([^\s:(){}]+)", t)
            if d and not t.startswith("--"): return d.group(1)
    at = {}
    for m, l in proof:
        if l: at.setdefault(within(l), (m, l))
    if name in at: out("refused", "proof", f"{at[name][0]} @ {at[name][1]} in {name}")
    out("elsewhere", "-", f"not in {name}; fails in: " + (", ".join(sorted(k for k in at if k)) or mine[0][1] or "?"))
m, l = (proof or mine)[0]
out("refused" if proof else "unproved", "proof" if proof else "-", f"{m} @ {l or 'no location'}")
PY
}

# --- parse ---------------------------------------------------------------------------------
n=0; trials=""
: > "$work/plan"
while IFS= read -r line || [[ -n "$line" ]]; do
    n=$((n + 1))
    [[ -z "${line//[[:space:]]/}" || "$line" == \#* ]] && continue
    raw="$line"; file=http/src/lib.rt; check=tools/dev.sh; name=-
    if [[ "$line" =~ ^([a-z0-9]+)@([^\ :]+):\ (.*)$ ]]; then
        name="${BASH_REMATCH[2]}"; line="${BASH_REMATCH[1]}: ${BASH_REMATCH[3]}"
    fi
    for t in "${targets[@]}"; do
        p="${t%%|*}"; read -r f c <<<"${t#*|}"
        if [[ -n "$p" && "$line" == "$p: "* ]]; then line="${line#"$p: "}"; file=$f; check=$c; break; fi
    done
    id="L$n-$(printf '%s' "$raw" | shasum | cut -c1-8)"
    [[ "$file" != */specs/* || ( "$name" != - && "$name" != types ) ]] || die "line $n mutates a spec: say which proof must fail (prefix@NAME)"
    printf '%s\t%s\t%s\t%s\t%s\n' "$id" "$file" "$check" "$name" "$line" >> "$work/plan"
    [[ " $trials " == *" $check "* ]] || trials="$trials $check"
done < "$work/controls.txt"
# Selection: --lines keeps the listed lines, --slice a contiguous K-th of the plan sorted by trial.
if [[ -n "$lines$slice" ]]; then
    RW_LINES="$lines" RW_SLICE="$slice" python3 -c '
import os, sys
plan = [l for l in open(sys.argv[1]).read().split("\n") if l]
spec = os.environ["RW_LINES"]
if spec:
    keep = set()
    for part in spec.split(","):
        a, _, b = part.partition("-")
        keep.update(range(int(a), int(b or a) + 1))
    plan = [l for l in plan if int(l.split("\t")[0][1:].split("-")[0]) in keep]
if os.environ["RW_SLICE"]:
    k, n = map(int, os.environ["RW_SLICE"].split("/"))
    plan.sort(key=lambda l: l.split("\t")[2])  # stable: file order within a trial
    plan = plan[(k - 1) * len(plan) // n : k * len(plan) // n]
open(sys.argv[1], "w").write("".join(l + "\n" for l in plan))
' "$work/plan" || die "selection failed"
    trials=""
    while IFS=$'\t' read -r _ _ check _; do
        [[ " $trials " == *" $check "* ]] || trials="$trials $check"
    done < "$work/plan"
fi
sel=""
[[ -n "$lines" ]] && sel="$sel lines $lines"
[[ -n "$slice" ]] && sel="$sel slice $slice"
total=$(wc -l < "$work/plan" | tr -d ' ')
if [[ "$total" -eq 0 ]]; then
    [[ -n "$sel" ]] || die "no controls in $ctl"
    # An empty selection (a slice past the end, lines without controls) is not a failure.
    printf 'id\toutcome\tkind\tfile\ttrial\trevision\treason\n' > "$logdir/results.tsv"
    printf 'controls: 0 from %s (%s) at %s\nrefused: 0\nsurvived: 0\nelsewhere: 0\nunproved: 0\nharness: 0\nrefused by types, as meant: 0\n' \
        "$ctl" "${sel# }" "$rev" > "$logdir/summary.txt"
    cat "$logdir/summary.txt"; exit 0
fi
echo "controls: $total controls from $ctl${sel:+ (${sel# })} at $rev; logs in $logdir"

# --- baseline: every needed trial passes unmutated -----------------------------------------
for check in $trials; do
    blog="$logdir/baseline-$(basename "$check" .sh).log"
    run_trial "$check" "$blog"; st=$?
    if [[ $st -ne 0 ]] || ! grep -qE '^[^ ]+ passes its trial' "$blog"; then
        die "$check does not pass unmutated (exit $st, see $blog)"
    fi
    echo "baseline: $check passes"
done

# --- mutants -------------------------------------------------------------------------------
printf 'id\toutcome\tkind\tfile\ttrial\trevision\treason\n' > "$logdir/results.tsv"
i=0
while IFS=$'\t' read -r id file check name line; do
    i=$((i + 1))
    old="${line%% ||| *}"; new="${line#* ||| }"
    clog="$logdir/$id.log"
    st=""
    tree="$work/tree/$file"
    if [[ ! -f "$work/base/$file" ]]; then
        echo "controls-runner: source file missing in snapshot: $file" > "$clog"; st=1
        res=$(printf 'harness\t-\tsource file missing: %s' "$file")
    else
        cp "$work/base/$file" "$tree"
        if ! F="$tree" OLD="$old" NEW="$new" python3 -c '
import os, sys
p = os.environ["F"]; o = os.environ["OLD"].replace("\\n", "\n"); n = os.environ["NEW"].replace("\\n", "\n")
s = open(p, newline="").read()
if s.count(o) != 1: sys.exit(f"old text occurs {s.count(o)} times")
if o == n: sys.exit("old and new text are equal")
open(p, "w", newline="").write(s.replace(o, n))' > "$clog" 2>&1; then
            res=$(printf 'harness\t-\tmutation does not apply: %s' "$(tail -1 "$clog")")
        else
            run_trial "$check" "$clog"; st=$?
            res=$(classify "$st" "$clog" "$file" "$name" "$work/tree") || res=$(printf 'harness\t-\tclassifier failed')
        fi
        cp "$work/base/$file" "$tree"
    fi
    IFS=$'\t' read -r outcome kind reason <<<"$res"
    { printf '\n== control %s\nfile: %s\ntrial: %s\nrevision: %s\nold: %s\nnew: %s\nstatus: %s\noutcome: %s (%s)\nreason: %s\n' \
        "$id" "$file" "$check" "$rev" "$old" "$new" "${st:-none}" "$outcome" "$kind" "$reason"; } >> "$clog"
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$id" "$outcome" "$kind" "$file" "$check" "$rev" "$reason" >> "$logdir/results.tsv"
    tag="$outcome"; [[ "$outcome" == refused ]] && tag="refused($kind)"
    echo "[$i/$total] $tag $id: $reason"
done < "$work/plan"

# --- summary -------------------------------------------------------------------------------
{
    echo "controls: $total from $ctl${sel:+ (${sel# })} at $rev"
    for o in refused survived elsewhere unproved harness; do
        echo "$o: $(awk -F'\t' -v o="$o" 'NR > 1 && $2 == o' "$logdir/results.tsv" | wc -l | tr -d ' ')"
    done
    echo "refused by types, as meant: $(awk -F'\t' 'NR > 1 && $3 == "types"' "$logdir/results.tsv" | wc -l | tr -d ' ')"
    for o in survived elsewhere unproved harness; do
        awk -F'\t' -v o="$o" 'NR > 1 && $2 == o { print o ": " $1 " " $4 ": " $7 }' "$logdir/results.tsv"
    done
} > "$logdir/summary.txt"
cat "$logdir/summary.txt"
bad=$(awk -F'\t' 'NR > 1 && $2 != "refused"' "$logdir/results.tsv" | wc -l | tr -d ' ')
[[ "$bad" -eq 0 ]] && exit 0 || exit 1
}
