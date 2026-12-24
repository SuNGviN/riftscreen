# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Runs on Windows (the release build machine) before the build:

1. Capture timing: the capture loop must reach close to 60 fps in demo mode. With the
   old Event.wait() pacing Windows rounded each pause up to its 15.6 ms timer tick and
   the loop stayed near 30-40 fps (found by Nicody).
2. DXGI probe: real Desktop Duplication calls on this machine. A machine without a
   desktop may refuse duplication (that is fine: RiftScreen then uses GDI), but the
   calls themselves must not crash or raise anything but DxgiError.
"""
import os
import sys
import threading
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))

if sys.platform != 'win32':
    print('skipped: Windows only')
    sys.exit(0)

import win32  # noqa: E402

win32.set_dpi_awareness()
import capture  # noqa: E402
import dxgi  # noqa: E402

fails = 0


def check(what, ok, extra=''):
    global fails
    print(('ok   ' if ok else 'FAIL ') + what + (f' — {extra}' if extra else ''))
    fails += not ok


# 1. timing
worker = capture.CaptureWorker('auto', capture.DemoProvider(640, 360), 60, lambda key: None)
worker.start()
time.sleep(3.2)
worker.stop()
worker.join(3)
check('capture loop reaches ~60 fps in demo mode', worker.grab_fps >= 52, f'{worker.grab_fps:.1f} fps')
check('keep_streaming does not break the capture thread', not worker.is_alive())

# 2. DXGI probe
try:
    import monitors
    mons = monitors.list_monitors()
except Exception as e:                       # noqa: BLE001
    mons = []
    print('no monitor list:', e)
print('monitors:', [(m.device, m.width, m.height) for m in mons])
for m in mons:
    try:
        adapter, output = dxgi.find_output(m.device)
        dxgi._release(output)
        dxgi._release(adapter)
        check(f'find_output({m.device})', True, 'found' if output else 'not on any adapter')
    except dxgi.DxgiError as e:
        check(f'find_output({m.device})', True, str(e))
    except Exception as e:                   # noqa: BLE001
        check(f'find_output({m.device})', False, repr(e))
        continue
    try:
        d = dxgi.Duplicator(m.device)
    except dxgi.DxgiError as e:
        check(f'Duplicator({m.device}) refused cleanly', True, str(e))
        continue
    except Exception as e:                   # noqa: BLE001
        check(f'Duplicator({m.device})', False, repr(e))
        continue
    try:
        dest = np.empty((d.height, d.width, 4), np.uint8)
        got = None
        t0 = time.perf_counter()
        for _ in range(5):
            got = d.acquire(200, dest)
            if got and got[0]:
                break
        ms = 1000 * (time.perf_counter() - t0)
        check(f'Duplicator({m.device}) works', True,
              f'{d.width}x{d.height} format {d.format} {d.method}, first picture: {bool(got and got[0])}, {ms:.0f} ms')
    except dxgi.DxgiError as e:
        check(f'Duplicator({m.device}) acquire', True, str(e))
    except Exception as e:                   # noqa: BLE001
        check(f'Duplicator({m.device}) acquire', False, repr(e))
    finally:
        d.close()

# the full grabber on the first monitor, whatever it ends up using
if mons:
    m = mons[0]
    g = capture.DxgiGrabber()
    try:
        frames = 0
        for _ in range(10):
            f = g.grab(m.left, m.top, m.width, m.height, device=m.device, wait=0.016)
            frames += f is not None
        check('DxgiGrabber gives frames or UNCHANGED', True, f'api {g.api}, {frames}/10 not None')
    except Exception as e:                   # noqa: BLE001
        check('DxgiGrabber', False, repr(e))
    finally:
        g.close()

print(f'threads left: {threading.active_count()}')
print('ok: all checks passed' if not fails else f'{fails} check(s) failed')
sys.exit(1 if fails else 0)
