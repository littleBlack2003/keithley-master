# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'driver'))
spec = importlib.util.spec_from_file_location('driver_2400_tests', ROOT / 'driver' / 'driver.py')
driver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(driver)
from instrument_profiles import Scpi2400
from fake_instruments import Fake2400
from serial_transport import SerialTransport, serial_settings

SETTINGS = dict(startV=-0.1, stopV=0.1, stepV=0.1, complianceI=0.001, delayMs=0, runId='2400')


class FakeWire:
    """An ASCII RS-232 device emulator, below the production serial transport."""
    def __init__(self, **kwargs):
        self.settings = kwargs
        self.device = Fake2400()
        self.responses = []
        self.writes = []
        self.opened = False
        self.ending = b'\r'
        self.partial = None
        self.timeout_read = False

    def open(self): self.opened = True
    def close(self): self.opened = False
    def reset_input_buffer(self): self.responses.clear()
    def write(self, data):
        self.writes.append(data)
        if not data.endswith(b'\r'): raise AssertionError('2400 executes commands on CR')
        command = data[:-1].decode('ascii')
        if command.endswith('?'):
            self.responses.append(self.device.query(command).encode('ascii') + self.ending)
        else: self.device.write(command)
        return len(data)
    def read_until(self, expected, size):
        if expected != self.ending: raise AssertionError('Wrong response terminator')
        if self.partial is not None: return self.partial
        value = self.responses.pop(0)
        if self.timeout_read and self.writes[-1] == b':READ?\r': return b''
        return value


class Serial2400Tests(unittest.TestCase):
    def setUp(self):
        self.temp_root = (ROOT / 'verification-2400' / 'unit-temp').resolve()
        self.temp_root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=self.temp_root)
        assert Path(self.temp.name).resolve().is_relative_to(self.temp_root)
        self.wire = FakeWire()
        self.events = []
        self.env = patch.dict(os.environ, {'KEITHLEY_MASTER_LOG_DIR': self.temp.name})
        self.module = patch.dict(sys.modules, pyvisa=None,
                                 serial=types.SimpleNamespace(Serial=lambda **kwargs: self.make_wire(kwargs)))
        self.env.start(); self.module.start()

    def tearDown(self):
        self.module.stop(); self.env.stop()
        assert Path(self.temp.name).resolve().is_relative_to(self.temp_root)
        self.temp.cleanup()

    def make_wire(self, kwargs):
        self.wire.settings = kwargs
        return self.wire

    def connect(self):
        engine = driver.Engine(self.events.append)
        result = engine.connect('com7', '2400', {'baudRate': 9600, 'terminator': 'CR'}, 'rs232')
        self.assertNotIn('simulation', result)
        self.assertEqual(result['serial']['port'], 'COM7')
        self.assertEqual(result['model'], '2400')
        self.assertTrue(self.wire.opened)
        self.assertFalse(self.wire.settings['xonxoff'])
        self.assertFalse(self.wire.settings['rtscts'])
        self.assertEqual(self.wire.settings['baudrate'], 9600)
        return engine

    def test_real_transport_path_scan_and_model_separation(self):
        engine = self.connect()
        result = engine.scan(SETTINGS, threading.Event(), '2400')
        points = [e for e in self.events if e['type'] == 'point']
        self.assertEqual(len(points), 3)
        self.assertEqual(points[0]['voltage'], -0.1)
        self.assertEqual(points[0]['current'], -0.001)
        self.assertTrue(result['outputOff'])
        self.assertIsNone(result['error'])
        self.assertFalse(self.wire.device.output)
        commands = [data.decode().strip() for data in self.wire.writes]
        self.assertIn(':FORM:ELEM VOLT,CURR', commands)
        self.assertIn(':SENS:CURR:PROT 0.001', commands)
        self.assertIn(':OUTP ON', commands)
        self.assertFalse(any('smu.' in c or 'eventlog' in c or '*LANG?' in c for c in commands))
        engine.disconnect()
        self.assertFalse(self.wire.opened)
        self.assertEqual(self.wire.writes[-1], b':SYST:LOC\r')

    def test_cancel_closes_output_and_preserves_partial_points(self):
        engine = self.connect()
        cancel = threading.Event()
        def emit(event):
            self.events.append(event)
            if event['type'] == 'point': cancel.set()
        engine.emit = emit
        engine.scan(SETTINGS, cancel, '2400')
        self.assertEqual(self.events[-1]['count'], 1)
        self.assertTrue(self.events[-1]['cancelled'])
        self.assertTrue(self.events[-1]['outputOff'])
        self.assertFalse(self.wire.device.output)
        engine.disconnect()

    def test_abort_failure_does_not_skip_output_off(self):
        engine = self.connect()
        original = self.wire.write
        failed = []
        def write(data):
            if data == b':ABOR\r' and self.wire.device.output and not failed:
                failed.append(True)
                raise IOError('abort write failed')
            return original(data)
        self.wire.write = write
        result = engine.scan(SETTINGS, threading.Event(), '2400')
        self.assertTrue(failed)
        self.assertTrue(result['outputOff'])
        self.assertFalse(self.wire.device.output)
        engine.disconnect()

    def test_read_timeout_still_turns_off_and_does_not_emit_fake_data(self):
        engine = self.connect()
        self.wire.timeout_read = True
        result = engine.scan(SETTINGS, threading.Event(), '2400')
        self.assertIn('RS-232 响应超时', result['error'])
        self.assertTrue(result['outputOff'])
        self.assertFalse(self.wire.device.output)
        self.assertFalse(any(e['type'] == 'point' for e in self.events))
        engine.disconnect()

    def test_configuration_error_blocks_source_output(self):
        engine = self.connect()
        original = self.wire.device.query
        answers = ['-222,"Data out of range"', '0,"No error"']
        self.wire.device.query = lambda command: answers.pop(0) if command == ':SYST:ERR?' and answers else original(command)
        result = engine.scan(SETTINGS, threading.Event(), '2400')
        self.assertIn('Data out of range', result['error'])
        self.assertNotIn(b':OUTP ON\r', self.wire.writes)
        self.assertFalse(self.wire.device.output)
        engine.disconnect()

    def test_identity_mismatch_releases_port_without_output_commands(self):
        self.wire.device.idn = 'OTHER,MODEL 2400,123,1.0'
        with self.assertRaisesRegex(RuntimeError, '所选型号'):
            driver.Engine(self.events.append).connect('COM7', '2400')
        self.assertFalse(self.wire.opened)
        self.assertEqual(self.wire.writes, [b'*IDN?\r'])

    def test_all_line_endings_and_xonxoff_are_applied(self):
        for name, ending in [('CR', b'\r'), ('LF', b'\n'), ('CRLF', b'\r\n'), ('LFCR', b'\n\r')]:
            with self.subTest(name=name):
                self.wire.ending = ending
                transport = SerialTransport('COM31', {'terminator': name, 'flowControl': 'xonxoff', 'dataBits': 7, 'parity': 'E'})
                self.assertIn('MODEL 2400', transport.query('*IDN?'))
                self.assertEqual(self.wire.writes[-1], b'*IDN?\r')
                self.assertEqual(self.wire.port, 'COM31')
                self.assertTrue(self.wire.settings['xonxoff'])
                self.assertEqual(self.wire.settings['parity'], 'E')
                transport.close()

    def test_incomplete_response_is_never_accepted_as_a_measurement(self):
        transport = SerialTransport('COM7')
        self.wire.partial = b'0.1,0.00'
        with self.assertRaisesRegex(TimeoutError, '结束符不匹配'):
            transport.query('*IDN?')
        transport.close()

    def test_response_column_order_and_overload_rejection(self):
        self.assertEqual(Scpi2400.reading('1.23e-1,-4.56e-6', 0.2), (0.123, -4.56e-6))
        for raw in ('nil', '1,2,3', '0.1'):
            with self.assertRaises(ValueError): Scpi2400.reading(raw, 0.1)
        engine = self.connect()
        original = self.wire.device.query
        self.wire.device.query = lambda command: '0.1,9.91e37' if command == ':READ?' else original(command)
        result = engine.scan(SETTINGS, threading.Event(), '2400')
        self.assertIn('无效读数', result['error'])
        self.assertTrue(result['outputOff'])
        engine.disconnect()

    def test_invalid_settings_never_open_serial_port(self):
        for changes in ({'baudRate': 115200}, {'dataBits': 9}, {'dataBits': 7, 'parity': 'N'}, {'stopBits': 2}, {'parity': 'X'}, {'terminator': ''}, {'flowControl': 'rtscts'}):
            with self.assertRaises(ValueError): serial_settings('COM7', changes)
        for port in ('COM0', 'socket://host:123', '自动搜索 USB 2450', ''):
            with self.assertRaises(ValueError): serial_settings(port)


if __name__ == '__main__': unittest.main()
