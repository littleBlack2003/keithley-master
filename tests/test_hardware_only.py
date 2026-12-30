# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Protocol and direct API safety checks. Neither transport can reach a device."""
import io
import json
import os
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

from fake_transport import ADDRESS, TransportTestCase, driver


VISA = dict(address=ADDRESS, model='2450', channel=1, transport='visa', serial=None)
SERIAL = dict(address='COM7', model='2400', channel=1, transport='rs232', serial={'port': 'COM7'})
SWEEP = dict(startV=0, stopV=.1, stepV=.1, complianceI=.001, delayMs=0, runId='test')
LEGACY = [dict(simulation=value) for value in (True, 1, 0, None, 'false', 'true', '', [], {})]
LEGACY += [dict(simulatedDevicePolarity=value) for value in ('normal', 'reversed', False, '')]
LEGACY += [dict(mode='simulation'), dict(mode='  SimULation  '), dict(transport='simulator'),
           dict(settings={'simulation': True}), dict(simulation=False, mode='simulation'),
           dict(address=' SIMULATION '), dict(address='sim::2450'), dict(address='simulated'),
           dict(address='TCPIP0::simulation::inst0::INSTR')]


class HardwareOnlyTests(TransportTestCase):
    def test_json_lines_reject_simulation_before_open_or_accept(self):
        commands = []
        for action, payload in [('connect', VISA), ('connect', SERIAL), ('validate', SWEEP), ('start', SWEEP)]:
            for fields in LEGACY:
                commands.append(dict(action=action, payload=payload | fields))
            commands.append(dict(action=action, simulation=True, payload=payload))
        commands.extend([dict(action='discover', payload={'simulation': True}),
                         dict(action='list_ports', payload={'mode': 'simulation'})])
        commands.append(dict(action='shutdown'))
        lines = ''.join(json.dumps(dict(command, id=n)) + '\n' for n, command in enumerate(commands))
        output = io.StringIO()
        with (patch.object(sys, 'stdin', io.StringIO(lines)), patch.object(sys, 'stdout', output),
              patch.object(driver, 'list_ports') as ports):
            driver.main()
        self.visa.ResourceManager.assert_not_called()
        self.manager.open_resource.assert_not_called()
        self.serial.assert_not_called()
        ports.assert_not_called()
        self.assertEqual(list(Path(os.environ['KEITHLEY_MASTER_LOG_DIR']).iterdir()), [])
        ready, *replies = map(json.loads, output.getvalue().splitlines())
        self.assertIs(ready['hardwareOnly'], True)
        self.assertEqual(len(replies), len(commands))
        for n, reply in enumerate(replies[:-1]):
            with self.subTest(command=commands[n]):
                self.assertEqual(reply['type'], 'response')
                self.assertEqual(reply['id'], n)
                self.assertFalse(reply['ok'])
                self.assertIsNone(reply['payload'])
                self.assertIn('模拟', reply['error'])
        self.assertTrue(replies[-1]['ok'])

    def test_legacy_calls_do_not_disturb_connected_channel(self):
        events = []
        engine = driver.Engine(events.append)
        device = self.connect_fake(engine, 'B2902B', channel=2)
        commands = device.commands.copy()
        self.visa.ResourceManager.reset_mock()
        with self.assertRaisesRegex(ValueError, '型号'):
            engine.connect(ADDRESS, True)
        with self.assertRaisesRegex(ValueError, '型号'):
            engine.connect('COM7', True, '2400')
        with self.assertRaises(TypeError):
            engine.connect(ADDRESS, simulation=True)
        for address in ('SIMULATION', 'simulator', 'SIM::INSTR', ' simulation://2450 '):
            with self.subTest(address=address), self.assertRaises(ValueError):
                engine.connect(address)
        with self.assertRaises(ValueError):
            engine.connect('COM7', '2400', {'simulation': True})
        for fields in LEGACY:
            with self.subTest(fields=fields):
                settings = SWEEP | fields
                with self.assertRaises(ValueError): driver.voltages(settings)
                with self.assertRaises(ValueError): engine.validate_scan(settings)
                with self.assertRaises(ValueError): engine.scan(settings, threading.Event(), 'test')
        self.visa.ResourceManager.assert_not_called()
        self.manager.open_resource.assert_not_called()
        self.serial.assert_not_called()
        self.assertEqual(device.commands, commands)
        self.assertFalse(device.closed)
        self.assertFalse(engine.fault)
        self.assertEqual(events, [])
        self.assertEqual(engine.validate_scan(dict(SWEEP, simulation=False, mode='hardware',
                                                   simulatedDevicePolarity=None)), [0, .1])
        engine.disconnect()

    def test_no_simulator_factories_or_state(self):
        self.assertFalse(hasattr(driver.Engine(None), 'simulation'))
        self.assertFalse(hasattr(driver, 'Simulator'))
        self.assertEqual(len(driver.CHANNELS), 39)
        for model in driver.CHANNELS:
            with self.subTest(model=model):
                self.assertFalse(hasattr(driver.profile_for(model, 1), 'simulator'))


if __name__ == '__main__': unittest.main()
