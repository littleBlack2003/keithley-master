# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Model-specific commands; the acquisition engine owns transport and cancellation."""
import math


def simulated_solar_cell(voltage, limit):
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


def tsp_switch(raw):
    token = raw.strip().casefold()
    if token in ('smu.off', '0', '0.0', '0.00000e+00'): return False
    if token in ('smu.on', '1', '1.0', '1.00000e+00'): return True
    raise ValueError('2450 返回无效限流状态：' + raw)


def needs_readback(settings):
    return settings.get('photovoltaic', False) or settings.get('fourWire', False)


def simulated_readback(device):
    if device.photovoltaic:
        v, i, limited = simulated_solar_cell(device.wiring_sign * device.voltage, device.limit)
        return device.wiring_sign * v, device.wiring_sign * i, limited
    requested = 0.02 * (device.voltage - 0.65)
    current = max(-device.limit, min(device.limit, requested))
    limited = abs(requested) >= device.limit
    return (0.65 + current / 0.02 if limited else device.voltage), current, limited


class Tsp2450:
    model = '2450'
    off_commands = ('smu.source.output = smu.OFF',)
    output_query = 'print(smu.source.output)'
    on_command = 'smu.source.output = smu.ON'
    read_query = 'print(smu.measure.read())'

    @staticmethod
    def verify_sense(instrument, four_wire):
        expected = 'smu.SENSE_4WIRE' if four_wire else 'smu.SENSE_2WIRE'
        # Compare on the SMU: different firmware prints named enums or numeric values.
        raw = instrument.query(f'print(smu.measure.sense == {expected} and 1 or 0)')
        if float(raw) != 1:
            raise RuntimeError('2450 感测模式与设置不符，未开启输出')

    @staticmethod
    def voltage_command(voltage): return f'smu.source.level = {voltage:.12g}'

    @staticmethod
    def configuration(settings):
        commands = ('eventlog.clear()', 'reset()', 'smu.source.func = smu.FUNC_DC_VOLTAGE',
                'smu.source.autorange = smu.ON', f"smu.source.ilimit.level = {float(settings['complianceI']):.12g}",
                'smu.measure.func = smu.FUNC_DC_CURRENT', 'smu.measure.autorange = smu.ON',
                'smu.measure.nplc = 1', 'smu.measure.sense = smu.SENSE_4WIRE' if settings.get('fourWire') else 'smu.measure.sense = smu.SENSE_2WIRE')
        if needs_readback(settings):
            commands += ('smu.source.readback = smu.ON', 'defbuffer1.clear()')
        return commands

    @staticmethod
    def sample(instrument, set_voltage, readback=False):
        raw = instrument.query(Tsp2450.read_query).strip()
        if not readback:
            voltage, current = Tsp2450.reading(raw, set_voltage)
            return voltage, current, None, None
        voltage = float(instrument.query('print(defbuffer1.sourcevalues[defbuffer1.endindex])').strip())
        limited = tsp_switch(instrument.query('print(smu.source.ilimit.tripped)'))
        return voltage, float(raw), limited, None

    @staticmethod
    def check_errors(instrument, context):
        raw = instrument.query('print(eventlog.getcount(eventlog.SEV_ERROR))').strip()
        try:
            count = float(raw)
            if not math.isfinite(count) or count < 0 or not count.is_integer(): raise ValueError(raw)
        except ValueError:
            raise RuntimeError(context + '：仪器错误计数无效：' + raw)
        if count:
            details = [instrument.query('print(eventlog.next(eventlog.SEV_ERROR))').strip() for _ in range(min(int(count), 10))]
            raise RuntimeError(context + '：' + '; '.join(details))

    @staticmethod
    def reading(raw, set_voltage):
        return set_voltage, float(raw)


class Scpi2400:
    model = '2400'
    off_commands = (':ABOR', ':OUTP OFF')
    output_query = ':OUTP?'
    on_command = ':OUTP ON'
    read_query = ':READ?'

    @staticmethod
    def verify_sense(instrument, four_wire):
        if float(instrument.query(':SYST:RSEN?')) != int(four_wire):
            raise RuntimeError('2400 感测模式与设置不符，未开启输出')

    @staticmethod
    def voltage_command(voltage): return f':SOUR:VOLT:LEV {voltage:.12g}'

    @staticmethod
    def configuration(settings):
        voltage_range = max(0.2, abs(float(settings['startV'])), abs(float(settings['stopV'])))
        readback = needs_readback(settings)
        return ('*CLS', '*RST', ':SYST:REM', ':SOUR:FUNC VOLT', ':SOUR:VOLT:MODE FIX',
                f':SOUR:VOLT:RANG {voltage_range:.12g}', ':SOUR:VOLT:LEV 0',
                *([':SENS:FUNC:CONC ON', ':SENS:FUNC "VOLT","CURR"', ':SENS:VOLT:RANG:AUTO ON', ':SENS:VOLT:NPLC 1']
                  if readback else [':SENS:FUNC:CONC OFF', ':SENS:FUNC "CURR"']),
                f":SENS:CURR:PROT {float(settings['complianceI']):.12g}",
                ':SENS:CURR:RANG:AUTO ON', ':SENS:CURR:NPLC 1', ':SYST:RSEN ON' if settings.get('fourWire') else ':SYST:RSEN OFF',
                ':ARM:COUN 1', ':TRIG:COUN 1', ':TRIG:SOUR IMM', ':TRIG:DEL 0',
                ':SOUR:DEL 0', ':SOUR:CLE:AUTO OFF', ':FORM:DATA ASC',
                ':FORM:ELEM VOLT,CURR,STAT' if readback else ':FORM:ELEM VOLT,CURR')

    @staticmethod
    def sample(instrument, set_voltage, readback=False):
        raw = instrument.query(Scpi2400.read_query).strip()
        if not readback:
            voltage, current = Scpi2400.reading(raw, set_voltage)
            return voltage, current, None, None
        fields = raw.split(',')
        if len(fields) != 3:
            raise ValueError('2400 电压回读应返回 VOLT,CURR,STAT 三列，实际为：' + raw)
        voltage, current, status_number = map(float, fields)
        if not math.isfinite(status_number) or not status_number.is_integer() or not 0 <= status_number < 2**24:
            raise ValueError('2400 返回无效状态字：' + raw)
        status = int(status_number)
        if status & ((1 << 0) | (1 << 4)):
            raise ValueError('2400 读数过量程或触发过压保护：' + raw)
        if status & ((1 << 11) | (1 << 12)) != ((1 << 11) | (1 << 12)):
            raise ValueError('2400 未启用电压和电流同时测量：' + raw)
        return voltage, current, bool(status & ((1 << 3) | (1 << 16))), status

    @staticmethod
    def check_errors(instrument, context):
        errors = []
        for _ in range(10):
            raw = instrument.query(':SYST:ERR?').strip()
            try:
                code, message = raw.split(',', 1)
                code = int(code.strip())
            except ValueError:
                raise RuntimeError(context + '：2400 返回无效错误响应：' + raw)
            if code == 0: break
            errors.append(raw)
        if errors:
            raise RuntimeError(context + '：' + '; '.join(errors))

    @staticmethod
    def reading(raw, set_voltage):
        fields = raw.split(',')
        if len(fields) != 2:
            raise ValueError('2400 应返回 VOLT,CURR 两列，实际为：' + raw)
        voltage, current = map(float, fields)
        return voltage, current


PROFILES = {'2450': Tsp2450, '2400': Scpi2400}


class Simulator2400:
    """SCPI emulator with the same VOLT,CURR response shape as a 2400."""
    idn = 'SIMULATION,MODEL 2400,DEMO,1.0'

    def __init__(self):
        self.output = False
        self.voltage = 0.0
        self.limit = 0.1
        self.photovoltaic = False
        self.readback = self.four_wire = False
        self.wiring_sign = 1
        self.commands = []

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
            if not self.output: raise RuntimeError('2400 输出尚未开启')
            if self.readback:
                voltage, current, limited = simulated_readback(self)
                status = (1 << 11) | (1 << 12) | ((1 << 3) if limited else 0)
                return f'{voltage:.12e},{current:.12e},{status}'
            current = max(-self.limit, min(self.limit, 0.02 * (self.voltage - 0.65)))
            return f'{self.voltage:.12e},{current:.12e}'
        raise ValueError('2400 不支持该查询：' + command)

    def close(self): pass
