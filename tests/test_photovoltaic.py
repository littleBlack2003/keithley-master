# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

import importlib.util
from pathlib import Path
import sys
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'driver'))
spec = importlib.util.spec_from_file_location('pv_driver_tests', ROOT / 'driver' / 'driver.py')
driver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(driver)
from instrument_profiles import Scpi2400, Tsp2450, tsp_switch

SETTINGS = dict(startV=-.05, stopV=.65, stepV=.01, complianceI=.001,
                delayMs=0, photovoltaic=True, runId='pv')


class Response:
    def __init__(self, raw): self.raw = raw
    def query(self, command): return self.raw


class PhotovoltaicDriverTests(unittest.TestCase):
    def test_reversed_command_sweep_and_raw_readings_for_both_models(self):
        for model in ('2400', '2450'):
            with self.subTest(model=model):
                events = []
                engine = driver.Engine(events.append)
                engine.connect('COM7', True, model)
                settings = dict(SETTINGS, polarity='reversed', simulatedDevicePolarity='reversed')
                self.assertEqual(driver.voltages(settings)[0], .05)
                self.assertEqual(driver.voltages(settings)[-1], -.65)
                result = engine.scan(settings, threading.Event(), 'reverse')
                self.assertIsNone(result['error']); self.assertTrue(result['outputOff'])
                points = [p for p in events if p['type'] == 'point']
                self.assertEqual(len(points), 71)
                at_zero = next(p for p in points if p['sourceVoltage'] == 0)
                self.assertGreater(at_zero['current'], 0)
                self.assertEqual(points[0]['sourceVoltage'], .05)
                self.assertEqual(points[-1]['sourceVoltage'], -.65)
                peak = max(points, key=lambda p: -p['voltage'] * p['current'])
                self.assertLess(peak['voltage'], 0); self.assertGreater(peak['current'], 0)
                self.assertGreater(-peak['voltage'] * peak['current'], 5e-6)

    def test_reversed_source_is_independent_from_simulated_physical_wiring(self):
        events = []
        engine = driver.Engine(events.append); engine.connect('COM7', True, '2400')
        engine.scan(dict(SETTINGS, polarity='reversed', simulatedDevicePolarity='normal'), threading.Event(), 'mismatch')
        at_zero = next(p for p in events if p['type'] == 'point' and p['sourceVoltage'] == 0)
        self.assertLess(at_zero['current'], 0)
        self.assertTrue(events[-1]['outputOff'])

    def test_reverse_invalid_polarity_rejected_before_output(self):
        for value in ('auto', 'reverse', '', None, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                driver.voltages(dict(SETTINGS, polarity=value))

    def test_reverse_cancel_preserves_raw_point_and_turns_off(self):
        events = []; cancel = threading.Event()
        def emit(event):
            events.append(event)
            if event['type'] == 'point': cancel.set()
        engine = driver.Engine(emit); engine.connect('COM7', True, '2400')
        engine.scan(dict(SETTINGS, polarity='reversed', simulatedDevicePolarity='reversed'), cancel, 'reverse-stop')
        self.assertEqual(events[-1]['count'], 1)
        self.assertTrue(events[-1]['cancelled']); self.assertTrue(events[-1]['outputOff'])
        self.assertGreater(events[0]['current'], 0)

    def test_both_models_return_measured_iv_and_compliance(self):
        for model in ('2400', '2450'):
            with self.subTest(model=model):
                events = []
                engine = driver.Engine(events.append)
                engine.connect('COM7', True, model)
                result = engine.scan(SETTINGS, threading.Event(), 'pv')
                self.assertIsNone(result['error'])
                self.assertTrue(result['outputOff'])
                points = [e for e in events if e['type'] == 'point']
                self.assertEqual(len(points), 71)
                self.assertTrue(all(p['voltageKind'] == 'measured' and p['compliance'] is False for p in points))
                self.assertTrue(any(p['current'] < 0 for p in points))
                self.assertTrue(any(p['current'] > 0 for p in points))
                self.assertGreater(max(-p['voltage'] * p['current'] for p in points), 5e-6)
                engine.disconnect()

    def test_compliance_uses_voltage_readback_not_setpoint(self):
        for model in ('2400', '2450'):
            with self.subTest(model=model):
                events = []
                engine = driver.Engine(events.append)
                engine.connect('COM7', True, model)
                engine.scan(dict(SETTINGS, complianceI=5e-6), threading.Event(), 'pv')
                points = [e for e in events if e['type'] == 'point']
                self.assertTrue(any(p['compliance'] for p in points))
                self.assertTrue(any(abs(p['voltage'] - p['sourceVoltage']) > .01 for p in points))
                self.assertTrue(all(abs(p['current']) <= 5.00001e-6 for p in points))
                self.assertTrue(events[-1]['outputOff'])

    def test_2400_status_and_actual_voltage(self):
        enabled = (1 << 11) | (1 << 12)
        v, i, limited, status = Scpi2400.sample(Response(f'.25,-1e-5,{enabled}'), .6, True)
        self.assertEqual(v, .25)
        self.assertEqual(i, -1e-5)
        self.assertFalse(limited)
        self.assertEqual(status, enabled)
        for bit in (3, 16):
            self.assertTrue(Scpi2400.sample(Response(f'.25,-1e-5,{enabled | (1 << bit)}'), .6, True)[2])

    def test_2400_rejects_missing_functions_overrange_and_invalid_status(self):
        enabled = (1 << 11) | (1 << 12)
        for status in ('nan', '-1', '6.5', '16777216', '0', str(enabled | 1), str(enabled | 16)):
            with self.subTest(status=status), self.assertRaises(ValueError):
                Scpi2400.sample(Response('.25,-1e-5,' + status), .6, True)
        with self.assertRaises(ValueError): Scpi2400.sample(Response('.25,-1e-5'), .6, True)

    def test_pv_configuration_enables_simultaneous_measured_voltage(self):
        commands = Scpi2400.configuration(SETTINGS)
        self.assertIn(':SENS:FUNC:CONC ON', commands)
        self.assertIn(':SENS:FUNC "VOLT","CURR"', commands)
        self.assertIn(':FORM:ELEM VOLT,CURR,STAT', commands)
        self.assertIn('smu.source.readback = smu.ON', Tsp2450.configuration(SETTINGS))
        self.assertNotIn(':SENS:FUNC:CONC ON', Scpi2400.configuration(dict(SETTINGS, photovoltaic=False)))

    def test_invalid_pv_status_still_closes_output(self):
        events = []
        engine = driver.Engine(events.append)
        engine.connect('COM7', True, '2400')
        original = engine.instrument.query
        engine.instrument.query = lambda c: '.25,-1e-5,nan' if c == ':READ?' else original(c)
        engine.scan(SETTINGS, threading.Event(), 'pv')
        self.assertTrue(events[-1]['outputOff'])
        self.assertIn('无效状态字', events[-1]['error'])
        self.assertEqual(events[-1]['count'], 0)

    def test_tsp_enum_validation(self):
        for raw in ('smu.OFF', '0', '0.00000e+00'): self.assertFalse(tsp_switch(raw))
        for raw in ('smu.ON', '1', '1.00000e+00'): self.assertTrue(tsp_switch(raw))
        for raw in ('nil', 'nan', '', 'smu.UNKNOWN'):
            with self.assertRaises(ValueError): tsp_switch(raw)

    def test_tsp_bad_readback_still_closes_output(self):
        events = []
        engine = driver.Engine(events.append)
        engine.connect('', True, '2450')
        original = engine.instrument.query
        engine.instrument.query = lambda c: 'nil' if c.startswith('print(defbuffer1.sourcevalues') else original(c)
        engine.scan(SETTINGS, threading.Event(), 'pv')
        self.assertTrue(events[-1]['outputOff'])
        self.assertIsNotNone(events[-1]['error'])
        self.assertEqual(events[-1]['count'], 0)


if __name__ == '__main__': unittest.main()
