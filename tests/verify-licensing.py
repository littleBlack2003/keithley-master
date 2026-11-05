# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Verify attribution and required license files in source and distributions."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
AUTHOR = 'littleBlack2003'
APACHE_SHA256 = 'cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30'
REQUIRED = ('LICENSE', 'NOTICE', 'THIRD_PARTY_NOTICES.md', 'docs/LICENSING.md',
            'licenses/MIT-1.4.1.txt', 'licenses/pyserial-LICENSE.txt')


def digest(data):
    return hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest()


def check_source():
    assert digest((ROOT / 'LICENSE').read_bytes()) == APACHE_SHA256, 'Apache text was modified'
    assert 'Copyright 2026 ' + AUTHOR in (ROOT / 'NOTICE').read_text(encoding='utf-8-sig')
    legacy = (ROOT / 'licenses/MIT-1.4.1.txt').read_text(encoding='utf-8-sig')
    assert legacy.startswith('MIT License') and 'Copyright (c) 2026 ' + AUTHOR in legacy
    project = ET.parse(ROOT / 'KeithleyMaster/KeithleyMaster.csproj').getroot()
    assert project.findtext('.//Authors') == AUTHOR
    assert AUTHOR in project.findtext('.//Copyright', '')
    assert project.findtext('.//PackageLicenseExpression') == 'Apache-2.0'
    # New contributors may credit their own new files. Original core files
    # must continue to retain the original project's attribution.
    for path in ('KeithleyMaster/MainWindow.xaml.cs', 'KeithleyMaster/Workbench.cs',
                 'KeithleyMaster/PhotovoltaicAnalysis.cs', 'driver/driver.py',
                 'driver/instrument_profiles.py', 'driver/serial_transport.py'):
        content = (ROOT / path).read_text(encoding='utf-8-sig')
        assert 'SPDX-FileCopyrightText: 2026 ' + AUTHOR in content[:300], path
    paths = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).decode('utf-8').split('\0')
    count = 0
    for path in filter(None, paths):
        if Path(path).suffix.lower() not in ('.cs', '.xaml', '.csproj', '.py', '.ps1', '.nsi', '.yml'):
            continue
        content = (ROOT / path).read_text(encoding='utf-8-sig')
        assert 'SPDX-FileCopyrightText:' in content[:300] and 'SPDX-License-Identifier: Apache-2.0' in content[:300], path
        count += 1
    return count


def check_distribution(read):
    for path in REQUIRED:
        assert digest(read(path)) == digest((ROOT / path).read_bytes()), 'Distribution mismatch: ' + path
    for name in ('Python-LICENSE.txt', 'dotnet-LICENSE.txt', 'dotnet-ThirdPartyNotices.txt',
                 'pyvisa-LICENSE', 'typing_extensions-LICENSE'):
        assert read('licenses/' + name).strip(), 'Missing third-party license: ' + name


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publish', type=Path)
    parser.add_argument('--archive', type=Path)
    args = parser.parse_args()
    count = check_source()
    if args.publish:
        check_distribution(lambda path: (args.publish / path).read_bytes())
    if args.archive:
        with zipfile.ZipFile(args.archive) as archive:
            check_distribution(archive.read)
    print(f'PASS: Apache-2.0 text, original-author NOTICE, {count} source headers, assembly metadata'
          + ('; published attribution and third-party licenses' if args.publish else '')
          + ('; portable ZIP attribution' if args.archive else '') + '.')
