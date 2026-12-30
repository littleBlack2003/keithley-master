# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""End-to-end profile selection, channel safety and acquisition without a VISA installation."""
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'driver'))
import driver
from fake_transport import TransportTestCase, fake_device


SETTINGS = dict(startV=-0.1, stopV=0.8, stepV=0.1, complianceI=0.001, delayMs=0, runId='test')
DUAL = ('2602B', 'B2902B')


class VisaFamilyTests(TransportTestCase):
    def setUp(self):
        super().setUp()
        self.events = []
        self.engine = driver.Engine(self.events.append)

    def test_all_supported_model_channels_and_measurement_modes(self):
        # Avoid tens of thousands of trace file opens for this matrix alone.
        self.enterContext(patch.object(driver.TracedInstrument, 'record', lambda *args, **kwargs: None))
        for model, channels in (driver.K2600 | driver.B2900).items():
            for channel in range(1, channels + 1):
                device = self.connect_fake(self.engine, model, channel, wiring_sign=-1)
                for pv, four in ((False, False), (False, True), (True, True), (True, False)):
                    with self.subTest(model=model, channel=channel, pv=pv, four=four):
                        self.events.clear()
                        device.photovoltaic = pv
                        settings = dict(SETTINGS, photovoltaic=pv, fourWire=four, polarity='reversed')
                        result = self.engine.scan(settings, threading.Event(), 'test')
                        self.assertIsNone(result['error'])
                        self.assertTrue(result['outputOff'])
                        self.assertFalse(device.output)
                        self.assertEqual(self.events[-1]['count'], 10)
                        self.assertAlmostEqual(self.events[0]['sourceVoltage'], 0.1)
                        self.assertAlmostEqual(self.events[-2]['sourceVoltage'], -0.8)
                        self.assertEqual(self.events[0]['voltageKind'], 'measured' if pv or four else 'source_setpoint')
                        if pv:
                            self.assertGreater(self.events[1]['current'], 0)
                            self.assertTrue(all(isinstance(p['compliance'], bool) for p in self.events[:-1]))
                        elif four:
                            self.assertTrue(self.events[0]['compliance'])
                            self.assertNotEqual(self.events[0]['voltage'], self.events[0]['sourceVoltage'])
        self.engine.disconnect()
        self.assertEqual(self.manager.open_resource.call_count, sum((driver.K2600 | driver.B2900).values()))

    def test_invalid_selection_never_opens_visa_or_replaces_session(self):
        device = self.connect_fake(self.engine, '2602B', channel=2)
        current = self.engine.instrument
        commands = device.commands.copy()
        self.visa.ResourceManager.reset_mock()
        for model, channel in [('X2902B', 1), ('2601B', 2), ('B2901A', 2), ('2450', 2),
                               ('2602B', '2'), ('2602B', True), ('2602B', 2.0), ('B2902B', 0), ('B2902B', 3)]:
            with self.subTest(model=model, channel=channel), self.assertRaises(ValueError):
                self.engine.connect('GPIB0::5::INSTR', model, channel=channel)
        with self.assertRaises(ValueError): self.engine.connect('COM7', '2602B', transport='rs232')
        with self.assertRaises(ValueError): self.engine.connect(' ', 'B2902B')
        self.visa.ResourceManager.assert_not_called()
        self.assertEqual(device.commands, commands)
        self.assertIs(self.engine.instrument, current)
        self.assertEqual(self.engine.channel, 2)

    def test_scan_cannot_override_bound_model_or_channel(self):
        device = self.connect_fake(self.engine, '2602B', channel=2)
        with patch.object(device, 'write', wraps=device.write) as writes:
            for change in ({'channel': 1}, {'channel': 2.0}, {'model': '2601B'}, {'photovoltaic': 'false'}):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    self.engine.validate_scan(SETTINGS | change)
            self.engine.validate_scan(dict(SETTINGS, model='2602B', channel=2))
            writes.assert_not_called()

    def test_identity_does_not_accept_incomplete_or_simulated_responses(self):
        self.assertFalse(driver.matches_identity('Keithley Instruments,Model 2602B', '2602B'))
        for model in driver.CHANNELS:
            self.assertFalse(driver.matches_identity(f'SIMULATION,MODEL {model},DEMO,1.0', model))
        self.assertTrue(driver.matches_identity('Agilent Technologies,B2912A,TEST,1.0', 'B2912A'))
        self.assertTrue(driver.matches_identity('Keithley Instruments, Model 2602B, TEST, 3.0', '2602B'))

    def test_visa_discovery_is_passive_and_not_a_model_match(self):
        candidates = ('GPIB0::6::INSTR', 'TCPIP0::example.invalid::inst0::INSTR', 'USB0::1234::5678::test::INSTR')
        self.manager.list_resources.return_value = candidates + ('ASRL3::INSTR', 'TCPIP::example.invalid::5025::SOCKET')
        for model in DUAL:
            self.assertEqual(driver.Engine.discover(model)['addresses'], list(candidates))
        self.manager.open_resource.assert_not_called()
        self.assertEqual(self.manager.close.call_count, 2)

    def test_foreign_vendor_or_similar_model_gets_only_idn(self):
        for model, identity in [('2602B', 'OTHER,MODEL 2602B'), ('2602B', 'KEITHLEY INSTRUMENTS INC.,MODEL 2602A'),
                                ('B2902B', 'Keysight Technologies,B2902BL'), ('B2902B', 'Not Keysight Technologies,B2902B'),
                                ('B2902B', 'SIMULATION,MODEL B2902B'), ('2602B', 'unknown')]:
            with self.subTest(identity=identity):
                device = Mock()
                self.manager.open_resource.return_value = device
                device.query.return_value = identity + ',TEST,1.0'
                with self.assertRaisesRegex(RuntimeError, '所选型号'):
                    self.engine.connect('GPIB0::5::INSTR', model, channel=2)
                device.query.assert_called_once_with('*IDN?')
                device.write.assert_not_called()
                device.close.assert_called_once()
                self.assertIsNone(self.engine.instrument)
                self.assertIsNone(self.engine.rm)

    def test_grouped_keysight_gets_no_writes_even_at_connect(self):
        device = Mock()
        device.query.side_effect = {'*IDN?': 'Keysight Technologies,B2902B,TEST,1.0',
                                    ':SYST:LANG?': '"DEF"', ':SYST:GRO:DEF?': '(@1,2)'}.__getitem__
        self.manager.open_resource.return_value = device
        with self.assertRaisesRegex(RuntimeError, '分组'):
            self.engine.connect('GPIB0::1::INSTR', 'B2902B', channel=2)
        device.write.assert_not_called()
        device.close.assert_called_once()
        self.manager.close.assert_called_once()

    def test_sudden_query_failure_does_not_preempt_emergency_off(self):
        device = self.connect_fake(self.engine, 'B2902B', channel=2)
        query = device.query
        def lost(c):
            if device.output: raise TimeoutError('lost read')
            return query(c)
        with patch.object(device, 'query', side_effect=lost):
            result = self.engine.scan(SETTINGS, threading.Event(), 'test')
        self.assertIn('lost read', result['error'])
        self.assertTrue(result['outputOff'])
        self.assertFalse(device.output)

    def test_real_transport_path_identification_and_channel_switch(self):
        for model, vendor in [('2602B', 'Keithley Instruments Inc., Model '), ('B2902B', 'Keysight Technologies,'),
                              ('B2912A', 'Agilent Technologies,')]:
            with self.subTest(model=model):
                profile = driver.profile_for(model, 2)
                instrument = fake_device(model, 2)
                instrument.idn = vendor + model + ',TEST,1.0'
                device = Mock(wraps=instrument)
                self.manager.open_resource.return_value = device
                info = self.engine.connect('GPIB0::5::INSTR', model, channel=2)
                self.assertEqual(info['model'], model)
                self.assertEqual(device.read_termination, '\n')
                self.assertEqual(device.write_termination, '\n')
                self.assertEqual(device.timeout, 15000)
                result = self.engine.scan(dict(SETTINGS, fourWire=True), threading.Event(), 'test')
                self.assertIsNone(result['error'])
                self.assertTrue(result['outputOff'])
                device.write.assert_any_call(profile.on_command)
                self.connect_fake(self.engine, model, channel=1)
                self.assertEqual(device.query.call_args.args[0], profile.output_query)
                device.close.assert_called_once()
                self.assertNotEqual(profile.output_query, self.engine.profile.output_query)
                self.engine.disconnect()

    def test_cancellation_and_failed_sampling_verify_the_selected_channel_off(self):
        for model in DUAL:
            for cancel_after_point in (True, False):
                with self.subTest(model=model, cancel=cancel_after_point):
                    cancel = threading.Event()
                    def emit(event):
                        if event['type'] == 'point': cancel.set()
                        self.events.append(event)
                    self.engine.emit = emit
                    device = self.connect_fake(self.engine, model, channel=2)
                    if cancel_after_point:
                        self.engine.scan(SETTINGS, cancel, 'test')
                        self.assertTrue(self.events[-1]['cancelled'])
                        self.assertEqual(self.events[-1]['count'], 1)
                    else:
                        query = device.query
                        def timeout(command):
                            if command == self.engine.profile.read_query: raise TimeoutError('lost read')
                            return query(command)
                        with patch.object(device, 'query', side_effect=timeout):
                            self.engine.scan(SETTINGS, cancel, 'test')
                        self.assertEqual(self.events[-1]['count'], 0)
                        self.assertIn('lost read', self.events[-1]['error'])
                    self.assertTrue(self.events[-1]['outputOff'])
                    self.assertFalse(device.output)

    def test_invalid_power_or_first_voltage_error_prevents_output(self):
        for model in DUAL:
            with self.subTest(model=model):
                device = self.connect_fake(self.engine, model, channel=2)
                with patch.object(device, 'write', wraps=device.write) as write:
                    with self.assertRaises(ValueError):
                        self.engine.validate_scan(dict(SETTINGS, stopV=200, complianceI=1))
                    write.assert_not_called()
                    def first_setpoint(context):
                        if context == '设置输出电压': raise RuntimeError('setpoint rejected')
                    with patch.object(self.engine, 'check_errors', side_effect=first_setpoint):
                        self.engine.scan(SETTINGS, threading.Event(), 'test')
                    self.assertIn('setpoint rejected', self.events[-1]['error'])
                    self.assertTrue(self.events[-1]['outputOff'])
                    self.assertNotIn((self.engine.profile.on_command,), [c.args for c in write.call_args_list])


if __name__ == '__main__': unittest.main()
