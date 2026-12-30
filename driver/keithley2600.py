# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""Single-channel, host-stepped DC voltage sweeps on Series 2600/2600A/2600B.

The engine owns VISA, identity checks, cancellation, and finally-OFF. See
docs/KEITHLEY_2600.md for the continuous sink envelope and TSP references.
"""
import math
import re


MODELS = {base + suffix: channels
          for base, channels in (('2601', 1), ('2602', 2), ('2611', 1), ('2612', 2),
                                 ('2635', 1), ('2636', 2))
          for suffix in ('', 'A', 'B')}
MODELS.update({'2604B': 2, '2614B': 2, '2634B': 2})


def _number(raw):
    token = raw.strip()
    if not re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?', token):
        raise ValueError('2600 无效数值：' + raw)
    value = float(token)
    # Includes both signs of the 9.91e37 overrange sentinel.
    if not math.isfinite(value) or abs(value) >= 1e30:
        raise ValueError('2600 读数过量程或无效：' + raw)
    return value


def _compliance(raw):
    token = raw.strip().lower()
    if token in ('true', 'false'):
        return token == 'true'
    value = _number(token)
    if value not in (0, 1):
        raise ValueError('2600 无效限流状态：' + raw)
    return bool(value)


class Tsp2600:
    def __init__(self, model: str, channel: int):
        if model not in MODELS:
            raise ValueError(f'不支持的 2600 系列型号：{model}')
        if type(channel) is not int or not 1 <= channel <= MODELS[model]:
            raise ValueError(f'{model} 通道须为 1 至 {MODELS[model]} 的整数')
        self.model, self.channel = model, channel
        self.smu = s = 'smua' if channel == 1 else 'smub'
        self._modern = model.endswith(('A', 'B'))
        self._ranges = (0.1, 1, 6, 40) if model.startswith('260') else (0.2, 2, 20, 200)
        self._minimum = 1e-10 if model.startswith('263') else 1e-8
        self._limit = None
        self._range = None
        # A/B can switch an already live output straight to high Z. The original
        # 2600 documents only offmode followed by OFF, and no channel abort().
        immediate = (f'{s}.abort()', f'{s}.source.output = {s}.OUTPUT_HIGH_Z') if self._modern else ()
        self.off_commands = immediate + (f'{s}.source.offmode = {s}.OUTPUT_HIGH_Z',
                                         f'{s}.source.output = {s}.OUTPUT_OFF')
        # Engine expects numeric zero only on confirmed OFF. Check both attributes.
        self.output_query = (f'print({s}.source.output == {s}.OUTPUT_OFF and '
                             f'{s}.source.offmode == {s}.OUTPUT_HIGH_Z and 0 or 1)')
        self.on_command = f'{s}.source.output = {s}.OUTPUT_ON'
        self.read_query = f'print({s}.measure.i())'
        self.iv_query = f'print({s}.measure.iv())'
        self.compliance_query = f'print({s}.source.compliance)'

    def validate(self, settings):
        if not isinstance(settings.get('fourWire', False), bool):
            raise ValueError('fourWire 必须为布尔值')
        start, stop, limit = (float(settings[k]) for k in ('startV', 'stopV', 'complianceI'))
        if not all(math.isfinite(v) for v in (start, stop, limit)):
            raise ValueError('电压与限流须为有限数值')
        peak = max(abs(start), abs(stop))
        if peak > self._ranges[-1]:
            raise ValueError(f'{self.model} 电压须在 ±{self._ranges[-1]} V 内')
        # Conservative rectangles inside both source and sink boundaries at <=30 °C.
        # At the range corners (Voa + |V|)*I <= 24/47.5 W or 48/42 W (<56 W).
        if self.model.startswith('260'):
            maximum = 1.0 if peak <= 6 else 0.5
        else:
            maximum = 0.8 if peak <= 20 else 0.1
        if not self._minimum <= limit <= maximum:
            raise ValueError(f'{self.model} 在峰值 {peak:g} V 下连续直流限流须在 '
                             f'{self._minimum:g} 至 {maximum:g} A 内（含吸收功率限制）')

    def voltage_command(self, voltage):
        voltage = float(voltage)
        if not math.isfinite(voltage) or abs(voltage) > (self._range or self._ranges[-1]):
            raise ValueError(f'{self.model} 电压无效或超出源量程')
        return f'{self.smu}.source.levelv = {voltage:.12g}'

    def configuration(self, settings):
        self._limit = self._range = None
        self.validate(settings)
        peak = max(abs(float(settings[k])) for k in ('startV', 'stopV'))
        self._range = next(v for v in self._ranges if peak <= v)
        self._limit = float(settings['complianceI'])
        s = self.smu
        sense = 'SENSE_REMOTE' if settings.get('fourWire') else 'SENSE_LOCAL'
        floor = 1e-9 if self.model.startswith('263') else 1e-7
        # Even smuX.reset() would restore the normal (0 V clamp) OFF state.
        # Explicitly undo settings that can raise the limit or bias the readings.
        commands = [f'{s}.source.offmode = {s}.OUTPUT_HIGH_Z']
        if self._modern:
            commands += [f'{s}.source.highc = {s}.DISABLE', f'{s}.source.settling = {s}.SETTLE_SMOOTH',
                         f'{s}.source.limitp = 0']
        # Original reference pp. 12-58/59: only the 2635/2636 have measure delays.
        if self._modern or self.model in ('2635', '2636'):
            commands += [f'{s}.measure.delayfactor = 1', f'{s}.measure.delay = {s}.DELAY_AUTO']
        commands += [f'{s}.source.levelv = 0', f'{s}.source.func = {s}.OUTPUT_DCVOLTS',
                     f'{s}.source.lowrangei = {floor:g}', f'{s}.source.limiti = {self._limit:.12g}',
                     f'{s}.source.rangev = {self._range:g}', f'{s}.source.delay = {s}.DELAY_AUTO',
                     f'{s}.measure.lowrangei = {floor:g}', f'{s}.measure.autorangei = {s}.AUTORANGE_ON',
                     f'{s}.measure.autozero = {s}.AUTOZERO_AUTO',
                     f'{s}.measure.filter.enable = {s}.FILTER_OFF', f'{s}.measure.rel.enablei = {s}.REL_OFF',
                     f'{s}.measure.rel.enablev = {s}.REL_OFF', f'{s}.measure.count = 1',
                     f'{s}.measure.nplc = 1', f'{s}.sense = {s}.{sense}']
        return tuple(commands)

    def verify_sense(self, instrument, four_wire):
        if self._limit is None:
            raise RuntimeError('未配置 2600 源限流，禁止开启输出')
        s = self.smu
        if _number(instrument.query(self.output_query)) != 0:
            raise RuntimeError(f'{self.model} {s} 未确认高阻关断')
        if _number(instrument.query('print(format.asciiprecision)')) < 6:
            raise RuntimeError('2600 ASCII 精度不足 6 位，无法可靠核对限流')
        # Same documented codes across all three generations (see manual table).
        checks = (('sense', int(four_wire), '感测模式'), ('source.func', 1, '直流电压源'),
                  ('source.autorangev', 0, '源固定量程'), ('source.rangev', self._range, '电压量程'),
                  ('source.limiti', self._limit, '源限流'))
        for attr, expected, name in checks:
            raw = instrument.query(f'print({s}.{attr})')
            # Default print precision is six significant digits. No absolute
            # tolerance: even a 100 pA limit must be read back, never rounded to 0.
            if not math.isclose(_number(raw), expected, rel_tol=5e-6):
                raise RuntimeError(f'{self.model} {s} {name}回读不符：{raw.strip()}，应为 {expected:g}，未开启输出')

    def sample(self, instrument, set_voltage, readback=False):
        if not readback:
            return set_voltage, _number(instrument.query(self.read_query)), None, None
        raw = instrument.query(self.iv_query).strip()
        fields = raw.split()
        if len(fields) != 2:
            raise ValueError(f'{self.model} 应返回电流、电压两列：{raw}')
        current, voltage = map(_number, fields)
        limited = _compliance(instrument.query(self.compliance_query))
        return voltage, current, limited, None

    @staticmethod
    def check_errors(instrument, context):
        raw = instrument.query('print(errorqueue.count)').strip()
        try:
            count = _number(raw)
            if count < 0 or not count.is_integer():
                raise ValueError(raw)
        except ValueError as exc:
            raise RuntimeError(context + '：2600 无效错误计数：' + raw) from exc
        if count:
            details = [instrument.query('print(errorqueue.next())').strip()
                       for _ in range(min(int(count), 10))]
            raise RuntimeError(f'{context}：2600 错误队列 ({int(count)})：' + '; '.join(details))
