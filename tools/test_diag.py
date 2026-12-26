# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Diagnostic build (server/diag.py): CSV rows, dips, bottlenecks and the summary."""
import csv
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'server'))
import diag  # noqa: E402

n = 0


def check(name, ok):
    global n
    if not ok:
        print(f'FAIL {name}')
        sys.exit(1)
    n += 1


def server(**kw):
    s = {'mode': 'video', 'codec': 'h264_amf', 'deviceHz': 60, 'targetFps': 60, 'displayHz': 60,
         'grabFps': 60, 'grabMs': 4.5, 'grabApi': 'DXGI', 'changeFps': 60, 'encMs': 3,
         'encPending': 0, 'sentFps': 60, 'mbps': 9}
    s.update(kw)
    return s


folder = Path(tempfile.mkdtemp()) / 'stats'
rec = diag.Recorder(folder, None, '1.3.2-diag', 'demo')
rec.client('192.168.1.42', 'Mozilla/5.0 test')
for _ in range(20):
    rec.record('192.168.1.42', server(), {'fps': 59, 'mbps': 9, 'decode': 1, 'vin': 60, 'vshown': 59,
                                          'skipped': 0, 'errors': 0, 'queue': 0, 'sw': False})
rec.record('192.168.1.42', server(encMs=25, sentFps=35), {'fps': 34})          # encoder too slow
rec.record('192.168.1.42', server(sentFps=40), {'fps': 38})                    # network: changed 60, sent 40
rec.record('192.168.1.42', server(), {'fps': 30, 'queue': 3})                  # device
rec.record('192.168.1.42', server(grabFps=36, grabMs=26, changeFps=45, sentFps=36), {'fps': 35})   # capture
rec.record('192.168.1.42', server(mode='tiles', grabFps=75, grabMs=6, changeFps=75, encMs=6, sentFps=40),
           {'fps': 38, 'h264': 'no (http)'})                                    # DXGI few frames: not capture
rec.record('192.168.1.42', server(changeFps=2, sentFps=2), {'fps': 2})         # still screen: no dip
rec.close()

rows = [r for r in csv.DictReader(l for l in open(rec.path, encoding='utf-8-sig') if not l.startswith('#'))]
check('26 rows', len(rows) == 26)
check('header info', '# riftscreen: 1.3.2-diag' in rec.path.read_text('utf-8-sig'))
check('device line', '# device 192.168.1.42: Mozilla/5.0 test' in rec.path.read_text('utf-8-sig'))
check('no dip normal', rows[0]['dip'] == '0')
check('encoder', rows[20]['bottleneck'] == 'encoder')
check('network', rows[21]['bottleneck'] == 'network')
check('device', rows[22]['bottleneck'] == 'device')
check('capture', rows[23]['bottleneck'] == 'capture')
check('dxgi few frames is not capture', rows[24]['bottleneck'] == 'network')
check('still is no dip', rows[25]['dip'] == '0')
text = rec.summary_path.read_text('utf-8')
check('summary dips', 'dips below 70 % of the target: 5 s' in text)
check('summary h264 http', 'opened over plain http' in text)
check('summary table', 'shown on device, fps' in text and 'capture, ms' in text)
check('summary why', 'likely held back by:' in text)
print(f'ok: {n} diagnostics checks')
