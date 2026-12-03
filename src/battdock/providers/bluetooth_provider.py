"""标准 Windows 蓝牙电量服务（Bluetooth Battery Service / HFP）与 Apple AirPods Continuity BLE 解析适配器。

设计说明：
1. 标准蓝牙设备：直接通过 Windows SetupAPI 只读查询系统已维护的
   `DEVPKEY_Device_BatteryLevel` (`{104EA319-6EE2-4701-BD47-8DDBF425BBE5}, 2`) 与
   `DEVPKEY_Device_IsConnected` (`{83DA6326-97A6-4088-9453-A1923F573B29}, 15`) 属性，
   无需安装任何第三方驱动或蓝牙服务，无蓝牙适配器时静默返回空列表且零报错。
2. Apple AirPods / Beats：实现完整的 Apple Continuity 邻近配对 BLE 广播报文解析器
   `parse_airpods_continuity()`（参考 MIT 许可项目 JKWTCN/BatteryMonitor 与 qu1ncky/BatteryTray），
   支持按广播发送侧定位左耳、右耳与充电盒电量和充电状态，保留 AirPods Max +5 偏移。
"""

from __future__ import annotations

import ctypes
import re
import struct
import sys
import threading
import time
from ctypes import wintypes
from dataclasses import replace
from typing import Optional

from .base import (
    BatteryProvider,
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
    SubBattery,
)

APPLE_COMPANY_ID = 0x004C
AIRPODS_ADV_TYPE = 0x07
_BT_HEADSET_BATTERY_UNKNOWN = "已连接，电量未知"

# Apple AirPods / Beats 蓝牙型号映射表
APPLE_AUDIO_MODELS: dict[int, tuple[str, str]] = {
    0x2002: ("AirPods (第 1 代)", KIND_EARBUDS),
    0x200F: ("AirPods (第 2 代)", KIND_EARBUDS),
    0x2013: ("AirPods (第 3 代)", KIND_EARBUDS),
    0x2019: ("AirPods 4", KIND_EARBUDS),
    0x201B: ("AirPods 4 (主动降噪)", KIND_EARBUDS),
    0x2030: ("AirPods 5", KIND_EARBUDS),
    0x2036: ("AirPods 5", KIND_EARBUDS),
    0x200E: ("AirPods Pro", KIND_EARBUDS),
    0x2014: ("AirPods Pro (第 2 代)", KIND_EARBUDS),
    0x2024: ("AirPods Pro 2 (USB-C)", KIND_EARBUDS),
    0x2027: ("AirPods Pro 3", KIND_EARBUDS),
    0x200A: ("AirPods Max", KIND_HEADSET),
    0x201F: ("AirPods Max (USB-C)", KIND_HEADSET),
    0x202D: ("AirPods Max 2", KIND_HEADSET),
    # Beats
    0x2005: ("BeatsX", KIND_EARBUDS),
    0x2010: ("Beats Flex", KIND_EARBUDS),
    0x2006: ("Beats Solo 3", KIND_HEADSET),
    0x200C: ("Beats Solo Pro", KIND_HEADSET),
    0x2025: ("Beats Solo 4", KIND_HEADSET),
    0x2026: ("Beats Solo Buds", KIND_EARBUDS),
    0x2007: ("Beats Studio 3", KIND_HEADSET),
    0x2009: ("Beats Studio 3", KIND_HEADSET),
    0x2011: ("Beats Studio Buds", KIND_EARBUDS),
    0x2016: ("Beats Studio Buds+", KIND_EARBUDS),
    0x2017: ("Beats Studio Pro", KIND_HEADSET),
    0x2003: ("Powerbeats 3", KIND_EARBUDS),
    0x200D: ("Powerbeats 4", KIND_EARBUDS),
    0x200B: ("Powerbeats Pro", KIND_EARBUDS),
    0x201D: ("Powerbeats Pro 2", KIND_EARBUDS),
    0x2012: ("Beats Fit Pro", KIND_EARBUDS),
    0x202F: ("Powerbeats Fit", KIND_EARBUDS),
}

AIRPODS_MAX_MODELS = {0x200A, 0x201F, 0x202D}


def _nibble_to_percent(nib: int, model_id: int) -> Optional[int]:
    """将有效的电量档位换算为百分比。"""
    if not 0 <= nib <= 10:
        return None
    base = nib * 10
    if model_id in AIRPODS_MAX_MODELS:
        return min(100, base + 5)
    return base


def parse_airpods_continuity(
    data: bytes | bytearray | list[int],
    address: int = 0,
    provider_name: str = "bluetooth",
) -> Optional[DeviceBattery]:
    """解析已知 Apple Continuity 邻近配对广播（Company ID 004C）。"""
    remaining = bytes(data)
    payload = None
    while len(remaining) >= 2:
        message_type, length = remaining[:2]
        end = 2 + length
        if end > len(remaining):
            return None
        if message_type == AIRPODS_ADV_TYPE and length == 25:
            payload = remaining[2:end]
            break
        remaining = remaining[end:]
    if payload is None:
        return None

    # AirPodsDesktop 的抓包记录与 BatteryTray parts.rs，固定提交见支持清单。
    model_id = int.from_bytes(payload[1:3], "little")
    identity = APPLE_AUDIO_MODELS.get(model_id)
    if identity is None:
        return None
    model_name, kind = identity
    sender = _nibble_to_percent(payload[4] & 0x0F, model_id)
    other = _nibble_to_percent(payload[4] >> 4, model_id)
    sender_charging = sender is not None and bool(payload[5] & 0x10)
    other_charging = other is not None and bool(payload[5] & 0x20)
    if kind == KIND_HEADSET:
        sub = None
        main_pct = sender if sender is not None else other
        any_chg = sender_charging if sender is not None else other_charging
    else:
        from_left = bool(payload[3] & 0x20)
        left, right = (sender, other) if from_left else (other, sender)
        left_charging, right_charging = ((sender_charging, other_charging) if from_left
                                         else (other_charging, sender_charging))
        case = _nibble_to_percent(payload[5] & 0x0F, model_id)
        case_charging = case is not None and bool(payload[5] & 0x40)
        sub = SubBattery(left, left_charging, right, right_charging, case, case_charging)
        main_pct = min((level for level in (left, right, case) if level is not None), default=None)
        any_chg = left_charging or right_charging or case_charging

    addr_key = f"{address:012x}" if address else f"{model_id:04x}"
    return DeviceBattery(
        device_id=f"airpods:{addr_key}",
        name=model_name,
        brand="Apple",
        kind=kind,
        connection_mode="蓝牙 BLE",
        vid=APPLE_COMPANY_ID,
        pid=model_id,
        connected=True,
        online=True,
        asleep=False,
        percent=main_pct,
        charging=any_chg,
        full=any_chg and main_pct == 100,
        sub_batteries=sub,
        support_status=STATUS_PROTOCOL,
        status_detail="" if main_pct is not None else "电量读取中",
        provider_name=provider_name,
    )


# ================= Windows SetupAPI 只读查询系统蓝牙设备电量 =================

class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _DEVPROPKEY(ctypes.Structure):
    _fields_ = [
        ("fmtid", _GUID),
        ("pid", wintypes.ULONG),
    ]


class _SP_DEVINFO_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("ClassGuid", _GUID),
        ("DevInst", wintypes.DWORD),
        ("Reserved", ctypes.c_void_p),
    ]


def _make_guid(d1: int, d2: int, d3: int, d4_hex: str) -> _GUID:
    raw = bytes.fromhex(d4_hex)
    arr = (ctypes.c_ubyte * 8)(*raw)
    return _GUID(d1, d2, d3, arr)


# DEVPKEY_Device_BatteryLevel: {104EA319-6EE2-4701-BD47-8DDBF425BBE5}, 2 (BYTE 0..100)
_PKEY_BATTERY_LEVEL = _DEVPROPKEY(_make_guid(0x104EA319, 0x6EE2, 0x4701, "BD478DDBF425BBE5"), 2)
# DEVPKEY_Device_IsConnected: {83DA6326-97A6-4088-9453-A1923F573B29}, 15 (DEVPROP_TYPE_BOOLEAN)
_PKEY_IS_CONNECTED = _DEVPROPKEY(_make_guid(0x83DA6326, 0x97A6, 0x4088, "9453A1923F573B29"), 15)
# DEVPKEY_Device_FriendlyName: {A45C254E-DF1C-4EFD-8020-67D146A850E0}, 14 (STRING)
_PKEY_FRIENDLY_NAME = _DEVPROPKEY(_make_guid(0xA45C254E, 0xDF1C, 0x4EFD, "802067D146A850E0"), 14)
# DEVPKEY_NAME: {B725F130-47EF-101A-A5F1-02608C9EEBAC}, 10 (STRING)
_PKEY_NAME = _DEVPROPKEY(_make_guid(0xB725F130, 0x47EF, 0x101A, "A5F102608C9EEBAC"), 10)
# DEVPKEY_Device_DeviceDesc: {A45C254E-DF1C-4EFD-8020-67D146A850E0}, 2 (STRING)
_PKEY_DEVICE_DESC = _DEVPROPKEY(_make_guid(0xA45C254E, 0xDF1C, 0x4EFD, "802067D146A850E0"), 2)
# DEVPKEY_Device_DevNodeStatus: {4340A6C5-93FA-4706-972C-7B648008A5A7}, 2 (UINT32, DN_STARTED=0x00000008)
_PKEY_DEVNODE_STATUS = _DEVPROPKEY(_make_guid(0x4340A6C5, 0x93FA, 0x4706, "972C7B648008A5A7"), 2)
# DEVPKEY_Bluetooth_ClassOfDevice: {2BD67D8B-8BEB-48D5-87E0-6CDA3428040A}, 10 (UINT32)
_PKEY_BT_CLASS_OF_DEVICE = _DEVPROPKEY(_make_guid(0x2BD67D8B, 0x8BEB, 0x48D5, "87E06CDA3428040A"), 10)
_DN_STARTED = 0x00000008

# Windows 蓝牙服务通用占位名（绝不能直接当作设备型号名，应从同 MAC 的根设备节点获取真实型号）
_GENERIC_BT_SERVICE_NAMES = {
    "bluetooth hands-free audio device",
    "bluetooth hands-free ag audio",
    "microsoft bluetooth hands-free profile audio device",
    "microsoft 蓝牙免提配置文件音频设备",
    "蓝牙免提音频设备",
    "免提 ag 音频",
    "bluetooth avrcp transport driver",
    "microsoft bluetooth avrcp transport driver",
    "bluetooth device",
    "bluetooth low energy gatt compliant hid device",
    "generic attribute profile",
    "battery service",
    "电池服务",
    "device information service",
    "hid over gatt",
    "bluetooth hid device",
    "蓝牙 hid 设备",
    "bluetooth le generic attribute service",
    "蓝牙音频设备",
    "免提音频",
    "蓝牙 le 通用属性服务",
    "bluetooth le device",
    "microsoft bluetooth le enumerator",
    "hid-compliant headset",
    "bluetooth hid keyboard",
    "bluetooth hid mouse",
}


def parse_bluetooth_address(instance_id: str) -> str:
    """从 Windows 蓝牙设备 InstanceId 提取 12 位十六进制 MAC 地址（取最后一组恰好 12 位 hex）。"""
    s = (instance_id or "").strip()
    last = ""
    i = 0
    n = len(s)
    while i < n:
        if s[i] not in "0123456789abcdefABCDEF":
            i += 1
            continue
        start = i
        while i < n and s[i] in "0123456789abcdefABCDEF":
            i += 1
        if i - start == 12:
            last = s[start:i].upper()
    return last


_BT_ROOT = re.compile(r"^(BTHENUM|BTHLE)\\DEV_([0-9A-F]{12})(?=\\|$)", re.IGNORECASE)
_BT_AUDIO_NAME = re.compile(r"^(?:headphones?|headset|耳机|耳麦)\s*\((.*)\)$", re.IGNORECASE)
_BT_PROFILE_SUFFIX = re.compile(
    r"(?:\s+(?:hands-free(?:\s+ag)?(?:\s+audio)?|stereo|avrcp(?:\s+transport)?|"
    r"免提(?:\s+ag)?(?:\s*音频)?|立体声))+$", re.IGNORECASE,
)


def _clean_bt_device_name(raw_name: str) -> str:
    name = " ".join((raw_name or "").split())
    wrapped = _BT_AUDIO_NAME.fullmatch(name)
    if wrapped:
        name = wrapped[1].strip()
    if name.upper().startswith("LE-"):
        name = name[3:].strip()
    return _BT_PROFILE_SUFFIX.sub("", name).strip()


def _is_generic_bt_service_name(name: str) -> bool:
    low = (name or "").strip().lower()
    if not low:
        return True
    if low in _GENERIC_BT_SERVICE_NAMES:
        return True
    if low.startswith(("microsoft bluetooth", "bluetooth generic", "bluetooth le ", "标准蓝牙")):
        return True
    return False


def _kind_from_bt_class_of_device(cod: Optional[int]) -> str:
    """按 Bluetooth Class of Device (24-bit CoD) 识别键盘/鼠标/手柄/音箱/耳机。"""
    if cod is None or not isinstance(cod, int) or cod <= 0:
        return KIND_OTHER
    major = (cod >> 8) & 0x1F
    if major == 0x05:  # Peripheral
        sub = (cod >> 2) & 0x0F
        if sub in (1, 2):  # Joystick / Gamepad
            return KIND_GAMEPAD
        if cod & 0x40:  # Keyboard (含组合设备优先键盘)
            return KIND_KEYBOARD
        if cod & 0x80:  # Pointing device (Mouse)
            return KIND_MOUSE
    elif major == 0x04:  # Audio/Video
        minor = (cod >> 2) & 0x3F
        if minor == 0x05:  # Loudspeaker
            return KIND_SPEAKER
        if minor in (0x01, 0x02, 0x06):  # Wearable Headset / Hands-free / Headphones
            return KIND_HEADSET
    return KIND_OTHER


def _infer_bt_brand_and_kind(
    name: str,
    has_audio_profile: bool = False,
    *,
    cod: Optional[int] = None,
    hint_kind: str = KIND_OTHER,
) -> tuple[str, str]:
    low = (name or "").lower()
    brand = "Bluetooth"
    for kw, b in (
        ("ikf", "iKF"),
        ("airpods", "Apple"),
        ("magic keyboard", "Apple"),
        ("magic mouse", "Apple"),
        ("beats", "Apple"),
        ("freeclip", "HUAWEI"),
        ("freearc", "HUAWEI"),
        ("edifier", "Edifier"),
        ("hecate", "Edifier"),
        ("漫步者", "Edifier"),
        ("moondrop", "MOONDROP"),
        ("水月雨", "MOONDROP"),
        ("sony", "Sony"),
        ("wh-", "Sony"),
        ("wf-", "Sony"),
        ("srs-", "Sony"),
        ("inzone", "Sony"),
        ("bose", "Bose"),
        ("soundlink", "Bose"),
        ("sennheiser", "Sennheiser"),
        ("momentum", "Sennheiser"),
        ("marshall", "Marshall"),
        ("jbl", "JBL"),
        ("harman kardon", "Harman Kardon"),
        ("onyx studio", "Harman Kardon"),
        ("aura studio", "Harman Kardon"),
        ("sonos", "Sonos"),
        ("ultimate ears", "Ultimate Ears"),
        ("megaboom", "Ultimate Ears"),
        ("wonderboom", "Ultimate Ears"),
        ("beosound", "Bang & Olufsen"),
        ("beolit", "Bang & Olufsen"),
        ("akg", "AKG"),
        ("soundcore", "Anker"),
        ("anker", "Anker"),
        ("shokz", "Shokz"),
        ("openrun", "Shokz"),
        ("audio-technica", "Audio-Technica"),
        ("ath-", "Audio-Technica"),
        ("jabra", "Jabra"),
        ("poly", "Poly"),
        ("epos", "EPOS"),
        ("audeze", "Audeze"),
        ("skullcandy", "Skullcandy"),
        ("xiaomi", "Xiaomi"),
        ("redmi", "Xiaomi"),
        ("huawei", "HUAWEI"),
        ("freebuds", "HUAWEI"),
        ("oppo", "OPPO"),
        ("enco", "OPPO"),
        ("samsung", "Samsung"),
        ("galaxy buds", "Samsung"),
        ("nothing", "Nothing"),
        ("logitech", "Logitech"),
        ("mx master", "Logitech"),
        ("mx anywhere", "Logitech"),
        ("mx keys", "Logitech"),
        ("mx mechanical", "Logitech"),
        ("razer", "Razer"),
        ("steelseries", "SteelSeries"),
        ("arctis", "SteelSeries"),
        ("corsair", "Corsair"),
        ("hyperx", "HyperX"),
        ("rog ", "ASUS ROG"),
        ("asus", "ASUS ROG"),
        ("keychron", "Keychron"),
        ("nuphy", "NuPhy"),
        ("royal kludge", "Royal Kludge"),
        ("rk ", "Royal Kludge"),
        ("rk-", "Royal Kludge"),
        ("akko", "Akko"),
        ("dareu", "DAREU"),
        ("melgeek", "MelGeek"),
        ("lofree", "Lofree"),
        ("wobkey", "WOBKEY"),
        ("cidoo", "CIDOO"),
        ("leobog", "LEOBOG"),
        ("aula", "AULA"),
        ("ajazz", "AJAZZ"),
        ("attack shark", "Attack Shark"),
        ("epomaker", "EPOMAKER"),
        ("cherry", "CHERRY"),
        ("vgn", "VGN"),
        ("vxe", "VXE"),
        ("atk", "ATK"),
        ("mchose", "MCHOSE"),
        ("rapoo", "Rapoo"),
        ("lamzu", "LAMZU"),
        ("xbox", "Xbox"),
        ("nintendo", "Nintendo"),
        ("dualsense", "Sony"),
        ("dualshock", "Sony"),
        ("8bitdo", "8BitDo"),
        ("flydigi", "Flydigi"),
        ("gamesir", "GameSir"),
        ("betop", "BETOP"),
    ):
        if kw in low:
            brand = b
            break

    kind = KIND_OTHER
    if any(k in low for k in ("xbox", "gamepad", "controller", "joystick", "dualsense", "dualshock", "pro controller", "8bitdo", "flydigi", "gamesir", "betop", "手柄")):
        kind = KIND_GAMEPAD
    elif "airpods max" in low:
        kind = KIND_HEADSET
    elif any(k in low for k in ("mouse", "鼠标")):
        kind = KIND_MOUSE
    elif any(k in low for k in ("keyboard", "keyb", "机械键盘", "矮轴键盘", "键盘")):
        kind = KIND_KEYBOARD
    elif any(k in low for k in ("airpods", "buds", "wf-", "earbud", "freeclip", "freearc", "enco", "tws",
                                "true wireless", "marshall motif", "marshall minor", "marshall mode ii",
                                "powerbeats fit", "powerbeats pro", "beats fit pro")):
        kind = KIND_EARBUDS
    elif any(k in low for k in ("marshall major", "marshall monitor", "marshall mid")):
        kind = KIND_HEADSET
    elif (
        any(k in low for k in (
            "speaker", "soundlink", "soundtouch", "srs-", "soundbar",
            "marshall", "stanmore", "acton", "woburn", "emberton", "willen",
            "middleton", "kilburn", "stockwell", "tufton", "uxbridge",
            "harman kardon", "onyx studio", "aura studio", "sonos",
            "megaboom", "wonderboom", "ue boom", "beosound", "beolit",
            "homepod", "xiaoai", "小爱音箱", "天猫精灵", "音箱", "音响",
        ))
        or bool(re.search(r"\bjbl[\s_-]*(flip|charge|go|clip|pulse|xtreme|boombox|partybox|authentic)", low))
    ):
        kind = KIND_SPEAKER
    elif any(
        k in low
        for k in (
            "ikf",
            "headset",
            "headphone",
            "arctis",
            "wh-",
            "cloud",
            "void",
            "hs70",
            "hs80",
            "virtuoso",
            "quantum",
            "blackshark",
            "kraken",
            "barracuda",
            "audio",
            "edifier",
            "hecate",
            "bose",
            "sennheiser",
            "soundcore",
            "shokz",
            "moondrop",
            "jabra",
            "epos",
            "audeze",
            "skullcandy",
            "耳机",
            "耳麦",
        )
    ):
        kind = KIND_HEADSET
    elif any(k in low for k in ("mouse", "master", "anywhere", "viper", "deathadder", "aerox", "鼠标", "dragonfly")):
        kind = KIND_MOUSE
    elif (
        any(
            k in low
            for k in (
                "keyboard",
                "keychron",
                "nuphy",
                "royal kludge",
                "rk ",
                "rk-",
                "azoth",
                "falchion",
                "mx keys",
                "mx mechanical",
                "pop keys",
                "akko",
                "lofree",
                "melgeek",
                "wobkey",
                "cidoo",
                "leobog",
                "monsgeek",
                "rainy",
                "weikav",
                "varmilo",
                "ducky",
                "filco",
                "leopold",
                "wooting",
                "ikbc",
                "fl-esports",
                "luminkey",
                "blackwidow",
                "huntsman",
                "deathstalker",
                "apex pro",
                "aula f",
                "ajazz ak",
                "mchose g75",
                "mchose x75",
                "mchose z75",
                "mchose k",
                "dareu ek",
                "hhkb",
                "niz",
                "bt5.0 kb",
                "bt3.0 kb",
                "bt kb",
                "键盘",
            )
        )
        or bool(
            re.search(
                r"\b(bt\s*[35]\.?0?\s*kb|kb[-_\s]?\d?|k380|k580|k855|g91[35]|g715|f75|f87|f99|s75|s99|v75|v98|hi75|ak\d{3}|nj\d{2}|rk\d{2,3}|sk\d{2}|gk\d{2})\b",
                low,
            )
        )
    ):
        kind = KIND_KEYBOARD
    elif hint_kind != KIND_OTHER:
        kind = hint_kind
    else:
        cod_kind = _kind_from_bt_class_of_device(cod)
        if cod_kind != KIND_OTHER:
            kind = cod_kind
        elif has_audio_profile:
            kind = KIND_HEADSET
    return brand, kind


def refine_bluetooth_kinds_from_hid(
    devices: list[DeviceBattery],
    hid_snapshot: list[dict],
) -> list[DeviceBattery]:
    """用已枚举的蓝牙 HID 集合 Usage（0x0001:0x0006 键盘 / 0x0002 鼠标 / 手柄）修正类型为 other 的蓝牙设备。"""
    if not devices or not hid_snapshot:
        return devices
    from .hid_topology import is_bluetooth_hid

    by_mac: dict[str, set[str]] = {}
    by_name: dict[str, set[str]] = {}

    for row in hid_snapshot:
        if not is_bluetooth_hid(row):
            continue
        up = row.get("usage_page")
        u = row.get("usage")
        row_kind: Optional[str] = None
        if up == 0x0001:
            row_kind = {
                0x0002: KIND_MOUSE,
                0x0004: KIND_GAMEPAD,
                0x0005: KIND_GAMEPAD,
                0x0006: KIND_KEYBOARD,
                0x0007: KIND_KEYBOARD,
                0x0008: KIND_GAMEPAD,
            }.get(u)
        elif up == 0x0005 and u:
            row_kind = KIND_GAMEPAD
        if not row_kind:
            continue

        raw_path = row.get("path", b"")
        path_str = raw_path.decode("utf-8", "ignore") if isinstance(raw_path, (bytes, bytearray)) else str(raw_path or "")
        mac = parse_bluetooth_address(path_str)
        if mac:
            by_mac.setdefault(mac.lower(), set()).add(row_kind)
        prod = _clean_bt_device_name(str(row.get("product_string") or "")).strip().lower()
        if prod and not _is_generic_bt_service_name(prod):
            by_name.setdefault(prod, set()).add(row_kind)

    if not by_mac and not by_name:
        return devices

    out: list[DeviceBattery] = []
    for dev in devices:
        if dev.kind != KIND_OTHER:
            out.append(dev)
            continue
        kinds: set[str] = set()
        if dev.device_id.startswith("bt:"):
            mac_key = dev.device_id[3:].strip().lower()
            kinds |= by_mac.get(mac_key, set())
        name_key = _clean_bt_device_name(dev.raw_name or dev.name).strip().lower()
        if name_key:
            kinds |= by_name.get(name_key, set())
        if not kinds:
            out.append(dev)
            continue
        # 带宏/虚拟鼠标集合的无线键盘优先识别为键盘
        if KIND_GAMEPAD in kinds:
            resolved = KIND_GAMEPAD
        elif KIND_KEYBOARD in kinds:
            resolved = KIND_KEYBOARD
        elif KIND_MOUSE in kinds:
            resolved = KIND_MOUSE
        else:
            resolved = KIND_OTHER
        out.append(replace(dev, kind=resolved) if resolved != KIND_OTHER else dev)
    return out


def aggregate_bluetooth_pnp_nodes(
    raw_nodes: list[dict],
    provider_name: str = "bluetooth",
    *,
    include_unsupported: bool = False,
) -> list[DeviceBattery]:
    """按 12 位蓝牙 MAC 地址聚合同一设备的主节点与 HFP/A2DP/BLE GATT 子节点。

    彻底解决 Windows 上蓝牙耳机（如 iKF、漫步者、Sony 等）电量挂在 HFP 子节点、
    而真实型号名与 IsConnected 挂在 DEV_<MAC> 根节点的漏识别问题。
    """
    groups: dict[str, dict] = {}
    for node in raw_nodes:
        inst_id = str(node.get("instance_id") or "")
        root = _BT_ROOT.match(inst_id)
        mac = root[2].upper() if root else parse_bluetooth_address(inst_id)
        if not mac:
            continue
        grp = groups.setdefault(mac, {
            "name": "", "name_rank": -1, "battery": None, "battery_rank": (-1, -1),
            "root_connected": None, "connection_rank": -1,
            "any_connected": False, "any_conn_reported": False, "any_devnode_started": False,
            "has_audio_profile": False, "has_hid_profile": False,
            "cod": None, "hint_kind": KIND_OTHER,
        })
        inst_up = inst_id.upper()
        is_bas = "0000180F-0000-1000-8000-00805F9B34FB" in inst_up
        is_ble_node = inst_up.startswith(("BTHLE\\", "BTHLEDEVICE\\"))
        audio_profile = any(f"{{0000{service}-0000-1000-8000-00805F9B34FB}}" in inst_up for service in (
            "111E", "110B", "1108", "111F", "110A", "110D", "110C", "110E", "110F",
        ))
        grp["has_audio_profile"] |= audio_profile
        grp["has_hid_profile"] |= "00001124-" in inst_up or "00001812-" in inst_up
        root_rank = (2 if root[1].upper() == "BTHENUM" else 1) if root else 0
        node_cod = node.get("cod")
        if isinstance(node_cod, int) and node_cod > 0 and (grp["cod"] is None or root):
            grp["cod"] = node_cod

        pct = node.get("battery")
        if type(pct) is int and 0 <= pct <= 100:
            # 具体 GATT Battery Service 优先，零值可回退到有读数的其他节点。
            rank = (pct > 0, 3 if is_bas else 2 if is_ble_node else 1 if root else 0)
            if rank > grp["battery_rank"] or (rank == grp["battery_rank"] and pct < grp["battery"]):
                grp["battery"], grp["battery_rank"] = pct, rank

        conn = node.get("is_connected")
        if conn is not None:
            grp["any_conn_reported"] = True
            grp["any_connected"] |= bool(conn)
            if root and (root_rank > grp["connection_rank"] or
                         (root_rank == grp["connection_rank"] and not conn)):
                grp["root_connected"], grp["connection_rank"] = bool(conn), root_rank
        grp["any_devnode_started"] |= node.get("devnode_started") is True

        raw_node_name = str(node.get("name") or "")
        raw_low = raw_node_name.strip().lower()
        if "keyboard" in raw_low or "键盘" in raw_low:
            grp["hint_kind"] = KIND_KEYBOARD
        elif grp["hint_kind"] == KIND_OTHER and ("mouse" in raw_low or "鼠标" in raw_low):
            grp["hint_kind"] = KIND_MOUSE
        elif grp["hint_kind"] == KIND_OTHER and ("headset" in raw_low or "headphone" in raw_low or "耳机" in raw_low):
            grp["hint_kind"] = KIND_HEADSET

        cleaned = _clean_bt_device_name(raw_node_name)
        name_rank = root_rank + 1 if root else int(audio_profile)
        if cleaned and not _is_generic_bt_service_name(cleaned):
            if name_rank > grp["name_rank"] or (name_rank == grp["name_rank"] and cleaned.casefold() < grp["name"].casefold()):
                grp["name"], grp["name_rank"] = cleaned, name_rank

    devices: list[DeviceBattery] = []
    seen_ids: set[str] = set()
    now_ts = time.time()
    for mac, grp in groups.items():
        # 若根节点明确报告断开 (root_connected is False)，绝不被滞后的服务子节点误判为在线
        if grp["root_connected"] is False:
            is_online = False
        elif grp["root_connected"] is True or grp["any_connected"]:
            is_online = True
        elif grp["any_conn_reported"]:
            is_online = False
        else:
            is_online = True
        if not is_online:
            continue

        name = grp["name"]
        if not name:
            continue
        dev_id = f"bt:{mac.lower()}"
        if dev_id in seen_ids:
            continue
        seen_ids.add(dev_id)

        brand, kind = _infer_bt_brand_and_kind(
            name,
            has_audio_profile=grp["has_audio_profile"],
            cod=grp["cod"],
            hint_kind=grp["hint_kind"],
        )
        has_battery = grp["battery"] is not None
        controller = any(token in name.lower() for token in
                         ("xbox", "gamepad", "controller", "joystick", "dualshock", "dualsense",
                          "pro controller", "8bitdo", "flydigi", "gamesir", "betop", "手柄"))
        # Windows 10 经典蓝牙键鼠/手柄常缺 DEVPKEY_Aep_IsConnected，允许由 DN_STARTED 辅证真实在线
        confirmed_online = (
            grp["root_connected"] is True
            or grp["any_connected"]
            or (not grp["any_conn_reported"] and grp["any_devnode_started"])
        )
        # 默认主列表严格过滤从未暴露过电量属性的蓝牙设备（如插电无电池的小爱音箱），
        # 仅在手动识别候选模式（include_unsupported=True）中保留全部已连接蓝牙外设。
        if not has_battery:
            if not include_unsupported or not confirmed_online:
                continue
            if not (grp["has_hid_profile"] or grp["has_audio_profile"] or kind != KIND_OTHER or controller):
                continue
        devices.append(
            DeviceBattery(
                device_id=dev_id,
                name=name,
                brand=brand,
                kind=kind,
                connection_mode="蓝牙",
                connected=True,
                online=True,
                asleep=False,
                percent=int(grp["battery"]) if has_battery else None,
                charging=False,
                support_status=STATUS_PROTOCOL if has_battery else STATUS_UNSUPPORTED,
                status_detail=("Windows 蓝牙电量服务" if has_battery else "暂不支持读取电量"),
                provider_name=provider_name,
                timestamp=now_ts,
                last_success_ts=now_ts if has_battery else None,
                from_cache=False,
                stale=False,
            )
        )
    return devices


def query_windows_bluetooth_pnp_batteries(
    provider_name: str = "bluetooth",
    *,
    include_unsupported: bool = False,
) -> list[DeviceBattery]:
    """通过 Windows SetupAPI 只读枚举 BTHENUM / BTHLE / BTHLEDEVICE 节点并按蓝牙 MAC 聚合电量。"""
    if sys.platform != "win32":
        return []
    raw_nodes: list[dict] = []
    try:
        setupapi = ctypes.windll.setupapi
        DIGCF_PRESENT = 0x00000002
        DIGCF_ALLCLASSES = 0x00000004
        INVALID_HANDLE = ctypes.c_void_p(-1).value

        setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
        setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
        setupapi.SetupDiEnumDeviceInfo.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_SP_DEVINFO_DATA)]
        setupapi.SetupDiEnumDeviceInfo.restype = wintypes.BOOL
        setupapi.SetupDiGetDevicePropertyW.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(_SP_DEVINFO_DATA),
            ctypes.POINTER(_DEVPROPKEY),
            ctypes.POINTER(wintypes.ULONG),
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            wintypes.DWORD,
        ]
        setupapi.SetupDiGetDevicePropertyW.restype = wintypes.BOOL
        setupapi.SetupDiGetDeviceInstanceIdW.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(_SP_DEVINFO_DATA),
            wintypes.LPWSTR,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        setupapi.SetupDiGetDeviceInstanceIdW.restype = wintypes.BOOL
        setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
        setupapi.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL

        for enumerator in ("BTHENUM", "BTHLE", "BTHLEDEVICE"):
            hdev = setupapi.SetupDiGetClassDevsW(None, enumerator, None, DIGCF_PRESENT | DIGCF_ALLCLASSES)
            if not hdev or hdev == INVALID_HANDLE:
                continue
            try:
                idx = 0
                while True:
                    dev_data = _SP_DEVINFO_DATA()
                    dev_data.cbSize = ctypes.sizeof(_SP_DEVINFO_DATA)
                    if not setupapi.SetupDiEnumDeviceInfo(hdev, idx, ctypes.byref(dev_data)):
                        break
                    idx += 1

                    inst_buf = ctypes.create_unicode_buffer(512)
                    inst_req = wintypes.DWORD(0)
                    if not setupapi.SetupDiGetDeviceInstanceIdW(
                        hdev, ctypes.byref(dev_data), inst_buf, 512, ctypes.byref(inst_req)
                    ):
                        continue
                    inst_id = inst_buf.value.strip()
                    if not inst_id:
                        continue

                    # 1. 读取电量属性（兼容 1 字节 BYTE 与 4 字节小端 UINT32，防止高位非零值截断误报）
                    pct: Optional[int] = None
                    prop_type = wintypes.ULONG(0)
                    bat_buf = (ctypes.c_ubyte * 4)()
                    req_size = wintypes.DWORD(0)
                    if (
                        setupapi.SetupDiGetDevicePropertyW(
                            hdev,
                            ctypes.byref(dev_data),
                            ctypes.byref(_PKEY_BATTERY_LEVEL),
                            ctypes.byref(prop_type),
                            bat_buf,
                            4,
                            ctypes.byref(req_size),
                            0,
                        )
                        and req_size.value >= 1
                    ):
                        if req_size.value >= 4:
                            raw_bat = struct.unpack_from("<I", bytes(bat_buf), 0)[0]
                        elif req_size.value == 2:
                            raw_bat = struct.unpack_from("<H", bytes(bat_buf), 0)[0]
                        else:
                            raw_bat = int(bat_buf[0])
                        if 0 <= raw_bat <= 100:
                            pct = int(raw_bat)

                    # 2. 读取在线状态
                    is_conn: Optional[bool] = None
                    conn_buf = (ctypes.c_ubyte * 4)()
                    conn_type = wintypes.ULONG(0)
                    conn_req = wintypes.DWORD(0)
                    if setupapi.SetupDiGetDevicePropertyW(
                        hdev,
                        ctypes.byref(dev_data),
                        ctypes.byref(_PKEY_IS_CONNECTED),
                        ctypes.byref(conn_type),
                        conn_buf,
                        4,
                        ctypes.byref(conn_req),
                        0,
                    ):
                        is_conn = conn_buf[0] != 0

                    # 2b. 读取 DevNodeStatus (DN_STARTED)，作为 Win10 经典蓝牙缺少 IsConnected 时的在线辅证
                    devnode_started: Optional[bool] = None
                    dn_buf = (ctypes.c_ubyte * 4)()
                    dn_type = wintypes.ULONG(0)
                    dn_req = wintypes.DWORD(0)
                    if (
                        setupapi.SetupDiGetDevicePropertyW(
                            hdev,
                            ctypes.byref(dev_data),
                            ctypes.byref(_PKEY_DEVNODE_STATUS),
                            ctypes.byref(dn_type),
                            dn_buf,
                            4,
                            ctypes.byref(dn_req),
                            0,
                        )
                        and dn_req.value >= 4
                    ):
                        dn_val = struct.unpack_from("<I", bytes(dn_buf), 0)[0]
                        devnode_started = bool(dn_val & _DN_STARTED)

                    # 2c. 读取蓝牙 Class of Device (CoD)，在名称不含“键盘/鼠标”时也能精确区分外设类型
                    bt_cod: Optional[int] = None
                    cod_buf = (ctypes.c_ubyte * 4)()
                    cod_type = wintypes.ULONG(0)
                    cod_req = wintypes.DWORD(0)
                    if (
                        setupapi.SetupDiGetDevicePropertyW(
                            hdev,
                            ctypes.byref(dev_data),
                            ctypes.byref(_PKEY_BT_CLASS_OF_DEVICE),
                            ctypes.byref(cod_type),
                            cod_buf,
                            4,
                            ctypes.byref(cod_req),
                            0,
                        )
                        and cod_req.value >= 4
                    ):
                        bt_cod = int(struct.unpack_from("<I", bytes(cod_buf), 0)[0])

                    # 3. 读取设备名称（FriendlyName -> DEVPKEY_NAME -> DeviceDesc）
                    name = ""
                    for pkey in (_PKEY_FRIENDLY_NAME, _PKEY_NAME, _PKEY_DEVICE_DESC):
                        str_buf = ctypes.create_unicode_buffer(256)
                        st_type = wintypes.ULONG(0)
                        st_req = wintypes.DWORD(0)
                        if setupapi.SetupDiGetDevicePropertyW(
                            hdev,
                            ctypes.byref(dev_data),
                            ctypes.byref(pkey),
                            ctypes.byref(st_type),
                            str_buf,
                            ctypes.sizeof(str_buf),
                            ctypes.byref(st_req),
                            0,
                        ):
                            cand = str_buf.value.strip()
                            if cand and not _is_generic_bt_service_name(_clean_bt_device_name(cand)):
                                name = cand
                                break
                            if cand and not name:
                                name = cand

                    raw_nodes.append(
                        {
                            "instance_id": inst_id,
                            "name": name,
                            "battery": pct,
                            "is_connected": is_conn,
                            "devnode_started": devnode_started,
                            "cod": bt_cod,
                        }
                    )
            finally:
                setupapi.SetupDiDestroyDeviceInfoList(hdev)
    except Exception as exc:
        raise RuntimeError("蓝牙设备枚举失败") from exc
    return aggregate_bluetooth_pnp_nodes(
        raw_nodes,
        provider_name=provider_name,
        include_unsupported=include_unsupported,
    )


class BluetoothBatteryProvider(BatteryProvider):
    """标准 Windows 蓝牙电量服务 + Apple AirPods Continuity BLE 广播适配器。"""

    name = "bluetooth"
    brand = "Bluetooth / Apple"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ble_cache: dict[str, tuple[float, DeviceBattery]] = {}
        self._ble_stale_sec = 40.0
        self._ble_watcher = None
        self._ble_available = False
        self._ble_init_attempted = False
        self._last_pnp_battery: dict[str, float] = {}

    def ingest_airpods_advertisement(self, address: int, manufacturer_data: bytes) -> Optional[DeviceBattery]:
        """供可选 BLE 监听器或单元测试注入 Apple Continuity 广播报文。"""
        dev = parse_airpods_continuity(manufacturer_data, address=address, provider_name=self.name)
        if dev is None:
            return None
        with self._lock:
            self._ble_cache[dev.device_id] = (time.time(), dev)
        return dev

    def _try_start_optional_ble_watcher(self) -> None:
        """若本机安装了 WinRT BLE 绑定且蓝牙适配器可用，被动监听 Apple 广播；否则仅检查一次后静默跳过。"""
        if self._ble_watcher is not None or self._ble_init_attempted:
            return
        self._ble_init_attempted = True
        try:
            from winrt.windows.devices.bluetooth.advertisement import (  # type: ignore
                BluetoothLEAdvertisementWatcher,
                BluetoothLEScanningMode,
            )
            from winrt.windows.storage.streams import DataReader  # type: ignore

            watcher = BluetoothLEAdvertisementWatcher()
            watcher.scanning_mode = BluetoothLEScanningMode.PASSIVE

            def _on_rx(_sender, args) -> None:
                try:
                    if args.raw_signal_strength_in_d_bm < -75:
                        return
                    for md in args.advertisement.manufacturer_data:
                        if md.company_id != APPLE_COMPANY_ID:
                            continue
                        reader = DataReader.from_buffer(md.data)
                        raw = bytearray(md.data.length)
                        reader.read_bytes(raw)
                        self.ingest_airpods_advertisement(int(args.bluetooth_address), bytes(raw))
                        break
                except Exception:
                    pass

            watcher.add_received(_on_rx)
            watcher.start()
            self._ble_watcher = watcher
            self._ble_available = True
        except Exception:
            self._ble_available = False

    def stop(self) -> None:
        if self._ble_watcher is not None:
            try:
                self._ble_watcher.stop()
            except Exception:
                pass
            self._ble_watcher = None
        with self._lock:
            self._ble_cache.clear()
        self._last_pnp_battery.clear()

    def poll(self, _hid_snapshot: list[dict]) -> list[DeviceBattery]:
        self._try_start_optional_ble_watcher()

        # 1. 标准 Windows 蓝牙电量服务：查询全量在线蓝牙节点，并用蓝牙 HID Usage 补全未命名设备类型（避免键盘误判为 other）；
        #    仅放行“本次有电量”或“曾成功读到过电量但本次暂缺”的设备；从未读到过任何电量属性的蓝牙音箱不自动进入主列表。
        raw_results = refine_bluetooth_kinds_from_hid(
            query_windows_bluetooth_pnp_batteries(provider_name=self.name, include_unsupported=True),
            _hid_snapshot,
        )
        previous = self._last_pnp_battery
        self._last_pnp_battery = {}
        results: list[DeviceBattery] = []
        for dev in raw_results:
            last_ok = dev.last_success_ts or previous.get(dev.device_id)
            if last_ok is None:
                continue
            self._last_pnp_battery[dev.device_id] = last_ok
            if dev.percent is None:
                dev.last_success_ts = last_ok
                dev.support_status = STATUS_PROTOCOL
                if dev.kind not in (KIND_HEADSET, KIND_EARBUDS):
                    dev.online = False
                dev.stale = True
                dev.status_detail = "读取失败"
                dev.diagnostic = {"failure_reason": "read_failed"}
            results.append(dev)
        by_address = {d.device_id: idx for idx, d in enumerate(results)
                      if d.brand == "Apple" and d.kind in (KIND_HEADSET, KIND_EARBUDS)}

        # 2. 合并近期收到的 Apple AirPods Continuity 分体电量（优先覆盖单值 HFP 读数）
        now = time.time()
        with self._lock:
            expired = [k for k, (ts, _) in self._ble_cache.items() if now - ts > self._ble_stale_sec]
            for k in expired:
                del self._ble_cache[k]
            ble_items = [dev for _, dev in self._ble_cache.values()]

        for air in ble_items:
            mac = air.device_id.removeprefix("airpods:")
            matching_id = f"bt:{mac}"
            idx = by_address.get(matching_id)
            if idx is None:
                results.append(air)
            elif air.percent is not None:
                results[idx] = replace(air, device_id=matching_id)

        return results
