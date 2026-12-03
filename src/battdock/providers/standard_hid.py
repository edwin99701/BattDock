"""通用标准 USB HID Battery Strength (Usage Page 0x06, Usage 0x20) 只读电量适配器。

协议说明（独立只读 Python 实现，参考 MIT 许可项目 qu1ncky/BatteryTray）：
- 面向任意声明了标准 USB HID 电池字段（Generic Device Controls Page `0x06`, Usage `0x20` Battery Strength）
  的 2.4G 无线接收器（键盘、耳机、鼠标等），Windows 系统界面本身不展示该字段。
- 仅使用零读写权限句柄（`CreateFileW(..., 0, FILE_SHARE_READ | FILE_SHARE_WRITE, ...)`）执行纯只读
  `HidD_GetFeature` + `HidP_GetUsageValue`，绝不写入设备、不占用键鼠输入通道、不触发副作用。
- 按物理设备排除已由专用品牌适配器认领的接口。蓝牙设备交由蓝牙适配器处理。
"""

from __future__ import annotations

import ctypes
from dataclasses import replace
import struct
import sys
import time
from ctypes import wintypes
from typing import Callable, Optional

from .base import (
    BatteryProvider,
    DeviceBattery,
    KIND_GAMEPAD,
    KIND_HEADSET,
    KIND_KEYBOARD,
    KIND_MOUSE,
    KIND_OTHER,
    STATUS_PROTOCOL,
    STATUS_UNSUPPORTED,
    get_hid_report_lengths,
    make_cached_device,
    round_half_up,
)
from .hid_topology import hid_physical_groups, is_bluetooth_hid, is_virtual_hid_device
from .xinput_provider import XInputGamepadProvider, is_xinput_hid_row

GENERIC_DEVICE_PAGE = 0x0006
BATTERY_STRENGTH_USAGE = 0x0020
HIDP_FEATURE = 2
HIDP_STATUS_SUCCESS = 0x00110000

# 保留常量供旧调用方兼容。管理层按物理设备认领。
DEDICATED_VENDOR_IDS: set[int] = set()

_BRAND_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("logitech", "Logitech"),
    ("razer", "Razer"),
    ("steelseries", "SteelSeries"),
    ("corsair", "Corsair"),
    ("hyperx", "HyperX"),
    ("asus", "ASUS"),
    ("rog ", "ASUS"),
    ("sony", "Sony"),
    ("ikf", "iKF"),
    ("edifier", "Edifier"),
    ("hecate", "Edifier"),
    ("keychron", "Keychron"),
    ("nuphy", "NuPhy"),
    ("royal kludge", "Royal Kludge"),
    ("rk ", "Royal Kludge"),
    ("rk-", "Royal Kludge"),
    ("dareu", "DAREU"),
    ("akko", "Akko"),
    ("melgeek", "MelGeek"),
    ("lofree", "Lofree"),
    ("wobkey", "WOBKEY"),
    ("cidoo", "CIDOO"),
    ("leobog", "LEOBOG"),
    ("aula", "AULA"),
    ("ajazz", "AJAZZ"),
    ("mchose", "MCHOSE"),
    ("attack shark", "Attack Shark"),
    ("epomaker", "EPOMAKER"),
    ("moondrop", "MOONDROP"),
    ("rapoo", "Rapoo"),
    ("cherry", "CHERRY"),
    ("vgn", "VGN"),
    ("vxe", "VXE"),
    ("atk", "ATK"),
    ("jbl", "JBL"),
    ("bose", "Bose"),
    ("sennheiser", "Sennheiser"),
    ("jabra", "Jabra"),
    ("poly", "Poly"),
    ("alienware", "Alienware"),
    ("lenovo", "Lenovo"),
    ("xiaomi", "Xiaomi"),
    ("huawei", "HUAWEI"),
    ("dell", "Dell"),
    ("hp ", "HP"),
    ("xbox", "Xbox"),
    ("microsoft", "Microsoft"),
    ("nintendo", "Nintendo"),
    ("dualsense", "Sony"),
    ("dualshock", "Sony"),
    ("8bitdo", "8BitDo"),
    ("flydigi", "Flydigi"),
    ("gamesir", "GameSir"),
    ("betop", "BETOP"),
    ("wooting", "Wooting"),
    ("hhkb", "HHKB"),
    ("leopold", "Leopold"),
    ("filco", "FILCO"),
    ("ducky", "Ducky"),
    ("varmilo", "Varmilo"),
)

_GAMEPAD_NAME_TOKENS = (
    "gamepad", "controller", "joystick", "dualsense", "dualshock",
    "xbox", "pro controller", "8bitdo", "flydigi", "gamesir", "betop", "手柄",
)
_KEYBOARD_NAME_TOKENS = (
    "keyboard", "keypad", "keyb", "keychron", "nuphy", "royal kludge", "akko",
    "lofree", "melgeek", "wobkey", "cidoo", "leobog", "wooting", "hhkb",
    "leopold", "filco", "ducky", "varmilo", "monsgeek", "rainy", "weikav",
    "ikbc", "fl-esports", "luminkey", "aula f", "ajazz ak", "bt5.0 kb",
    "bt3.0 kb", "机械键盘", "键盘",
)
_MOUSE_NAME_TOKENS = ("mouse", "鼠标")


def scale_hid_battery_value(raw: int, logical_min: int, logical_max: int) -> Optional[int]:
    """按 HID 报告描述符中的 LogicalMin..LogicalMax 映射为 1..100%（标准四舍五入，下界/越界无效，>lo 保底 1%）。"""
    lo, hi = (0, 100) if logical_max <= logical_min else (int(logical_min), int(logical_max))
    val = int(raw)
    if val <= lo or val > hi:
        return None
    pct = round_half_up((val - lo) * 100.0 / float(hi - lo))
    return max(1, min(100, pct))


def infer_standard_hid_brand_and_kind(
    product_name: str,
    usage_page: int = 0,
    usage: int = 0,
) -> tuple[str, str]:
    """根据产品名称与顶层 HID Usage 推断规范品牌名与设备类型。"""
    low = (product_name or "").strip().lower()
    brand = "Wireless"
    for kw, b in _BRAND_KEYWORDS:
        if kw in low:
            brand = b
            break

    kind = KIND_OTHER
    if any(k in low for k in _GAMEPAD_NAME_TOKENS):
        kind = KIND_GAMEPAD
    elif any(k in low for k in ("ikf", "headset", "headphone", "audio", "earbud", "buds", "hecate", "moondrop", "耳机", "耳麦")):
        kind = KIND_HEADSET
    elif any(k in low for k in _KEYBOARD_NAME_TOKENS):
        kind = KIND_KEYBOARD
    elif any(k in low for k in _MOUSE_NAME_TOKENS):
        kind = KIND_MOUSE
    elif usage_page == 0x0001:
        if usage == 0x0002:
            kind = KIND_MOUSE
        elif usage in (0x0006, 0x0007):
            kind = KIND_KEYBOARD
        elif usage in (0x0004, 0x0005, 0x0008):
            kind = KIND_GAMEPAD
    elif usage_page == 0x0005:
        kind = KIND_GAMEPAD
    elif usage_page == 0x000C:
        kind = KIND_HEADSET
    return brand, kind


_HEADSET_NAME_TOKENS = (
    "headset", "headphone", "earbud", "buds", "audio", "wireless audio",
    "ikf", "hecate", "moondrop", "arctis", "cloud", "void", "virtuoso",
    "hs70", "hs80", "quantum", "blackshark", "kraken", "barracuda", "inzone",
    "pulse 3d", "耳机", "耳麦",
)


def input_collection_kind(row: dict) -> Optional[str]:
    """接受鼠标、键盘、小键盘、游戏控制器与无线耳麦顶层集合，过滤供应商私有和系统噪声集合。"""
    up = row.get("usage_page")
    u = row.get("usage")
    if up == 0x0001:
        return {
            0x0002: KIND_MOUSE,
            0x0004: KIND_GAMEPAD,
            0x0005: KIND_GAMEPAD,
            0x0006: KIND_KEYBOARD,
            0x0007: KIND_KEYBOARD,
            0x0008: KIND_GAMEPAD,
        }.get(u)
    if up == 0x0005 and u:
        return KIND_GAMEPAD
    if up == 0x000B and u:
        return KIND_HEADSET
    if up == 0x000C and u == 0x0001:
        prod = str(row.get("product_string") or "").strip().lower()
        if any(tok in prod for tok in _HEADSET_NAME_TOKENS):
            return KIND_HEADSET
    return None


def probe_standard_hid_group_battery(rows: list[dict]) -> tuple[bool, Optional[int], Optional[bytes]]:
    """纯只读探测指定物理设备 HID 集合列表是否支持标准 0x06:0x20 电池字段及其实时电量。"""
    supported = False

    def mark_supported() -> None:
        nonlocal supported
        supported = True

    paths = sorted({
        r["path"] if isinstance(r["path"], bytes) else str(r["path"]).encode("utf-8")
        for r in rows if r.get("path")
    })
    for path in paths:
        _, _, feat_len = get_hid_report_lengths(path)
        if feat_len:
            pct = read_standard_hid_battery_strength(path, feat_len, on_supported=mark_supported)
            if pct is not None:
                return True, pct, path
    return supported, None, (paths[0] if paths else None)


def _select_group_product_name(rows: list[dict], vid: int, pid: int) -> str:
    """跨同物理设备全部 HID 集合选择最完整的产品名，避免主集合空串丢失型号。"""
    for row in rows:
        prod = str(row.get("product_string") or "").strip()
        if prod:
            return prod
    for row in rows:
        mfg = str(row.get("manufacturer_string") or "").strip()
        if mfg:
            return f"{mfg} HID {vid:04X}:{pid:04X}"
    return f"HID {vid:04X}:{pid:04X}"


def _resolve_group_kind(prod: str, recognized: list[dict], fallback_kind: str) -> str:
    """结合产品名语义与同物理设备所有输入集合 Usage 综合判定设备类型（防止带虚拟鼠标集合的键盘被误标为鼠标）。"""
    low = (prod or "").strip().lower()
    if any(k in low for k in _GAMEPAD_NAME_TOKENS):
        return KIND_GAMEPAD
    if any(k in low for k in _KEYBOARD_NAME_TOKENS):
        return KIND_KEYBOARD
    if any(k in low for k in _MOUSE_NAME_TOKENS):
        return KIND_MOUSE

    kinds = {input_collection_kind(r) for r in recognized if input_collection_kind(r)}
    if KIND_GAMEPAD in kinds:
        return KIND_GAMEPAD
    if KIND_KEYBOARD in kinds and KIND_MOUSE not in kinds:
        return KIND_KEYBOARD
    if KIND_MOUSE in kinds and KIND_KEYBOARD not in kinds:
        return KIND_MOUSE
    if KIND_KEYBOARD in kinds:
        return KIND_KEYBOARD
    return fallback_kind


def read_standard_hid_battery_strength(
    path: bytes, feature_len: int, *, on_supported: Optional[Callable[[], None]] = None,
) -> Optional[int]:
    """Windows 纯只读查询标准 HID Feature Report Battery Strength (0x06:0x20)。"""
    if sys.platform != "win32" or not path or feature_len <= 0:
        return None
    try:
        p_str = path.decode("utf-8", "ignore") if isinstance(path, (bytes, bytearray)) else str(path)
        k32 = ctypes.windll.kernel32
        hid_dll = ctypes.windll.hid

        k32.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
        ]
        k32.CreateFileW.restype = ctypes.c_void_p
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        k32.CloseHandle.restype = wintypes.BOOL

        hid_dll.HidD_GetPreparsedData.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        hid_dll.HidD_GetPreparsedData.restype = wintypes.BOOLEAN
        hid_dll.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
        hid_dll.HidD_FreePreparsedData.restype = wintypes.BOOLEAN
        hid_dll.HidD_GetFeature.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG]
        hid_dll.HidD_GetFeature.restype = wintypes.BOOLEAN
        hid_dll.HidP_GetSpecificValueCaps.argtypes = [
            ctypes.c_int,
            wintypes.USHORT,
            wintypes.USHORT,
            wintypes.USHORT,
            ctypes.c_void_p,
            ctypes.POINTER(wintypes.USHORT),
            ctypes.c_void_p,
        ]
        hid_dll.HidP_GetSpecificValueCaps.restype = ctypes.c_long
        hid_dll.HidP_GetUsageValue.argtypes = [
            ctypes.c_int,
            wintypes.USHORT,
            wintypes.USHORT,
            wintypes.USHORT,
            ctypes.POINTER(wintypes.ULONG),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.ULONG,
        ]
        hid_dll.HidP_GetUsageValue.restype = ctypes.c_long

        invalid = ctypes.c_void_p(-1).value
        handle = k32.CreateFileW(p_str, 0, 3, None, 3, 0, None)
        if not handle or handle == invalid:
            return None
        try:
            pre = ctypes.c_void_p(0)
            if not hid_dll.HidD_GetPreparsedData(handle, ctypes.byref(pre)) or not pre.value:
                return None
            try:
                max_caps = 16
                # HIDP_VALUE_CAPS 固定 72 字节
                caps_buf = (ctypes.c_ubyte * (72 * max_caps))()
                count = wintypes.USHORT(max_caps)
                st = hid_dll.HidP_GetSpecificValueCaps(
                    HIDP_FEATURE,
                    GENERIC_DEVICE_PAGE,
                    0,
                    BATTERY_STRENGTH_USAGE,
                    caps_buf,
                    ctypes.byref(count),
                    pre,
                )
                if st != HIDP_STATUS_SUCCESS or count.value == 0:
                    return None
                if on_supported is not None:
                    on_supported()

                raw_cap = bytes(caps_buf[:72])
                report_id = raw_cap[2]
                link_collection = struct.unpack_from("<H", raw_cap, 6)[0]
                logical_min = struct.unpack_from("<i", raw_cap, 40)[0]
                logical_max = struct.unpack_from("<i", raw_cap, 44)[0]

                rep_buf = (ctypes.c_ubyte * feature_len)()
                rep_buf[0] = report_id
                if not hid_dll.HidD_GetFeature(handle, rep_buf, feature_len):
                    return None

                val = wintypes.ULONG(0)
                st2 = hid_dll.HidP_GetUsageValue(
                    HIDP_FEATURE,
                    GENERIC_DEVICE_PAGE,
                    link_collection,
                    BATTERY_STRENGTH_USAGE,
                    ctypes.byref(val),
                    pre,
                    rep_buf,
                    feature_len,
                )
                if st2 != HIDP_STATUS_SUCCESS:
                    return None
                return scale_hid_battery_value(int(val.value), logical_min, logical_max)
            finally:
                hid_dll.HidD_FreePreparsedData(pre)
        finally:
            k32.CloseHandle(handle)
    except Exception:
        return None


class StandardHidBatteryProvider(BatteryProvider):
    """通用标准 USB HID 电池字段 (0x06:0x20) 兜底只读适配器（120 秒节流）。"""

    name = "standard_hid"
    brand = "Standard HID"
    THROTTLE_SEC = 120.0
    FAILED_RETRY_SEC = 15.0

    def __init__(self) -> None:
        self._last_poll_mono: float = 0.0
        self._cached: list[DeviceBattery] = []
        self._cached_by_group: dict[tuple[int, int, str], DeviceBattery] = {}
        self._probe_paths: dict[tuple[int, int, str], frozenset[bytes]] = {}
        self._last_probe_mono: dict[tuple[int, int, str], float] = {}
        self._legacy_group: dict[tuple[int, int], str] = {}
        self._xinput = XInputGamepadProvider()

    def on_device_change(self) -> None:
        self._last_poll_mono = 0.0

    def on_power_resume(self) -> None:
        self.on_device_change()

    @staticmethod
    def _matches_bluetooth_device(prod: str, kind: str, bluetooth_devices: list[DeviceBattery]) -> bool:
        if not bluetooth_devices:
            return False
        low = (prod or "").strip().lower()
        for bdev in bluetooth_devices:
            if not bdev.connected:
                continue
            bname = (bdev.name or "").strip().lower()
            braw = (bdev.raw_name or "").strip().lower()
            if low and ((low in bname or bname in low) or (braw and (low in braw or braw in low))):
                return True
        return False

    def poll(
        self,
        hid_snapshot: list[dict],
        force: bool = False,
        exclude_vps: Optional[set[tuple[int, int]]] = None,
        exclude_groups: Optional[set[tuple[int, int, str]]] = None,
        bluetooth_devices: Optional[list[DeviceBattery]] = None,
        include_unsupported: bool = False,
    ) -> list[DeviceBattery]:
        excluded = exclude_vps or set()
        claimed = set(exclude_groups or ())
        bt_devices = list(bluetooth_devices or ())
        now_mono = time.monotonic()
        now_ts = time.time()
        due = force or self._last_poll_mono == 0 or now_mono - self._last_poll_mono >= self.THROTTLE_SEC
        filtered_snapshot = [row for row in hid_snapshot if not is_virtual_hid_device(row)]
        groups = hid_physical_groups(filtered_snapshot)
        self._cached_by_group = {key: dev for key, dev in self._cached_by_group.items() if key in groups}
        self._probe_paths = {key: paths for key, paths in self._probe_paths.items() if key in groups}
        self._last_probe_mono = {key: ts for key, ts in self._last_probe_mono.items() if key in groups}
        # 兼容外部直接注入 _cached 的旧节流路径：在节流窗口内仅返回仍在场的已缓存设备
        if not due and not include_unsupported and self._cached and not self._cached_by_group:
            present_vps = {
                (int(r.get("vendor_id") or 0), int(r.get("product_id") or 0))
                for r in filtered_snapshot
            }
            return [
                d if d.stale else make_cached_device(
                    d,
                    connected=True,
                    online=True,
                    asleep=False,
                    stale=False,
                    failure_reason="throttled",
                )
                for d in self._cached
                if (int(d.vid or 0), int(d.pid or 0)) in present_vps
                and (int(d.vid or 0), int(d.pid or 0)) not in excluded
            ]

        out: list[DeviceBattery] = []

        # 先执行纯只读 XInput 手柄检测（主列表仅自动展示无线手柄，手动识别候选可含全部）
        xinput_devices = self._xinput.poll(
            filtered_snapshot,
            existing_devices=bt_devices,
            include_wired=include_unsupported,
        )
        # XInput 的 IG 集合和专用电量集合可能属于同一个物理接收器。
        claimed_paths = {row["path"] for key in claimed for row in groups.get(key, ())}
        xinput_devices = [device for device in xinput_devices if device.hid_path not in claimed_paths]
        if xinput_devices:
            out.extend(xinput_devices)
            xinput_paths = {d.hid_path for d in xinput_devices if d.hid_path}
            for gkey, grows in groups.items():
                if any(r.get("path") in xinput_paths or is_xinput_hid_row(r) for r in grows):
                    claimed.add(gkey)

        for key, raw_rows in sorted(groups.items()):
            vid, pid, identity = key
            if (vid, pid) in excluded or key in claimed:
                continue
            non_bt_rows = [row for row in raw_rows if not is_bluetooth_hid(row)]
            bt_rows = [row for row in raw_rows if is_bluetooth_hid(row)]
            is_bt_fallback = False
            if non_bt_rows:
                rows = non_bt_rows
            elif bt_rows:
                # 仅在手动识别模式或存在标准 HID 电池字段探测需求时检查蓝牙 HID，避免与蓝牙适配器重复
                bt_recognized = [row for row in bt_rows if input_collection_kind(row)]
                if not bt_recognized:
                    continue
                bt_prod = _select_group_product_name(bt_rows, vid, pid)
                bt_kind = _resolve_group_kind(bt_prod, bt_recognized, KIND_OTHER)
                if bt_devices and self._matches_bluetooth_device(bt_prod, bt_kind, bt_devices):
                    continue
                if not include_unsupported and bluetooth_devices is None:
                    continue
                rows = bt_rows
                is_bt_fallback = True
            else:
                continue

            paths = frozenset(row["path"] if isinstance(row["path"], bytes)
                              else str(row["path"]).encode("utf-8") for row in rows)
            previous = self._cached_by_group.get(key)
            prev_failed_retry_due = (
                previous is not None
                and previous.stale
                and previous.support_status == STATUS_PROTOCOL
                and (now_mono - self._last_probe_mono.get(key, 0.0)) >= self.FAILED_RETRY_SEC
            )
            if not due and not prev_failed_retry_due and not include_unsupported and self._probe_paths.get(key) == paths:
                if previous is not None:
                    if previous.support_status == STATUS_PROTOCOL:
                        cached = (
                            previous
                            if previous.stale
                            else (
                                make_cached_device(
                                    previous,
                                    online=True,
                                    asleep=False,
                                    stale=False,
                                    failure_reason="throttled",
                                )
                                if previous.percent is not None
                                else previous
                            )
                        )
                        out.append(cached)
                continue

            recognized = sorted(
                (row for row in rows if input_collection_kind(row)),
                key=lambda row: (input_collection_kind(row) != KIND_GAMEPAD,
                                 input_collection_kind(row) != KIND_KEYBOARD,
                                 input_collection_kind(row) != KIND_MOUSE, str(row["path"])),
            )
            supported = previous is not None and previous.support_status == STATUS_PROTOCOL

            def mark_supported() -> None:
                nonlocal supported
                supported = True

            pct = None
            matched_path = recognized[0]["path"] if recognized else rows[0]["path"]
            for path in sorted(paths):
                _, _, feat_len = get_hid_report_lengths(path)
                if feat_len:
                    pct = read_standard_hid_battery_strength(path, feat_len, on_supported=mark_supported)
                    if pct is not None:
                        supported = True
                        matched_path = path
                        break
            self._probe_paths[key] = paths
            self._last_probe_mono[key] = now_mono
            if not supported and not (include_unsupported and recognized):
                continue

            row = recognized[0] if recognized else rows[0]
            prod = _select_group_product_name(rows, vid, pid)
            brand, inferred_kind = infer_standard_hid_brand_and_kind(prod, row.get("usage_page", 0), row.get("usage", 0))
            final_kind = _resolve_group_kind(prod, recognized, inferred_kind) if recognized else inferred_kind
            base_id = f"stdhid:{vid:04x}:{pid:04x}"
            legacy = self._legacy_group.setdefault((vid, pid), identity)
            device_id = base_id if identity == legacy else f"{base_id}:{identity}"
            wireless = any(token in prod.lower() for token in ("2.4g", "wireless", "receiver", "无线", "接收器"))
            conn_mode = "蓝牙" if is_bt_fallback else ("2.4G" if wireless or (supported and not recognized) else "有线")
            failed = supported and pct is None
            if failed and previous is not None and previous.kind == KIND_MOUSE and previous.percent is not None:
                # 兼容 v2.7.8：支持电量的鼠标仍在场但暂时未回报时，保留过期缓存供托盘 10 分钟内延迟变灰，主界面仍显示 —
                dev = make_cached_device(
                    previous,
                    connected=True,
                    online=False,
                    asleep=False,
                    status_detail="读取失败",
                    stale=True,
                    failure_reason="read_failed",
                    now_ts=now_ts,
                )
            else:
                dev = DeviceBattery(
                    device_id=device_id, name=prod, brand=brand, kind=final_kind,
                    connection_mode=conn_mode,
                    vid=vid, pid=pid, online=not failed, percent=pct,
                    support_status=STATUS_PROTOCOL if supported else STATUS_UNSUPPORTED,
                    status_detail="读取失败" if failed else ("暂不支持读取电量" if not supported else ""),
                    provider_name=self.name, stale=failed, hid_path=matched_path,
                )
                if failed:
                    dev = replace(dev, last_success_ts=previous.last_success_ts if previous else None,
                                  diagnostic={"failure_reason": "read_failed"})
                elif pct is not None:
                    dev.last_success_ts = dev.timestamp
            if supported:
                self._cached_by_group[key] = dev
            out.append(dev)
        if due:
            self._last_poll_mono = now_mono
        return out
