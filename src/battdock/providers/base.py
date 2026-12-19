"""统一外设电量数据模型、协议适配器基类与安全 HID 辅助函数。"""

from __future__ import annotations

import ctypes
import hashlib
import math
import re
import struct
import sys
import time
from abc import ABC, abstractmethod
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

import hid

# 设备类型常量
KIND_MOUSE = "mouse"
KIND_HEADSET = "headset"
KIND_EARBUDS = "earbuds"
KIND_KEYBOARD = "keyboard"
KIND_GAMEPAD = "gamepad"
KIND_SPEAKER = "speaker"
KIND_OTHER = "other"

# 兼容性验证状态（严格区分三类，绝不虚报真实硬件验证）
STATUS_VERIFIED = "verified_hardware"   # 已在真实硬件上验证
STATUS_PROTOCOL = "protocol_ready"      # 协议已实现，待实机验证
STATUS_UNSUPPORTED = "unsupported"      # 暂不支持读取真实电量

# 设备识别与电量读取解耦状态机
DEVICE_STATE_RECOGNIZED = "recognized"
DEVICE_STATE_BATTERY_SUPPORTED = "battery_supported"
DEVICE_STATE_BATTERY_UNSUPPORTED = "battery_unsupported"
DEVICE_STATE_BATTERY_READ_FAILED = "battery_read_failed"
DEVICE_STATE_DISCONNECTED = "disconnected"


@dataclass
class SubBattery:
    """分体式设备独立电量（如 AirPods / Sony INZONE Buds 的左耳、右耳、充电盒）。"""

    left_percent: Optional[int] = None
    left_charging: bool = False
    right_percent: Optional[int] = None
    right_charging: bool = False
    case_percent: Optional[int] = None
    case_charging: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class DeviceBattery:
    """跨品牌、跨协议的统一设备电量快照（区分实时读取、缓存、休眠与过期状态）。"""

    device_id: str
    name: str
    brand: str
    kind: str = KIND_MOUSE
    connection_mode: str = "2.4G"
    vid: Optional[int] = None
    pid: Optional[int] = None
    connected: bool = True
    online: bool = False
    asleep: bool = False
    percent: Optional[int] = None  # None 表示未知/未响应，绝不用 0 冒充离线
    charging: bool = False
    full: bool = False
    voltage_mv: Optional[int] = None
    sub_batteries: Optional[SubBattery] = None
    support_status: str = STATUS_PROTOCOL
    status_detail: str = ""
    provider_name: str = ""
    raw_name: str = ""  # 底层硬件/协议原始上报名称（保留用于诊断与追溯）
    timestamp: float = field(default_factory=time.time)
    last_success_ts: Optional[float] = None  # 最近一次真实硬件成功采样的 Unix 时间戳
    from_cache: bool = False                 # 本次结果是否来自适配器/节流/系统缓存
    stale: bool = False                      # 数据是否已过期/读取失败后不可再作为实时电量使用
    diagnostic: Optional[dict[str, Any]] = None  # 脱敏原始读取、充电切换与跳变复核诊断数据
    alt_device_ids: tuple[str, ...] = ()     # 双模合卡时关联的备用通道 device_id（用于无缝继承配置与图标）
    hid_path: bytes | str | None = field(default=None, repr=False, compare=False)

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("hid_path")
        d["alt_device_ids"] = list(self.alt_device_ids)
        d["device_state"] = self.device_state
        return d

    @property
    def device_state(self) -> str:
        """统一设备状态机：将设备存在性与电量读取状态严格解耦。"""
        if not self.connected:
            return DEVICE_STATE_DISCONNECTED
        if self.support_status == STATUS_UNSUPPORTED and self.percent is None and self.sub_batteries is None:
            return DEVICE_STATE_BATTERY_UNSUPPORTED
        if self.asleep or self.stale or not self.online:
            return DEVICE_STATE_BATTERY_READ_FAILED
        if self.percent is not None or self.sub_batteries is not None:
            return DEVICE_STATE_BATTERY_SUPPORTED
        return DEVICE_STATE_RECOGNIZED

    @property
    def battery_status_text(self) -> str:
        if not self.connected or self.asleep or self.percent is not None:
            return ""
        if self.support_status == STATUS_UNSUPPORTED:
            return "电量不可读"
        if self.stale and self.status_detail == "读取失败":
            return "电量读取失败"
        return ""


def has_retained_sleep_battery(device: Any) -> bool:
    """判断设备是否仍物理连接、处于硬件休眠态且持有休眠前最后一次有效电量。"""
    return bool(
        device is not None
        and getattr(device, "connected", False)
        and getattr(device, "asleep", False)
        and getattr(device, "percent", None) is not None
    )


WIRED_CONNECTION_TOKENS = ("usb", "wired", "有线", "cable")


def is_wired_connection_mode(connection_mode: Any) -> bool:
    """判断连接方式字符串是否代表 USB/有线直连通道。"""
    mode = str(connection_mode or "").strip().lower()
    return any(tok in mode for tok in WIRED_CONNECTION_TOKENS)


def is_authoritative_battery_sample(device: Any) -> bool:
    """判断快照是否为真实硬件返回的明确有效报文（严格排除超时、空包、休眠与缓存回退）。"""
    if device is None:
        return False
    return bool(
        getattr(device, "connected", False)
        and getattr(device, "online", False)
        and (not getattr(device, "stale", False))
        and (not getattr(device, "from_cache", False))
        and (not getattr(device, "asleep", False))
        and (getattr(device, "percent", None) is not None or getattr(device, "sub_batteries", None) is not None)
    )


def is_wired_interface_mounted(device: Any) -> bool:
    """判断该设备当前是否仍有已挂载的有线接口（含双模合卡后挂载的有线子通道）。"""
    if device is None or not getattr(device, "connected", False):
        return False
    if is_wired_connection_mode(getattr(device, "connection_mode", "")):
        return True
    diag = getattr(device, "diagnostic", None)
    return isinstance(diag, dict) and bool(diag.get("wired_mounted", False))


def is_charging_held(device: Any) -> bool:
    """判断设备是否处于由权威状态机维持的充电保持态（例如充电中静置超时/空包）。"""
    if device is None or not getattr(device, "connected", False):
        return False
    diag = getattr(device, "diagnostic", None)
    return isinstance(diag, dict) and bool(diag.get("charging_held", False))


def has_effective_full(device: Any) -> bool:
    """统一全端已充满展示判定：实时充满，或由权威状态机在静置超时期间维持的已充满态。"""
    if device is None or not getattr(device, "connected", False):
        return False
    is_live = bool(
        getattr(device, "online", False)
        and (not getattr(device, "stale", False))
        and (not getattr(device, "asleep", False))
    )
    if not is_live and not is_charging_held(device):
        return False
    pct = getattr(device, "percent", None)
    return bool(
        getattr(device, "full", False)
        or (getattr(device, "charging", False) and pct is not None and int(pct) >= 100)
    )


def has_effective_charging(device: Any) -> bool:
    """统一全端充电中展示判定：实时充电，或由权威状态机在静置超时期间维持的充电态。"""
    if device is None or not getattr(device, "connected", False):
        return False
    if has_effective_full(device):
        return False
    is_live = bool(
        getattr(device, "online", False)
        and (not getattr(device, "stale", False))
        and (not getattr(device, "asleep", False))
    )
    if not is_live and not is_charging_held(device):
        return False
    return bool(getattr(device, "charging", False))


def has_retained_battery(device: Any) -> bool:
    """统一全端保底展示语义：物理在线设备只要此前已读到有效电量，休眠或偶发超时/失败一律保留展示与配色。"""
    return bool(
        device is not None
        and getattr(device, "connected", False)
        and getattr(device, "percent", None) is not None
        and (
            getattr(device, "asleep", False)
            or getattr(device, "from_cache", False)
            or getattr(device, "stale", False)
            or (not getattr(device, "online", True))
        )
    )


def make_cached_device(
    prev: DeviceBattery,
    *,
    connected: bool = True,
    online: bool = False,
    asleep: bool = True,
    connection_mode: Optional[str] = None,
    status_detail: Optional[str] = None,
    stale: bool = True,
    failure_reason: str = "read_failed",
    preserve_charging: bool = True,
    now_ts: Optional[float] = None,
) -> DeviceBattery:
    """基于上一次有效读数构造缓存/回退快照，严格保留真实采样时间且绝不伪造 timestamp。"""
    sample_now = time.time() if now_ts is None else float(now_ts)
    last_ok = prev.last_success_ts if prev.last_success_ts is not None else prev.timestamp
    chg = bool(prev.charging) if preserve_charging else False
    full = bool(prev.full) if preserve_charging else False
    prev_diag = dict(prev.diagnostic) if isinstance(prev.diagnostic, dict) else {}
    diag: dict[str, Any] = {
        **prev_diag,
        "charging_state": chg,
        "previous_charging_state": bool(prev.charging),
        "raw_percent": prev.percent,
        "previous_raw_percent": prev.percent,
        "voltage_mv": prev.voltage_mv,
        "previous_voltage_mv": prev.voltage_mv,
        "last_success_ts": last_ok,
        "current_sample_ts": sample_now,
        "percentage_delta": 0 if prev.percent is not None else None,
        "charging_transition": "none",
        "from_cache": True,
        "anomaly_detected": False,
        "failure_reason": failure_reason,
    }
    return DeviceBattery(
        device_id=prev.device_id,
        name=prev.name,
        brand=prev.brand,
        kind=prev.kind,
        connection_mode=connection_mode if connection_mode is not None else prev.connection_mode,
        vid=prev.vid,
        pid=prev.pid,
        connected=connected,
        online=online,
        asleep=asleep,
        percent=prev.percent,
        charging=chg,
        full=full,
        voltage_mv=prev.voltage_mv,
        sub_batteries=prev.sub_batteries,
        support_status=prev.support_status,
        status_detail=status_detail if status_detail is not None else prev.status_detail,
        provider_name=prev.provider_name,
        raw_name=prev.raw_name,
        timestamp=last_ok,
        last_success_ts=last_ok,
        from_cache=True,
        stale=stale,
        diagnostic=diag,
        hid_path=prev.hid_path,
    )


_BT_MAC_ID_RE = re.compile(r"\b(bt|airpods):([0-9a-fA-F]{12})\b")
_SENSITIVE_DIAG_KEYS = {"path", "hid_path", "serial", "serial_number", "mac", "bluetooth_address", "instance_id"}


def anonymize_bt_mac(mac_hex: str) -> str:
    """将 12 位蓝牙 MAC 单向匿名化为 8 位短哈希，确保诊断导出不泄露硬件地址。"""
    digest = hashlib.sha256(f"battdock-mac:{mac_hex.lower()}".encode("utf-8")).hexdigest()[:8]
    return f"anon_{digest}"


def redact_sensitive_text(text: str) -> str:
    """脱敏字符串中可能出现的蓝牙 MAC 标识（如 bt:<12hex> / airpods:<12hex>）。"""
    if not text:
        return text
    return _BT_MAC_ID_RE.sub(lambda m: f"{m.group(1)}:{anonymize_bt_mac(m.group(2))}", text)


def redact_diagnostics_data(obj: Any) -> Any:
    """递归脱敏诊断数据结构：移除原始 HID 路径/序列号并匿名化蓝牙 MAC。"""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in _SENSITIVE_DIAG_KEYS:
                continue
            cleaned[k] = redact_diagnostics_data(v)
        return cleaned
    if isinstance(obj, list):
        return [redact_diagnostics_data(item) for item in obj]
    if isinstance(obj, tuple):
        return [redact_diagnostics_data(item) for item in obj]
    if isinstance(obj, str):
        return redact_sensitive_text(obj)
    return obj


class BatteryProvider(ABC):
    """所有品牌/协议适配器的统一抽象基类。"""

    name: str = "base"
    brand: str = "Generic"

    @abstractmethod
    def poll(self, hid_snapshot: list[dict]) -> list[DeviceBattery]:
        """根据共享 HID 快照返回当前检测到的设备电量列表（禁止向未知设备盲发写入）。"""

    def stop(self) -> None:
        """可选释放后台监听器或常驻只读句柄（如 BLE Watcher / Sony PULSE 3D）。"""

    def on_device_change(self) -> None:
        """硬件热插拔拓扑变更时触发，供常驻句柄类适配器安全释放旧句柄。"""

    def on_power_resume(self) -> None:
        """系统进入休眠/挂起或从休眠唤醒时触发，供常驻句柄类适配器彻底释放句柄。"""

    def reset_sleep_backoff(self) -> None:
        """收到热插拔或电源变更事件时立即清零休眠/节流冷却，确保插线充电免动鼠标即时采样。"""


# ================= Windows 安全 HID 能力查询（只读，不向设备发送任何报文） =================

class _HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", ctypes.c_ushort),
        ("UsagePage", ctypes.c_ushort),
        ("InputReportByteLength", ctypes.c_ushort),
        ("OutputReportByteLength", ctypes.c_ushort),
        ("FeatureReportByteLength", ctypes.c_ushort),
        ("Reserved", ctypes.c_ushort * 17),
        ("NumberLinkCollectionNodes", ctypes.c_ushort),
        ("NumberInputButtonCaps", ctypes.c_ushort),
        ("NumberInputValueCaps", ctypes.c_ushort),
        ("NumberInputDataIndices", ctypes.c_ushort),
        ("NumberOutputButtonCaps", ctypes.c_ushort),
        ("NumberOutputValueCaps", ctypes.c_ushort),
        ("NumberOutputDataIndices", ctypes.c_ushort),
        ("NumberFeatureButtonCaps", ctypes.c_ushort),
        ("NumberFeatureValueCaps", ctypes.c_ushort),
        ("NumberFeatureDataIndices", ctypes.c_ushort),
    ]


_CAPS_CACHE: dict[bytes, tuple[int, int, int]] = {}
_CONSTANT_OUTPUT_PATHS: set[bytes] = set()
_OUT_RID_CACHE: dict[bytes, Optional[int]] = {}
_HIDP_OUTPUT = 1
_HIDP_STATUS_SUCCESS = 0x00110000


def clear_hid_caps_cache() -> None:
    """硬件热插拔或系统唤醒后清空 HID 报表长度与 Report ID 只读缓存。"""
    _CAPS_CACHE.clear()
    _CONSTANT_OUTPUT_PATHS.clear()
    _OUT_RID_CACHE.clear()


def _configure_win32_hid_api(k32, hidd) -> None:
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
    hidd.HidD_GetPreparsedData.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    hidd.HidD_GetPreparsedData.restype = wintypes.BOOLEAN
    hidd.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
    hidd.HidD_FreePreparsedData.restype = wintypes.BOOLEAN
    hidd.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    hidd.HidP_GetCaps.restype = ctypes.c_long


def get_hid_report_lengths(path: bytes) -> tuple[int, int, int]:
    """只读查询某 HID 集合的 (input_len, output_len, feature_len)，失败返回 (0, 0, 0)。"""
    if path in _CAPS_CACHE:
        return _CAPS_CACHE[path]
    if sys.platform != "win32" or not path:
        return (0, 0, 0)
    try:
        p = path.decode("utf-8", "ignore") if isinstance(path, (bytes, bytearray)) else str(path)
        k32 = ctypes.windll.kernel32
        hidd = ctypes.windll.hid
        _configure_win32_hid_api(k32, hidd)
        handle = k32.CreateFileW(p, 0, 3, None, 3, 0, None)  # 无读写访问权限，仅读描述符
        if not handle or handle == ctypes.c_void_p(-1).value:
            return (0, 0, 0)
        try:
            pp = ctypes.c_void_p()
            if not hidd.HidD_GetPreparsedData(ctypes.c_void_p(handle), ctypes.byref(pp)) or not pp.value:
                return (0, 0, 0)
            try:
                caps = _HIDP_CAPS()
                if hidd.HidP_GetCaps(pp, ctypes.byref(caps)) == _HIDP_STATUS_SUCCESS:
                    res = (
                        int(caps.InputReportByteLength),
                        int(caps.OutputReportByteLength),
                        int(caps.FeatureReportByteLength),
                    )
                    _CAPS_CACHE[path] = res
                    if res[1] and not (caps.NumberOutputButtonCaps or caps.NumberOutputValueCaps or caps.NumberOutputDataIndices):
                        _CONSTANT_OUTPUT_PATHS.add(path)
                    return res
            finally:
                hidd.HidD_FreePreparsedData(pp)
        finally:
            k32.CloseHandle(ctypes.c_void_p(handle))
    except Exception:
        pass
    return (0, 0, 0)


def has_constant_hid_output(path: bytes) -> bool:
    """Windows 仅报告 Output 长度，且该集合无可用的 Output 数据项。"""
    get_hid_report_lengths(path)
    return path in _CONSTANT_OUTPUT_PATHS


def get_hid_output_report_id(path: bytes) -> Optional[int]:
    """只读查询某 HID 集合的输出报告 Report ID（0 表示无编号报告，需补前导 0x00；None 表示无输出报告或查询失败）。"""
    if path in _OUT_RID_CACHE:
        return _OUT_RID_CACHE[path]
    if sys.platform != "win32" or not path:
        return None
    try:
        p = path.decode("utf-8", "ignore") if isinstance(path, (bytes, bytearray)) else str(path)
        k32 = ctypes.windll.kernel32
        hidd = ctypes.windll.hid
        _configure_win32_hid_api(k32, hidd)
        hidd.HidP_GetValueCaps.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(wintypes.USHORT), ctypes.c_void_p]
        hidd.HidP_GetValueCaps.restype = ctypes.c_long
        hidd.HidP_GetButtonCaps.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(wintypes.USHORT), ctypes.c_void_p]
        hidd.HidP_GetButtonCaps.restype = ctypes.c_long

        handle = k32.CreateFileW(p, 0, 3, None, 3, 0, None)
        if not handle or handle == ctypes.c_void_p(-1).value:
            return None
        try:
            pp = ctypes.c_void_p()
            if not hidd.HidD_GetPreparsedData(ctypes.c_void_p(handle), ctypes.byref(pp)) or not pp.value:
                return None
            try:
                caps = _HIDP_CAPS()
                if hidd.HidP_GetCaps(pp, ctypes.byref(caps)) != _HIDP_STATUS_SUCCESS:
                    return None
                if int(caps.OutputReportByteLength) <= 0:
                    _OUT_RID_CACHE[path] = None
                    return None

                # HIDP_VALUE_CAPS / HIDP_BUTTON_CAPS 均固定 72 字节，Byte[2] 为 ReportID
                val_cnt = int(caps.NumberOutputValueCaps)
                if val_cnt > 0:
                    n = min(val_cnt, 32)
                    buf = (ctypes.c_ubyte * (72 * n))()
                    cnt = wintypes.USHORT(n)
                    if hidd.HidP_GetValueCaps(_HIDP_OUTPUT, buf, ctypes.byref(cnt), pp) == _HIDP_STATUS_SUCCESS and cnt.value > 0:
                        rid = int(buf[2])
                        _OUT_RID_CACHE[path] = rid
                        return rid

                btn_cnt = int(caps.NumberOutputButtonCaps)
                if btn_cnt > 0:
                    n = min(btn_cnt, 32)
                    buf = (ctypes.c_ubyte * (72 * n))()
                    cnt = wintypes.USHORT(n)
                    if hidd.HidP_GetButtonCaps(_HIDP_OUTPUT, buf, ctypes.byref(cnt), pp) == _HIDP_STATUS_SUCCESS and cnt.value > 0:
                        rid = int(buf[2])
                        _OUT_RID_CACHE[path] = rid
                        return rid

                # 有 OutputReportByteLength 但描述符未声明编号项，按无 Report ID (0x00) 处理
                _OUT_RID_CACHE[path] = 0
                return 0
            finally:
                hidd.HidD_FreePreparsedData(pp)
        finally:
            k32.CloseHandle(ctypes.c_void_p(handle))
    except Exception:
        pass
    return None


def hid_descriptor_report_lengths(
    descriptor: bytes, *, feature: bool = False, output: bool = False,
) -> dict[int, int]:
    """从 HID short items 计算每个报告的 Windows 长度（包含 ID 槽）。"""
    report_type = 0xB0 if feature else 0x90 if output else 0x80
    bits: dict[int, int] = {}
    globals_stack: list[tuple[int, int, int]] = []
    report_size = report_id = report_count = 0
    offset = 0
    while offset < len(descriptor):
        prefix = descriptor[offset]
        size = (0, 1, 2, 4)[prefix & 3]
        end = offset + 1 + size
        if prefix == 0xFE or end > len(descriptor):
            return {}
        value = int.from_bytes(descriptor[offset + 1:end], "little")
        offset = end
        tag = prefix & 0xFC
        if tag == 0x74:
            report_size = value
        elif tag == 0x84:
            if not 1 <= value <= 255:
                return {}
            report_id = value
        elif tag == 0x94:
            report_count = value
        elif tag == 0xA4:
            globals_stack.append((report_size, report_id, report_count))
        elif tag == 0xB4:
            if not globals_stack:
                return {}
            report_size, report_id, report_count = globals_stack.pop()
        elif tag == report_type:
            bits[report_id] = bits.get(report_id, 0) + report_size * report_count
    if globals_stack or (0 in bits and len(bits) > 1):
        return {}
    return {identifier: (length + 7) // 8 + 1 for identifier, length in bits.items()}


def get_hid_input_report(path: bytes, report_id: int, report_len: int) -> Optional[list[int]]:
    """Windows 只读控制通道 HidD_GetInputReport（零读写权限占用，兼容 Airoha RACE / Alienware / Apple Magic Keyboard）。"""
    return _get_hid_control_report(path, report_id, report_len, "HidD_GetInputReport")


def get_hid_feature_report(path: bytes, report_id: int, report_len: int) -> Optional[list[int]]:
    """以零访问权限打开 Windows HID 集合，仅获取已知的 Feature 报告。"""
    return _get_hid_control_report(path, report_id, report_len, "HidD_GetFeature")


def _get_hid_control_report(path: bytes, report_id: int, report_len: int, api_name: str) -> Optional[list[int]]:
    if sys.platform != "win32" or not path or report_len < 2:
        return None
    try:
        p = path.decode("utf-8", "ignore") if isinstance(path, (bytes, bytearray)) else str(path)
        k32 = ctypes.windll.kernel32
        hidd = ctypes.windll.hid
        _configure_win32_hid_api(k32, hidd)
        get_report = getattr(hidd, api_name)
        get_report.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.ULONG]
        get_report.restype = wintypes.BOOLEAN

        handle = k32.CreateFileW(p, 0, 3, None, 3, 0, None)
        if not handle or handle == ctypes.c_void_p(-1).value:
            return None
        try:
            buf = (ctypes.c_ubyte * int(report_len))()
            buf[0] = int(report_id) & 0xFF
            if get_report(ctypes.c_void_p(handle), buf, int(report_len)):
                return list(buf)
        finally:
            k32.CloseHandle(ctypes.c_void_p(handle))
    except Exception:
        pass
    return None


def pad_report(length: int, data: list[int] | tuple[int, ...]) -> list[int]:
    """将报文用 0x00 补齐或截断到指定长度。"""
    buf = list(data[:length])
    if len(buf) < length:
        buf.extend([0] * (length - len(buf)))
    return buf


def build_hid_output_report(
    payload: list[int] | tuple[int, ...],
    out_len: int,
    output_report_id: Optional[int] = None,
) -> list[int]:
    """按集合真实 output_report_id 与输出长度自动构造 Windows HID 写入帧（无编号报告自动补前导 0x00）。"""
    data = [int(b) & 0xFF for b in payload]
    if output_report_id is not None:
        rid = int(output_report_id) & 0xFF
        if rid == 0:
            if not data or data[0] != 0x00:
                data = [0x00] + data
        elif not data or data[0] != rid:
            data = [rid] + data
    elif out_len in (9, 17, 21, 33, 65) and data and data[0] != 0x00:
        # 非 Windows 或未查到描述符时的 N+1 长度兜底：补前导 Report ID 0x00
        data = [0x00] + data
    target_len = max(int(out_len), len(data)) if int(out_len) > 0 else len(data)
    return pad_report(target_len, data)


def hid_drain(dev: hid.device, read_len: int = 64, max_reads: int = 4, timeout_ms: int = 10) -> None:
    """清空 HID 接收缓冲区内的残留事件包。"""
    for _ in range(max_reads):
        try:
            if not dev.read(read_len, timeout_ms):
                break
        except OSError:
            break


def round_half_up(value: float) -> int:
    """标准四舍五入（半入整，避免 Python round() 的银行家向偶舍入偏差）。"""
    v = float(value)
    if v >= 0.0:
        return int(math.floor(v + 0.5))
    return -int(math.floor(-v + 0.5))


def map_range(value: int, in_min: int, in_max: int, out_min: int = 0, out_max: int = 100) -> int:
    """线性区间映射并限幅到 [out_min, out_max]（标准四舍五入）。"""
    if in_max <= in_min:
        return out_min
    ratio = (value - in_min) / float(in_max - in_min)
    mapped = round_half_up(out_min + ratio * (out_max - out_min))
    return max(out_min, min(out_max, mapped))


def interpolate_voltage(mv: int, table: list[tuple[int, int]]) -> int:
    """根据降序 (mV, percent) 曲线表分段线性插值计算电量百分比（标准四舍五入）。"""
    if not table:
        return 0
    if mv >= table[0][0]:
        return table[0][1]
    if mv <= table[-1][0]:
        return table[-1][1]
    for i in range(len(table) - 1):
        v_hi, p_hi = table[i]
        v_lo, p_lo = table[i + 1]
        if v_lo <= mv <= v_hi:
            if v_hi == v_lo:
                return p_hi
            ratio = (mv - v_lo) / float(v_hi - v_lo)
            return max(0, min(100, round_half_up(p_lo + ratio * (p_hi - p_lo))))
    return 0
