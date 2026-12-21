#!/usr/bin/env python3
"""Decodes every story of http2jp/hpack-test-case with h2's proved HPACK decoder.

Usage: hpack_corpus.py CORPUS_DIR COMMAND...  (COMMAND runs the h2corpus binary).
A story whose encoder used a table larger than the 4096 octets we advertise
(SETTINGS_HEADER_TABLE_SIZE) is skipped: rejecting it is the correct answer.
"""
import json, os, subprocess, sys

def stories(root):
    for d in sorted(os.listdir(root)):
        p = os.path.join(root, d)
        if d.startswith('.') or d == 'raw-data' or not os.path.isdir(p):
            continue
        for f in sorted(os.listdir(p)):
            if f.endswith('.json'):
                yield d, f, os.path.join(p, f)

def main():
    root, cmd = sys.argv[1], sys.argv[2:]
    lines, expect, skipped = [], [], 0
    for impl, name, path in stories(root):
        with open(path, encoding='utf-8') as fh:
            st = json.load(fh)
        cases = st.get('cases', [])
        if not cases or any('wire' not in c for c in cases):
            continue
        if any((c.get('header_table_size') or 0) > 4096 for c in cases):
            skipped += 1
            continue
        for k, c in enumerate(cases):
            lines.append(('1' if k == 0 else '0') + ' ' + c['wire'].lower() + '\n')
            fields = [(n.encode('utf-8'), v.encode('utf-8')) for h in c['headers'] for n, v in h.items()]
            expect.append((impl, name, c.get('seqno', k), fields))
    res = subprocess.run(cmd, input=''.join(lines).encode(), stdout=subprocess.PIPE, check=True)
    got = res.stdout.decode().split('\n')
    bad = 0
    for (impl, name, seq, fields), line in zip(expect, got):
        if line == 'E':
            dec = None
        else:
            dec = []
            for item in line.split(' ')[1:]:
                n, v = item.split(':')
                dec.append((bytes.fromhex(n), bytes.fromhex(v)))
        if dec != fields:
            bad += 1
            if bad <= 10:
                print('MISMATCH %s/%s case %s' % (impl, name, seq))
    if len(got) < len(expect):
        print('short output: %d lines for %d blocks' % (len(got), len(expect)))
        bad += 1
    print('%d header blocks decoded, %d mismatches, %d stories skipped (table above 4096)' % (len(expect), bad, skipped))
    sys.exit(1 if bad else 0)

if __name__ == '__main__':
    main()
