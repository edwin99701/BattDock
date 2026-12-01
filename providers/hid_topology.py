"""按 Windows 物理容器关联 HID 集合。仅查询 PnP 属性，不打开 HID 句柄。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import logging
import re
import sys
from uuid import UUID

from .bluetooth_provider import _DEVPROPKEY, _GUID, _SP_DEVINFO_DATA, _make_guid

_logger = logging.getLogger(__name__)


class _SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", _GUID),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.c_void_p),
    ]


_CONTAINER_ID = _DEVPROPKEY(_make_guid(0x8C7ED206, 0x3F8A, 0x4827, "B3ABAE9E1FAEFC6C"), 2)
_PARENT_ID = _DEVPROPKEY(_make_guid(0x4340A6C5, 0x93FA, 0x4706, "972C7B648008A5A7"), 8)
_SYSTEM_CONTAINERS = {"00000000-0000-0000-0000-000000000000", "00000000-0000-0000-ffff-ffffffffffff"}
_GENERIC_PARENT_PREFIXES = ("htree\\root\\", "acpi\\", "pci\\", "usb\\root_hub")
_WIN_HID_PATH_RE = re.compile(
    r"^(?P<prefix>(?:\\\\\?\\|//\?/)?hid#[^#]+)#(?P<inst>[^#]+)#\{[0-9a-f-]+\}$",
    re.IGNORECASE,
)
_VIRTUAL_HID_NAME_TOKENS = (
    "hid vhf driver",
    "virtual hid",
    "vhf driver",
    "virtual keyboard",
    "virtual mouse",
    "virtual gamepad",
    "virtual controller",
    "vigem",
    "vjoy",
    "parsec",
    "sunshine virtual",
    "moonlight",
    "remote desktop",
    "rdp hid",
    "converted portable device",
    "microsoft input configuration",
    "wireless radio controls",
    "hid-compliant system controller",
    "system control",
    "hid-compliant consumer control",
    "hid-compliant vendor-defined",
    "gpio laptop",
)
_VIRTUAL_HID_PATH_TOKENS = (
    "hid#vhf",
    "\\vhf#",
    "root#vhf",
    "root\\vhf",
    "swd#vhf",
    "swd\\vhf",
    "root#hid",
    "root\\hid",
    "root#system",
    "root\\system",
    "vigembus",
    "vjoy",
    "parsec",
    "rdpbus",
    "ts_hid",
)


def is_virtual_hid_device(row: dict) -> bool:
    """识别并过滤 HID VHF Driver 等 Windows 系统虚拟 HID 驱动节点，主列表与手动识别均须排除。"""
    if not isinstance(row, dict):
        return True
    prod = str(row.get("product_string") or "").strip().lower()
    mfg = str(row.get("manufacturer_string") or "").strip().lower()
    parent = str(row.get("parent_id") or "").strip().lower()
    raw_path = row.get("path", "")
    path = (
        raw_path.decode("utf-8", "ignore").lower()
        if isinstance(raw_path, (bytes, bytearray))
        else str(raw_path).lower()
    )
    if any(tok in prod for tok in _VIRTUAL_HID_NAME_TOKENS):
        return True
    if "virtual hid" in mfg or "vhf" == mfg or "vigem" in mfg:
        return True
    if any(tok in path for tok in _VIRTUAL_HID_PATH_TOKENS):
        return True
    if any(tok in parent for tok in ("root\\vhf", "swd\\vhf", "vigem", "vjoy", "rdpbus", "root\\hid")):
        return True
    return False


def _detail_struct_cb_size() -> int:
    """SP_DEVICE_INTERFACE_DETAIL_DATA_W 的 cbSize 在 64 位 Windows 为 8，32 位为 6。"""
    return 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6


def _normalize_fallback_hid_identity(path_text: str) -> str:
    """无 ContainerID/ParentID 时仅合并同一物理接口的多 Collection，保留端口实例避免同型号误合并。"""
    low = path_text.lower()
    m = _WIN_HID_PATH_RE.match(low)
    if not m:
        return "path:" + low
    prefix = re.sub(r"&col[0-9a-f]{2}", "", m.group("prefix"))
    # Windows 多 Collection 路径末段常为 &0000/&0001/&0002，保留前部端口实例段以区分不同物理端口
    inst = re.sub(r"&[0-9a-f]{4}$", "", m.group("inst"))
    return f"iface:{prefix}#{inst}"


def _is_usable_parent_id(parent_id: str) -> bool:
    low = parent_id.strip().lower()
    if not low:
        return False
    return not any(low.startswith(prefix) for prefix in _GENERIC_PARENT_PREFIXES)


def annotate_hid_snapshot(snapshot: list[dict]) -> list[dict]:
    """只在全量扫描时补充物理容器 ID 与父设备实例 ID。保留原有接口和顺序供各协议使用。"""
    if sys.platform != "win32":
        return snapshot
    pending = [row for row in snapshot if row.get("path") and not row.get("container_id") and not row.get("parent_id")]
    if not pending:
        return snapshot
    api = ctypes.WinDLL("setupapi", use_last_error=True)
    api.SetupDiCreateDeviceInfoList.argtypes = [ctypes.c_void_p, wintypes.HWND]
    api.SetupDiCreateDeviceInfoList.restype = ctypes.c_void_p
    api.SetupDiOpenDeviceInterfaceW.argtypes = [
        ctypes.c_void_p, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA),
    ]
    api.SetupDiOpenDeviceInterfaceW.restype = wintypes.BOOL
    api.SetupDiGetDeviceInterfaceDetailW.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(_SP_DEVICE_INTERFACE_DATA), ctypes.c_void_p,
        wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(_SP_DEVINFO_DATA),
    ]
    api.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL
    api.SetupDiGetDevicePropertyW.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(_SP_DEVINFO_DATA), ctypes.POINTER(_DEVPROPKEY),
        ctypes.POINTER(wintypes.ULONG), ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), wintypes.DWORD,
    ]
    api.SetupDiGetDevicePropertyW.restype = wintypes.BOOL
    api.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    api.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL

    info_set = api.SetupDiCreateDeviceInfoList(None, None)
    if not info_set or info_set == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    containers: dict[bytes | str, str] = {}
    parents: dict[bytes | str, str] = {}
    detail_cb_size = _detail_struct_cb_size()
    try:
        for row in pending:
            path = row["path"]
            text_path = path.decode("utf-8", "replace") if isinstance(path, bytes) else str(path)
            interface = _SP_DEVICE_INTERFACE_DATA()
            interface.cbSize = ctypes.sizeof(interface)
            if not api.SetupDiOpenDeviceInterfaceW(info_set, text_path, 0, ctypes.byref(interface)):
                continue
            info = _SP_DEVINFO_DATA()
            info.cbSize = ctypes.sizeof(info)
            required = wintypes.DWORD(0)
            api.SetupDiGetDeviceInterfaceDetailW(
                info_set, ctypes.byref(interface), None, 0,
                ctypes.byref(required), ctypes.byref(info),
            )
            # Windows 10 部分驱动仅在传入有效缓冲区执行第二次调用时才填充 SP_DEVINFO_DATA.DevInst
            if not info.DevInst and required.value >= detail_cb_size:
                buf_size = int(required.value)
                detail_buf = (ctypes.c_ubyte * buf_size)()
                ctypes.memmove(detail_buf, ctypes.byref(wintypes.DWORD(detail_cb_size)), 4)
                info = _SP_DEVINFO_DATA()
                info.cbSize = ctypes.sizeof(info)
                api.SetupDiGetDeviceInterfaceDetailW(
                    info_set, ctypes.byref(interface), detail_buf, buf_size,
                    None, ctypes.byref(info),
                )
            if not info.DevInst:
                continue
            prop_type = wintypes.ULONG()
            container = (ctypes.c_ubyte * 16)()
            if api.SetupDiGetDevicePropertyW(
                info_set, ctypes.byref(info), ctypes.byref(_CONTAINER_ID),
                ctypes.byref(prop_type), container, len(container), None, 0,
            ):
                if prop_type.value == 0x0000000D:  # DEVPROP_TYPE_GUID
                    containers[path] = str(UUID(bytes_le=bytes(container)))
            parent_type = wintypes.ULONG()
            parent_buf = ctypes.create_unicode_buffer(260)
            if api.SetupDiGetDevicePropertyW(
                info_set, ctypes.byref(info), ctypes.byref(_PARENT_ID),
                ctypes.byref(parent_type), parent_buf, ctypes.sizeof(parent_buf), None, 0,
            ):
                if parent_type.value == 0x00000012:  # DEVPROP_TYPE_STRING
                    p_val = parent_buf.value.strip()
                    if _is_usable_parent_id(p_val):
                        parents[path] = p_val
    finally:
        api.SetupDiDestroyDeviceInfoList(info_set)
    out = []
    for row in snapshot:
        p = row.get("path")
        updates = {}
        if p in containers and not row.get("container_id"):
            updates["container_id"] = containers[p]
        if p in parents and not row.get("parent_id"):
            updates["parent_id"] = parents[p]
        out.append({**row, **updates} if updates else row)
    return out


def hid_physical_groups(snapshot: list[dict]) -> dict[tuple[int, int, str], list[dict]]:
    """三级物理归并：有效 ContainerID -> 父设备实例 ID -> 剥离 Col 的接口路径，兼顾防重复与防误合并。"""
    groups: dict[tuple[int, int, str], list[dict]] = {}
    for row in snapshot:
        path = row.get("path")
        vid, pid = int(row.get("vendor_id") or 0), int(row.get("product_id") or 0)
        if not path or not vid:
            continue
        container = str(row.get("container_id") or "").strip("{}").lower()
        parent = str(row.get("parent_id") or "").strip()
        if container and container not in _SYSTEM_CONTAINERS:
            identity = "container:" + container
        elif _is_usable_parent_id(parent):
            identity = "parent:" + parent.lower()
        else:
            path_text = path.decode("utf-8", "replace") if isinstance(path, bytes) else str(path)
            identity = _normalize_fallback_hid_identity(path_text)
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
        groups.setdefault((vid, pid, digest), []).append(row)
    return groups


def is_bluetooth_hid(row: dict) -> bool:
    if row.get("bus_type") == 2:
        return True
    path = row.get("path", "")
    path_low = path.decode("utf-8", "ignore").lower() if isinstance(path, (bytes, bytearray)) else str(path).lower()
    return any(token in path_low for token in ("{00001812-", "bthle", "bthenum"))
