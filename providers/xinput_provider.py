"""Windows 原生 XInput 游戏手柄只读检测与电量等级适配器（零第三方依赖）。

协议与安全边界：
- 仅调用 Windows 系统自带的 xinput1_4.dll（自动降级 xinput1_3.dll / xinput9_1_0.dll）；
- 仅执行只读 XInputGetState(0..3) 与 XInputGetBatteryInformation(user_idx, BATTERY_DEVTYPE_GAMEPAD)，
  绝不发送震动指令（XInputSetState）或任何写操作；
- 解决 Xbox 360 / Xbox One / Xbox Series / XInput 模式第三方手柄在 Windows 10 下不通过标准 HID
  暴露或无法被通用 HID 识别的问题。
"""

from __future__ import annotations

import ctypes
import logging
import sys
import time
from typing import Optional

from .base import (
    BatteryProvider,
    DeviceBattery,
    KIND_GAMEPAD,
    STATUS_PROTOCOL,
    STATUS_UNSUPPORTED,
)

_logger = logging.getLogger(__name__)

_ERROR_SUCCESS = 0
_BATTERY_DEVTYPE_GAMEPAD = 0x00
_BATTERY_TYPE_DISCONNECTED = 0x00
_BATTERY_TYPE_WIRED = 0x01
_BATTERY_TYPE_ALKALINE = 0x02
_BATTERY_TYPE_NIMH = 0x03
_BATTERY_TYPE_UNKNOWN = 0xFF

_BATTERY_LEVEL_TO_PERCENT: dict[int, int] = {
    0x00: 10,   # BATTERY_LEVEL_EMPTY
    0x01: 30,   # BATTERY_LEVEL_LOW
    0x02: 65,   # BATTERY_LEVEL_MEDIUM
    0x03: 100,  # BATTERY_LEVEL_FULL
}

_CONTROLLER_TOKENS = (
    "xbox", "gamepad", "controller", "joystick", "dualsense", "dualshock",
    "pro controller", "8bitdo", "flydigi", "gamesir", "betop", "手柄",
)


class _XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", ctypes.c_ushort),
        ("bLeftTrigger", ctypes.c_ubyte),
        ("bRightTrigger", ctypes.c_ubyte),
        ("sThumbLX", ctypes.c_short),
        ("sThumbLY", ctypes.c_short),
        ("sThumbRX", ctypes.c_short),
        ("sThumbRY", ctypes.c_short),
    ]


class _XINPUT_STATE(ctypes.Structure):
    _fields_ = [
        ("dwPacketNumber", ctypes.c_ulong),
        ("Gamepad", _XINPUT_GAMEPAD),
    ]


class _XINPUT_BATTERY_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BatteryType", ctypes.c_ubyte),
        ("BatteryLevel", ctypes.c_ubyte),
    ]


def _load_xinput_dll():
    if sys.platform != "win32":
        return None
    for dll_name in ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll"):
        try:
            lib = ctypes.windll.LoadLibrary(dll_name)
            lib.XInputGetState.argtypes = [ctypes.c_ulong, ctypes.POINTER(_XINPUT_STATE)]
            lib.XInputGetState.restype = ctypes.c_ulong
            if hasattr(lib, "XInputGetBatteryInformation"):
                lib.XInputGetBatteryInformation.argtypes = [
                    ctypes.c_ulong,
                    ctypes.c_ubyte,
                    ctypes.POINTER(_XINPUT_BATTERY_INFORMATION),
                ]
                lib.XInputGetBatteryInformation.restype = ctypes.c_ulong
            return lib
        except OSError:
            continue
    return None


def query_xinput_gamepads() -> list[dict]:
    """只读探测 Windows XInput 槽位 0..3，返回已连接手柄列表。"""
    lib = _load_xinput_dll()
    if lib is None:
        return []
    found: list[dict] = []
    has_battery_api = hasattr(lib, "XInputGetBatteryInformation")
    for user_index in range(4):
        state = _XINPUT_STATE()
        try:
            res = int(lib.XInputGetState(user_index, ctypes.byref(state)))
        except Exception as exc:
            _logger.debug("XInputGetState(%d) 失败: %s", user_index, exc)
            continue
        if res != _ERROR_SUCCESS:
            continue
        bat_type = _BATTERY_TYPE_UNKNOWN
        bat_level: Optional[int] = None
        if has_battery_api:
            info = _XINPUT_BATTERY_INFORMATION()
            try:
                bres = int(lib.XInputGetBatteryInformation(user_index, _BATTERY_DEVTYPE_GAMEPAD, ctypes.byref(info)))
                if bres == _ERROR_SUCCESS:
                    bat_type = int(info.BatteryType)
                    bat_level = int(info.BatteryLevel)
            except Exception as exc:
                _logger.debug("XInputGetBatteryInformation(%d) 失败: %s", user_index, exc)
        found.append({
            "user_index": user_index,
            "battery_type": bat_type,
            "battery_level": bat_level,
        })
    return found


def is_xinput_hid_row(row: dict) -> bool:
    """判断 HID 接口路径是否属于 Windows XInput (IG_xx) 虚拟输入集合，用于避免与 XInput 适配器重复显示。"""
    path = row.get("path", "")
    low = path.decode("utf-8", "ignore").lower() if isinstance(path, (bytes, bytearray)) else str(path).lower()
    return "&ig_" in low


def _is_controller_device(dev: DeviceBattery) -> bool:
    text = f"{dev.name} {dev.raw_name} {dev.brand}".lower()
    return any(tok in text for tok in _CONTROLLER_TOKENS)


class XInputGamepadProvider(BatteryProvider):
    """Windows 原生只读 XInput 游戏手柄适配器（兼容 Xbox 及所有 XInput 模式手柄）。"""

    name = "xinput_gamepad"
    brand = "Xbox / XInput"

    def poll(
        self,
        hid_snapshot: list[dict],
        existing_devices: Optional[list[DeviceBattery]] = None,
        *,
        include_wired: bool = False,
    ) -> list[DeviceBattery]:
        raw_pads = query_xinput_gamepads()
        if not raw_pads:
            return []

        # 统计蓝牙/专用手柄适配器已识别出的手柄数量（如蓝牙 Xbox 或 controller_hid 精准电量手柄），避免同台手柄重复展示
        bt_controllers = [
            d for d in (existing_devices or ())
            if d.connected
            and d.provider_name in ("bluetooth", "asus_sony_hid")
            and (_is_controller_device(d) or d.kind == KIND_GAMEPAD)
        ]
        skip_wireless_budget = len(bt_controllers)

        # 尝试匹配 hid_snapshot 中的 XInput (IG_xx) 路径，供 DeviceManager 精准认领防止 standard_hid 重复
        xinput_hid_rows = [r for r in hid_snapshot if is_xinput_hid_row(r) and r.get("path")]

        now_ts = time.time()
        results: list[DeviceBattery] = []
        for idx, pad in enumerate(raw_pads):
            user_index = int(pad["user_index"])
            bat_type = int(pad.get("battery_type", _BATTERY_TYPE_UNKNOWN))
            bat_level = pad.get("battery_level")

            if bat_type == _BATTERY_TYPE_DISCONNECTED:
                continue

            is_wired = bat_type == _BATTERY_TYPE_WIRED
            if is_wired and not include_wired:
                continue
            if not is_wired and skip_wireless_budget > 0:
                skip_wireless_budget -= 1
                continue

            matched_row = xinput_hid_rows[idx] if idx < len(xinput_hid_rows) else None
            prod = str(matched_row.get("product_string") or "").strip() if matched_row else ""
            name = prod or f"Xbox / XInput 手柄 #{user_index + 1}"
            vid = int(matched_row.get("vendor_id") or 0) if matched_row else None
            pid = int(matched_row.get("product_id") or 0) if matched_row else None
            hid_path = matched_row.get("path") if matched_row else None

            if is_wired:
                results.append(DeviceBattery(
                    device_id=f"xinput:{user_index}",
                    name=name,
                    brand="Xbox" if "xbox" in name.lower() else "Gamepad",
                    kind=KIND_GAMEPAD,
                    connection_mode="有线",
                    vid=vid or None,
                    pid=pid or None,
                    connected=True,
                    online=True,
                    asleep=False,
                    percent=None,
                    charging=False,
                    support_status=STATUS_UNSUPPORTED,
                    status_detail="暂不支持读取电量",
                    provider_name=self.name,
                    timestamp=now_ts,
                    last_success_ts=None,
                    from_cache=False,
                    stale=False,
                    hid_path=hid_path,
                ))
                continue

            pct: Optional[int] = None
            if bat_type in (_BATTERY_TYPE_ALKALINE, _BATTERY_TYPE_NIMH) and bat_level in _BATTERY_LEVEL_TO_PERCENT:
                pct = _BATTERY_LEVEL_TO_PERCENT[int(bat_level)]

            has_pct = pct is not None
            if not has_pct and not include_wired:
                continue
            results.append(DeviceBattery(
                device_id=f"xinput:{user_index}",
                name=name,
                brand="Xbox" if "xbox" in name.lower() else "Gamepad",
                kind=KIND_GAMEPAD,
                connection_mode="2.4G",
                vid=vid or None,
                pid=pid or None,
                connected=True,
                online=True,
                asleep=False,
                percent=pct,
                charging=False,
                support_status=STATUS_PROTOCOL if has_pct else STATUS_UNSUPPORTED,
                status_detail="Windows XInput 电量等级" if has_pct else "暂不支持读取电量",
                provider_name=self.name,
                timestamp=now_ts,
                last_success_ts=now_ts if has_pct else None,
                from_cache=False,
                stale=False,
                hid_path=hid_path,
            ))
        return results
