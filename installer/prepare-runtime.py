# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Fetch unmodified runtime packages from NI's public NIPM feed; verify published SHA256."""
import concurrent.futures
import gzip
import hashlib
import json
from pathlib import Path
import re
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent
FEED = 'https://download.ni.com/support/nipkg/products/ni-v/ni-visa/26.5/released/'
index = gzip.decompress(urllib.request.urlopen(FEED + 'Packages.gz', timeout=30).read()).decode('utf-8-sig').replace('\r\n', '\n')
records = {}
for block in re.split(r'\n\s*\n', index):
    fields = {}
    for line in block.splitlines():
        if ': ' in line and not line.startswith(' '):
            key, value = line.split(': ', 1)
            fields[key] = value
    if 'Package' in fields:
        name = fields['Package']
        if name not in records or fields['Version'] > records[name]['Version']:
            records[name] = fields

selected = {}
todo = ['ni-visa-runtime', 'ni-certificates']
while todo:
    name = todo.pop()
    if name in selected: continue
    if name not in records: raise RuntimeError('Missing dependency: ' + name)
    item = selected[name] = records[name]
    for key in ('Depends', 'Eula'):
        for dependency in item.get(key, '').split(','):
            if not dependency.strip(): continue
            if '|' in dependency: raise RuntimeError('Dependency alternative requires review: ' + dependency)
            todo.append(dependency.strip().split()[0])

destination = ROOT / 'runtime-packages'
destination.mkdir(exist_ok=True)
print('Runtime dependency closure:', len(selected), 'packages,', sum(int(r['Size']) for r in selected.values()), 'bytes', flush=True)

def fetch(item):
    url = urllib.parse.urljoin(FEED, item['Filename'])
    path = destination / Path(item['Filename']).name
    expected = item['SHA256'].lower()
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == expected:
        return item
    data = urllib.request.urlopen(url, timeout=60).read()
    if len(data) != int(item['Size']) or hashlib.sha256(data).hexdigest() != expected:
        raise RuntimeError('Integrity check failed: ' + item['Package'])
    path.write_bytes(data)
    print('Verified:', item['Package'], flush=True)
    return item

with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
    list(executor.map(fetch, selected.values()))
(ROOT / 'runtime-manifest.json').write_text(json.dumps({'source': FEED, 'packages': list(selected.values())}, indent=2), encoding='utf-8')
print('PASS: required runtime packages and EULAs downloaded and verified.', flush=True)
