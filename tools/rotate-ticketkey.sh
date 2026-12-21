#!/usr/bin/env bash
# Rotates the session-ticket key in DIR/ticketkey (RFC 9325 3.4): a new random current key, then the old
# current key as the previous one (64 bytes). With no file yet it writes the new key alone (32 bytes).
# Written to a temp file in DIR, then renamed over the old file (atomic), mode 0400, same owner and group
# as the old file. No key byte is printed. Each server copy reads the file once at start: restart them.
set -euo pipefail
umask 077
if [[ $# -ne 1 || ! -d $1 ]]; then
    echo "usage: $0 DIR   (the folder that holds ticketkey)" >&2
    exit 2
fi
f="$1/ticketkey"
size() { wc -c < "$1" | tr -d ' '; }
owner() { stat -c %u:%g "$1" 2>/dev/null || stat -f %u:%g "$1"; }
if [[ -e $f || -L $f ]]; then
    [[ -f $f && ! -L $f ]] || { echo "$f is not a regular file: not changed" >&2; exit 1; }
    old=$(size "$f")
    [[ $old == 32 || $old == 64 ]] || { echo "$f has $old bytes, not 32 or 64: not changed" >&2; exit 1; }
fi
tmp=$(mktemp "$1/.ticketkey.XXXXXX")
trap 'rm -f "$tmp"' EXIT
openssl rand -out "$tmp" 32
if [[ -e $f ]]; then
    head -c 32 "$f" >> "$tmp"
    chown "$(owner "$f")" "$tmp"
fi
want=$([[ -e $f ]] && echo 64 || echo 32)
[[ $(size "$tmp") == "$want" ]] || { echo "new key file has the wrong size: not changed" >&2; exit 1; }
chmod 0400 "$tmp"
mv -f "$tmp" "$f"
trap - EXIT
echo "$f: new current key written ($want bytes); restart the server copies one at a time"
