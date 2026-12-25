# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Minimal ctypes bindings for the WinAPI calls RiftScreen needs.

Structures are declared with fixed-width types (not ctypes.wintypes), so their
sizes match Windows x64 exactly. DLL functions are bound only on Windows;
on other platforms the module still imports (used by the demo mode and tests).
"""
import ctypes
import sys
import threading
from ctypes import (POINTER, Structure, Union, c_int, c_int16, c_int32,
                    c_size_t, c_ssize_t, c_uint16, c_uint32, c_void_p)

IS_WINDOWS = sys.platform == 'win32'

WCHAR = ctypes.c_wchar if IS_WINDOWS else c_uint16  # 2 bytes on Windows
BOOL = c_int32
DWORD = c_uint32
LONG = c_int32
WORD = c_uint16
UINT = c_uint32
HANDLE = c_void_p
ULONG_PTR = c_size_t
LPARAM = c_ssize_t

# --- constants -------------------------------------------------------------
SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
DIB_RGB_COLORS = 0
BI_RGB = 0
CURSOR_SHOWING = 0x00000001
DI_NORMAL = 0x0003
MONITORINFOF_PRIMARY = 0x00000001
DISPLAY_DEVICE_ATTACHED_TO_DESKTOP = 0x00000001
DISPLAY_DEVICE_PRIMARY_DEVICE = 0x00000004
DM_POSITION = 0x00000020
CDS_NORESET = 0x10000000
SDC_TOPOLOGY_EXTEND = 0x00000004
SDC_APPLY = 0x00000080
ENUM_CURRENT_SETTINGS = 0xFFFFFFFF
DM_PELSWIDTH = 0x00080000
DM_PELSHEIGHT = 0x00100000
DM_DISPLAYFREQUENCY = 0x00400000
CDS_UPDATEREGISTRY = 0x00000001
CDS_SET_PRIMARY = 0x00000010
DISP_CHANGE_FAILED = -1
ERROR_ALREADY_EXISTS = 183
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000
DISP_CHANGE_SUCCESSFUL = 0
DISP_CHANGE_MESSAGES = {
    1: 'restart needed',
    -1: 'the driver rejected the mode',
    -2: 'mode not supported',
    -3: 'could not write to the registry',
    -4: 'bad flags',
    -5: 'bad parameters',
    -6: 'mode incompatible with DualView',
}

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_XDOWN = 0x0080
MOUSEEVENTF_XUP = 0x0100
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000
XBUTTON1 = 0x0001
XBUTTON2 = 0x0002
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
MAPVK_VK_TO_VSC = 0
MONITOR_DEFAULTTONEAREST = 2
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SW_RESTORE = 9
# window frame
GWL_STYLE = -16
GWLP_WNDPROC = -4
WS_CAPTION = 0x00C00000
WS_SYSMENU = 0x00080000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_FRAMECHANGED = 0x0020
WM_NCCALCSIZE = 0x0083
WM_DISPLAYCHANGE = 0x007E
WM_WINDOWPOSCHANGING = 0x0046
WM_ENTERSIZEMOVE = 0x0231
WM_EXITSIZEMOVE = 0x0232
WM_WINDOWPOSCHANGED = 0x0047
WM_NCACTIVATE = 0x0086
WM_NCLBUTTONDOWN = 0x00A1
VK_LBUTTON = 0x01
HTCAPTION, HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT, HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = (
    2, 10, 11, 12, 13, 14, 15, 16, 17)


# --- structures ------------------------------------------------------------
class RECT(Structure):
    _fields_ = [('left', LONG), ('top', LONG), ('right', LONG), ('bottom', LONG)]


class POINT(Structure):
    _fields_ = [('x', LONG), ('y', LONG)]


class MONITORINFOEXW(Structure):
    _fields_ = [('cbSize', DWORD), ('rcMonitor', RECT), ('rcWork', RECT),
                ('dwFlags', DWORD), ('szDevice', WCHAR * 32)]


class DISPLAY_DEVICEW(Structure):
    _fields_ = [('cb', DWORD), ('DeviceName', WCHAR * 32),
                ('DeviceString', WCHAR * 128), ('StateFlags', DWORD),
                ('DeviceID', WCHAR * 128), ('DeviceKey', WCHAR * 128)]


class DEVMODEW(Structure):
    # display variant of the DEVMODEW unions; 220 bytes
    _fields_ = [
        ('dmDeviceName', WCHAR * 32),
        ('dmSpecVersion', WORD), ('dmDriverVersion', WORD),
        ('dmSize', WORD), ('dmDriverExtra', WORD),
        ('dmFields', DWORD),
        ('dmPosition', POINT),
        ('dmDisplayOrientation', DWORD), ('dmDisplayFixedOutput', DWORD),
        ('dmColor', c_int16), ('dmDuplex', c_int16), ('dmYResolution', c_int16),
        ('dmTTOption', c_int16), ('dmCollate', c_int16),
        ('dmFormName', WCHAR * 32),
        ('dmLogPixels', WORD),
        ('dmBitsPerPel', DWORD), ('dmPelsWidth', DWORD), ('dmPelsHeight', DWORD),
        ('dmDisplayFlags', DWORD), ('dmDisplayFrequency', DWORD),
        ('dmICMMethod', DWORD), ('dmICMIntent', DWORD), ('dmMediaType', DWORD),
        ('dmDitherType', DWORD), ('dmReserved1', DWORD), ('dmReserved2', DWORD),
        ('dmPanningWidth', DWORD), ('dmPanningHeight', DWORD),
    ]


class BITMAPINFOHEADER(Structure):
    _fields_ = [('biSize', DWORD), ('biWidth', LONG), ('biHeight', LONG),
                ('biPlanes', WORD), ('biBitCount', WORD), ('biCompression', DWORD),
                ('biSizeImage', DWORD), ('biXPelsPerMeter', LONG),
                ('biYPelsPerMeter', LONG), ('biClrUsed', DWORD),
                ('biClrImportant', DWORD)]


class BITMAPINFO(Structure):
    _fields_ = [('bmiHeader', BITMAPINFOHEADER), ('bmiColors', DWORD * 1)]


class CURSORINFO(Structure):
    _fields_ = [('cbSize', DWORD), ('flags', DWORD), ('hCursor', HANDLE),
                ('ptScreenPos', POINT)]


class ICONINFO(Structure):
    _fields_ = [('fIcon', BOOL), ('xHotspot', DWORD), ('yHotspot', DWORD),
                ('hbmMask', HANDLE), ('hbmColor', HANDLE)]


class MOUSEINPUT(Structure):
    _fields_ = [('dx', LONG), ('dy', LONG), ('mouseData', DWORD),
                ('dwFlags', DWORD), ('time', DWORD), ('dwExtraInfo', ULONG_PTR)]


class KEYBDINPUT(Structure):
    _fields_ = [('wVk', WORD), ('wScan', WORD), ('dwFlags', DWORD),
                ('time', DWORD), ('dwExtraInfo', ULONG_PTR)]


class HARDWAREINPUT(Structure):
    _fields_ = [('uMsg', DWORD), ('wParamL', WORD), ('wParamH', WORD)]


class _INPUTUNION(Union):
    _fields_ = [('mi', MOUSEINPUT), ('ki', KEYBDINPUT), ('hi', HARDWAREINPUT)]


class INPUT(Structure):
    _fields_ = [('type', DWORD), ('u', _INPUTUNION)]


# Expected sizes on Windows x64 (checked by tests on any 64-bit platform).
EXPECTED_SIZES = {
    RECT: 16, POINT: 8, MONITORINFOEXW: 104, DISPLAY_DEVICEW: 840,
    DEVMODEW: 220, BITMAPINFOHEADER: 40, CURSORINFO: 24, ICONINFO: 32,
    MOUSEINPUT: 32, KEYBDINPUT: 24, INPUT: 40,
}

# --- functions (Windows only) ----------------------------------------------
_FUNCTYPE = getattr(ctypes, 'WINFUNCTYPE', ctypes.CFUNCTYPE)
MONITORENUMPROC = _FUNCTYPE(BOOL, HANDLE, HANDLE, POINTER(RECT), LPARAM)
WPARAM = c_size_t
LRESULT = c_ssize_t
WNDPROC = _FUNCTYPE(LRESULT, HANDLE, UINT, WPARAM, LPARAM)


class WINDOWPOS(Structure):
    _fields_ = [('hwnd', HANDLE), ('hwndInsertAfter', HANDLE), ('x', c_int), ('y', c_int),
                ('cx', c_int), ('cy', c_int), ('flags', UINT)]


class MARGINS(Structure):
    _fields_ = [('left', c_int), ('right', c_int), ('top', c_int), ('bottom', c_int)]


def _bind(dll, name, restype, *argtypes, optional=False):
    try:
        fn = getattr(dll, name)
    except AttributeError:
        if optional:
            return None
        raise
    fn.restype = restype
    fn.argtypes = argtypes
    return fn


if IS_WINDOWS:
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    gdi32 = ctypes.WinDLL('gdi32', use_last_error=True)
    LPCWSTR = ctypes.c_wchar_p

    GetDC = _bind(user32, 'GetDC', HANDLE, HANDLE)
    ReleaseDC = _bind(user32, 'ReleaseDC', c_int, HANDLE, HANDLE)
    EnumDisplayMonitors = _bind(user32, 'EnumDisplayMonitors', BOOL,
                                HANDLE, POINTER(RECT), MONITORENUMPROC, LPARAM)
    GetMonitorInfoW = _bind(user32, 'GetMonitorInfoW', BOOL,
                            HANDLE, POINTER(MONITORINFOEXW))
    EnumDisplayDevicesW = _bind(user32, 'EnumDisplayDevicesW', BOOL,
                                LPCWSTR, DWORD, POINTER(DISPLAY_DEVICEW), DWORD)
    EnumDisplaySettingsExW = _bind(user32, 'EnumDisplaySettingsExW', BOOL,
                                   LPCWSTR, DWORD, POINTER(DEVMODEW), DWORD)
    ChangeDisplaySettingsExW = _bind(user32, 'ChangeDisplaySettingsExW', LONG,
                                     LPCWSTR, POINTER(DEVMODEW), HANDLE, DWORD, c_void_p)
    GetCursorInfo = _bind(user32, 'GetCursorInfo', BOOL, POINTER(CURSORINFO))
    GetIconInfo = _bind(user32, 'GetIconInfo', BOOL, HANDLE, POINTER(ICONINFO))
    DrawIconEx = _bind(user32, 'DrawIconEx', BOOL, HANDLE, c_int, c_int, HANDLE,
                       c_int, c_int, UINT, HANDLE, UINT)
    SendInput = _bind(user32, 'SendInput', UINT, UINT, POINTER(INPUT), c_int)
    GetSystemMetrics = _bind(user32, 'GetSystemMetrics', c_int, c_int)
    MapVirtualKeyW = _bind(user32, 'MapVirtualKeyW', UINT, UINT, UINT)
    SetDisplayConfig = _bind(user32, 'SetDisplayConfig', LONG, UINT, c_void_p, UINT, c_void_p, UINT,
                             optional=True)
    SetProcessDpiAwarenessContext = _bind(user32, 'SetProcessDpiAwarenessContext',
                                          BOOL, HANDLE, optional=True)
    SetProcessDPIAware = _bind(user32, 'SetProcessDPIAware', BOOL, optional=True)
    GetDpiForWindow = _bind(user32, 'GetDpiForWindow', UINT, HANDLE, optional=True)
    MonitorFromWindow = _bind(user32, 'MonitorFromWindow', HANDLE, HANDLE, DWORD)
    MonitorFromPoint = _bind(user32, 'MonitorFromPoint', HANDLE, POINT, DWORD)
    GetWindowRect = _bind(user32, 'GetWindowRect', BOOL, HANDLE, POINTER(RECT))
    SetWindowPos = _bind(user32, 'SetWindowPos', BOOL, HANDLE, HANDLE, c_int, c_int, c_int, c_int, UINT)
    IsZoomed = _bind(user32, 'IsZoomed', BOOL, HANDLE)
    IsIconic = _bind(user32, 'IsIconic', BOOL, HANDLE)
    ShowWindow = _bind(user32, 'ShowWindow', BOOL, HANDLE, c_int)
    _ptr64 = ctypes.sizeof(c_void_p) == 8
    GetWindowLongPtrW = _bind(user32, 'GetWindowLongPtrW' if _ptr64 else 'GetWindowLongW',
                              LPARAM, HANDLE, c_int)
    SetWindowLongPtrW = _bind(user32, 'SetWindowLongPtrW' if _ptr64 else 'SetWindowLongW',
                              LPARAM, HANDLE, c_int, LPARAM)
    CallWindowProcW = _bind(user32, 'CallWindowProcW', LRESULT, c_void_p, HANDLE, UINT, WPARAM, LPARAM)
    PostMessageW = _bind(user32, 'PostMessageW', BOOL, HANDLE, UINT, WPARAM, LPARAM)
    ReleaseCapture = _bind(user32, 'ReleaseCapture', BOOL)
    GetCursorPos = _bind(user32, 'GetCursorPos', BOOL, POINTER(POINT))
    GetAsyncKeyState = _bind(user32, 'GetAsyncKeyState', c_int16, c_int)
    try:
        dwmapi = ctypes.WinDLL('dwmapi')
        DwmExtendFrameIntoClientArea = _bind(dwmapi, 'DwmExtendFrameIntoClientArea', LONG,
                                             HANDLE, POINTER(MARGINS), optional=True)
    except OSError:
        DwmExtendFrameIntoClientArea = None

    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    CreateMutexW = _bind(kernel32, 'CreateMutexW', HANDLE, c_void_p, BOOL, LPCWSTR)
    OpenProcess = _bind(kernel32, 'OpenProcess', HANDLE, DWORD, BOOL, DWORD)
    TerminateProcess = _bind(kernel32, 'TerminateProcess', BOOL, HANDLE, UINT)
    WaitForSingleObject = _bind(kernel32, 'WaitForSingleObject', DWORD, HANDLE, DWORD)
    CloseHandle = _bind(kernel32, 'CloseHandle', BOOL, HANDLE)
    QueryFullProcessImageNameW = _bind(kernel32, 'QueryFullProcessImageNameW', BOOL,
                                       HANDLE, DWORD, ctypes.c_wchar_p, POINTER(DWORD))
    GetCurrentProcess = _bind(kernel32, 'GetCurrentProcess', HANDLE)
    GetCurrentThread = _bind(kernel32, 'GetCurrentThread', HANDLE)
    SetThreadPriority = _bind(kernel32, 'SetThreadPriority', BOOL, HANDLE, c_int)
    SetThreadExecutionState = _bind(kernel32, 'SetThreadExecutionState', DWORD, DWORD)
    SetProcessInformation = _bind(kernel32, 'SetProcessInformation', BOOL, HANDLE, c_int,
                                  c_void_p, DWORD, optional=True)     # Windows 8+

    CreateCompatibleDC = _bind(gdi32, 'CreateCompatibleDC', HANDLE, HANDLE)
    CreateDIBSection = _bind(gdi32, 'CreateDIBSection', HANDLE, HANDLE,
                             POINTER(BITMAPINFO), UINT, POINTER(c_void_p), HANDLE, DWORD)
    SelectObject = _bind(gdi32, 'SelectObject', HANDLE, HANDLE, HANDLE)
    BitBlt = _bind(gdi32, 'BitBlt', BOOL, HANDLE, c_int, c_int, c_int, c_int,
                   HANDLE, c_int, c_int, DWORD)
    DeleteObject = _bind(gdi32, 'DeleteObject', BOOL, HANDLE)
    DeleteDC = _bind(gdi32, 'DeleteDC', BOOL, HANDLE)
    GdiFlush = _bind(gdi32, 'GdiFlush', BOOL)


_dpi_mode = None


def set_dpi_awareness():
    """Make all coordinates physical pixels. Must run before other GDI calls."""
    global _dpi_mode
    if _dpi_mode is None:
        _dpi_mode = _set_dpi_awareness()
    return _dpi_mode


def _set_dpi_awareness():
    if not IS_WINDOWS:
        return 'n/a'
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 == (HANDLE)-4
        if SetProcessDpiAwarenessContext and SetProcessDpiAwarenessContext(c_void_p(-4)):
            return 'per-monitor-v2'
    except OSError:
        pass
    try:
        shcore = ctypes.WinDLL('shcore')
        if shcore.SetProcessDpiAwareness(2) == 0:  # PROCESS_PER_MONITOR_DPI_AWARE
            return 'per-monitor'
    except (OSError, AttributeError):
        pass
    if SetProcessDPIAware:
        SetProcessDPIAware()
        return 'system'
    return 'unaware'


# --------------------------------------------------------------------------
# While streaming: keep Windows from slowing RiftScreen down
# --------------------------------------------------------------------------
class PROCESS_POWER_THROTTLING_STATE(Structure):
    _fields_ = [('Version', DWORD), ('ControlMask', DWORD), ('StateMask', DWORD)]


ProcessPowerThrottling = 4
PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 0x1
PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION = 0x4
ES_SYSTEM_REQUIRED, ES_DISPLAY_REQUIRED, ES_CONTINUOUS = 0x1, 0x2, 0x80000000
THREAD_PRIORITY_NORMAL, THREAD_PRIORITY_ABOVE_NORMAL = 0, 1
_streaming = 0
_streaming_lock = threading.Lock()


def _power_throttling(off):
    """off=True: no EcoQoS / efficiency mode and full timer precision even when the
    window is minimized (Windows 11 throttles minimized and background programs).
    off=False: let Windows decide again."""
    if not SetProcessInformation:
        return
    st = PROCESS_POWER_THROTTLING_STATE(1, 0, 0)
    if off:
        st.ControlMask = PROCESS_POWER_THROTTLING_EXECUTION_SPEED | PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION
    SetProcessInformation(GetCurrentProcess(), ProcessPowerThrottling, ctypes.byref(st), ctypes.sizeof(st))


def keep_streaming(on):
    """Call with True when a capture thread starts and False when it ends (from that thread).
    The capture thread gets a higher priority and keeps the PC and the display awake
    (a sleeping display stops all capture); the process is exempt from power throttling
    while any capture thread runs."""
    global _streaming
    if not IS_WINDOWS:
        return
    try:
        if on:
            SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_ABOVE_NORMAL)
            SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
        else:
            SetThreadExecutionState(ES_CONTINUOUS)
            SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_NORMAL)
        with _streaming_lock:
            _streaming = max(0, _streaming + (1 if on else -1))
            if (on and _streaming == 1) or (not on and _streaming == 0):
                _power_throttling(on)
    except OSError:
        pass
