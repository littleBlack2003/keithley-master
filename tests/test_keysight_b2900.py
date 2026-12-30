# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

import math
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'driver'))
from keysight_b2900 import MODELS, ScpiB2900
from fake_instruments import FakeB2900


SETTINGS = dict(startV=-0.5, stopV=0.5, complianceI=1e-4, fourWire=False)


def configure(profile, **updates):
    instrument = FakeB2900(profile)
    profile.preflight(instrument)
    for command in profile.off_commands:
        instrument.write(command)
    for command in profile.configuration(dict(SETTINGS, **updates)):
        instrument.write(command)
        profile.check_errors(instrument, command)
    return instrument


class B2900Tests(unittest.TestCase):
    def test_documented_models_and_channel_selection(self):
        expected = {f'B29{series}{channel}{suffix}': channel for suffix in 'ABC'
                    for series in '01' for channel in (1, 2)}
        expected.update(dict.fromkeys(('B2901BL', 'B2910BL', 'B2901CL', 'B2910CL'), 1))
        self.assertEqual(MODELS, expected)
        for model, count in MODELS.items():
            for bad in (0, -1, True, 1.0, '1', count + 1):
                with self.subTest(model=model, bad=bad), self.assertRaises(ValueError):
                    ScpiB2900(model, bad)
        for bad in ('B2902BL', 'B2912CL', 'B2961A', 'B2900', 'B2901A;*RST'):
            with self.assertRaises(ValueError):
                ScpiB2900(bad, 1)

    def test_boundary_envelope_both_polarities_and_no_validation_side_effects(self):
        for model in MODELS:
            with self.subTest(model=model):
                profile = ScpiB2900(model, 1)
                low = model in ('B2901BL', 'B2901CL')
                vmax, imin = (20, 1e-8) if low else (200, 1e-9)
                for sign in (-1, 1):
                    profile.validate(dict(SETTINGS, startV=20 * sign, complianceI=1))
                    profile.validate(dict(SETTINGS, startV=vmax * sign, complianceI=0.1))
                    profile.validate(dict(SETTINGS, stopV=vmax * sign, complianceI=imin))
                    for v, i in ((20.01, 0.101), (vmax + 0.01, imin), (0.5, 0.99 * imin),
                                 (1, 1.001), (2, 0), (2, -1), (math.inf, 1), (3, math.nan)):
                        with self.assertRaises(ValueError):
                            profile.validate(dict(SETTINGS, stopV=sign * v, complianceI=i))
                with self.assertRaises(ValueError):
                    profile.configuration(dict(SETTINGS, startV=math.nan))
                instrument = configure(profile)
                profile.validate(dict(SETTINGS, startV=-20, complianceI=1))
                profile.verify_sense(instrument, False)
                for v in (0.6, math.nan, -math.inf):
                    with self.assertRaises(ValueError):
                        profile.voltage_command(v)

    def test_single_channel_commands_and_off_confirmation(self):
        for model, count in MODELS.items():
            for c in range(1, count + 1):
                with self.subTest(model=model, c=c):
                    profile = ScpiB2900(model, c)
                    instrument = configure(profile, fourWire=True)
                    self.assertEqual(instrument.query('*IDN?'), f'Keysight Technologies,{model},TEST0001,1.0')
                    profile.verify_sense(instrument, True)
                    self.assertFalse(instrument.output)
                    self.assertTrue(instrument.four_wire)
                    self.assertEqual(instrument.limit, 1e-4)
                    for expected in (f':SOUR{c}:FUNC:MODE VOLT', f':SOUR{c}:FUNC:SHAP DC',
                                     f':SOUR{c}:VOLT:MODE FIX', f':SOUR{c}:VOLT:RANG:AUTO OFF',
                                     f':SOUR{c}:VOLT:RANG 2', f':SENS{c}:REM ON',
                                     f':SENS{c}:FUNC:ON "VOLT","CURR"', f':SENS{c}:CURR:PROT 0.0001',
                                     f':SENS{c}:CURR:PROT?', f':OUTP{c}:OFF:MODE NORM',
                                     f':OUTP{c}:ON:AUTO OFF', f':OUTP{c}:OFF:AUTO OFF'):
                        self.assertIn(expected, instrument.commands)
                    instrument.write(profile.voltage_command(-0.1))
                    instrument.write(profile.on_command)
                    self.assertEqual(instrument.query(profile.output_query), '1')
                    v, i, limited, status = profile.sample(instrument, -0.1, True)
                    self.assertNotEqual(v, -0.1)
                    self.assertEqual((i, limited, status), (-1e-4, True, 2))
                    self.assertEqual(profile.off_commands, (f':ABOR (@{c})', f':OUTP{c} OFF'))
                    for command in profile.off_commands:
                        instrument.write(command)
                    self.assertEqual(instrument.query(profile.output_query), '0')
                    self.assertFalse(instrument.output)
                    with self.assertRaises(RuntimeError):
                        profile.sample(instrument, 0.0)
                    for cmd in instrument.commands:
                        if cmd in ('*IDN?', ':FORM:DATA ASC', ':FORM:ELEM:SENS VOLT,CURR,STAT',
                                   ':FORM:ELEM:SENS?', f':MEAS? (@{c})', f':ABOR (@{c})'):
                            continue
                        if cmd.startswith(':SYST:'):
                            self.assertTrue(cmd.endswith('?'))
                        else:
                            self.assertRegex(cmd, rf'^:(?:OUTP|SENS|SOUR){c}[: ?]')
                            self.assertNotIn(';', cmd)
                    instrument.close()

    def test_language_and_grouping_are_checked_not_changed(self):
        profile = ScpiB2900('B2912B', 2)
        for replies in (['"2400"'], [''], ['DEF', '(@1,2)'], ['DEF', '(@1:2)'], ['DEF', '1']):
            instrument = Mock()
            instrument.query.side_effect = replies
            with self.assertRaises(RuntimeError):
                profile.preflight(instrument)
            instrument.write.assert_not_called()
        single = ScpiB2900('B2910BL', 1)
        instrument = FakeB2900(single)
        single.preflight(instrument)
        self.assertEqual(instrument.commands, [':SYST:LANG?'])

    def test_verify_before_on_mismatch_and_unsafe_inherited_state(self):
        profile = ScpiB2900('B2902A', 2)
        with self.assertRaises(RuntimeError):
            profile.verify_sense(FakeB2900(profile), False)
        instrument = configure(profile)
        original = instrument.query
        for command, bad in ((':SENS2:REM?', '1'), (':SENS2:CURR:PROT?', '0.001'),
                             (':SENS2:CURR:PROT?', '0.00009'), (':SENS2:CURR:PROT?', 'NaN'),
                             (':SOUR2:VOLT:MODE?', 'SWE'), (':SOUR2:VOLT:MODE?', 'LIST'),
                             (':SOUR2:FUNC:SHAP?', 'PULS'), (':SOUR2:FUNC:MODE?', 'CURR'),
                             (':OUTP2?', '1'), (':OUTP2:OFF:MODE?', 'ZERO'),
                             (':OUTP2:ON:AUTO?', '1'), (':OUTP2:OFF:AUTO?', '1'),
                             (':SOUR2:VOLT:RANG?', '20'), (':FORM:ELEM:SENS?', 'CURR,STAT,SOUR')):
            with self.subTest(command=command, bad=bad), patch.object(
                    instrument, 'query', lambda q: bad if q == command else original(q)):
                with self.assertRaises((RuntimeError, ValueError)):
                    profile.verify_sense(instrument, False)
        self.assertNotIn(profile.on_command, instrument.commands)

    def test_interlock_and_source_ranges(self):
        for model, peak, vrange, threshold in (('B2911B', 0.2, '0.2', 42), ('B2901A', 2.01, '20', 42),
                                              ('B2910BL', 42, '200', 42), ('B2902B', 100, '200', 42),
                                              ('B2901CL', 5, '20', 4), ('B2912C', 200, '200', 42)):
            with self.subTest(model=model):
                profile = ScpiB2900(model, 1)
                instrument = configure(profile, startV=-peak, stopV=0)
                original = instrument.query
                self.assertIn(':SOUR1:VOLT:RANG ' + vrange, instrument.commands)
                instrument.query = lambda q: ('1' if q == ':SYST:INT:TRIP?' else
                                              str(threshold) if q == ':SYST:INT:VOLT?' else original(q))
                if peak > threshold:
                    with self.assertRaisesRegex(RuntimeError, '联锁'):
                        profile.verify_sense(instrument, False)
                else:
                    profile.verify_sense(instrument, False)
                self.assertFalse(instrument.output)

    def test_pv_two_wire_reversed_raw_signs_and_point_compliance(self):
        profile = ScpiB2900('B2912C', 2)
        instrument = configure(profile, startV=-1, stopV=0, complianceI=50e-6, photovoltaic=True)
        self.assertIn(':OUTP2:OFF:MODE HIZ', instrument.commands)
        instrument.write(':OUTP2:OFF:MODE NORM')
        with self.assertRaisesRegex(RuntimeError, 'HIZ'):
            profile.verify_sense(instrument, False)
        instrument.write(':OUTP2:OFF:MODE HIZ')
        instrument.photovoltaic = True
        instrument.wiring_sign = -1
        profile.verify_sense(instrument, False)
        instrument.write(profile.on_command)
        for setting in (0, -1, -0.1):
            instrument.write(profile.voltage_command(setting))
            v, i, limited, status = profile.sample(instrument, setting, True)
            if setting == -1:
                self.assertTrue(-1 < v < 0)
                self.assertEqual((i, limited, status), (-50e-6, True, 2))
            else:
                self.assertEqual((v, limited, status), (setting, False, 0))
                self.assertGreater(i, 0)

    def test_one_spot_status_is_not_a_separate_trip_query(self):
        profile = ScpiB2900('B2902B', 2)
        for bits in (0, 2, 4, 6):
            # Composite limit test bits are not the compliance indicator.
            status = 65536 + bits
            for readback in (True, False):
                instrument = Mock()
                instrument.query.return_value = f' +1.25E-01,-4.56E-06,{status:+.6E}\r\n'
                self.assertEqual(profile.sample(instrument, 0.2, readback),
                                 (0.125 if readback else 0.2, -4.56e-6, bool(bits), status))
                instrument.query.assert_called_once_with(':MEAS? (@2)')

    def test_reject_overload_fault_flags_and_corrupt_readings(self):
        profile = ScpiB2900('B2901BL', 1)
        bad_data = ['1,2', '0,0,0,0', ',0,0', 'NaN,1,0', '1,Inf,0', '+9.910000E+37,0,0',
                    '0,-9.900000E+37,0', '1_2,0,0', '-1,+1,9.91E37', '1,2,inf', '1,2,nan']
        bad_data += [f'0,0,{word}' for word in (1, 8, 16, 32, 8192, 8194, -1, 0.1, 2**24)]
        for raw in bad_data:
            instrument = Mock()
            instrument.query.return_value = raw
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                profile.sample(instrument, 0)

    def test_error_queue_preserves_context_and_is_bounded(self):
        instrument = Mock()
        instrument.query.side_effect = ['-222,"Range, invalid"', '-100,"Bad header"', '+0,"No error"']
        with self.assertRaisesRegex(RuntimeError, '配置.*Range, invalid.*Bad header'):
            ScpiB2900.check_errors(instrument, '配置')
        self.assertEqual(instrument.query.call_count, 3)
        for bad in ('0', '0,', 'OK', 'NaN,"error"', '-400,"query error"'):
            instrument = Mock()
            instrument.query.return_value = bad
            with self.assertRaises(RuntimeError):
                ScpiB2900.check_errors(instrument, '读数')
            self.assertLessEqual(instrument.query.call_count, 10)
            instrument.query.assert_called_with(':SYST:ERR?')


if __name__ == '__main__':
    unittest.main()
