#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Check packages/ against index.json: every listed file exists with its size and SHA-256, nothing is unlisted."""
import hashlib, json, os, sys

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
index = json.load(open(os.path.join(root, 'index.json'), encoding='utf-8'))
bad = 0
listed = set()
for e in index['files']:
    path = os.path.join(root, 'packages', e['file'])
    listed.add(os.path.normpath(path))
    if not os.path.isfile(path):
        print('missing', e['file']); bad += 1; continue
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    if os.path.getsize(path) != e['size'] or h.hexdigest() != e['sha256']:
        print('differs', e['file']); bad += 1
for d, _, files in os.walk(os.path.join(root, 'packages')):
    for n in files:
        if n != '.gitkeep' and os.path.normpath(os.path.join(d, n)) not in listed:
            print('unlisted', os.path.relpath(os.path.join(d, n), root)); bad += 1
print('%d files listed, %d problems' % (len(index['files']), bad))
sys.exit(1 if bad else 0)
