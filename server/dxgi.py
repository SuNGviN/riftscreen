# RiftScreen — second screen over your local network
# Copyright (C) 2026 SuNGviN
# SPDX-License-Identifier: MIT
"""DXGI Desktop Duplication through plain ctypes (no extra packages).

Windows hands over each new desktop frame of one monitor from video memory; nothing is
read back while the screen does not change. This is the way OBS, Parsec and Sunshine
capture, and it is several times faster than GDI BitBlt at 1920x1080 and above.

The D3D11 device is made on the adapter that owns the monitor: a virtual display of
the Virtual Display Driver can sit on another adapter than the main screen.

Only Duplicator talks to COM. Everything it raises is DxgiError with the HRESULT, so
the caller (capture.DxgiGrabber) decides what to do: wait, reopen or use GDI.
"""
import ctypes
from ctypes import POINTER, Structure, byref, c_int, c_long, c_uint, c_void_p, c_wchar, sizeof
from ctypes import wintypes

import numpy as np

# HRESULTs (as unsigned)
S_OK = 0
DXGI_ERROR_INVALID_CALL = 0x887A0001
DXGI_ERROR_NOT_FOUND = 0x887A0002
DXGI_ERROR_UNSUPPORTED = 0x887A0004
DXGI_ERROR_DEVICE_REMOVED = 0x887A0005
DXGI_ERROR_ACCESS_LOST = 0x887A0026
DXGI_ERROR_WAIT_TIMEOUT = 0x887A0027
DXGI_ERROR_SESSION_DISCONNECTED = 0x887A0028
DXGI_ERROR_NOT_CURRENTLY_AVAILABLE = 0x887A0022
E_ACCESSDENIED = 0x80070005
E_NOINTERFACE = 0x80004002

NAMES = {
    DXGI_ERROR_INVALID_CALL: 'INVALID_CALL', DXGI_ERROR_NOT_FOUND: 'NOT_FOUND',
    DXGI_ERROR_UNSUPPORTED: 'UNSUPPORTED', DXGI_ERROR_DEVICE_REMOVED: 'DEVICE_REMOVED',
    DXGI_ERROR_ACCESS_LOST: 'ACCESS_LOST', DXGI_ERROR_WAIT_TIMEOUT: 'WAIT_TIMEOUT',
    DXGI_ERROR_SESSION_DISCONNECTED: 'SESSION_DISCONNECTED',
    DXGI_ERROR_NOT_CURRENTLY_AVAILABLE: 'NOT_CURRENTLY_AVAILABLE',
    E_ACCESSDENIED: 'E_ACCESSDENIED', E_NOINTERFACE: 'E_NOINTERFACE',
}

DXGI_FORMAT_B8G8R8A8_UNORM = 87
DXGI_FORMAT_B8G8R8A8_UNORM_SRGB = 91
BGRA_FORMATS = (DXGI_FORMAT_B8G8R8A8_UNORM, DXGI_FORMAT_B8G8R8A8_UNORM_SRGB)
DXGI_MODE_ROTATION_UNSPECIFIED, DXGI_MODE_ROTATION_IDENTITY = 0, 1
D3D_DRIVER_TYPE_UNKNOWN = 0
D3D11_CREATE_DEVICE_BGRA_SUPPORT = 0x20
D3D11_SDK_VERSION = 7
D3D11_USAGE_STAGING = 3
D3D11_CPU_ACCESS_READ = 0x20000
D3D11_MAP_READ = 1
D3D_FEATURE_LEVELS = (0xb000, 0xa100, 0xa000, 0x9300, 0x9200, 0x9100)   # 11_0 .. 9_1


class DxgiError(OSError):
    def __init__(self, where, hr):
        self.where = where
        self.hr = hr & 0xFFFFFFFF
        name = NAMES.get(self.hr)
        super().__init__(f'{where}: {name + " " if name else ""}0x{self.hr:08X}')


# --------------------------------------------------------------------------
# structures
# --------------------------------------------------------------------------
class GUID(Structure):
    _fields_ = [('Data1', c_uint), ('Data2', ctypes.c_ushort), ('Data3', ctypes.c_ushort),
                ('Data4', ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, text):
        h = text.replace('-', '')
        g = cls(int(h[0:8], 16), int(h[8:12], 16), int(h[12:16], 16))
        for i in range(8):
            g.Data4[i] = int(h[16 + 2 * i:18 + 2 * i], 16)
        return g


IID_IDXGIFactory1 = GUID.parse('770aae78-f26f-4dba-a829-253c83d1b387')
IID_IDXGIOutput1 = GUID.parse('00cddea8-939b-4b83-a340-a685226666cc')
IID_IDXGIOutput5 = GUID.parse('80a07424-ab52-42eb-833c-0c42fd282d98')
IID_ID3D11Texture2D = GUID.parse('6f15aaf2-d208-4e89-9ab4-489535d34f9c')


class DXGI_OUTPUT_DESC(Structure):
    _fields_ = [('DeviceName', c_wchar * 32), ('DesktopCoordinates', wintypes.RECT),
                ('AttachedToDesktop', wintypes.BOOL), ('Rotation', c_uint),
                ('Monitor', c_void_p)]


class DXGI_RATIONAL(Structure):
    _fields_ = [('Numerator', c_uint), ('Denominator', c_uint)]


class DXGI_MODE_DESC(Structure):
    _fields_ = [('Width', c_uint), ('Height', c_uint), ('RefreshRate', DXGI_RATIONAL),
                ('Format', c_uint), ('ScanlineOrdering', c_uint), ('Scaling', c_uint)]


class DXGI_OUTDUPL_DESC(Structure):
    _fields_ = [('ModeDesc', DXGI_MODE_DESC), ('Rotation', c_uint),
                ('DesktopImageInSystemMemory', wintypes.BOOL)]


class DXGI_OUTDUPL_POINTER_POSITION(Structure):
    _fields_ = [('Position', wintypes.POINT), ('Visible', wintypes.BOOL)]


class DXGI_OUTDUPL_FRAME_INFO(Structure):
    _fields_ = [('LastPresentTime', ctypes.c_longlong), ('LastMouseUpdateTime', ctypes.c_longlong),
                ('AccumulatedFrames', c_uint), ('RectsCoalesced', wintypes.BOOL),
                ('ProtectedContentMaskedOut', wintypes.BOOL),
                ('PointerPosition', DXGI_OUTDUPL_POINTER_POSITION),
                ('TotalMetadataBufferSize', c_uint), ('PointerShapeBufferSize', c_uint)]


class DXGI_MAPPED_RECT(Structure):
    _fields_ = [('Pitch', c_int), ('pBits', c_void_p)]


class DXGI_SAMPLE_DESC(Structure):
    _fields_ = [('Count', c_uint), ('Quality', c_uint)]


class D3D11_TEXTURE2D_DESC(Structure):
    _fields_ = [('Width', c_uint), ('Height', c_uint), ('MipLevels', c_uint), ('ArraySize', c_uint),
                ('Format', c_uint), ('SampleDesc', DXGI_SAMPLE_DESC), ('Usage', c_uint),
                ('BindFlags', c_uint), ('CPUAccessFlags', c_uint), ('MiscFlags', c_uint)]


class D3D11_MAPPED_SUBRESOURCE(Structure):
    _fields_ = [('pData', c_void_p), ('RowPitch', c_uint), ('DepthPitch', c_uint)]


# --------------------------------------------------------------------------
# COM by vtable index (checked against the Windows SDK headers)
# --------------------------------------------------------------------------
_HR = c_long
_proto_cache = {}


def _method(obj, index, restype, *argtypes):
    """Function pointer for method `index` of COM object `obj` (an int address)."""
    vtbl = c_void_p.from_address(obj).value
    fn = c_void_p.from_address(vtbl + index * sizeof(c_void_p)).value
    key = (restype, argtypes)
    proto = _proto_cache.get(key)
    if proto is None:
        proto = _proto_cache[key] = ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)
    return lambda *args: proto(fn)(obj, *args)


def _check(where, hr):
    if hr < 0:
        raise DxgiError(where, hr)
    return hr


def _release(obj):
    if obj:
        _method(obj, 2, c_uint)()


def _query(obj, iid, where):
    out = c_void_p()
    _check(where, _method(obj, 0, _HR, POINTER(GUID), POINTER(c_void_p))(byref(iid), byref(out)))
    return out.value


# vtable indexes
# IUnknown: 0 QueryInterface, 1 AddRef, 2 Release; IDXGIObject: 3..6
FACTORY1_ENUMADAPTERS1 = 12
ADAPTER_ENUMOUTPUTS = 7
OUTPUT_GETDESC = 7
OUTPUT1_DUPLICATEOUTPUT = 22
OUTPUT5_DUPLICATEOUTPUT1 = 26
DUPL_GETDESC, DUPL_ACQUIRE, DUPL_MAPDESKTOP, DUPL_UNMAPDESKTOP, DUPL_RELEASEFRAME = 7, 8, 12, 13, 14
DEVICE_CREATETEXTURE2D = 5
TEXTURE2D_GETDESC = 10
CONTEXT_MAP, CONTEXT_UNMAP, CONTEXT_COPYRESOURCE = 14, 15, 47


_dll = {}


def _lib(name):
    if name not in _dll:
        _dll[name] = ctypes.WinDLL(name)
    return _dll[name]


def find_output(device_name):
    """(adapter, output) COM pointers for the monitor called device_name (\\\\.\\DISPLAYn),
    or (None, None). The caller releases both."""
    factory = c_void_p()
    create = _lib('dxgi').CreateDXGIFactory1
    create.restype, create.argtypes = _HR, [POINTER(GUID), POINTER(c_void_p)]
    _check('CreateDXGIFactory1', create(byref(IID_IDXGIFactory1), byref(factory)))
    factory = factory.value
    try:
        ai = 0
        while True:
            adapter = c_void_p()
            hr = _method(factory, FACTORY1_ENUMADAPTERS1, _HR, c_uint, POINTER(c_void_p))(ai, byref(adapter))
            if hr & 0xFFFFFFFF == DXGI_ERROR_NOT_FOUND:
                return None, None
            _check('EnumAdapters1', hr)
            adapter = adapter.value
            oi = 0
            keep = False
            try:
                while True:
                    output = c_void_p()
                    hr = _method(adapter, ADAPTER_ENUMOUTPUTS, _HR, c_uint, POINTER(c_void_p))(oi, byref(output))
                    if hr & 0xFFFFFFFF == DXGI_ERROR_NOT_FOUND:
                        break
                    _check('EnumOutputs', hr)
                    output = output.value
                    desc = DXGI_OUTPUT_DESC()
                    _method(output, OUTPUT_GETDESC, _HR, POINTER(DXGI_OUTPUT_DESC))(byref(desc))
                    if desc.DeviceName.upper() == device_name.upper():
                        keep = True
                        return adapter, output
                    _release(output)
                    oi += 1
            finally:
                if not keep:
                    _release(adapter)
            ai += 1
    finally:
        _release(factory)


class Duplicator:
    """Desktop Duplication of one monitor. Not thread-safe: use it from one thread."""

    def __init__(self, device_name):
        self.device_name = device_name
        self.device = self.context = self.dupl = self.staging = None
        self.held = False                 # a frame is acquired and not released yet
        self.width = self.height = 0
        self.format = 0
        self.sysmem = False
        self.rotation = DXGI_MODE_ROTATION_IDENTITY
        self.method = ''                  # 'DuplicateOutput1' or 'DuplicateOutput'
        adapter, output = find_output(device_name)
        if not output:
            raise DxgiError(f'no DXGI output for {device_name}', DXGI_ERROR_NOT_FOUND)
        try:
            self._create_device(adapter)
            self._duplicate(output)
        except Exception:
            self.close()
            raise
        finally:
            _release(output)
            _release(adapter)

    def _create_device(self, adapter):
        create = _lib('d3d11').D3D11CreateDevice
        create.restype = _HR
        create.argtypes = [c_void_p, c_uint, c_void_p, c_uint, POINTER(c_uint), c_uint, c_uint,
                           POINTER(c_void_p), POINTER(c_uint), POINTER(c_void_p)]
        levels = (c_uint * len(D3D_FEATURE_LEVELS))(*D3D_FEATURE_LEVELS)
        device, context, got = c_void_p(), c_void_p(), c_uint()
        # with an explicit adapter the driver type must be UNKNOWN
        _check('D3D11CreateDevice', create(adapter, D3D_DRIVER_TYPE_UNKNOWN, None,
                                           D3D11_CREATE_DEVICE_BGRA_SUPPORT, levels, len(levels),
                                           D3D11_SDK_VERSION, byref(device), byref(got), byref(context)))
        self.device, self.context = device.value, context.value

    def _duplicate(self, output):
        dupl = c_void_p()
        out5 = None
        try:
            out5 = _query(output, IID_IDXGIOutput5, 'QueryInterface(IDXGIOutput5)')
        except DxgiError:
            out5 = None                   # Windows 10 before 1703
        err = None
        if out5:
            # ask for 8-bit BGRA: Windows converts an HDR desktop for us
            fmts = (c_uint * 1)(DXGI_FORMAT_B8G8R8A8_UNORM)
            try:
                hr = _method(out5, OUTPUT5_DUPLICATEOUTPUT1, _HR, c_void_p, c_uint, c_uint,
                             POINTER(c_uint), POINTER(c_void_p))(self.device, 0, 1, fmts, byref(dupl))
                if hr >= 0:
                    self.method = 'DuplicateOutput1'
                else:
                    err = DxgiError('DuplicateOutput1', hr)
            finally:
                _release(out5)
        if not dupl.value:
            out1 = _query(output, IID_IDXGIOutput1, 'QueryInterface(IDXGIOutput1)')
            try:
                hr = _method(out1, OUTPUT1_DUPLICATEOUTPUT, _HR, c_void_p, POINTER(c_void_p))(self.device, byref(dupl))
            finally:
                _release(out1)
            if hr < 0:
                raise DxgiError('DuplicateOutput', hr) if err is None or (hr & 0xFFFFFFFF) != DXGI_ERROR_UNSUPPORTED else err
            self.method = 'DuplicateOutput'
        self.dupl = dupl.value
        desc = DXGI_OUTDUPL_DESC()
        _method(self.dupl, DUPL_GETDESC, None, POINTER(DXGI_OUTDUPL_DESC))(byref(desc))
        self.width, self.height = desc.ModeDesc.Width, desc.ModeDesc.Height
        self.format = desc.ModeDesc.Format
        self.rotation = desc.Rotation
        self.sysmem = bool(desc.DesktopImageInSystemMemory)

    # ----------------------------------------------------------------------
    def acquire(self, timeout_ms, dest):
        """Wait up to timeout_ms for a change. Returns (image_updated, info):
        image_updated True means `dest` ((h, w, 4) uint8) now holds the new desktop image;
        False with info means only the mouse moved. Returns None on timeout."""
        self.release()
        info = DXGI_OUTDUPL_FRAME_INFO()
        res = c_void_p()
        hr = _method(self.dupl, DUPL_ACQUIRE, _HR, c_uint, POINTER(DXGI_OUTDUPL_FRAME_INFO),
                     POINTER(c_void_p))(max(0, int(timeout_ms)), byref(info), byref(res))
        if hr & 0xFFFFFFFF == DXGI_ERROR_WAIT_TIMEOUT:
            return None
        _check('AcquireNextFrame', hr)
        self.held = True
        try:
            if info.LastPresentTime == 0:          # only the mouse moved
                return False, info
            if self.sysmem:
                self._read_sysmem(dest)
            else:
                self._read_texture(res.value, dest)
            return True, info
        finally:
            _release(res.value)
            self.release()

    def _read_sysmem(self, dest):
        rect = DXGI_MAPPED_RECT()
        _check('MapDesktopSurface', _method(self.dupl, DUPL_MAPDESKTOP, _HR, POINTER(DXGI_MAPPED_RECT))(byref(rect)))
        try:
            self._copy(rect.pBits, rect.Pitch, dest)
        finally:
            _method(self.dupl, DUPL_UNMAPDESKTOP, _HR)()

    def _read_texture(self, resource, dest):
        tex = _query(resource, IID_ID3D11Texture2D, 'QueryInterface(ID3D11Texture2D)')
        try:
            if self.staging is None:
                d = D3D11_TEXTURE2D_DESC()
                _method(tex, TEXTURE2D_GETDESC, None, POINTER(D3D11_TEXTURE2D_DESC))(byref(d))
                d.MipLevels = d.ArraySize = 1
                d.SampleDesc.Count, d.SampleDesc.Quality = 1, 0
                d.Usage, d.BindFlags, d.CPUAccessFlags, d.MiscFlags = D3D11_USAGE_STAGING, 0, D3D11_CPU_ACCESS_READ, 0
                staging = c_void_p()
                _check('CreateTexture2D', _method(self.device, DEVICE_CREATETEXTURE2D, _HR, POINTER(D3D11_TEXTURE2D_DESC),
                                                  c_void_p, POINTER(c_void_p))(byref(d), None, byref(staging)))
                self.staging = staging.value
            _method(self.context, CONTEXT_COPYRESOURCE, None, c_void_p, c_void_p)(self.staging, tex)
        finally:
            _release(tex)
        self.release()                     # the GPU copy is queued: give the frame back early
        mapped = D3D11_MAPPED_SUBRESOURCE()
        _check('Map', _method(self.context, CONTEXT_MAP, _HR, c_void_p, c_uint, c_uint, c_uint,
                              POINTER(D3D11_MAPPED_SUBRESOURCE))(self.staging, 0, D3D11_MAP_READ, 0, byref(mapped)))
        try:
            self._copy(mapped.pData, mapped.RowPitch, dest)
        finally:
            _method(self.context, CONTEXT_UNMAP, None, c_void_p, c_uint)(self.staging, 0)

    def _copy(self, ptr, pitch, dest):
        h, w = self.height, self.width
        if not ptr or pitch < w * 4:
            raise DxgiError('mapped surface', DXGI_ERROR_INVALID_CALL)
        buf = (ctypes.c_uint8 * (pitch * h)).from_address(ptr)
        src = np.frombuffer(buf, dtype=np.uint8).reshape(h, pitch)[:, :w * 4].reshape(h, w, 4)
        np.copyto(dest, src)

    def release(self):
        if self.held and self.dupl:
            self.held = False
            _method(self.dupl, DUPL_RELEASEFRAME, _HR)()

    def close(self):
        try:
            self.release()
        except Exception:
            pass
        for name in ('staging', 'dupl', 'context', 'device'):
            obj = getattr(self, name)
            setattr(self, name, None)
            try:
                _release(obj)
            except Exception:
                pass
