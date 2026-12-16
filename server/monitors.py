"""Display enumeration and resolution changes (Windows)."""
import re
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


def detach_virtual(device, monitors_fn=None, detach_fn=None, extend_fn=None):
    """Turn off one virtual monitor so its windows move to the remaining screens.

    Safety: never the primary display, only if a physical monitor stays on,
    and if afterwards no physical monitor is on, switch back to Extend."""
    monitors_fn = monitors_fn or list_monitors
    detach_fn = detach_fn or _detach
    extend_fn = extend_fn or extend_desktop
    mons = monitors_fn()
    m = next((x for x in mons if x.device == device), None)
    if m is None:
        return True, 'already off'
    if not m.virtual:
        return False, 'not a virtual display'
    if m.primary:
        return False, 'it is the main display, not turning it off'
    if not any(x.device != device and not x.virtual for x in mons):
        return False, 'no physical display would be left'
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


def set_resolution(device, width, height):
    """Switch `device` to width x height. Returns (ok, message)."""
    dm = w.DEVMODEW()
    dm.dmSize = sizeof(dm)
    if not w.EnumDisplaySettingsExW(device, w.ENUM_CURRENT_SETTINGS, byref(dm), 0):
        return False, 'could not read the current display mode'
    if (dm.dmPelsWidth, dm.dmPelsHeight) == (width, height):
        return True, f'The resolution is already {width}×{height}'
    if (width, height) not in list_modes(device):
        return False, f'The driver does not offer {width}×{height}'
    dm.dmPelsWidth = width
    dm.dmPelsHeight = height
    dm.dmFields = w.DM_PELSWIDTH | w.DM_PELSHEIGHT
    rc = w.ChangeDisplaySettingsExW(device, byref(dm), None, w.CDS_UPDATEREGISTRY, None)
    if rc == w.DISP_CHANGE_SUCCESSFUL:
        return True, f'Resolution set to {width}×{height}'
    return False, f'Windows did not apply {width}×{height}: {w.DISP_CHANGE_MESSAGES.get(rc, rc)}'
