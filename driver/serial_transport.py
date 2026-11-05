# SPDX-FileCopyrightText: 2026 littleBlack2003
# SPDX-License-Identifier: Apache-2.0

"""RS-232 ASCII transport for a user-selected 2400 port. No port probing."""
import re

TERMINATORS = {'CR': b'\r', 'LF': b'\n', 'CRLF': b'\r\n', 'LFCR': b'\n\r'}
BAUD_RATES = (300, 600, 1200, 2400, 4800, 9600, 19200, 38400, 57600)


def serial_settings(port, settings=None):
    source = settings or {}
    config = {'port': str(port).strip().upper(), 'baudRate': int(source.get('baudRate', 9600)),
              'dataBits': int(source.get('dataBits', 8)), 'parity': str(source.get('parity', 'N')).upper(),
              'stopBits': int(source.get('stopBits', 1)), 'flowControl': str(source.get('flowControl', 'none')).lower(),
              'terminator': str(source.get('terminator', 'CR')).upper()}
    if not re.fullmatch(r'COM[1-9]\d*', config['port']):
        raise ValueError('请选择或输入串口号，例如 COM7')
    if config['baudRate'] not in BAUD_RATES or config['dataBits'] not in (7, 8) or config['parity'] not in ('N', 'E', 'O'):
        raise ValueError('2400 串口参数无效：检查波特率、数据位及校验位')
    if config['dataBits'] == 7 and config['parity'] == 'N':
        raise ValueError('2400 使用 7 数据位时须选择奇校验或偶校验；无校验须使用 8 数据位')
    if config['stopBits'] != 1 or config['flowControl'] not in ('none', 'xonxoff') or config['terminator'] not in TERMINATORS:
        raise ValueError('2400 使用 1 个停止位，流控为无或 XON/XOFF，结束符为 CR/LF/CRLF/LFCR')
    return config


def list_ports():
    from serial.tools import list_ports as ports
    return {'ports': [{'port': p.device, 'description': p.description} for p in sorted(ports.comports())]}


class SerialTransport:
    def __init__(self, port, settings=None):
        import serial
        self.config = serial_settings(port, settings)
        self.terminator = TERMINATORS[self.config['terminator']]
        self.port = serial.Serial(port=None, baudrate=self.config['baudRate'], bytesize=self.config['dataBits'],
                                  parity=self.config['parity'], stopbits=self.config['stopBits'],
                                  timeout=15, write_timeout=3, xonxoff=self.config['flowControl'] == 'xonxoff',
                                  rtscts=False, dsrdtr=False)
        # 2400 does not use DTR/RTS handshaking. Do not pulse other control lines.
        self.port.dtr = False
        self.port.rts = False
        self.port.port = self.config['port']
        try:
            self.port.open()
            self.port.reset_input_buffer()
        except Exception:
            self.port.close()
            raise

    def write(self, command):
        # The 2400 executes incoming RS-232 commands on CR. The configurable
        # terminator applies to replies sent by the instrument (manual §14).
        data = command.encode('ascii') + b'\r'
        count = self.port.write(data)
        if count != len(data):
            raise IOError('RS-232 指令未完整发送')

    def query(self, command):
        self.write(command)
        raw = self.port.read_until(self.terminator, size=16384)
        if not raw.endswith(self.terminator):
            raise TimeoutError('RS-232 响应超时或结束符不匹配；检查串口、波特率、校验和结束符。部分响应：' + repr(raw[:120]))
        try:
            return raw[:-len(self.terminator)].decode('ascii').strip()
        except UnicodeDecodeError as exc:
            raise IOError('RS-232 返回乱码；请检查波特率、数据位和校验位') from exc

    def close(self):
        self.port.close()
