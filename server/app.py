# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""RiftScreen — the program window.

    RiftScreen.exe            (portable build)
    pythonw app.py            (from source)
    python app.py --demo      (test pattern, works on any OS)
    python app.py --browser   (open the window in Edge/Chrome app mode instead of WebView2)

The window is an HTML page (web/ui.html) served on 127.0.0.1 only and shown in a
WebView2 window (pywebview). Without pywebview it opens in Edge's app mode.
Settings, PIN and the HTTPS certificate live in the data folder next to the program.
"""
import collections
import ctypes
import json
import logging
import logging.handlers
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import win32

FROZEN = getattr(sys, 'frozen', False)
APP_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent
# diagnostic build (not released): a diag.flag file next to the program, or --diag
DIAG = '--diag' in sys.argv or os.environ.get('RIFTSCREEN_DIAG') == '1' or (APP_DIR / 'diag.flag').exists()
DEMO = '--demo' in sys.argv
FORCE_BROWSER = '--browser' in sys.argv
NO_WINDOW = '--no-window' in sys.argv       # tests: only the control server
log = logging.getLogger('riftscreen.app')
file_log = logging.getLogger('riftscreen.events')   # only the log file listens to it
file_log.propagate = False

DEFAULTS = {
    'port': 8765, 'https_port': 8766, 'pin': '', 'video': True, 'allow_input': True,
    'auto_display': True, 'fps': 'auto', 'autostart': True, 'monitor': 'auto', 'encoder': 'auto',
    'lang': 'en', 'check_updates': True, 'update_skip': '', 'capture': 'auto',
    'fps_rev': 2,
}
FPS_CHOICES = ('auto', 144, 120, 90, 60, 45, 30)
RELEASES_URL = 'https://github.com/SuNGviN/riftscreen/releases/latest'
LATEST_API = 'https://api.github.com/repos/SuNGviN/riftscreen/releases/latest'


def parse_version(text):
    """'v1.2.4' or '1.2.4' -> (1, 2, 4); None if it isn't a version."""
    parts = str(text).strip().lstrip('vV').split('.')
    try:
        nums = tuple(int(p) for p in parts)
    except ValueError:
        return None
    return nums if 1 <= len(nums) <= 4 else None


def fake_update_arg():
    """--fake-update 1.2.5: pretend that version is on GitHub (to see the notice)."""
    if '--fake-update' in sys.argv:
        i = sys.argv.index('--fake-update')
        return sys.argv[i + 1] if i + 1 < len(sys.argv) else '9.9.9'
    return None
LANGS = ('en', 'ru', 'zh', 'de', 'fr', 'it', 'ja', 'hi', 'es')


def short_name(device):
    """\\\\.\\DISPLAY5 -> DISPLAY5"""
    return device.replace('\\\\.\\', '')


def portable_data_dir():
    if (APP_DIR / 'unins000.exe').exists():     # installed with the installer: per-user settings
        base = Path(os.environ.get('APPDATA') or Path.home()) / 'RiftScreen'
        base.mkdir(parents=True, exist_ok=True)
        return base
    folder = APP_DIR / 'data'
    try:
        folder.mkdir(exist_ok=True)
        probe = folder / '.write-test'
        probe.write_text('ok')
        probe.unlink()
        return folder
    except OSError:                     # e.g. unpacked into Program Files
        base = Path(os.environ.get('APPDATA') or Path.home()) / 'RiftScreen'
        base.mkdir(parents=True, exist_ok=True)
        return base


class Settings(dict):
    def __init__(self, path):
        super().__init__(DEFAULTS)
        self.path = path
        self.fresh = not path.exists()          # first run for this user
        try:
            saved = json.loads(path.read_text('utf-8'))
            self.update({k: v for k, v in saved.items() if k in DEFAULTS})
            if saved.get('fps_rev', 1) < 2:
                # before 1.3 every settings file held 60 (the default then): it becomes Auto.
                # 30 and 45 were chosen on purpose and stay.
                if saved.get('fps') in (60, '60', None):
                    self['fps'] = 'auto'
                self['fps_rev'] = 2
        except (OSError, ValueError, AttributeError):
            pass
        if self.get('fps') not in FPS_CHOICES:
            self['fps'] = 'auto'
        if self.get('lang') not in LANGS:
            self['lang'] = 'en'
        self['pin'] = str(self.get('pin') or '').strip()
        if not self['pin']:
            self['pin'] = f'{secrets.randbelow(10 ** 6):06d}'   # stays the same between runs
            self.save()

    def save(self):
        try:
            self.path.write_text(json.dumps(dict(self), ensure_ascii=False, indent=2), 'utf-8')
        except OSError as exc:
            log.warning('could not save settings: %s', exc)


# --------------------------------------------------------------------------
class LogBook(logging.Handler):
    """Keeps the last lines for the window. Lines logged with event() carry a key
    and params, so the window can show them in its language."""

    def __init__(self, size=400):
        super().__init__(logging.INFO)
        self.lines = collections.deque(maxlen=size)
        self.next_id = 1
        self.mutex = threading.Lock()   # not "lock": logging.Handler uses that name

    def add(self, key, text, params=None, level='info'):
        if key:                         # keyed lines are not logging records: write them to the file too
            file_log.log(logging.WARNING if level == 'warn' else logging.INFO, '%s', text)
        with self.mutex:
            self.lines.append({'id': self.next_id, 't': time.strftime('%H:%M'), 'k': key,
                               'p': params or {}, 'text': text, 'lv': level})
            self.next_id += 1

    def emit(self, record):
        try:
            if record.name.startswith('aiohttp') and record.levelno < logging.WARNING:
                return
            level = 'warn' if record.levelno >= logging.WARNING else 'info'
            key = 'ev_' + record.ev if hasattr(record, 'ev') else None
            text = record.getMessage()
            if record.exc_info and record.exc_info[1] is not None:
                text += f' ({record.exc_info[1]})'
            self.add(key, text, getattr(record, 'p', None), level)
        except Exception:
            pass

    def since(self, last_id):
        with self.mutex:
            return [line for line in self.lines if line['id'] > last_id]


# --------------------------------------------------------------------------
class ServerRunner(threading.Thread):
    """Runs the RiftScreen server (its own asyncio loop) in a background thread."""

    def __init__(self, app, monitor_keys):
        super().__init__(name='server', daemon=True)
        import riftscreen as rs
        self.rs = rs
        self.app = app
        s = app.settings
        monitor = s['monitor'] if s['monitor'] in monitor_keys else 'auto'
        argv = ['--port', str(s['port']), '--https-port', str(s['https_port']),
                '--fps', str(s['fps']), '--monitor', monitor, '--encoder', s['encoder'],
                '--video', 'auto' if s['video'] else 'off', '--no-qr', '--lang', s['lang'],
                '--capture', 'gdi' if s['capture'] == 'gdi' else 'auto']
        if not s['allow_input']:
            argv.append('--view-only')
        if not s['auto_display']:
            argv.append('--keep-display')
        if DEMO:
            argv.append('--demo')
        if DIAG:
            argv += ['--diag', str(app.data_dir / 'stats')]
        self.args = rs.parse_args(argv)
        self.pin = s['pin']
        self.provider = None
        self.server = None
        self.prepared = None
        self.detach = True
        self._stop_early = False

    def run(self):
        rs = self.rs
        try:
            self.provider = rs.create_provider(self.args)
            self.prepared = rs.prepare(self.args, self.provider, pin=self.pin)
            self.server = self.prepared.server
            self.server.on_lang = self.app.lang_from_client
            for key, text, params in self.prepared.notes:
                self.app.book.add('ev_' + key, text, params)
            if self._stop_early:
                self.server.request_stop()
            self.app.on_started(self)
            rs.run_blocking(self.server, self.prepared.ssl_ctx, console=False)
        except OSError as exc:
            self.app.on_error('errPort', {'port': self.args.port, 'detail': str(exc)},
                              f'Port {self.args.port} is busy or unavailable ({exc})')
        except SystemExit as exc:
            self.app.on_error('ev_error', {'detail': str(exc)}, str(exc))
        except Exception as exc:
            log.exception('server failed')
            self.app.on_error('ev_error', {'detail': str(exc)}, str(exc))
        finally:
            if self.server is not None:
                try:
                    for key, text, params in rs.finalize(self.args, self.provider, self.server,
                                                         detach=self.detach):
                        self.app.book.add('ev_' + key, text, params)
                except Exception:
                    log.exception('finalize failed')
            self.app.on_stopped(self)

    def stop(self, detach=True):
        self.detach = detach
        if self.server is not None:
            self.server.request_stop()
        else:
            self._stop_early = True

    def call(self, fn):
        """Run fn() on the server's event loop thread."""
        srv = self.server
        loop = getattr(srv, 'loop', None) if srv else None
        if loop is not None:
            try:
                loop.call_soon_threadsafe(fn)
            except RuntimeError:
                pass


# --------------------------------------------------------------------------
def device_kind(ua, touch):
    ua = ua or ''
    if 'iPad' in ua or ('Android' in ua and 'Mobile' not in ua) or ('Macintosh' in ua and touch):
        return 'tablet'
    if 'iPhone' in ua or 'Mobile' in ua:
        return 'phone'
    return 'computer'


class App:
    def __init__(self, data_dir):
        import certs
        from riftscreen import VERSION
        self.version = VERSION + ('-diag' if DIAG else '')
        certs.DATA_DIR = data_dir
        self.data_dir = data_dir
        self.settings = Settings(data_dir / 'settings.json')
        self.book = LogBook()
        self.lock = threading.RLock()
        self.runner = None
        self.phase = 'stopped'           # stopped / starting / running / stopping
        self.prepared = None
        self.restart = False
        self.closing = False
        self.closed = threading.Event()  # set when it is safe to close the window
        self.dialogs = []                # one-shot messages for the window: {id, key, p}
        self.dialog_id = 0
        self.window = None               # pywebview window, if any
        self.sizer = None                # WindowSizer for that window (Windows only)
        self.update = None               # {'version', 'url'} of a newer release, if GitHub said so
        self.frameless = False
        self.last_poll = 0.0
        self.mon_api = None
        if win32.IS_WINDOWS and not DEMO:
            import monitors
            self.mon_api = monitors
        self.vd_on_asked = 0.0           # when RiftScreen itself last switched the display on
        self.vd = self._read_vd()
        if self.vd.get('state') == 'ok' and self.mon_api is not None and not self.mon_api.power_managed():
            self.book.add('ev_vd_tasks_missing', 'Press “Driver…” once (Windows will ask for administrator '
                          'rights) so that RiftScreen can remove the virtual display completely when it closes.')
        threading.Thread(target=self._vd_loop, name='vd', daemon=True).start()

    # ---- helpers ------------------------------------------------------------
    def tr_name(self, code):
        names = {'en': 'English', 'ru': 'Русский', 'zh': '中文', 'de': 'Deutsch', 'fr': 'Français',
                 'it': 'Italiano', 'ja': '日本語', 'hi': 'हिन्दी', 'es': 'Español'}
        return names.get(code, code)

    def live_runner(self):
        r = self.runner
        return r if r is not None and r.is_alive() else None

    def live_server(self):
        r = self.live_runner()
        return r.server if r is not None and r.server is not None and r.server.running else None

    def dialog(self, key, params=None):
        with self.lock:
            self.dialog_id += 1
            self.dialogs.append({'id': self.dialog_id, 'key': key, 'p': params or {}})
            self.dialogs = self.dialogs[-5:]

    def current_monitors(self):
        r = self.live_runner()
        try:
            if r is not None and r.provider is not None:
                return r.provider.list_monitors()
            if self.mon_api is not None:
                return self.mon_api.list_monitors()
        except Exception:
            log.exception('monitor list failed')
        if DEMO:
            return [type('M', (), {'device': 'DEMO', 'width': 1280, 'height': 720,
                                   'primary': True, 'virtual': True})()]
        return []

    def _read_vd(self):
        if DEMO:
            return {'state': 'demo', 'devices': []}
        if self.mon_api is None:
            return {'state': 'winonly', 'devices': []}
        try:
            devices = self.mon_api.virtual_display_devices()
            mons = {m.device: m for m in self.mon_api.list_monitors()}
        except Exception as exc:
            return {'state': 'err', 'detail': str(exc), 'devices': []}
        if not devices:
            managed = False
            try:
                managed = self.mon_api.power_managed()
            except Exception:
                pass
            return {'state': 'standby' if managed else 'nodriver', 'devices': []}
        out = []
        for device, attached, _primary in devices:
            m = mons.get(device)
            out.append({'name': short_name(device), 'on': bool(attached and m),
                        'w': m.width if m else 0, 'h': m.height if m else 0,
                        'primary': bool(m and m.primary)})
        return {'state': 'ok', 'devices': out}

    def _vd_loop(self):
        while not self.closed.is_set():
            time.sleep(2.0)
            before = self.vd.get('state')
            self.vd = self._read_vd()
            now = self.vd.get('state')
            if (before in ('nodriver', 'standby') and now == 'ok' and self.live_runner() is None
                    and time.monotonic() - self.vd_on_asked > 30 and self.settings['auto_display']
                    and self.mon_api.power_managed()):
                # it appeared by itself (e.g. right after the driver install) while RiftScreen
                # is not serving: no virtual monitor until the server starts
                self._in_thread(lambda: self.mon_api.set_device_power(False))
            if before == 'nodriver' and now in ('ok', 'standby'):
                self.book.add('ev_driver_ok', 'The virtual display driver is installed')
                if (self.settings['auto_display'] and self.live_server() is not None
                        and not any(d['on'] for d in self.vd['devices'])):
                    self._in_thread(self._vd_on)    # like Win+P -> Extend

    # ---- server life ----------------------------------------------------------
    def start_server(self):
        with self.lock:
            if self.live_runner() is not None or self.closing:
                return
            keys = {m.device for m in self.current_monitors()}
            self.vd_on_asked = time.monotonic()
            self.runner = ServerRunner(self, keys)
            self.phase = 'starting'
            self.runner.start()

    def stop_server(self, detach=True):
        with self.lock:
            r = self.live_runner()
            if r is None:
                return False
            self.phase = 'stopping'
            r.stop(detach=detach)
            return True

    def restart_server(self):
        if self.live_runner() is not None:
            self.restart = True
            self.stop_server(detach=False)      # keep the virtual display on while restarting
        else:
            self.start_server()

    def on_started(self, runner):
        p = runner.prepared
        with self.lock:
            self.prepared = p
            self.phase = 'running'
        url = (p.urls[0] if p.urls else '').rstrip('/')
        if p.server.video_codec:
            enc = f'{p.server.video_codec} ({p.server.video_desc})'
            self.book.add('ev_server_started', f'Server started — {url}, encoder {enc}',
                          {'url': url, 'enc': enc})
        elif self.settings['video']:
            self.book.add('ev_server_started_noenc', f'Server started — {url}, smooth video is unavailable',
                          {'url': url})
        else:
            self.book.add('ev_server_started_plain', f'Server started — {url}', {'url': url})
        if p.fallback:
            self.book.add('ev_fallback', 'No virtual display found — showing the main screen for now.')

    def on_error(self, key, params, text):
        self.book.add(key, text, params, 'warn')
        self.dialog(key, params)

    def on_stopped(self, runner):
        with self.lock:
            if runner is not self.runner:
                return
            self.phase = 'stopped'
            self.prepared = None
            again = self.restart and not self.closing
            self.restart = False
        self.book.add('ev_server_stopped', 'Server stopped')
        if self.closing:
            self.finish_close()
        elif again:
            threading.Timer(0.3, self.start_server).start()

    # ---- closing ----------------------------------------------------------------
    def request_close(self):
        """Stop the server (turning the virtual display off) and then close the window."""
        with self.lock:
            if self.closing:
                return
            self.closing = True
        if not self.stop_server(detach=self.settings['auto_display']):
            self.finish_close()
        else:
            t = threading.Timer(12.0, self.finish_close)        # safety net
            t.daemon = True
            t.start()

    def finish_close(self):
        if self.closed.is_set():
            return
        self.closed.set()
        w = self.window
        if w is not None:
            try:
                w.destroy()
            except Exception:
                pass

    # ---- language -----------------------------------------------------------------
    def set_lang(self, code):
        if code not in LANGS or code == self.settings['lang']:
            return
        self.settings['lang'] = code
        self.settings.save()
        self.book.add('ev_lang', f'Language: {self.tr_name(code)}', {'name': self.tr_name(code)})
        r = self.live_runner()
        srv = self.live_server()
        if r is not None and srv is not None:
            r.call(lambda: srv.set_lang(code))

    def lang_from_client(self, code):
        """Called on the server loop when a second device switches the language."""
        if code in LANGS and code != self.settings['lang']:
            self.settings['lang'] = code
            self.settings.save()
            self.book.add('ev_lang', f'Language: {self.tr_name(code)}', {'name': self.tr_name(code)})

    # ---- state for the window ---------------------------------------------------------
    def state(self, since=0):
        self.last_poll = time.monotonic()
        s = self.settings
        p = self.prepared
        srv = self.live_server()
        sessions = []
        if srv is not None:
            for x in list(srv.sessions):
                res = '×'.join(map(str, x.client_res)) if x.client_res else '?'
                no_video = 'http' if (srv.video_codec and not getattr(x, 'h264', True)
                                      and not getattr(x, 'secure', True)) else ''
                sessions.append({'ip': x.peer, 'res': res, 'mode': x.mode, 'hz': getattr(x, 'hz', None) or 0,
                                 'noVideo': no_video,
                                 'kind': device_kind(getattr(x, 'ua', ''), getattr(x, 'touch', False))})
        urls = []
        enc = None
        if p is not None and self.phase == 'running':
            urls = [{'url': u, 'https': False} for u in p.urls] + [{'url': u, 'https': True} for u in p.https_urls]
            if p.server.video_codec:
                enc = {'codec': p.server.video_codec, 'desc': p.server.video_desc}
        mons = [{'device': m.device, 'name': short_name(m.device), 'w': m.width, 'h': m.height,
                 'primary': bool(m.primary), 'virtual': bool(m.virtual)} for m in self.current_monitors()]
        with self.lock:
            dialogs = list(self.dialogs)
        return {
            'version': self.version, 'demo': DEMO, 'diag': DIAG, 'frameless': self.frameless, 'grips': self.sizer is not None, 'instance': os.getpid(),
            'lang': s['lang'], 'phase': self.phase, 'closing': self.closing,
            'settings': {k: s[k] for k in ('video', 'allow_input', 'auto_display', 'autostart',
                                           'fps', 'port', 'monitor', 'pin', 'check_updates')},
            'update': self.update_notice(),
            'urls': urls, 'fallback': bool(p and p.fallback and self.phase == 'running'),
            'enc': enc, 'encTried': bool(p is not None and s['video']),
            'sessions': sessions, 'vd': self.vd, 'monitors': mons,
            'rate': self.rate_state(srv),
            'demoNoise': getattr(self, 'demo_noise', 2) if DEMO else None,
            'log': self.book.since(since), 'dialogs': dialogs,
            'canOpen': hasattr(os, 'startfile'),
        }

    def rate_state(self, srv):
        """Capture rate, virtual display refresh and the "Driver…" hint for the window."""
        info = {'auto': self.settings['fps'] == 'auto', 'fps': 0, 'displayHz': 0, 'attn': None}
        if srv is not None and self.phase == 'running':
            with_suppress(lambda: info.update(srv.rate_info()))
        if DEMO and os.environ.get('RIFTSCREEN_DEMO_RATES') is None:
            info['attn'] = None
        return info

    # ---- actions from the window ----------------------------------------------------------
    def do(self, a, data):
        s = self.settings
        if a == 'toggle':
            if self.live_runner() is None:
                self.start_server()
            else:
                self.stop_server(detach=s['auto_display'])
        elif a == 'new_pin':
            s['pin'] = f'{secrets.randbelow(10 ** 6):06d}'
            s.save()
            srv = self.live_server()
            if srv is not None:
                srv.pin = s['pin']
            self.book.add('ev_pin_changed', 'PIN changed')
        elif a == 'copied':
            self.book.add('ev_url_copied', f'Address copied: {data.get("url", "")}', {'url': data.get('url', '')})
        elif a == 'copy':                 # clipboard fallback when the page may not write it
            url = str(data.get('url', ''))[:300]
            copy_to_clipboard(url)
            self.book.add('ev_url_copied', f'Address copied: {url}', {'url': url})
        elif a == 'open':
            url = str(data.get('url', ''))
            if url.startswith(('http://', 'https://')):
                webbrowser.open(url)
        elif a == 'vd_on':
            self._in_thread(self._vd_on)
        elif a == 'vd_off':
            self._in_thread(self._vd_off)
        elif a == 'driver':
            self.install_driver()
        elif a == 'demo_noise':
            import capture
            i = max(0, min(len(capture.DEMO_NOISE_STEPS) - 1, int(data.get('i', 2))))
            capture.DEMO_NOISE['rate'] = capture.DEMO_NOISE_STEPS[i]
            self.demo_noise = i
        elif a == 'firewall':
            path = APP_DIR / 'firewall.bat'
            if path.exists() and hasattr(os, 'startfile'):
                os.startfile(str(path))
        elif a == 'folder':
            if hasattr(os, 'startfile'):
                os.startfile(str(APP_DIR))
        elif a == 'set':
            self._set(str(data.get('key')), data.get('value'))
        elif a == 'update_open':
            u = self.update
            if u is not None:
                webbrowser.open(u['url'])
        elif a == 'update_skip':
            u = self.update
            if u is not None:
                self.settings['update_skip'] = u['version']
                self.settings.save()
        elif a == 'lang':
            self.set_lang(str(data.get('code')))
        elif a == 'dialog_seen':
            with self.lock:
                self.dialogs = [d for d in self.dialogs if d['id'] != data.get('id')]
        elif a == 'minimize':
            if self.window is not None:
                self.window.minimize()
        elif a == 'size':
            if self.sizer is not None:
                self.sizer.resize(data.get('mode') == 'max')
        elif a == 'grip':
            if self.sizer is not None:
                self.sizer.grip(str(data.get('edge', '')))
        elif a == 'close':
            self.request_close()
        elif a == 'show':
            w = self.window
            if w is not None:
                for name in ('restore', 'show'):
                    with_suppress(getattr(w, name, lambda: None))
        else:
            raise ValueError(a)

    def install_driver(self):
        """driver\\vdd.ps1 install: asks for admin rights and installs the bundled driver."""
        script = APP_DIR / 'driver' / 'vdd.ps1'
        if not win32.IS_WINDOWS or not script.exists():
            webbrowser.open('https://github.com/VirtualDrivers/Virtual-Display-Driver/releases')
            return
        if self.vd.get('state') in ('ok', 'standby'):     # already installed: this adds 90-144 Hz
            self.book.add('ev_driver_update', 'Adding 90–144 Hz modes to the virtual display driver… '
                          '(Windows will ask for administrator rights)')
        else:
            self.book.add('ev_driver_start', 'Installing the virtual display driver… (Windows will ask for administrator rights)')
        subprocess.Popen(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script), 'install'],
                         creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0))

    def _in_thread(self, fn):
        def work():
            try:
                fn()
            except Exception as exc:
                log.warning('error: %s', exc)
            self.vd = self._read_vd()
        threading.Thread(target=work, daemon=True).start()

    def _vd_on(self):
        if self.mon_api is None:
            return
        if not self.mon_api.virtual_display_devices() and self.mon_api.power_managed():
            self.vd_on_asked = time.monotonic()
            ok, msg = self.mon_api.set_device_power(True)
            if not ok:
                self.book.add('ev_vd_power_fail', f'Could not switch the virtual display on: {msg}',
                              {'detail': msg}, 'warn')
                return
        ok, msg = self.mon_api.extend_desktop()
        if ok:
            time.sleep(0.5)
            with_suppress(self.mon_api.ensure_physical_primary)
            self.book.add('ev_vd_on_ok', 'Virtual display is on (Win+P → Extend)')
        else:
            self.book.add('ev_vd_on_fail', f'Could not turn the virtual display on: {msg}', {'detail': msg}, 'warn')

    def _vd_off(self):
        if self.mon_api is None:
            return
        done = False
        for device, attached, _ in self.mon_api.virtual_display_devices():
            if attached:
                done = True
                ok, msg = self.mon_api.detach_virtual(device)
                name = short_name(device)
                if ok:
                    self.book.add('ev_vd_off_ok', f'Virtual display {name} is off', {'name': name})
                else:
                    self.book.add('ev_vd_off_fail', f'Virtual display {name} was not turned off ({msg})',
                                  {'name': name, 'detail': msg}, 'warn')
        if not done:
            self.book.add('ev_vd_already_off', 'The virtual display is already off')
        if self.mon_api.power_managed():
            ok, msg = self.mon_api.set_device_power(False)
            if not ok:
                self.book.add('ev_vd_power_off_fail', f'Could not switch the virtual display off: {msg}',
                              {'detail': msg}, 'warn')

    def shutdown_displays(self):
        """Last step before the process ends: no virtual monitor may stay in Windows
        (otherwise it can come back on its own when another monitor or a projector is
        connected). Safe to call when everything is already off."""
        if self.mon_api is None or not self.settings['auto_display']:
            return
        try:
            for device, attached, _ in self.mon_api.virtual_display_devices():
                if attached:
                    ok, msg = self.mon_api.detach_virtual(device)
                    log.info('closing: detach %s: %s', device, msg)
            if self.mon_api.power_managed():
                ok, msg = self.mon_api.set_device_power(False, wait=6.0)
                log.info('closing: switch the virtual display off: %s', msg)
        except Exception:
            log.exception('closing: could not turn the virtual display off')

    def update_notice(self):
        """What the window shows about a newer version, or None."""
        u = self.update
        if u is None or not self.settings['check_updates']:
            return None
        # hidden with ×: the notice goes, a small button in the title bar stays
        return {'version': u['version'], 'current': self.version,
                'quiet': u['version'] == self.settings['update_skip']}

    def check_updates(self):
        """Ask GitHub once which version is the latest. No answer, no notice: nothing else."""
        if not self.settings['check_updates']:
            return
        mine = parse_version(self.version.replace('-diag', ''))
        fake = fake_update_arg()
        try:
            if fake is not None:
                tag, url = fake, RELEASES_URL
            else:
                req = urllib.request.Request(LATEST_API, headers={
                    'Accept': 'application/vnd.github+json',
                    'User-Agent': f'RiftScreen/{self.version}'})
                with urllib.request.urlopen(req, timeout=10) as r:
                    info = json.loads(r.read(200_000).decode('utf-8'))
                tag, url = info.get('tag_name', ''), info.get('html_url', '')
            theirs = parse_version(tag)
            if theirs is None or mine is None or theirs <= mine:
                file_log.info('update check: %s is the latest', self.version)
                return
            if not str(url).startswith('https://github.com/SuNGviN/riftscreen/'):
                url = RELEASES_URL
            version = '.'.join(map(str, theirs))
            self.update = {'version': version, 'url': url}
            file_log.info('update check: %s is available', version)
        except Exception as e:
            file_log.info('update check: no answer (%s)', e)

    def _set(self, key, value):
        s = self.settings
        r = self.live_runner()
        srv = self.live_server()
        if key in ('video', 'allow_input', 'auto_display', 'autostart', 'check_updates'):
            value = bool(value)
            if s[key] == value:
                return
            s[key] = value
            s.save()
            if key == 'check_updates':
                if value and self.update is None:
                    threading.Thread(target=self.check_updates, daemon=True).start()
                return
            if key == 'video':
                if srv is None:
                    return
                if value and not srv.video_codec:
                    self.book.add('ev_restart_video', 'Smooth video turned on — restarting the server')
                    self.restart_server()
                    return

                def apply():
                    srv.args.video = 'auto' if value else 'off'
                    for session in list(srv.sessions):
                        session.wake.set()
                r.call(apply)
                self.book.add('ev_video_on' if value else 'ev_video_off',
                              'Smooth video ' + ('on' if value else 'off'))
            elif key == 'allow_input':
                self.book.add('ev_input_on' if value else 'ev_input_off',
                              'Control from the second device ' + ('allowed' if value else 'off'))
                if srv is not None:
                    srv.allow_input = value

                    def release():
                        if not value:
                            for session in list(srv.sessions):
                                session.release_input()
                    r.call(release)
            elif key == 'auto_display':
                if r is not None:
                    r.args.keep_display = not value
        elif key in ('fps', 'port'):
            if key == 'fps' and str(value) == 'auto':
                pass
            else:
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    value = -1
            if key == 'port' and not 1 <= value <= 65534:
                self.dialog('portBad')
                return
            if key == 'fps' and value not in FPS_CHOICES:
                return
            if s[key] == value:
                return
            s[key] = value
            if key == 'port':
                s['https_port'] = value + 1
            s.save()
            if self.live_runner() is not None:
                self.book.add('ev_restart', 'Settings changed — restarting the server')
                self.restart_server()
        elif key == 'monitor':
            value = str(value or 'auto')
            if value != 'auto' and value not in {m.device for m in self.current_monitors()}:
                value = 'auto'
            s['monitor'] = value
            s.save()
            name = short_name(value) if value != 'auto' else 'auto'
            self.book.add('ev_show', f'Showing: {name}', {'name': name})
            if srv is not None:
                def apply():
                    srv.default_key = value
                    for session in list(srv.sessions):
                        session.key = value
                        session.wake.set()
                r.call(apply)
        else:
            raise ValueError(key)


def copy_to_clipboard(text):
    if win32.IS_WINDOWS:
        try:
            subprocess.run(['clip'], input=text.encode('utf-16-le'), check=False,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except OSError:
            pass


# --------------------------------------------------------------------------
# Control server: the page and its API, on 127.0.0.1 only, with a random token.
# --------------------------------------------------------------------------
def qr_svg(data):
    import qrcode
    qr = qrcode.QRCode(border=1, error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(data)
    qr.make(fit=True)
    m = qr.get_matrix()
    n = len(m)
    parts = []
    for y, row in enumerate(m):
        x = 0
        while x < n:
            if row[x]:
                start = x
                while x < n and row[x]:
                    x += 1
                parts.append(f'M{start} {y}h{x - start}v1h-{x - start}z')
            else:
                x += 1
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges">'
            f'<path fill="#2a1408" d="{"".join(parts)}"/></svg>')


class ControlServer(threading.Thread):
    def __init__(self, app):
        super().__init__(name='control', daemon=True)
        self.app = app
        self.token = secrets.token_urlsafe(18)
        self.port = None
        self.ready = threading.Event()
        self.error = None

    def run(self):
        import asyncio

        from aiohttp import web
        import riftscreen
        web_dir = riftscreen.WEB_DIR
        app, token = self.app, self.token

        def check(request):
            if request.headers.get('X-RS-Token') != token and request.query.get('t') != token:
                raise web.HTTPForbidden()

        async def page(request):
            return web.FileResponse(web_dir / 'ui.html', headers={'Cache-Control': 'no-store'})

        async def static(request):
            name = request.match_info['name']
            path = (web_dir / 'static' / name).resolve()
            if (web_dir / 'static').resolve() != path.parent or not path.is_file():
                raise web.HTTPNotFound()
            return web.FileResponse(path, headers={'Cache-Control': 'no-cache'})

        async def state(request):
            check(request)
            try:
                since = int(request.query.get('since', '0'))
            except ValueError:
                since = 0
            data = await asyncio.get_running_loop().run_in_executor(None, app.state, since)
            return web.json_response(data, dumps=lambda o: json.dumps(o, ensure_ascii=False),
                                     headers={'Cache-Control': 'no-store'})

        async def qr(request):
            check(request)
            return web.Response(text=qr_svg(request.query.get('data', '')[:400]),
                                content_type='image/svg+xml', headers={'Cache-Control': 'no-store'})

        async def do(request):
            check(request)
            try:
                data = await request.json()
                await asyncio.get_running_loop().run_in_executor(None, app.do, str(data.get('a')), data)
            except Exception as exc:
                log.warning('action failed: %s', exc)
                return web.json_response({'ok': False, 'error': str(exc)}, status=400)
            return web.json_response({'ok': True})

        async def main():
            wa = web.Application()
            wa.router.add_get('/', page)
            wa.router.add_get('/static/{name:[A-Za-z0-9_.-]+}', static)
            wa.router.add_get('/api/state', state)
            wa.router.add_get('/api/qr', qr)
            wa.router.add_post('/api/do', do)
            runner = web.AppRunner(wa, access_log=None)
            await runner.setup()
            port = int(os.environ.get('RIFTSCREEN_UI_PORT', '0'))
            site = web.TCPSite(runner, '127.0.0.1', port)
            await site.start()
            self.port = site._server.sockets[0].getsockname()[1]
            self.ready.set()
            while not app.closed.is_set():
                await asyncio.sleep(0.25)
            await asyncio.sleep(0.5)
            await runner.cleanup()

        try:
            asyncio.run(main())
        except Exception as exc:
            self.error = exc
            log.exception('control server failed')
            self.ready.set()

    @property
    def url(self):
        return f'http://127.0.0.1:{self.port}/?t={self.token}'


# --------------------------------------------------------------------------
# The window
# --------------------------------------------------------------------------
WIN_MAX = (1060, 980)    # the full window; larger only adds empty space
WIN_MIN = (380, 230)     # the compact window: title bar and the quick panel, nothing cut


class WindowSizer:
    """Size limits and the full/compact switch for the window on Windows.
    Sizes are in pixels at 100 % scaling and are scaled by the window's DPI."""

    def __init__(self, window):
        self.window = window
        self.scale = None
        self._proc = None        # our window procedure; kept referenced while the window lives
        self._prev_proc = None
        self.user_size = None    # the size the person chose, at 100 % scaling
        self.user_pos = None     # where the person put the window (screen pixels)
        self.user_scale = None   # monitor scaling when they did
        self._moving = False     # the person is dragging the window or one of its edges
        self._fixing = False     # we are setting the size ourselves

    GRIPS = {'caption': win32.HTCAPTION, 'l': win32.HTLEFT, 'r': win32.HTRIGHT, 't': win32.HTTOP,
             'b': win32.HTBOTTOM, 'tl': win32.HTTOPLEFT, 'tr': win32.HTTOPRIGHT,
             'bl': win32.HTBOTTOMLEFT, 'br': win32.HTBOTTOMRIGHT}

    def _ui(self, fn):
        """Run fn on the window's own thread and wait for it."""
        from System import Action
        self.window.native.Invoke(Action(fn))

    def setup_frame(self):
        """Give the borderless window the styles of an ordinary window (minimize animation,
        resizing, snapping, shadow) while keeping our own title bar: Windows is told the
        frame takes no space, so nothing of the standard frame is drawn."""
        def setup():
            hwnd = self._hwnd()
            prev = win32.GetWindowLongPtrW(hwnd, win32.GWLP_WNDPROC)

            def proc(h, msg, wp, lp):
                try:
                    if msg == win32.WM_NCCALCSIZE and wp:
                        return 0                                # the whole window is client area
                    if msg == win32.WM_NCACTIVATE:
                        lp = -1                                 # don't repaint a frame on focus change
                    elif msg == win32.WM_ENTERSIZEMOVE:
                        self._moving = True
                    elif msg == win32.WM_WINDOWPOSCHANGING and lp:
                        self._hold_place(h, ctypes.cast(lp, ctypes.POINTER(win32.WINDOWPOS)).contents)
                except Exception:
                    pass
                result = win32.CallWindowProcW(prev, h, msg, wp, lp)
                if msg == win32.WM_EXITSIZEMOVE:
                    self._moving = False
                if msg in (win32.WM_WINDOWPOSCHANGED, win32.WM_EXITSIZEMOVE):
                    try:
                        self._size_changed(h)
                    except Exception:
                        pass
                return result
            self._prev_proc = prev
            self._proc = win32.WNDPROC(proc)
            win32.SetWindowLongPtrW(hwnd, win32.GWLP_WNDPROC,
                                    ctypes.cast(self._proc, ctypes.c_void_p).value)
            style = win32.GetWindowLongPtrW(hwnd, win32.GWL_STYLE)
            style |= win32.WS_CAPTION | win32.WS_SYSMENU | win32.WS_THICKFRAME | win32.WS_MINIMIZEBOX
            style &= ~win32.WS_MAXIMIZEBOX                      # "full" is our button, not maximize
            win32.SetWindowLongPtrW(hwnd, win32.GWL_STYLE, style)
            if win32.DwmExtendFrameIntoClientArea:              # the shadow around the window
                m = win32.MARGINS(1, 1, 1, 1)
                win32.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(m))
            win32.SetWindowPos(hwnd, None, 0, 0, 0, 0, win32.SWP_FRAMECHANGED | win32.SWP_NOMOVE |
                               win32.SWP_NOSIZE | win32.SWP_NOZORDER | win32.SWP_NOACTIVATE)
        try:
            self._ui(setup)
        except Exception as e:
            log.info('window frame: %s', e)

    def _size_changed(self, hwnd):
        """Size and place change only when the person drags the window or an edge, or presses
        the size button. Any other change is undone: Windows puts windows back where they were
        the last time this set of monitors was connected, and the virtual display coming and
        going changes the set."""
        if self._fixing or win32.IsIconic(hwnd) or win32.IsZoomed(hwnd):
            return
        r = win32.RECT()
        win32.GetWindowRect(hwnd, ctypes.byref(r))
        scale = self._scale(hwnd)
        size = ((r.right - r.left) / scale, (r.bottom - r.top) / scale)
        pos = (r.left, r.top)
        if self._moving or self.user_size is None:
            self.user_size, self.user_pos, self.user_scale = size, pos, scale
            return
        same_size = abs(size[0] - self.user_size[0]) <= 2 and abs(size[1] - self.user_size[1]) <= 2
        if same_size and pos == self.user_pos:
            return
        want_size, want_pos = self.user_size, self.user_pos
        file_log.info('window moved to %d,%d %dx%d without the person; back to %d,%d %dx%d',
                 pos[0], pos[1], size[0], size[1], want_pos[0], want_pos[1], want_size[0], want_size[1])

        def fix():
            self._fixing = True
            try:
                self._place(self._hwnd(), want_size, want_pos)
            finally:
                self._fixing = False
        from System import Action
        self.window.native.BeginInvoke(Action(fix))

    def _hold_place(self, hwnd, wpos):
        """Before Windows moves or resizes the window on its own (a display change), tell it
        not to: the window then doesn't jump at all. Dragging, the size button, minimizing
        and restoring go through."""
        if self._moving or self._fixing or self.user_size is None or self.user_pos is None:
            return
        if win32.IsIconic(hwnd) or wpos.x <= -30000:         # minimized, or being minimized
            return
        if wpos.flags & win32.SWP_NOMOVE and wpos.flags & win32.SWP_NOSIZE:
            return
        scale = self._scale(hwnd)
        if self.user_scale is not None and abs(scale - self.user_scale) > 0.01:
            return                                           # monitor scaling changed: let it fit
        w, h = (round(v * scale) for v in self.user_size)
        moves = not wpos.flags & win32.SWP_NOMOVE and (wpos.x, wpos.y) != self.user_pos
        sizes = not wpos.flags & win32.SWP_NOSIZE and (abs(wpos.cx - w) > 2 or abs(wpos.cy - h) > 2)
        if moves or sizes:
            wpos.flags |= win32.SWP_NOMOVE | win32.SWP_NOSIZE

    def _remember(self, hwnd):
        r = win32.RECT()
        win32.GetWindowRect(hwnd, ctypes.byref(r))
        scale = self._scale(hwnd)
        self.user_size = ((r.right - r.left) / scale, (r.bottom - r.top) / scale)
        self.user_pos = (r.left, r.top)
        self.user_scale = scale

    def _place(self, hwnd, size, pos=None):
        """Give the window this size (at 100 % scaling), at pos or where it is, kept on the
        monitor it lands on (the nearest one if that monitor is gone)."""
        scale = self._scale(hwnd)
        w, h = (round(v * scale) for v in size)
        if pos is None:
            r = win32.RECT()
            win32.GetWindowRect(hwnd, ctypes.byref(r))
            pos = (r.left, r.top)
        x, y = pos
        work = self._work_area_at(x, y) if pos else None
        if work is None:
            work = self._work_area(hwnd)
        if work is not None:
            w = min(w, work.right - work.left)
            h = min(h, work.bottom - work.top)
            x = max(work.left, min(x, work.right - w))
            y = max(work.top, min(y, work.bottom - h))
        win32.SetWindowPos(hwnd, None, x, y, w, h, win32.SWP_NOZORDER | win32.SWP_NOACTIVATE)

    def _work_area_at(self, x, y):
        info = win32.MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        mon = win32.MonitorFromPoint(win32.POINT(x + 20, y + 20), win32.MONITOR_DEFAULTTONEAREST)
        if not mon or not win32.GetMonitorInfoW(mon, ctypes.byref(info)):
            return None
        return info.rcWork

    def grip(self, edge):
        """Let Windows move (title bar) or resize (an edge) the window, as if that part of
        a standard frame had been pressed. Ignored when the button is already up."""
        ht = self.GRIPS.get(edge)
        if ht is None:
            return

        def start():
            if not win32.GetAsyncKeyState(win32.VK_LBUTTON) & 0x8000:
                return
            pt = win32.POINT()
            win32.GetCursorPos(ctypes.byref(pt))
            win32.ReleaseCapture()
            win32.PostMessageW(self._hwnd(), win32.WM_NCLBUTTONDOWN, ht,
                               (pt.x & 0xFFFF) | ((pt.y & 0xFFFF) << 16))
        try:
            from System import Action
            self.window.native.BeginInvoke(Action(start))
        except Exception as e:
            log.info('window grip: %s', e)

    def _hwnd(self):
        return int(self.window.native.Handle.ToInt64())

    def _scale(self, hwnd):
        dpi = win32.GetDpiForWindow(hwnd) if win32.GetDpiForWindow else 0
        return (dpi or 96) / 96

    def _work_area(self, hwnd):
        info = win32.MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        mon = win32.MonitorFromWindow(hwnd, win32.MONITOR_DEFAULTTONEAREST)
        if not mon or not win32.GetMonitorInfoW(mon, ctypes.byref(info)):
            return None
        return info.rcWork

    def apply_limits(self):
        """Minimum and maximum size for the window's current DPI (again after it moves to
        a monitor with other scaling)."""
        try:
            hwnd = self._hwnd()
            scale = self._scale(hwnd)
            if scale == self.scale:
                return
            self.scale = scale
            from System.Drawing import Size
            native = self.window.native

            def put():
                native.MinimumSize = Size(round(WIN_MIN[0] * scale), round(WIN_MIN[1] * scale))
                native.MaximumSize = Size(round(WIN_MAX[0] * scale), round(WIN_MAX[1] * scale))
            self._ui(put)
        except Exception as e:
            log.info('window size limits: %s', e)

    def resize(self, full):
        """Full window (as large as fits, up to WIN_MAX) or the compact one, kept on its monitor."""
        try:
            self.apply_limits()
            hwnd = self._hwnd()
            if win32.IsZoomed(hwnd):
                win32.ShowWindow(hwnd, win32.SW_RESTORE)
            self._fixing = True
            try:
                self._place(hwnd, WIN_MAX if full else WIN_MIN)
            finally:
                self._fixing = False
            self._remember(hwnd)                    # the person's choice: this is their size now
        except Exception as e:
            log.info('window resize: %s', e)


def window_size():
    w, h = WIN_MAX
    try:
        import webview
        screen = webview.screens[0]
        w = min(w, int(screen.width) - 40)
        h = min(h, int(screen.height) - 80)
    except Exception:
        pass
    return max(WIN_MIN[0], w), max(WIN_MIN[1], h)


def unblock_bundled_files():
    """Files unpacked from a downloaded zip carry a "from the Internet" mark (the
    Zone.Identifier stream). The .NET runtime that the window uses refuses to load such
    DLLs ("Failed to resolve Python.Runtime.Loader.Initialize"), and RiftScreen would
    fall back to an Edge window. Remove the mark from the program's own files."""
    if not (FROZEN and win32.IS_WINDOWS):
        return
    count = 0
    for pattern in ('*.dll', '*.exe', '*.pyd'):
        for f in APP_DIR.rglob(pattern):
            try:
                os.remove(str(f) + ':Zone.Identifier')
                count += 1
            except OSError:
                pass
    if count:
        log.info('removed the downloaded-file mark from %d program files', count)


def run_webview(app, url):
    unblock_bundled_files()
    import webview
    # only the bare title bar drags the window; its buttons stay clickable
    webview.settings['DRAG_REGION_DIRECT_TARGET_ONLY'] = True
    w, h = window_size()
    app.frameless = True
    window = webview.create_window(
        'RiftScreen', url, width=w, height=h, min_size=WIN_MIN, frameless=True,
        easy_drag=False, resizable=True, background_color='#1e0b03', text_select=False)
    app.window = window
    if win32.IS_WINDOWS:
        sizer = app.sizer = WindowSizer(window)
        window.events.shown += lambda *a: (sizer.setup_frame(), sizer.apply_limits())
        window.events.moved += lambda *a: sizer.apply_limits()

    def on_closing():
        if app.closed.is_set():
            return True
        threading.Thread(target=app.request_close, daemon=True).start()
        return False                     # close after the server has stopped

    window.events.closing += on_closing
    storage = app.data_dir / 'webview'
    webview.start(private_mode=False, storage_path=str(storage))


def find_app_browser():
    candidates = []
    for env in ('PROGRAMFILES(X86)', 'PROGRAMFILES', 'LOCALAPPDATA'):
        base = os.environ.get(env)
        if base:
            candidates += [Path(base) / 'Microsoft' / 'Edge' / 'Application' / 'msedge.exe',
                           Path(base) / 'Google' / 'Chrome' / 'Application' / 'chrome.exe']
    for c in candidates:
        if c.exists():
            return str(c)
    for name in ('msedge', 'google-chrome', 'chromium', 'chromium-browser', 'chrome'):
        found = shutil.which(name)
        if found:
            return found
    return None


def run_browser(app, url):
    """Edge/Chrome app window with its own profile: the window's process ends when it is closed."""
    exe = find_app_browser()
    w, h = 1060, 960
    if exe:
        profile = app.data_dir / 'browser-profile'
        proc = subprocess.Popen([exe, f'--app={url}', f'--window-size={w},{h}',
                                 f'--user-data-dir={profile}', '--no-first-run',
                                 '--no-default-browser-check'])
        started = time.monotonic()
        while proc.poll() is None and not app.closed.is_set():
            time.sleep(0.3)
        if app.closed.is_set():
            with_suppress(proc.terminate)
            return
        if time.monotonic() - started > 3:
            return                       # the user closed the window
    else:
        webbrowser.open(url)
    # the window lives in another browser process: stop once the page stops polling
    while not app.closed.is_set():
        time.sleep(1.0)
        if app.last_poll and time.monotonic() - app.last_poll > 8:
            return


def with_suppress(fn):
    try:
        fn()
    except Exception:
        pass


def setup_log_file(data_dir):
    """riftscreen.log (+ .1) next to the settings: what happened when something goes wrong."""
    try:
        h = logging.handlers.RotatingFileHandler(data_dir / 'riftscreen.log', maxBytes=1_000_000,
                                                 backupCount=1, encoding='utf-8')
    except OSError:
        return
    h.setLevel(logging.INFO)
    h.setFormatter(logging.Formatter('%(asctime)s %(levelname).1s %(name)s: %(message)s'))
    logging.getLogger().addHandler(h)
    file_log.addHandler(h)


_instance_mutex = None
INSTANCE_FILE = 'instance.json'


def _process_image(handle):
    buf = ctypes.create_unicode_buffer(1024)
    size = win32.DWORD(len(buf))
    if win32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
        return buf.value
    return ''


def end_process(pid, timeout_ms=4000):
    """End another RiftScreen process (same program file only). Returns True if it is gone."""
    access = win32.PROCESS_TERMINATE | win32.PROCESS_QUERY_LIMITED_INFORMATION | win32.SYNCHRONIZE
    h = win32.OpenProcess(access, False, int(pid))
    if not h:
        return True                       # already gone (or not ours to end)
    try:
        image = _process_image(h)
        if os.path.basename(image).lower() != os.path.basename(sys.executable).lower():
            log.info('process %s is %r, not RiftScreen: left alone', pid, image)
            return False
        win32.TerminateProcess(h, 1)
        return win32.WaitForSingleObject(h, timeout_ms) == 0
    finally:
        win32.CloseHandle(h)


def claim_instance(data_dir, book):
    """One RiftScreen at a time. Returns False when another copy runs normally (its window
    is brought to the front). A copy that is stuck (its window is gone, but the process
    still holds the ports) is ended."""
    global _instance_mutex
    if not win32.IS_WINDOWS:
        return True
    _instance_mutex = win32.CreateMutexW(None, False, 'Local\\RiftScreen.Instance')
    if ctypes.get_last_error() != win32.ERROR_ALREADY_EXISTS:
        return True
    try:
        info = json.loads((data_dir / INSTANCE_FILE).read_text('utf-8'))
        pid, port, token = int(info['pid']), int(info['port']), str(info['token'])
    except (OSError, ValueError, KeyError, TypeError):
        log.info('another RiftScreen seems to run, but its details are unknown')
        return True
    base = f'http://127.0.0.1:{port}/api'
    alive = False
    try:
        req = urllib.request.Request(f'{base}/state?since=999999999', headers={'X-RS-Token': token})
        with urllib.request.urlopen(req, timeout=2.5) as r:
            st = json.loads(r.read().decode('utf-8'))
        alive = st.get('instance') == pid and not st.get('closing')
    except Exception:
        pass
    if alive:
        try:
            req = urllib.request.Request(f'{base}/do', data=json.dumps({'a': 'show'}).encode(),
                                         headers={'X-RS-Token': token, 'Content-Type': 'application/json'})
            urllib.request.urlopen(req, timeout=2.5).close()
        except Exception:
            pass
        log.info('RiftScreen is already running (process %s): showed its window', pid)
        return False
    if end_process(pid):
        book.add('ev_old_instance', 'An earlier RiftScreen was stuck and has been closed.')
        time.sleep(0.5)                   # let Windows free its ports
    return True


def write_instance_file(data_dir, control):
    try:
        (data_dir / INSTANCE_FILE).write_text(json.dumps(
            {'pid': os.getpid(), 'port': control.port, 'token': control.token}), 'utf-8')
    except OSError:
        pass


def remove_instance_file(data_dir):
    try:
        info = json.loads((data_dir / INSTANCE_FILE).read_text('utf-8'))
        if info.get('pid') == os.getpid():
            (data_dir / INSTANCE_FILE).unlink()
    except (OSError, ValueError):
        pass


def main():
    win32.set_dpi_awareness()           # before any window or screen call
    data_dir = portable_data_dir()
    setup_log_file(data_dir)
    book_app = App(data_dir)
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(book_app.book)
    file_log.info('---- RiftScreen %s, process %s', book_app.version, os.getpid())
    if not claim_instance(data_dir, book_app.book):
        logging.shutdown()
        os._exit(0)
    if not FROZEN:
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter('%(asctime)s %(message)s', '%H:%M:%S'))
        root.addHandler(console)
    app = book_app
    # the installer starts the program with the language chosen in it; used once, on the first run
    if '--first-lang' in sys.argv and app.settings.fresh:
        i = sys.argv.index('--first-lang')
        code = sys.argv[i + 1] if i + 1 < len(sys.argv) else ''
        if code in LANGS:
            app.settings['lang'] = code
            app.settings.save()
    app.book.add('ev_app_start', f'RiftScreen {app.version} started. Settings: {app.settings.path}',
                 {'v': app.version, 'path': str(app.settings.path)})

    control = ControlServer(app)
    control.start()
    control.ready.wait(10)
    if control.port is None:
        raise SystemExit(f'Could not start the window server: {control.error}')
    write_instance_file(data_dir, control)
    if app.settings['autostart']:
        threading.Timer(0.3, app.start_server).start()
    if not NO_WINDOW or fake_update_arg() is not None:   # tests make no network requests
        t = threading.Timer(5.0 if fake_update_arg() is None else 1.0, app.check_updates)
        t.daemon = True
        t.start()

    try:
        if NO_WINDOW:
            app.frameless = os.environ.get('RIFTSCREEN_FRAMELESS') == '1'    # tests: look of the WebView window
            print(control.url, flush=True)
            app.closed.wait()
        else:
            used_webview = False
            if not FORCE_BROWSER:
                import importlib.util
                used_webview = importlib.util.find_spec('webview') is not None
                if not used_webview:
                    log.info('pywebview is not installed — opening the window in the browser')
            if used_webview:
                try:
                    run_webview(app, control.url)
                except Exception:
                    log.exception('WebView2 window failed — opening the window in the browser')
                    app.frameless = False
                    app.window = None
                    run_browser(app, control.url)
            else:
                run_browser(app, control.url)
    except KeyboardInterrupt:
        pass
    finally:
        # the window is gone: stop the server and turn the virtual display off
        if not app.closing:
            app.request_close()
        r = app.runner
        if r is not None:
            r.join(12)
            if r.is_alive():
                log.warning('the server did not stop in time — closing anyway')
        app.closed.set()
        app.shutdown_displays()
        remove_instance_file(data_dir)
        file_log.info('---- RiftScreen closed')
        logging.shutdown()
        # end the process for sure: a stuck worker thread must never keep the ports busy
        os._exit(0)


if __name__ == '__main__':
    main()
