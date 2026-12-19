# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Display logic tests that run on any OS (Windows calls are replaced by fakes).

    python tools/test_display_logic.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'server'))
import monitors as M          # noqa: E402
import win32 as w             # noqa: E402

PASS = []


def check(name, cond):
    if not cond:
        raise SystemExit(f'FAIL: {name}')
    PASS.append(name)


def mon(device, left, primary, virtual):
    return M.Monitor(device, left, 0, 1920, 1080, primary, 'VDD' if virtual else 'GPU', '', virtual)


# ---- detach_virtual: the virtual display is the main display (the projector case)
state = {'mons': [mon('V', 0, True, True), mon('P', 1920, False, False)]}
calls = []


def fake_primary(device):
    calls.append(('primary', device))
    state['mons'] = [mon('P', 0, True, False), mon('V', 1920, False, True)]
    return True, 'ok'


def fake_detach(device):
    calls.append(('detach', device))
    state['mons'] = [m for m in state['mons'] if m.device != device]
    return w.DISP_CHANGE_SUCCESSFUL


ok, msg = M.detach_virtual('V', monitors_fn=lambda: state['mons'], detach_fn=fake_detach,
                           extend_fn=lambda: (True, ''), primary_fn=fake_primary)
check('virtual main display: the physical one becomes main first', calls[0] == ('primary', 'P'))
check('virtual main display: then it is detached', calls[1] == ('detach', 'V') and ok)

# ---- detach_virtual: never leaves the user without a physical screen
ok, msg = M.detach_virtual('V', monitors_fn=lambda: [mon('V', 0, True, True)],
                           detach_fn=fake_detach, extend_fn=lambda: (True, ''), primary_fn=fake_primary)
check('only a virtual display: refused', not ok and 'no physical' in msg)

# ---- ensure_physical_primary
seen = []
changed, _ = M.ensure_physical_primary(monitors_fn=lambda: [mon('V', 0, True, True), mon('P', 1920, False, False)],
                                       primary_fn=lambda d: (seen.append(d) or True, 'ok'))
check('virtual became main: main goes back to the physical display', changed and seen == ['P'])
changed, _ = M.ensure_physical_primary(monitors_fn=lambda: [mon('P', 0, True, False), mon('V', 1920, False, True)],
                                       primary_fn=lambda d: (seen.append(d) or True, 'ok'))
check('physical is main: nothing changes', not changed and seen == ['P'])

# ---- set_device_power
dev = {'on': False}
runs = []


def run_task(name):
    runs.append(name)
    dev['on'] = name == M.TASK_ON
    return 0


devices = lambda: [('V', True, False)] if dev['on'] else []
ok, msg = M.set_device_power(True, devices_fn=devices, run_fn=run_task, sleep=lambda s: None)
check('power on: runs the On task and waits for the device', ok and msg == 'on' and runs == [M.TASK_ON])
ok, msg = M.set_device_power(True, devices_fn=devices, run_fn=run_task, sleep=lambda s: None)
check('power on twice: nothing to do', ok and msg == 'already on' and runs == [M.TASK_ON])
ok, msg = M.set_device_power(False, devices_fn=devices, run_fn=run_task, sleep=lambda s: None)
check('power off: runs the Off task', ok and msg == 'off' and runs[-1] == M.TASK_OFF)
ok, msg = M.set_device_power(True, wait=0.05, devices_fn=lambda: [], run_fn=lambda n: 0, sleep=lambda s: None)
check('device never appears: reported, no hang', not ok and 'in time' in msg)
ok, msg = M.set_device_power(True, devices_fn=lambda: [], run_fn=lambda n: 1, sleep=lambda s: None)
check('task missing / refused: reported', not ok and 'did not start' in msg)

# ---- finalize switches the device off; a provider without tasks is left alone
import riftscreen as rs   # noqa: E402


class Prov:
    kind = 'windows'

    def __init__(self, managed):
        self.managed, self.power = managed, []

    def detach_virtual(self, device):
        return True, 'off'

    def power_managed(self):
        return self.managed

    def power_virtual(self, on, wait=12.0):
        self.power.append(on)
        return True, 'off'


class Srv:
    def __init__(self):
        import threading
        self.streamed_virtual = {'\\\\.\\DISPLAY5'}
        self.stopped = threading.Event()


args = rs.parse_args(['--demo'])
p = Prov(True)
msgs = rs.finalize(args, p, Srv(), detach=True)
check('stop: detach, then switch the device off', p.power == [False]
      and [k for k, *_ in msgs] == ['vd_off_ok', 'vd_power_off'])
p = Prov(True)
rs.finalize(args, p, Srv(), detach=False)
check('restart (detach=False): the device stays on', p.power == [])
p = Prov(False)
msgs = rs.finalize(args, p, Srv(), detach=True)
check('old driver setup without tasks: only detach', p.power == [] and [k for k, *_ in msgs] == ['vd_off_ok'])

print(f'ok: {len(PASS)} checks passed')
