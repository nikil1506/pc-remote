"""Switch which monitors are active, using the Windows CCD API (no dependencies)."""
import ctypes
from ctypes import wintypes as W

user32 = ctypes.WinDLL("user32")

QDC_ALL_PATHS = 0x1
QDC_ONLY_ACTIVE_PATHS = 0x2
SDC_TOPOLOGY_SUPPLIED = 0x10
SDC_USE_SUPPLIED_DISPLAY_CONFIG = 0x20
SDC_VALIDATE = 0x40
SDC_APPLY = 0x80
SDC_SAVE_TO_DATABASE = 0x200
SDC_ALLOW_CHANGES = 0x400
SDC_ALLOW_PATH_ORDER_CHANGES = 0x2000
PATH_ACTIVE = 0x1
IDX_INVALID = 0xFFFFFFFF


class LUID(ctypes.Structure):
    _fields_ = [("Low", W.DWORD), ("High", W.LONG)]


class SourceInfo(ctypes.Structure):
    _fields_ = [("adapterId", LUID), ("id", W.UINT), ("modeInfoIdx", W.UINT),
                ("statusFlags", W.UINT)]


class Rational(ctypes.Structure):
    _fields_ = [("Numerator", W.UINT), ("Denominator", W.UINT)]


class TargetInfo(ctypes.Structure):
    _fields_ = [("adapterId", LUID), ("id", W.UINT), ("modeInfoIdx", W.UINT),
                ("outputTechnology", W.UINT), ("rotation", W.UINT), ("scaling", W.UINT),
                ("refreshRate", Rational), ("scanLineOrdering", W.UINT),
                ("targetAvailable", W.BOOL), ("statusFlags", W.UINT)]


class PathInfo(ctypes.Structure):
    _fields_ = [("source", SourceInfo), ("target", TargetInfo), ("flags", W.UINT)]


class ModeInfo(ctypes.Structure):
    # Only passed back and forth to Windows, so the contents can stay opaque.
    _fields_ = [("data", ctypes.c_byte * 64)]


class DeviceInfoHeader(ctypes.Structure):
    _fields_ = [("type", W.UINT), ("size", W.UINT), ("adapterId", LUID), ("id", W.UINT)]


class TargetName(ctypes.Structure):
    _fields_ = [("header", DeviceInfoHeader), ("flags", W.UINT), ("outputTechnology", W.UINT),
                ("edidManufactureId", W.USHORT), ("edidProductCodeId", W.USHORT),
                ("connectorInstance", W.UINT), ("friendlyName", W.WCHAR * 64),
                ("devicePath", W.WCHAR * 128)]


def _query(flags):
    n_paths, n_modes = W.UINT(), W.UINT()
    err = user32.GetDisplayConfigBufferSizes(flags, ctypes.byref(n_paths), ctypes.byref(n_modes))
    if err:
        raise OSError(f"GetDisplayConfigBufferSizes failed (error {err})")
    paths = (PathInfo * n_paths.value)()
    modes = (ModeInfo * n_modes.value)()
    err = user32.QueryDisplayConfig(flags, ctypes.byref(n_paths), paths,
                                    ctypes.byref(n_modes), modes, None)
    if err:
        raise OSError(f"QueryDisplayConfig failed (error {err})")
    return list(paths[: n_paths.value])


def _target_name(path):
    info = TargetName()
    info.header.type = 2  # DISPLAYCONFIG_DEVICE_INFO_GET_TARGET_NAME
    info.header.size = ctypes.sizeof(info)
    info.header.adapterId = path.target.adapterId
    info.header.id = path.target.id
    if user32.DisplayConfigGetDeviceInfo(ctypes.byref(info)):
        return ""
    return info.friendlyName


def _adapter(luid):
    return (luid.Low, luid.High)


def list_displays():
    """Connected displays as [{'name': str, 'active': bool}]."""
    found = {}
    for p in _query(QDC_ALL_PATHS):
        if not p.target.targetAvailable:
            continue
        key = (_adapter(p.target.adapterId), p.target.id)
        entry = found.setdefault(key, {"name": _target_name(p), "active": False})
        entry["active"] = entry["active"] or bool(p.flags & PATH_ACTIVE)
    return list(found.values())


def _build_paths(names):
    """One path per wanted display, each with its own source (= extend, not clone)."""
    all_paths = [p for p in _query(QDC_ALL_PATHS) if p.target.targetAvailable]
    chosen, used_sources = [], set()
    for name in names:
        candidates = [p for p in all_paths if _target_name(p).lower() == name.lower()]
        if not candidates:
            raise OSError(f"Display '{name}' was not found. Is it plugged in and powered?")
        # Keep the current wiring where the display is already on.
        candidates.sort(key=lambda p: (not p.flags & PATH_ACTIVE, p.source.id))
        for p in candidates:
            source = (_adapter(p.source.adapterId), p.source.id)
            if source not in used_sources:
                used_sources.add(source)
                chosen.append(p)
                break
        else:
            raise OSError(f"No free display output for '{name}'")

    array = (PathInfo * len(chosen))(*chosen)
    for p in array:
        p.flags = PATH_ACTIVE
        p.source.modeInfoIdx = IDX_INVALID
        p.target.modeInfoIdx = IDX_INVALID
    return array


def switch_to(names, validate_only=False):
    """Make exactly these displays active, in extend mode."""
    if not names:
        raise OSError("No displays chosen. Set 'monitors' and 'tv' in config.json.")
    paths = _build_paths(names)
    action = SDC_VALIDATE if validate_only else SDC_APPLY

    # First choice: Windows restores the resolution, refresh rate and layout
    # it last used for this set of displays.
    err = user32.SetDisplayConfig(len(paths), paths, 0, None,
                                  action | SDC_TOPOLOGY_SUPPLIED | SDC_ALLOW_PATH_ORDER_CHANGES)
    if not err:
        return "restored"

    # This combination has never been used: let Windows pick the modes.
    flags = action | SDC_USE_SUPPLIED_DISPLAY_CONFIG | SDC_ALLOW_CHANGES
    if not validate_only:
        flags |= SDC_SAVE_TO_DATABASE
    err2 = user32.SetDisplayConfig(len(paths), paths, 0, None, flags)
    if 5 in (err, err2):  # access denied: the lock screen owns the display
        raise OSError("Unlock the PC to switch screens")
    if err2:
        raise OSError(f"Windows refused the display change (errors {err}, {err2})")
    return "new layout"
