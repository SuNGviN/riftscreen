# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Refresh-rate matching (server/rates.py): no Windows needed."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'server'))
import rates  # noqa: E402

n = 0


def check(name, got, want):
    global n
    if got != want:
        print(f'FAIL {name}: got {got!r}, want {want!r}')
        sys.exit(1)
    n += 1


# what the browser measures -> usual rate
check('59.8', rates.round_hz(59.8), 60)
check('119.3', rates.round_hz(119.3), 120)
check('143.9', rates.round_hz(143.9), 144)
check('89.9', rates.round_hz(89.9), 90)
check('odd 110', rates.round_hz(110.4), 110)
check('nonsense', rates.round_hz('x'), None)
check('too low', rates.round_hz(5), None)

# settings values
check('auto', rates.parse_fps('auto'), 'auto')
check('120', rates.parse_fps('120'), 120)
check('cap', rates.parse_fps(500), 144)
check('bad', rates.parse_fps('fast'), None)

# one viewer
check('auto unknown', rates.session_target(None, True, 60), 60)
check('auto 120', rates.session_target(120, True, 60), 120)
check('auto 240 capped', rates.session_target(240, True, 60), 144)
check('manual 60 on 120', rates.session_target(120, False, 60), 60)
check('manual 144 on 60', rates.session_target(60, False, 144), 60)
check('manual unknown', rates.session_target(None, False, 45), 45)

# several viewers of one monitor: the fastest decides
check('max', rates.worker_fps([60, 120], True, 60), 120)
check('nobody auto', rates.worker_fps([], True, 60), 60)
check('nobody manual', rates.worker_fps([], False, 30), 30)

# virtual display refresh
default = [30, 60, 90, 120, 144, 165, 244]
check('60 at least', rates.display_rate(30, default, 30), 60)
check('120', rates.display_rate(120, default, 60), 120)
check('100 -> 120', rates.display_rate(100, default, 60), 120)
check('119.88 counts', rates.display_rate(120, [60, 119], 60), 119)
check('old driver', rates.display_rate(120, [30, 60], 30), 60)
check('nothing known', rates.display_rate(120, [], 60), 60)

# "Driver…" hint
check('no hint 60', rates.driver_attention([60], [30, 60]), None)
check('hint 120', rates.driver_attention([120], [30, 60]), {'hz': 120, 'have': 60})
check('no hint, has it', rates.driver_attention([120], default), None)
check('no hint, nobody', rates.driver_attention([], [60]), None)
check('no hint, unknown modes', rates.driver_attention([120], []), None)
check('hint capped 144', rates.driver_attention([240], [60, 90]), {'hz': 144, 'have': 90})
print(f'ok: {n} refresh-rate checks')
