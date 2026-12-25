# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Display enumeration and resolution changes (Windows)."""
import os
import re
import subprocess
import time
from ctypes import byref, sizeof
from dataclasses import asdict, dataclass

import win32 as w

# Adapter / monitor names that indicate a virtual (indirect) display.
VIRTUAL_RE = re.compile(
    r'virtual|mttvdd|\bidd\b|indirect|spacedesk|usbmmidd|amyuni|parsec', re.I)


@dataclass(frozen=True)
class Monitor:
    device: str      # e.g. \\.\DISPLAY3
    left: int
    top: int
    width: int
    height: int
    primary: bool
    adapter: str     # display adapter name, e.g. "Virtual Display Driver"
    name: str        # monitor name, e.g. "Generic PnP Monitor"
    virtual: bool

    def label(self):
        kind = 'virtual' if self.virtual else ('main' if self.primary else 'display')
        short = self.device.replace('\\\\.\\', '')
        return f'{short} — {self.width}×{self.height} ({kind})'

    def to_json(self):
        d = asdict(self)
        d['label'] = self.label()
        return d


def _adapter_info():
    """Map \\\\.\\DISPLAYn -> (adapter string, monitor string, device id)."""
    out = {}
    i = 0
    while True:
        dd = w.DISPLAY_DEVICEW()
        dd.cb = sizeof(dd)
        if not w.EnumDisplayDevicesW(None, i, byref(dd), 0):
            break
        i += 1
        mon = w.DISPLAY_DEVICEW()
        mon.cb = sizeof(mon)
        mon_name = ''
        mon_id = ''
        if w.EnumDisplayDevicesW(dd.DeviceName, 0, byref(mon), 0):
            mon_name = mon.DeviceString
            mon_id = mon.DeviceID
        out[dd.DeviceName] = (dd.DeviceString, mon_name, dd.DeviceID + ' ' + mon_id)
    return out


def list_monitors():
    """All monitors attached to the desktop, sorted left-to-right."""
    found = []

    def _cb(hmon, _hdc, _rect, _lparam):
        info = w.MONITORINFOEXW()
        info.cbSize = sizeof(info)
        if w.GetMonitorInfoW(hmon, byref(info)):
            r = info.rcMonitor
            found.append((info.szDevice, r.left, r.top, r.right - r.left,
                          r.bottom - r.top, bool(info.dwFlags & w.MONITORINFOF_PRIMARY)))
        return 1

    proc = w.MONITORENUMPROC(_cb)  # keep a reference during the call
    w.EnumDisplayMonitors(None, None, proc, 0)
    adapters = _adapter_info()
    monitors = []
    for device, left, top, width, height, primary in found:
        adapter, name, ids = adapters.get(device, ('', '', ''))
        virtual = bool(VIRTUAL_RE.search(f'{adapter} {name} {ids}'))
        monitors.append(Monitor(device, left, top, width, height, primary,
                                adapter, name, virtual))
    monitors.sort(key=lambda m: (m.left, m.top))
    return monitors


def virtual_display_devices():
    """Display devices that look virtual: [(device, attached, primary)], attached or not."""
    out = []
    i = 0
    while True:
        dd = w.DISPLAY_DEVICEW()
        dd.cb = sizeof(dd)
        if not w.EnumDisplayDevicesW(None, i, byref(dd), 0):
            break
        i += 1
        mon = w.DISPLAY_DEVICEW()
        mon.cb = sizeof(mon)
        mon_text = ''
        if w.EnumDisplayDevicesW(dd.DeviceName, 0, byref(mon), 0):
            mon_text = f'{mon.DeviceString} {mon.DeviceID}'
        if VIRTUAL_RE.search(f'{dd.DeviceString} {dd.DeviceID} {mon_text}'):
            out.append((dd.DeviceName,
                        bool(dd.StateFlags & w.DISPLAY_DEVICE_ATTACHED_TO_DESKTOP),
                        bool(dd.StateFlags & w.DISPLAY_DEVICE_PRIMARY_DEVICE)))
    return out


def extend_desktop():
    """Same as Win+P -> Extend. Never turns a monitor off."""
    if not w.SetDisplayConfig:
        return False, 'SetDisplayConfig is not available'
    rc = w.SetDisplayConfig(0, None, 0, None, w.SDC_APPLY | w.SDC_TOPOLOGY_EXTEND)
    return rc == 0, f'code {rc}'


def _detach(device):
    dm = w.DEVMODEW()
    dm.dmSize = sizeof(dm)
    dm.dmFields = w.DM_POSITION | w.DM_PELSWIDTH | w.DM_PELSHEIGHT   # 0x0 = detach
    rc = w.ChangeDisplaySettingsExW(device, byref(dm), None,
                                    w.CDS_UPDATEREGISTRY | w.CDS_NORESET, None)
    if rc != w.DISP_CHANGE_SUCCESSFUL:
        return rc
    return w.ChangeDisplaySettingsExW(None, None, None, 0, None)


def set_primary(device, monitors_fn=None, change_fn=None):
    """Make `device` the main display: move every monitor so that it sits at (0, 0)."""
    monitors_fn = monitors_fn or list_monitors
    change_fn = change_fn or _move_monitor
    mons = monitors_fn()
    target = next((x for x in mons if x.device == device), None)
    if target is None:
        return False, 'display not found'
    if target.primary:
        return True, 'already the main display'
    dx, dy = target.left, target.top
    for m in sorted(mons, key=lambda x: x.device != device):    # the new main display first
        rc = change_fn(m.device, m.left - dx, m.top - dy, m.device == device)
        if rc != w.DISP_CHANGE_SUCCESSFUL:
            w.ChangeDisplaySettingsExW(None, None, None, 0, None)
            return False, f'Windows refused: {w.DISP_CHANGE_MESSAGES.get(rc, rc)}'
    rc = w.ChangeDisplaySettingsExW(None, None, None, 0, None)
    return rc == w.DISP_CHANGE_SUCCESSFUL, f'code {rc}'


def ensure_physical_primary(monitors_fn=None, primary_fn=None):
    """If a virtual monitor became the main display while a physical one is on,
    give the main display back to the physical one. Returns (changed, message)."""
    monitors_fn = monitors_fn or list_monitors
    primary_fn = primary_fn or set_primary
    mons = monitors_fn()
    main = next((x for x in mons if x.primary), None)
    physical = [x for x in mons if not x.virtual]
    if main is None or not main.virtual or not physical:
        return False, 'ok'
    ok, msg = primary_fn(physical[0].device)
    return ok, msg


def _move_monitor(device, left, top, primary):
    dm = w.DEVMODEW()
    dm.dmSize = sizeof(dm)
    if not w.EnumDisplaySettingsExW(device, w.ENUM_CURRENT_SETTINGS, byref(dm), 0):
        return w.DISP_CHANGE_FAILED
    dm.dmFields = w.DM_POSITION
    dm.dmPosition.x = left
    dm.dmPosition.y = top
    flags = w.CDS_UPDATEREGISTRY | w.CDS_NORESET | (w.CDS_SET_PRIMARY if primary else 0)
    return w.ChangeDisplaySettingsExW(device, byref(dm), None, flags, None)


def detach_virtual(device, monitors_fn=None, detach_fn=None, extend_fn=None, primary_fn=None):
    """Turn off one virtual monitor so its windows move to the remaining screens.

    Safety: only if a physical monitor stays on. If the virtual monitor is the main
    display, a physical one becomes the main display first. If afterwards no physical
    monitor is on, switch back to Extend."""
    monitors_fn = monitors_fn or list_monitors
    detach_fn = detach_fn or _detach
    extend_fn = extend_fn or extend_desktop
    primary_fn = primary_fn or set_primary
    mons = monitors_fn()
    m = next((x for x in mons if x.device == device), None)
    if m is None:
        return True, 'already off'
    if not m.virtual:
        return False, 'not a virtual display'
    physical = [x for x in mons if x.device != device and not x.virtual]
    if not physical:
        return False, 'no physical display would be left'
    if m.primary:
        ok, msg = primary_fn(physical[0].device)
        if not ok:
            return False, f'it is the main display and the main display could not be moved ({msg})'
        mons = monitors_fn()
        m = next((x for x in mons if x.device == device), None)
        if m is None:
            return True, 'off'
    rc = detach_fn(device)
    if rc != w.DISP_CHANGE_SUCCESSFUL:
        return False, f'Windows refused: {w.DISP_CHANGE_MESSAGES.get(rc, rc)}'
    after = monitors_fn()
    if not any(not x.virtual for x in after):
        extend_fn()
        return False, 'no physical display was left after that — restored Extend'
    return True, 'off'


def list_modes(device):
    """Set of (width, height) modes the display driver offers."""
    modes = set()
    i = 0
    while True:
        dm = w.DEVMODEW()
        dm.dmSize = sizeof(dm)
        if not w.EnumDisplaySettingsExW(device, i, byref(dm), 0):
            break
        i += 1
        if dm.dmBitsPerPel in (0, 32):
            modes.add((dm.dmPelsWidth, dm.dmPelsHeight))
    return modes


def _current_mode(device):
    dm = w.DEVMODEW()
    dm.dmSize = sizeof(dm)
    if not w.EnumDisplaySettingsExW(device, w.ENUM_CURRENT_SETTINGS, byref(dm), 0):
        return None
    return dm


def list_rates(device, width=None, height=None):
    """Refresh rates (Hz) the driver offers at width x height (default: the current resolution)."""
    if width is None:
        dm = _current_mode(device)
        if dm is None:
            return set()
        width, height = dm.dmPelsWidth, dm.dmPelsHeight
    rates = set()
    i = 0
    while True:
        dm = w.DEVMODEW()
        dm.dmSize = sizeof(dm)
        if not w.EnumDisplaySettingsExW(device, i, byref(dm), 0):
            break
        i += 1
        if (dm.dmPelsWidth, dm.dmPelsHeight) == (width, height) and dm.dmBitsPerPel in (0, 32) \
                and dm.dmDisplayFrequency > 1:
            rates.add(int(dm.dmDisplayFrequency))
    return rates


def current_rate(device):
    dm = _current_mode(device)
    return int(dm.dmDisplayFrequency) if dm is not None else 0


def set_rate(device, hz):
    """Switch `device` to `hz` at its current resolution. Returns (ok, message)."""
    dm = _current_mode(device)
    if dm is None:
        return False, 'could not read the current display mode'
    if dm.dmDisplayFrequency == hz:
        return True, f'already {hz} Hz'
    dm.dmDisplayFrequency = hz
    dm.dmFields = w.DM_PELSWIDTH | w.DM_PELSHEIGHT | w.DM_DISPLAYFREQUENCY
    rc = w.ChangeDisplaySettingsExW(device, byref(dm), None, w.CDS_UPDATEREGISTRY, None)
    if rc == w.DISP_CHANGE_SUCCESSFUL:
        return True, f'{hz} Hz'
    return False, f'Windows did not apply {hz} Hz: {w.DISP_CHANGE_MESSAGES.get(rc, rc)}'


def set_resolution(device, width, height):
    """Switch `device` to width x height, keeping its refresh rate when the new mode has it.
    Returns (ok, message)."""
    dm = _current_mode(device)
    if dm is None:
        return False, 'could not read the current display mode'
    if (dm.dmPelsWidth, dm.dmPelsHeight) == (width, height):
        return True, f'The resolution is already {width}×{height}'
    if (width, height) not in list_modes(device):
        return False, f'The driver does not offer {width}×{height}'
    hz = int(dm.dmDisplayFrequency)
    dm.dmPelsWidth = width
    dm.dmPelsHeight = height
    dm.dmFields = w.DM_PELSWIDTH | w.DM_PELSHEIGHT
    if hz > 1 and hz in list_rates(device, width, height):
        dm.dmFields |= w.DM_DISPLAYFREQUENCY
    rc = w.ChangeDisplaySettingsExW(device, byref(dm), None, w.CDS_UPDATEREGISTRY, None)
    if rc == w.DISP_CHANGE_SUCCESSFUL:
        return True, f'Resolution set to {width}×{height}'
    return False, f'Windows did not apply {width}×{height}: {w.DISP_CHANGE_MESSAGES.get(rc, rc)}'


# --------------------------------------------------------------------------
# Power of the virtual display device.
#
# The Virtual Display Driver is a monitor that is always plugged in. When it is only
# detached, Windows can attach it again by itself, e.g. when a different physical
# monitor or a projector is connected (a new set of displays gets the default layout,
# Extend). So RiftScreen switches the device itself off when it stops and on when it
# starts. Switching a device needs administrator rights; the driver setup (vdd.ps1,
# which runs elevated) creates two scheduled tasks that do only that, and lets any
# signed-in user run them, so RiftScreen needs no UAC prompt.
TASK_ON = 'RiftScreen Virtual Display On'
TASK_OFF = 'RiftScreen Virtual Display Off'
_managed = {'value': None, 'at': 0.0}


def _schtasks(*args, timeout=15):
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    exe = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'schtasks.exe')
    try:
        return subprocess.run([exe, *args], capture_output=True, timeout=timeout, creationflags=flags).returncode
    except (OSError, subprocess.SubprocessError):
        return -1


def power_managed(max_age=10.0):
    """True when the on/off tasks exist (checked at most every max_age seconds)."""
    now = time.monotonic()
    if _managed['value'] is None or now - _managed['at'] > max_age:
        _managed['value'] = (_schtasks('/query', '/tn', TASK_ON) == 0
                             and _schtasks('/query', '/tn', TASK_OFF) == 0)
        _managed['at'] = now
    return _managed['value']


def set_device_power(on, wait=12.0, devices_fn=None, run_fn=None, sleep=time.sleep):
    """Switch the virtual display device on or off and wait until Windows shows the change.
    Returns (ok, message)."""
    devices_fn = devices_fn or virtual_display_devices
    run_fn = run_fn or (lambda name: _schtasks('/run', '/tn', name))
    present = bool(devices_fn())
    if present == on:
        return True, 'already on' if on else 'already off'
    rc = run_fn(TASK_ON if on else TASK_OFF)
    if rc != 0:
        return False, f'the scheduled task did not start (code {rc})'
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        sleep(0.25)
        if bool(devices_fn()) == on:
            return True, 'on' if on else 'off'
    return False, 'Windows did not apply the change in time'
