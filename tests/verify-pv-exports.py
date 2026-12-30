# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Read exported files independently of WPF and check physical units/signs."""
import csv
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
folders = [Path(p) for p in sys.argv[1:]] or [ROOT / 'verification-ci']


def read_export(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        schema, metadata = stream.readline(), json.loads(stream.readline().removeprefix('# '))
        rows = list(csv.DictReader(stream))
    assert 'schema=3' in schema, path
    return metadata, rows


def verify_export(path, summary_path, fixture=None):
    metadata, rows = read_export(path)
    result = metadata['photovoltaic']['result']
    sign = metadata.get('deviceCoordinateSign', 1)
    expected_polarity = metadata['settings'].get('polarity', 'normal')
    assert metadata['outcome'] == 'completed' and metadata['outputOff'] is True
    assert metadata['voltageKind'] == 'measured'
    assert len(rows) == result['PointCount']
    assert result['MppCaptured'] is True
    assert result['JscMaCm2'] is None and result['EfficiencyPercent'] is None
    assert sign * result['VocVoltsSigned'] > 0 and sign * result['IscAmpsSigned'] < 0
    assert result.get('DetectedPolarity', 'normal') == expected_polarity
    maximum = 0
    for row in rows:
        v, i, p = (float(row[key]) for key in ('Voltage_V', 'Current_A', 'OutputPower_W'))
        assert math.isfinite(v) and math.isfinite(i) and math.isfinite(p)
        assert math.isclose(p, -v*i, rel_tol=1e-12, abs_tol=1e-20)
        assert row['CurrentDensity_mA_cm2'] == ''
        assert row['Compliance'] in ('0', '1')
        if 'DeviceVoltage_V' in row:
            assert math.isclose(float(row['DeviceVoltage_V']), sign*v, rel_tol=1e-12, abs_tol=1e-20)
            assert math.isclose(float(row['DeviceCurrent_A']), sign*i, rel_tol=1e-12, abs_tol=1e-20)
            assert math.isclose(-float(row['DeviceVoltage_V'])*float(row['DeviceCurrent_A']), p, rel_tol=1e-12, abs_tol=1e-20)
        if sign * v >= 0: maximum = max(maximum, p)
    assert math.isclose(result['PmaxWatts'], maximum, rel_tol=1e-12)
    expected_ff = 100 * maximum / abs(result['VocVoltsSigned'] * result['IscAmpsSigned'])
    assert math.isclose(result['FillFactorPercent'], expected_ff, rel_tol=1e-12)
    with summary_path.open(encoding='utf-8-sig', newline='') as stream:
        stream.readline(); summary_meta = json.loads(stream.readline().removeprefix('# '))
        summary = {row['Parameter']: row for row in csv.DictReader(stream)}
    assert summary_meta['settings']['runId'] == metadata['settings']['runId']
    assert math.isclose(float(summary['Pmax_sampled']['Value']), maximum, rel_tol=1e-12)
    assert summary['Efficiency']['Value'] == ''
    assert summary_meta['mode'] == metadata['mode']
    assert 'simulatedDevicePolarity' not in metadata['settings']
    if fixture:
        original, original_rows = read_export(ROOT / 'tests' / 'fixtures' / fixture)
        assert metadata['mode'] == original['mode'] == 'simulation'
        assert metadata['settings']['runId'] == original['settings']['runId']
        assert len(rows) == len(original_rows) == 141
        assert math.isclose(maximum, .0015, rel_tol=1e-12)
        for saved, source in zip(rows, original_rows):
            for key in ('Voltage_V', 'Current_A', 'SourceVoltage_V', 'Status', 'Compliance'):
                assert float(saved[key]) == float(source[key]), key
    else:
        assert metadata['mode'] == 'hardware'
    if fixture == 'pv-normal.csv':
        enriched, enriched_rows = read_export(path.with_name('001_PV.csv'))
        assert enriched['mode'] == metadata['mode'] and enriched['settings'] == metadata['settings']
        params = enriched['photovoltaic']['parameters']; metrics = enriched['photovoltaic']['result']
        assert params == {'AreaCm2': .1, 'IrradianceMwCm2': 100}
        assert math.isclose(metrics['EfficiencyPercent'], 100*maximum/(.1*100/1000), rel_tol=1e-12)
        assert math.isclose(metrics['JscMaCm2'], 1000*abs(result['IscAmpsSigned'])/.1, rel_tol=1e-12)
        assert math.isclose(float(enriched_rows[0]['CurrentDensity_mA_cm2']), float(enriched_rows[0]['Current_A'])*1000/.1, rel_tol=1e-12)
    if metadata['model'] == '2400':
        assert result['CurrentLimited'] == any(row['Compliance'] == '1' for row in rows)
        for row in rows:
            status = int(row['Status'])
            assert bool(status & ((1 << 3) | (1 << 16))) == (row['Compliance'] == '1')
            assert abs(float(row['Current_A'])) <= metadata['settings']['complianceI'] * 1.01
    if expected_polarity == 'reversed':
        assert sign == -1
        assert math.isclose(float(rows[0]['SourceVoltage_V']), -metadata['settings']['startV'], abs_tol=1e-10)
        assert math.isclose(float(rows[-1]['SourceVoltage_V']), -metadata['settings']['stopV'], abs_tol=1e-10)
        assert float(summary['Voc_signed']['Value']) < 0 and float(summary['Isc_signed']['Value']) > 0
        assert float(summary['Voc_device']['Value']) > 0 and float(summary['Isc_device']['Value']) < 0
    print(f'PASS: {path.name}: independent CSV, units, power sign, FF, metadata, missing-input handling.')


for folder in folders:
    if (folder / 'run-a.csv').exists():
        verify_export(folder / 'run-a.csv', folder / 'run-a-result.csv', 'pv-normal.csv')
        verify_export(folder / 'run-b.csv', folder / 'run-b-result.csv', 'pv-reversed.csv')
    else:
        verify_export(folder / 'pv-complete.csv', folder / 'pv-result.csv')
