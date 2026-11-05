# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Generate deterministic synthetic CSVs; never opens an instrument connection."""
import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

DESTINATION = Path(__file__).resolve().parent / 'fixtures'
HEADER = ['TimestampUTC', 'Elapsed_s', 'Voltage_V', 'Current_A', 'OutputPower_W',
          'CurrentDensity_mA_cm2', 'Compliance', 'SourceVoltage_V', 'Status',
          'DeviceVoltage_V', 'DeviceCurrent_A', 'DeviceCurrentDensity_mA_cm2']


def write_fixture(polarity):
    sign = 1 if polarity == 'normal' else -1
    metadata = {
        'name': 'Synthetic PV / ' + polarity,
        'identity': 'SIMULATION,MODEL 2400,DEMO,1.0',
        'model': '2400', 'address': 'SIMULATION', 'mode': 'simulation',
        'outcome': 'completed', 'outputOff': True, 'voltageKind': 'measured',
        'deviceCoordinateSign': sign, 'voltageSettingsCoordinates': 'device',
        'settings': dict(startV=-.2, stopV=1.2, stepV=.01, complianceI=.1,
                         delayMs=0, runId='fixture-linear-' + polarity,
                         photovoltaic=True, polarity=polarity),
        'photovoltaic': {'parameters': {'AreaCm2': None, 'IrradianceMwCm2': None}},
        'dataOrigin': 'synthetic analytical fixture; no hardware used',
    }
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    with (DESTINATION / ('pv-' + polarity + '.csv')).open('w', encoding='utf-8-sig', newline='') as stream:
        stream.write('# Keithley Master WPF; schema=3\n')
        stream.write('# ' + json.dumps(metadata, ensure_ascii=False, separators=(',', ':')) + '\n')
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(HEADER)
        for index in range(141):
            v_device = (index - 20) / 100
            i_device = (v_device - .6) / 60
            v, i = sign * v_device, sign * i_device
            values = [(start + timedelta(milliseconds=index * 100)).isoformat(), index / 10,
                      v, i, -v * i, '', 0, v, 3072, v_device, i_device, '']
            writer.writerow([format(x, '.17g') if isinstance(x, float) else x for x in values])


if __name__ == '__main__':
    DESTINATION.mkdir(exist_ok=True)
    for wiring in ('normal', 'reversed'):
        write_fixture(wiring)
    (DESTINATION / 'pv-summary.csv').write_text(
        '# Keithley Master photovoltaic summary; schema=1\n# {"dataOrigin":"synthetic"}\n'
        'Parameter,Value,Unit\nVoc_signed,0.6,V\n', encoding='utf-8-sig')
    print('Generated synthetic normal/reversed fixtures and a summary-only rejection sample.')
