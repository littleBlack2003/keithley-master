# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Build and checksum every entry of the portable Windows package."""
import hashlib
import os
from pathlib import Path
import uuid
import zipfile

root = Path(__file__).resolve().parents[1]
source = (root / 'publish').resolve()
assert source.is_relative_to(root)
destination = root / 'KeithleyMaster-Windows-x64.zip'
temporary = root / ('.portable-' + uuid.uuid4().hex + '.zip')
files = {p.relative_to(source).as_posix(): p for p in source.rglob('*') if p.is_file()}
with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
    for name, path in sorted(files.items()): archive.write(path, name)
with zipfile.ZipFile(temporary) as archive:
    assert len(archive.infolist()) == len(files)
    assert set(archive.namelist()) == set(files)
    for name, path in files.items():
        assert hashlib.sha256(archive.read(name)).digest() == hashlib.sha256(path.read_bytes()).digest(), name
os.replace(temporary, destination)
print(f'PASS: portable ZIP built; all {len(files)} entries match published files; {destination.stat().st_size} bytes.')
