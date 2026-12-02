"""限定设备与报告格式的电量查询。固定上游修订见 SUPPORTED_DEVICES.md。"""

from __future__ import annotations

from dataclasses import dataclass
from functools import reduce
from operator import xor
from time import sleep

import hid

from .base import (
    DeviceBattery, KIND_HEADSET, KIND_KEYBOARD, KIND_MOUSE, get_hid_report_lengths,
    has_constant_hid_output, hid_descriptor_report_lengths, hid_drain, interpolate_voltage, make_cached_device, pad_report,
)
from .hid_topology import hid_physical_groups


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
MODELS: dict[tuple[int, int], Model] = {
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

DEDICATED_COMPX_IDS = {identity for identity, model in MODELS.items() if model.protocol == "compx"}
FEATURE_PROTOCOLS = {"page", "sora", "g930", "nari"}


@dataclass(frozen=True)
class Sample:
    level: int | None
    charging: bool = False
    full: bool = False


def _fits_caps(model: Model, caps: tuple[int, int, int]) -> bool:
    input_len, output_len, feature_len = caps
    protocol = model.protocol
    if protocol == "page":
        return feature_len == 65
    if protocol == "sora":
        return 32 <= feature_len <= 705
    if protocol in ("g930", "nari"):
        return feature_len == 64
    if protocol in ("atk", "xiberia"):
        return output_len == 64 and (22 <= input_len <= 64 if protocol == "atk" else input_len == 64)
    if protocol == "compx":
        return input_len == output_len == 17
    if protocol in ("chroma", "astro-gen4"):
        return input_len == output_len == 64
    if protocol == "astro-gen3":
        return input_len == output_len and input_len in (64, 65)
    if protocol in ("kone", "syn-max") or model.wired:
        return input_len == output_len == 65
    return input_len == output_len and input_len in (33, 65)


def _proves_reports(device, path: bytes, model: Model, caps: tuple[int, int, int]) -> bool:
    get_descriptor = getattr(device, "get_report_descriptor", None)
    if get_descriptor is None:
        return False
    raw = bytes(get_descriptor())
    protocol = model.protocol
    if protocol in FEATURE_PROTOCOLS:
        features = hid_descriptor_report_lengths(raw, feature=True)
        identifier, length = {"page": (0, 65), "g930": (0xFF, 64), "nari": (0xFF, 64), "sora": (5, 32)}[protocol]
        return features.get(identifier) == length

    inputs = hid_descriptor_report_lengths(raw)
    outputs = hid_descriptor_report_lengths(raw, output=True)
    if protocol.startswith("astro-"):
        return (len(inputs) == 1 and inputs == outputs and
                ((caps[1] == 64 and inputs == {2: 64}) or (caps[1] == 65 and inputs == {0: 65})))
    identifier = {"compx": 8, "atk": 0x55, "xiberia": 0x55, "kone": 0, "syn-max": 0, "ajazz": 0, "chroma": 2}[protocol]
    if inputs.get(identifier) != caps[0]:
        return False
    if outputs.get(identifier) == caps[1]:
        return True
    # MyFinder 的实机诊断证明这些耳机的 Output 0x55 可能只声明 Constant 项。
    return protocol in ("atk", "xiberia") and not outputs and has_constant_hid_output(path)


def _write_and_receive(device, request, input_len, filter_reply):
    hid_drain(device, input_len, max_reads=3, timeout_ms=5)
    if device.write(request) != len(request):
        return None
    for _ in range(8):
        raw = device.read(input_len, 65)
        if not raw:
            break
        if filter_reply(raw):
            return raw
    return None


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
    for _ in range(5):
        sleep(0.06)
        raw = device.get_feature_report(0, length)
        if not raw:
            break
        if len(raw) != 65 or raw[0] or raw[2:7] != request[2:7]:
            continue
        status, charge, percent = raw[1], raw[7], raw[8]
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


def _query_output(device, model, input_len, output_len) -> Sample | None:
    protocol = model.protocol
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

    def clear(self) -> None:
        self._cache.clear()

    def poll(self, snapshot: list[dict], provider_name: str) -> list[DeviceBattery]:
        eligible = []
        for row in snapshot:
            model = MODELS.get((row.get("vendor_id"), row.get("product_id")))
            path = row.get("path")
            if model is None or not isinstance(path, bytes) or not path:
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
            if (row.get("vendor_id"), row.get("product_id")) == (0x3554, 0xF5D5):
                if row.get("manufacturer_string") != "CX" or b"&mi_01&col05#" not in path.lower():
                    continue
            caps = get_hid_report_lengths(path)
            if _fits_caps(model, caps):
                eligible.append({**row, "report_caps": caps})

        readings = []
        cache = {}
        for (vid, pid, physical), rows in hid_physical_groups(eligible).items():
            if len({row["path"] for row in rows}) != 1:
                continue
            row = rows[0]
            model = MODELS[vid, pid]
            device_id = f"battery-query:{vid:04x}:{pid:04x}:{physical}"
            path, caps = row["path"], row["report_caps"]
            previous = self._cache.get(device_id)
            device = hid.device()
            sample = None
            try:
                device.open_path(path)
                if not _proves_reports(device, path, model, caps):
                    continue
                if model.protocol in FEATURE_PROTOCOLS:
                    sample = _query_feature(device, model.protocol, model, caps[2])
                else:
                    sample = _query_output(device, model, caps[0], caps[1])
            except OSError:
                pass
            finally:
                try:
                    device.close()
                except OSError:
                    pass

            if sample is None and previous is not None:
                item = make_cached_device(previous, preserve_charging=False, status_detail="未收到有效电量回复")
                item.hid_path = path
                cache[device_id] = previous
            else:
                item = DeviceBattery(
                    device_id=device_id, name=model.name, brand=model.brand, kind=model.kind, vid=vid, pid=pid,
                    connection_mode="有线" if model.wired else "2.4G", provider_name=provider_name, hid_path=path,
                    online=sample is not None, asleep=sample is None, stale=sample is None,
                    percent=sample.level if sample else None, charging=bool(sample and sample.charging),
                    full=bool(sample and sample.full), status_detail="" if sample else "未收到有效电量回复",
                )
                if sample is not None:
                    item.last_success_ts = item.timestamp
                    cache[device_id] = item
            readings.append(item)
        self._cache = cache
        return readings
