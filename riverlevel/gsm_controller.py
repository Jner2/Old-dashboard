import re
import time
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

import serial
from serial.tools import list_ports


class GSMController:
    def __init__(self) -> None:
        self.ser: Optional[serial.Serial] = None
        self.port: Optional[str] = None
        self.baud: int = 9600
        self.lock = threading.RLock()
        self.logs: List[Dict[str, str]] = []
        self.max_logs = 1000
        self.monitoring = False
        self.monitor_thread: Optional[threading.Thread] = None
        self.status_cache: Dict[str, Any] = {
            'connected': False,
            'port': '',
            'baud': 9600,
            'connection_test': 'Not tested',
            'modem_responsive': False,
            'modem_status_text': 'Not tested',
            'at_raw': '',
            'signal_raw': '',
            'signal_text': 'Unknown',
            'signal_rssi': None,
            'signal_dbm': None,
            'signal_bars': 0,
            'network_raw': '',
            'network_text': 'Unknown',
            'network_registered': False,
            'network_roaming': False,
            'sim_raw': '',
            'sim_text': 'Unknown',
            'operator_raw': '',
            'operator_name': 'Unknown',
            'imei_raw': '',
            'imei': 'Unknown',
            'last_updated': 'Never',
            'monitoring': False,
        }

    def _now(self) -> str:
        return datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    def _log(self, direction: str, content: str) -> None:
        self.logs.append({
            'time': self._now(),
            'direction': direction,
            'content': content,
        })
        if len(self.logs) > self.max_logs:
            self.logs = self.logs[-self.max_logs:]

    def clear_logs(self) -> None:
        with self.lock:
            self.logs.clear()
            self._log('INFO', 'Log cleared')

    def get_logs(self) -> List[Dict[str, str]]:
        with self.lock:
            return list(self.logs)

    def list_serial_ports(self) -> List[Dict[str, str]]:
        ports = []
        for port in list_ports.comports():
            ports.append({
                'device': port.device,
                'description': port.description or '',
                'hwid': port.hwid or '',
            })
        ports.sort(key=lambda x: x['device'])
        return ports

    def auto_detect_port(self) -> Optional[str]:
        candidates = []
        for port in self.list_serial_ports():
            dev = port['device']
            desc = (port['description'] or '').lower()
            if dev.startswith('/dev/ttyUSB') or dev.startswith('/dev/ttyACM'):
                candidates.append(dev)
            elif 'usb' in desc or 'serial' in desc or 'uart' in desc:
                candidates.append(dev)
        return candidates[0] if candidates else None

    def _reset_runtime_status(self, connection_text: str = 'Disconnected') -> None:
        self.status_cache.update({
            'connected': False,
            'port': '',
            'connection_test': connection_text,
            'modem_responsive': False,
            'modem_status_text': 'Not connected',
            'at_raw': '',
            'signal_raw': '',
            'signal_text': 'Unknown',
            'signal_rssi': None,
            'signal_dbm': None,
            'signal_bars': 0,
            'network_raw': '',
            'network_text': 'Unknown',
            'network_registered': False,
            'network_roaming': False,
            'sim_raw': '',
            'sim_text': 'Unknown',
            'operator_raw': '',
            'operator_name': 'Unknown',
            'imei_raw': '',
            'imei': 'Unknown',
            'last_updated': self._now(),
            'monitoring': self.monitoring,
        })

    def connect(self, port: Optional[str] = None, baud: int = 9600) -> Dict[str, Any]:
        with self.lock:
            if self.ser and self.ser.is_open:
                return {'ok': True, 'message': f'Already connected to {self.port}', 'port': self.port}

            selected_port = (port or '').strip() or self.auto_detect_port()
            if not selected_port:
                return {'ok': False, 'message': 'No serial port detected. Choose a port manually.'}

            try:
                self.ser = serial.Serial(
                    port=selected_port,
                    baudrate=baud,
                    timeout=0.2,
                    write_timeout=1,
                    bytesize=serial.EIGHTBITS,
                    parity=serial.PARITY_NONE,
                    stopbits=serial.STOPBITS_ONE,
                )
                time.sleep(0.6)
                self.port = selected_port
                self.baud = baud
                self.status_cache['connected'] = True
                self.status_cache['port'] = selected_port
                self.status_cache['baud'] = baud
                self._log('INFO', f'Connected to {selected_port} @ {baud} baud')

                at_result = self.send_at('AT', timeout=3.0)
                at_raw = at_result.get('response', '')
                modem_ok = at_result.get('ok', False) and ('OK' in at_raw)
                self.status_cache['modem_responsive'] = modem_ok
                self.status_cache['modem_status_text'] = 'AT OK' if modem_ok else 'No AT OK response'
                self.status_cache['at_raw'] = at_raw
                self.status_cache['connection_test'] = 'Connected - AT OK' if modem_ok else 'Connected - no AT OK response'
                self.status_cache['last_updated'] = self._now()

                return {
                    'ok': True,
                    'message': f'Connected to {selected_port}',
                    'port': selected_port,
                    'baud': baud,
                    'modem_responsive': modem_ok,
                }
            except Exception as exc:
                self.ser = None
                self.port = None
                self._reset_runtime_status(connection_text=f'Connect failed: {exc}')
                self._log('ERROR', f'Connect failed on {selected_port}: {exc}')
                return {'ok': False, 'message': str(exc)}

    def disconnect(self) -> Dict[str, Any]:
        with self.lock:
            try:
                if self.ser and self.ser.is_open:
                    p = self.port or ''
                    self.ser.close()
                    self._log('INFO', f'Disconnected from {p}')
                self.ser = None
                self.port = None
                self._reset_runtime_status(connection_text='Disconnected')
                return {'ok': True, 'message': 'Disconnected'}
            except Exception as exc:
                self._log('ERROR', f'Disconnect failed: {exc}')
                return {'ok': False, 'message': str(exc)}

    def is_connected(self) -> bool:
        return bool(self.ser and self.ser.is_open)

    def _ensure_connected(self) -> None:
        if not self.is_connected():
            raise RuntimeError('GSM modem is not connected')

    def _read_response(self, total_timeout: float = 4.0, silence_timeout: float = 0.6) -> str:
        self._ensure_connected()
        deadline = time.time() + total_timeout
        last_data = time.time()
        chunks: List[bytes] = []

        while time.time() < deadline:
            waiting = self.ser.in_waiting if self.ser else 0
            if waiting:
                data = self.ser.read(waiting)
                if data:
                    chunks.append(data)
                    last_data = time.time()
                    decoded = b''.join(chunks).decode(errors='ignore')
                    if any(token in decoded for token in ['\r\nOK\r\n', '\r\nERROR\r\n', '> ']):
                        time.sleep(0.15)
                continue

            if chunks and (time.time() - last_data) > silence_timeout:
                break
            time.sleep(0.05)

        return b''.join(chunks).decode(errors='ignore').strip()

    def send_at(self, command: str, timeout: float = 4.0, log_command: bool = True) -> Dict[str, Any]:
        with self.lock:
            self._ensure_connected()
            cmd = command.strip()
            if not cmd:
                raise ValueError('AT command is empty')

            try:
                assert self.ser is not None
                self.ser.reset_input_buffer()
                self.ser.reset_output_buffer()
                if log_command:
                    self._log('TX', cmd)
                self.ser.write((cmd + '\r').encode())
                self.ser.flush()
                response = self._read_response(total_timeout=timeout)
                self._log('RX', response or '<no response>')
                return {'ok': True, 'command': cmd, 'response': response}
            except Exception as exc:
                self._log('ERROR', f'AT command failed [{cmd}]: {exc}')
                return {'ok': False, 'command': cmd, 'response': str(exc)}

    def send_sms(self, number: str, message: str) -> Dict[str, Any]:
        with self.lock:
            self._ensure_connected()
            number = number.strip()
            if not number:
                return {'ok': False, 'message': 'Recipient number is required'}
            if not message.strip():
                return {'ok': False, 'message': 'Message body is required'}

            try:
                self.send_at('AT+CMGF=1')
                assert self.ser is not None
                cmd = f'AT+CMGS="{number}"'
                self._log('TX', cmd)
                self.ser.reset_input_buffer()
                self.ser.write((cmd + '\r').encode())
                self.ser.flush()
                prompt = self._read_response(total_timeout=5.0)
                self._log('RX', prompt or '<no prompt>')
                if '>' not in prompt:
                    return {'ok': False, 'message': f'No SMS prompt from modem. Raw response: {prompt}'}

                self._log('TX', message)
                self.ser.write(message.encode() + b'\x1A')
                self.ser.flush()
                final_resp = self._read_response(total_timeout=20.0, silence_timeout=1.5)
                self._log('RX', final_resp or '<no response>')
                if 'OK' in final_resp:
                    return {'ok': True, 'message': 'SMS sent', 'response': final_resp}
                return {'ok': False, 'message': final_resp or 'SMS send failed'}
            except Exception as exc:
                self._log('ERROR', f'SMS send failed: {exc}')
                return {'ok': False, 'message': str(exc)}

    def read_sms(self) -> Dict[str, Any]:
        with self.lock:
            self._ensure_connected()
            try:
                self.send_at('AT+CMGF=1')
                result = self.send_at('AT+CMGL="ALL"', timeout=8.0)
                raw = result.get('response', '')
                messages = self._parse_cmgl(raw)
                return {'ok': True, 'messages': messages, 'raw': raw}
            except Exception as exc:
                self._log('ERROR', f'SMS read failed: {exc}')
                return {'ok': False, 'message': str(exc), 'messages': []}

    def delete_sms(self, index: int) -> Dict[str, Any]:
        with self.lock:
            self._ensure_connected()
            result = self.send_at(f'AT+CMGD={index}', timeout=6.0)
            ok = result.get('ok', False) and 'OK' in result.get('response', '')
            return {'ok': ok, 'message': result.get('response', '') or ('Deleted' if ok else 'Delete failed')}

    def delete_all_sms(self) -> Dict[str, Any]:
        with self.lock:
            self._ensure_connected()
            result = self.send_at('AT+CMGDA="DEL ALL"', timeout=10.0)
            ok = result.get('ok', False) and 'OK' in result.get('response', '')
            return {'ok': ok, 'message': result.get('response', '') or ('All SMS deleted' if ok else 'Delete all failed')}

    def refresh_status(self) -> Dict[str, Any]:
        with self.lock:
            if not self.is_connected():
                self._reset_runtime_status(connection_text='Disconnected')
                return dict(self.status_cache)

            at_resp = self.send_at('AT', timeout=3.0)
            csq_resp = self.send_at('AT+CSQ', timeout=3.0)
            creg_resp = self.send_at('AT+CREG?', timeout=3.0)
            cpin_resp = self.send_at('AT+CPIN?', timeout=3.0)
            cops_resp = self.send_at('AT+COPS?', timeout=4.0)
            imei_resp = self.send_at('AT+GSN', timeout=3.0)

            self.status_cache.update(self._parse_status(
                at_resp.get('response', ''),
                csq_resp.get('response', ''),
                creg_resp.get('response', ''),
                cpin_resp.get('response', ''),
                cops_resp.get('response', ''),
                imei_resp.get('response', ''),
            ))
            self.status_cache['connected'] = True
            self.status_cache['port'] = self.port or ''
            self.status_cache['baud'] = self.baud
            self.status_cache['last_updated'] = self._now()
            return dict(self.status_cache)

    def get_status(self) -> Dict[str, Any]:
        with self.lock:
            data = dict(self.status_cache)
            data['connected'] = self.is_connected()
            data['port'] = self.port or ''
            data['baud'] = self.baud
            return data

    def _parse_cmgl(self, raw: str) -> List[Dict[str, str]]:
        messages: List[Dict[str, str]] = []
        if not raw:
            return messages
        lines = [line.strip() for line in raw.splitlines() if line.strip()]
        i = 0
        while i < len(lines):
            line = lines[i]
            if line.startswith('+CMGL:'):
                header = line
                body = lines[i + 1] if i + 1 < len(lines) and not lines[i + 1].startswith('+CMGL:') else ''
                parts = [p.strip().strip('"') for p in header.replace('+CMGL:', '', 1).split(',')]
                index = parts[0] if len(parts) > 0 else ''
                status = parts[1] if len(parts) > 1 else ''
                sender = parts[2] if len(parts) > 2 else ''
                date = f'{parts[4]} {parts[5]}' if len(parts) > 5 else ''
                messages.append({
                    'index': index,
                    'status': status,
                    'sender': sender,
                    'date': date,
                    'body': body,
                })
                i += 2
                continue
            i += 1
        return messages

    def _parse_status(
        self,
        at_raw: str,
        csq_raw: str,
        creg_raw: str,
        cpin_raw: str,
        cops_raw: str,
        imei_raw: str,
    ) -> Dict[str, Any]:
        signal_rssi = None
        signal_dbm = None
        signal_bars = 0
        signal_text = 'Unknown'
        match = re.search(r'\+CSQ:\s*(\d+),(\d+)', csq_raw)
        if match:
            rssi = int(match.group(1))
            signal_rssi = rssi
            if rssi == 99:
                signal_text = 'Unknown'
                signal_bars = 0
            else:
                signal_dbm = -113 + (2 * rssi)
                if rssi <= 5:
                    signal_text = 'Very weak'
                    signal_bars = 1
                elif rssi <= 11:
                    signal_text = 'Weak'
                    signal_bars = 2
                elif rssi <= 17:
                    signal_text = 'Fair'
                    signal_bars = 3
                elif rssi <= 24:
                    signal_text = 'Good'
                    signal_bars = 4
                else:
                    signal_text = 'Excellent'
                    signal_bars = 5

        net_text = 'Unknown'
        net_registered = False
        net_roaming = False
        match = re.search(r'\+CREG:\s*\d+,\s*(\d+)', creg_raw)
        if match:
            stat = int(match.group(1))
            mapping = {
                0: 'Not registered',
                1: 'Registered (home)',
                2: 'Searching',
                3: 'Registration denied',
                4: 'Unknown',
                5: 'Registered (roaming)',
            }
            net_text = mapping.get(stat, f'Unknown ({stat})')
            net_registered = stat in (1, 5)
            net_roaming = stat == 5

        sim_text = 'Unknown'
        match = re.search(r'\+CPIN:\s*([^\r\n]+)', cpin_raw)
        if match:
            sim_text = match.group(1).strip()

        operator_name = 'Unknown'
        match = re.search(r'\+COPS:\s*\d+,\d+,"([^"]+)"', cops_raw)
        if match:
            operator_name = match.group(1).strip()

        imei = 'Unknown'
        for line in imei_raw.splitlines():
            line = line.strip()
            if line.isdigit() and len(line) >= 14:
                imei = line
                break

        modem_responsive = 'OK' in at_raw
        connection_test = 'Connected - AT OK' if modem_responsive else ('Connected - invalid AT response' if at_raw else 'Connected - no AT response')
        modem_status_text = 'AT OK' if modem_responsive else 'No AT OK response'

        return {
            'connection_test': connection_test,
            'modem_responsive': modem_responsive,
            'modem_status_text': modem_status_text,
            'at_raw': at_raw,
            'signal_raw': csq_raw,
            'signal_text': signal_text,
            'signal_rssi': signal_rssi,
            'signal_dbm': signal_dbm,
            'signal_bars': signal_bars,
            'network_raw': creg_raw,
            'network_text': net_text,
            'network_registered': net_registered,
            'network_roaming': net_roaming,
            'sim_raw': cpin_raw,
            'sim_text': sim_text,
            'operator_raw': cops_raw,
            'operator_name': operator_name,
            'imei_raw': imei_raw,
            'imei': imei,
        }
