# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Hardware-free profile contract and scripted TSP replies."""
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'driver'))
from keithley2600 import MODELS, Tsp2600
from fake_instruments import Fake2600


SETTINGS = dict(startV=-0.2, stopV=0.8, complianceI=0.001)


def off(profile, device):
    for command in profile.off_commands:
        device.write(command)
    return float(device.query(profile.output_query)) == 0


def configure(profile, device, **changes):
    for command in profile.configuration(dict(SETTINGS, **changes)):
        device.write(command)
        profile.check_errors(device, command)


class Tsp2600Tests(unittest.TestCase):
    def test_model_and_channel_allowlist(self):
        singles = '2601 2601A 2601B 2611 2611A 2611B 2635 2635A 2635B'.split()
        doubles = '2602 2602A 2602B 2604B 2612 2612A 2612B 2614B 2634B 2636 2636A 2636B'.split()
        self.assertEqual(MODELS, {**dict.fromkeys(singles, 1), **dict.fromkeys(doubles, 2)})
        for model in singles:
            with self.assertRaises(ValueError): Tsp2600(model, 2)
        for model in ('2600B', '2601B-PULSE', '2606B', '2651A', '2614A', '2634', '2636b'):
            with self.assertRaises(ValueError): Tsp2600(model, 1)
        for channel in (True, 1.0, '1', None, -1, 0, 3):
            with self.assertRaises(ValueError): Tsp2600('2636B', channel)

    def test_dc_ranges_sink_power_and_minimum_compliance(self):
        for model in MODELS:
            p = Tsp2600(model, 1)
            low = 1e-10 if model.startswith('263') else 1e-8
            limits = ((6, 1), (40, 0.5)) if model.startswith('260') else ((20, 0.8), (200, 0.1))
            for peak, maximum in limits:
                with self.subTest(model=model, peak=peak):
                    for current in (low, maximum):
                        p.validate(dict(startV=-peak, stopV=0, complianceI=current))
                        commands = p.configuration(dict(startV=0, stopV=peak, complianceI=current))
                        self.assertIn(f'smua.source.rangev = {peak}', commands)
                    for current in (0, -low, math.nextafter(low, 0), math.nextafter(maximum, math.inf)):
                        with self.assertRaises(ValueError):
                            p.validate(dict(startV=-peak, stopV=0, complianceI=current))
                    with self.assertRaises(ValueError):
                        p.configuration(dict(startV=0, stopV=peak + 0.01, complianceI=maximum))
        for key in SETTINGS:
            for value in (math.nan, math.inf, -math.inf):
                with self.assertRaises(ValueError): p.validate(dict(SETTINGS, **{key: value}))
        with self.assertRaises(ValueError): p.configuration(dict(SETTINGS, fourWire='false'))

    def test_all_models_selected_channel_only(self):
        for model, count in MODELS.items():
            for channel in range(1, count + 1):
                with self.subTest(model=model, channel=channel):
                    p = Tsp2600(model, channel)
                    s, other = ('smua', 'smub') if channel == 1 else ('smub', 'smua')
                    d = Fake2600(p)
                    self.assertEqual(d.query('*IDN?').split(',')[1], 'MODEL ' + model)
                    d.output = True
                    self.assertTrue(off(p, d))
                    self.assertIn(f'{s}.source.offmode = {s}.OUTPUT_HIGH_Z', p.off_commands)
                    self.assertIn(f'{s}.source.output = {s}.OUTPUT_OFF', p.off_commands)
                    modern = model.endswith(('A', 'B'))
                    self.assertEqual(f'{s}.source.output = {s}.OUTPUT_HIGH_Z' in p.off_commands, modern)
                    self.assertEqual(f'{s}.abort()' in p.off_commands, modern)
                    configure(p, d, fourWire=True)
                    self.assertEqual(f'{s}.measure.delayfactor = 1' in d.commands,
                                     modern or model in ('2635', '2636'))
                    self.assertEqual(f'{s}.source.highc = {s}.DISABLE' in d.commands, modern)
                    p.verify_sense(d, True)
                    for text in ('source.func = ' + s + '.OUTPUT_DCVOLTS', 'source.limiti = 0.001',
                                 'measure.autorangei = ' + s + '.AUTORANGE_ON', 'measure.nplc = 1',
                                 'sense = ' + s + '.SENSE_REMOTE'):
                        self.assertIn(s + '.' + text, d.commands)
                    self.assertFalse(d.output)
                    self.assertIn(f'print({s}.source.limiti)', d.commands)
                    d.write(p.voltage_command(-0.2))
                    d.write(p.on_command)
                    self.assertTrue(d.output)
                    self.assertNotEqual(float(d.query(p.output_query)), 0)
                    v, i, limited, status = p.sample(d, -0.2, True)
                    self.assertAlmostEqual(v, 0.60)
                    self.assertEqual((i, limited, status), (-0.001, True, None))
                    self.assertTrue(off(p, d))
                    self.assertFalse(d.output)
                    self.assertFalse(any(other in c or 'reset(' in c or 'trigger.' in c or '*RST' in c
                                         or 'clear(' in c or '*LANG?' in c for c in d.commands))
                    with self.assertRaises(RuntimeError): p.sample(d, 0, True)
                    d.close()

    def test_off_requires_both_state_and_relay_mode(self):
        p = Tsp2600('2636B', 2)
        d = Fake2600(p)
        d.output = True
        d.write('smub.source.output = smub.OUTPUT_HIGH_Z')
        self.assertFalse(d.output)
        self.assertNotEqual(float(d.query(p.output_query)), 0)  # offmode still NORMAL
        self.assertTrue(off(p, d))
        self.assertIn('smub.source.output == smub.OUTPUT_OFF', p.output_query)
        self.assertIn('smub.source.offmode == smub.OUTPUT_HIGH_Z', p.output_query)

    def test_reversed_pv_and_local_sense(self):
        p = Tsp2600('2636A', 2)
        d = Fake2600(p)
        d.photovoltaic, d.wiring_sign = True, -1
        configure(p, d, photovoltaic=True)
        p.verify_sense(d, False)
        self.assertIn('smub.sense = smub.SENSE_LOCAL', d.commands)
        d.write(p.voltage_command(-0.3))
        d.write(p.on_command)
        v, i, limited, _ = p.sample(d, -0.3, True)
        self.assertAlmostEqual(v, -0.3)
        self.assertGreater(i, 0)
        self.assertIs(limited, False)
        self.assertTrue(off(p, d))
        with self.assertRaises(ValueError): d.write('smua.source.output = smua.OUTPUT_ON')

    def test_pre_on_fail_closed_and_no_absolute_limit_tolerance(self):
        p = Tsp2600('2635B', 1)
        d = Fake2600(p)
        with self.assertRaises(RuntimeError): p.verify_sense(d, False)
        configure(p, d, complianceI=1e-10)
        p.verify_sense(d, False)
        with self.assertRaises(RuntimeError): p.verify_sense(d, True)
        for query, bad in ((p.output_query, '1'), ('print(smua.source.func)', '0'),
                           ('print(smua.source.rangev)', '200'), ('print(smua.source.autorangev)', '1'),
                           ('print(format.asciiprecision)', '3'), ('print(smua.source.limiti)', '0'),
                           ('print(smua.source.limiti)', '1.00000e-6'), ('print(smua.source.limiti)', 'NaN')):
            stub = Mock()
            stub.query.side_effect = lambda cmd: bad if cmd == query else d.query(cmd)
            with self.subTest(query=query, bad=bad), self.assertRaises((RuntimeError, ValueError)):
                p.verify_sense(stub, False)
        self.assertNotIn(p.on_command, d.commands)
        with self.assertRaises(ValueError): p.voltage_command(2.01)
        with self.assertRaises(ValueError): p.voltage_command(math.nan)

    def test_real_tsp_field_order_and_compliance_tokens(self):
        p, d = Tsp2600('2602B', 2), Mock()
        for flag, expected in [('true', True), ('false', False), ('1.00000e+00', True), ('0', False)]:
            d.query.side_effect = ['-3.21000e-04\t+5.12000e-01\r\n', flag]
            self.assertEqual(p.sample(d, 0.7, True), (0.512, -0.000321, expected, None))
        self.assertEqual([call.args[0] for call in d.query.call_args_list[:2]],
                         ['print(smub.measure.iv())', 'print(smub.source.compliance)'])
        d.query.side_effect = ['-1.23400e-06\n']
        self.assertEqual(p.sample(d, 0.7), (0.7, -1.234e-6, None, None))
        d.query.assert_called_with('print(smub.measure.i())')

    def test_reject_bad_readings_status_and_overrange(self):
        p, d = Tsp2600('2612', 1), Mock()
        for bad in ('9.91000e+37', '-9.91e37', 'NaN', 'inf', '1e999', '1_0', 'nil', ''):
            for raw, readback in ((bad, False), (bad + '\t0', True), ('0\t' + bad, True)):
                d.query.side_effect = [raw]
                with self.assertRaises(ValueError): p.sample(d, 0, readback)
        for raw in ('0', '0\t1\t2', '0,1'):
            d.query.side_effect = [raw]
            with self.assertRaises(ValueError): p.sample(d, 0, True)
        for bad in ('nil', '2', 'nan', '-1', '0.001', ''):
            d.query.side_effect = ['0\t1', bad]
            with self.assertRaises(ValueError): p.sample(d, 0, True)

    def test_error_queue_is_bounded_and_not_cleared(self):
        p, d = Tsp2600('2601A', 1), Mock()
        for bad in ('', '-1', '0.1', 'nan', '9.91e37', 'oops'):
            d.query.return_value = bad
            with self.assertRaises(RuntimeError): p.check_errors(d, '配置')
        d.reset_mock()
        d.query.side_effect = ['1.10000e+01'] + ['802\tOUTPUT blocked by interlock\t20\t1'] * 10
        with self.assertRaisesRegex(RuntimeError, '配置.*interlock'): p.check_errors(d, '配置')
        self.assertEqual([call.args[0] for call in d.query.call_args_list],
                         ['print(errorqueue.count)'] + ['print(errorqueue.next())'] * 10)
        d.write.assert_not_called()


if __name__ == '__main__':
    unittest.main()
