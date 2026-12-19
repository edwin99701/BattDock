"""限定设备与报告格式的电量查询。固定上游修订见 SUPPORTED_DEVICES.md。"""

from __future__ import annotations

from dataclasses import dataclass
from functools import reduce
from operator import xor
from time import monotonic, sleep
import re

import hid

from .base import (
    DeviceBattery, KIND_GAMEPAD, KIND_HEADSET, KIND_KEYBOARD, KIND_MOUSE, get_hid_report_lengths,
    has_constant_hid_output, hid_descriptor_report_lengths, hid_drain, interpolate_voltage, make_cached_device, pad_report,
)
from .battery_status_reports import STATUS_REPORTS, Sample, StatusReport, build_compx_kb_request
from .hid_topology import hid_physical_groups, is_bluetooth_hid


@dataclass(frozen=True)
class Model:
    brand: str
    name: str
    protocol: str
    usage: tuple[int, int | None]
    kind: str = KIND_MOUSE
    wired: bool = False
    interface: int | None = None
    product: str = ""


AJAZZ_RECEIVER_NAME = "AJAZZ AK980 PRO 2.4G"
AULA_F99_RECEIVER_NAME = "F99 MAX Dongle"
AULA_F87_C_PREFIX = "aula f87prov2c"
MCHOSE_G3_NAMES = ("MCHOSE G3 V2", "MCHOSE G3 A")
MODELS: dict[tuple[int, int], Model] = {
    # MyFinder engine/providers/mchose_g3v2.py, G3 V2 与 G3 A 共享 4245。
    (0x3837, 0x4245): Model("MCHOSE", "MCHOSE G3 V2 / G3 A", "mchose-g3", (0xFF01, 0x10)),
    # MyFinder engine/providers/{aula_f87v2c,aula_f99max,weikav_nut75,vgn_v4_keyboard}.py.
    (0x38A6, 0x2712): Model("AULA", "AULA F87 Pro V2 C", "aula-f87-c", (0xFF68, 0x61), KIND_KEYBOARD,
                           wired=True, interface=2),
    (0x0C45, 0xFEFC): Model("AULA", "AULA F87 Pro V2 C", "aula-f87-c", (0xFF80, 1), KIND_KEYBOARD,
                           interface=2),
    (0x05AC, 0x024F): Model("AULA", "AULA F99 MAX", "aula-f99", (0xFF60, 0x61), KIND_KEYBOARD,
                           interface=3, product=AULA_F99_RECEIVER_NAME),
    (0x0C45, 0xFEF9): Model("WEIKAV", "WEIKAV NUT75", "nut75", (0xFF60, 0x61), KIND_KEYBOARD, product="NUT75 2.4G"),
    (0x391D, 0x2A03): Model("VGN", "VGN V98 Pro V4", "vgn-v4", (0xFF60, 0x61), KIND_KEYBOARD),
    # MyFinder: engine/providers/atk_headset.py 与 xiberia_k03s_c001.json。
    (0x373B, 0x1262): Model("ATK", "ATK N9 V2 Ultimate", "atk", (0xFF90, 1), KIND_HEADSET),
    (0x373B, 0x12D4): Model("ATK", "ATK N9 V2 Pro", "atk", (0xFF90, 1), KIND_HEADSET),
    (0x373B, 0x12D6): Model("ATK", "ATK N9 V2 Ultra", "atk", (0xFF90, 1), KIND_HEADSET),
    (0x36F9, 0xC001): Model("XIBERIA", "XIBERIA K03S Wireless 7.1", "xiberia", (0xFF90, 1), KIND_HEADSET,
                           product="XIBERIA K03S Wireless 7.1"),
    # HeadsetControl: lib/devices/logitech_g930.hpp。
    (0x046D, 0x0A1F): Model("Logitech", "Logitech G930", "g930", (0xFF00, 1), KIND_HEADSET),
    # BatteryHub: razer_nari.rs、barracuda_chroma.rs；RazerNariBatteryLevel 的实机抓包。
    (0x1532, 0x051C): Model("Razer", "Razer Nari", "nari", (0xFF00, 1), KIND_HEADSET, interface=5),
    (0x1532, 0x0536): Model("Razer", "Razer Barracuda X (2021)", "nari", (0xFF00, 1), KIND_HEADSET),
    (0x1532, 0x0574): Model("Razer", "Razer Barracuda X Chroma", "chroma", (0xFF14, 1), KIND_HEADSET),
    # BatteryHub roccat.rs 与保留的 Windows ASTRO 实现 astro.cpp。
    (0x1E7D, 0x3A3F): Model("ROCCAT", "ROCCAT Syn Max Air", "syn-max", (0xFF00, None), KIND_HEADSET),
    (0x9886, 0x0015): Model("ASTRO", "ASTRO A50 Gen 3", "astro-gen3", (0xFF32, 0x74), KIND_HEADSET, interface=6),
    (0x9886, 0x002A): Model("ASTRO", "ASTRO A50 Gen 4", "astro-gen4", (0xFF32, 0x74), KIND_HEADSET, interface=6),
    (0x9886, 0x002D): Model("ASTRO", "ASTRO A50 Gen 4", "astro-gen4", (0xFF32, 0x74), KIND_HEADSET, interface=6),
    # BatteryTray: src/providers/devices/mice_brands.rs；OpenMouse: ROCCAT 实机记录。
    (0x1915, 0xAE1C): Model("Ninjutso", "Ninjutso Sora V2", "sora", (0xFFA0, 1)),
    (0x1915, 0xAE11): Model("Ninjutso", "Ninjutso Sora V2", "sora", (0xFFA0, 1), wired=True),
    (0x1E7D, 0x2C8E): Model("ROCCAT", "ROCCAT Kone Pro Air", "kone", (0xFF00, 1), interface=2),
    # MyFinder: engine/providers/ajazz_ak980.py。区分共享接收器与独立有线接口。
    (0x0C45, 0xFEFE): Model("AJAZZ", "AJAZZ AK980 PRO", "ajazz", (0xFF60, 0x61), KIND_KEYBOARD,
                           interface=3, product=AJAZZ_RECEIVER_NAME),
    (0x0C45, 0x8039): Model("AJAZZ", "AJAZZ AK980 PRO", "ajazz", (0xFF68, 0x61), KIND_KEYBOARD,
                           wired=True, interface=2, product="AK980 PRO"),
    (0x3554, 0xF5D5): Model("AULA", "AULA V3 SE", "compx", (0xFF02, 2), interface=1,
                           product="2.4G Wireless Receiver"),
}

# BatteryTray src/providers/oem_mouse.rs 和 Linux hid-pulsar.c 的 17B Output/Input 设备。
# 接收器共用一个型号表项时使用共同名称。
COMPX_MODELS = (
    (0x3554, "Pulsar", "Pulsar X2 V2", (0xF508, 0xF509), (0xF507,)),
    (0x3554, "LAMZU", "LAMZU Atlantis / Thorn", (0xF50D, 0xF510), (0xF50F,)),
    (0x373B, "VXE", "VXE R1 PRO / PRO MAX", (), (0x1272,)),
    (0x3554, "VGN", "VGN Dragonfly F2", (), (0xFB57,)),
    (0x3554, "Scyrox", "Scyrox V8S", (0xF517,), (0xF515,)),
    (0x260D, "DAREU", "DAREU A950 Wing", (0x1154,), (0x1196,)),
)

# BatteryTray src/providers/devices/compx_page.rs 的 65B Feature 00 模型。
PAGE_MODELS = (
    (0x258A, "Glorious", "Glorious Model O Wireless", (0x2022,), (0x2011,)),
    (0x258A, "Glorious", "Glorious Model O- Wireless", (0x2024,), (0x2013,)),
    (0x258A, "Glorious", "Glorious Model D Wireless", (0x2023,), (0x2012,)),
    (0x258A, "Glorious", "Glorious Model D- Wireless", (0x2025,), (0x2014,)),
    (0x258A, "Glorious", "Glorious Model O PRO Wireless", (0x2027,), (0x2015,)),
    (0x258A, "Glorious", "Glorious Series One PRO Wireless", (0x2031,), (0x2018,)),
    (0x258A, "Glorious", "Glorious Model O 2 PRO", (0x2033,), (0x2019,)),
    (0x258A, "Glorious", "Glorious Model D 2 PRO", (0x2034,), (0x201A,)),
    (0x258A, "Glorious", "Glorious Series 2 PRO", (0x2039,), (0x201D,)),
    (0x258A, "Glorious", "Glorious Model O 2 PRO 4K/8KHz Edition", (0x2035,), (0x201B,)),
    (0x258A, "Glorious", "Glorious Model D 2 PRO 4K/8KHz Edition", (0x2036,), (0x201C,)),
    (0x37B0, "LAMZU", "LAMZU Tachi Lite", (0x001E,), (0x001C,)),
    (0x37B0, "LAMZU", "LAMZU Inca", (0x000F, 0x0010), (0x0009,)),
    (0x37B0, "LAMZU", "LAMZU Inca V2", (), (0x005A,)),
    (0x37B0, "LAMZU", "LAMZU Maya", (0x0013, 0x0015), (0x0011, 0x003C, 0x0050)),
    (0x37B0, "LAMZU", "LAMZU Maya M", (), (0x002C, 0x0052)),
    (0x37B0, "LAMZU", "LAMZU Paro", (0x000D, 0x000E), (0x0007,)),
    (0x37B0, "LAMZU", "LAMZU Thorn", (0x0019, 0x001B), (0x0017,)),
    (0x37B0, "LAMZU", "LAMZU Thorn V2", (0x0023, 0x0032), (0x0021, 0x0030, 0x0040)),
    (0x37B0, "LAMZU", "LAMZU Atlantis OG Champion", (0x0027,), (0x0025,)),
    (0x37B0, "LAMZU", "LAMZU Atlantis Mini", (0x002B, 0x002A), (0x0028,)),
    (0x37B0, "LAMZU", "LAMZU Orcus", (), (0x0042,)),
    (0x37B0, "LAMZU", "LAMZU Orcus V2", (), (0x0056,)),
    (0x37B0, "LAMZU", "LAMZU Mini", (0x0054,), (0x0046,)),
    (0x37B0, "LAMZU", "LAMZU Aurora 系列接收器", (0x0001, 0x0003, 0x002E, 0x0036, 0x0048), ()),
    (0x36A7, "WLMOUSE", "WLMOUSE Beast X", (0xA883,), (0xA884,)),
    (0x36A7, "WLMOUSE", "WLMOUSE Beast X Pro", (0xA870,), (0xA871,)),
    (0x36A7, "WLMOUSE", "WLMOUSE Beast X Mini", (0xA885,), (0xA886,)),
    (0x36A7, "WLMOUSE", "WLMOUSE Beast X Mini Pro", (0xA868,), (0xA869,)),
    (0x36A7, "WLMOUSE", "WLMOUSE Beast X Max", (0xA880,), (0xA881,)),
    (0x36A7, "WLMOUSE", "WLMOUSE Beast X V2", (0xA856,), (0xA857,)),
    (0x36A7, "WLMOUSE", "WLMOUSE Beast G", (0xA860,), (0xA861,)),
    (0x36A7, "WLMOUSE", "WLMOUSE Beast Miao", (0xA866,), (0xA867,)),
    (0x36A7, "WLMOUSE", "WLMOUSE Huan / Huan M", (0xA863,), (0xA864, 0xA859)),
    (0x36A7, "WLMOUSE", "WLMOUSE Strider", (0xA872,), (0xA873,)),
    (0x36A7, "WLMOUSE", "WLMOUSE Ying", (0xA874,), (0xA875,)),
    (0x36A7, "WLMOUSE", "WLMOUSE Sword X", (0xA878,), (0xA879,)),
    (0x36A7, "WLMOUSE", "WLMOUSE 1K 接收器", (0xA882,), ()),
    (0x2023, "MCHOSE", "MCHOSE A5 Pro / A5 Pro Max", (0xF013, 0xF015), (0xF019, 0xF017)),
    (0x373E, "Attack Shark", "Attack Shark R5 Ultra", (0x0047,), (0x0046,)),
    (0x373E, "Attack Shark", "Attack Shark R6", (0x0022,), (0x0021,)),
    (0x373E, "Attack Shark", "Attack Shark R8", (0x003B,), (0x003A,)),
)
for protocol, usage, table in (("compx", (0xFF02, 2), COMPX_MODELS), ("page", (0xFFFF, 0), PAGE_MODELS)):
    for vid, brand, name, wireless, cables in table:
        for pid in wireless + cables:
            MODELS[vid, pid] = Model(brand, name, protocol, usage, wired=pid in cables)

# MyFinder engine/providers/pulsar.py 与 upstream-protocols.md 的 vgn-y2 映射。
VGN_Y2_RECEIVERS = {
    (0x3554, 0xFB49): "VGN Dragonfly F2 Ultra+",
    (0x3554, 0xFB52): "VGN Y2 Master",
    (0x3554, 0xFB54): "VGN Y2 Pro Max",
    (0x3554, 0xFB4A): "VGN UFO Pro",
    (0x3554, 0xFB4B): "VGN UFO Ultra",
    (0x3554, 0xFB58): "VGN Dragonfly 3 Master",
    (0x391D, 0x1A05): "VGN Dragonfly 3 Master",
    (0x391D, 0x1A2F): "VGN Dragonfly Y2 V2 MasterGT",
    (0x391D, 0x102D): "VGN Dragonfly F2 MasterGT",
    (0x391D, 0x1A30): "VGN Dragonfly F2 Turbo",
    (0x391D, 0x1A31): "VGN Dragonfly F2 Turbo+",
    (0x391D, 0x1A32): "VGN Dragonfly F1 V2 SE+",
    (0x391D, 0x1039): "VGN Dragonfly 3 Mini SE+",
}
MODELS.update({key: Model("VGN", name, "vgn-y2", (0xFF02, 2), interface=1)
               for key, name in VGN_Y2_RECEIVERS.items()})
# 固定型号与传输出处见 SUPPORTED_DEVICES.md 的 v3.1.0 增补。
MARKET_MODELS = {
    (0x373B, 0x111F): Model("ATK", "ATK A87 Pro", "atk-hfd", (0xFF60, 0x61), KIND_KEYBOARD),
    (0x373B, 0x114E): Model("ATK", "ATK A98", "atk-hfd", (0xFF60, 0x61), KIND_KEYBOARD),
    (0x19F5, 0xA011): Model("NuPhy", "NuPhy WH80", "nuphy-wh80", (1, 0), KIND_KEYBOARD,
                           wired=True, interface=1),
    (0x391D, 0x200B): Model("VGN", "VGN V98 Pro V4", "vgn-v4", (0xFF60, 0x61), KIND_KEYBOARD, wired=True),
    (0x391D, 0x200C): Model("VGN", "VGN V98 Pro V4", "vgn-v4", (0xFF60, 0x61), KIND_KEYBOARD, wired=True),
    (0x391D, 0x201C): Model("VGN", "VGN V98 Pro V4 TIMI", "vgn-v4", (0xFF60, 0x61), KIND_KEYBOARD, wired=True),
    (0x372E, 0x10E5): Model("GravaStar", "GravaStar Mercury K98 Pro", "gravastar-k98", (0xFF60, 0x61),
                           KIND_KEYBOARD, wired=True),
    (0x372E, 0x10FE): Model("GravaStar", "GravaStar Mercury K98 Pro", "gravastar-k98", (0xFF60, 0x61),
                           KIND_KEYBOARD, wired=True),
    (0x38EE, 0x000C): Model("Akko", "Akko V9 Dash Pro", "akko-evision", (0xFF1C, 0x92)),
    (0x38EE, 0x000F): Model("Akko", "Akko Dash V9 Ultra", "akko-evision", (0xFF1C, 0x92)),
    (0x391D, 0x101B): Model("VGN", "VGN Dragonfly F1 V2 Extreme", "vgn-ldms", (0xFFA0, 2), wired=True),
    (0x391D, 0x1A18): Model("VGN", "VGN Dragonfly F1 V2 Extreme", "vgn-ldms", (0xFFA0, 2)),
    (0x391D, 0x102E): Model("VGN", "VGN Falcon 3 Extreme", "vgn-ldms", (0xFFA0, 2), wired=True),
    (0x391D, 0x1A2A): Model("VGN", "VGN Falcon 3 Extreme", "vgn-ldms", (0xFFA0, 2)),
    (0x391D, 0x1037): Model("VGN", "VGN Falcon 3 Extreme+", "vgn-ldms", (0xFFA0, 2), wired=True),
    (0x391D, 0x1A29): Model("VGN", "VGN Falcon 3 Extreme+", "vgn-ldms", (0xFFA0, 2)),
    (0x046D, 0x0B21): Model("Logitech", "Logitech G325 LIGHTSPEED", "g325", (0xFFA0, 1), KIND_HEADSET,
                           interface=3),
    (0x3434, 0xD060): Model("Keychron", "Keychron M6", "keychron-status", (0xFFC1, 1), wired=True),
    (0x3434, 0xD048): Model("Keychron", "Keychron M5 8K", "keychron-status", (0xFFC1, 1), wired=True),
    (0x362D, 0xD107): Model("京东京造", "京东京造 JZM5", "keychron-status", (0xFFC1, 1)),
    (0x3537, 0x100E): Model("GameSir", "GameSir Super Nova", "gamesir-sapjoy", (0xFFA0, None),
                           KIND_GAMEPAD, wired=True),
    (0x3537, 0x1050): Model("GameSir", "GameSir Tarantula Pro", "gamesir-sapjoy", (0xFFA0, None),
                           KIND_GAMEPAD),
    (0x20BC, 0x5128): Model("BEITONG", "BEITONG KP20", "beitong-kp20", (0x00FF, 3), KIND_GAMEPAD),
    (0x260D, 0x1175): Model("DAREU", "DAREU A950 Air", "dareu-air", (0xFF02, 2),
                           interface=1, product="DAREU Receiver"),
}
MODELS.update(MARKET_MODELS)

# 本轮新增硬件身份与连接方式见 SUPPORTED_DEVICES.md 第 14 节。
FOLLOWUP_MODELS = {
    (0x0BDA, 0xFFE0): Model("Motospeed", "Motospeed X6", "keychron-status", (0xFFC1, 1)),
    (0x093A, 0xEB02): Model("Ninjutso", "Ninjutso Sora V3", "sora-v3", (0xFF01, 1)),
    (0x093A, 0xE010): Model("Ninjutso", "Ninjutso Sora V3", "sora-v3", (0xFF01, 1), wired=True),
    (0x1915, 0x073C): Model("Darmoshark", "Darmoshark N5", "nordic-mouse-usb", (0xFF0A, 1), wired=True),
    (0x1915, 0x0728): Model("Waizowl", "Waizowl OGM 8K", "nordic-mouse-rf", (0xFF0A, 1)),
    (0x2E3C, 0x00A5): Model("Royal Kludge", "Royal Kludge MG6 Pro", "rk-mg6-pro", (0xFFF2, 1), wired=True),
    (0x2E3C, 0x00E5): Model("Royal Kludge", "Royal Kludge MG6 Pro", "rk-mg6-pro", (0xFFF2, 1), wired=True),
    (0x2E3C, 0x00A6): Model("Royal Kludge", "Royal Kludge MG6 Pro", "rk-mg6-pro", (0xFF00, 1)),
    (0x2E3C, 0x00E6): Model("Royal Kludge", "Royal Kludge MG6 Pro", "rk-mg6-pro", (0xFF00, 1)),
    (0x36F9, 0xAA20): Model("CROCIRIS", "CROCIRIS X7", "crociris-x7", (0xFF0A, 1)),
}
for name, cable, receiver in (
    ("Akitsu", 0x0009, 0x000A), ("Akitsu 3950", 0x0038, 0x0039), ("Akitsu Medium 3950", 0x0066, 0x0067),
):
    for pid in (cable, receiver):
        FOLLOWUP_MODELS[0x373E, pid] = Model("Vancer", f"Vancer {name}", "akitsu-page", (0xFFFF, 0),
                                           wired=pid == cable)

# 共用 PID 只用于寻找接收器集合。设备型号由每轮的有效身份回包确认。
RK_R98_IDS = frozenset(((0x258A, 0x01BB), (0x258A, 0x0233)))
RK_R98_MODEL = Model("Royal Kludge", "Royal Kludge R98Pro V2", "rk-r98", (0xFF02, 2), KIND_KEYBOARD)
MODELS.update(FOLLOWUP_MODELS)
MODELS.update(dict.fromkeys(RK_R98_IDS, RK_R98_MODEL))

AJAZZ_AK820_MAX_RECEIVER = "AJAZZ AK820 MAX 2.4G"
AJAZZ_AK820_MAX = Model("AJAZZ", "AJAZZ AK820 MAX", "ajazz-ak820-max", (0xFF60, 0x61),
                       KIND_KEYBOARD, interface=3, product=AJAZZ_AK820_MAX_RECEIVER)

# MyFinder engine/families/builtin/lofree_flow.json documents the distinct 17B collection.
ADDITIONAL_MODELS = {
    (0x05AC, 0x024F): Model("Lofree", "Lofree Flow Lite84", "lofree-flow", (0xFF02, 2), KIND_KEYBOARD,
                           interface=1, product="2.4G Wireless Receiver"),
}
CATALOG_MODELS = (*MODELS.items(), *ADDITIONAL_MODELS.items(), ((0x05AC, 0x024F), AJAZZ_AK820_MAX))
BYTECH_PROTOCOLS = {"vgn-v4", "gravastar-k98"}
USB_PATH_PROTOCOLS = BYTECH_PROTOCOLS | {"aula-f87-c", "aula-f99", "nut75", "vgn-y2", "mchose-g3", "lofree-flow"}

DEDICATED_COMPX_IDS = {identity for identity, model in MODELS.items() if model.protocol in ("compx", "vgn-y2", "dareu-air")}
FEATURE_PROTOCOLS = {"page", "akitsu-page", "sora", "sora-v3", "g930", "nari"}


def _fits_caps(model: Model, caps: tuple[int, int, int]) -> bool:
    input_len, output_len, feature_len = caps
    protocol = model.protocol
    if spec := STATUS_REPORTS.get(protocol):
        return (input_len == spec.length and output_len == spec.write_length
                and (protocol != "gamesir-sapjoy" or feature_len == 0))
    if protocol == "aula-f87-c":
        return input_len == output_len == (65 if model.wired else 33)
    if protocol == "aula-f99":
        return input_len == output_len == 33
    if protocol in ("nut75", "mchose-g3"):
        return input_len == output_len == 65
    if protocol in BYTECH_PROTOCOLS:
        return input_len == output_len == 64
    if protocol == "rk-r98":
        return input_len == output_len == 20
    if protocol in ("page", "akitsu-page"):
        return feature_len == 65
    if protocol == "sora-v3":
        return feature_len == 16
    if protocol == "sora":
        return 32 <= feature_len <= 705
    if protocol in ("g930", "nari"):
        return feature_len == 64
    if protocol in ("atk", "xiberia"):
        return output_len == 64 and (22 <= input_len <= 64 if protocol == "atk" else input_len == 64)
    if protocol in ("compx", "vgn-y2", "lofree-flow", "dareu-air"):
        return input_len == output_len == 17
    if protocol in ("chroma", "astro-gen4"):
        return input_len == output_len == 64
    if protocol == "astro-gen3":
        return input_len == output_len and input_len in (64, 65)
    if protocol in ("kone", "syn-max") or model.wired:
        return input_len == output_len == 65
    return input_len == output_len and input_len in (33, 65)


def _proves_reports(raw: bytes, path: bytes, model: Model, caps: tuple[int, int, int]) -> bool:
    protocol = model.protocol
    if protocol in FEATURE_PROTOCOLS:
        features = hid_descriptor_report_lengths(raw, feature=True)
        identifier, length = {
            "page": (0, 65), "akitsu-page": (0, 65), "g930": (0xFF, 64), "nari": (0xFF, 64),
            "sora": (5, 32), "sora-v3": (6, 16),
        }[protocol]
        return features.get(identifier) == length

    inputs = hid_descriptor_report_lengths(raw)
    outputs = hid_descriptor_report_lengths(raw, output=True)
    if spec := STATUS_REPORTS.get(protocol):
        if spec.input_id == 0:
            return inputs == outputs == {0: spec.length}
        return inputs.get(spec.input_id) == spec.length and outputs.get(spec.request[0]) == spec.write_length
    if protocol in USB_PATH_PROTOCOLS:
        if protocol in BYTECH_PROTOCOLS:
            return len(outputs) == 1 and all(rid and inputs.get(rid) == length == 64
                                             for rid, length in outputs.items())
        identifier = 8 if protocol in ("vgn-y2", "lofree-flow") else 0
        return inputs == outputs == {identifier: caps[0]}
    if protocol.startswith("astro-"):
        return (len(inputs) == 1 and inputs == outputs and
                ((caps[1] == 64 and inputs == {2: 64}) or (caps[1] == 65 and inputs == {0: 65})))
    identifier = {"rk-r98": 0x13, "compx": 8, "dareu-air": 8, "atk": 0x55, "xiberia": 0x55, "kone": 0, "syn-max": 0, "ajazz": 0, "chroma": 2}[protocol]
    if inputs.get(identifier) != caps[0]:
        return False
    if outputs.get(identifier) == caps[1]:
        return True
    # MyFinder 的实机诊断证明这些耳机的 Output 0x55 可能只声明 Constant 项。
    return protocol in ("atk", "xiberia") and not outputs and has_constant_hid_output(path)


def _write_and_receive(device, request, input_len, filter_reply, *, timeout_ms=None):
    hid_drain(device, input_len, max_reads=3, timeout_ms=5)
    if device.write(request) != len(request):
        return None
    deadline = monotonic() + timeout_ms / 1000 if timeout_ms is not None else None
    for _ in range(8):
        wait_ms = 65 if deadline is None else int((deadline - monotonic()) * 1000)
        if wait_ms <= 0:
            break
        raw = device.read(input_len, wait_ms)
        if not raw:
            break
        if filter_reply(raw):
            return raw
    return None


def _query_fixed_status(device, spec: StatusReport) -> Sample | None:
    request = spec.request.ljust(spec.write_length, b"\x00")
    wire_request = request if request[0] else request[1:]
    sample = None

    def accept(raw):
        nonlocal sample
        frame = bytes(raw)
        if len(frame) != spec.length - (spec.input_id == 0) or frame == wire_request:
            return False
        sample = spec.decode(frame)
        return sample is not None

    _write_and_receive(device, list(request), spec.length, accept, timeout_ms=spec.timeout_ms)
    return sample


def _query_dareu_air(device) -> Sample | None:
    def ask(command, valid_payload):
        request = _compx_request(command)
        return _write_and_receive(device, request, 17, lambda raw: len(raw) == 17
                                  and raw[:2] == [8, command] and raw != request
                                  and (sum(raw) & 255) == 0x55 and valid_payload(raw), timeout_ms=600)

    link = ask(3, lambda raw: raw[6] in (0, 1))
    if link is None or link[6] != 1:
        return None
    frame = ask(4, lambda raw: raw[6] <= 100 and raw[7] in (0, 1, 2))
    return Sample(frame[6], frame[7] != 0) if frame else None


def _compx_request(command: int) -> list[int]:
    frame = pad_report(17, [8, command])
    frame[-1] = (0x55 - sum(frame)) & 0xFF
    return frame


def _compx_reply(raw, command):
    return (len(raw) == 17 and raw[:3] == [8, command, 0] and sum(raw) & 0xFF == 0x55
            and 1 <= raw[5] <= 10)


def _query_compx(device, wired) -> Sample | None:
    if not wired:
        link = _write_and_receive(device, _compx_request(3), 17, lambda raw: _compx_reply(raw, 3))
        if link is not None and link[6] == 0:
            return None
    frame = _write_and_receive(device, _compx_request(4), 17, lambda raw: _compx_reply(raw, 4))
    if frame:
        charging = frame[5] >= 2 and bool(frame[7])
        if frame[6] <= 100 and (frame[6] or charging):
            return Sample(frame[6], charging)
    return None


def _query_feature(device, protocol, model, length) -> Sample | None:
    if protocol == "sora-v3":
        request = pad_report(16, [6, 0x12, 0, 0, 1])
        if device.send_feature_report(request) != len(request):
            return None
        for _ in range(4):
            sleep(0.03)
            raw = device.get_feature_report(6, length)
            if not raw:
                break
            if len(raw) == 16 and raw[:2] == [6, 0x12] and 1 <= raw[8] <= 100:
                return Sample(raw[8])
        return None
    if protocol == "nari":
        # USBPcap 中的状态页请求。充电时电量字段不是可用档位。
        packet = pad_report(64, [0xFF, 0x0A, 0, 0xFD, 4, 0x12, 0xF1, 2, 5])
        if device.send_feature_report(packet) <= 0:
            return None
        for _ in range(5):
            sleep(0.1)
            raw = device.get_feature_report(0xFF, length)
            if not raw:
                break
            if len(raw) != 64 or raw[:9] != [0xFF, 0x0F, 5, 0xFE, 0x12, 4, 0x1F, 8, 5]:
                continue
            if not (raw[12] or raw[13]):
                return None
            state, level = raw[11], raw[14]
            if state == 9:
                return Sample(None, charging=True)
            if state == 6 and level <= 100:
                return Sample(level, full=True)
            if state in (1, 2, 3) and level <= 100:
                return Sample(level)
        return None
    if protocol == "g930":
        request = pad_report(64, [0xFF, 9, 0, 0xFD, 0xF4, 0x10, 5, 0xB1, 0xBF, 0xA0, 4])
        if device.send_feature_report(request) <= 0:
            return None
        reply = None
        for attempt in range(3):
            if attempt:
                sleep(0.1)
            reply = device.get_feature_report(0xFF, length)
            if not reply:
                return None
        if reply and len(reply) == 64 and reply[0] == 0xFF and reply != request and 44 <= reply[13] <= 91:
            return Sample(round((reply[13] - 44) * 100 / 47))
        return None
    if protocol == "sora":
        if device.send_feature_report(pad_report(32, [5, 0x15, 0, 0, 1])) <= 0:
            return None
        sleep(0.015)
        raw = device.get_feature_report(5, length)
        if (len(raw) >= 13 and raw[:2] == [5, 0x15] and 1 <= raw[9] <= 100
                and (model.wired or raw[12] != 0)):
            return Sample(raw[9], bool(raw[10]))
        return None
    request = pad_report(65, [0, 0, 0, 2, 2, 0, 0x83])
    if device.send_feature_report(request) <= 0:
        return None
    akitsu = protocol == "akitsu-page"
    for attempt in range(5):
        sleep(0.1 if akitsu and attempt == 0 else 0.06)
        raw = device.get_feature_report(0, length)
        if akitsu and len(raw) == 64:
            raw = [0, *raw]
        if not raw:
            break
        if len(raw) != 65 or raw[0] or raw[2:7] != request[2:7]:
            continue
        status, charge, percent = raw[1], raw[7], raw[8]
        if akitsu:
            if status == 0xA0:
                return None
            if status in (0xA1, 0xA2) and charge in (0, 1) and 1 <= percent <= 100:
                return Sample(percent, charge == 1)
            continue
        if status == 0xA4:
            break
        if status == 0xA1 and charge in (0, 1, 2) and percent <= 100 and (percent or charge == 1):
            return Sample(percent, charge == 1, charge == 2)
    return None


def _chroma_property(device, prop, maximum) -> int | None:
    request = pad_report(64, [2, 0, 0x60, 0, 0, 0, 4, 0, 0, 0x80, prop])
    request[62] = reduce(xor, request[:62], 0)
    header = [2, 2, 0x60, 0, 0, 0, 5, 0, 0x80, 0x80, prop, 1, 1]
    frame = _write_and_receive(device, request, 64, lambda raw: len(raw) == 64 and raw[:13] == header
                               and raw[62] == reduce(xor, raw[1:62], 0) and raw[13] <= maximum)
    return frame[13] if frame is not None else None


def _query_astro(device, protocol, report_len) -> Sample | None:
    selector = [0, 2] if report_len == 65 else [2]

    def ask(command: list[int], min_payload: int):
        return _write_and_receive(device, pad_report(report_len, selector + command), report_len,
                                  lambda raw: len(raw) >= 3 + min_payload and raw[:2] == [2, 2]
                                  and min_payload <= (raw[2] & 0x3F) <= len(raw) - 3)

    link = ask([0x54], 1)
    if link is not None and link[3] & 3 == 0:
        return None
    if protocol == "astro-gen3":
        reply = ask([0x72, 1, 1], 16)
        if reply is None or reply[15:17] != [2, 4] or reply[18] != 0:
            return None
        battery = reply[17]
    else:
        reply = ask([0x7C], 1)
        if reply is None:
            return None
        battery = reply[3]
    level = battery & 0x7F
    return Sample(level, bool(battery & 0x80)) if level <= 100 else None


_SYN_MAX_DISCHARGE = [
    (4080, 100), (4040, 97), (4000, 92), (3960, 86), (3920, 78), (3900, 74), (3880, 70),
    (3840, 66), (3820, 63), (3800, 60), (3780, 53), (3760, 45), (3740, 34), (3720, 26),
    (3700, 20), (3680, 15), (3660, 11), (3640, 7), (3600, 3), (3500, 0),
]


def _query_keyboard_status(device, model, length, report_id=0) -> Sample | None:
    protocol = model.protocol
    if protocol in BYTECH_PROTOCOLS:
        packet = pad_report(64, [report_id, 0x87, 0, 0, 1])
        packet[-1] = (0xFF - sum(packet)) & 0xFF

        def matches(raw):
            if len(raw) != 64 or raw == packet or raw[:2] != [report_id, 0x87] or not 1 <= raw[7] <= 100:
                return False
            return protocol == "gravastar-k98" or (raw[2] == 0 and raw[4:6] == [1, 0] and 2 <= raw[6] <= 56)

        frame = _write_and_receive(device, packet, 64, matches)
        return Sample(frame[7], bool(frame[8] & 0xF0)) if frame else None

    page = 0x30 if protocol == "nut75" else 0x38 if length == 65 else 0x18
    packet = pad_report(length, [0, 0xAA, 0x10, page, 0, 0, 0, int(length == 65)])
    identity = ([0xA6, 0x38, 0x12, 0x27] if protocol == "aula-f87-c" else
                [0x45, 0x0C, 0x0A, 0x80])
    frame = _write_and_receive(device, packet, length, lambda raw: len(raw) == length - 1
                               and raw[:2] == [0x55, 0x10]
                               and (protocol == "nut75" or
                                    (raw[2:4] == [page, 0] and raw[12:16] == identity)))
    if frame is None or not 1 <= frame[25] <= 100:
        return None
    if protocol != "aula-f99":
        return Sample(frame[25])
    if frame[26] not in (0, 1):
        return None
    packet = pad_report(33, [0, 0xAA, 0x10, 0x18, 0x18, 0, 0, 1])
    continuation = _write_and_receive(device, packet, 33, lambda raw: len(raw) == 32
                                      and raw[:7] == [0x55, 0x10, 0x18, 0x18, 0, 0, 1])
    return Sample(frame[25], frame[26] == 1) if continuation else None


def _rk_r98_reply(device, command: int, payload_size: int) -> bytes | None:
    prefix = [0x13, command, 1, 0, payload_size]
    raw = _write_and_receive(device, build_compx_kb_request(command), 20,
                             lambda raw: len(raw) == 20 and raw[:5] == prefix
                             and raw[-1] == sum(raw[:-1]) & 255, timeout_ms=1000)
    return bytes(raw[5:5 + payload_size]) if raw is not None else None


def _query_output(device, model, input_len, output_len, *, report_id=0) -> Sample | None:
    protocol = model.protocol
    if protocol == "rk-r98":
        battery = _rk_r98_reply(device, 0x4A, 2)
        return Sample(battery[0]) if battery and 1 <= battery[0] <= 100 else None
    if spec := STATUS_REPORTS.get(protocol):
        return _query_fixed_status(device, spec)
    if protocol == "dareu-air":
        return _query_dareu_air(device)
    if protocol == "mchose-g3":
        status = _write_and_receive(device, pad_report(65, [0, 0x55, 0xED]), 65,
                                    lambda raw: len(raw) == 64 and raw[:2] == [0xAA, 0xED])
        if not status or status[8] not in (0, 2):
            return None
        packet = pad_report(65, [0, 0x55, 0x30, 0xA5, 0x0B, 0x2E, 1, 1, 1])
        frame = _write_and_receive(device, packet, 65, lambda raw: len(raw) == 64 and raw[:2] == [0xAA, 0x30])
        if frame and 1 <= frame[8] <= 100 and frame[9] in (0, 1):
            return Sample(max(10, ((frame[8] + 5) // 10) * 10), frame[9] == 1)
        return None
    if protocol == "lofree-flow":
        for command in (3, 4):
            packet = _compx_request(command)
            packet[5] = 0x80
            packet[-1] = (0x55 - sum(packet[:-1])) & 0xFF
            frame = _write_and_receive(device, packet, 17, lambda raw: len(raw) == 17
                                       and raw[:3] == [8, command, 0] and sum(raw) & 0xFF == 0x55
                                       and raw != packet)
            if not frame or not 1 <= frame[6] <= (1 if command == 3 else 100):
                return None
        return Sample(frame[6], frame[7] == 1)
    if protocol == "vgn-y2":
        frame = _write_and_receive(device, _compx_request(4), 17, lambda raw: _compx_reply(raw, 4)
                                   and raw[2:5] == [0, 0, 0] and raw[5] in (2, 4) and 1 <= raw[6] <= 100)
        return Sample(frame[6]) if frame else None
    if protocol in USB_PATH_PROTOCOLS:
        return _query_keyboard_status(device, model, output_len, report_id)
    if protocol == "compx":
        return _query_compx(device, model.wired)
    if protocol == "chroma":
        level = _chroma_property(device, 0x21, 100)
        return Sample(level, _chroma_property(device, 0x2A, 1) == 1) if level is not None else None
    if protocol.startswith("astro-"):
        return _query_astro(device, protocol, output_len)
    if protocol == "syn-max":
        frame = _write_and_receive(device, pad_report(65, [0, 0x8A, 7, 6, 1]), input_len,
                                   lambda raw: len(raw) >= 11 and raw[:4] == [0x8A, 0x83, 6, 2])
        if frame is not None:
            mv = int.from_bytes(bytes(frame[6:8]), "little")
            if not 3000 <= mv <= 4500:
                return None
            if frame[10] == 1:
                return Sample(None, charging=mv < 4180, full=mv >= 4180)
            if frame[10] == 0:
                return Sample(interpolate_voltage(mv, _SYN_MAX_DISCHARGE))
        return None
    if protocol in ("atk", "xiberia"):
        frame = _write_and_receive(device, pad_report(64, [0x55, 0x65, 1]), input_len,
                                   lambda raw: len(raw) == input_len and raw[:2] == [0x55, 0x65])
        if frame is None:
            return None
        level, state = frame[2:4]
        if state == 4 and level == 100:
            return Sample(100, full=True)
        if state == 2 and 1 <= level <= 100:
            return Sample(level)
        if protocol == "atk" and state == 3 and level <= 100:
            return Sample(level, charging=True)
        return None
    if protocol == "kone":
        frame = _write_and_receive(device, pad_report(65, [0, 0x90, 0x0A]), input_len,
                                   lambda raw: len(raw) == 64 and raw[:2] == [0x90, 0x0A])
        if frame is not None and frame[2] == 4 and frame[5] == frame[10] and 1 <= frame[5] <= 100:
            return Sample(frame[5])
        return None
    if output_len == 33:
        packet = pad_report(33, [0, 0x20, 1])
        packet[-1] = 0x21
        frame = _write_and_receive(device, packet, input_len,
                                   lambda raw: len(raw) == 32 and raw[:3] == [0x20, 1, 0]
                                   and raw[-1] == sum(raw[:-1]) & 0xFF and 1 <= raw[3] <= 100)
        return Sample(frame[3]) if frame else None
    packet = pad_report(65, [0, 0xAA, 0x10, 0x30, 0, 0, 0, 1])
    frame = _write_and_receive(device, packet, input_len,
                               lambda raw: len(raw) == 64 and raw[:2] == [0x55, 0x10] and raw[3:5] == [0, 0]
                               and raw[12:16] == [0x45, 0x0C, 0x39, 0x80]
                               and raw[24] == (0 if model.wired else 2) and 1 <= raw[25] <= 100)
    return Sample(frame[25]) if frame else None


class BatteryQueryReader:
    """每轮仅打开唯一匹配的厂商集合，轮询结束关闭句柄。"""

    def __init__(self) -> None:
        self._cache: dict[str, DeviceBattery] = {}
        self.disconnected_device_ids: set[str] = set()

    def clear(self) -> None:
        self._cache.clear()
        self.disconnected_device_ids.clear()

    def poll(self, snapshot: list[dict], provider_name: str) -> list[DeviceBattery]:
        self.disconnected_device_ids.clear()
        eligible = []
        for row in snapshot:
            identity = (row.get("vendor_id"), row.get("product_id"))
            variant = ADDITIONAL_MODELS.get(identity)
            model = (variant if variant and variant.usage == (row.get("usage_page"), row.get("usage"))
                     else MODELS.get(identity))
            if identity == (0x05AC, 0x024F) and row.get("product_string") == AJAZZ_AK820_MAX_RECEIVER:
                model = AJAZZ_AK820_MAX
            path = row.get("path")
            if model is None or not isinstance(path, bytes) or not path:
                continue
            usb_only = (identity in MARKET_MODELS or identity in FOLLOWUP_MODELS
                        or model in (AJAZZ_AK820_MAX, RK_R98_MODEL))
            if usb_only and is_bluetooth_hid(row):
                continue
            page, usage = model.usage
            actual_page = row.get("usage_page")
            if page != actual_page and not (model.protocol.startswith("astro-") and actual_page == 0xFF31):
                continue
            if usage is not None and usage != row.get("usage"):
                continue
            if model.interface is not None and model.interface != row.get("interface_number"):
                continue
            if model.product and model.product != row.get("product_string"):
                continue
            if model.protocol in USB_PATH_PROTOCOLS:
                identity = rb"vid_%04x&pid_%04x" % (row["vendor_id"], row["product_id"])
                if not re.fullmatch(re.escape(rb"\\?\hid#") + identity + rb"(?:&[a-z0-9_]+)*#[^#\x00]+(?:#[^#\x00]+)?",
                                    path.lower()):
                    continue
            if model.protocol == "mchose-g3":
                interface = row.get("interface_number")
                if (row.get("product_string") not in MCHOSE_G3_NAMES or type(interface) is not int
                        or not 0 <= interface <= 255
                        or rb"mi_%02x" % interface not in path.lower().split(b"#", 2)[1].split(b"&")):
                    continue
            if model.protocol == "aula-f87-c":
                product = str(row.get("product_string") or "").strip().casefold()
                if not product.startswith(AULA_F87_C_PREFIX) or ("dongle" in product) == model.wired:
                    continue
            if (row.get("vendor_id"), row.get("product_id")) == (0x3554, 0xF5D5):
                if row.get("manufacturer_string") != "CX" or b"&mi_01&col05#" not in path.lower():
                    continue
            caps = get_hid_report_lengths(path)
            if _fits_caps(model, caps):
                eligible.append({**row, "report_caps": caps, "query_model": model})

        readings = []
        cache = {}
        for (vid, pid, physical), rows in hid_physical_groups(eligible).items():
            if len({row["path"] for row in rows}) != 1:
                continue
            row = rows[0]
            model = row["query_model"]
            device_id = f"battery-query:{vid:04x}:{pid:04x}:{physical}"
            if model.protocol in ("lofree-flow", "ajazz-ak820-max", "rk-r98"):
                device_id += f":{model.protocol}"
            path, caps = row["path"], row["report_caps"]
            previous = self._cache.get(device_id)
            device = hid.device()
            sample = None
            confirmed = False
            try:
                device.open_path(path)
                get_descriptor = getattr(device, "get_report_descriptor", None)
                if get_descriptor is None:
                    continue
                descriptor = bytes(get_descriptor())
                if not _proves_reports(descriptor, path, model, caps):
                    continue
                if model is RK_R98_MODEL:
                    identity_reply = _rk_r98_reply(device, 5, 6)
                    if identity_reply is not None and identity_reply != bytes.fromhex("0A 00 00 00 00 46"):
                        self.disconnected_device_ids.add(device_id)
                        continue
                    confirmed = identity_reply is not None
                if model.protocol in FEATURE_PROTOCOLS:
                    sample = _query_feature(device, model.protocol, model, caps[2])
                elif model is not RK_R98_MODEL or confirmed:
                    report_id = 0
                    if model.protocol in BYTECH_PROTOCOLS:
                        report_id, = hid_descriptor_report_lengths(descriptor, output=True)
                    sample = _query_output(device, model, caps[0], caps[1], report_id=report_id)
            except OSError:
                pass
            finally:
                try:
                    device.close()
                except OSError:
                    pass

            if model is RK_R98_MODEL and not confirmed and previous is None:
                continue
            if sample is None and previous is not None:
                item = make_cached_device(previous, preserve_charging=bool(model.wired), status_detail="未收到有效电量回复")
                item.hid_path = path
                cache[device_id] = previous
            else:
                item = DeviceBattery(
                    device_id=device_id,
                    name=row["product_string"] if model.protocol == "mchose-g3" else model.name,
                    brand=model.brand, kind=model.kind, vid=vid, pid=pid,
                    connection_mode="有线" if model.wired else "2.4G", provider_name=provider_name, hid_path=path,
                    online=sample is not None, asleep=sample is None, stale=sample is None,
                    percent=sample.level if sample else None, charging=bool(sample and sample.charging),
                    full=bool(sample and sample.full), status_detail="" if sample else "未收到有效电量回复",
                )
                if sample is not None:
                    item.last_success_ts = item.timestamp
                if sample is not None or confirmed:
                    cache[device_id] = item
            readings.append(item)
        self._cache = cache
        return readings
