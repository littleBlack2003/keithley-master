# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Copy installed runtime dependency licenses into the distribution."""
from importlib import metadata
from pathlib import Path
import shutil
import sys

destination = Path(sys.argv[1])
destination.mkdir(parents=True, exist_ok=True)
for package in ('pyvisa', 'pyserial', 'typing_extensions'):
    distribution = metadata.distribution(package)
    found = False
    for entry in distribution.files or ():
        if entry.name.casefold().startswith(('license', 'copying')):
            source = Path(distribution.locate_file(entry))
            if source.is_file():
                shutil.copyfile(source, destination / (package + '-' + source.name))
                found = True
    if not found:
        # PySerial 3.5's published wheel omits its upstream LICENSE.txt.
        fallback = Path(__file__).resolve().parents[1] / 'licenses' / (package + '-LICENSE.txt')
        if package == 'pyserial' and distribution.version == '3.5' and fallback.is_file():
            shutil.copyfile(fallback, destination / fallback.name)
        else:
            raise RuntimeError('No license file found for bundled dependency: ' + package)
print('Copied PyVISA, PySerial and typing_extensions license files.')
