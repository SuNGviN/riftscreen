# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Diagnostic build (1.3.2): writes the statistics of every second to a CSV file.

Only active in the diagnostic build (a diag.flag file next to RiftScreen.exe, or
RIFTSCREEN_DIAG=1). Each stopped server also leaves a summary: worst values per stage,
frame-rate dips and which stage held them back. No screen content, PIN or password is written.
"""
import csv
import datetime
import logging
import os
import platform
import sys
import time
from pathlib import Path

log = logging.getLogger('riftscreen')
events = log      # 'riftscreen': the window's journal listens to it

COLUMNS = [
    'time', 'device', 'mode', 'codec', 'device_hz', 'target_fps', 'display_hz',
    'grab_fps', 'grab_ms', 'grab_api', 'changed_fps', 'enc_ms', 'enc_pending',
    'sent_fps', 'mbps',
    'shown_fps', 'client_mbps', 'decode_ms', 'video_in_fps', 'video_shown_fps',
    'skipped', 'errors', 'queue', 'sw_decoder', 'h264',
    'dip', 'bottleneck',
]
DIP_SHARE = 0.7        # a second counts as a dip below 70 % of the target...
BUSY_SHARE = 0.7       # ...when the screen changed at least this much (a still screen is no dip)
DIP_LOG_EVERY = 10.0   # at most one journal line per device in this many seconds


def flag_file(app_dir):
    return Path(app_dir) / 'diag.flag'


def enabled(app_dir):
    return os.environ.get('RIFTSCREEN_DIAG') == '1' or flag_file(app_dir).exists()


def system_info(provider=None):
    info = {'riftscreen': '', 'windows': platform.platform(), 'python': sys.version.split()[0]}
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as k:
            info['cpu'] = winreg.QueryValueEx(k, 'ProcessorNameString')[0].strip()
    except Exception:
        info['cpu'] = platform.processor() or '?'
    try:
        import ctypes
        import win32 as w
        names, i = [], 0
        while i < 16:
            dd = w.DISPLAY_DEVICEW()
            dd.cb = ctypes.sizeof(dd)
            if not w.EnumDisplayDevicesW(None, i, ctypes.byref(dd), 0):
                break
            i += 1
            if dd.DeviceString and dd.DeviceString not in names:
                names.append(dd.DeviceString)
        info['gpu'] = ', '.join(names) or '?'
    except Exception:
        info['gpu'] = '?'
    try:
        mons = provider.list_monitors() if provider is not None else []
        info['monitors'] = '; '.join(f'{m.device} {m.width}x{m.height}' + (' virtual' if getattr(m, 'virtual', False) else '')
                                     for m in mons)
    except Exception:
        info['monitors'] = '?'
    return info


def bottleneck(row):
    """Which stage most likely held a second back: capture, encoder, network or device."""
    target = row['target_fps'] or 60
    period_ms = 1000.0 / target
    # DXGI hands out a frame only when the screen changed: few captured frames can simply mean the
    # programs on the PC drew few. Capture is to blame when it is slow, or when GDI falls behind.
    if row['grab_ms'] > period_ms * 0.8 or (row['grab_api'] == 'GDI' and row['grab_fps'] < target * 0.8):
        return 'capture'
    if row['enc_ms'] > period_ms * 0.8 or row['enc_pending'] > 2:
        return 'encoder'
    if row['changed_fps'] and row['sent_fps'] < row['changed_fps'] * 0.85:
        return 'network'
    if row['shown_fps'] is not None and row['sent_fps'] and row['shown_fps'] < row['sent_fps'] * 0.85:
        return 'device'
    if row['queue'] or row['skipped']:
        return 'device'
    return 'unclear'


class Recorder:
    def __init__(self, folder, provider=None, version='', mode=''):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
        self.path = self.folder / f'stats-{stamp}.csv'
        self.summary_path = self.folder / f'stats-{stamp}-summary.txt'
        self.t0 = time.time()
        self.rows = []
        self.last_dip_log = {}
        self.info = system_info(provider)
        self.info['riftscreen'] = version
        self.info['mode'] = mode
        self.clients = {}
        self._file = open(self.path, 'w', newline='', encoding='utf-8-sig')
        for k, v in self.info.items():
            self._file.write(f'# {k}: {v}\n')
        self._csv = csv.DictWriter(self._file, COLUMNS, extrasaction='ignore')
        self._csv.writeheader()
        self._file.flush()
        events.info('Diagnostics: writing statistics to %s', self.path,
                     extra={'ev': 'diag_start', 'p': {'file': self.path.name, 'folder': str(self.folder)}})

    def client(self, device, ua):
        if device not in self.clients:
            self.clients[device] = ua
            self._file.write(f'# device {device}: {ua}\n')
            self._file.flush()

    def record(self, device, server, client):
        """One second of one viewer. server: the stats sent to the device; client: what it reported."""
        c = client or {}
        row = {
            'time': datetime.datetime.now().strftime('%H:%M:%S'), 'device': device,
            'mode': server.get('mode', ''), 'codec': server.get('codec', ''),
            'device_hz': server.get('deviceHz', 0), 'target_fps': server.get('targetFps', 0),
            'display_hz': server.get('displayHz', 0),
            'grab_fps': server.get('grabFps', 0), 'grab_ms': server.get('grabMs', 0),
            'grab_api': server.get('grabApi', ''), 'changed_fps': server.get('changeFps', 0),
            'enc_ms': server.get('encMs', 0), 'enc_pending': server.get('encPending', 0),
            'sent_fps': server.get('sentFps', 0), 'mbps': server.get('mbps', 0),
            'shown_fps': _num(c.get('fps')), 'client_mbps': _num(c.get('mbps')),
            'decode_ms': _num(c.get('vdec') if server.get('mode') == 'video' and c.get('vdec') is not None
                              else c.get('decode')),
            'video_in_fps': _num(c.get('vin')),
            'video_shown_fps': _num(c.get('vshown')), 'skipped': _num(c.get('skipped')) or 0,
            'errors': _num(c.get('errors')) or 0, 'queue': _num(c.get('queue')) or 0,
            'sw_decoder': 1 if c.get('sw') else 0, 'h264': c.get('h264', ''),
        }
        target = row['target_fps'] or 0
        shown = row['shown_fps'] if row['shown_fps'] is not None else row['sent_fps']
        dip = bool(target and row['changed_fps'] >= target * BUSY_SHARE and shown < target * DIP_SHARE)
        row['dip'] = 1 if dip else 0
        row['bottleneck'] = bottleneck(row) if dip else ''
        self.rows.append(row)
        try:
            self._csv.writerow(row)
            self._file.flush()
        except OSError:
            pass
        now = time.monotonic()
        if dip and now - self.last_dip_log.get(device, -1e9) >= DIP_LOG_EVERY:
            self.last_dip_log[device] = now
            events.warning('Diagnostics: dip to %s fps on %s (capture %s ms, encoder %s ms, %s Mbit/s; likely: %s)',
                           round(shown), device, row['grab_ms'], row['enc_ms'], row['mbps'], row['bottleneck'],
                           extra={'ev': 'diag_dip', 'p': {'fps': round(shown), 'ip': device, 'grab': row['grab_ms'],
                                                          'enc': row['enc_ms'], 'mbps': row['mbps'],
                                                          'why': row['bottleneck']}})

    def close(self):
        try:
            self._file.close()
        except OSError:
            pass
        try:
            self.summary_path.write_text(summary(self.rows, self.info, time.time() - self.t0, self.clients),
                                         encoding='utf-8')
        except OSError:
            log.exception('diagnostics summary')
            return
        events.info('Diagnostics: summary written to %s', self.summary_path,
                    extra={'ev': 'diag_done', 'p': {'file': self.summary_path.name}})


def _num(v):
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def _stats(values, worst_high):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    n = len(vals)
    worst = vals[min(n - 1, int(n * 0.95))] if worst_high else vals[int(n * 0.05)]
    return vals[0], sum(vals) / n, worst, vals[-1]


def summary(rows, info, seconds, clients=None):
    out = ['RiftScreen diagnostics summary', '=' * 30]
    for k, v in info.items():
        out.append(f'{k}: {v}')
    for dev, ua in (clients or {}).items():
        out.append(f'device {dev}: {ua}')
    out.append(f'recorded: {int(seconds // 60)} min {int(seconds % 60)} s, {len(rows)} device-seconds')
    for device in sorted({r['device'] for r in rows}):
        rs = [r for r in rows if r['device'] == device]
        busy = [r for r in rs if r['target_fps'] and r['changed_fps'] >= r['target_fps'] * BUSY_SHARE]
        out += ['', f'--- {device} ---',
                f'device screen: {max(r["device_hz"] for r in rs)} Hz, target: {max(r["target_fps"] for r in rs)} fps',
                f'seconds: {len(rs)} (moving picture: {len(busy)}; H.264: {sum(r["mode"] == "video" for r in rs)}, '
                f'JPEG: {sum(r["mode"] != "video" for r in rs)})',
                f'capture api: {", ".join(sorted({r["grab_api"] for r in rs if r["grab_api"]})) or "?"}',
                '', f'{"while the picture moves":28} {"min":>8} {"avg":>8} {"worst 5%":>9} {"max":>8}']
        for name, key, high in (('shown on device, fps', 'shown_fps', False), ('sent by PC, fps', 'sent_fps', False),
                                ('captured, fps', 'grab_fps', False), ('capture, ms', 'grab_ms', True),
                                ('encoding, ms', 'enc_ms', True), ('decoding, ms', 'decode_ms', True),
                                ('network, Mbit/s', 'mbps', True)):
            s = _stats([r[key] for r in busy], high)
            if s:
                out.append(f'{name:28} {s[0]:8.1f} {s[1]:8.1f} {s[2]:9.1f} {s[3]:8.1f}')
            else:
                out.append(f'{name:28} {"—":>8}')
        dips = [r for r in rs if r['dip']]
        out.append('')
        out.append(f'dips below {int(DIP_SHARE * 100)} % of the target: {len(dips)} s'
                   + (f' ({100 * len(dips) / len(busy):.0f} % of the moving seconds)' if busy else ''))
        if dips:
            counts = {}
            for r in dips:
                counts[r['bottleneck']] = counts.get(r['bottleneck'], 0) + 1
            out.append('likely held back by: ' + ', '.join(f'{k} {v} s' for k, v in
                                                          sorted(counts.items(), key=lambda kv: -kv[1])))
        states = list(dict.fromkeys(r['h264'] for r in rs if r.get('h264')))   # in order, each once
        words = {'yes': 'yes',
                 'no (http)': 'NO — the page was opened over plain http; press "Smooth video…" on the device '
                              '(https link) to get H.264',
                 'no (browser)': 'no — this browser cannot decode H.264'}
        for state in states:
            n = sum(r.get('h264') == state for r in rs)
            out.append(f'H.264 on the device: {words.get(state, state)}' + (f' ({n} s)' if len(states) > 1 else ''))
        errs = sum(r['errors'] or 0 for r in rs[-1:])
        skipped = sum(r['skipped'] or 0 for r in rs)
        out.append(f'decoder errors: {errs}, skipped frames: {skipped}, software decoder: '
                   f'{"yes" if any(r["sw_decoder"] for r in rs) else "no"}')
    out += ['', 'Stages: capture = taking the picture on the PC; encoder = H.264/JPEG compression;',
            'network = the PC could not send as fast as the picture changed (Wi-Fi, LAN);',
            'device = the device received frames but did not show them all (decoder, browser).']
    return '\n'.join(out) + '\n'
