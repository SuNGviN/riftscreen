# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Dirty-tile JPEG encoder and the binary frame format.

Frame message (little-endian):
    u8  type (=1)   u32 seq   u16 width   u16 height   u16 count
    count x { u16 x  u16 y  u16 w  u16 h  u32 len  <len bytes of JPEG> }
"""
import io
import struct

import numpy as np
from PIL import Image

MSG_FRAME = 1
HEADER = struct.Struct('<BIHHH')
TILE = struct.Struct('<HHHHI')


def encode_jpeg(frame, x, y, width, height, quality, subsampling):
    region = np.ascontiguousarray(frame[y:y + height, x:x + width])
    img = Image.frombuffer('RGB', (width, height), region, 'raw', 'BGRX', 0, 1)
    out = io.BytesIO()
    img.save(out, 'JPEG', quality=quality, subsampling=subsampling)
    return out.getvalue()


def motion_fraction(a, b, tile=128, step=4):
    """Rough share of tiles that changed between two frames (every 4th pixel)."""
    if a is None or a.shape != b.shape:
        return 1.0
    ua = a[::step, ::step].view(np.uint32)[..., 0]
    ub = b[::step, ::step].view(np.uint32)[..., 0]
    diff = ((ua ^ ub) & 0x00FFFFFF) != 0
    t = max(1, tile // step)
    m = np.logical_or.reduceat(diff, np.arange(0, diff.shape[0], t), axis=0)
    m = np.logical_or.reduceat(m, np.arange(0, diff.shape[1], t), axis=1)
    return float(m.mean())


def pack_frame(seq, width, height, tiles):
    parts = [HEADER.pack(MSG_FRAME, seq & 0xFFFFFFFF, width, height, len(tiles))]
    for x, y, tw, th, data in tiles:
        parts.append(TILE.pack(x, y, tw, th, len(data)))
        parts.append(data)
    return b''.join(parts)


class TileEncoder:
    """Remembers what the client already has and sends only changed regions.

    * small updates (typing, cursor) -> high quality, 4:4:4 chroma (sharp text)
    * large updates (video, scrolling) -> lower quality, 4:2:0 (fast, small)
    * regions last sent in low quality are re-sent sharp once the screen settles
    """

    def __init__(self, tile=128, quality=85, motion_quality=60,
                 motion_threshold=0.25, full_threshold=0.6):
        self.tile = tile
        self.quality = quality
        self.motion_quality = motion_quality
        self.motion_threshold = motion_threshold
        self.full_threshold = full_threshold
        self.prev = None
        self.lowq = None

    def reset(self):
        self.prev = None
        self.lowq = None

    def needs_refine(self):
        return self.lowq is not None and bool(self.lowq.any())

    def _changed_tiles(self, a, b):
        h, w = a.shape[:2]
        ua = a.view(np.uint32)[..., 0]
        ub = b.view(np.uint32)[..., 0]
        diff = ((ua ^ ub) & 0x00FFFFFF) != 0          # ignore the alpha byte
        t = self.tile
        m = np.logical_or.reduceat(diff, np.arange(0, h, t), axis=0)
        return np.logical_or.reduceat(m, np.arange(0, w, t), axis=1)

    def _rects(self, mask, width, height):
        """Merge changed tiles into rectangles (row runs, extended downwards)."""
        t = self.tile
        rects = []
        open_runs = {}
        for r in range(mask.shape[0]):
            row = np.concatenate(([False], mask[r], [False])).astype(np.int8)
            d = np.diff(row)
            current = {}
            for s, e in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)):
                key = (int(s), int(e))
                r0 = open_runs.pop(key, r)
                current[key] = r0
            for (s, e), r0 in open_runs.items():
                rects.append((s, e, r0, r))
            open_runs = current
        for (s, e), r0 in open_runs.items():
            rects.append((s, e, r0, mask.shape[0]))
        out = []
        for s, e, r0, r1 in rects:
            x, y = s * t, r0 * t
            out.append((x, y, min(e * t, width) - x, min(r1 * t, height) - y))
        return out

    def _encode_rects(self, frame, rects, quality, subsampling):
        return [(x, y, w, h, encode_jpeg(frame, x, y, w, h, quality, subsampling))
                for x, y, w, h in rects]

    def encode(self, frame):
        """Returns a list of (x, y, w, h, jpeg) tiles; empty if nothing changed."""
        h, w = frame.shape[:2]
        t = self.tile
        if self.prev is None or self.prev.shape != frame.shape:
            self.prev = frame
            self.lowq = np.zeros((-(-h // t), -(-w // t)), bool)
            return self._encode_rects(frame, [(0, 0, w, h)], self.quality, 0)
        mask = self._changed_tiles(self.prev, frame)
        self.prev = frame
        changed = int(mask.sum())
        if not changed:
            return []
        frac = changed / mask.size
        motion = frac >= self.motion_threshold
        quality, subsampling = ((self.motion_quality, 2) if motion else (self.quality, 0))
        if frac >= self.full_threshold:
            rects = [(0, 0, w, h)]
            self.lowq[:] = motion
        else:
            rects = self._rects(mask, w, h)
            self.lowq[mask] = motion
        return self._encode_rects(frame, rects, quality, subsampling)

    def refine(self):
        """Re-send low-quality regions in high quality (call when the screen is idle)."""
        if not self.needs_refine():
            return []
        h, w = self.prev.shape[:2]
        rects = self._rects(self.lowq, w, h)
        self.lowq[:] = False
        return self._encode_rects(self.prev, rects, self.quality, 0)
