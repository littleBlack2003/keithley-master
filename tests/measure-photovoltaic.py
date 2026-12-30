# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Real-device diagnostic; all output parameters must be explicitly supplied."""
import argparse
import csv
import json
import os
from pathlib import Path
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'driver'))
from driver import Engine, require_hardware, voltages

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--config', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
config = json.loads(args.config.read_text(encoding='utf-8-sig'))
require_hardware(config)
settings = config['settings'] | {'photovoltaic': True, 'runId': 'real-pv-debug'}
voltages(settings)
folder = args.output.resolve()
folder.mkdir(parents=True, exist_ok=True)
os.environ['KEITHLEY_MASTER_LOG_DIR'] = str(folder / 'trace')
events = []
def emit(event):
    events.append(event)
    if event['type'] == 'point' and len(events) % 20 == 0:
        print(json.dumps(event, ensure_ascii=False), flush=True)
    elif event['type'] == 'finished': print(json.dumps(event, ensure_ascii=False), flush=True)

engine = Engine(emit)
connection = None
result = None
try:
    connection = engine.connect(config['address'], config['model'], config.get('serial'),
                                config.get('transport'), channel=config.get('channel', 1))
    print(json.dumps(connection, ensure_ascii=False), flush=True)
    result = engine.scan(settings, threading.Event(), settings['runId'])
finally:
    points = [event for event in events if event['type'] == 'point']
    (folder / 'measurement.json').write_text(json.dumps(dict(connection=connection, settings=settings,
        result=result, events=events), ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    with (folder / 'measurement.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['SourceVoltage_V', 'MeasuredVoltage_V', 'Current_A', 'OutputPower_W', 'Compliance', 'Status'])
        for p in points: writer.writerow([p['sourceVoltage'], p['voltage'], p['current'], -p['voltage']*p['current'], p['compliance'], p['status']])
    engine.disconnect()
if not result or result['error'] or not result['outputOff']:
    raise SystemExit('FAIL: ' + str(result))
print('PASS: real photovoltaic-mode acquisition; output OFF verified; ' + str(len(points)) + ' points.', flush=True)
