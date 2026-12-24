"""H.264 encoding for the smooth-video mode (PyAV / FFmpeg).
# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT

Encoders are tried in order: AMD AMF, NVIDIA NVENC, Intel QSV, Media Foundation,
then x264 on the CPU. The stream is Annex B with SPS/PPS in front of every key
frame, which is what WebCodecs VideoDecoder expects when no description is given.

Video message (little-endian):  u8 type(=2)  u32 seq  u16 width  u16 height  u8 key  <H.264 data>
"""
import logging
import struct
import threading
import time
import warnings
from fractions import Fraction

import numpy as np

from h264sps import patch_sps_nal

try:
    import av
    try:
        from av.video.frame import PictureType
        PICT_I = PictureType.I
    except ImportError:                      # older PyAV
        PICT_I = 'I'
except ImportError:
    av = None

log = logging.getLogger('riftscreen.video')

MSG_VIDEO = 2
VIDEO_HEADER = struct.Struct('<BIHHB')

# name -> (description, input pixel format, uses bit_rate, [full options, fallback options])
ENCODERS = {
    'h264_amf': ('AMD GPU', 'bgra', True, [
        {'usage': 'ultralowlatency', 'quality': 'speed', 'rc': 'cbr', 'profile': 'high',
         'forced_idr': '1', 'filler_data': '0', 'bufsize': '{buf}'},
        {'forced_idr': '1'}]),
    'h264_nvenc': ('NVIDIA GPU', 'bgra', True, [
        {'preset': 'p1', 'tune': 'ull', 'zerolatency': '1', 'rc': 'cbr', 'delay': '0',
         'profile': 'high', 'forced-idr': '1', 'bufsize': '{buf}'},
        {'forced-idr': '1', 'delay': '0'}]),
    'h264_qsv': ('Intel GPU', 'nv12', True, [
        {'preset': 'veryfast', 'async_depth': '1', 'forced_idr': '1', 'profile': 'high',
         'bufsize': '{buf}'},
        {'forced_idr': '1'}]),
    'h264_mf': ('Media Foundation', 'nv12', True, [
        {'rate_control': 'cbr', 'scenario': 'display_remoting', 'hw_encoding': '1'},
        {}]),
    'libx264': ('x264 CPU', 'yuv420p', False, [
        {'preset': 'superfast', 'tune': 'zerolatency', 'crf': '20', 'profile': 'high',
         'maxrate': '{br}', 'bufsize': '{buf}', 'forced-idr': '1'},
        {'tune': 'zerolatency'}]),
}


def split_nals(data):
    """[(nal_type, bytes incl. start code)] of an Annex B buffer."""
    out = []
    starts = []
    i = data.find(b'\x00\x00\x01')
    while i >= 0:
        s = i - 1 if i > 0 and data[i - 1] == 0 else i      # 4-byte start code
        starts.append((s, i + 3))
        i = data.find(b'\x00\x00\x01', i + 3)
    for k, (s, h) in enumerate(starts):
        if h >= len(data):
            break
        end = starts[k + 1][0] if k + 1 < len(starts) else len(data)
        out.append((data[h] & 0x1F, data[s:end]))
    return out


def auto_bitrate(width, height, mbps=0, fps=60):
    if mbps > 0:
        return int(mbps * 1_000_000)
    scale = width * height / (1920 * 1080)
    scale *= max(1.0, fps / 60) ** 0.5      # more frames: a bit more bits, each frame a bit smaller
    return int(min(50, max(8, 16 * scale)) * 1_000_000)


class H264Encoder:
    def __init__(self, name, width, height, fps, bitrate):
        if av is None:
            raise RuntimeError('PyAV is not installed')
        self.name = name
        self.desc, self.pix_fmt, self.uses_bitrate, self.option_sets = ENCODERS[name]
        self.width, self.height = width & ~1, height & ~1
        self.fps = max(1, int(fps))
        self.bitrate = bitrate
        self.ctx = None
        self.sps = self.pps = b''
        self._sps_cache = {}
        self._lock = threading.Lock()     # never touch one encoder from two threads
        self.pending = 0
        self.last_pts = -1
        self.t0 = time.monotonic()

    def _open(self):
        fmt = {'br': str(self.bitrate), 'buf': str(max(200_000, self.bitrate * 2 // self.fps))}
        last_error = None
        for options in self.option_sets:
            try:
                ctx = av.CodecContext.create(self.name, 'w')
                ctx.width, ctx.height = self.width, self.height
                ctx.pix_fmt = self.pix_fmt
                ctx.time_base = Fraction(1, 1000)
                ctx.framerate = Fraction(self.fps, 1)
                ctx.gop_size = self.fps * 10
                ctx.max_b_frames = 0
                for attr in ('colorspace', 'color_range', 'color_primaries', 'color_trc'):
                    try:
                        setattr(ctx, attr, 1)        # BT.709, limited range
                    except Exception:
                        pass
                if self.uses_bitrate:
                    ctx.bit_rate = self.bitrate
                ctx.options = {k: v.format(**fmt) for k, v in options.items()}
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore')
                    ctx.open()
                self.ctx = ctx
                self.pending = 0
                return
            except Exception as exc:
                last_error = exc
        raise RuntimeError(f'{self.name}: {last_error}')

    def encode(self, bgra, force_key=False):
        """Encode one BGRX frame. Returns (annex-b bytes, contains_idr)."""
        with self._lock:
            return self._encode(bgra, force_key)

    def _encode(self, bgra, force_key):
        if self.ctx is None:
            self._open()
            force_key = True
        img = np.ascontiguousarray(bgra[:self.height, :self.width])
        frame = av.VideoFrame.from_ndarray(img, format='bgra')
        if self.pix_fmt != 'bgra':
            frame = frame.reformat(format=self.pix_fmt, dst_colorspace='ITU709',
                                   dst_color_range='MPEG')
        pts = int((time.monotonic() - self.t0) * 1000)
        self.last_pts = pts = max(pts, self.last_pts + 1)
        frame.pts = pts
        if force_key:
            frame.pict_type = PICT_I
        packets = self.ctx.encode(frame)
        self.pending = max(0, self.pending + 1 - len(packets))
        if not packets:
            return b'', False
        data = b''.join(bytes(p) for p in packets)
        nals = split_nals(data)
        types = {t for t, _ in nals}
        if 7 in types:
            parts = []
            for t, raw in nals:
                if t == 7:
                    raw = self._fixed_sps(raw)
                    self.sps = raw
                elif t == 8:
                    self.pps = raw
                parts.append(raw)
            data = b''.join(parts)
        elif 8 in types:
            self.pps = next(raw for t, raw in nals if t == 8)
        key = 5 in types
        if key and 7 not in types and self.sps:
            data = self.sps + self.pps + data     # decoder needs SPS/PPS to start here
        return data, key

    def _fixed_sps(self, raw):
        fixed = self._sps_cache.get(raw)
        if fixed is None:
            fixed, info = patch_sps_nal(raw)
            if info:
                log.debug('%s: SPS profile %s, VUI %s, bitstream_restriction %s (reorder=%s) -> reorder=0',
                         self.name, info['profile'], 'yes' if info['had_vui'] else 'no',
                         'yes' if info['had_restriction'] else 'no', info['reorder_before'])
            else:
                log.warning('%s: could not parse the SPS, leaving it as is', self.name)
            if len(self._sps_cache) > 8:
                self._sps_cache.clear()
            self._sps_cache[raw] = fixed
        return fixed

    def end_segment(self):
        """Leaving video mode. An encoder that still holds frames is reopened next
        time, so the next segment never starts with a stale delta frame."""
        if self.pending:
            self.close()

    def close(self):
        """Let the encoder finish its in-flight work, then free it. A hardware
        encoder torn down in the middle of a frame can upset the GPU driver."""
        with self._lock:
            ctx, self.ctx = self.ctx, None
            self.pending = 0
            if ctx is None:
                return
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore')
                    ctx.encode(None)          # drain
            except Exception as exc:
                log.debug('%s: drain failed: %s', self.name, exc)
            try:
                ctx.close()
            except Exception:
                pass
            del ctx


def probe(preferred='auto'):
    """Find a working encoder. Returns (name, description) or (None, reason)."""
    if av is None:
        return None, 'the av (PyAV) package is not installed'
    names = list(ENCODERS) if preferred == 'auto' else [preferred]
    errors = []
    for name in names:
        if name not in ENCODERS or name not in av.codecs_available:
            continue
        try:
            enc = H264Encoder(name, 640, 360, 30, 2_000_000)
            img = np.zeros((360, 640, 4), np.uint8)
            got_key = False
            for i in range(6):
                img[100:200, 100 + i * 30:300 + i * 30, 1] = 200
                _, key = enc.encode(img, force_key=(i == 0))
                got_key = got_key or key
            enc.close()
            if got_key:
                return name, ENCODERS[name][0]
            errors.append(f'{name}: no key frame')
        except Exception as exc:
            errors.append(f'{name}: {exc}')
            log.debug('encoder %s unavailable: %s', name, exc)
    return None, '; '.join(errors) or 'no H.264 encoders'


class MotionDetector:
    """Decides when to switch from JPEG tiles to H.264 and back.

    Enter: a sizeable part of the screen (>= enter_frac) keeps changing for
    enter_time seconds, or two big changes (scrolling, dragging) in a row.
    Leave: no sizeable change for exit_time seconds (the session also leaves
    as soon as the screen is completely still)."""

    def __init__(self, always=False, enter_frac=0.03, enter_time=0.4, big_frac=0.4,
                 exit_time=1.0, max_gap=0.25):
        self.always = always
        self.enter_frac, self.enter_time = enter_frac, enter_time
        self.big_frac, self.exit_time, self.max_gap = big_frac, exit_time, max_gap
        self.reset()

    def reset(self):
        self.run_start = None
        self.run_count = 0
        self.big = 0
        self.last_t = None
        self.last_significant = -1e9

    def update(self, now, frac, in_video):
        if self.always:
            return frac > 0 or in_video
        gap_ok = self.last_t is not None and now - self.last_t <= self.max_gap
        self.last_t = now
        significant = frac >= self.enter_frac
        if significant:
            self.last_significant = now
        if in_video:
            return now - self.last_significant < self.exit_time
        if not significant:
            self.run_start, self.run_count, self.big = None, 0, 0
            return False
        if self.run_start is None or not gap_ok:
            self.run_start, self.run_count = now, 0
        self.run_count += 1
        self.big = self.big + 1 if frac >= self.big_frac else 0
        return self.big >= 2 or (self.run_count >= 4 and now - self.run_start >= self.enter_time)
