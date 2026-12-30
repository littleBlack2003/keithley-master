# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""JSON-lines driver. One worker owns all VISA operations; stdin only signals cancellation."""
import json
import math
import os
from pathlib import Path
import queue
import re
import sys
import threading
import time
from decimal import Decimal
import uuid
from instrument_profiles import PROFILES as LEGACY_PROFILES, needs_readback
from keithley2600 import MODELS as K2600, Tsp2600
from keysight_b2900 import MODELS as B2900, ScpiB2900
from serial_transport import SerialTransport, list_ports, serial_settings


# The UI obtains the same allow-list and channel counts in the ready handshake.
CHANNELS = {**dict.fromkeys(LEGACY_PROFILES, 1), **K2600, **B2900}


def profile_for(model, channel):
    if model not in CHANNELS:
        raise ValueError('不支持的源表型号：' + model)
    if type(channel) is not int or not 1 <= channel <= CHANNELS[model]:
        raise ValueError(f'{model} 的通道必须是 1 至 {CHANNELS[model]} 的整数')
    if model in K2600: return Tsp2600(model, channel)
    if model in B2900: return ScpiB2900(model, channel)
    return LEGACY_PROFILES[model]


def require_hardware(request):
    """Never silently reinterpret a legacy request as permission to drive hardware."""
    for key, value in request.items():
        key = key.casefold().replace('_', '')
        if ((key in ('simulation', 'simulate', 'simulated', 'simulator', 'issimulation') and value is not False)
                or (key == 'simulateddevicepolarity' and value is not None)
                or (key == 'mode' and str(value).strip().casefold() != 'hardware')
                or (key in ('address', 'port', 'transport') and
                    re.search(r'(?<![a-z])(?:sim(?:ulat\w*)?|demo|mock)(?![a-z])|模拟', str(value), re.I))):
            raise ValueError('仅支持真机，拒绝模拟请求，请检查连接地址和扫描参数')
        if isinstance(value, dict):
            require_hardware(value)


def matches_identity(idn, model):
    fields = [field.strip().upper() for field in idn.split(',')]
    if len(fields) < 2 or fields[1].removeprefix('MODEL ').strip() != model:
        return False
    vendor = fields[0].rstrip('.')
    # A truncated ID reply is not a sufficient basis for taking control.
    if model not in LEGACY_PROFILES and (len(fields) < 4 or not all(fields[:4])):
        return False
    if model in B2900:
        return vendor in ('KEYSIGHT TECHNOLOGIES', 'AGILENT TECHNOLOGIES')
    return vendor in ('KEITHLEY', 'KEITHLEY INSTRUMENTS', 'KEITHLEY INSTRUMENTS INC', 'KEITHLEY INSTRUMENTS LLC')


def output_is_off(value):
    token = value.strip()
    if token.casefold() == 'smu.off':
        return True
    try:
        return float(token) == 0.0
    except ValueError:
        return False


def voltages(settings):
    require_hardware(settings)
    if not isinstance(settings.get('photovoltaic', False), bool):
        raise ValueError('photovoltaic 必须为布尔值')
    if not isinstance(settings.get('fourWire', False), bool):
        raise ValueError('fourWire 必须为布尔值')
    polarity = settings.get('polarity', 'normal')
    if polarity not in ('normal', 'reversed'):
        raise ValueError('接线极性须为 normal 或 reversed')
    values = [float(settings[k]) for k in ('startV', 'stopV', 'stepV', 'complianceI', 'delayMs')]
    if not all(math.isfinite(v) for v in values):
        raise ValueError('参数必须是有限数字')
    start, stop, step, limit, delay = values
    if max(abs(start), abs(stop)) > 200 or not 0 < limit <= 1 or not 0 <= delay <= 60000:
        raise ValueError('电压须在 ±200 V 内，限流须在 (0, 1] A，延时须在 0–60000 ms')
    if step <= 0 or start == stop:
        raise ValueError('步长必须大于零，起止电压不能相同')
    a, b, d = map(lambda x: Decimal(str(x)), (start, stop, step))
    count = int(abs(b - a) // d) + 1
    if count > 20000:
        raise ValueError('扫描最多 20000 点')
    direction = 1 if b > a else -1
    result = [float(a + direction * d * i) for i in range(count)]
    if result[-1] != stop:
        result.append(stop)
    if len(result) > 20000:
        raise ValueError('扫描最多 20000 点')
    # Settings use device coordinates; instrument V/I are never sign-flipped in raw data.
    return [-value for value in result] if polarity == 'reversed' else result


class TracedInstrument:
    def __init__(self, instrument):
        self.instrument = instrument
        folder = Path(os.environ.get('KEITHLEY_MASTER_LOG_DIR') or (Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'KeithleyMaster' / 'logs'))
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / ('visa-' + time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:8] + '.jsonl')
    def record(self, operation, command, started, response=None, error=None):
        try:
            with self.path.open('a', encoding='utf-8') as stream:
                stream.write(json.dumps({'time': time.time(), 'operation': operation, 'command': command,
                                         'seconds': time.monotonic()-started, 'response': response, 'error': error}, ensure_ascii=False) + '\n')
        except OSError:
            pass  # A diagnostic log must not prevent an output-OFF command.
    def write(self, command):
        started = time.monotonic()
        try:
            self.instrument.write(command)
            self.record('write', command, started)
        except Exception as exc:
            self.record('write', command, started, error=str(exc))
            raise RuntimeError('仪器写入失败 [' + command + ']：' + str(exc)) from exc
    def query(self, command):
        started = time.monotonic()
        try:
            response = self.instrument.query(command)
            self.record('query', command, started, response=response)
            return response
        except Exception as exc:
            self.record('query', command, started, error=str(exc))
            raise RuntimeError('仪器查询失败 [' + command + ']：' + str(exc)) from exc
    def close(self): self.instrument.close()


class Engine:
    def __init__(self, emit):
        self.emit = emit
        self.instrument = None
        self.rm = None
        self.fault = False
        self.model = '2450'
        self.channel = 1
        self.profile = LEGACY_PROFILES[self.model]
        self._output_requested = False

    @staticmethod
    def discover(model='2450'):
        if model not in CHANNELS or model == '2400':
            raise ValueError('请选择支持 VISA 的型号')
        import pyvisa
        try:
            rm = pyvisa.ResourceManager('@ivi')
        except Exception as exc:
            raise RuntimeError('未能加载 64 位 VISA 驱动，请检查 NI-VISA 或 Keysight IO Libraries：' + str(exc)) from exc
        try:
            if model == '2450':
                resources = rm.list_resources('USB?*::INSTR')
                pattern = r'^USB\d+::(?:0x0?5e6|1510)::(?:0x2450|9296)::'
            else:
                # Resource names alone cannot establish model or channel. Do not
                # open or probe other instruments on a shared bench during discovery.
                resources = rm.list_resources('?*::INSTR')
                pattern = r'^(?:USB|GPIB|TCPIP)\d*::.+::INSTR$'
            matches = [address for address in resources if re.match(pattern, address, re.IGNORECASE)]
            return {'addresses': matches, 'visaReady': True}
        finally:
            rm.close()

    def off(self):
        if self.instrument:
            # A grouped B2900 can switch BOTH outputs on a single-channel command.
            # Check while idle, but never delay a fault/cancel OFF after attempting ON.
            if self.model in B2900 and not self._output_requested:
                self.profile.preflight(self.instrument)
            errors = []
            for command in self.profile.off_commands:
                try:
                    self.instrument.write(command)
                except Exception as exc:
                    errors.append(str(exc))
            try:
                state = self.instrument.query(self.profile.output_query)
            except Exception as exc:
                raise RuntimeError('; '.join(errors + [str(exc)])) from exc
            if not output_is_off(state):
                raise RuntimeError('仪器未确认输出关闭，返回状态：' + state.strip() + ('；' + '; '.join(errors) if errors else ''))
            self._output_requested = False

    def check_errors(self, context):
        self.profile.check_errors(self.instrument, context)

    def disconnect(self):
        try:
            if self.instrument:
                self.off()
                if self.model == '2400': self.instrument.write(':SYST:LOC')
        finally:
            # Keep a possibly live session available for another OFF attempt.
            if not self._output_requested:
                if self.instrument:
                    self.instrument.close()
                    self.instrument = None
                if self.rm:
                    self.rm.close()
                    self.rm = None

    def connect(self, address, model='2450', serial_config=None, transport=None, channel=1):
        model = str(model)
        profile = profile_for(model, channel)
        require_hardware({'address': address, 'serial': serial_config})
        expected_transport = 'rs232' if model == '2400' else 'visa'
        if transport is not None and transport != expected_transport:
            raise ValueError(f'{model} 应使用 {expected_transport} 连接')
        if expected_transport == 'visa' and (not isinstance(address, str) or not address.strip()):
            raise ValueError('请指定目标仪器的 VISA 地址')
        config = serial_settings(address, serial_config) if model == '2400' else None
        # Shut down the old channel with its own profile before switching.
        self.disconnect()
        self.model, self.channel, self.profile = model, channel, profile
        candidate = None
        try:
            if model == '2400':
                candidate = TracedInstrument(SerialTransport(address, config))
            else:
                import pyvisa
                self.rm = pyvisa.ResourceManager('@ivi')
                candidate = self.rm.open_resource(address)
                candidate.timeout = 15000
                candidate.read_termination = '\n'
                candidate.write_termination = '\n'
                candidate = TracedInstrument(candidate)
            idn = candidate.query('*IDN?').strip()
            if not matches_identity(idn, model):
                raise RuntimeError('所选型号为 ' + model + '，仪器返回：' + idn)
            if model == '2450' and candidate.query('*LANG?').strip().upper() != 'TSP':
                raise RuntimeError('请在 2450 前面板将命令语言设置为 TSP 后重新连接')
            if model == '2400': candidate.write(':SYST:REM')
            self.instrument = candidate
            self.off()
            self.fault = False
            return {'idn': idn, 'model': model, 'channel': channel,
                    'transport': expected_transport, 'serial': config}
        except Exception:
            if candidate:
                candidate.close()
            self.instrument = None
            if self.rm:
                self.rm.close()
                self.rm = None
            raise

    def validate_scan(self, settings):
        if not self.instrument or self.fault:
            raise RuntimeError('请先连接仪器；故障后须重新连接')
        channel = settings.get('channel', self.channel)
        if (type(channel) is not int or channel != self.channel or settings.get('model', self.model) != self.model):
            raise ValueError('扫描型号或通道与连接不符，请断开后重新选择')
        sweep = voltages(settings)
        if self.model not in LEGACY_PROFILES:
            self.profile.validate(settings)
        return sweep

    def scan(self, settings, cancel, run_id):
        # Reject legacy direct callers before even the finally-OFF path can run.
        require_hardware(settings)
        error = None
        output_off = False
        count = 0
        try:
            sweep = self.validate_scan(settings)
            i = self.instrument
            readback = needs_readback(settings)
            self.off()
            for command in self.profile.configuration(settings):
                if cancel.is_set(): break
                i.write(command)
                self.check_errors('配置 ' + command)
            if not cancel.is_set():
                self.profile.verify_sense(i, settings.get('fourWire', False))
                self.check_errors('核对感测模式')
            for voltage in sweep:
                if cancel.is_set(): break
                i.write(self.profile.voltage_command(voltage))
                self.check_errors('设置输出电压')
                if count == 0:
                    if cancel.is_set(): break
                    self._output_requested = True
                    i.write(self.profile.on_command)
                    self.check_errors('开启输出')
                if cancel.wait(float(settings['delayMs']) / 1000): break
                try:
                    measured_voltage, current, compliance, status = self.profile.sample(i, voltage, readback)
                except ValueError as exc:
                    self.check_errors('读取电压/电流')
                    raise RuntimeError('仪器未返回有效电压/电流读数：' + str(exc)) from exc
                self.check_errors('读取电压/电流')
                if not all(math.isfinite(v) and abs(v) < 1e30 for v in (measured_voltage, current)):
                    raise RuntimeError('仪器返回无效读数')
                count += 1
                self.emit({'type': 'point', 'runId': run_id, 'voltage': measured_voltage,
                           'current': current, 'timestamp': time.time() * 1000, 'compliance': compliance,
                           'status': status, 'sourceVoltage': voltage,
                           'voltageKind': 'measured' if readback else 'source_setpoint'})
        except Exception as exc:
            error = str(exc)
        finally:
            try:
                self.off()
                output_off = self.instrument is not None
            except Exception as exc:
                error = (error + '; ' if error else '') + '关闭输出失败：' + str(exc)
            self.fault = error is not None
            self.emit({'type': 'finished', 'runId': run_id, 'count': count,
                       'cancelled': cancel.is_set(), 'outputOff': output_off, 'error': error})
        return {'outputOff': output_off, 'error': error}


def main():
    # Load native optional dependencies on the main thread, before stdin blocks.
    # Importing NumPy through PyVISA in the worker can hang on Windows while
    # the main thread is waiting for another command on an open input pipe.
    try:
        import pyvisa
    except ImportError:
        pass  # RS-232 does not require PyVISA.
    try:
        import serial
        import serial.tools.list_ports
    except ImportError:
        pass
    output_lock = threading.Lock()
    def emit(message):
        with output_lock:
            print(json.dumps(message, ensure_ascii=False, allow_nan=False), flush=True)
    engine = Engine(emit)
    commands = queue.Queue()
    state_lock = threading.Lock()
    active_cancel = None
    busy = False
    last_error = None
    last_output_off = True

    def response(cmd, payload=None, error=None):
        emit({'type': 'response', 'id': cmd.get('id'), 'ok': error is None,
              'payload': payload, 'error': error})

    def worker():
        nonlocal busy, last_error, last_output_off
        while True:
            cmd, cancel = commands.get()
            action = cmd.get('action')
            try:
                p = cmd.get('payload') or {}
                if action == 'connect':
                    response(cmd, engine.connect(p.get('address', ''), p.get('model', '2450'), p.get('serial'),
                                                 p.get('transport'), p.get('channel', 1)))
                elif action == 'start':
                    response(cmd, {'accepted': True})
                    result = engine.scan(p, cancel, p['runId'])
                    last_error = result['error']
                    last_output_off = result['outputOff']
                elif action == 'stop':
                    response(cmd, {'outputOff': last_output_off}, last_error)
                elif action == 'disconnect':
                    engine.disconnect()
                    response(cmd)
                elif action == 'discover':
                    response(cmd, engine.discover(p.get('model', '2450')))
                elif action == 'list_ports':
                    response(cmd, list_ports())
                elif action == 'shutdown':
                    engine.disconnect()
                    response(cmd)
                    return
                else: raise ValueError('未知命令')
            except Exception as exc:
                response(cmd, error=str(exc))
                if action == 'shutdown': return
            finally:
                if action in ('start', 'connect', 'disconnect', 'discover', 'list_ports'):
                    with state_lock: busy = False

    thread = threading.Thread(target=worker, daemon=False)
    thread.start()
    emit({'type': 'ready', 'protocol': 1, 'hardwareOnly': True, 'supportsFourWire': True, 'channels': CHANNELS})
    for line in sys.stdin:
        cmd = {}
        try:
            cmd = json.loads(line)
            action = cmd['action']
            if action in ('connect', 'start', 'validate', 'discover', 'list_ports'):
                require_hardware(cmd)
            with state_lock:
                if action in ('stop', 'shutdown'):
                    if active_cancel: active_cancel.set()
                if action in ('connect', 'start', 'validate', 'disconnect', 'discover', 'list_ports'):
                    if busy: raise RuntimeError('驱动正在执行任务')
                    if action in ('start', 'validate'):
                        engine.validate_scan(cmd['payload'])
                        if action == 'validate':
                            response(cmd)
                            continue
                    busy = True
                if action == 'start': active_cancel = threading.Event()
                commands.put((cmd, active_cancel))
            if action == 'shutdown': break
        except Exception as exc:
            response(cmd, error=str(exc))
    else:
        if active_cancel: active_cancel.set()
        commands.put(({'action': 'shutdown'}, active_cancel))
    thread.join()


if __name__ == '__main__':
    if sys.argv[1:] == ['--check-visa']:
        try:
            print(json.dumps(Engine.discover(), ensure_ascii=False))
        except Exception as exc:
            print(json.dumps({'visaReady': False, 'error': str(exc)}, ensure_ascii=False))
            sys.exit(2)
    elif sys.argv[1:] == ['--diagnostics']:
        import pyvisa
        import serial
        print(json.dumps({'frozen': bool(getattr(sys, 'frozen', False)), 'hardwareOnly': True,
                          'pyvisaVersion': pyvisa.__version__, 'pythonVersion': sys.version.split()[0],
                          'pyserialVersion': serial.VERSION, 'models': list(CHANNELS), 'channels': CHANNELS}))
    elif len(sys.argv) > 1:
        print('Unsupported driver arguments', file=sys.stderr)
        sys.exit(2)
    else:
        # The frozen Python runtime can ignore PYTHONIOENCODING on Windows.
        # Keep JSON Lines (including refusal messages) in sync with DriverClient.
        sys.stdin.reconfigure(encoding='utf-8')
        sys.stdout.reconfigure(encoding='utf-8')
        sys.stderr.reconfigure(encoding='utf-8')
        main()
