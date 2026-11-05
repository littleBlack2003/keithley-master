# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Read exported files independently of WPF and check physical units/signs."""
import csv
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
folders = [Path(p) for p in sys.argv[1:]] or [ROOT / 'verification-pv' / f'sim-{model}' for model in ('2400', '2450')]


def read_export(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        schema, metadata = stream.readline(), json.loads(stream.readline().removeprefix('# '))
        rows = list(csv.DictReader(stream))
    assert 'schema=3' in schema, path
    return metadata, rows


for folder in folders:
    metadata, rows = read_export(folder / 'pv-complete.csv')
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
    with (folder / 'pv-result.csv').open(encoding='utf-8-sig', newline='') as stream:
        stream.readline(); summary_meta = json.loads(stream.readline().removeprefix('# '))
        summary = {row['Parameter']: row for row in csv.DictReader(stream)}
    assert summary_meta['settings']['runId'] == metadata['settings']['runId']
    assert math.isclose(float(summary['Pmax_sampled']['Value']), maximum, rel_tol=1e-12)
    assert summary['Efficiency']['Value'] == ''
    if metadata['mode'] == 'simulation':
        assert len(rows) == 71
        enriched, enriched_rows = read_export(folder / 'pv-with-efficiency.csv')
        params = enriched['photovoltaic']['parameters']; metrics = enriched['photovoltaic']['result']
        assert params == {'AreaCm2': .1, 'IrradianceMwCm2': 100}
        assert math.isclose(metrics['EfficiencyPercent'], 100*maximum/(.1*100/1000), rel_tol=1e-12)
        assert math.isclose(metrics['JscMaCm2'], 1000*abs(result['IscAmpsSigned'])/.1, rel_tol=1e-12)
        assert math.isclose(float(enriched_rows[0]['CurrentDensity_mA_cm2']), float(enriched_rows[0]['Current_A'])*1000/.1, rel_tol=1e-12)
        partial, partial_rows = read_export(folder / 'pv-cancelled.csv')
        assert partial['outcome'] == 'cancelled' and partial['outputOff'] is True
        assert 0 < len(partial_rows) < 701
        assert partial['photovoltaic']['result']['FillFactorPercent'] is None
        assert partial['photovoltaic']['result']['EfficiencyPercent'] is None
    else:
        assert len(rows) == 141 and metadata['model'] == '2400' and metadata['address'] == 'COM7'
        assert metadata['settings']['complianceI'] == .04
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
    print(f'PASS: {folder.name}: independent CSV, units, power sign, FF, metadata, missing-input handling' + (' and recalculation/cancellation.' if metadata['mode'] == 'simulation' else '.'))
