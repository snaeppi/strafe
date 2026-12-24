"""Open Image Denoise, straight from the library that ships with Blender."""

import ctypes
import pathlib

import bpy
import numpy as np

_FLOAT3 = 3
_lib = None


def _load():
    global _lib
    if _lib is None:
        folder = pathlib.Path(bpy.app.binary_path).parents[1] / "Resources/lib"
        _lib = ctypes.CDLL(str(folder / "libOpenImageDenoise.dylib"))
        for name in ("oidnNewDevice", "oidnNewFilter", "oidnNewBuffer"):
            getattr(_lib, name).restype = ctypes.c_void_p
    return _lib


def lightmap(image):
    """Denoised copy of an (h, w, 3) float32 HDR irradiance image."""
    lib, h, w = _load(), *image.shape[:2]
    p, size = ctypes.c_void_p, ctypes.c_size_t
    data = np.ascontiguousarray(image, np.float32)
    device = p(lib.oidnNewDevice(ctypes.c_int(0)))
    lib.oidnCommitDevice(device)
    buffer = p(lib.oidnNewBuffer(device, size(data.nbytes)))
    lib.oidnWriteBuffer(buffer, size(0), size(data.nbytes), data.ctypes.data_as(p))
    task = p(lib.oidnNewFilter(device, b"RT"))
    for role in (b"color", b"output"):
        lib.oidnSetFilterImage(task, role, buffer, ctypes.c_int(_FLOAT3), size(w), size(h), size(0),
                               size(0), size(0))
    lib.oidnSetFilterBool(task, b"hdr", ctypes.c_bool(True))
    lib.oidnCommitFilter(task)
    lib.oidnExecuteFilter(task)
    message = ctypes.c_char_p()
    if lib.oidnGetDeviceError(device, ctypes.byref(message)):
        raise RuntimeError(f"denoiser: {message.value.decode()}")
    out = np.empty_like(data)
    lib.oidnReadBuffer(buffer, size(0), size(data.nbytes), out.ctypes.data_as(p))
    lib.oidnReleaseFilter(task)
    lib.oidnReleaseBuffer(buffer)
    lib.oidnReleaseDevice(device)
    return out
