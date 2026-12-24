# Container jobs take turns: one lock shared by every worktree of this repo.
# Source it right after the script's cd; the script then reruns under the lock.
if [[ -z "${RW_LOCK_HELD:-}" ]]; then
    lock="$(cd "$(git rev-parse --git-common-dir)" && pwd)/build.lock"
    # The script runs from the root (tools/) or from its own folder (tests/).
    self="$PWD/tools/$(basename "$0")"; [[ -f "$self" ]] || self="$PWD/$(basename "$0")"
    export RW_LOCK_HELD=1
    exec perl -MFcntl=:flock -e '
        $^F = 255; open(my $f, ">>", shift) or die "build queue: $!\n";
        unless (flock($f, LOCK_EX | LOCK_NB)) {
            print STDERR "build queue: waiting for another container job\n";
            flock($f, LOCK_EX) or die "build queue: $!\n";
        }
        exec @ARGV or die "build queue: $!\n";' "$lock" "$self" "$@"
fi
