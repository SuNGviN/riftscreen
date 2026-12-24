# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Refresh-rate matching (1.3): pure logic, tested by tools/test_rates_logic.py.

A device measures its screen refresh in the browser (requestAnimationFrame) and reports it.
RiftScreen then captures as many frames as that screen shows, and switches the virtual
display to a refresh rate that can deliver them: Desktop Duplication (DXGI) never gives more
frames than the monitor refreshes. A manual frame rate in the settings still wins: the result
is never above it, nor above the device's own screen.
"""

FPS_MAX = 144           # highest capture rate RiftScreen asks for
FPS_CHOICES = (144, 120, 90, 60, 45, 30)
DISPLAY_MIN = 60        # the virtual display never runs below this (the driver default is 30)
STANDARD_HZ = (24, 30, 48, 50, 60, 72, 75, 90, 100, 120, 144, 165, 240)


def round_hz(measured):
    """A measured refresh (e.g. 59.7 or 119.2) -> the usual rate it stands for (60, 120).
    None for nonsense values."""
    try:
        hz = float(measured)
    except (TypeError, ValueError):
        return None
    if not 20 <= hz <= 500:
        return None
    best = min(STANDARD_HZ, key=lambda s: abs(s - hz))
    if abs(best - hz) <= best * 0.06:
        return best
    return int(round(hz))


def parse_fps(value):
    """Setting / command-line value -> 'auto' or an int frame rate (None if invalid)."""
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ('auto', 'авто', ''):
        return 'auto'
    try:
        fps = int(float(text))
    except ValueError:
        return None
    return max(1, min(FPS_MAX, fps))


def session_target(device_hz, auto, manual):
    """Frame rate one viewer wants. Until its screen is measured: 60 (auto) or the manual rate."""
    if auto:
        return min(FPS_MAX, device_hz) if device_hz else 60
    if device_hz:
        return max(1, min(manual, device_hz))
    return manual


def worker_fps(targets, auto, manual):
    """One capture thread serves every viewer of a monitor: the fastest one decides."""
    if targets:
        return max(targets)
    return 60 if auto else manual


def display_rate(want, available, current):
    """Refresh rate for the virtual display: the lowest offered one that is at least `want`
    and at least DISPLAY_MIN; the highest offered when none is that fast."""
    need = max(DISPLAY_MIN, want)
    rates = sorted(int(r) for r in available if r and r > 1)
    if not rates:
        return current
    fast = [r for r in rates if r >= need - 1]       # 59/60, 119/120 count as the same
    return fast[0] if fast else rates[-1]


def driver_attention(device_rates, available):
    """Hz the driver should offer but does not, else None.

    device_rates: targets of viewers of the virtual display (auto mode only);
    available: refresh rates the driver offers at the current resolution."""
    need = max([min(FPS_MAX, r) for r in device_rates if r] or [0])
    rates = [int(r) for r in available if r and r > 1]
    if need <= DISPLAY_MIN or not rates:
        return None
    if any(r >= need - 1 for r in rates):
        return None
    return {'hz': need, 'have': max(rates)}
