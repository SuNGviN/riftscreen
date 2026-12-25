# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Checks how the DXGI grabber behaves: first frame, no change, mouse only, lost access,
DXGI refused, size or monitor changes, wrong format. DXGI and GDI are faked."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))
import capture  # noqa: E402

fails = 0


def check(what, ok):
    global fails
    print(('ok   ' if ok else 'FAIL ') + what)
    fails += not ok


class FakeGdi:
    def __init__(self):
        self.grabs = 0
        self.composed = 0

    def grab(self, left, top, width, height, device=None, wait=0.0):
        self.grabs += 1
        return np.full((height, width, 4), 7, np.uint8)

    def compose(self, desk, left, top):
        self.composed += 1
        out = desk.copy()
        out[0, 0] = (255, 255, 255, 255)        # "cursor"
        return out

    def close(self):
        pass


class FakeDup:
    """acquire() plays back a script: 'image', 'mouse', 'timeout' or an exception."""
    opened = []

    def __init__(self, device, width=8, height=4, fmt=87, rotation=1, script=None):
        self.device_name = device
        self.width, self.height, self.format, self.rotation = width, height, fmt, rotation
        self.sysmem = False
        self.method = 'DuplicateOutput1'
        self.script = list(script or [])
        self.closed = False
        self.calls = []
        FakeDup.opened.append(self)

    def acquire(self, timeout_ms, dest):
        self.calls.append(timeout_ms)
        step = self.script.pop(0) if self.script else 'timeout'
        if isinstance(step, Exception):
            raise step
        if step == 'timeout':
            return None
        if step == 'image':
            dest[...] = 100 + len(self.calls)
            return True, None
        return False, None                       # mouse only

    def close(self):
        self.closed = True


def grabber(make):
    gdi = FakeGdi()
    return capture.DxgiGrabber(duplicator=make, gdi=gdi), gdi


# 1. first frame, then no change, then mouse only, then a new image
plan = {'D1': ['image', 'timeout', 'mouse', 'image']}
g, gdi = grabber(lambda dev: FakeDup(dev, script=plan.get(dev)))
f1 = g.grab(0, 0, 8, 4, device='D1', wait=0.016)
check('first grab gives a DXGI frame with the cursor', g.api == 'DXGI' and f1 is not None and f1[0, 0, 0] == 255 and gdi.composed == 1)
check('first acquire waits long enough for the first picture', FakeDup.opened[-1].calls[0] == 500)
f2 = g.grab(0, 0, 8, 4, device='D1', wait=0.016)
check('no change: UNCHANGED, nothing copied', f2 is capture.UNCHANGED and gdi.composed == 1)
check('later acquires wait for the rest of the frame time', abs(FakeDup.opened[-1].calls[1] - 16) < 0.01)
f3 = g.grab(0, 0, 8, 4, device='D1', wait=0.016)
check('mouse only: same picture, cursor drawn again', f3 is not capture.UNCHANGED and gdi.composed == 2 and (f3[1:] == f1[1:]).all())
f4 = g.grab(0, 0, 8, 4, device='D1', wait=0.016)
check('new image is used', f4[2, 2, 0] != f1[2, 2, 0])
check('GDI was not used', gdi.grabs == 0)

# 2. lost access (mode change, UAC, lock screen): GDI for a moment, then DXGI again
FakeDup.opened.clear()
plan = {'D1': ['image', OSError('AcquireNextFrame: ACCESS_LOST 0x887A0026')]}
g, gdi = grabber(lambda dev: FakeDup(dev, script=plan.pop(dev, ['image'])))
g.grab(0, 0, 8, 4, device='D1')
f = g.grab(0, 0, 8, 4, device='D1')
check('lost access: this frame comes from GDI', g.api == 'GDI' and gdi.grabs == 1 and f is not None)
check('the duplication is closed', FakeDup.opened[0].closed and g.dup is None)
g.grab(0, 0, 8, 4, device='D1')
check('before the retry time GDI is used', gdi.grabs == 2 and len(FakeDup.opened) == 1)
g.retry_at = 0
g.grab(0, 0, 8, 4, device='D1')
check('after the retry time DXGI opens again', g.api == 'DXGI' and len(FakeDup.opened) == 2)

# 3. DXGI refused (no output, remote session): GDI, retry much later
def refuse(dev):
    raise OSError('no DXGI output for ' + dev)


g, gdi = grabber(refuse)
f = g.grab(0, 0, 8, 4, device='D9')
check('DXGI refused: GDI frame', g.api == 'GDI' and f is not None and gdi.grabs == 1)
check('next try is not soon', g.retry_at - capture.time.monotonic() > 5)

# 4. checks after opening: size, rotation, HDR format
for what, kw in (('size differs from the monitor', {'width': 16}),
                 ('rotated monitor', {'rotation': 2}),
                 ('HDR format without conversion', {'fmt': 10})):
    FakeDup.opened.clear()
    g, gdi = grabber(lambda dev, kw=kw: FakeDup(dev, script=['image'], **kw))
    g.grab(0, 0, 8, 4, device='D1')
    check(f'{what}: GDI is used and the duplication closed', g.api == 'GDI' and FakeDup.opened[0].closed)

# 5. monitor or size changes while streaming
FakeDup.opened.clear()
g, gdi = grabber(lambda dev: FakeDup(dev, width=8 if dev == 'D1' else 6, height=4, script=['image', 'image']))
g.grab(0, 0, 8, 4, device='D1')
g.grab(0, 0, 6, 4, device='D2')
check('another monitor: old duplication closed, new one opened',
      FakeDup.opened[0].closed and FakeDup.opened[1].device_name == 'D2' and g.api == 'DXGI')
g.grab(0, 0, 10, 4, device='D2')
check('new resolution: duplication reopened', FakeDup.opened[1].closed)

# 6. first acquire times out: take the picture with GDI
FakeDup.opened.clear()
g, gdi = grabber(lambda dev: FakeDup(dev, script=['timeout']))
f = g.grab(0, 0, 8, 4, device='D1')
check('no first picture: GDI frame instead of nothing', f is not None and f is not capture.UNCHANGED and gdi.grabs == 1)

# 7. GDI-only grabber and demo grabber accept the same call
check('GdiGrabber.grab takes device and wait', 'wait' in capture.GdiGrabber.grab.__code__.co_varnames)
check('DemoGrabber.grab takes device and wait', 'wait' in capture.DemoGrabber.grab.__code__.co_varnames)

print('ok: all checks passed' if not fails else f'{fails} check(s) failed')
sys.exit(1 if fails else 0)
