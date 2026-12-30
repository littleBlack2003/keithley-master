# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Test-only instruments. The load and its wiring are independent of scan settings."""
import math


def solar_cell(voltage, limit):
    """Illustrative illuminated diode, not a calibration or a device model."""
    photocurrent, thermal_voltage, shunt = 20e-6, 0.05, 1e7
    saturation = (photocurrent - 0.55 / shunt) / math.expm1(0.55 / thermal_voltage)
    def current(v):
        return saturation * math.expm1(min(80, v / thermal_voltage)) - photocurrent + v / shunt
    requested = current(voltage)
    limited = abs(requested) >= limit
    if limited:
        target = math.copysign(limit, requested)
        lo, hi = -201.0, 201.0
        for _ in range(100):
            mid = (lo + hi) / 2
            if current(mid) < target: lo = mid
            else: hi = mid
        voltage = (lo + hi) / 2
    return voltage, max(-limit, min(limit, requested)), limited


class FakeDevice:
    def __init__(self):
        self.output = self.four_wire = self.readback = self.photovoltaic = False
        self.wiring_sign = 1
        self.voltage, self.limit = 0.0, 0.1
        self.commands = []
        self.closed = False

    def sample(self):
        if not self.output:
            raise RuntimeError('输出尚未开启')
        if self.photovoltaic:
            v, i, limited = solar_cell(self.wiring_sign * self.voltage, self.limit)
            return self.wiring_sign * v, self.wiring_sign * i, limited
        requested = 0.02 * (self.voltage - 0.65)
        current = max(-self.limit, min(self.limit, requested))
        limited = abs(requested) >= self.limit
        return (0.65 + current / 0.02 if limited else self.voltage), current, limited

    def close(self):
        self.closed = True


class Fake2450(FakeDevice):
    idn = 'KEITHLEY INSTRUMENTS INC.,MODEL 2450,TEST0001,1.0'

    def write(self, command):
        self.commands.append(command)
        if command == 'reset()': self.readback = self.four_wire = False; self.last_sample = None
        if command == 'smu.source.readback = smu.ON': self.readback = True
        if command.startswith('smu.measure.sense = '): self.four_wire = command.endswith('smu.SENSE_4WIRE')
        if 'source.output' in command:
            self.output = command.endswith('smu.ON')
        if command.startswith('smu.source.level ='):
            self.voltage = float(command.split('=')[1])
        if command.startswith('smu.source.ilimit.level ='):
            self.limit = float(command.split('=')[1])

    def query(self, command):
        self.commands.append(command)
        if command == '*IDN?': return self.idn
        if command == '*LANG?': return 'TSP'
        if command == 'print(smu.source.output)': return 'smu.ON' if self.output else 'smu.OFF'
        if command.startswith('print(smu.measure.sense == '):
            return '1' if self.four_wire == ('smu.SENSE_4WIRE' in command) else '0'
        if command == 'print(eventlog.getcount(eventlog.SEV_ERROR))': return '0'
        if command == 'print(smu.measure.read())':
            self.last_sample = self.sample()
            return str(self.last_sample[1])
        if command == 'print(defbuffer1.sourcevalues[defbuffer1.endindex])': return str(self.last_sample[0])
        if command == 'print(smu.source.ilimit.tripped)': return 'smu.ON' if self.last_sample[2] else 'smu.OFF'
        raise ValueError(command)


class Fake2400(FakeDevice):
    idn = 'KEITHLEY INSTRUMENTS INC.,MODEL 2400,TEST0001,C33'

    def write(self, command):
        self.commands.append(command)
        if command == '*RST': self.output = False; self.voltage = 0.0; self.readback = self.four_wire = False
        elif command in (':OUTP ON', ':OUTP OFF'): self.output = command.endswith('ON')
        elif command.startswith(':SOUR:VOLT:LEV '): self.voltage = float(command.split()[-1])
        elif command.startswith(':SENS:CURR:PROT '): self.limit = float(command.split()[-1])
        elif command == ':FORM:ELEM VOLT,CURR,STAT': self.readback = True
        elif command in (':SYST:RSEN ON', ':SYST:RSEN OFF'): self.four_wire = command.endswith('ON')
        elif command in (':ABOR', '*CLS', ':SYST:REM', ':SYST:LOC'): pass
        elif command.startswith((':SOUR:', ':SENS:', ':SYST:RSEN ', ':ARM:', ':TRIG:', ':FORM:')): pass
        else: raise ValueError('2400 不支持该指令：' + command)

    def query(self, command):
        self.commands.append(command)
        if command == '*IDN?': return self.idn
        if command == ':OUTP?': return '1' if self.output else '0'
        if command == ':SYST:RSEN?': return '1' if self.four_wire else '0'
        if command == ':SYST:ERR?': return '0,"No error"'
        if command == ':READ?':
            voltage, current, limited = self.sample()
            if self.readback:
                status = (1 << 11) | (1 << 12) | ((1 << 3) if limited else 0)
                return f'{voltage:.12e},{current:.12e},{status}'
            return f'{self.voltage:.12e},{current:.12e}'
        raise ValueError('2400 不支持该查询：' + command)


class Fake2600(FakeDevice):
    def __init__(self, profile):
        super().__init__()
        self.profile = profile
        self.idn = f'KEITHLEY INSTRUMENTS,MODEL {profile.model},TEST0001,1.0'
        self._settings = {'source.offmode': 0}
        self._limited = False

    def write(self, command):
        self.commands.append(command)
        s = self.profile.smu
        if command == f'{s}.abort()' and self.profile._modern:
            return
        attr, sep, value = command.partition(' = ')
        if not sep or not attr.startswith(s + '.'):
            raise ValueError('2600 不支持该指令：' + command)
        key = attr[len(s) + 1:]
        if key == 'source.output':
            if value not in (s + '.OUTPUT_ON', s + '.OUTPUT_OFF'):
                if not self.profile._modern or value != s + '.OUTPUT_HIGH_Z':
                    raise ValueError(command)
            self.output = value == s + '.OUTPUT_ON'
        elif key == 'source.levelv':
            self.voltage = float(value)
        elif key == 'source.limiti':
            self.limit = float(value)
        elif key == 'sense':
            self.four_wire = value == s + '.SENSE_REMOTE'
        elif key == 'source.rangev':
            self._settings[key] = float(value)
            self._settings['source.autorangev'] = 0
        elif key == 'source.offmode':
            self._settings[key] = 2 if value == s + '.OUTPUT_HIGH_Z' else 0
        elif key == 'source.func':
            self._settings[key] = int(value == s + '.OUTPUT_DCVOLTS')
        elif key not in ('source.highc', 'source.settling', 'source.limitp', 'source.lowrangei',
                         'source.delay', 'measure.delayfactor', 'measure.lowrangei', 'measure.autorangei',
                         'measure.autozero', 'measure.delay', 'measure.filter.enable', 'measure.rel.enablei',
                         'measure.rel.enablev', 'measure.count', 'measure.nplc'):
            raise ValueError('2600 不支持该指令：' + command)

    def query(self, command):
        self.commands.append(command)
        p = self.profile
        if command == '*IDN?': return self.idn
        if command == 'print(errorqueue.count)': return '0'
        if command == 'print(format.asciiprecision)': return '6'
        if command == p.output_query:
            return '0' if not self.output and self._settings['source.offmode'] == 2 else '1'
        if command in (p.iv_query, p.read_query):
            voltage, current, self._limited = self.sample()
            return f'{current:.12e}\t{voltage:.12e}' if command == p.iv_query else f'{current:.12e}'
        if command == p.compliance_query: return str(self._limited).lower()
        values = dict(self._settings, sense=int(self.four_wire))
        values.update({'source.output': int(self.output), 'source.limiti': self.limit})
        for key, value in values.items():
            if command == f'print({p.smu}.{key})':
                return f'{value:.5e}'
        raise ValueError('2600 不支持该查询：' + command)


class FakeB2900(FakeDevice):
    def __init__(self, profile):
        super().__init__()
        self.idn = f'Keysight Technologies,{profile.model},TEST0001,1.0'
        self.channel = profile.channel
        self.limit = 1e-4
        self._settings = {}

    def write(self, command):
        self.commands.append(command)
        c = self.channel
        name, _, value = command.partition(' ')
        if command == f':ABOR (@{c})':
            return
        if name == f':OUTP{c}' and value in ('ON', 'OFF'):
            self.output = value == 'ON'
        elif name == f':SOUR{c}:VOLT:LEV':
            self.voltage = float(value)
        elif name == f':SENS{c}:CURR:PROT':
            self.limit = float(value)
        elif name == f':SENS{c}:REM':
            self.four_wire = value == 'ON'
        elif not name.startswith((f':OUTP{c}:', f':SOUR{c}:', f':SENS{c}:', ':FORM:')):
            raise ValueError('B2900 不支持该指令：' + command)
        self._settings[name] = value

    def query(self, command):
        self.commands.append(command)
        c = self.channel
        replies = {
            '*IDN?': self.idn, ':SYST:LANG?': '"DEF"', ':SYST:GRO:DEF?': '(@1),(@2)',
            ':SYST:INT:TRIP?': '0', ':SYST:INT:VOLT?': '42', ':SYST:ERR?': '+0,"No error"',
            f':OUTP{c}?': str(int(self.output)), f':SENS{c}:REM?': str(int(self.four_wire)),
            f':SENS{c}:CURR:PROT?': f'{self.limit:+.12E}',
        }
        if command in replies:
            return replies[command]
        if command == f':MEAS? (@{c})':
            voltage, current, limited = self.sample()
            return f'{voltage:+.12E},{current:+.12E},{2 if limited else 0:+.6E}'
        if command.endswith('?') and command[:-1] in self._settings:
            value = self._settings[command[:-1]]
            return {'OFF': '0', 'ON': '1'}.get(value, value)
        raise ValueError('B2900 不支持该查询：' + command)
