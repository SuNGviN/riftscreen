# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Screen capture: GDI grabber for Windows, a test-pattern source for demo mode,
and a background worker that follows the chosen monitor and publishes frames."""
import ctypes
import logging
import threading
import time
from ctypes import byref, c_void_p, sizeof
from dataclasses import dataclass
from typing import Optional

import numpy as np

import win32 as w
from monitors import Monitor

log = logging.getLogger('riftscreen.capture')


@dataclass(frozen=True)
class Geometry:
    device: str
    left: int
    top: int
    width: int
    height: int
    virtual: bool
    fallback: bool   # True when "auto" found no virtual monitor and shows the primary one
    label: str

    def to_json(self):
        return {'device': self.device, 'left': self.left, 'top': self.top,
                'width': self.width, 'height': self.height, 'virtual': self.virtual,
                'fallback': self.fallback, 'label': self.label}


@dataclass(frozen=True)
class FrameState:
    seq: int
    frame: Optional[np.ndarray]   # (h, w, 4) uint8 BGRX, or None when the monitor is gone
    geom: Optional[Geometry]


# --------------------------------------------------------------------------
# Windows GDI grabber
# --------------------------------------------------------------------------
class GdiGrabber:
    """BitBlt from the desktop DC into a DIB section, then draw the cursor on top."""

    def __init__(self, draw_cursor=True, captureblt=True):
        self.draw_cursor = draw_cursor
        self.rop = w.SRCCOPY | (w.CAPTUREBLT if captureblt else 0)
        self.hdc_screen = w.GetDC(None)
        if not self.hdc_screen:
            raise OSError('GetDC(NULL) failed')
        self.hdc_mem = w.CreateCompatibleDC(self.hdc_screen)
        self.hbmp = None
        self.old_bmp = None
        self.size = None
        self.view = None
        self._hotspots = {}

    def _ensure(self, width, height):
        if self.size == (width, height):
            return
        self._free_bitmap()
        bmi = w.BITMAPINFO()
        hdr = bmi.bmiHeader
        hdr.biSize = sizeof(w.BITMAPINFOHEADER)
        hdr.biWidth = width
        hdr.biHeight = -height          # top-down rows
        hdr.biPlanes = 1
        hdr.biBitCount = 32
        hdr.biCompression = w.BI_RGB
        bits = c_void_p()
        hbmp = w.CreateDIBSection(self.hdc_mem, byref(bmi), w.DIB_RGB_COLORS,
                                  byref(bits), None, 0)
        if not hbmp or not bits.value:
            raise OSError('CreateDIBSection failed')
        self.old_bmp = w.SelectObject(self.hdc_mem, hbmp)
        self.hbmp = hbmp
        buf = (ctypes.c_uint8 * (width * height * 4)).from_address(bits.value)
        self.view = np.frombuffer(buf, dtype=np.uint8).reshape(height, width, 4)
        self.size = (width, height)

    def _free_bitmap(self):
        if self.hbmp:
            self.view = None
            if self.old_bmp:
                w.SelectObject(self.hdc_mem, self.old_bmp)
            w.DeleteObject(self.hbmp)
        self.hbmp = self.old_bmp = self.size = None

    def _hotspot(self, hcursor):
        hs = self._hotspots.get(hcursor)
        if hs is None:
            ii = w.ICONINFO()
            hs = (0, 0)
            if w.GetIconInfo(hcursor, byref(ii)):
                hs = (ii.xHotspot, ii.yHotspot)
                if ii.hbmMask:
                    w.DeleteObject(ii.hbmMask)
                if ii.hbmColor:
                    w.DeleteObject(ii.hbmColor)
            if len(self._hotspots) > 256:
                self._hotspots.clear()
            self._hotspots[hcursor] = hs
        return hs

    def _paint_cursor(self, left, top, width, height):
        ci = w.CURSORINFO()
        ci.cbSize = sizeof(ci)
        if not w.GetCursorInfo(byref(ci)) or not (ci.flags & w.CURSOR_SHOWING) or not ci.hCursor:
            return
        x = ci.ptScreenPos.x - left
        y = ci.ptScreenPos.y - top
        if 0 <= x < width and 0 <= y < height:   # cursor is on this monitor
            hx, hy = self._hotspot(ci.hCursor)
            w.DrawIconEx(self.hdc_mem, x - hx, y - hy, ci.hCursor, 0, 0, 0, None, w.DI_NORMAL)

    def grab(self, left, top, width, height):
        self._ensure(width, height)
        if not w.BitBlt(self.hdc_mem, 0, 0, width, height,
                        self.hdc_screen, left, top, self.rop):
            return None   # e.g. secure desktop (UAC / lock screen)
        if self.draw_cursor:
            self._paint_cursor(left, top, width, height)
        w.GdiFlush()
        return self.view.copy()

    def close(self):
        self._free_bitmap()
        if self.hdc_mem:
            w.DeleteDC(self.hdc_mem)
            self.hdc_mem = None
        if self.hdc_screen:
            w.ReleaseDC(None, self.hdc_screen)
            self.hdc_screen = None


class WindowsProvider:
    kind = 'windows'

    def __init__(self, draw_cursor=True, captureblt=True):
        import injector
        import monitors
        self._monitors = monitors
        self.draw_cursor = draw_cursor
        self.captureblt = captureblt
        self.injector = injector.WinInjector()

    def list_monitors(self):
        return self._monitors.list_monitors()

    def list_modes(self, device):
        return self._monitors.list_modes(device)

    def set_resolution(self, device, width, height):
        return self._monitors.set_resolution(device, width, height)

    def make_grabber(self):
        return GdiGrabber(self.draw_cursor, self.captureblt)

    def ensure_extended(self):
        """If a virtual monitor exists but is switched off, do Win+P -> Extend.
        Returns the list of virtual devices that were turned on."""
        devices = self._monitors.virtual_display_devices()
        off = [d for d, attached, _ in devices if not attached]
        if not devices or not off:
            if devices:
                self.keep_physical_primary()
            return []
        ok, msg = self._monitors.extend_desktop()
        if not ok:
            log.warning('could not switch to Extend: %s', msg)
            return []
        for _ in range(20):                          # wait for the new layout to appear
            time.sleep(0.1)
            attached = {m.device for m in self.list_monitors()}
            if any(d in attached for d in off):
                break
        attached = {m.device for m in self.list_monitors()}
        self.keep_physical_primary()
        return [d for d in off if d in attached]

    def keep_physical_primary(self):
        try:
            changed, msg = self._monitors.ensure_physical_primary()
            if changed:
                log.info('the virtual display had become the main display — moved it back (%s)', msg)
        except Exception:
            log.exception('could not check the main display')

    def detach_virtual(self, device):
        return self._monitors.detach_virtual(device)

    def power_managed(self):
        return self._monitors.power_managed()

    def power_virtual(self, on, wait=12.0):
        """Switch the virtual display device on/off (see monitors.set_device_power)."""
        return self._monitors.set_device_power(on, wait=wait)


# --------------------------------------------------------------------------
# Demo source (works on any OS): animated test pattern + echo of input events
# --------------------------------------------------------------------------
class DemoState:
    def __init__(self, width, height):
        self.width, self.height = width, height
        self.pointer = (width // 2, height // 2)
        self.buttons = set()
        self.clicks = 0
        self.wheel = 0
        self.keys = []
        self.events = 0


class DemoInjector:
    def __init__(self, state):
        self.s = state

    def move(self, x, y):
        self.s.pointer = (int(x), int(y))
        self.s.events += 1
        return True

    def button(self, button, down):
        self.s.events += 1
        if down:
            self.s.buttons.add(button)
            self.s.clicks += 1
        else:
            self.s.buttons.discard(button)
        return True

    def wheel(self, dy=0, dx=0):
        self.s.wheel += int(dy)
        self.s.events += 1
        return True

    def key(self, code, down):
        if down:
            self.s.keys = (self.s.keys + [code])[-6:]
        self.s.events += 1
        return True


class DemoGrabber:
    def __init__(self, state):
        from PIL import ImageFont
        self.s = state
        self.t0 = time.monotonic()
        self._bg = None
        self.font = self.small = None
        for name in ('segoeui.ttf', 'arial.ttf', 'DejaVuSans.ttf',
                     '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
            try:
                self.font = ImageFont.truetype(name, 28)
                self.small = ImageFont.truetype(name, 18)
                break
            except OSError:
                continue
        self.cyrillic = self.font is not None
        if not self.cyrillic:          # Pillow's built-in font has no Cyrillic
            try:
                self.font = ImageFont.load_default(size=28)
                self.small = ImageFont.load_default(size=18)
            except TypeError:          # Pillow < 10.1
                self.font = self.small = ImageFont.load_default()

    def _background(self, width, height):
        if self._bg is None or self._bg.shape[:2] != (height, width):
            yy, xx = np.mgrid[0:height, 0:width]
            bg = np.zeros((height, width, 3), np.uint8)
            bg[..., 0] = (40 + 60 * xx / max(1, width)).astype(np.uint8)
            bg[..., 1] = (30 + 40 * yy / max(1, height)).astype(np.uint8)
            bg[..., 2] = 70
            bg[::100, :] = (90, 90, 110)
            bg[:, ::100] = (90, 90, 110)
            self._bg = bg
        return self._bg

    def grab(self, left, top, width, height):
        from PIL import Image, ImageDraw
        t = time.monotonic() - self.t0
        # 8 s of motion ("video"), then 6 s of a still picture
        cycle, pos = divmod(t, 14.0)
        moving = pos < 8.0
        tm = cycle * 14.0 + min(pos, 8.0)
        img = Image.fromarray(self._background(width, height).copy())
        d = ImageDraw.Draw(img)
        # bouncing box
        bx = int((width - 160) * (0.5 + 0.5 * np.sin(tm * 0.9)))
        by = int((height - 160) * (0.5 + 0.5 * np.sin(tm * 1.3 + 1)))
        d.rounded_rectangle([bx, by, bx + 160, by + 160], 24, fill=(230, 120, 60))
        # "video" area with noise
        nh, nw = min(180, height // 4), min(320, width // 4)
        noise = (np.random.default_rng(int(tm * 30)).integers(0, 255, (nh, nw, 3))).astype(np.uint8)
        img.paste(Image.fromarray(noise), (width - nw - 20, height - nh - 20))
        d.text((30, 30), 'RiftScreen — demo mode',
               fill=(255, 255, 255), font=self.font)
        phase = 'motion' if moving else 'still'
        d.text((30, 72), time.strftime('%H:%M:%S') + '   ' + phase,
               fill=(200, 230, 255), font=self.font)
        s = self.s
        labels = ('clicks', 'wheel', 'buttons', 'keys')
        info = (f'{labels[0]}: {s.clicks}   {labels[1]}: {s.wheel}   '
                f'{labels[2]}: {sorted(s.buttons)}   {labels[3]}: {" ".join(s.keys)}')
        d.text((30, 114), info, fill=(255, 255, 160), font=self.small)
        px, py = s.pointer
        color = (255, 60, 60) if s.buttons else (60, 255, 120)
        d.ellipse([px - 12, py - 12, px + 12, py + 12], outline=color, width=4)
        d.line([px - 22, py, px + 22, py], fill=color, width=2)
        d.line([px, py - 22, px, py + 22], fill=color, width=2)
        rgb = np.asarray(img)
        frame = np.empty((height, width, 4), np.uint8)
        frame[..., 0] = rgb[..., 2]
        frame[..., 1] = rgb[..., 1]
        frame[..., 2] = rgb[..., 0]
        frame[..., 3] = 255
        return frame

    def close(self):
        pass


class DemoProvider:
    kind = 'demo'

    def __init__(self, width=1280, height=720):
        self.state = DemoState(width, height)
        self.injector = DemoInjector(self.state)

    def list_monitors(self):
        s = self.state
        return [Monitor('DEMO', 0, 0, s.width, s.height, True,
                        'RiftScreen demo', 'Test pattern', True)]

    def list_modes(self, device):
        return {(1280, 720), (1920, 1080), (1366, 768), (2560, 1600), (2360, 1640)}

    def set_resolution(self, device, width, height):
        if (width, height) not in self.list_modes(device):
            return False, f'The driver does not offer {width}×{height}'
        self.state.width, self.state.height = width, height
        return True, f'Resolution set to {width}×{height} (demo)'

    def make_grabber(self):
        return DemoGrabber(self.state)

    def ensure_extended(self):
        return []

    def detach_virtual(self, device):
        return True, 'demo'

    def power_managed(self):
        return False

    def power_virtual(self, on, wait=12.0):
        return True, 'demo'


# --------------------------------------------------------------------------
# Worker thread: one per streamed monitor, shared by all clients watching it
# --------------------------------------------------------------------------
def resolve_target(key, monitors):
    """key is 'auto' or a device name. Returns (Monitor or None, fallback flag)."""
    if not monitors:
        return None, False
    if key == 'auto':
        virtual = [m for m in monitors if m.virtual]
        if virtual:
            return virtual[0], False
        primary = next((m for m in monitors if m.primary), monitors[0])
        return primary, True
    return next((m for m in monitors if m.device == key), None), False


class CaptureWorker(threading.Thread):
    ENUM_INTERVAL = 1.0   # re-check monitor layout (Win+P, resolution changes)

    def __init__(self, key, provider, fps, notify):
        super().__init__(name=f'capture-{key}', daemon=True)
        self.key = key
        self.provider = provider
        self.period = 1.0 / max(1, fps)
        self.notify = notify
        self.state = FrameState(0, None, None)
        self._stop_evt = threading.Event()
        self.grab_fps = 0.0       # captures per second
        self.change_fps = 0.0     # changed frames per second
        self.grab_ms = 0.0        # average time of one capture

    def stop(self):
        self._stop_evt.set()

    def _publish(self, frame, geom):
        self.state = FrameState(self.state.seq + 1, frame, geom)
        self.notify(self.key)

    def run(self):
        try:
            grabber = self.provider.make_grabber()
        except Exception:
            log.exception('cannot start capture')
            return
        geom = None
        prev = None
        next_enum = 0.0
        fails = 0
        n_grab = n_change = 0
        grab_time = 0.0
        window = time.perf_counter()
        try:
            while not self._stop_evt.is_set():
                t0 = time.perf_counter()
                if t0 >= next_enum:
                    next_enum = t0 + self.ENUM_INTERVAL
                    try:
                        mon, fallback = resolve_target(self.key, self.provider.list_monitors())
                    except Exception:
                        log.exception('monitor enumeration failed')
                        mon, fallback = None, False
                    new_geom = None
                    if mon and mon.width > 0 and mon.height > 0:
                        new_geom = Geometry(mon.device, mon.left, mon.top, mon.width,
                                            mon.height, mon.virtual, fallback, mon.label())
                    if new_geom != geom:
                        geom, prev = new_geom, None
                        if geom is None:
                            log.info('monitor %s is not available', self.key)
                            self._publish(None, None)
                        else:
                            log.info('streaming %s', geom.label)
                if geom is None:
                    self._stop_evt.wait(0.5)
                    continue
                g0 = time.perf_counter()
                try:
                    frame = grabber.grab(geom.left, geom.top, geom.width, geom.height)
                except Exception:
                    log.exception('capture failed')
                    frame = None
                n_grab += 1
                grab_time += time.perf_counter() - g0
                if g0 - window >= 1.0:
                    span = g0 - window
                    self.grab_fps, self.change_fps = n_grab / span, n_change / span
                    self.grab_ms = 1000 * grab_time / max(1, n_grab)
                    n_grab = n_change = 0
                    grab_time = 0.0
                    window = g0
                if frame is None:
                    fails += 1
                    if fails % 30 == 1:
                        log.warning('capture returned nothing (secure desktop?)')
                    next_enum = 0.0
                    self._stop_evt.wait(0.2)
                    continue
                fails = 0
                if prev is None or not np.array_equal(frame, prev):
                    prev = frame
                    n_change += 1
                    self._publish(frame, geom)
                dt = time.perf_counter() - t0
                self._stop_evt.wait(max(0.0, self.period - dt))
        finally:
            grabber.close()
