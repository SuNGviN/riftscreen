# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Checks that the window keeps the size and place the person chose: changes while dragging
or from the size button stay, any other change is undone. Windows calls are faked."""
import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))
import app  # noqa: E402

rect = [100, 100, 900, 700]          # left, top, right, bottom of the fake window
placed = []


def fake_rect(hwnd, ref):
    r = ref._obj
    r.left, r.top, r.right, r.bottom = rect


fake = types.SimpleNamespace(
    IsIconic=lambda h: False, IsZoomed=lambda h: False, GetWindowRect=fake_rect,
    GetDpiForWindow=lambda h: 96, RECT=app.win32.RECT)
for name, value in vars(fake).items():
    setattr(app.win32, name, value)


class Sizer(app.WindowSizer):
    def _hwnd(self):
        return 1

    def _place(self, hwnd, size, pos=None):
        placed.append((size, pos))


sizer = Sizer(types.SimpleNamespace(native=None))
ran = []
sys.modules['System'] = types.SimpleNamespace(Action=lambda fn: fn)
sizer.window = types.SimpleNamespace(native=types.SimpleNamespace(BeginInvoke=lambda fn: ran.append(fn) or fn()))

fails = 0


def check(what, ok):
    global fails
    print(('ok   ' if ok else 'FAIL ') + what)
    fails += not ok


sizer._size_changed(1)
check('first size and place are remembered', sizer.user_size == (800, 600) and sizer.user_pos == (100, 100))

sizer._moving = True
rect[:] = [100, 100, 600, 500]
sizer._size_changed(1)
sizer._moving = False
check('dragging an edge sets a new size', sizer.user_size == (500, 400))

rect[:] = [100, 100, 900, 700]      # Windows puts back an older size (virtual display came)
sizer._size_changed(1)
check('a size change by Windows is undone', placed == [((500, 400), (100, 100))])
check('the chosen size stays', sizer.user_size == (500, 400))

placed.clear()
rect[:] = [300, 50, 800, 450]       # Windows moves the window (same size)
sizer._size_changed(1)
check('a move by Windows is undone', placed == [((500, 400), (100, 100))])

placed.clear()
sizer._moving = True
rect[:] = [300, 50, 800, 450]       # the person drags it there
sizer._size_changed(1)
sizer._moving = False
sizer._size_changed(1)
check('dragging the window sets a new place', sizer.user_pos == (300, 50) and placed == [])

sizer._fixing = True
rect[:] = [100, 100, 1160, 1080]
sizer._size_changed(1)
sizer._fixing = False
check('our own resizing is not undone', placed == [])

# Before a move: Windows is told not to move or resize the window on its own
W = app.win32
sizer.user_size, sizer.user_pos, sizer.user_scale = (500, 400), (100, 100), 1.0


def changing(x, y, cx, cy, flags=0):
    wpos = W.WINDOWPOS(x=x, y=y, cx=cx, cy=cy, flags=flags)
    sizer._hold_place(1, wpos)
    return wpos.flags & (W.SWP_NOMOVE | W.SWP_NOSIZE) == (W.SWP_NOMOVE | W.SWP_NOSIZE)


check('a move by Windows is stopped before it happens', changing(800, 30, 1044, 941))
check('the same place and size go through', not changing(100, 100, 500, 400))
check('minimizing goes through', not changing(-32000, -32000, 160, 28))
sizer._moving = True
check('dragging goes through', not changing(800, 30, 500, 400))
sizer._moving = False
sizer._fixing = True
check('the size button goes through', not changing(100, 100, 1060, 980))
sizer._fixing = False
app.win32.GetDpiForWindow = lambda h: 144
check('a change of monitor scaling goes through', not changing(100, 100, 750, 600))
app.win32.GetDpiForWindow = lambda h: 96

print('ok: all checks passed' if not fails else f'{fails} check(s) failed')
sys.exit(1 if fails else 0)
