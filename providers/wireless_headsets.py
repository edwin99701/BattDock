"""多品牌无线耳机只读 HID 电量适配器（Razer Audio / Logitech Centurion / ASTRO / JBL Quantum / Audeze / EPOS / MCHOSE / FIFINE）。

协议参考说明（独立只读 Python 实现，绝不修改设备 EQ/灯光/固件）：
- 协议字段与报文规范参考自 MIT 许可开源项目 `qu1ncky/BatteryTray`，
  所有涉及的开源参考及许可证均记录于 `THIRD_PARTY_LICENSES.md`。
- 对于高频轮询易掉线的型号（如 Razer BlackShark V3）内置 300 秒防断连节流保护。
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Optional, TypeVar

import hid

from .base import (
    BatteryProvider,
    DeviceBattery,
    KIND_HEADSET,
    STATUS_PROTOCOL,
    build_hid_output_report,
    get_hid_input_report,
    get_hid_output_report_id,
    get_hid_report_lengths,
    hid_drain,
    make_cached_device,
    map_range,
    pad_report,
)

_T = TypeVar("_T")


def _xor_bytes(data: list[int] | bytes) -> int:
    res = 0
    for b in data:
        res ^= b & 0xFF
    return res


# ================= 1. Razer 无线耳机 (Report 02 / Feature 07 / Feature FF / Airoha Bridge) =================

RAZER_VID = 0x1532

# (pid): (key, name, proto, is_wired)
RAZER_HEADSETS: dict[int, tuple[str, str, str, bool]] = {
    0x0565: ("razer-blackshark-v2-hs", "Razer BlackShark V2 HyperSpeed", "report02_cnt", False),
    0x056E: ("razer-blackshark-v2-hs", "Razer BlackShark V2 HyperSpeed", "report02_cnt", True),
    0x0568: ("razer-kraken-v4-pro", "Razer Kraken V4 Pro", "report02", False),
    0x0567: ("razer-kraken-v4-pro", "Razer Kraken V4 Pro", "report02", True),
    0x056C: ("razer-kraken-v4", "Razer Kraken V4", "report02", False),
    0x0588: ("razer-kraken-kitty-v3-pro", "Razer Kraken Kitty V3 Pro", "report02", False),
    0x0587: ("razer-kraken-kitty-v3-pro", "Razer Kraken Kitty V3 Pro", "report02", True),
    0x057A: ("razer-blackshark-v3", "Razer BlackShark V3", "report02_v3", False),
    0x057D: ("razer-blackshark-v3-x", "Razer BlackShark V3 X HyperSpeed", "feat07", False),
    0x057C: ("razer-blackshark-v3-x", "Razer BlackShark V3 X HyperSpeed", "feat07", True),
    0x0528: ("razer-blackshark-v2-pro-2020", "Razer BlackShark V2 Pro (2020)", "featff", False),
    0x0555: ("razer-blackshark-v2-pro-2023", "Razer BlackShark V2 Pro (2023)", "bridge_02", False),
    0x053A: ("razer-barracuda-pro", "Razer Barracuda Pro", "bridge_01", False),
}


def build_razer_report02_frame(route: int, cmd: int, seq: int = 0) -> list[int]:
    frame = [0] * 64
    frame[0] = 0x02
    frame[2] = 0x60 | (seq & 0x1F)
    frame[6] = 0x04
    frame[9] = route & 0xFF
    frame[10] = cmd & 0xFF
    frame[62] = _xor_bytes(frame[:62])
    return frame


def parse_razer_report02_answer(reply: list[int] | bytes, request: list[int]) -> Optional[int]:
    d = list(reply)
    if len(d) < 64 or d[0] != 0x02 or d[2] != request[2] or d[10] != request[10] or d[11] != 0x01:
        return None
    if d[9] != request[9] and not (request[9] == 0x00 and d[9] == 0x80):
        return None
    x = _xor_bytes(d[1:62])
    if d[62] != x and d[62] != (x ^ d[0]):
        return None
    if d[1] == 0x02 and d[12] >= 1 and d[6] == 4 + d[12]:
        return int(d[13])
    return None


def build_razer_v3x_request(tx: int, cmd: int) -> list[int]:
    req = [0] * 64
    req[0] = 0x07
    req[2] = tx & 0xFF
    req[6] = 0x02
    req[7] = 0x07
    req[8] = cmd & 0xFF
    req[62] = _xor_bytes(req[3:61])
    return req


def parse_razer_v3x_reply(reply: list[int] | bytes, req: list[int]) -> Optional[int]:
    r = list(reply)
    if len(r) < 64 or r[0] != 0x07 or r[2] != req[2] or r[7] != req[7] or r[8] != req[8] or r[6] < 2:
        return None
    if r[62] != _xor_bytes(r[3:61]):
        return None
    return int(r[10]) if r[1] == 0x02 else None


def parse_razer_v2_pro_2020_reply(reply: list[int] | bytes) -> Optional[tuple[bool, Optional[int], bool, bool]]:
    """解析 BlackShark V2 Pro (2020) Feature 0xFF 回包 -> (online, percent, charging, full)。"""
    r = list(reply)
    if len(r) < 15 or r[:9] != [0xFF, 0x0F, 0x05, 0xFE, 0x12, 0x04, 0x1F, 0x08, 0x05]:
        return None
    if r[12] == 0 and r[13] == 0:
        return (False, None, False, False)
    power = r[11]
    charging = power == 0x09
    full = power == 0x06
    pct = int(r[14]) if (r[14] <= 100 and not charging) else None
    return (True, pct, charging, full)


def build_razer_bridge_frame(report_id: int, kind: int, body: list[int]) -> list[int]:
    at, seq = (5, 0x00) if report_id == 0x02 else (3, 0x08)
    frame = [0] * 64
    frame[0] = report_id
    frame[1] = 0x80
    frame[2] = 4 + len(body)
    frame[at : at + 4] = [0x50, 0x41, kind, seq]
    frame[at + 4 : at + 4 + len(body)] = body
    return frame


def parse_razer_bridge_value(reply: list[int] | bytes, report_id: int, val_id: int) -> Optional[int]:
    d = list(reply)
    at = 2 if report_id == 0x02 else 3
    if len(d) <= at + 13 or d[0] != report_id:
        return None
    if report_id != 0x02 and d[1] != 0x80:
        return None
    if d[at : at + 2] == [0x50, 0x49] and d[at + 10] == val_id and d[at + 11] == 0x01 and d[at + 12] >= 1:
        return int(d[at + 13])
    return None


# ================= 2. Logitech Centurion & ASTRO A50 无线耳机 =================

CENTURION_SW_ID = 0x06
CENTURION_HEADSETS: dict[int, tuple[str, str, tuple[int, ...], bool]] = {
    # pid: (key, name, prefix, is_wired)
    0x0AF7: ("logitech-g-pro-x-2", "Logitech G Pro X 2 Lightspeed", (0x51,), False),
    0x0B18: ("logitech-g522", "Logitech G522 Lightspeed", (0x50, 0x23), False),
    0x0B45: ("logitech-g-pro-x-3", "Logitech G Pro X 3 Lightspeed", (0x50, 0x23), False),
    0x0B35: ("astro-a20-x", "ASTRO A20 X", (0x50, 0x23), False),
    0x0B2E: ("astro-a20-x", "ASTRO A20 X", (0x50, 0x23), True),
}


def build_centurion_frame(prefix: tuple[int, ...], payload: list[int]) -> list[int]:
    return pad_report(64, list(prefix) + [len(payload) + 1, 0x00] + payload)


def parse_centurion_payload(prefix: tuple[int, ...], report: list[int] | bytes) -> Optional[list[int]]:
    r = list(report)
    plen = len(prefix)
    if len(r) < plen + 2 or tuple(r[:plen]) != prefix:
        return None
    length, flags = r[plen], r[plen + 1]
    if flags != 0x00 or length < 2 or len(r) < plen + 2 + (length - 1):
        return None
    return r[plen + 2 : plen + 2 + (length - 1)]


def parse_centurion_battery(params: list[int]) -> Optional[tuple[int, bool, bool]]:
    if len(params) < 3 or params[0] > 100:
        return None
    pct, power = int(params[0]), int(params[2])
    return (pct, power in (1, 2), power == 3)


def parse_astro_a50_gen5_reply(raw: list[int] | bytes) -> Optional[tuple[int, bool]]:
    r = list(raw)
    if len(r) > 8 and r[0] == 0x02 and r[1] == 0x0C and r[4] == 0x06 and r[6] <= 100:
        return (int(r[6]), r[8] != 0)
    return None


def parse_astro_a50_gen4_battery(raw: list[int] | bytes) -> Optional[tuple[int, bool]]:
    r = list(raw)
    if len(r) >= 4 and r[0] == 0x02 and r[1] == 0x02 and r[2] >= 1:
        b = int(r[3])
        pct = b & 0x7F
        if pct <= 100:
            return (pct, bool(b & 0x80))
    return None


# ================= 3. JBL Quantum / EPOS / Airoha RACE / MCHOSE / FIFINE 无线耳机 =================

JBL_INFO_MODELS: dict[int, tuple[str, str, bool]] = {
    0x2125: ("jbl-quantum-650", "JBL Quantum 650 Wireless", False),
    0x2126: ("jbl-quantum-650", "JBL Quantum 650 Wireless", True),
    0x213B: ("jbl-quantum-650x", "JBL Quantum 650X Wireless", False),
    0x213D: ("jbl-quantum-650x", "JBL Quantum 650X Wireless", True),
    0x2127: ("jbl-quantum-950", "JBL Quantum 950 Wireless", False),
    0x2128: ("jbl-quantum-950", "JBL Quantum 950 Wireless", True),
    0x213E: ("jbl-quantum-950x", "JBL Quantum 950X Wireless", False),
    0x2140: ("jbl-quantum-950x", "JBL Quantum 950X Wireless", True),
    0x218D: ("jbl-quantum-520", "JBL Quantum 520 Wireless", False),
    0x218E: ("jbl-quantum-520", "JBL Quantum 520 Wireless", True),
    0x21A7: ("jbl-quantum-520x", "JBL Quantum 520X Wireless", False),
    0x21A9: ("jbl-quantum-520x", "JBL Quantum 520X Wireless", True),
    0x219A: ("jbl-quantum-850", "JBL Quantum 850 Wireless", False),
    0x219B: ("jbl-quantum-850", "JBL Quantum 850 Wireless", True),
}

JBL_LEGACY_MODELS: dict[int, tuple[str, str, int]] = {
    0x206B: ("jbl-quantum-350", "JBL Quantum 350 Wireless", 3),
    0x2115: ("jbl-quantum-360", "JBL Quantum 360 Wireless", 5),
    0x205C: ("jbl-quantum-610", "JBL Quantum 610 Wireless", 5),
    0x2069: ("jbl-quantum-810", "JBL Quantum 810 Wireless", -1),
    0x2088: ("jbl-quantum-910", "JBL Quantum 910 Wireless", -1),
}

JBL_INFO_REQUEST = [0x88, 0x00, 0xDD, 0x01, 0x00, 0x01, 0x00, 0x02, 0x00, 0x0D, 0x00]


def parse_jbl_info_reply(raw: list[int] | bytes) -> Optional[tuple[int, bool]]:
    d = list(raw)
    if len(d) < 16 or d[:6] != [0x86, 0x00, 0xDD, 0x01, 0x00, 0x01]:
        return None
    if (d[10] & 0x80) != 0 or d[11:13] != [0x0D, 0x00] or d[13:15] == [0x00, 0x00]:
        return None
    level = d[15] & 0x7F
    if level <= 100:
        return (int(level), bool(d[15] & 0x80))
    return None


def epos_crc8(payload: bytes | list[int]) -> int:
    crc = 0xFF
    for byte in payload:
        crc ^= byte & 0xFF
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if (crc & 0x80) else (crc << 1) & 0xFF
    return crc


def build_epos_request(target: int, group: int, cmd: int) -> list[int]:
    payload = [group & 0xFF, (group >> 8) & 0xFF, cmd & 0xFF, (cmd >> 8) & 0xFF]
    header_words = [0x0001, 0x0004, target & 0xFFFF, len(payload), epos_crc8(payload)]
    pkt = [0x01, 0xEB, 0xFE]
    for w in header_words:
        pkt.extend([w & 0xFF, (w >> 8) & 0xFF])
    pkt.extend(payload)
    return pad_report(107, pkt)


def parse_epos_reply(raw: list[int] | bytes, expected_target: int, group: int, cmd: int) -> Optional[list[int]]:
    d = list(raw)
    if len(d) < 17 or d[:3] != [0x01, 0xEB, 0xFE]:
        return None
    w = lambda idx: d[idx] | (d[idx + 1] << 8)
    kind, target, length, crc = w(5), w(7), w(9), w(11)
    if kind != 0x0004 or length < 4 or (length % 2) != 0 or len(d) < 13 + length:
        return None
    payload = d[13 : 13 + length]
    if crc != epos_crc8(payload):
        return None
    words = [payload[i] | (payload[i + 1] << 8) for i in range(0, length, 2)]
    if words[0] != group or words[1] != cmd:
        return None
    if target == expected_target - 1:
        return words[2:]
    if expected_target == 0x0005 and target == 0x0001:
        return []  # 耳机离线
    return None


def parse_race_battery_reply(raw: list[int] | bytes) -> Optional[int]:
    """解析 Airoha RACE (Audeze Maxwell / AKG N9 / Skullcandy PLYR) Input Report 0x07 电量 -> percent。"""
    d = list(raw)
    if len(d) >= 13 and d[0] == 0x00 and d[1] == 0x07:
        d = d[1:]
    if len(d) < 12 or d[0] != 0x07:
        return None
    n = int(d[1])
    if n < 9 or len(d) < 3 + n:
        return None
    stream = d[3 : 3 + n]
    for i in range(len(stream) - 8):
        if stream[i] == 0x05 and stream[i + 1] == 0x5D and stream[i + 4] == 0xD6 and stream[i + 5] == 0x0C:
            status, _role, pct = stream[i + 6], stream[i + 7], stream[i + 8]
            if status == 0x00 and 0 <= pct <= 100:
                return int(pct)
    return None


def parse_cmedia_5565_reply(raw: list[int] | bytes, allow_zero_charge: bool = False) -> Optional[tuple[bool, Optional[int], bool, bool]]:
    """解析 MCHOSE X9 / V9 Pro / FIFINE HT6 `55 65 <level> <status>` 回包 -> (online, percent, charging, full)。"""
    r = list(raw)
    if not r or not any(r):
        return None
    off = 1 if (len(r) >= 5 and r[0] == 0x00 and r[1] == 0x55 and r[2] == 0x65) else 0
    if len(r) < off + 4 or r[off] != 0x55 or r[off + 1] != 0x65:
        return None
    lvl, status = int(r[off + 2]), int(r[off + 3])
    if status == 0x1A:
        return (False, None, False, False)
    if status == 0x02:
        chg, full = False, False
    elif status == 0x03 or (allow_zero_charge and status == 0x00):
        chg, full = True, False
    elif status == 0x04:
        chg, full = False, True
    else:
        return None
    return (True, lvl if lvl <= 100 else None, chg, full)


def parse_mchose_v9_pro_2_reply(raw: list[int] | bytes) -> Optional[tuple[bool, Optional[int], bool]]:
    """解析 MCHOSE V9 Pro 2 (MC 协议 55 AA 01) 电量回包/通知 -> (online, percent, charging)。"""
    d = list(raw)
    if not d or not any(d):
        return None
    if len(d) >= 11 and d[0] == 0x00 and d[1] == 0x55 and d[2] == 0xAA:
        d = d[1:]
    if len(d) < 10 or d[0] != 0x55 or d[1] != 0xAA or d[2] != 0x01 or d[5] != 0x00:
        return None
    if (d[6], d[7]) not in ((0x01, 0x0B), (0x04, 0x22)):
        return None
    length = int(d[4])
    if length < 3 or 7 + length >= len(d):
        return None
    check = _xor_bytes(d[3 : 7 + length]) if d[3] == 0x01 else 0
    if d[7 + length] != check:
        return None
    if d[8] == 0:
        return (False, None, False)
    level = d[9] & 0x7F
    if level <= 100:
        return (True, int(level), bool(d[9] & 0x80))
    return None


def parse_alienware_aw920h_reply(raw: list[int] | bytes) -> Optional[tuple[bool, Optional[int], bool]]:
    """解析 Alienware AW920H Report 0x07 电量帧（含 XOR 校验）-> (online, percent, charging)。"""
    d = list(raw)
    if len(d) < 14 or d[:4] != [0x07, 0xC0, 0x0A, 0x09] or d[6] == 0:
        return None
    if _xor_bytes(d[3:13]) != d[13]:
        return None
    if d[5] == 0:
        return (False, None, False)
    lvl = int(d[11] if d[8] == 1 else d[6])
    if lvl <= 100:
        return (True, lvl, d[7] == 1)
    return None


def parse_poly_bt600_reply(raw: list[int] | bytes) -> Optional[tuple[int, bool]]:
    """解析 Poly Voyager GET 0A/1A 电量回包 -> (percent, charging)。"""
    d = list(raw)
    if len(d) < 14 or d[:4] != [0x07, 0x01, 0x01, 0x10] or d[5] != 0x02 or d[8:11] != [0x03, 0x0A, 0x1A]:
        return None
    level, levels = int(d[11]), int(d[12])
    if levels >= 2 and level < levels:
        return (map_range(level, 0, levels - 1), d[13] != 0)
    return None


def parse_edifier_halo_space_reply(raw: list[int] | bytes) -> Optional[int]:
    """MoFeng2223/BrimDeck src/BrimDeck.Core/Brands/Edifier.cs 的 D0 只读电量响应。"""
    if len(raw) < 8 or bytes(raw[:6]) != b"\x2F\xBB\xEC\xD0\x00\x01":
        return None
    if sum(raw[1:7]) & 0xFF != raw[7]:
        return None
    percent = raw[6] ^ 0xA5
    return percent if 1 <= percent <= 100 else None


def parse_jabra_gn_battery(raw: list[int] | bytes, expected_from: int, seq: int) -> Optional[tuple[Optional[int], bool]]:
    """解析 Jabra GN 协议 Report 0x05 GET 12/02 回包 -> (percent, charging)。"""
    d = list(raw)
    if len(d) < 9 or d[0] != 0x05 or d[1] != 0x00 or d[3] != (seq & 0xFF) or (d[4] >> 6) != 3:
        return None
    if d[5] == 0xFE or d[2] != expected_from or d[5] != 0x12 or d[6] != 0x02:
        return None
    length = d[4] & 0x3F
    if length < 8 or len(d) < 1 + length:
        return None
    flags, pct = int(d[7]), int(d[8])
    return (pct if pct <= 100 else None, bool(flags & 0x01))


def parse_fractal_scape_reply(raw: list[int] | bytes) -> Optional[tuple[int, bool]]:
    """解析 Fractal Design Scape 耳机状态回包 -> (percent, charging)。"""
    d = list(raw)
    if len(d) >= 24 and d[:3] == [0x02, 0xF1, 0x21] and d[15] <= 100:
        return (int(d[15]), d[23] == 1)
    return None


def parse_moondrop_gm01_reply(raw: list[int] | bytes) -> Optional[int]:
    """解析 MOONDROP 水月雨 GM01 Pro 电量回包 -> percent。"""
    d = list(raw)
    if len(d) >= 10 and d[:3] == [0x4B, 0x80, 0x27] and d[3] >= 6 and d[8] != 0 and d[9] <= 100:
        return int(d[9])
    return None


def parse_sony_pulse3d_report(raw: list[int] | bytes) -> Optional[tuple[bool, Optional[int], bool]]:
    """解析 Sony PULSE 3D 异步状态报告 0xB0 -> (connected, percent, charging)。"""
    r = list(raw)
    if len(r) < 8 or r[0] != 0xB0:
        return None
    connected = bool(r[4] & 0x08)
    if r[3] == 0x80:
        return (connected, None, True)
    if r[3] <= 100:
        return (connected, int(r[3]), False)
    return (connected, None, False)


JABRA_HEADSETS: dict[int, tuple[str, str, int, int]] = {
    0x24C7: ("jabra-link-380", "Jabra Headset (Link 380)", 0x0001, 0x04),
    0x24C8: ("jabra-link-380", "Jabra Headset (Link 380)", 0x0001, 0x04),
    0x24C9: ("jabra-link-380", "Jabra Headset (Link 380)", 0x0001, 0x04),
    0x24CA: ("jabra-link-380", "Jabra Headset (Link 380)", 0x0001, 0x04),
    0x2E50: ("jabra-link-390", "Jabra Headset (Link 390)", 0x0005, 0x04),
    0x2E51: ("jabra-link-390", "Jabra Headset (Link 390)", 0x0005, 0x04),
    0x2E56: ("jabra-link-390", "Jabra Headset (Link 390)", 0x0005, 0x04),
    0x2E57: ("jabra-link-390", "Jabra Headset (Link 390)", 0x0005, 0x04),
    0x2517: ("jabra-evolve2-65-flex", "Jabra Evolve2 65 Flex", 0x0001, 0x08),
    0x2518: ("jabra-evolve2-65-flex", "Jabra Evolve2 65 Flex", 0x0001, 0x08),
    0x2519: ("jabra-evolve2-65-flex", "Jabra Evolve2 65 Flex", 0x0001, 0x08),
    0x2546: ("jabra-evolve3-75", "Jabra Evolve3 75", 0x0005, 0x08),
    0x2547: ("jabra-evolve3-75", "Jabra Evolve3 75", 0x0005, 0x08),
    0x2548: ("jabra-evolve3-75", "Jabra Evolve3 75", 0x0005, 0x08),
}


CMEDIA_5565_HEADSETS: dict[tuple[int, int], tuple[str, str, str, int, bool]] = {
    # (vid, pid): (key, name, brand, req_usage_page or 0, allow_zero_charge)
    (0x3837, 0x6045): ("mchose-x9", "MCHOSE X9", "MCHOSE", 0xFF90, False),
    (0x3142, 0x00C3): ("fifine-ht6", "FIFINE HT6", "FIFINE", 0xFF90, False),
    (0x291D, 0x385D): ("mchose-v9-pro", "MCHOSE V9 Pro", "MCHOSE", 0, True),
    # wushuai0802/myfinder-device-battery engine/upstream-protocols.md 的 Turbo+ 抓包。
    (0x3837, 0x600A): ("mchose-v9-turbo-plus", "MCHOSE V9 Turbo+", "MCHOSE", 0xFF90, True),
}
MCHOSE_V9_TURBO_PLUS = (0x3837, 0x600A)

AIROHA_RACE_HEADSETS: dict[tuple[int, int], tuple[str, str, str, bool]] = {
    # (vid, pid): (key, name, brand, is_wired)
    (0x3329, 0x4B19): ("audeze-maxwell", "Audeze Maxwell", "Audeze", False),
    (0x3329, 0x4B18): ("audeze-maxwell", "Audeze Maxwell", "Audeze", False),
    (0x3329, 0x4B1A): ("audeze-maxwell", "Audeze Maxwell", "Audeze", True),
    (0x3329, 0x4B1E): ("audeze-maxwell", "Audeze Maxwell", "Audeze", True),
    (0x3329, 0x4B29): ("audeze-maxwell-2", "Audeze Maxwell 2", "Audeze", False),
    (0x3329, 0x4B28): ("audeze-maxwell-2", "Audeze Maxwell 2", "Audeze", False),
    (0x3329, 0x4BA9): ("audeze-maxwell-2-anc", "Audeze Maxwell 2 ANC", "Audeze", False),
    (0x0ECB, 0x20D9): ("akg-n9-hybrid", "AKG N9 Hybrid", "AKG", False),
    (0x34F0, 0x3210): ("skullcandy-plyr", "Skullcandy PLYR", "Skullcandy", False),
    (0x34F0, 0x5310): ("skullcandy-crusher-plyr-720", "Skullcandy Crusher PLYR 720", "Skullcandy", False),
}

# Sapd/HeadsetControl：lib/device.hpp 的 VID，lib/devices/audeze_maxwell.hpp 与
# lib/devices/audeze_maxwell2.hpp 的 PID/集合，lib/devices/audeze_maxwell_device.hpp 的报告。
AIROHA_RACE_EXACT_INTERFACES = {
    (0x3329, 0x4B1E): 0,
    (0x3329, 0x4BA9): 5,
}

MCHOSE_GENERIC_HEADSET_VIDS = {0x3837, 0x291D}

# 已知迈从鼠标与键盘 PID（严格排除，绝不误入耳机通用探测）
MCHOSE_NON_HEADSET_VPS: set[tuple[int, int]] = {
    (0x3837, 0x4018),  # A7 V2 Pro
    (0x3837, 0x4023),  # A7 V2 Pro+
    (0x3837, 0x4019),  # A7 V2 Ultra
    (0x3837, 0x4021),  # A7 V2 Ultra+
    (0x3837, 0x100A),  # A7 V2 1K Dongle
    (0x3837, 0x100B),  # A7 V2 8K Dongle
    (0x3837, 0x1015),  # K87 V3 Keyboard
    (0x3837, 0x6008),  # V9 Turbo+ 旁的灯光设备，见 MyFinder 抓包
}

# Sapd/HeadsetControl lib/devices/plantronics_bt700.hpp 的报告与集合。
POLY_BT700 = 0x02E6

_MCHOSE_CMD_CMEDIA = [0x55, 0x65, 0x01]
_MCHOSE_CMD_MC = [0x55, 0xAA, 0x01, 0x00, 0x01, 0x00, 0x01, 0x0B]
_AIROHA_RACE_CMD = [0x06, 0x07, 0x80, 0x05, 0x5A, 0x03, 0x00, 0xD6, 0x0C, 0x00]


def collect_hid_mouse_keyboard_vps(hid_snapshot: list[dict]) -> set[tuple[int, int]]:
    """收集快照中暴露了标准鼠标(0x01:0x02)或键盘(0x01:0x06)输入集合的 (vid, pid)。"""
    out: set[tuple[int, int]] = set()
    for d in hid_snapshot:
        if int(d.get("usage_page", 0)) == 0x0001 and int(d.get("usage", 0)) in (0x0002, 0x0006):
            vid = int(d.get("vendor_id", 0))
            pid = int(d.get("product_id", 0))
            if vid and pid:
                out.add((vid, pid))
    return out


def is_safe_mchose_headset_candidate(
    entry: dict,
    mouse_kb_vps: set[tuple[int, int]],
    in_len: int = 64,
    out_len: int = 64,
) -> bool:
    """校验某 HID 集合是否允许进入迈从耳机受控通用探测（严禁触碰鼠键标准输入集合 0x01）。"""
    vid = int(entry.get("vendor_id", 0))
    pid = int(entry.get("product_id", 0))
    up = int(entry.get("usage_page", 0))
    if vid not in MCHOSE_GENERIC_HEADSET_VIDS or pid == 0:
        return False
    if (vid, pid) in MCHOSE_NON_HEADSET_VPS or (vid, pid) in mouse_kb_vps:
        return False
    # 硬护栏：仅允许 Vendor-Defined (>= 0xFF00) 双向集合，绝不向 0x0001 等标准输入集合发探针
    if up < 0xFF00:
        return False
    if in_len <= 0 or out_len <= 0 or out_len > 65:
        return False
    prod_low = str(entry.get("product_string") or "").strip().lower()
    if any(kw in prod_low for kw in ("mouse", "keyboard", "鼠标", "键盘")):
        return False
    return True


def _write_hid_with_rid_fallback(
    dev: hid.device,
    payload: list[int],
    out_len: int,
    output_report_id: Optional[int],
) -> bool:
    """按 output_report_id 写入只读查询帧；当无描述符信息且首次写入失败时回退一次前导 0x00 补齐。"""
    primary = build_hid_output_report(payload, out_len, output_report_id)
    try:
        if dev.write(primary) > 0:
            return True
    except OSError:
        pass
    if output_report_id is None and payload:
        alt_needs_zero = primary[0] != 0x00
        alt = build_hid_output_report(payload, out_len, 0 if alt_needs_zero else int(payload[0]))
        if alt != primary:
            try:
                return dev.write(alt) > 0
            except OSError:
                return False
    return False


def _read_hid_frames(
    dev: hid.device,
    read_len: int,
    parse_fn: Callable[[list[int]], Optional[_T]],
    *,
    max_frames: int = 16,
    timeout_ms: int = 420,
    per_read_ms: int = 90,
) -> Optional[_T]:
    """在总时间预算内读取最多 max_frames 帧，自动跳过全零空包与无关通知帧，直到命中有效解析结果。"""
    rlen = max(16, int(read_len))
    deadline = time.monotonic() + max(0.05, timeout_ms / 1000.0)
    empty_timeouts = 0
    for _ in range(max_frames):
        rem_ms = int((deadline - time.monotonic()) * 1000.0)
        if rem_ms <= 0:
            break
        raw = dev.read(rlen, min(per_read_ms, max(20, rem_ms)))
        if not raw:
            empty_timeouts += 1
            if empty_timeouts >= 2:
                break
            continue
        empty_timeouts = 0
        if not any(raw):
            # 过滤全零空包，继续读取后续有效帧
            continue
        parsed = parse_fn(list(raw))
        if parsed is not None:
            return parsed
    return None


class WirelessHeadsetsProvider(BatteryProvider):
    """多品牌无线耳机统一只读适配器（Razer / Logitech Centurion / ASTRO / JBL / Audeze / AKG / EPOS / MCHOSE / FIFINE / Sony PULSE 3D）。"""

    name = "wireless_headsets"
    brand = "Wireless Headsets"

    def __init__(self) -> None:
        self._seq: int = 1
        self._v3_cache: Optional[tuple[float, DeviceBattery]] = None
        # 迈从通用探测已验证缓存: (vid, pid) -> (path, proto, display_name)
        self._mchose_proven: dict[tuple[int, int], tuple[bytes, str, str]] = {}
        # Sony PULSE 3D 常驻只读异步监听句柄（退出/拔出/异常/休眠唤醒均彻底释放）
        self._pulse3d_lock = threading.Lock()
        self._pulse3d_dev: Optional[hid.device] = None
        self._pulse3d_path: Optional[bytes] = None
        self._pulse3d_last: Optional[tuple[bool, Optional[int], bool, float]] = None

    def _close_pulse3d_handle(self, *, clear_cache: bool = False) -> None:
        with self._pulse3d_lock:
            dev = self._pulse3d_dev
            self._pulse3d_dev = None
            self._pulse3d_path = None
            if clear_cache:
                self._pulse3d_last = None
        if dev is not None:
            try:
                dev.close()
            except Exception:
                pass

    def stop(self) -> None:
        self._close_pulse3d_handle(clear_cache=True)

    def on_device_change(self) -> None:
        self._v3_cache = None
        self._mchose_proven.clear()
        self._close_pulse3d_handle(clear_cache=True)

    def on_power_resume(self) -> None:
        self._v3_cache = None
        self._close_pulse3d_handle(clear_cache=True)

    def __del__(self) -> None:
        try:
            self._close_pulse3d_handle(clear_cache=True)
        except Exception:
            pass

    def _next_seq(self) -> int:
        self._seq = (self._seq + 1) & 0xFF
        return self._seq

    def _poll_razer_headsets(self, hid_snapshot: list[dict], now_mono: float, force: bool = False) -> list[DeviceBattery]:
        out: list[DeviceBattery] = []
        grouped: dict[int, list[dict]] = {}
        for d in hid_snapshot:
            if int(d.get("vendor_id", 0)) != RAZER_VID:
                continue
            pid = int(d.get("product_id", 0))
            if pid not in RAZER_HEADSETS or not d.get("path"):
                continue
            key, name, proto, is_wired = RAZER_HEADSETS[pid]
            up = int(d.get("usage_page", 0))
            u = int(d.get("usage", 0))
            in_len, out_len, feat_len = get_hid_report_lengths(d["path"])
            if proto.startswith("report02"):
                if up not in (0xFF14, 0xFF00) or u != 0x0001 or in_len != 64 or out_len != 64:
                    continue
            elif proto == "feat07":
                if up < 0xFF00 or feat_len != 64:
                    continue
            elif proto == "featff":
                if up != 0xFF00 or u != 0x0001 or feat_len != 64:
                    continue
            elif proto.startswith("bridge_"):
                if up != 0xFF00 or in_len != 64 or out_len != 64:
                    continue
            grouped.setdefault(pid, []).append(d)

        if 0x057A not in grouped:
            self._v3_cache = None

        for pid, colls in grouped.items():
            key, name, proto, is_wired = RAZER_HEADSETS[pid]
            # BlackShark V3 高频轮询会断连，常规轮询 5 分钟节流（充电时 60 秒 / 离线 60 秒）；手动刷新/热插拔 force=True 立即穿透
            if proto == "report02_v3" and not force and self._v3_cache is not None:
                ts_c, dev_c = self._v3_cache
                wait_s = 60.0 if (not dev_c.online or dev_c.charging) else 300.0
                if (now_mono - ts_c) < wait_s:
                    out.append(
                        make_cached_device(
                            dev_c,
                            connected=True,
                            online=dev_c.online,
                            asleep=dev_c.asleep,
                            stale=not dev_c.online,
                            failure_reason="throttled",
                            preserve_charging=True,
                        )
                    )
                    continue

            online, pct, chg, full = False, None, False, False
            for d in colls:
                path = d["path"]
                dev = hid.device()
                try:
                    dev.open_path(path)
                    if proto.startswith("report02"):
                        hid_drain(dev, 64, 4, 5)
                        route = 0x00 if is_wired else 0x80
                        counting = proto == "report02_cnt"
                        if proto == "report02_v3":
                            for wake_cmd in (0x02, 0x2A):
                                dev.write(build_razer_report02_frame(0x00, wake_cmd, 0))
                                time.sleep(0.005)
                        req_bat = build_razer_report02_frame(route, 0x21, self._next_seq() if counting else 0)
                        dev.write(req_bat)
                        lvl = _read_hid_frames(
                            dev,
                            64,
                            lambda raw, rb=req_bat: parse_razer_report02_answer(raw, rb),
                            max_frames=12,
                            timeout_ms=420,
                        )
                        if lvl is not None and lvl <= 100:
                            online, pct = True, lvl
                            req_chg = build_razer_report02_frame(route, 0x2A, self._next_seq() if counting else 0)
                            dev.write(req_chg)
                            cval = _read_hid_frames(
                                dev,
                                64,
                                lambda raw, rc=req_chg: parse_razer_report02_answer(raw, rc),
                                max_frames=8,
                                timeout_ms=320,
                            )
                            if cval is not None:
                                chg = cval not in (0, 0xFF)
                    elif proto == "feat07":
                        for cmd, target_slot in ((0x80, "bat"), (0x84, "chg")):
                            if target_slot == "chg" and not online:
                                break
                            req = build_razer_v3x_request(self._next_seq(), cmd)
                            if dev.send_feature_report(req) >= 64:
                                time.sleep(0.06)
                                rep = dev.get_feature_report(0x07, 64)
                                val = parse_razer_v3x_reply(rep, req) if rep else None
                                if target_slot == "bat" and val is not None and 1 <= val <= 100:
                                    online, pct = True, val
                                elif target_slot == "chg" and val is not None:
                                    chg = val == 1
                    elif proto == "featff":
                        req = pad_report(64, [0xFF, 0x0A, 0x00, 0xFD, 0x04, 0x12, 0xF1, 0x02, 0x05])
                        if dev.send_feature_report(req) >= 9:
                            for _ in range(3):
                                time.sleep(0.1)
                                rep = dev.get_feature_report(0xFF, 64)
                                parsed = parse_razer_v2_pro_2020_reply(rep) if rep else None
                                if parsed is not None:
                                    online, pct, chg, full = parsed
                                    break
                    elif proto.startswith("bridge_"):
                        rid = 0x02 if proto == "bridge_02" else 0x01
                        hid_drain(dev, 64, 4, 5)
                        try:
                            dev.write(build_razer_bridge_frame(rid, 0x0E, [0x02, 0xE1, 0x01]))
                            time.sleep(0.04)
                            dev.write(build_razer_bridge_frame(rid, 0x08, [0x03, 0x21, 0x00, 0x00]))
                            val = _read_hid_frames(
                                dev,
                                64,
                                lambda raw, r_id=rid: parse_razer_bridge_value(raw, r_id, 0x21),
                                max_frames=10,
                                timeout_ms=360,
                            )
                            if val is not None and val <= 100:
                                online, pct = True, val
                            if online:
                                dev.write(build_razer_bridge_frame(rid, 0x08, [0x03, 0x2A, 0x00, 0x00]))
                                cval = _read_hid_frames(
                                    dev,
                                    64,
                                    lambda raw, r_id=rid: parse_razer_bridge_value(raw, r_id, 0x2A),
                                    max_frames=8,
                                    timeout_ms=260,
                                )
                                if cval is not None:
                                    chg = cval != 0
                        finally:
                            try:
                                dev.write(build_razer_bridge_frame(rid, 0x0E, [0x02, 0xE1, 0x00]))
                            except OSError:
                                pass
                except OSError:
                    pass
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass
                if online:
                    break

            now_ts = time.time()
            item = DeviceBattery(
                device_id=f"headset:{key}",
                name=name,
                brand="Razer",
                kind=KIND_HEADSET,
                connection_mode="有线" if (is_wired or chg) else "2.4G",
                vid=RAZER_VID,
                pid=pid,
                connected=True,
                online=online,
                asleep=not online,
                percent=pct,
                charging=chg and not full,
                full=full or (chg and pct == 100),
                support_status=STATUS_PROTOCOL,
                status_detail="" if online else "耳机离线或休眠",
                provider_name=self.name,
                timestamp=now_ts,
                last_success_ts=now_ts if online else None,
                from_cache=False,
                stale=not online,
            )
            if proto == "report02_v3":
                self._v3_cache = (now_mono, item)
            out.append(item)
        return out

    def _poll_centurion_and_astro(self, hid_snapshot: list[dict]) -> list[DeviceBattery]:
        out: list[DeviceBattery] = []
        seen: set[tuple[int, int]] = set()
        for d in hid_snapshot:
            vid = int(d.get("vendor_id", 0))
            pid = int(d.get("product_id", 0))
            path = d.get("path")
            if not path or (vid, pid) in seen:
                continue
            up = int(d.get("usage_page", 0))
            u = int(d.get("usage", 0))

            # 1. Logitech Centurion (G PRO X 2 / G522 / G PRO X 3 / ASTRO A20 X)
            if vid == 0x046D and pid in CENTURION_HEADSETS and up == 0xFFA0 and u == 0x0001:
                seen.add((vid, pid))
                key, name, prefix, is_wired = CENTURION_HEADSETS[pid]
                brand = "ASTRO" if key.startswith("astro-") else "Logitech"
                online, pct, chg, full = False, None, False, False
                dev = hid.device()
                try:
                    dev.open_path(path)
                    hid_drain(dev, 64, 4, 5)

                    def _ask_direct(feat: int, func: int, params: list[int]) -> Optional[list[int]]:
                        dev.write(build_centurion_frame(prefix, [feat, func | CENTURION_SW_ID] + params))
                        for _ in range(12):
                            raw = dev.read(64, 180)
                            if not raw:
                                break
                            pl = parse_centurion_payload(prefix, raw)
                            if pl and len(pl) >= 2 and pl[0] == feat and pl[1] == (func | CENTURION_SW_ID):
                                return pl[2:]
                            if pl and len(pl) >= 3 and pl[0] == 0xFF and pl[1] == feat:
                                return None
                        return None

                    if is_wired:
                        bfeat = _ask_direct(0x00, 0x00, [0x01, 0x04])
                        if bfeat and bfeat[0] != 0:
                            bres = _ask_direct(bfeat[0], 0x00, [])
                            parsed = parse_centurion_battery(bres) if bres else None
                            if parsed:
                                pct, chg, full = parsed
                                online = True
                    else:
                        br = _ask_direct(0x00, 0x00, [0x00, 0x03])
                        if br and br[0] != 0:
                            bridge = br[0]

                            def _ask_bridged(feat: int, func: int, params: list[int]) -> Optional[list[int]]:
                                size = len(params) + 3
                                msg = [bridge, 0x10 | CENTURION_SW_ID, 0x00, size, 0x00, feat, func | CENTURION_SW_ID] + params
                                dev.write(build_centurion_frame(prefix, msg))
                                for _ in range(14):
                                    raw = dev.read(64, 200)
                                    if not raw:
                                        break
                                    pl = parse_centurion_payload(prefix, raw)
                                    if not pl or len(pl) < 4:
                                        continue
                                    if pl[0] == 0xFF and pl[1] == bridge:
                                        return None
                                    if pl[0] == bridge and pl[1] == 0x10 and pl[2] == 0x00:
                                        sz = pl[3]
                                        inner = pl[4 : 4 + sz]
                                        if len(inner) >= 3 and inner[0] == 0x00 and inner[1] == feat and inner[2] == (func | CENTURION_SW_ID):
                                            return inner[3:]
                                        if len(inner) >= 4 and inner[0] == 0x00 and inner[1] == 0xFF:
                                            return None
                                return None

                            bf = _ask_bridged(0x00, 0x00, [0x01, 0x04])
                            if bf and bf[0] != 0:
                                bres = _ask_bridged(bf[0], 0x00, [])
                                parsed = parse_centurion_battery(bres) if bres else None
                                if parsed:
                                    pct, chg, full = parsed
                                    online = True
                except OSError:
                    pass
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass

                out.append(
                    DeviceBattery(
                        device_id=f"headset:{key}",
                        name=name,
                        brand=brand,
                        kind=KIND_HEADSET,
                        connection_mode="有线" if (is_wired or chg) else "2.4G",
                        vid=vid,
                        pid=pid,
                        connected=True,
                        online=online,
                        asleep=not online,
                        percent=pct,
                        charging=chg and not full,
                        full=full,
                        support_status=STATUS_PROTOCOL,
                        status_detail="" if online else "耳机离线或休眠",
                        provider_name=self.name,
                    )
                )

            # 2. ASTRO A50 Gen 5 / A50 X (046D:0B1C / 0B0B) & A50 Gen 4 (9886:002C)
            elif ((vid == 0x046D and pid in (0x0B1C, 0x0B0B)) or (vid == 0x9886 and pid == 0x002C)) and up == 0xFF32 and u == 0x0074:
                seen.add((vid, pid))
                is_gen4 = vid == 0x9886
                online, pct, chg = False, None, False
                dev = hid.device()
                try:
                    dev.open_path(path)
                    hid_drain(dev, 64, 4, 5)
                    if is_gen4:
                        dev.write(pad_report(64, [0x02, 0x54]))
                        st_raw = dev.read(64, 250)
                        if st_raw and len(st_raw) >= 4 and st_raw[0] == 0x02 and st_raw[1] == 0x02 and (st_raw[3] & 0x03):
                            dev.write(pad_report(64, [0x02, 0x7C]))
                            b_raw = dev.read(64, 250)
                            parsed = parse_astro_a50_gen4_battery(b_raw) if b_raw else None
                            if parsed:
                                online, (pct, chg) = True, parsed
                    else:
                        dev.write(pad_report(64, [0x02, 0x0C, 0x03, 0x00, 0x06, 0x0C]))
                        for _ in range(8):
                            raw = dev.read(64, 200)
                            if not raw:
                                break
                            parsed = parse_astro_a50_gen5_reply(raw)
                            if parsed:
                                online, (pct, chg) = True, parsed
                                break
                except OSError:
                    pass
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass

                out.append(
                    DeviceBattery(
                        device_id="headset:astro-a50-gen4" if is_gen4 else "headset:astro-a50",
                        name="ASTRO A50 Gen 4" if is_gen4 else "ASTRO A50 / A50 X",
                        brand="ASTRO",
                        kind=KIND_HEADSET,
                        connection_mode="2.4G",
                        vid=vid,
                        pid=pid,
                        connected=True,
                        online=online,
                        asleep=not online,
                        percent=pct,
                        charging=chg,
                        support_status=STATUS_PROTOCOL,
                        status_detail="" if online else "耳机离线或休眠",
                        provider_name=self.name,
                    )
                )
        return out

    def _poll_jbl_epos_airoha_cmedia(self, hid_snapshot: list[dict]) -> list[DeviceBattery]:
        """JBL / EPOS / Lenovo / Alienware AW920H / Poly BT600 / Jabra / Fractal / MOONDROP 多集合安全轮询。"""
        out: list[DeviceBattery] = []
        jbl_info_groups: dict[int, list[dict]] = {}
        jbl_legacy_groups: dict[int, list[dict]] = {}
        epos_groups: dict[int, list[dict]] = {}
        lenovo_colls: list[dict] = []
        aw920h_colls: list[dict] = []
        poly_groups: dict[int, list[dict]] = {}
        jabra_groups: dict[int, list[dict]] = {}
        fractal_groups: dict[int, list[dict]] = {}
        moondrop_colls: list[dict] = []

        for d in hid_snapshot:
            vid = int(d.get("vendor_id", 0))
            pid = int(d.get("product_id", 0))
            path = d.get("path")
            if not path or vid == 0 or pid == 0:
                continue
            up = int(d.get("usage_page", 0))
            u = int(d.get("usage", 0))
            iface = int(d.get("interface_number", -1))
            in_len, out_len, feat_len = get_hid_report_lengths(path)

            if vid == 0x0ECB and pid in JBL_INFO_MODELS and up == 0xFF12 and feat_len >= 11 and in_len >= 16:
                jbl_info_groups.setdefault(pid, []).append(d)
            elif vid == 0x0ECB and pid in JBL_LEGACY_MODELS and feat_len >= 2:
                _k, _n, req_if = JBL_LEGACY_MODELS[pid]
                if req_if < 0 or iface in (-1, req_if):
                    jbl_legacy_groups.setdefault(pid, []).append(d)
            elif vid == 0x1395 and pid in (0x0303, 0x0101) and up == 0xFFFF and u == 0x0001:
                epos_groups.setdefault(pid, []).append(d)
            elif vid == 0x17EF and pid == 0xA07D and up == 0xFF07 and u == 0x0222 and iface in (-1, 3):
                lenovo_colls.append(d)
            elif vid == 0x413C and pid == 0xA515 and up == 0xFF13 and u == 0x0001 and iface in (-1, 5):
                aw920h_colls.append(d)
            elif vid == 0x047F and pid in (0x02EE, 0x02F7) and up == 0xFFA2 and u == 0x0003:
                poly_groups.setdefault(pid, []).append(d)
            elif (vid, pid, up, u, iface) == (0x047F, POLY_BT700, 0xFFA2, 3, 3) and in_len >= 16 and out_len == 504:
                poly_groups.setdefault(pid, []).append(d)
            elif vid == 0x0B0E and pid in JABRA_HEADSETS and up == 0xFF00:
                _k, _n, req_u, _addr = JABRA_HEADSETS[pid]
                if u == req_u and out_len > 0 and in_len > 0:
                    jabra_groups.setdefault(pid, []).append(d)
            elif vid == 0x36BC and pid in (0x0001, 0x2001) and up == 0xFF00 and u == 0x0001 and out_len >= 4 and in_len >= 24:
                fractal_groups.setdefault(pid, []).append(d)
            elif vid == 0x35D8 and pid == 0x0133 and up in (0x000C, 0xFF00) and iface in (-1, 3) and out_len >= 4 and in_len >= 10:
                moondrop_colls.append(d)

        # 1. JBL Quantum 新一代 (FF12 Feature 0x88 -> Input 0x86，多集合尝试)
        for pid, colls in jbl_info_groups.items():
            key, name, is_wired = JBL_INFO_MODELS[pid]
            parsed = None
            for c in colls:
                path = c["path"]
                in_len, _, feat_len = get_hid_report_lengths(path)
                dev = hid.device()
                try:
                    dev.open_path(path)
                    hid_drain(dev, max(16, in_len), 4, 5)
                    if dev.send_feature_report(pad_report(max(64, feat_len), JBL_INFO_REQUEST)) > 0:
                        parsed = _read_hid_frames(dev, max(16, in_len), parse_jbl_info_reply, max_frames=10, timeout_ms=420)
                        if parsed is not None:
                            break
                except OSError:
                    continue
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass
            pct, chg = parsed if parsed else (None, False)
            out.append(
                DeviceBattery(
                    device_id=f"headset:{key}",
                    name=name,
                    brand="JBL",
                    kind=KIND_HEADSET,
                    connection_mode="有线" if (is_wired or chg) else "2.4G",
                    vid=0x0ECB,
                    pid=pid,
                    connected=True,
                    online=parsed is not None,
                    asleep=parsed is None,
                    percent=pct,
                    charging=chg,
                    support_status=STATUS_PROTOCOL,
                    status_detail="" if parsed else "耳机离线或休眠",
                    provider_name=self.name,
                )
            )

        # 2. JBL Quantum 经典款 (Feature 0x68 link + 0x49 level，多集合尝试防锁死)
        for pid, colls in jbl_legacy_groups.items():
            key, name, _req_if = JBL_LEGACY_MODELS[pid]
            colls.sort(key=lambda item: (0 if int(item.get("usage_page", 0)) >= 0xFF00 else 1, int(item.get("interface_number", 99))))
            online, pct = False, None
            for c in colls:
                path = c["path"]
                _, _, feat_len = get_hid_report_lengths(path)
                flen = max(4, feat_len)
                dev = hid.device()
                try:
                    dev.open_path(path)
                    link = dev.get_feature_report(0x68, flen)
                    if link and len(link) >= 2 and link[0] == 0x68 and link[1] == 1:
                        online = True
                        lvl = dev.get_feature_report(0x49, flen)
                        if lvl and len(lvl) >= 2 and lvl[0] == 0x49 and 1 <= lvl[1] <= 100:
                            pct = int(lvl[1])
                        break
                except OSError:
                    continue
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass
            out.append(
                DeviceBattery(
                    device_id=f"headset:{key}",
                    name=name,
                    brand="JBL",
                    kind=KIND_HEADSET,
                    connection_mode="2.4G",
                    vid=0x0ECB,
                    pid=pid,
                    connected=True,
                    online=online,
                    asleep=not online,
                    percent=pct,
                    support_status=STATUS_PROTOCOL,
                    status_detail="" if online else "耳机离线或休眠",
                    provider_name=self.name,
                )
            )

        # 3. EPOS H3PRO Hybrid (1395:0303 / 0101, FFFF:0001)
        for pid, colls in epos_groups.items():
            is_dongle = pid == 0x0303
            online, pct = False, None
            for c in colls:
                path = c["path"]
                in_len, out_len, _ = get_hid_report_lengths(path)
                rlen = max(107, in_len)
                dev = hid.device()
                try:
                    dev.open_path(path)
                    hid_drain(dev, rlen, 4, 5)
                    linked = True
                    if is_dongle:
                        dev.write(pad_report(max(107, out_len), build_epos_request(0x0001, 0x01, 0x09)))
                        vals = _read_hid_frames(
                            dev,
                            rlen,
                            lambda raw: parse_epos_reply(raw, 0x0001, 0x01, 0x09),
                            max_frames=8,
                            timeout_ms=400,
                        )
                        linked = vals == [1]
                    if linked:
                        tgt = 0x0005 if is_dongle else 0x0001
                        dev.write(pad_report(max(107, out_len), build_epos_request(tgt, 0x12, 0x03)))
                        vals2 = _read_hid_frames(
                            dev,
                            rlen,
                            lambda raw, t=tgt: parse_epos_reply(raw, t, 0x12, 0x03),
                            max_frames=8,
                            timeout_ms=420,
                        )
                        if vals2 is not None and len(vals2) == 1 and vals2[0] <= 100:
                            online, pct = True, int(vals2[0])
                            break
                except OSError:
                    continue
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass
            out.append(
                DeviceBattery(
                    device_id="headset:epos-h3pro-hybrid",
                    name="EPOS H3PRO Hybrid",
                    brand="EPOS",
                    kind=KIND_HEADSET,
                    connection_mode="2.4G" if is_dongle else "有线",
                    vid=0x1395,
                    pid=pid,
                    connected=True,
                    online=online,
                    asleep=not online,
                    percent=pct,
                    support_status=STATUS_PROTOCOL,
                    status_detail="" if online else "耳机离线或休眠",
                    provider_name=self.name,
                )
            )

        # 4. Lenovo Wireless VoIP Headset (17EF:A07D)
        if lenovo_colls:
            online, pct = False, None
            for c in lenovo_colls:
                path = c["path"]
                in_len, _, feat_len = get_hid_report_lengths(path)
                dev = hid.device()
                try:
                    dev.open_path(path)
                    if dev.send_feature_report(pad_report(max(61, feat_len), [0x24, 0x01])) > 0:
                        val = _read_hid_frames(
                            dev,
                            max(64, in_len),
                            lambda r: int(r[7]) if (len(r) > 7 and r[0] == 0x27 and r[1] == 0x01 and r[2] == 0 and r[7] <= 100) else None,
                            max_frames=8,
                            timeout_ms=350,
                        )
                        if val is not None:
                            online, pct = True, val
                            break
                except OSError:
                    continue
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass
            out.append(
                DeviceBattery(
                    device_id="headset:lenovo-wireless-voip",
                    name="Lenovo Wireless VoIP Headset",
                    brand="Lenovo",
                    kind=KIND_HEADSET,
                    connection_mode="2.4G",
                    vid=0x17EF,
                    pid=0xA07D,
                    connected=True,
                    online=online,
                    asleep=not online,
                    percent=pct,
                    support_status=STATUS_PROTOCOL,
                    status_detail="" if online else "耳机离线或休眠",
                    provider_name=self.name,
                )
            )

        # 5. Alienware AW920H (413C:A515, FF13:0001, 发 Report 0x06 后优先控制管道 HidD_GetInputReport(0x07) 并兼容中断管道)
        if aw920h_colls:
            parsed = None
            for c in aw920h_colls:
                path = c["path"]
                in_len, out_len, _ = get_hid_report_lengths(path)
                wlen = max(62, out_len)
                rlen = max(62, in_len)
                dev = hid.device()
                try:
                    dev.open_path(path)
                    hid_drain(dev, rlen, 4, 5)
                    dev.write(pad_report(wlen, [0x06, 0xC0, 0x0A]))
                    for _ in range(6):
                        time.sleep(0.03)
                        ctrl_raw = get_hid_input_report(path, 0x07, rlen)
                        if ctrl_raw and any(ctrl_raw):
                            parsed = parse_alienware_aw920h_reply(ctrl_raw)
                            if parsed is not None:
                                break
                    if parsed is None:
                        parsed = _read_hid_frames(dev, rlen, parse_alienware_aw920h_reply, max_frames=8, timeout_ms=320)
                    if parsed is not None:
                        break
                except OSError:
                    continue
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass
            online, pct, chg = parsed if parsed else (False, None, False)
            out.append(
                DeviceBattery(
                    device_id="headset:alienware-aw920h",
                    name="Alienware AW920H",
                    brand="Alienware",
                    kind=KIND_HEADSET,
                    connection_mode="有线" if chg else "2.4G",
                    vid=0x413C,
                    pid=0xA515,
                    connected=True,
                    online=online,
                    asleep=not online,
                    percent=pct,
                    charging=chg,
                    support_status=STATUS_PROTOCOL,
                    status_detail="" if online else "耳机离线或休眠",
                    provider_name=self.name,
                )
            )

        # 6. Poly USB 蓝牙适配器。BT700 只使用报告 07 的 HELLO 与 GET。
        for pid, colls in poly_groups.items():
            bt700 = pid == POLY_BT700
            parsed = None
            for c in colls:
                path = c["path"]
                in_len, out_len, _ = get_hid_report_lengths(path)
                wlen = max(64, out_len)
                rlen = max(64, in_len)
                dev = hid.device()
                try:
                    dev.open_path(path)
                    hid_drain(dev, rlen, 4, 5)
                    if not bt700:
                        try:
                            dev.write(pad_report(wlen, [0x06, 0x01]))
                        except OSError:
                            try:
                                dev.write([0x06, 0x01])
                            except OSError:
                                pass
                    session_ready = True
                    for hello_dst in (0x00, 0x20):
                        dev.write(pad_report(wlen, [0x07, 0x01, 0x01, 0x10, 0x07, hello_dst, 0x00, 0x00, 0x01, 0x01, 0x02]))
                        ack_addr = 0x00 if bt700 and hello_dst == 0x00 else 0x02
                        ack_op = 0x08 if bt700 else 0x01
                        ack = _read_hid_frames(
                            dev,
                            rlen,
                            lambda r: True if (
                                len(r) >= 11 and r[:4] == [0x07, 0x01, 0x01, 0x10]
                                and r[5] == ack_addr and r[8:11] == [ack_op, 0x01, 0x02]
                            ) else None,
                            max_frames=20 if bt700 else 6,
                            timeout_ms=400 if bt700 else 160,
                            per_read_ms=50,
                        )
                        if bt700 and ack is None:
                            session_ready = False
                            break
                    if not session_ready:
                        continue
                    dev.write(pad_report(wlen, [0x07, 0x01, 0x01, 0x10, 0x06, 0x20, 0x00, 0x00, 0x02, 0x0A, 0x1A]))
                    parsed = _read_hid_frames(dev, rlen, parse_poly_bt600_reply, max_frames=14, timeout_ms=480)
                    if parsed is not None:
                        break
                except OSError:
                    continue
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass
            pct, chg = parsed if parsed else (None, False)
            out.append(
                DeviceBattery(
                    device_id="headset:poly-bt700" if bt700 else "headset:poly-bt600",
                    name="Poly Voyager Focus 2 (BT700)" if bt700 else "Poly Voyager (BT600)",
                    brand="Poly",
                    kind=KIND_HEADSET,
                    connection_mode="蓝牙" if bt700 else "2.4G",
                    vid=0x047F,
                    pid=pid,
                    connected=True,
                    online=parsed is not None,
                    asleep=parsed is None,
                    percent=pct,
                    charging=chg,
                    support_status=STATUS_PROTOCOL,
                    status_detail="" if parsed else "耳机离线或休眠",
                    provider_name=self.name,
                )
            )

        # 7. Jabra Link 380 / 390 & Evolve2 / Evolve3 (0B0E, FF00，多集合尝试 + 按真实长度定长补齐)
        for pid, colls in jabra_groups.items():
            key, name, _req_u, target_addr = JABRA_HEADSETS[pid]
            parsed = None
            for c in colls:
                path = c["path"]
                in_len, out_len, _ = get_hid_report_lengths(path)
                wlen = max(64, out_len)
                rlen = max(64, in_len)
                dev = hid.device()
                try:
                    dev.open_path(path)
                    hid_drain(dev, rlen, 4, 5)
                    seq = 0x40 | (self._next_seq() & 0x3F)
                    dev.write(pad_report(wlen, [0x05, target_addr, 0x00, seq, 0x46, 0x12, 0x02]))
                    parsed = _read_hid_frames(
                        dev,
                        rlen,
                        lambda r, ta=target_addr, sq=seq: parse_jabra_gn_battery(r, ta, sq),
                        max_frames=12,
                        timeout_ms=450,
                    )
                    if parsed is not None:
                        break
                except OSError:
                    continue
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass
            pct, chg = parsed if parsed else (None, False)
            out.append(
                DeviceBattery(
                    device_id=f"headset:{key}",
                    name=name,
                    brand="Jabra",
                    kind=KIND_HEADSET,
                    connection_mode="有线" if (target_addr == 0x08 or chg) else "2.4G",
                    vid=0x0B0E,
                    pid=pid,
                    connected=True,
                    online=parsed is not None,
                    asleep=parsed is None,
                    percent=pct,
                    charging=chg,
                    support_status=STATUS_PROTOCOL,
                    status_detail="" if parsed else "耳机离线或休眠",
                    provider_name=self.name,
                )
            )

        # 8. Fractal Design Scape (36BC:0001 / 2001，多集合尝试 + 按真实长度定长补齐)
        for pid, colls in fractal_groups.items():
            is_dongle = pid == 0x0001
            parsed = None
            for c in colls:
                path = c["path"]
                in_len, out_len, _ = get_hid_report_lengths(path)
                wlen = max(64, out_len)
                rlen = max(64, in_len)
                dev = hid.device()
                try:
                    dev.open_path(path)
                    hid_drain(dev, rlen, 4, 5)
                    linked = True
                    if is_dongle:
                        dev.write(pad_report(wlen, [0x02, 0x11, 0x21]))
                        lnk_val = _read_hid_frames(
                            dev,
                            rlen,
                            lambda r: (r[4] == 1) if (len(r) >= 24 and r[:3] == [0x02, 0x11, 0x21]) else None,
                            max_frames=8,
                            timeout_ms=360,
                        )
                        linked = bool(lnk_val)
                    if linked:
                        dev.write(pad_report(wlen, [0x02, 0xF1, 0x21]))
                        parsed = _read_hid_frames(dev, rlen, parse_fractal_scape_reply, max_frames=8, timeout_ms=360)
                        if parsed is not None:
                            break
                except OSError:
                    continue
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass
            pct, chg = parsed if parsed else (None, False)
            out.append(
                DeviceBattery(
                    device_id="headset:fractal-scape",
                    name="Fractal Design Scape",
                    brand="Fractal Design",
                    kind=KIND_HEADSET,
                    connection_mode="有线" if (not is_dongle or chg) else "2.4G",
                    vid=0x36BC,
                    pid=pid,
                    connected=True,
                    online=parsed is not None,
                    asleep=parsed is None,
                    percent=pct,
                    charging=chg,
                    support_status=STATUS_PROTOCOL,
                    status_detail="" if parsed else "耳机离线或休眠",
                    provider_name=self.name,
                )
            )

        # 9. MOONDROP 水月雨 GM01 Pro (35D8:0133，多集合尝试 + 按真实长度/Report ID 定长补齐)
        if moondrop_colls:
            moondrop_colls.sort(key=lambda item: (0 if int(item.get("usage_page", 0)) == 0x000C else 1, int(item.get("interface_number", 99))))
            pct = None
            for c in moondrop_colls:
                path = c["path"]
                in_len, out_len, _ = get_hid_report_lengths(path)
                out_rid = get_hid_output_report_id(path)
                wlen = max(64, out_len)
                rlen = max(64, in_len)
                dev = hid.device()
                try:
                    dev.open_path(path)
                    hid_drain(dev, rlen, 4, 5)
                    if _write_hid_with_rid_fallback(dev, [0x4B, 0x80, 0x27, 0x00], wlen, out_rid):
                        pct = _read_hid_frames(dev, rlen, parse_moondrop_gm01_reply, max_frames=10, timeout_ms=400)
                        if pct is not None:
                            break
                except OSError:
                    continue
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass
            out.append(
                DeviceBattery(
                    device_id="headset:moondrop-gm01-pro",
                    name="MOONDROP GM01 Pro",
                    brand="MOONDROP",
                    kind=KIND_HEADSET,
                    connection_mode="2.4G",
                    vid=0x35D8,
                    pid=0x0133,
                    connected=True,
                    online=pct is not None,
                    asleep=pct is None,
                    percent=pct,
                    support_status=STATUS_PROTOCOL,
                    status_detail="" if pct is not None else "耳机离线或休眠",
                    provider_name=self.name,
                )
            )
        return out

    def _poll_airoha_race_headsets(self, hid_snapshot: list[dict]) -> list[DeviceBattery]:
        """Airoha RACE 无线耳机多集合安全轮询（优先控制管道 HidD_GetInputReport(0x07) 并兼容中断管道）。"""
        grouped: dict[tuple[int, int], list[dict]] = {}
        for d in hid_snapshot:
            vp = (int(d.get("vendor_id", 0)), int(d.get("product_id", 0)))
            if vp not in AIROHA_RACE_HEADSETS or not d.get("path"):
                continue
            if int(d.get("usage_page", 0)) != 0xFF13:
                continue
            interface = AIROHA_RACE_EXACT_INTERFACES.get(vp)
            if interface is not None and (
                d.get("interface_number") != interface or d.get("usage") != 0x0001
            ):
                continue
            grouped.setdefault(vp, []).append(d)

        out: list[DeviceBattery] = []
        for vp, colls in grouped.items():
            key, name, brand, is_wired = AIROHA_RACE_HEADSETS[vp]
            colls.sort(key=lambda item: (0 if int(item.get("usage", 0)) == 0x0001 else 1, int(item.get("interface_number", 99))))
            online, pct = False, None
            for c in colls:
                path = c["path"]
                in_len, out_len, _ = get_hid_report_lengths(path)
                if out_len == 0 or in_len == 0:
                    continue
                out_rid = 0x06 if vp in AIROHA_RACE_EXACT_INTERFACES else get_hid_output_report_id(path)
                wlen = max(62, out_len)
                rlen = max(62, in_len)
                dev = hid.device()
                try:
                    dev.open_path(path)
                    hid_drain(dev, rlen, 4, 5)
                    if _write_hid_with_rid_fallback(dev, _AIROHA_RACE_CMD, wlen, out_rid):
                        val = None
                        for _ in range(6):
                            time.sleep(0.04)
                            ctrl_raw = get_hid_input_report(path, 0x07, rlen)
                            if ctrl_raw and any(ctrl_raw):
                                val = parse_race_battery_reply(ctrl_raw)
                                if val is not None:
                                    break
                        if val is None:
                            val = _read_hid_frames(
                                dev,
                                rlen,
                                parse_race_battery_reply,
                                max_frames=12,
                                timeout_ms=420,
                                per_read_ms=90,
                            )
                        if val is not None:
                            online, pct = True, val
                            break
                except OSError:
                    continue
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass

            out.append(
                DeviceBattery(
                    device_id=f"headset:{key}",
                    name=name,
                    brand=brand,
                    kind=KIND_HEADSET,
                    connection_mode="有线" if is_wired else "2.4G",
                    vid=vp[0],
                    pid=vp[1],
                    connected=True,
                    online=online,
                    asleep=not online,
                    percent=pct,
                    support_status=STATUS_PROTOCOL,
                    status_detail="" if online else "耳机离线或休眠",
                    provider_name=self.name,
                )
            )
        return out

    def _query_mchose_collection(
        self,
        path: bytes,
        in_len: int,
        out_len: int,
        protocols: tuple[str, ...],
        allow_zero_charge: bool = True,
        output_report_id: Optional[int] = None,
    ) -> Optional[tuple[str, bool, Optional[int], bool, bool]]:
        """向单个已验证安全的 Vendor 集合尝试只读 C-Media 5565 / MC 55AA 查询，返回 (proto, online, pct, chg, full)。"""
        out_rid = output_report_id if output_report_id is not None else get_hid_output_report_id(path)
        read_len = max(64, int(in_len))
        dev = hid.device()
        try:
            dev.open_path(path)
            for proto in protocols:
                hid_drain(dev, read_len, 4, 5)
                if proto == "cmedia5565":
                    if not _write_hid_with_rid_fallback(dev, _MCHOSE_CMD_CMEDIA, out_len, out_rid):
                        continue
                    parsed = _read_hid_frames(
                        dev,
                        read_len,
                        lambda r, az=allow_zero_charge: parse_cmedia_5565_reply(r, allow_zero_charge=az),
                        max_frames=16,
                        timeout_ms=420,
                        per_read_ms=80,
                    )
                    if parsed is not None:
                        return ("cmedia5565", parsed[0], parsed[1], parsed[2], parsed[3])
                elif proto == "mc55aa":
                    if not _write_hid_with_rid_fallback(dev, _MCHOSE_CMD_MC, out_len, out_rid):
                        continue
                    parsed2 = _read_hid_frames(
                        dev,
                        read_len,
                        parse_mchose_v9_pro_2_reply,
                        max_frames=16,
                        timeout_ms=450,
                        per_read_ms=80,
                    )
                    if parsed2 is not None:
                        return ("mc55aa", parsed2[0], parsed2[1], parsed2[2], False)
        except OSError:
            return None
        finally:
            try:
                dev.close()
            except Exception:
                pass
        return None

    def _poll_mchose_cmedia_vgn_headsets(self, hid_snapshot: list[dict]) -> list[DeviceBattery]:
        """迈从 MCHOSE / FIFINE / VGN OMNISOUND 无线耳机多集合自适应轮询（含受控 0x3837/0x291D 通用探测）。"""
        out: list[DeviceBattery] = []
        mouse_kb_vps = collect_hid_mouse_keyboard_vps(hid_snapshot)

        # 按 (vid, pid) 分组，彻底避免多个 Vendor 集合时因首个无效集合提前锁死
        known_groups: dict[tuple[int, int], list[dict]] = {}
        generic_groups: dict[tuple[int, int], list[dict]] = {}
        vgn_omni_colls: list[dict] = []

        for d in hid_snapshot:
            vid = int(d.get("vendor_id", 0))
            pid = int(d.get("product_id", 0))
            path = d.get("path")
            if not path or vid == 0 or pid == 0:
                continue
            up = int(d.get("usage_page", 0))
            u = int(d.get("usage", 0))
            in_len, out_len, _ = get_hid_report_lengths(path)

            if (vid, pid) == MCHOSE_V9_TURBO_PLUS:
                if (up, u, d.get("interface_number"), in_len, out_len) == (0xFF90, 1, 0, 64, 64):
                    known_groups.setdefault((vid, pid), []).append(d)
            elif (vid, pid) in CMEDIA_5565_HEADSETS or (vid == 0x3837 and pid == 0x6011):
                if up >= 0xFF00 and in_len > 0 and out_len > 0:
                    known_groups.setdefault((vid, pid), []).append(d)
            elif vid == 0x372E and pid == 0x10BB:
                if (up == 0x000C and u == 0x0001 or up >= 0xFF00) and in_len > 0 and out_len >= 64:
                    vgn_omni_colls.append(d)
            elif is_safe_mchose_headset_candidate(d, mouse_kb_vps, in_len=in_len, out_len=out_len):
                generic_groups.setdefault((vid, pid), []).append(d)

        # 1. 已知迈从 / FIFINE 耳机（多集合尝试 + output_report_id 自动补 0x00 + 双协议互兜底）
        for vp, colls in known_groups.items():
            vid, pid = vp
            if vp == (0x3837, 0x6011):
                key, name, brand, req_up, allow_zero_chg = ("mchose-v9-pro-2", "MCHOSE V9 Pro 2", "MCHOSE", 0xFF07, True)
                protos: tuple[str, ...] = ("mc55aa", "cmedia5565")
            else:
                key, name, brand, req_up, allow_zero_chg = CMEDIA_5565_HEADSETS[vp]
                protos = ("cmedia5565",)
                if brand == "MCHOSE" and vp != MCHOSE_V9_TURBO_PLUS:
                    protos += ("mc55aa",)

            colls.sort(
                key=lambda item: (
                    0 if (req_up and int(item.get("usage_page", 0)) == req_up) else 1,
                    0 if int(item.get("usage_page", 0)) in (0xFF90, 0xFF07, 0xFF00) else 1,
                    int(item.get("interface_number", 99)),
                )
            )
            hit = None
            for c in colls:
                in_len, out_len, _ = get_hid_report_lengths(c["path"])
                if vp == MCHOSE_V9_TURBO_PLUS:
                    hit = self._query_mchose_collection(
                        c["path"], in_len, out_len, protos, allow_zero_charge=allow_zero_chg, output_report_id=0x55,
                    )
                else:
                    hit = self._query_mchose_collection(c["path"], in_len, out_len, protos, allow_zero_charge=allow_zero_chg)
                if hit is not None:
                    break
            if hit is not None:
                _proto, online, pct, chg, full = hit
            else:
                online, pct, chg, full = False, None, False, False
            out.append(
                DeviceBattery(
                    device_id=f"headset:{key}",
                    name=name,
                    brand=brand,
                    kind=KIND_HEADSET,
                    connection_mode="有线" if chg else "2.4G",
                    vid=vid,
                    pid=pid,
                    connected=True,
                    online=online,
                    asleep=not online,
                    percent=pct,
                    charging=chg and not full,
                    full=full or (chg and pct == 100),
                    support_status=STATUS_PROTOCOL,
                    status_detail="" if online else "耳机离线或休眠",
                    provider_name=self.name,
                )
            )

        # 2. VID 0x3837 / 0x291D 迈从耳机受控通用探测（仅限已排除鼠键的 Vendor 双向集合，校验通过才登记）
        for vp, colls in generic_groups.items():
            vid, pid = vp
            proven = self._mchose_proven.get(vp)
            colls.sort(
                key=lambda item: (
                    0 if (proven and item.get("path") == proven[0]) else 1,
                    0 if int(item.get("usage_page", 0)) in (0xFF90, 0xFF07, 0xFF00) else 1,
                    int(item.get("interface_number", 99)),
                )
            )
            hit = None
            hit_entry = None
            for c in colls:
                in_len, out_len, _ = get_hid_report_lengths(c["path"])
                if proven and c["path"] == proven[0]:
                    protos = (proven[1], "mc55aa" if proven[1] == "cmedia5565" else "cmedia5565")
                else:
                    protos = ("cmedia5565", "mc55aa")
                hit = self._query_mchose_collection(c["path"], in_len, out_len, protos, allow_zero_charge=True)
                if hit is not None:
                    hit_entry = c
                    break

            if hit is not None and hit_entry is not None:
                proto_used, online, pct, chg, full = hit
                prod_str = str(hit_entry.get("product_string") or "").strip()
                if prod_str and prod_str.lower() not in ("2.4g wireless receiver", "2.4g dongle", "usb audio", "usb receiver"):
                    disp_name = prod_str if "mchose" in prod_str.lower() else f"MCHOSE {prod_str}"
                else:
                    disp_name = f"MCHOSE Wireless Headset ({pid:04X})"
                self._mchose_proven[vp] = (hit_entry["path"], proto_used, disp_name)
                out.append(
                    DeviceBattery(
                        device_id=f"headset:mchose-{vid:04x}-{pid:04x}",
                        name=disp_name,
                        brand="MCHOSE",
                        kind=KIND_HEADSET,
                        connection_mode="有线" if chg else "2.4G",
                        vid=vid,
                        pid=pid,
                        connected=True,
                        online=online,
                        asleep=not online,
                        percent=pct,
                        charging=chg and not full,
                        full=full or (chg and pct == 100),
                        support_status=STATUS_PROTOCOL,
                        status_detail="" if online else "耳机离线或休眠",
                        provider_name=self.name,
                    )
                )
            elif proven is not None:
                # 此前已通过严格协议验帧的迈从耳机，本轮休眠/无应答时保持离线占位
                out.append(
                    DeviceBattery(
                        device_id=f"headset:mchose-{vid:04x}-{pid:04x}",
                        name=proven[2],
                        brand="MCHOSE",
                        kind=KIND_HEADSET,
                        connection_mode="2.4G",
                        vid=vid,
                        pid=pid,
                        connected=True,
                        online=False,
                        asleep=True,
                        percent=None,
                        support_status=STATUS_PROTOCOL,
                        status_detail="耳机离线或休眠",
                        provider_name=self.name,
                    )
                )

        # 3. VGN OMNISOUND 无线耳机 (372E:10BB, 000C:0001, 55 65 01)
        if vgn_omni_colls:
            vgn_omni_colls.sort(key=lambda item: (0 if int(item.get("usage_page", 0)) == 0x000C else 1))
            online, pct = False, None
            for c in vgn_omni_colls:
                path = c["path"]
                in_len, out_len, _ = get_hid_report_lengths(path)
                out_rid = get_hid_output_report_id(path)
                dev = hid.device()
                try:
                    dev.open_path(path)
                    hid_drain(dev, max(64, in_len), 4, 5)
                    if _write_hid_with_rid_fallback(dev, _MCHOSE_CMD_CMEDIA, out_len, out_rid):
                        def _parse_omni(r: list[int]) -> Optional[int]:
                            off = 1 if (len(r) >= 4 and r[0] == 0x00 and r[1] == 0x55 and r[2] == 0x65) else 0
                            if len(r) > off + 2 and r[off] == 0x55 and r[off + 1] == 0x65 and 1 <= r[off + 2] <= 100:
                                return int(r[off + 2])
                            return None

                        val = _read_hid_frames(dev, max(64, in_len), _parse_omni, max_frames=14, timeout_ms=420)
                        if val is not None:
                            online, pct = True, val
                            break
                except OSError:
                    continue
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass
            out.append(
                DeviceBattery(
                    device_id="headset:vgn-omnisound",
                    name="VGN OMNISOUND",
                    brand="VGN",
                    kind=KIND_HEADSET,
                    connection_mode="2.4G",
                    vid=0x372E,
                    pid=0x10BB,
                    connected=True,
                    online=online,
                    asleep=not online,
                    percent=pct,
                    support_status=STATUS_PROTOCOL,
                    status_detail="" if online else "耳机离线或休眠",
                    provider_name=self.name,
                )
            )
        return out

    def _poll_sony_pulse3d(self, hid_snapshot: list[dict]) -> list[DeviceBattery]:
        """Sony PULSE 3D (054C:0D5E, FF01:0020) 常驻只读异步监听（拔出/异常/休眠唤醒/退出彻底释放）。"""
        target = next(
            (
                d
                for d in hid_snapshot
                if int(d.get("vendor_id", 0)) == 0x054C
                and int(d.get("product_id", 0)) == 0x0D5E
                and int(d.get("usage_page", 0)) == 0xFF01
                and int(d.get("usage", 0)) == 0x0020
                and d.get("path")
            ),
            None,
        )
        if target is None:
            # 设备已拔出：立刻彻底释放常驻句柄并清理缓存
            self._close_pulse3d_handle(clear_cache=True)
            return []

        path = target["path"]
        parsed = None
        with self._pulse3d_lock:
            if self._pulse3d_dev is not None and self._pulse3d_path != path:
                old = self._pulse3d_dev
                self._pulse3d_dev = None
                self._pulse3d_path = None
                try:
                    old.close()
                except Exception:
                    pass
            try:
                if self._pulse3d_dev is None:
                    dev = hid.device()
                    dev.open_path(path)
                    dev.set_nonblocking(1)
                    self._pulse3d_dev = dev
                    self._pulse3d_path = path
                for _ in range(32):
                    raw = self._pulse3d_dev.read(64)
                    if not raw:
                        break
                    if not any(raw):
                        continue
                    cand = parse_sony_pulse3d_report(raw)
                    if cand is not None:
                        parsed = cand
            except OSError:
                # 读取或打开异常时立即关闭损坏句柄，避免泄漏与僵尸锁死
                old = self._pulse3d_dev
                self._pulse3d_dev = None
                self._pulse3d_path = None
                if old is not None:
                    try:
                        old.close()
                    except Exception:
                        pass
            now_ts = time.time()
            if parsed is not None:
                self._pulse3d_last = (parsed[0], parsed[1], parsed[2], now_ts)
            last = self._pulse3d_last

        if last is not None:
            online, pct, chg, sample_ts = last
            from_cache = parsed is None
        else:
            online, pct, chg, sample_ts = False, None, False, time.time()
            from_cache = False
        return [
            DeviceBattery(
                device_id="headset:sony-pulse-3d",
                name="Sony PULSE 3D",
                brand="Sony",
                kind=KIND_HEADSET,
                connection_mode="有线" if chg else "2.4G",
                vid=0x054C,
                pid=0x0D5E,
                connected=True,
                online=online,
                asleep=not online,
                percent=pct,
                charging=chg,
                support_status=STATUS_PROTOCOL,
                status_detail="" if online else "耳机离线或等待状态上报",
                provider_name=self.name,
                timestamp=sample_ts,
                last_success_ts=sample_ts if online else None,
                from_cache=from_cache,
                stale=not online,
            )
        ]

    def _poll_edifier_halo_space(self, hid_snapshot: list[dict]) -> list[DeviceBattery]:
        results = []
        for entry in hid_snapshot:
            if (
                entry.get("vendor_id"), entry.get("product_id"),
                entry.get("usage_page"), entry.get("usage"), entry.get("interface_number"),
            ) != (0x2D99, 0xE049, 0xFF14, 1, 4):
                continue
            path = entry.get("path")
            if not path or get_hid_report_lengths(path)[:2] != (64, 64):
                continue
            percent = None
            device = hid.device()
            try:
                device.open_path(path)
                # BrimDeck Edifier.cs，D0 请求只读取电量。
                request = pad_report(64, [0x2E, 0xAA, 0xEC, 0xD0, 0x00, 0x00, 0x66])
                if device.write(request) == len(request):
                    percent = _read_hid_frames(
                        device, 64, parse_edifier_halo_space_reply, max_frames=12, timeout_ms=800,
                    )
            except OSError:
                pass
            finally:
                device.close()
            results.append(DeviceBattery(
                device_id="headset:edifier-halo-space",
                name="Edifier Halo Space",
                brand="Edifier",
                kind=KIND_HEADSET,
                connection_mode="2.4G",
                vid=0x2D99,
                pid=0xE049,
                online=percent is not None,
                asleep=percent is None,
                percent=percent,
                stale=percent is None,
                status_detail="耳机离线或休眠" if percent is None else "",
                provider_name=self.name,
            ))
        return results

    def poll(self, hid_snapshot: list[dict], force: bool = False) -> list[DeviceBattery]:
        now_mono = time.monotonic()
        out: list[DeviceBattery] = []
        out.extend(self._poll_razer_headsets(hid_snapshot, now_mono, force=force))
        out.extend(self._poll_centurion_and_astro(hid_snapshot))
        out.extend(self._poll_jbl_epos_airoha_cmedia(hid_snapshot))
        out.extend(self._poll_airoha_race_headsets(hid_snapshot))
        out.extend(self._poll_mchose_cmedia_vgn_headsets(hid_snapshot))
        out.extend(self._poll_sony_pulse3d(hid_snapshot))
        out.extend(self._poll_edifier_halo_space(hid_snapshot))
        return out
