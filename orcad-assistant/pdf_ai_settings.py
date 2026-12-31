"""Windows user-scoped storage for AI provider settings."""
import ctypes
import json
import os
from pathlib import Path
import sys
import tempfile
from ctypes import wintypes


class DataBlob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(data, protect):
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    release = kernel.LocalFree
    release.argtypes = [ctypes.c_void_p]
    release.restype = ctypes.c_void_p
    convert = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    convert.argtypes = [ctypes.POINTER(DataBlob), ctypes.c_void_p, ctypes.c_void_p,
                        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob)]
    convert.restype = wintypes.BOOL
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source, target = DataBlob(len(data), buffer), DataBlob()
    if not convert(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(target.data, target.size)
    finally:
        release(target.data)


def user_path():
    local = os.environ.get('LOCALAPPDATA')
    return Path(local)/'symble-foot-print-auto'/'ai-settings.dpapi' if sys.platform=='win32' and local else None


def load(path):
    if path is None or not path.is_file():
        return {}
    return json.loads(_dpapi(path.read_bytes(), protect=False).decode('utf-8'))


def save(path, settings):
    if path is None:
        return
    encrypted = _dpapi(json.dumps(settings).encode('utf-8'), protect=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        staging = Path(temp.name)
        temp.write(encrypted)
    try:
        staging.replace(path)
    finally:
        staging.unlink(missing_ok=True)
