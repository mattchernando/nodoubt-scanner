"""Names of the Windows video capture devices, in OpenCV's DirectShow order.

OpenCV opens DirectShow cameras by index and does not say what each index is.
The system device enumerator lists the same devices in the same order, with
the name Windows shows for each, for example "c922 Pro Stream Webcam" or
"OBS Virtual Camera". This talks to it through COM with ctypes so the app
needs no extra package. Any failure returns an empty list and the caller
falls back to "Camera 0", "Camera 1".
"""

from __future__ import annotations

import ctypes
import logging
import os

logger = logging.getLogger(__name__)

_CLSID_SYSTEM_DEVICE_ENUM = "{62BE5D10-60EB-11d0-BD3B-00A0C911CE86}"
_IID_CREATE_DEV_ENUM = "{29840822-5B84-11D0-BD3B-00A0C911CE86}"
_CLSID_VIDEO_INPUT_DEVICES = "{860BB310-5D01-11d0-BD3B-00A0C911CE86}"
_IID_PROPERTY_BAG = "{55272A00-42CB-11CE-8135-00AA004BB851}"
_CLSCTX_INPROC_SERVER = 1
_VT_BSTR = 8

# Positions in each COM interface's method table. 0-2 are IUnknown.
_RELEASE = 2
_CREATE_CLASS_ENUMERATOR = 3
_ENUM_NEXT = 3
_BIND_TO_STORAGE = 9
_PROPERTY_READ = 3


def directshow_device_names() -> list[str]:
    """Device names by DirectShow index. Empty off Windows or when the lookup fails."""
    if os.name != "nt":
        return []
    try:
        return _enumerate()
    except Exception as exc:
        logger.info("Could not list camera names (%s)", type(exc).__name__)
        return []


def unique_labels(names: list[str]) -> list[str]:
    """Names for a picker: blanks become "Camera N" and repeats get a number."""
    labels: list[str] = []
    seen: dict[str, int] = {}
    for index, raw in enumerate(names):
        name = (raw or "").strip() or f"Camera {index}"
        seen[name] = seen.get(name, 0) + 1
        labels.append(name if seen[name] == 1 else f"{name} ({seen[name]})")
    return labels


def _enumerate() -> list[str]:
    from ctypes import POINTER, Structure, byref, c_long, c_ubyte, c_ulong, c_ushort, c_void_p, c_wchar_p

    class Guid(Structure):
        _fields_ = [("a", c_ulong), ("b", c_ushort), ("c", c_ushort), ("d", c_ubyte * 8)]

    class Variant(Structure):
        _fields_ = [
            ("vt", c_ushort),
            ("reserved1", c_ushort),
            ("reserved2", c_ushort),
            ("reserved3", c_ushort),
            ("value", c_void_p),
            ("padding", c_void_p),
        ]

    ole32 = ctypes.oledll.ole32
    oleaut32 = ctypes.oledll.oleaut32

    def guid(text: str) -> Guid:
        value = Guid()
        ole32.CLSIDFromString(c_wchar_p(text), byref(value))
        return value

    def method(obj, index: int, *argtypes):
        table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        return ctypes.WINFUNCTYPE(c_long, c_void_p, *argtypes)(table[index])

    def release(obj) -> None:
        if obj:
            method(obj, _RELEASE)(obj)

    try:
        ole32.CoInitialize(None)
    except OSError:
        # Already initialised on this thread in another mode. COM still works.
        pass

    names: list[str] = []
    device_enum = c_void_p()
    ole32.CoCreateInstance(
        byref(guid(_CLSID_SYSTEM_DEVICE_ENUM)),
        None,
        _CLSCTX_INPROC_SERVER,
        byref(guid(_IID_CREATE_DEV_ENUM)),
        byref(device_enum),
    )
    monikers = c_void_p()
    try:
        result = method(device_enum, _CREATE_CLASS_ENUMERATOR, POINTER(Guid), POINTER(c_void_p), c_ulong)(
            device_enum, byref(guid(_CLSID_VIDEO_INPUT_DEVICES)), byref(monikers), 0
        )
        # S_FALSE with a null enumerator means there are no cameras.
        if result != 0 or not monikers:
            return names
        bag_iid = guid(_IID_PROPERTY_BAG)
        while True:
            moniker = c_void_p()
            fetched = c_ulong()
            result = method(monikers, _ENUM_NEXT, c_ulong, POINTER(c_void_p), POINTER(c_ulong))(
                monikers, 1, byref(moniker), byref(fetched)
            )
            if result != 0 or not moniker:
                break
            name = ""
            bag = c_void_p()
            try:
                result = method(moniker, _BIND_TO_STORAGE, c_void_p, c_void_p, POINTER(Guid), POINTER(c_void_p))(
                    moniker, None, None, byref(bag_iid), byref(bag)
                )
                if result == 0 and bag:
                    variant = Variant()
                    oleaut32.VariantInit(byref(variant))
                    result = method(bag, _PROPERTY_READ, c_wchar_p, POINTER(Variant), c_void_p)(
                        bag, "FriendlyName", byref(variant), None
                    )
                    if result == 0 and variant.vt == _VT_BSTR and variant.value:
                        name = ctypes.wstring_at(variant.value)
                    oleaut32.VariantClear(byref(variant))
            finally:
                release(bag)
                release(moniker)
            names.append(name)
        return names
    finally:
        release(monikers)
        release(device_enum)
