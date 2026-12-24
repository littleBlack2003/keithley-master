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
from instrument_profiles import PROFILES, Simulator2400, needs_readback, simulated_readback
from serial_transport import SerialTransport, list_ports, serial_settings


def output_is_off(value):
    token = value.strip()
    if token.casefold() == 'smu.off':
        return True
    try:
        return float(token) == 0.0
    except ValueError:
        return False


def voltages(settings):
    if not isinstance(settings.get('fourWire', False), bool):
        raise ValueError('fourWire 必须为布尔值')
    polarity = settings.get('polarity', 'normal')
    if polarity not in ('normal', 'reversed'):
        raise ValueError('接线极性须为 normal 或 reversed')
    simulated_polarity = settings.get('simulatedDevicePolarity')
    if simulated_polarity is not None and simulated_polarity not in ('normal', 'reversed'):
        raise ValueError('模拟器件极性无效')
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


class Simulator:
    idn = 'SIMULATION,MODEL 2450,DEMO,1.0'
    def __init__(self):
        self.output = False
        self.voltage = 0.0
        self.limit = 0.1
        self.photovoltaic = False
        self.readback = self.four_wire = False
        self.last_sample = None
        self.wiring_sign = 1
    def write(self, command):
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
        if command == '*IDN?': return self.idn
        if command == '*LANG?': return 'TSP'
        if command == 'print(smu.source.output)': return 'smu.ON' if self.output else 'smu.OFF'
        if command.startswith('print(smu.measure.sense == '):
            return '1' if self.four_wire == ('smu.SENSE_4WIRE' in command) else '0'
        if command == 'print(eventlog.getcount(eventlog.SEV_ERROR))': return '0'
        if command == 'print(smu.measure.read())':
            if self.readback:
                if not self.output: raise RuntimeError('2450 输出尚未开启')
                self.last_sample = simulated_readback(self)
                return str(self.last_sample[1])
            return str(max(-self.limit, min(self.limit, 0.02 * (self.voltage - 0.65))))
        if command == 'print(defbuffer1.sourcevalues[defbuffer1.endindex])': return str(self.last_sample[0])
        if command == 'print(smu.source.ilimit.tripped)': return 'smu.ON' if self.last_sample[2] else 'smu.OFF'
        raise ValueError(command)
    def close(self): pass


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

    @property
    def profile(self):
        return PROFILES[self.model]

    @staticmethod
    def discover():
        import pyvisa
        try:
            rm = pyvisa.ResourceManager('@ivi')
        except Exception as exc:
            raise RuntimeError('未能加载 64 位 VISA 驱动，请先安装 NI-VISA 及 USB 支持组件：' + str(exc)) from exc
        try:
            resources = rm.list_resources('USB?*::INSTR')
            matches = [address for address in resources if re.match(
                r'^USB\d+::(?:0x0?5e6|1510)::(?:0x2450|9296)::', address, re.IGNORECASE)]
            return {'addresses': matches, 'visaReady': True}
        finally:
            rm.close()

    def off(self):
        if self.instrument:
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

    def check_errors(self, context):
        self.profile.check_errors(self.instrument, context)

    def disconnect(self):
        if self.instrument:
            self.off()
            try:
                if self.model == '2400': self.instrument.write(':SYST:LOC')
            finally:
                self.instrument.close()
                self.instrument = None
        if self.rm:
            self.rm.close()
            self.rm = None

    def connect(self, address, simulation, model='2450', serial_config=None, transport=None):
        model = str(model)
        if model not in PROFILES: raise ValueError('仅支持 2400 和 2450')
        expected_transport = 'rs232' if model == '2400' else 'visa'
        if transport is not None and transport != expected_transport:
            raise ValueError('2400 使用 RS-232；2450 使用 VISA')
        config = serial_settings(address, serial_config) if model == '2400' and not simulation else None
        self.disconnect()
        self.model = model
        candidate = None
        try:
            if simulation:
                candidate = Simulator2400() if model == '2400' else Simulator()
            elif model == '2400':
                candidate = TracedInstrument(SerialTransport(address, config))
            else:
                import pyvisa
                self.rm = pyvisa.ResourceManager()
                candidate = self.rm.open_resource(address)
                candidate.timeout = 15000
                candidate.read_termination = '\n'
                candidate.write_termination = '\n'
                candidate = TracedInstrument(candidate)
            idn = candidate.query('*IDN?').strip()
            identity = idn.upper().split(',')
            if len(identity) < 2 or identity[1].strip() != 'MODEL ' + model or ('KEITHLEY' not in identity[0] and not simulation):
                raise RuntimeError('所选型号为 ' + model + '，仪器返回：' + idn)
            if model == '2450' and candidate.query('*LANG?').strip().upper() != 'TSP':
                raise RuntimeError('请在 2450 前面板将命令语言设置为 TSP 后重新连接')
            if model == '2400': candidate.write(':SYST:REM')
            self.instrument = candidate
            self.off()
            self.fault = False
            return {'idn': idn, 'simulation': simulation, 'model': model,
                    'transport': expected_transport, 'serial': config}
        except Exception:
            if candidate:
                candidate.close()
            self.instrument = None
            if self.rm:
                self.rm.close()
                self.rm = None
            raise

    def scan(self, settings, cancel, run_id):
        error = None
        output_off = False
        count = 0
        try:
            sweep = voltages(settings)
            if not self.instrument or self.fault:
                raise RuntimeError('请先连接仪器；故障后须重新连接')
            i = self.instrument
            readback = needs_readback(settings)
            if isinstance(i, (Simulator, Simulator2400)):
                i.photovoltaic = settings.get('photovoltaic', False)
                i.wiring_sign = -1 if settings.get('simulatedDevicePolarity') == 'reversed' else 1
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
                if count == 0: i.write(self.profile.on_command)
                self.check_errors('设置输出电压')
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
        pass  # Source-only simulation remains usable without PyVISA.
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
                    response(cmd, engine.connect(p.get('address', ''), bool(p.get('simulation')),
                                                p.get('model', '2450'), p.get('serial'), p.get('transport')))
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
                    response(cmd, engine.discover())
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
    emit({'type': 'ready', 'protocol': 1, 'supportsFourWire': True})
    for line in sys.stdin:
        cmd = {}
        try:
            cmd = json.loads(line)
            action = cmd['action']
            with state_lock:
                if action in ('stop', 'shutdown'):
                    if active_cancel: active_cancel.set()
                if action in ('connect', 'start', 'disconnect', 'discover', 'list_ports'):
                    if busy: raise RuntimeError('驱动正在执行任务')
                    if action == 'start':
                        voltages(cmd['payload'])
                        if not engine.instrument or engine.fault:
                            raise RuntimeError('请先连接仪器')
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
    if '--check-visa' in sys.argv:
        try:
            print(json.dumps(Engine.discover(), ensure_ascii=False))
        except Exception as exc:
            print(json.dumps({'visaReady': False, 'error': str(exc)}, ensure_ascii=False))
            sys.exit(2)
    elif '--diagnostics' in sys.argv:
        import pyvisa
        import serial
        print(json.dumps({'frozen': bool(getattr(sys, 'frozen', False)),
                          'pyvisaVersion': pyvisa.__version__, 'pythonVersion': sys.version.split()[0],
                          'pyserialVersion': serial.VERSION, 'models': list(PROFILES)}))
    else:
        main()
