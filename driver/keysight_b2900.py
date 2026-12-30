# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Native B2900 SCPI, one independent channel, host-stepped DC spot measurements."""
import math
import re


MODELS = {
    'B2901A': 1, 'B2902A': 2, 'B2911A': 1, 'B2912A': 2,
    'B2901B': 1, 'B2902B': 2, 'B2911B': 1, 'B2912B': 2, 'B2901BL': 1, 'B2910BL': 1,
    'B2901C': 1, 'B2902C': 2, 'B2911C': 1, 'B2912C': 2, 'B2901CL': 1, 'B2910CL': 1,
}

# SCPI Command Reference, table 1-2. Not the Keithley or IEEE status byte.
_COMPLIANCE = (1 << 1) | (1 << 2)
_FAULT = (1 << 3) | (1 << 4) | (1 << 5) | (1 << 13)  # OVP, OCP, hot, overflow


def _number(raw):
    # Python's float() also accepts underscores, NaN and infinity, unlike SCPI NRf.
    if not re.fullmatch(r'[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?', raw.strip()):
        raise ValueError('B2900 返回无效数值：' + raw)
    value = float(raw)
    if not math.isfinite(value) or abs(value) >= 1e30:  # includes ±9.90E37 and +9.91E37
        raise ValueError('B2900 读数无效或过量程：' + raw)
    return value


class ScpiB2900:
    """Keep one instance per connection; validate() never changes the pending scan."""

    def __init__(self, model: str, channel: int):
        if model not in MODELS:
            raise ValueError('不支持的 B2900 型号：' + str(model))
        if type(channel) is not int or not 1 <= channel <= MODELS[model]:
            raise ValueError(f'{model} 通道号无效：{channel}')
        self.model = model
        self.channel = channel
        self.off_commands = (f':ABOR (@{channel})', f':OUTP{channel} OFF')
        self.output_query = f':OUTP{channel}?'
        self.on_command = f':OUTP{channel} ON'
        self.read_query = f':MEAS? (@{channel})'
        low_voltage = model in ('B2901BL', 'B2901CL')
        self.max_voltage = 20 if low_voltage else 200
        self.min_current = 1e-8 if low_voltage else 1e-9
        self._limit = None
        self._peak = self.max_voltage

    def validate(self, settings):
        start, stop, limit = (float(settings[k]) for k in ('startV', 'stopV', 'complianceI'))
        if not all(map(math.isfinite, (start, stop, limit))):
            raise ValueError('B2900 电压和限流必须是有限数值')
        peak = max(abs(start), abs(stop))
        if peak > self.max_voltage:
            raise ValueError(f'{self.model} 电压须在 ±{self.max_voltage} V 内')
        # Stay in nominal ranges, not the 105% overrange or pulsed SOA.
        maximum = 1.0 if peak <= 20 else 0.1
        if not self.min_current <= limit <= maximum or peak * limit > 20:
            raise ValueError(f'{self.model} 在 ±{peak:g} V 下限流须为 {self.min_current:g}–{maximum:g} A，功率不超过 20 W')
        if not isinstance(settings.get('fourWire', False), bool):
            raise ValueError('fourWire 必须为布尔值')

    def preflight(self, instrument):
        """Call after identity match, before taking control, including initial OFF."""
        language = instrument.query(':SYST:LANG?').strip().upper()
        if language not in ('DEF', '"DEF"'):
            raise RuntimeError(f'{self.model} 需要原生 DEF 命令集，实际为：{language}')
        if MODELS[self.model] == 2:
            group = instrument.query(':SYST:GRO:DEF?').strip()
            if group.replace(' ', '') != '(@1),(@2)':
                raise RuntimeError(f'{self.model} 须在前面板关闭通道分组（Group OFF），实际为：{group}')

    def voltage_command(self, voltage):
        if not math.isfinite(voltage) or abs(voltage) > self._peak:
            raise ValueError(f'{self.model} 电压超出扫描范围')
        return f':SOUR{self.channel}:VOLT:LEV {voltage:.12g}'

    def configuration(self, settings):
        self._limit = None
        self.validate(settings)
        self._peak = max(abs(float(settings['startV'])), abs(float(settings['stopV'])))
        self._limit = float(settings['complianceI'])
        self._range = next(v for v in (0.2, 2, 20, 200) if v >= self._peak)
        # Both open the output relay. HIZ avoids requesting NORMAL's 0 V/100 µA
        # state on an illuminated cell (User's Guide, Output-Off Status).
        self._off_mode = 'HIZ' if settings.get('photovoltaic') else 'NORM'
        c = self.channel
        # MEAS? is a single spot, not INIT + FETCh; do not inherit a sweep trigger plan.
        # FORM controls the shared response format only. Never reset or regroup the box.
        return (
            f':OUTP{c}:ON:AUTO OFF', f':OUTP{c}:OFF:AUTO OFF', f':OUTP{c}:OFF:MODE {self._off_mode}',
            f':SENS{c}:FUNC:OFF "RES"', f':SENS{c}:RES:OCOM OFF',
            f':SOUR{c}:FUNC:MODE VOLT', f':SOUR{c}:FUNC:SHAP DC', f':SOUR{c}:VOLT:MODE FIX',
            self.voltage_command(0), f':SOUR{c}:VOLT:RANG:AUTO OFF', f':SOUR{c}:VOLT:RANG {self._range}',
            f':SENS{c}:FUNC:ON "VOLT","CURR"', f':SENS{c}:CURR:RANG:AUTO:LLIM MIN',
            f':SENS{c}:CURR:RANG:AUTO ON', f':SENS{c}:CURR:RANG:AUTO:MODE NORM',
            f':SENS{c}:CURR:NPLC:AUTO OFF', f':SENS{c}:CURR:NPLC 1',
            f':SENS{c}:REM ' + ('ON' if settings.get('fourWire') else 'OFF'),
            f':SENS{c}:CURR:PROT {self._limit:.12g}',
            ':FORM:DATA ASC', ':FORM:ELEM:SENS VOLT,CURR,STAT',
        )

    def verify_sense(self, instrument, four_wire):
        if self._limit is None:
            raise RuntimeError('B2900 尚未配置限流，未开启输出')
        self.preflight(instrument)
        c = self.channel
        for command, expected in (
            (self.output_query, '0'), (f':OUTP{c}:OFF:MODE?', self._off_mode),
            (f':OUTP{c}:ON:AUTO?', '0'), (f':OUTP{c}:OFF:AUTO?', '0'),
            (f':SOUR{c}:FUNC:MODE?', 'VOLT'), (f':SOUR{c}:FUNC:SHAP?', 'DC'),
            (f':SOUR{c}:VOLT:MODE?', 'FIX'), (f':SENS{c}:REM?', '1' if four_wire else '0'),
            (':FORM:ELEM:SENS?', 'VOLT,CURR,STAT'),
        ):
            raw = instrument.query(command).strip().upper()
            if raw.replace(', ', ',') != expected:
                raise RuntimeError(f'{self.model} 输出或感测模式不符：{command} 应为 {expected}，实际为 {raw}，未开启输出')
        for command, expected in ((f':SOUR{c}:VOLT:RANG?', self._range), (f':SENS{c}:CURR:PROT?', self._limit)):
            actual = _number(instrument.query(command))
            if not math.isclose(actual, expected, rel_tol=1e-12):
                raise RuntimeError(f'{self.model} 量程或限流回读不符：{command} 应为 {expected}，实际为 {actual}，未开启输出')
        # C/CL have a configurable interlock threshold. Never change it.
        threshold = 42
        if self.model.endswith(('C', 'CL')):
            threshold = _number(instrument.query(':SYST:INT:VOLT?'))
            if not 0 <= threshold <= 42:
                raise RuntimeError('B2900 联锁阈值无效，未开启输出')
        if self._peak > threshold and instrument.query(':SYST:INT:TRIP?').strip() != '0':
            raise RuntimeError('B2900 安全联锁未确认闭合，未开启输出')

    def sample(self, instrument, set_voltage, readback=False):
        raw = instrument.query(self.read_query).strip()
        fields = raw.split(',')
        if len(fields) != 3:
            raise ValueError(f'{self.model} 应返回 VOLT,CURR,STAT 三列：{raw}')
        voltage, current, word = map(_number, fields)
        if not word.is_integer() or not 0 <= word < 2**24:
            raise ValueError('B2900 状态字无效：' + raw)
        status = int(word)
        if status & 1:
            raise ValueError('B2900 不是电压源模式：' + raw)
        if status & _FAULT:
            raise ValueError('B2900 过压、过流、过温或测量过量程：' + raw)
        return voltage if readback else set_voltage, current, bool(status & _COMPLIANCE), status

    @staticmethod
    def check_errors(instrument, context):
        errors = []
        for _ in range(10):
            raw = instrument.query(':SYST:ERR?').strip()
            code, _, message = raw.partition(',')
            if not re.fullmatch(r'[+-]?[0-9]+', code.strip()) or not message.strip():
                errors.append('B2900 错误队列响应无效：' + raw)
                break
            if int(code) == 0:
                break
            errors.append(raw)
        if errors:
            raise RuntimeError(context + '：' + '; '.join(errors))
