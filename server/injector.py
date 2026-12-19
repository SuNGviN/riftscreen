# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Mouse/keyboard injection with SendInput (Windows)."""
from ctypes import sizeof

import win32 as w

# JavaScript KeyboardEvent.code -> Windows virtual-key code
KEYMAP = {
    'Backspace': 0x08, 'Tab': 0x09, 'Enter': 0x0D, 'NumpadEnter': 0x0D,
    'ShiftLeft': 0xA0, 'ShiftRight': 0xA1, 'ControlLeft': 0xA2, 'ControlRight': 0xA3,
    'AltLeft': 0xA4, 'AltRight': 0xA5, 'MetaLeft': 0x5B, 'MetaRight': 0x5C,
    'ContextMenu': 0x5D, 'Pause': 0x13, 'CapsLock': 0x14, 'Escape': 0x1B,
    'Space': 0x20, 'PageUp': 0x21, 'PageDown': 0x22, 'End': 0x23, 'Home': 0x24,
    'ArrowLeft': 0x25, 'ArrowUp': 0x26, 'ArrowRight': 0x27, 'ArrowDown': 0x28,
    'PrintScreen': 0x2C, 'Insert': 0x2D, 'Delete': 0x2E,
    'NumpadMultiply': 0x6A, 'NumpadAdd': 0x6B, 'NumpadSubtract': 0x6D,
    'NumpadDecimal': 0x6E, 'NumpadDivide': 0x6F, 'NumLock': 0x90, 'ScrollLock': 0x91,
    'Semicolon': 0xBA, 'Equal': 0xBB, 'Comma': 0xBC, 'Minus': 0xBD, 'Period': 0xBE,
    'Slash': 0xBF, 'Backquote': 0xC0, 'BracketLeft': 0xDB, 'Backslash': 0xDC,
    'BracketRight': 0xDD, 'Quote': 0xDE, 'IntlBackslash': 0xE2,
    'AudioVolumeMute': 0xAD, 'AudioVolumeDown': 0xAE, 'AudioVolumeUp': 0xAF,
    'MediaTrackNext': 0xB0, 'MediaTrackPrevious': 0xB1, 'MediaPlayPause': 0xB3,
}
KEYMAP.update({f'Key{c}': ord(c) for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'})
KEYMAP.update({f'Digit{d}': 0x30 + d for d in range(10)})
KEYMAP.update({f'Numpad{d}': 0x60 + d for d in range(10)})
KEYMAP.update({f'F{n}': 0x6F + n for n in range(1, 25)})

EXTENDED = {
    'ControlRight', 'AltRight', 'MetaLeft', 'MetaRight', 'ContextMenu', 'Insert',
    'Delete', 'Home', 'End', 'PageUp', 'PageDown', 'ArrowLeft', 'ArrowUp',
    'ArrowRight', 'ArrowDown', 'NumpadDivide', 'NumpadEnter', 'NumLock', 'PrintScreen',
}

# JS PointerEvent.button -> (down flags, up flags, mouseData)
BUTTONS = {
    0: (w.MOUSEEVENTF_LEFTDOWN, w.MOUSEEVENTF_LEFTUP, 0),
    1: (w.MOUSEEVENTF_MIDDLEDOWN, w.MOUSEEVENTF_MIDDLEUP, 0),
    2: (w.MOUSEEVENTF_RIGHTDOWN, w.MOUSEEVENTF_RIGHTUP, 0),
    3: (w.MOUSEEVENTF_XDOWN, w.MOUSEEVENTF_XUP, w.XBUTTON1),
    4: (w.MOUSEEVENTF_XDOWN, w.MOUSEEVENTF_XUP, w.XBUTTON2),
}


class WinInjector:
    """Absolute coordinates are physical desktop pixels (process is DPI-aware)."""

    def _send(self, *inputs):
        arr = (w.INPUT * len(inputs))(*inputs)
        return w.SendInput(len(inputs), arr, sizeof(w.INPUT)) == len(inputs)

    @staticmethod
    def _mouse(flags, dx=0, dy=0, data=0):
        inp = w.INPUT()
        inp.type = w.INPUT_MOUSE
        inp.u.mi = w.MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
        return inp

    @staticmethod
    def _normalize(x, y):
        vx = w.GetSystemMetrics(w.SM_XVIRTUALSCREEN)
        vy = w.GetSystemMetrics(w.SM_YVIRTUALSCREEN)
        vw = max(2, w.GetSystemMetrics(w.SM_CXVIRTUALSCREEN))
        vh = max(2, w.GetSystemMetrics(w.SM_CYVIRTUALSCREEN))
        nx = round((x - vx) * 65535 / (vw - 1))
        ny = round((y - vy) * 65535 / (vh - 1))
        return max(0, min(65535, nx)), max(0, min(65535, ny))

    def move(self, x, y):
        nx, ny = self._normalize(x, y)
        flags = w.MOUSEEVENTF_MOVE | w.MOUSEEVENTF_ABSOLUTE | w.MOUSEEVENTF_VIRTUALDESK
        return self._send(self._mouse(flags, nx, ny))

    def button(self, button, down):
        spec = BUTTONS.get(button)
        if not spec:
            return False
        down_flag, up_flag, data = spec
        return self._send(self._mouse(down_flag if down else up_flag, data=data))

    def wheel(self, dy=0, dx=0):
        inputs = []
        if dy:
            inputs.append(self._mouse(w.MOUSEEVENTF_WHEEL, data=int(dy)))
        if dx:
            inputs.append(self._mouse(w.MOUSEEVENTF_HWHEEL, data=int(dx)))
        return self._send(*inputs) if inputs else True

    def key(self, code, down):
        vk = KEYMAP.get(code)
        if vk is None:
            return False
        flags = 0 if down else w.KEYEVENTF_KEYUP
        if code in EXTENDED:
            flags |= w.KEYEVENTF_EXTENDEDKEY
        scan = w.MapVirtualKeyW(vk, w.MAPVK_VK_TO_VSC) & 0xFF
        inp = w.INPUT()
        inp.type = w.INPUT_KEYBOARD
        inp.u.ki = w.KEYBDINPUT(vk, scan, flags, 0, 0)
        return self._send(inp)
