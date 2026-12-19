# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""Rewrite an H.264 SPS so decoders output every frame at once.

Without VUI bitstream_restriction a decoder must assume frames may be
reordered and may hold up to 16 frames before showing any (hardware decoders
in Chrome do this). Our streams never reorder frames (no B-frames), so we add
or fix bitstream_restriction with max_num_reorder_frames = 0.
"""

HIGH_PROFILES = {100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135}


def unescape(data):
    out = bytearray()
    zeros = 0
    for b in data:
        if zeros >= 2 and b == 3:
            zeros = 0
            continue
        out.append(b)
        zeros = zeros + 1 if b == 0 else 0
    return bytes(out)


def escape(data):
    out = bytearray()
    zeros = 0
    for b in data:
        if zeros >= 2 and b <= 3:
            out.append(3)
            zeros = 0
        out.append(b)
        zeros = zeros + 1 if b == 0 else 0
    return bytes(out)


class BitReader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def u(self, n):
        v = 0
        for _ in range(n):
            byte = self.data[self.pos >> 3]
            v = (v << 1) | ((byte >> (7 - (self.pos & 7))) & 1)
            self.pos += 1
        return v

    def ue(self):
        zeros = 0
        while self.u(1) == 0:
            zeros += 1
            if zeros > 31:
                raise ValueError('bad exp-golomb')
        return (1 << zeros) - 1 + (self.u(zeros) if zeros else 0)

    def se(self):
        k = self.ue()
        return (k + 1) // 2 if k & 1 else -(k // 2)


class BitWriter:
    def __init__(self):
        self.bits = []

    def u(self, n, v):
        for i in range(n - 1, -1, -1):
            self.bits.append((v >> i) & 1)

    def ue(self, v):
        v += 1
        n = v.bit_length()
        self.u(n - 1, 0)
        self.u(n, v)

    def se(self, v):
        self.ue(2 * v - 1 if v > 0 else -2 * v)

    def trailing(self):
        self.bits.append(1)
        while len(self.bits) % 8:
            self.bits.append(0)

    def bytes(self):
        out = bytearray()
        for i in range(0, len(self.bits), 8):
            b = 0
            for bit in self.bits[i:i + 8]:
                b = (b << 1) | bit
            out.append(b)
        return bytes(out)


class _Copier:
    """Reads a field and writes it back unchanged."""

    def __init__(self, r, w):
        self.r, self.w = r, w

    def u(self, n):
        v = self.r.u(n)
        self.w.u(n, v)
        return v

    def ue(self):
        v = self.r.ue()
        self.w.ue(v)
        return v

    def se(self):
        v = self.r.se()
        self.w.se(v)
        return v


def _scaling_list(c, size):
    last, nxt = 8, 8
    for _ in range(size):
        if nxt != 0:
            delta = c.se()
            nxt = (last + delta + 256) % 256
        last = nxt if nxt != 0 else last


def _hrd(c):
    cnt = c.ue() + 1
    c.u(4)
    c.u(4)
    for _ in range(cnt):
        c.ue()
        c.ue()
        c.u(1)
    c.u(5)
    c.u(5)
    c.u(5)
    c.u(5)


def _write_restriction(w, max_ref):
    w.u(1, 1)          # motion_vectors_over_pic_boundaries_flag
    w.ue(2)            # max_bytes_per_pic_denom (default)
    w.ue(1)            # max_bits_per_mb_denom (default)
    w.ue(15)           # log2_max_mv_length_horizontal
    w.ue(15)           # log2_max_mv_length_vertical
    w.ue(0)            # max_num_reorder_frames
    w.ue(max(1, max_ref))   # max_dec_frame_buffering


def patch_sps_rbsp(rbsp):
    """rbsp: SPS payload after the NAL header, without emulation prevention.
    Returns (new_rbsp, info)."""
    r, w = BitReader(rbsp), BitWriter()
    c = _Copier(r, w)
    profile = c.u(8)
    c.u(8)                               # constraint flags + reserved
    c.u(8)                               # level_idc
    c.ue()                               # seq_parameter_set_id
    if profile in HIGH_PROFILES:
        chroma = c.ue()
        if chroma == 3:
            c.u(1)
        c.ue()
        c.ue()
        c.u(1)
        if c.u(1):                       # seq_scaling_matrix_present_flag
            for i in range(12 if chroma == 3 else 8):
                if c.u(1):
                    _scaling_list(c, 16 if i < 6 else 64)
    c.ue()                               # log2_max_frame_num_minus4
    poc_type = c.ue()
    if poc_type == 0:
        c.ue()
    elif poc_type == 1:
        c.u(1)
        c.se()
        c.se()
        for _ in range(c.ue()):
            c.se()
    max_ref = c.ue()
    c.u(1)
    c.ue()
    c.ue()
    if not c.u(1):                       # frame_mbs_only_flag
        c.u(1)
    c.u(1)
    if c.u(1):                           # frame_cropping_flag
        for _ in range(4):
            c.ue()
    info = {'profile': profile, 'max_ref': max_ref, 'had_vui': False,
            'had_restriction': False, 'reorder_before': None}
    vui = r.u(1)
    w.u(1, 1)                            # we always write a VUI
    if not vui:
        # aspect ratio, overscan, video signal, chroma loc, timing, NAL HRD, VCL HRD,
        # pic_struct: all absent; then bitstream_restriction_flag = 1
        for _ in range(8):
            w.u(1, 0)
        w.u(1, 1)
        _write_restriction(w, max_ref)
        w.trailing()
        return w.bytes(), info
    info['had_vui'] = True
    if c.u(1):                           # aspect_ratio_info_present_flag
        if c.u(8) == 255:
            c.u(16)
            c.u(16)
    if c.u(1):                           # overscan_info_present_flag
        c.u(1)
    if c.u(1):                           # video_signal_type_present_flag
        c.u(3)
        c.u(1)
        if c.u(1):
            c.u(8)
            c.u(8)
            c.u(8)
    if c.u(1):                           # chroma_loc_info_present_flag
        c.ue()
        c.ue()
    if c.u(1):                           # timing_info_present_flag
        c.u(32)
        c.u(32)
        c.u(1)
    nal_hrd = c.u(1)
    if nal_hrd:
        _hrd(c)
    vcl_hrd = c.u(1)
    if vcl_hrd:
        _hrd(c)
    if nal_hrd or vcl_hrd:
        c.u(1)                           # low_delay_hrd_flag
    c.u(1)                               # pic_struct_present_flag
    if r.u(1):                           # bitstream_restriction_flag
        info['had_restriction'] = True
        r.u(1)
        r.ue()
        r.ue()
        r.ue()
        r.ue()
        info['reorder_before'] = r.ue()
        r.ue()
    w.u(1, 1)
    _write_restriction(w, max_ref)
    w.trailing()
    return w.bytes(), info


def patch_sps_nal(nal):
    """nal: SPS with start code. Returns the patched NAL (or the original on any error)."""
    try:
        i = nal.index(b'\x00\x00\x01') + 3
        start, header, payload = nal[:i], nal[i:i + 1], nal[i + 1:]
        if not header or header[0] & 0x1F != 7:
            return nal, None
        rbsp, info = patch_sps_rbsp(unescape(payload))
        return start + header + escape(rbsp), info
    except Exception:
        return nal, None
