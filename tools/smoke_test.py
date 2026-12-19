# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Quick end-to-end check that works on any OS (demo mode, no window):
starts the program, waits for the server, checks the window API and the client page, then closes it.

    python tools/smoke_test.py
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI_PORT = 8799


def get(url, token=None, data=None):
    req = urllib.request.Request(url, data=data, headers={'X-RS-Token': token or '', 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, r.read()


def main():
    env = dict(os.environ, RIFTSCREEN_UI_PORT=str(UI_PORT), NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost')
    proc = subprocess.Popen([sys.executable, str(ROOT / 'server' / 'app.py'), '--demo', '--no-window'],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    try:
        token = None
        deadline = time.time() + 30
        while time.time() < deadline and token is None:
            line = proc.stdout.readline()
            if not line:
                break
            print('  |', line.rstrip())
            if '?t=' in line:
                token = line.strip().split('?t=')[1]
        assert token, 'the program did not print its window address'
        ui = f'http://127.0.0.1:{UI_PORT}'
        state = {}
        for _ in range(60):
            state = json.loads(get(f'{ui}/api/state', token)[1])
            if state['phase'] == 'running':
                break
            time.sleep(0.25)
        assert state['phase'] == 'running', f'server phase: {state.get("phase")}'
        assert state['urls'], 'no addresses'
        port = state['settings']['port']
        for path in ('/', '/api/lang', '/static/i18n.js', '/static/theme.css'):
            status, body = get(f'http://127.0.0.1:{port}{path}')
            assert status == 200 and body, path
        status, body = get(f'{ui}/', token)
        assert b'RiftScreen' in body
        try:
            get(f'{ui}/api/state')
            raise AssertionError('the window API answered without a token')
        except urllib.error.HTTPError as exc:
            assert exc.code == 403
        get(f'{ui}/api/do', token, json.dumps({'a': 'lang', 'code': 'de'}).encode())
        assert json.loads(get(f'http://127.0.0.1:{port}/api/lang')[1])['lang'] == 'de'
        get(f'{ui}/api/do', token, json.dumps({'a': 'lang', 'code': 'en'}).encode())
        get(f'{ui}/api/do', token, json.dumps({'a': 'close'}).encode())
        proc.wait(20)
        print('smoke test passed')
    finally:
        if proc.poll() is None:
            proc.kill()


if __name__ == '__main__':
    main()
