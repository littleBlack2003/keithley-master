# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Use the real engine and JSON-lines worker with isolated, test-only transports."""
from contextlib import contextmanager
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'driver'))
import driver
from fake_instruments import Fake2400, Fake2450, Fake2600, FakeB2900

ADDRESS = 'GPIB0::5::INSTR'
TIMEOUT_ADDRESS = 'GPIB0::6::INSTR'


@contextmanager
def fake_transports():
    visa = SimpleNamespace(ResourceManager=Mock())
    with (tempfile.TemporaryDirectory() as folder,
          patch.dict(os.environ, KEITHLEY_MASTER_LOG_DIR=folder),
          patch.dict(sys.modules, pyvisa=visa, serial=None),
          patch.object(driver, 'SerialTransport') as serial):
        yield visa, serial


def fake_device(model, channel):
    if model == '2400': return Fake2400()
    if model == '2450': return Fake2450()
    profile = driver.profile_for(model, channel)
    return Fake2600(profile) if model in driver.K2600 else FakeB2900(profile)


class TransportTestCase(unittest.TestCase):
    def setUp(self):
        self.visa, self.serial = self.enterContext(fake_transports())
        self.manager = self.visa.ResourceManager.return_value

    def connect_fake(self, engine, model='2450', channel=1, *, photovoltaic=False, wiring_sign=1, device=None):
        if device is None:
            device = fake_device(model, channel)
        device.photovoltaic, device.wiring_sign = photovoltaic, wiring_sign
        if model == '2400':
            self.serial.return_value = device
            info = engine.connect('COM7', model, transport='rs232', channel=channel)
        else:
            self.manager.open_resource.return_value = device
            info = engine.connect(ADDRESS, model, transport='visa', channel=channel)
        self.assertEqual(info['model'], model)
        self.assertEqual(info['channel'], channel)
        self.assertEqual(info['transport'], 'rs232' if model == '2400' else 'visa')
        self.assertNotIn('simulation', info)
        return device


if __name__ == '__main__':
    # The subprocess runs the production protocol, never an unpatched client library.
    with fake_transports() as (visa, serial):
        failing = Fake2450()
        failing.sample = Mock(side_effect=TimeoutError('VISA timeout'))
        devices = {ADDRESS: Fake2450(), TIMEOUT_ADDRESS: failing}
        visa.ResourceManager.return_value.open_resource.side_effect = devices.__getitem__
        serial.return_value = Fake2400()
        driver.main()
