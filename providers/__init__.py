"""多品牌无线外设协议适配器包与统一设备管理层导出。"""

from .base import (
    BatteryProvider,
    DEVICE_STATE_BATTERY_READ_FAILED,
    DEVICE_STATE_BATTERY_SUPPORTED,
    DEVICE_STATE_BATTERY_UNSUPPORTED,
    DEVICE_STATE_DISCONNECTED,
    DEVICE_STATE_RECOGNIZED,
    DeviceBattery,
    KIND_EARBUDS,
    KIND_GAMEPAD,
    KIND_HEADSET,
    KIND_KEYBOARD,
    KIND_MOUSE,
    KIND_OTHER,
    KIND_SPEAKER,
    STATUS_PROTOCOL,
    STATUS_UNSUPPORTED,
    STATUS_VERIFIED,
    SubBattery,
)
from .bluetooth_provider import BluetoothBatteryProvider, parse_airpods_continuity
from .corsair_hid import CorsairHidProvider
from .extra_brands import ExtraBrandsProvider
from .hyperx_hid import HyperXHidProvider
from .logitech_hidpp import LogitechHidppProvider
from .manager import DeviceManager, sanitize_device_reading
from .razer_hid import RazerHidProvider
from .standard_hid import StandardHidBatteryProvider
from .steelseries_hid import SteelSeriesHidProvider
from .vgn_provider import VgnCompxProvider
from .wireless_headsets import WirelessHeadsetsProvider
from .wireless_keyboards import WirelessKeyboardsProvider
from .xinput_provider import XInputGamepadProvider

__all__ = [
    "BatteryProvider",
    "DeviceBattery",
    "SubBattery",
    "DeviceManager",
    "sanitize_device_reading",
    "VgnCompxProvider",
    "LogitechHidppProvider",
    "RazerHidProvider",
    "SteelSeriesHidProvider",
    "CorsairHidProvider",
    "HyperXHidProvider",
    "ExtraBrandsProvider",
    "WirelessHeadsetsProvider",
    "WirelessKeyboardsProvider",
    "XInputGamepadProvider",
    "StandardHidBatteryProvider",
    "BluetoothBatteryProvider",
    "parse_airpods_continuity",
    "KIND_MOUSE",
    "KIND_HEADSET",
    "KIND_EARBUDS",
    "KIND_KEYBOARD",
    "KIND_GAMEPAD",
    "KIND_SPEAKER",
    "KIND_OTHER",
    "STATUS_VERIFIED",
    "STATUS_PROTOCOL",
    "STATUS_UNSUPPORTED",
    "DEVICE_STATE_RECOGNIZED",
    "DEVICE_STATE_BATTERY_SUPPORTED",
    "DEVICE_STATE_BATTERY_UNSUPPORTED",
    "DEVICE_STATE_BATTERY_READ_FAILED",
    "DEVICE_STATE_DISCONNECTED",
]
