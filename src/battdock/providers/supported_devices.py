"""生成版本化的支持设备索引与设置页数据。运行 python -m providers.supported_devices。"""

from collections import defaultdict
from dataclasses import dataclass
import json
from pathlib import Path

from ..vgn_battery import KNOWN_DEVICES

from . import (
    battery_queries as queries, bluetooth_provider as bluetooth,
    controller_hid as controllers, corsair_hid as corsair, extra_brands as extra,
    hyperx_hid as hyperx, logitech_hidpp as logitech, passive_hid as passive,
    rapoo_hid as rapoo, razer_hid as razer, steelseries_hid as steel,
    vgn_provider as vgn, wireless_headsets as audio, wireless_keyboards as keyboards,
)
from .device_naming import VID_PID_OFFICIAL_NAMES

WIRELESS = "2.4GHz 无线连接"
USB = "USB 有线连接"
BLUETOOTH = "蓝牙连接"
HID = "对应 HID 接口"
KINDS = {
    "mouse": "鼠标",
    "headset": "耳机",
    "earbuds": "耳塞",
    "keyboard": "键盘",
    "gamepad": "游戏手柄",
    "speaker": "蓝牙音箱",
}
VERIFIED_HARDWARE = {"3554:FB3D", "3554:FB3E"}
DISPLAY_BRANDS = {
    "8BitDo": "8BitDo 八位堂", "AULA": "AULA 狼蛛", "AJAZZ": "AJAZZ 黑爵",
    "CHERRY": "CHERRY 樱桃", "Corsair": "Corsair 海盗船", "Edifier": "Edifier 漫步者",
    "Flydigi": "Flydigi 飞智", "GameSir": "GameSir 盖世小鸡", "Logitech": "Logitech 罗技",
    "MCHOSE": "MCHOSE 迈从", "Rapoo": "Rapoo 雷柏", "Razer": "Razer 雷蛇",
    "Sony": "Sony 索尼", "SteelSeries": "SteelSeries 赛睿",
}


@dataclass(frozen=True)
class Entry:
    brand: str
    name: str
    kind: str
    connection: str
    identifier: str
    adapter: str
    condition: str = ""


def _transport(wired: bool) -> str:
    return USB if wired else WIRELESS


def device_entries() -> list[Entry]:
    """以适配器匹配表为准。共享标识、运行时型号和系统服务保留其匹配条件。"""
    entries = []

    def add(adapter, identity, name, brand, kind, connection, condition=""):
        identifier = f"{identity[0]:04X}:{identity[1]:04X}" if isinstance(identity, tuple) else identity
        entries.append(Entry(brand, name, kind, connection, identifier, adapter, condition))

    for identity, (name, mode) in KNOWN_DEVICES.items():
        add("vgn_provider", identity, name.replace("DragonFly", "Dragonfly"), name.split()[0],
            "mouse", _transport(mode == "有线"))
    for identity, (name, brand, wired) in vgn.EXTRA_COMPX_MODELS.items():
        add("vgn_provider", identity, name, brand, "mouse", _transport(wired))
    for identity, name in vgn.MCHOSE_MODELS.items():
        add("vgn_provider", identity, name, "MCHOSE", "mouse", HID)
    for pid in rapoo.LEGACY_PIDS | rapoo.NORDIC_CABLE_PIDS.keys():
        add("rapoo_hid", (rapoo.RAPOO_VID, pid), VID_PID_OFFICIAL_NAMES[rapoo.RAPOO_VID, pid][0],
            "Rapoo", "mouse", _transport(pid in rapoo.WIRED_PIDS), "须接收有效被动电量报告")
    for identity, model in queries.CATALOG_MODELS:
        condition = f"限定产品串 `{model.product}`" if model.product else ""
        if model is queries.RK_R98_MODEL:
            condition = "共用接收器，须读到 R98Pro V2 身份回包"
        if model is queries.AJAZZ_AK820_MAX:
            condition += "，接口 3"
        if model.protocol == "aula-f87-c":
            condition = "限定 F87 Pro V2 C 产品串与接口 2"
        if model.protocol == "mchose-g3":
            condition = "限定 " + "、".join(queries.MCHOSE_G3_NAMES) + " 产品串"
        add("battery_queries", identity, model.name, model.brand, model.kind, _transport(model.wired),
            condition)
    for identity, model in passive.MODELS.items():
        name = {
            "incott": "Incott G23 V2 Pro", "inphic": "Inphic IN9 SLE", "eweadn": "EWEADN X23 Pro",
            "rainy": "WOB Rainy75 V2", "shine": "Veekos Shine 60", "pulse": "Sony PULSE Explore",
            "barracuda": "Razer Barracuda X (2022) YS-Tech",
        }[model.protocol]
        if identity == (0x1532, 0x1014):
            name = VID_PID_OFFICIAL_NAMES[identity][0]
        condition = "须接收有效电量报告"
        if model.product:
            condition += f"，限定产品串 `{model.product}`"
        add("passive_hid", identity, name, model.brand, model.kind, _transport(model.wired), condition)

    for pid, model in razer.RAZER_MODELS.items():
        add("razer_hid", (razer.RAZER_VID, pid), model.name, "Razer", model.kind, _transport(not model.wireless))
    for pid, (_, name, _, wired) in audio.RAZER_HEADSETS.items():
        add("wireless_headsets", (audio.RAZER_VID, pid), name, "Razer", "headset", _transport(wired))
    for pid, model in steel.MOUSE_MODELS.items():
        add("steelseries_hid", (steel.STEELSERIES_VID, pid), model.name, "SteelSeries",
            "mouse", _transport(not model.wireless))
    for pid, (_, name, _, _, _, kind) in steel.HEADSET_MODELS.items():
        add("steelseries_hid", (steel.STEELSERIES_VID, pid), name, "SteelSeries", kind, HID)
    for identity, (_, name, kind, _, _, _) in hyperx.HYPERX_DEVICES.items():
        conn = USB if identity == (hyperx.HP_VID, hyperx.HASTE_USB_PID) else HID
        add("hyperx_hid", identity, name, "HyperX", kind, conn)
    for pid, (name, *_) in logitech.LOGITECH_HEADSETS.items():
        add("logitech_hidpp", (logitech.LOGITECH_VID, pid), name, "Logitech", "headset", HID)
    for identity, (name, _) in VID_PID_OFFICIAL_NAMES.items():
        if identity[0] == logitech.LOGITECH_VID and 0xC000 <= identity[1] < 0xC500:
            kind = "keyboard" if identity[1] in logitech.DIRECT_KEYBOARDS else "mouse"
            add("logitech_hidpp", identity, name, "Logitech", kind, USB, "须暴露 HID++ 2.0 电量特性")
    for pid, (_, name, _, wired) in audio.CENTURION_HEADSETS.items():
        add("wireless_headsets", (logitech.LOGITECH_VID, pid), name, name.split()[0], "headset", _transport(wired))

    for pid, (name, kind) in corsair.CORSAIR_PERIPHERALS.items():
        add("corsair_hid", (corsair.CORSAIR_VID, pid), name, "Corsair", kind, HID)
    corsair_kinds = dict(corsair.CORSAIR_PERIPHERALS.values())
    for pid, name in corsair.SLIPSTREAM_RECEIVERS.items():
        add("corsair_hid", (corsair.CORSAIR_VID, pid), name or "Corsair SLIPSTREAM 接收器",
            "Corsair", corsair_kinds.get(name, "mouse"), WIRELESS, "须返回已配对设备的电量")
    for pid in corsair.VOID_HEADSET_PIDS:
        add("corsair_hid", (corsair.CORSAIR_VID, pid), "Corsair Void / HS70 Wireless",
            "Corsair", "headset", HID)
    for pid, (_, name, wired) in corsair.BRAGI_HEADSET_MODELS.items():
        add("corsair_hid", (corsair.CORSAIR_VID, pid), name, "Corsair", "headset", _transport(wired))
    for pid, (_, name, _) in corsair.BRAGI_V2_HEADSETS.items():
        add("corsair_hid", (corsair.CORSAIR_VID, pid), name, "Corsair", "headset", HID)

    for pid, model in extra.ASUS_MICE.items():
        add("extra_brands", (extra.ASUS_VID, pid), model.name, "ASUS ROG", "mouse", _transport(model.is_wired))
    for pid, (name, wired, _) in extra.ASUS_KEYBOARDS.items():
        add("extra_brands", (extra.ASUS_VID, pid), name, "ASUS ROG", "keyboard", _transport(wired))
    add("extra_brands", (extra.ASUS_VID, extra.ASUS_OMNI_PID), "ASUS ROG Omni 接收器",
        "ASUS ROG", "mouse", WIRELESS, "须返回已配对设备的电量")
    add("extra_brands", (extra.ASUS_VID, extra.ASUS_SPEEDNOVA_PID), "ROG Harpe II Ace",
        "ASUS ROG", "mouse", WIRELESS, "经 SpeedNova 8K 接收器读取")
    omni_id = f"{extra.ASUS_VID:04X}:{extra.ASUS_OMNI_PID:04X}"
    for pid, name in extra.OMNI_MICE_NAMES.items():
        add("extra_brands", f"{omni_id} → {pid:04X}", name, "ASUS ROG", "mouse", WIRELESS, "由接收器回包识别")
    for pid, (name, _) in extra.OMNI_KEYBOARDS_INFO.items():
        add("extra_brands", f"{omni_id} → {pid:04X}", name, "ASUS ROG", "keyboard", WIRELESS, "由接收器回包识别")
    for pid, (name, protocol) in extra.ASUS_HEADSETS.items():
        add("extra_brands", (extra.ASUS_VID, pid), name, "ASUS ROG",
            "earbuds" if protocol.startswith("cetra") else "headset", HID)
    for pid, (name, protocol) in extra.SONY_INZONE_MODELS.items():
        add("extra_brands", (extra.SONY_VID, pid), name, "Sony", "earbuds" if protocol == "buds" else "headset", WIRELESS)

    for pid in controllers.DUALSHOCK_PIDS | controllers.DUALSENSE_PIDS:
        identity = (controllers.SONY_VID, pid)
        conn = WIRELESS if pid == controllers.SONY_DONGLE else f"{USB} / {BLUETOOTH}"
        add("controller_hid", identity, VID_PID_OFFICIAL_NAMES[identity][0], "Sony", "gamepad", conn,
            "须接收完整电量报告")
    for identity, query in controllers.USB_QUERIES.items():
        add("controller_hid", identity, VID_PID_OFFICIAL_NAMES[identity][0],
            query.brand, "gamepad", _transport(query.mode == "有线"))

    for table in (audio.JBL_INFO_MODELS, audio.JBL_LEGACY_MODELS):
        for pid, (_, name, mode_or_iface) in table.items():
            conn = _transport(mode_or_iface) if table is audio.JBL_INFO_MODELS else HID
            add("wireless_headsets", (0x0ECB, pid), name, "JBL", "headset", conn)
    for identity, (_, name, brand, wired) in audio.AIROHA_RACE_HEADSETS.items():
        add("wireless_headsets", identity, name, brand, "headset", _transport(wired))
    for identity, (_, name, brand, _, _) in audio.CMEDIA_5565_HEADSETS.items():
        add("wireless_headsets", identity, name, brand, "headset", WIRELESS)
    for pid, (_, name, _, _) in audio.JABRA_HEADSETS.items():
        add("wireless_headsets", (0x0B0E, pid), name, "Jabra", "headset", HID)
    for brand, name, identities in (
        ("ASTRO", "ASTRO A50 Gen 4", [(0x9886, 0x002C)]),
        ("ASTRO", "ASTRO A50 / A50 X", [(0x046D, 0x0B1C), (0x046D, 0x0B0B)]),
        ("EPOS", "EPOS H3PRO Hybrid", [(0x1395, 0x0303), (0x1395, 0x0101)]),
        ("Lenovo", "Lenovo Wireless VoIP Headset", [(0x17EF, 0xA07D)]),
        ("Alienware", "Alienware AW920H", [(0x413C, 0xA515)]),
        ("Poly", "Poly Voyager (BT600)", [(0x047F, 0x02EE), (0x047F, 0x02F7)]),
        ("Poly", "Poly Voyager Focus 2 / BT700", [(0x047F, audio.POLY_BT700)]),
        ("Fractal Design", "Fractal Design Scape", [(0x36BC, 0x0001), (0x36BC, 0x2001)]),
        ("MOONDROP", "MOONDROP GM01 Pro", [(0x35D8, 0x0133)]),
        ("MCHOSE", "MCHOSE V9 Pro 2", [(0x3837, 0x6011)]),
        ("VGN", "VGN OMNISOUND", [(0x372E, 0x10BB)]),
        ("Sony", "Sony PULSE 3D", [(0x054C, 0x0D5E)]),
        ("Edifier", "Edifier Halo Space", [(0x2D99, 0xE049)]),
    ):
        for identity in identities:
            add("wireless_headsets", identity, name, brand, "headset", HID)

    for identity, (name, brand, _, _) in keyboards.COMPX_KB_RECEIVERS.items():
        add("wireless_keyboards", identity, name, brand, "keyboard", WIRELESS)
    for code, (name, brand) in keyboards.COMPX_KB_MODEL_CODES.items():
        add("wireless_keyboards", code.hex().upper(), name, brand, "keyboard", WIRELESS,
            "由支持型号查询的 CompX BY 接收器回包识别")
    for identity, (name, brand, _, wired, _) in keyboards.EVISION_KEYBOARDS.items():
        add("wireless_keyboards", identity, name, brand, "keyboard", _transport(wired),
            "ATK Z87 须匹配产品串" if name == "ATK Z87" else "")
    for product, (name, brand, _) in keyboards.EVISION_5088_NAMES.items():
        for pid, conn in ((0x5088, WIRELESS), (0x5055, USB)):
            add("wireless_keyboards", (0x320F, pid), name, brand, "keyboard", conn, f"限定产品串 `{product}`")
    for identity, (_, _, requires_interface_three) in keyboards.SONIX_DONGLES.items():
        condition = "型号取自产品串，须匹配协议集合与有效报告"
        if requires_interface_three:
            condition += "，仅接口 3"
        add("wireless_keyboards", identity, "SONiX 2.4G 无线键盘", "SONiX", "keyboard", WIRELESS,
            condition)
    # BrimDeck SonixQuery.cs 记录的同一接收器上两款可查询的型号。
    if (0x0C45, 0xFEFE) in keyboards.SONIX_DONGLES:
        for name, brand in (("EWEADN X87", "EWEADN"), ("AULA F87 Pro V2D", "AULA")):
            add("wireless_keyboards", (0x0C45, 0xFEFE), name, brand, "keyboard", WIRELESS,
                "共享接收器，接口 3，须有有效电量回包")
    add("wireless_keyboards", (0x05AC, 0x024F), "AULA F108 Pro", "AULA", "keyboard", WIRELESS,
        f"限定产品串 `{keyboards.AULA_F108_RECEIVER_NAME}`、接口 3")
    for identity in keyboards.RONGYUAN_RECEIVERS:
        add("wireless_keyboards", identity, "Rongyuan 2.4G 无线键盘", "Rongyuan", "keyboard", WIRELESS,
            "型号取自产品串，须匹配协议集合与有效报告")
    for identity, brand, name, conn in (
        ((0x1A2C, 0x8FFF), "Semico", "Semico 2.4G 无线键盘", WIRELESS),
        ((0x1A2C, 0xA034), "Attack Shark", "Attack Shark X98", USB),
        ((0x1A2C, 0xA036), "AJAZZ", "AJAZZ AK820 Max Plus", USB),
        ((0x3837, 0x1015), "MCHOSE", "MCHOSE K87 V3", WIRELESS),
        ((0x413C, 0x211D), "Alienware", "Alienware Pro Wireless Gaming Keyboard", HID),
        ((0x36B0, 0x3002), "URX", "URX Core75", WIRELESS),
    ):
        add("wireless_keyboards", identity, name, brand, "keyboard", conn)
    for pid, name in keyboards.APPLE_MAGIC_KB_PIDS.items():
        for vid in (0x004C, 0x05AC):
            add("wireless_keyboards", (vid, pid), name, "Apple", "keyboard", BLUETOOTH, "须暴露蓝牙 HID Input 90")
    for model, (name, kind) in bluetooth.APPLE_AUDIO_MODELS.items():
        brand = "Apple" if name.startswith("AirPods") else "Beats"
        add("bluetooth_provider", f"BLE {bluetooth.APPLE_COMPANY_ID:04X}/{model:04X}", name, brand, kind,
            "BLE（需可选 WinRT 组件）", "Windows 标准蓝牙电量另见通用条目")

    for kind, label in KINDS.items():
        if kind in ("mouse", "keyboard", "headset"):
            add("standard_hid", "HID 0006:0020", "标准 HID " + label, "通用协议", kind,
                "USB / 2.4GHz（设备须提供电量）", "须有 Battery Strength 特征报告")
        if kind in ("mouse", "keyboard", "headset", "gamepad", "speaker"):
            bt_name = f"标准{label}" if label.startswith("蓝牙") else f"标准蓝牙{label}"
            add("bluetooth_provider", "Windows BatteryLevel", bt_name, "通用协议", kind,
                "蓝牙（Windows 须提供电量）", "须由 Windows 上报电量属性")
        if kind in ("mouse", "keyboard"):
            add("logitech_hidpp", "HID++ 2.0", "Logitech HID++ 2.0 " + label, "Logitech", kind,
                "2.4GHz / USB（设备须提供电量）", "须暴露电量特性，接收器由槽位回包识别")
    # 旧清单中的常见系列按系统通用能力展示，避免把品牌名当成独占协议的匹配条件。
    for kind, name in (
        ("headset", "Sony WH/WF、iKF、Edifier 漫步者、Bose、Marshall 等蓝牙音频"),
        ("keyboard", "Keychron、NuPhy、Akko、Royal Kludge 等蓝牙键盘"),
        ("speaker", "JBL Flip/Charge/Go/Clip/Pulse/Xtreme、Bose SoundLink、Marshall、Sony SRS 等蓝牙音箱"),
    ):
        add("bluetooth_provider", "Windows BatteryLevel", name, "通用协议", kind,
            "蓝牙（Windows 须提供电量）", "仅在 Windows 提供有效电量属性时可读")
    for kind, name in (
        ("mouse", "MX Master / MX Anywhere / G502 / G304 / G305 / G903"),
        ("keyboard", "MX Keys / MX Mechanical"),
    ):
        add("logitech_hidpp", "HID++ 2.0", name, "Logitech", kind,
            "2.4GHz / USB（设备须提供电量）", "须暴露 HID++ 2.0 电量特性")
    add("xinput_provider", "XInput", "Xbox / XInput 无线手柄", "通用协议", "gamepad",
        "无线（XInput 须提供电量）", "须由 XInput 暴露无线电池状态")

    return sorted(entries, key=lambda e: (e.brand.casefold(), e.name.casefold(), e.kind, e.identifier, e.condition))


def build_ui_catalog(entries: list[Entry] | None = None) -> list[dict]:
    """构建支持设备清单 JSON 数据（供前端点击「查看清单」时按需懒加载）。"""
    rows = entries if entries is not None else device_entries()
    groups = defaultdict(dict)
    for entry in rows:
        kind = "headset" if entry.kind == "earbuds" else entry.kind
        brand = DISPLAY_BRANDS.get(entry.brand, entry.brand)
        groups[brand].setdefault((entry.name, kind), set()).add(entry.connection)

    return [
        {
            "brand": brand,
            "items": [
                {"name": name, "kind": kind, "conn": " / ".join(sorted(connections - {HID} or connections))}
                for (name, kind), connections in items.items()
            ],
        }
        for brand, items in groups.items()
    ]


def _ui_json(entries: list[Entry]) -> str:
    return json.dumps(build_ui_catalog(entries), ensure_ascii=False, indent=2) + "\n"


def _markdown_data(entries: list[Entry]) -> str:
    grouped = defaultdict(set)
    for e in entries:
        status = "已通过实体设备验证" if e.identifier in VERIFIED_HARDWARE else "协议已实现，待真机验证"
        grouped[e.brand, e.name, e.kind, e.connection, e.adapter, status, e.condition].add(e.identifier)
    lines = [
        "| 品牌 | 型号或匹配范围 | 分类 | 连接方式 | 标识 | 适配器 | 验证状态 | 附加条件 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for (brand, name, kind, connection, adapter, status, condition), identifiers in grouped.items():
        ids = "、".join(f"`{identifier}`" for identifier in sorted(identifiers))
        lines.append(f"| {brand} | {name} | {KINDS[kind]} | {connection} | {ids} | `{adapter}.py` | {status} | {condition or '—'} |")
    return "\n".join(lines)


def render_catalogs(root: Path | None = None) -> dict[Path, str]:
    """同步更新仓库根目录 SUPPORTED_DEVICES.md 与包内 ui/supported_devices.json。"""
    repo_root = Path(root) if root is not None else Path(__file__).resolve().parents[3]
    package_root = Path(__file__).resolve().parents[1]
    entries = device_entries()
    result: dict[Path, str] = {}

    md_path = repo_root / "SUPPORTED_DEVICES.md"
    md_text = md_path.read_text(encoding="utf-8")
    start, end = "<!-- BEGIN DEVICE INVENTORY -->", "<!-- END DEVICE INVENTORY -->"
    before, remainder = md_text.split(start + "\n", 1)
    _, after = remainder.split("\n" + end, 1)
    result[md_path] = f"{before}{start}\n{_markdown_data(entries)}\n{end}{after}"

    result[package_root / "ui" / "supported_devices.json"] = _ui_json(entries)
    return result


if __name__ == "__main__":
    for target, content in render_catalogs().items():
        target.write_text(content, encoding="utf-8")
