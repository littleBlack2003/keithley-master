# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

import importlib.util
import json
import queue
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch
import types

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'driver'))
spec = importlib.util.spec_from_file_location('driver', ROOT / 'driver' / 'driver.py')
driver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(driver)

SETTINGS = dict(startV=-0.1, stopV=0.8, stepV=0.1, complianceI=0.1, delayMs=0, runId='test')


class DriverTests(unittest.TestCase):
    def test_switch_sense_per_scan_and_read_actual_voltage(self):
        for model in ('2400', '2450'):
            events = []
            engine = driver.Engine(events.append)
            engine.connect('', True, model)
            for four_wire, pv in [(True, False), (False, False), (True, True), (False, True)]:
                with self.subTest(model=model, four_wire=four_wire, pv=pv):
                    events.clear()
                    settings = dict(SETTINGS, complianceI=0.001, fourWire=four_wire, photovoltaic=pv)
                    engine.scan(settings, threading.Event(), 'test')
                    self.assertIsNone(events[-1]['error'])
                    self.assertTrue(events[-1]['outputOff'])
                    self.assertEqual(engine.instrument.four_wire, four_wire)
                    self.assertEqual(events[0]['voltageKind'], 'measured' if pv or four_wire else 'source_setpoint')
                    if four_wire and not pv:
                        self.assertTrue(events[0]['compliance'])
                        self.assertAlmostEqual(events[0]['voltage'], 0.6)
                        self.assertAlmostEqual(events[0]['sourceVoltage'], -0.1)

    def test_sense_mismatch_blocks_output(self):
        for model in ('2400', '2450'):
            events = []
            engine = driver.Engine(events.append)
            engine.connect('', True, model)
            instrument = engine.instrument
            query = instrument.query
            def wrong_sense(command):
                if command == ':SYST:RSEN?' or command.startswith('print(smu.measure.sense == '): return '0'
                return query(command)
            with patch.object(instrument, 'query', wrong_sense), patch.object(instrument, 'write', wraps=instrument.write) as write:
                engine.scan(dict(SETTINGS, fourWire=True), threading.Event(), 'test')
                self.assertNotIn((engine.profile.on_command,), [c.args for c in write.call_args_list])
                self.assertIn('感测模式', events[-1]['error'])
                self.assertTrue(events[-1]['outputOff'])
        for bad in ('false', '4', 1, None):
            with self.assertRaises(ValueError): driver.voltages(dict(SETTINGS, fourWire=bad))

    def test_configuration_error_prevents_enabling_output(self):
        events = []
        class BadConfiguration(driver.Simulator):
            problem = False
            enabled = False
            def write(self, command):
                if command == 'smu.measure.nplc = 1': self.problem = True
                if command == 'smu.source.output = smu.ON': self.enabled = True
                super().write(command)
            def query(self, command):
                if command == 'print(eventlog.getcount(eventlog.SEV_ERROR))': return '1' if self.problem else '0'
                if command == 'print(eventlog.next(eventlog.SEV_ERROR))': return '-222\tParameter data out of range'
                return super().query(command)
        engine = driver.Engine(events.append); engine.instrument = BadConfiguration()
        engine.scan(SETTINGS, threading.Event(), 'test')
        self.assertFalse(engine.instrument.enabled)
        self.assertTrue(events[-1]['outputOff'])
        self.assertIn('Parameter data out of range', events[-1]['error'])

    def test_nil_reading_reports_instrument_error_and_turns_output_off(self):
        events = []
        class NilReading(driver.Simulator):
            problem = False
            def query(self, command):
                if command == 'print(smu.measure.read())': self.problem = True; return 'nil'
                if command == 'print(eventlog.getcount(eventlog.SEV_ERROR))': return '1' if self.problem else '0'
                if command == 'print(eventlog.next(eventlog.SEV_ERROR))': return '-111\tMeasurement failed'
                return super().query(command)
        engine = driver.Engine(events.append); engine.instrument = NilReading()
        engine.scan(SETTINGS, threading.Event(), 'test')
        self.assertFalse(engine.instrument.output)
        self.assertIn('Measurement failed', events[-1]['error'])
        self.assertTrue(events[-1]['outputOff'])

    def test_output_state_matches_real_tsp_enums_and_numeric_legacy(self):
        for value in ('smu.OFF', ' smu.OFF\r\n', '0', '0.0', '0.00000e+00'):
            self.assertTrue(driver.output_is_off(value), value)
        for value in ('smu.ON', '1', 'nan', 'inf', '', 'nil', 'unexpected'):
            self.assertFalse(driver.output_is_off(value), value)

    def test_usb_discovery_filters_2450_and_closes_manager(self):
        class Resources:
            closed = False
            def list_resources(self, pattern):
                return ('USB0::0x05E6::0x2450::123::0::INSTR', 'USB0::1510::9296::456::INSTR',
                        'USB0::0x05E6::0x2602::789::INSTR', 'USB0::0x1234::0x2450::other::INSTR')
            def close(self): self.closed = True
        resources = Resources()
        with patch.dict(sys.modules, {'pyvisa': types.SimpleNamespace(ResourceManager=lambda backend: resources)}):
            found = driver.Engine.discover()
        self.assertEqual(len(found['addresses']), 2)
        self.assertTrue(found['visaReady'])
        self.assertTrue(resources.closed)

    def test_live_protocol_stop_and_busy_rejection(self):
        proc = subprocess.Popen([sys.executable, str(ROOT / 'driver' / 'driver.py')],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, encoding='utf-8',
                                env=__import__('os').environ | {'PYTHONIOENCODING': 'utf-8'})
        messages = queue.Queue()
        def read():
            for line in proc.stdout: messages.put(json.loads(line))
        threading.Thread(target=read, daemon=True).start()
        def send(identifier, action, payload=None):
            proc.stdin.write(json.dumps(dict(id=identifier, action=action, payload=payload)) + '\n')
            proc.stdin.flush()
        def until(predicate):
            received = []
            while True:
                msg = messages.get(timeout=5)
                received.append(msg)
                if predicate(msg): return received
        try:
            self.assertEqual(messages.get(timeout=5)['type'], 'ready')
            send('connect', 'connect', {'simulation': True})
            reply = until(lambda m: m.get('id') == 'connect')[-1]
            self.assertTrue(reply['ok'])
            send('start', 'start', dict(SETTINGS, stepV=.001, delayMs=100))
            until(lambda m: m['type'] == 'point')
            send('duplicate', 'start', SETTINGS)
            reply = until(lambda m: m.get('id') == 'duplicate')[-1]
            self.assertFalse(reply['ok'])
            send('stop', 'stop')
            events = until(lambda m: m.get('id') == 'stop')
            terminal = next(m for m in events if m['type'] == 'finished')
            self.assertTrue(terminal['cancelled'])
            self.assertTrue(terminal['outputOff'])
            self.assertGreater(terminal['count'], 0)
            self.assertLess(terminal['count'], 901)
            self.assertTrue(events[-1]['ok'])
            send('shutdown', 'shutdown')
            self.assertTrue(until(lambda m: m.get('id') == 'shutdown')[-1]['ok'])
            proc.wait(timeout=5)
            self.assertEqual(proc.returncode, 0)
        finally:
            if proc.poll() is None: proc.kill(); proc.wait(timeout=5)
            proc.stdin.close(); proc.stdout.close(); proc.stderr.close()

    def test_endpoints_reverse_and_validation(self):
        self.assertEqual(driver.voltages(SETTINGS), [-0.1, 0, .1, .2, .3, .4, .5, .6, .7, .8])
        self.assertEqual(driver.voltages(dict(SETTINGS, startV=.8, stopV=-.1, stepV=.4)), [.8, .4, 0, -.1])
        for changes in [dict(stepV=0), dict(stepV=-1), dict(startV=float('nan')), dict(complianceI=2), dict(stepV=1e-8)]:
            with self.assertRaises(ValueError): driver.voltages(dict(SETTINGS, **changes))

    def test_complete_scan_and_off(self):
        events = []
        engine = driver.Engine(events.append)
        engine.connect('', True)
        engine.scan(SETTINGS, threading.Event(), 'test')
        self.assertEqual(len([e for e in events if e['type'] == 'point']), 10)
        self.assertTrue(events[-1]['outputOff'])
        self.assertIsNone(events[-1]['error'])
        self.assertFalse(engine.instrument.output)

    def test_cancel_preserves_points_and_closes_output(self):
        cancel = threading.Event()
        events = []
        def emit(event):
            events.append(event)
            if event['type'] == 'point': cancel.set()
        engine = driver.Engine(emit)
        engine.connect('', True)
        engine.scan(SETTINGS, cancel, 'test')
        self.assertEqual(events[-1]['count'], 1)
        self.assertTrue(events[-1]['cancelled'])
        self.assertTrue(events[-1]['outputOff'])

    def test_query_timeout_still_closes_output(self):
        events = []
        engine = driver.Engine(events.append)
        class TimeoutInstrument(driver.Simulator):
            def query(self, command):
                if command == 'print(smu.measure.read())': raise TimeoutError('VISA timeout')
                return super().query(command)
        engine.instrument = TimeoutInstrument()
        engine.scan(SETTINGS, threading.Event(), 'test')
        self.assertFalse(engine.instrument.output)
        self.assertTrue(events[-1]['outputOff'])
        self.assertIn('VISA timeout', events[-1]['error'])
        self.assertTrue(engine.fault)

    def test_output_off_failure_is_not_reported_as_success(self):
        events = []
        engine = driver.Engine(events.append)
        class StuckInstrument(driver.Simulator):
            def query(self, command):
                if command == 'print(smu.source.output)' and self.output: raise TimeoutError('lost link')
                return super().query(command)
            def write(self, command):
                if command == 'smu.source.output = smu.OFF' and self.output: raise TimeoutError('lost link')
                super().write(command)
        engine.instrument = StuckInstrument()
        engine.scan(SETTINGS, threading.Event(), 'test')
        self.assertFalse(events[-1]['outputOff'])
        self.assertIn('关闭输出失败', events[-1]['error'])

    def test_protocol_replies_and_shutdown(self):
        commands = [dict(id='1', action='connect', payload=dict(simulation=True)),
                    dict(id='2', action='shutdown')]
        result = subprocess.run([sys.executable, str(ROOT / 'driver' / 'driver.py')],
                                input=''.join(json.dumps(c) + '\n' for c in commands),
                                capture_output=True, text=True, encoding='utf-8', timeout=10,
                                env=__import__('os').environ | {'PYTHONIOENCODING': 'utf-8'})
        self.assertEqual(result.returncode, 0, result.stderr)
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(replies[0]['type'], 'ready')
        self.assertEqual([r['id'] for r in replies if r['type'] == 'response'], ['1', '2'])
        self.assertTrue(all(r['ok'] for r in replies if r['type'] == 'response'))


if __name__ == '__main__': unittest.main()
