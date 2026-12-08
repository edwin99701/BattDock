"""独立、可维护的设备显示名称规范化与连接状态文案映射层。

设计原则：
1. 保留底层读取的原始设备名称（raw_name），仅对面向用户的标准显示名称进行规范化，
   绝不影响底层 VID/PID 识别、HID/蓝牙通信协议与电量读取。
2. 优先依据精确 (VID, PID) 映射与已核实的固件型号表进行映射，绝不凭模糊子串猜测具体型号，
   严格区分不同型号（例如 Logitech G Pro 2 Lightspeed 与 Logitech G Pro X Superlight 2）。
3. 严禁对任意字符串执行简单 .title()；仅对明确识别的全大写硬件名按词表做自然大小写规范，
   并保留 VGN / VXE / ATK / ASUS / ROG / JBL / HyperX / SteelSeries / AirPods / WH-1000XM5 等官方写法。
4. 记录各品牌官方来源链接，便于在 SUPPORTED_DEVICES.md 中追溯核实依据。
"""

from __future__ import annotations

import re
from typing import Optional

from .battery_queries import AJAZZ_AK820_MAX, FOLLOWUP_MODELS, MARKET_MODELS, RK_R98_MODEL

# 各品牌官方产品与支持主页（用于数据库来源记录与核实追溯）
OFFICIAL_BRAND_SOURCES: dict[str, str] = {
    "VGN": "https://www.vgnlab.com/",
    "VXE": "https://www.atk.store/",
    "ATK": "https://www.atk.store/",
    "MCHOSE": "https://www.mchose.store/",
    "LAMZU": "https://lamzu.com/",
    "Rapoo": "https://www.rapoo.com/",
    "Logitech": "https://www.logitechg.com/",
    "Razer": "https://www.razer.com/",
    "SteelSeries": "https://steelseries.com/",
    "Corsair": "https://www.corsair.com/",
    "HyperX": "https://hyperx.com/",
    "ASUS": "https://rog.asus.com/",
    "Sony": "https://www.sony.com/",
    "GameSir": "https://gamesir.com/",
    "8BitDo": "https://www.8bitdo.com/",
    "Flydigi": "https://www.flydigi.com/",
    "Edifier": "https://www.edifier.com/",
    "Poly": "https://www.hp.com/poly",
    "Apple": "https://www.apple.com/",
    "AULA": "https://www.aulastar.com/",
    "AJAZZ": "https://www.a-jazz.com/",
    "Attack Shark": "https://attackshark.com/",
    "CHERRY": "https://www.cherry.de/",
    "EPOMAKER": "https://epomaker.com/",
    "EWEADN": "https://www.eweadn.com/",
    "Redragon": "https://www.redragonzone.com/",
    "Alienware": "https://www.dell.com/alienware",
    "ASTRO": "https://www.logitechg.com/astro",
    "JBL": "https://www.jbl.com/",
    "EPOS": "https://www.eposaudio.com/",
    "Audeze": "https://www.audeze.com/",
    "AKG": "https://www.akg.com/",
    "Skullcandy": "https://www.skullcandy.com/",
    "FIFINE": "https://fifinemicrophone.com/",
    "Lenovo": "https://www.lenovo.com/",
}

# 1. 精确 (VID, PID) -> 官方规范显示名称（优先级最高）
VID_PID_OFFICIAL_NAMES: dict[tuple[int, int], tuple[str, str]] = {
    # VGN (已实机验证核心型号)
    (0x3554, 0xFB3E): ("VGN Dragonfly F2 Pro Max", "https://www.vgnlab.com/"),
    (0x3554, 0xFB3D): ("VGN Dragonfly F2 Pro Max", "https://www.vgnlab.com/"),
    # Logitech G 无线耳机（修正历史全大写 PRO）
    (0x046D, 0x0A66): ("Logitech G533 Wireless", "https://www.logitechg.com/"),
    (0x046D, 0x0AC4): ("Logitech G535 Lightspeed", "https://www.logitechg.com/"),
    (0x046D, 0x0A5C): ("Logitech G633", "https://www.logitechg.com/"),
    (0x046D, 0x0A89): ("Logitech G635", "https://www.logitechg.com/"),
    (0x046D, 0x0A5B): ("Logitech G933", "https://www.logitechg.com/"),
    (0x046D, 0x0A87): ("Logitech G935", "https://www.logitechg.com/"),
    (0x046D, 0x0AB5): ("Logitech G733 Lightspeed", "https://www.logitechg.com/"),
    (0x046D, 0x0AFE): ("Logitech G733 Lightspeed", "https://www.logitechg.com/"),
    (0x046D, 0x0B1F): ("Logitech G733 Lightspeed", "https://www.logitechg.com/"),
    (0x046D, 0x0AA7): ("Logitech G Pro Wireless Headset", "https://www.logitechg.com/"),
    (0x046D, 0x0AAA): ("Logitech G Pro X Wireless", "https://www.logitechg.com/"),
    (0x046D, 0x0ABA): ("Logitech G Pro X Wireless", "https://www.logitechg.com/"),
    (0x046D, 0x0AFB): ("Logitech G Pro X 2 Lightspeed", "https://www.logitechg.com/"),
    (0x046D, 0x0AFC): ("Logitech G Pro X 2 Lightspeed", "https://www.logitechg.com/"),
    # Solaar 的 C33E 直连键盘 HID++ 设备报告。
    (0x046D, 0xC33E): ("Logitech G915", OFFICIAL_BRAND_SOURCES["Logitech"]),
    (0x38A6, 0x2712): ("AULA F87 Pro V2 C", OFFICIAL_BRAND_SOURCES["AULA"]),
    (0x391D, 0x2A03): ("VGN V98 Pro V4", OFFICIAL_BRAND_SOURCES["VGN"]),
    # Logitech 已知有线/直连精确 PID（严格区分 G Pro 2 Lightspeed 与 G Pro X Superlight 2）
    (0x046D, 0xC088): ("Logitech G Pro Wireless", "https://www.logitechg.com/"),
    (0x046D, 0xC094): ("Logitech G Pro X Superlight", "https://www.logitechg.com/"),
    (0x046D, 0xC09B): ("Logitech G Pro X Superlight 2", "https://www.logitechg.com/products/gaming-mice/pro-x2-superlight-wireless-mouse.html"),
    (0x046D, 0xC0A4): ("Logitech G Pro 2 Lightspeed", "https://www.logitechg.com/products/gaming-mice/pro-2-lightspeed.html"),
    # openrazer/openrazer：daemon/openrazer_daemon/hardware/mouse.py。
    (0x1532, 0x006F): ("Razer Lancehead Wireless", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x0070): ("Razer Lancehead Wireless", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x0072): ("Razer Mamba Wireless", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x0073): ("Razer Mamba Wireless", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x0077): ("Razer Pro Click", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x0080): ("Razer Pro Click", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x009C): ("Razer DeathAdder V2 X HyperSpeed", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x00B4): ("Razer Naga V2 HyperSpeed", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x00B9): ("Razer Basilisk V3 X HyperSpeed", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x00C7): ("Razer Pro Click V2 Vertical Edition", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x00C8): ("Razer Pro Click V2 Vertical Edition", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x00D0): ("Razer Pro Click V2", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x00D1): ("Razer Pro Click V2", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x00D6): ("Razer Basilisk V3 Pro 35K Phantom Green Edition", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x00D7): ("Razer Basilisk V3 Pro 35K Phantom Green Edition", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x00DA): ("Razer Cobra HyperSpeed", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x00DB): ("Razer Cobra HyperSpeed", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x00DE): ("Razer Viper V3 Pro SE", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x00DF): ("Razer Viper V3 Pro SE", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x0550): ("Razer Barracuda X (2022)", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x1014): ("Razer BlackShark V2 Pro (PlayStation)", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x051C): ("Razer Nari", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x0536): ("Razer Barracuda X (2021)", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1532, 0x0574): ("Razer Barracuda X Chroma", OFFICIAL_BRAND_SOURCES["Razer"]),
    (0x1038, 0x2317): ("SteelSeries Arctis GameBuds X", OFFICIAL_BRAND_SOURCES["SteelSeries"]),
    (0x1038, 0x22AB): ("SteelSeries Arctis Nova 7", OFFICIAL_BRAND_SOURCES["SteelSeries"]),
    # 本轮只读协议来源及 VID/PID 分组见 SUPPORTED_DEVICES.md 第 11 节。
    (0x046D, 0x0A1F): ("Logitech G930", OFFICIAL_BRAND_SOURCES["Logitech"]),
    (0x9886, 0x0015): ("ASTRO A50 Gen 3", OFFICIAL_BRAND_SOURCES["ASTRO"]),
    (0x9886, 0x002A): ("ASTRO A50 Gen 4", OFFICIAL_BRAND_SOURCES["ASTRO"]),
    (0x9886, 0x002D): ("ASTRO A50 Gen 4", OFFICIAL_BRAND_SOURCES["ASTRO"]),
    (0x03F0, 0x0FCC): ("HyperX Cloud III Wireless", OFFICIAL_BRAND_SOURCES["HyperX"]),
    (0x03F0, 0x0795): ("HyperX Cloud II Core Wireless", OFFICIAL_BRAND_SOURCES["HyperX"]),
    (0x0951, 0x173F): ("HyperX Cloud Core Wireless DTS", OFFICIAL_BRAND_SOURCES["HyperX"]),
    (0x373B, 0x1262): ("ATK N9 V2 Ultimate", OFFICIAL_BRAND_SOURCES["ATK"]),
    (0x373B, 0x12D4): ("ATK N9 V2 Pro", OFFICIAL_BRAND_SOURCES["ATK"]),
    (0x373B, 0x12D6): ("ATK N9 V2 Ultra", OFFICIAL_BRAND_SOURCES["ATK"]),
    (0x0C45, 0x8039): ("AJAZZ AK980 PRO", OFFICIAL_BRAND_SOURCES["AJAZZ"]),
    # Sapd/HeadsetControl：lib/device.hpp、lib/devices/audeze_maxwell.hpp、lib/devices/audeze_maxwell2.hpp。
    (0x3329, 0x4B1E): ("Audeze Maxwell", OFFICIAL_BRAND_SOURCES["Audeze"]),
    (0x3329, 0x4BA9): ("Audeze Maxwell 2 ANC", OFFICIAL_BRAND_SOURCES["Audeze"]),
    # torvalds/linux：drivers/hid/hid-ids.h、drivers/hid/hid-playstation.c。
    (0x054C, 0x05C4): ("Sony DualShock 4 v1", OFFICIAL_BRAND_SOURCES["Sony"]),
    (0x054C, 0x09CC): ("Sony DualShock 4 v2", OFFICIAL_BRAND_SOURCES["Sony"]),
    (0x054C, 0x0BA0): ("Sony DualShock 4 (USB 接收器)", OFFICIAL_BRAND_SOURCES["Sony"]),
    (0x054C, 0x0CE6): ("Sony DualSense", OFFICIAL_BRAND_SOURCES["Sony"]),
    (0x054C, 0x0DF2): ("Sony DualSense Edge", OFFICIAL_BRAND_SOURCES["Sony"]),
    # qu1ncky/BatteryTray：src/providers/devices/controllers.rs。
    (0x3537, 0x1098): ("GameSir Nova 2 / Nova 2 Lite", OFFICIAL_BRAND_SOURCES["GameSir"]),
    (0x3537, 0x100F): ("GameSir Nova 2 Lite", OFFICIAL_BRAND_SOURCES["GameSir"]),
    (0x3537, 0x103E): ("GameSir Super Nova / Tarantula Pro", OFFICIAL_BRAND_SOURCES["GameSir"]),
    (0x2DC8, 0x6013): ("8BitDo Ultimate 2 Wireless", OFFICIAL_BRAND_SOURCES["8BitDo"]),
    (0x2DC8, 0x310B): ("8BitDo Ultimate 2 Wireless", OFFICIAL_BRAND_SOURCES["8BitDo"]),
    (0x37D7, 0x2501): ("Flydigi Apex 5", OFFICIAL_BRAND_SOURCES["Flydigi"]),
    (0x37D7, 0x2502): ("Flydigi Apex 6", OFFICIAL_BRAND_SOURCES["Flydigi"]),
    # OpenMouse-Project/mouse-protocol：docs/rapoo-vt9-pro-testing.md。
    # qu1ncky/BatteryTray：src/providers/devices/passive_mice.rs。
    (0x24AE, 0x1205): ("Rapoo VT9 Pro", OFFICIAL_BRAND_SOURCES["Rapoo"]),
    (0x24AE, 0x4405): ("Rapoo VT9 Pro", OFFICIAL_BRAND_SOURCES["Rapoo"]),
    (0x24AE, 0x1414): ("Rapoo VT9", OFFICIAL_BRAND_SOURCES["Rapoo"]),
    (0x24AE, 0x4614): ("Rapoo VT9", OFFICIAL_BRAND_SOURCES["Rapoo"]),
    (0x24AE, 0x1417): ("Rapoo VT3 MAX", OFFICIAL_BRAND_SOURCES["Rapoo"]),
    (0x24AE, 0x4617): ("Rapoo VT3 MAX", OFFICIAL_BRAND_SOURCES["Rapoo"]),
    # MoFeng2223/BrimDeck：src/BrimDeck.Core/Brands/Edifier.cs。
    (0x2D99, 0xE049): ("Edifier Halo Space", OFFICIAL_BRAND_SOURCES["Edifier"]),
    # Sapd/HeadsetControl：lib/devices/plantronics_bt700.hpp。
    (0x047F, 0x02E6): ("Poly Voyager Focus 2 (BT700)", OFFICIAL_BRAND_SOURCES["Poly"]),
    # wushuai0802/myfinder-device-battery：engine/upstream-protocols.md。
    (0x3837, 0x600A): ("MCHOSE V9 Turbo+", OFFICIAL_BRAND_SOURCES["MCHOSE"]),
    # qu1ncky/BatteryTray：src/providers/devices/hyperx.rs。
    (0x03F0, 0x048E): ("HyperX Pulsefire Haste Wireless", OFFICIAL_BRAND_SOURCES["HyperX"]),
    # Sony INZONE
    (0x054C, 0x0EBF): ("Sony INZONE H5", "https://www.sony.com/"),
    (0x054C, 0x0FA8): ("Sony INZONE H9 II", "https://www.sony.com/"),
    (0x054C, 0x0EC2): ("Sony INZONE Buds", "https://www.sony.com/"),
    # 第三轮的固定协议出处见 SUPPORTED_DEVICES.md。共享 PID 仅走精确名称或报告识别。
    (0x24AE, 0x1411): ("Rapoo VT3S", OFFICIAL_BRAND_SOURCES["Rapoo"]),
    (0x04F3, 0x026F): ("EWEADN X23 Pro", OFFICIAL_BRAND_SOURCES["EWEADN"]),
    (0x36B0, 0x3071): ("WOB Rainy75 V2", "https://www.wobkey.com/"),
    (0x7768, 0x642C): ("Inphic IN9 SLE", "https://www.inphic.com/"),
    (0x7768, 0x6D2C): ("Inphic IN9 SLE", "https://www.inphic.com/"),
}

# 专用状态查询的型号沿用适配器映射。共享接收器使用下面的精确产品串。
VID_PID_OFFICIAL_NAMES.update({
    identity: (model.name, OFFICIAL_BRAND_SOURCES.get(model.brand, ""))
    for identity, model in (*MARKET_MODELS.items(), *FOLLOWUP_MODELS.items())
})

# 2. 精确原始固件/蓝牙报告名称（去首尾空白并转大写作为精确键，绝不做模糊子串匹配）
EXACT_RAW_NAME_MAP: dict[str, str] = {
    # 这些接收器 VID/PID 为共享值，按上游协议证明的产品串规范显示。
    "F99 MAX DONGLE": "AULA F99 MAX",
    "NUT75 2.4G": "WEIKAV NUT75",
    "INCOTT 8K WIRELESS MOUSE": "Incott 8K Wireless Mouse",
    "VEEKOS 2.4G WIRELESS KEYBOARD": "Veekos Shine 60",
    "PULSE EXPLORE": "Sony PULSE Explore",
    "POWERBEATS FIT": "Powerbeats Fit",
    "AIRPODS MAX USB-C": "AirPods Max (USB-C)",
    # MoFeng2223/BrimDeck：src/BrimDeck.Core/Brands/SonixQuery.cs。此 VID/PID 为共享值。
    "F108PRO DONGLE": "AULA F108 Pro",
    AJAZZ_AK820_MAX.product.upper(): AJAZZ_AK820_MAX.name,
    RK_R98_MODEL.name.upper(): RK_R98_MODEL.name,
    # Logitech HID++ 0x0005 常见官方全大写固件名（严格区分不同型号）
    "PRO 2 LIGHTSPEED": "Logitech G Pro 2 Lightspeed",
    "G PRO 2 LIGHTSPEED": "Logitech G Pro 2 Lightspeed",
    "LOGITECH G PRO 2 LIGHTSPEED": "Logitech G Pro 2 Lightspeed",
    "PRO X SUPERLIGHT 2": "Logitech G Pro X Superlight 2",
    "G PRO X SUPERLIGHT 2": "Logitech G Pro X Superlight 2",
    "LOGITECH G PRO X SUPERLIGHT 2": "Logitech G Pro X Superlight 2",
    "PRO X SUPERLIGHT 2 DEX": "Logitech G Pro X Superlight 2 DEX",
    "PRO X SUPERLIGHT": "Logitech G Pro X Superlight",
    "G PRO X SUPERLIGHT": "Logitech G Pro X Superlight",
    "LOGITECH G PRO X SUPERLIGHT": "Logitech G Pro X Superlight",
    "PRO WIRELESS": "Logitech G Pro Wireless",
    "G PRO WIRELESS": "Logitech G Pro Wireless",
    "G PRO WIRELESS HEADSET": "Logitech G Pro Wireless Headset",
    "LOGITECH G PRO WIRELESS HEADSET": "Logitech G Pro Wireless Headset",
    "LOGITECH G PRO X WIRELESS": "Logitech G Pro X Wireless",
    "LOGITECH G PRO X 2 LIGHTSPEED": "Logitech G Pro X 2 Lightspeed",
    "G502 LIGHTSPEED": "Logitech G502 Lightspeed",
    "G502 X LIGHTSPEED": "Logitech G502 X Lightspeed",
    "G502 X PLUS": "Logitech G502 X Plus",
    "G304": "Logitech G304 Lightspeed",
    "G305": "Logitech G305 Lightspeed",
    "G305 LIGHTSPEED": "Logitech G305 Lightspeed",
    "G309 LIGHTSPEED": "Logitech G309 Lightspeed",
    "G703 LIGHTSPEED": "Logitech G703 Lightspeed",
    "G903 LIGHTSPEED": "Logitech G903 Lightspeed",
    "MX MASTER 3": "Logitech MX Master 3",
    "MX MASTER 3S": "Logitech MX Master 3S",
    "MX MASTER 2S": "Logitech MX Master 2S",
    "MX ANYWHERE 3": "Logitech MX Anywhere 3",
    "MX ANYWHERE 3S": "Logitech MX Anywhere 3S",
    "MX VERTICAL": "Logitech MX Vertical",
    "MX ERGO": "Logitech MX Ergo",
    "MX KEYS": "Logitech MX Keys",
    "MX KEYS S": "Logitech MX Keys S",
    "MX KEYS MINI": "Logitech MX Keys Mini",
    "MX MECHANICAL": "Logitech MX Mechanical",
    "MX MECHANICAL MINI": "Logitech MX Mechanical Mini",
    # Razer 常见全大写硬件字符串
    "RAZER VIPER V3 PRO": "Razer Viper V3 Pro",
    "RAZER VIPER V2 PRO": "Razer Viper V2 Pro",
    "RAZER VIPER ULTIMATE": "Razer Viper Ultimate",
    "RAZER VIPER V3 HYPERSPEED": "Razer Viper V3 HyperSpeed",
    "RAZER DEATHADDER V3 PRO": "Razer DeathAdder V3 Pro",
    "RAZER DEATHADDER V2 PRO": "Razer DeathAdder V2 Pro",
    "RAZER DEATHADDER V3 HYPERSPEED": "Razer DeathAdder V3 HyperSpeed",
    "RAZER BASILISK V3 PRO": "Razer Basilisk V3 Pro",
    "RAZER BASILISK X HYPERSPEED": "Razer Basilisk X HyperSpeed",
    "RAZER BLACKWIDOW V3 PRO": "Razer BlackWidow V3 Pro",
    "RAZER DEATHSTALKER V2 PRO": "Razer DeathStalker V2 Pro",
    # SteelSeries / HyperX / Corsair / Sony / Apple 常见蓝牙/硬件上报名称
    "STEELSERIES ARCTIS NOVA 7": "SteelSeries Arctis Nova 7",
    "STEELSERIES ARCTIS NOVA PRO WIRELESS": "SteelSeries Arctis Nova Pro Wireless",
    "HYPERX CLOUD III WIRELESS": "HyperX Cloud III Wireless",
    "HYPERX CLOUD ALPHA WIRELESS": "HyperX Cloud Alpha Wireless",
    "CORSAIR VIRTUOSO RGB WIRELESS": "Corsair Virtuoso RGB Wireless",
    "WH-1000XM5": "Sony WH-1000XM5",
    "SONY WH-1000XM5": "Sony WH-1000XM5",
    "WH-1000XM4": "Sony WH-1000XM4",
    "WF-1000XM5": "Sony WF-1000XM5",
    "AIRPODS PRO": "Apple AirPods Pro",
    "AIRPODS MAX": "Apple AirPods Max",
}

# 3. 明确词表规范（仅用于处理官方未收录但原始上报为大写的英文词元）
EXACT_TOKEN_CASE: dict[str, str] = {
    # 需保留的官方缩写与品牌大小写
    "VGN": "VGN",
    "VXE": "VXE",
    "ATK": "ATK",
    "ASUS": "ASUS",
    "ROG": "ROG",
    "TUF": "TUF",
    "JBL": "JBL",
    "HYPERX": "HyperX",
    "STEELSERIES": "SteelSeries",
    "AIRPODS": "AirPods",
    "MCHOSE": "MCHOSE",
    "LAMZU": "LAMZU",
    "INZONE": "INZONE",
    "AULA": "AULA",
    "AJAZZ": "AJAZZ",
    "CHERRY": "CHERRY",
    "EPOMAKER": "EPOMAKER",
    "EWEADN": "EWEADN",
    "ASTRO": "ASTRO",
    "EPOS": "EPOS",
    "AKG": "AKG",
    "FIFINE": "FIFINE",
    "IKF": "iKF",
    "MOONDROP": "MOONDROP",
    "DAREU": "DAREU",
    "WOBKEY": "WOBKEY",
    "CIDOO": "CIDOO",
    "LEOBOG": "LEOBOG",
    "URX": "URX",
    "NUPHY": "NuPhy",
    "MELGEEK": "MelGeek",
    "OMNISOUND": "OMNISOUND",
    "TKL": "TKL",
    "RGB": "RGB",
    "USB": "USB",
    "USB-C": "USB-C",
    "ANC": "ANC",
    "MX": "MX",
    "SE": "SE",
    "SE+": "SE+",
    "MOBA": "MOBA",
    "DPI": "DPI",
    "DEX": "DEX",
    "OLED": "OLED",
    "II": "II",
    "III": "III",
    "IV": "IV",
    "V2": "V2",
    "V3": "V3",
    "V4": "V4",
    "1K": "1K",
    "2K": "2K",
    "4K": "4K",
    "8K": "8K",
    "35K": "35K",
    "G": "G",
    "X": "X",
    "S": "S",
    "RX": "RX",
    "TX": "TX",
    "KJP": "KJP",
    "EVA": "EVA",
    "EVA-02": "EVA-02",
    # 按规则转为自然首字母大写或特定品牌大小写的词元
    "PRO": "Pro",
    "PRO+": "Pro+",
    "SUPERLIGHT": "Superlight",
    "LIGHTSPEED": "Lightspeed",
    "VIPER": "Viper",
    "DEATHADDER": "DeathAdder",
    "HYPERSPEED": "HyperSpeed",
    "BASILISK": "Basilisk",
    "OROCHI": "Orochi",
    "NAGA": "Naga",
    "COBRA": "Cobra",
    "BLACKWIDOW": "BlackWidow",
    "DEATHSTALKER": "DeathStalker",
    "HYPERPOLLING": "HyperPolling",
    "LOGITECH": "Logitech",
    "RAZER": "Razer",
    "CORSAIR": "Corsair",
    "SONY": "Sony",
    "APPLE": "Apple",
    "RAPOO": "Rapoo",
    "ZAOPIN": "Zaopin",
    "SCYROX": "Scyrox",
    "WIRELESS": "Wireless",
    "WIRED": "Wired",
    "GAMING": "Gaming",
    "MOUSE": "Mouse",
    "HEADSET": "Headset",
    "KEYBOARD": "Keyboard",
    "EARBUDS": "Earbuds",
    "DRAGONFLY": "Dragonfly",
    "ULTIMATE": "Ultimate",
    "ULTRA": "Ultra",
    "ULTRA+": "Ultra+",
    "MASTER": "Master",
    "MASTER+": "Master+",
    "ANYWHERE": "Anywhere",
    "MINI": "Mini",
    "MAX": "Max",
    "PLUS": "Plus",
    "AIR": "Air",
    "CORE": "Core",
    "PRIME": "Prime",
    "ELITE": "Elite",
    "EXTREME": "Extreme",
    "ORIGIN": "Origin",
    "VERTICAL": "Vertical",
    "ERGO": "Ergo",
    "KEYS": "Keys",
    "MECHANICAL": "Mechanical",
    "CLOUD": "Cloud",
    "ALPHA": "Alpha",
    "STINGER": "Stinger",
    "PULSEFIRE": "Pulsefire",
    "HASTE": "Haste",
    "DART": "Dart",
    "VIRTUOSO": "Virtuoso",
    "ARCTIS": "Arctis",
    "NOVA": "Nova",
    "AEROX": "Aerox",
    "RIVAL": "Rival",
    "GAMEBUDS": "GameBuds",
    "SLIPSTREAM": "Slipstream",
    "SPEEDNOVA": "SpeedNova",
    "DARK": "Dark",
    "IRONCLAW": "Ironclaw",
    "HARPOON": "Harpoon",
    "SABRE": "Sabre",
    "SCIMITAR": "Scimitar",
    "NIGHTSABRE": "Nightsabre",
    "DARKSTAR": "Darkstar",
    "KATAR": "Katar",
    "VOID": "Void",
    "CHAKRAM": "Chakram",
    "GLADIUS": "Gladius",
    "AIMPOINT": "AimPoint",
    "HARPE": "Harpe",
    "ACE": "Ace",
    "KERIS": "Keris",
    "SPATHA": "Spatha",
    "PUGIO": "Pugio",
    "STRIX": "Strix",
    "IMPACT": "Impact",
    "CARRY": "Carry",
    "AZOTH": "Azoth",
    "FALCHION": "Falchion",
    "SCOPE": "Scope",
    "MORPH": "Morph",
    "PELTA": "Pelta",
    "DELTA": "Delta",
    "CETRA": "Cetra",
    "OPEN": "Open",
    "PROART": "ProArt",
    "SMARTO": "SmartO",
    "DONGLE": "Dongle",
    "RECEIVER": "Receiver",
}

_MODEL_CODE_RE = re.compile(r"^[A-Z]{1,4}[-]?\d+[A-Z0-9-]*$")


def _looks_all_caps_phrase(text: str) -> bool:
    """判断字符串主体是否为全大写英文（避免误伤已经大小写自然的正常型号名）。"""
    letters = [ch for ch in text if ch.isalpha() and ch.isascii()]
    if len(letters) < 3:
        return False
    upper_cnt = sum(1 for ch in letters if ch.isupper())
    return upper_cnt / len(letters) >= 0.85


def _normalize_token(tok: str, all_caps_mode: bool) -> str:
    if not tok:
        return tok
    upper = tok.upper()
    # 1. 优先命中显式词表（无论整体是否全大写，修正 PRO / SUPERLIGHT / LIGHTSPEED 等已知全大写词）
    if upper in EXACT_TOKEN_CASE:
        # 仅当原始词元为全大写（或已知特殊大小写词）时替换，保留原本合理的写法
        if tok == upper or upper in ("DEATHADDER", "HYPERSPEED", "HYPERX", "STEELSERIES", "AIRPODS", "BLACKWIDOW", "DEATHSTALKER", "AIMPOINT", "GAMEBUDS", "SPEEDNOVA", "PROART", "SMARTO"):
            return EXACT_TOKEN_CASE[upper]
        return tok
    # 2. 保护型号编码（如 WH-1000XM5, G502, MD200, HS70, K70, VT9 等）
    if _MODEL_CODE_RE.match(upper):
        return upper
    # 3. 仅在整段明显为全大写硬件字符串且纯字母长度 >= 4 时，转为自然首字母大写
    if all_caps_mode and tok.isascii() and tok.isalpha() and tok.isupper() and len(tok) >= 4:
        return tok[0].upper() + tok[1:].lower()
    return tok


def normalize_device_display_name(
    raw_name: str,
    vid: Optional[int] = None,
    pid: Optional[int] = None,
    brand: str = "",
) -> str:
    """返回符合官方规范的设备显示名称（无法确认时保留合理原始型号，绝不编造）。"""
    clean_raw = re.sub(r"\s+", " ", (raw_name or "").strip())
    if not clean_raw:
        clean_raw = brand.strip() or "未知设备"

    # 1. 优先依据精确 (VID, PID) 映射
    if vid is not None and pid is not None:
        hit = VID_PID_OFFICIAL_NAMES.get((int(vid), int(pid)))
        if hit:
            return hit[0]

    # 2. 其次依据精确原始型号名映射
    exact = EXACT_RAW_NAME_MAP.get(clean_raw.upper())
    if exact:
        return exact

    # 3. 逐词规范化（不盲目执行 .title()，保留缩写与型号编码）
    all_caps = _looks_all_caps_phrase(clean_raw)
    parts = re.split(r"(\s+|/|\(|\))", clean_raw)
    normalized = "".join(
        _normalize_token(p, all_caps) if p and not p.isspace() and p not in ("/", "(", ")") else p
        for p in parts
    )
    normalized = re.sub(r"\s+", " ", normalized).strip()

    # 4. 清理括号内不规范的英文状态后缀（如 "(Wired)" 改由副标题展示，不混在型号名中）
    normalized = re.sub(r"\s*\(Wired\)\s*$", "", normalized, flags=re.IGNORECASE).strip()

    # 5. 对 Logitech HID++ 无品牌前缀的型号补充规范品牌前缀
    if brand.lower() == "logitech" and not normalized.lower().startswith("logitech"):
        if re.match(r"^(G\d+|MX\b|Pro\b)", normalized, flags=re.IGNORECASE):
            normalized = f"Logitech {normalized}"

    return normalized or clean_raw


def format_connection_mode_cn(connection_mode: str, *, lang: str = "zh-CN") -> str:
    """规范化设备连接方式标签（按界面语言返回简体中文或 English）。"""
    from ..i18n import tr

    m = (connection_mode or "").strip().lower()
    if not m or m in ("unknown", "none", "n/a"):
        return ""
    if m in ("wired", "usb", "usb wired", "usb-wired", "cable", "有线", "usb 有线", "usb有线", "usb 有线连接", "有线连接"):
        return tr("conn.usb_wired", lang)
    if m in ("bluetooth", "bt", "ble", "蓝牙", "蓝牙连接"):
        return tr("conn.bluetooth", lang)
    if m in ("2.4g", "2.4ghz", "2.4g无线", "2.4ghz 无线", "2.4ghz 无线连接", "dongle", "lightspeed", "hyperspeed", "slipstream", "omni", "speednova", "unifying", "bolt"):
        return tr("conn.wireless_24g", lang)
    if m in ("wireless", "rf", "无线", "无线连接"):
        return tr("conn.wireless", lang)
    return ""


def format_device_subtitle(
    connection_mode: str,
    connected: bool,
    online: bool,
    asleep: bool,
    charging: bool,
    full: bool,
    percent: Optional[int],
    battery_status: str = "",
    *,
    lang: str = "zh-CN",
) -> str:
    """生成规范副标题：“连接方式” 或 “连接方式 · 特殊状态”。"""
    from ..i18n import tr

    conn = format_connection_mode_cn(connection_mode, lang=lang)
    state = ""
    if not connected:
        state = tr("status.disconnected", lang)
    elif asleep:
        state = tr("status.asleep", lang)
    elif full or (charging and percent is not None and percent >= 100):
        state = tr("status.full", lang)
    elif charging:
        state = tr("status.charging", lang)
    elif battery_status:
        state = battery_status
    elif not online and percent is None:
        state = tr("status.disconnected", lang)

    if conn and state:
        return f"{conn} · {state}"
    return conn or state


_CANONICAL_BRAND_MAP: dict[str, str] = {
    "vgn": "VGN",
    "vxe": "VXE",
    "atk": "ATK",
    "mchose": "MCHOSE",
    "lamzu": "LAMZU",
    "rapoo": "Rapoo",
    "zaopin": "Zaopin",
    "scyrox": "Scyrox",
    "logitech": "Logitech",
    "razer": "Razer",
    "steelseries": "SteelSeries",
    "corsair": "Corsair",
    "hyperx": "HyperX",
    "asus": "ASUS",
    "rog": "ROG",
    "sony": "Sony",
    "apple": "Apple",
    "beats": "Beats",
    "jbl": "JBL",
    "aula": "AULA",
    "ajazz": "AJAZZ",
    "attack shark": "Attack Shark",
    "cherry": "CHERRY",
    "epomaker": "EPOMAKER",
    "eweadn": "EWEADN",
    "redragon": "Redragon",
    "alienware": "Alienware",
    "astro": "ASTRO",
    "epos": "EPOS",
    "audeze": "Audeze",
    "akg": "AKG",
    "skullcandy": "Skullcandy",
    "fifine": "FIFINE",
    "lenovo": "Lenovo",
    "ikf": "iKF",
    "edifier": "Edifier",
    "moondrop": "MOONDROP",
    "jabra": "Jabra",
    "poly": "Poly",
    "fractal design": "Fractal Design",
    "bose": "Bose",
    "sennheiser": "Sennheiser",
    "marshall": "Marshall",
    "anker": "Anker",
    "shokz": "Shokz",
    "audio-technica": "Audio-Technica",
    "keychron": "Keychron",
    "nuphy": "NuPhy",
    "royal kludge": "Royal Kludge",
    "akko": "Akko",
    "dareu": "DAREU",
    "melgeek": "MelGeek",
    "lofree": "Lofree",
    "wobkey": "WOBKEY",
    "cidoo": "CIDOO",
    "leobog": "LEOBOG",
    "urx": "URX",
    "xiaomi": "Xiaomi",
    "huawei": "HUAWEI",
    "oppo": "OPPO",
    "samsung": "Samsung",
    "nothing": "Nothing",
}

_GENERIC_BRANDS = {"", "generic", "bluetooth", "unknown", "hid", "other", "usb", "标准蓝牙"}


def canonical_brand_name(brand: str, device_name: str = "") -> str:
    """提取官方规范品牌名（无法识别品牌时不编造，返回空字符串）。"""
    b = (brand or "").strip()
    bl = b.lower()
    if bl in _CANONICAL_BRAND_MAP:
        return _CANONICAL_BRAND_MAP[bl]
    if b and bl not in _GENERIC_BRANDS:
        return b
    clean = (device_name or "").strip()
    if clean:
        first = clean.split()[0]
        if first.lower() in _CANONICAL_BRAND_MAP:
            return _CANONICAL_BRAND_MAP[first.lower()]
        if clean.lower().startswith("airpods"):
            return "Apple"
    return ""


def _canonical_icon_group(kind: str) -> str:
    k = (kind or "").strip().lower()
    if k in ("headset", "earbuds"):
        return "headset"
    return k or "other"


def resolve_compact_device_label(
    device,
    all_devices: list,
    custom_label: str = "",
    alias: str = "",
) -> str:
    """生成悬浮窗与提醒弹窗使用的精简品牌标签（默认仅品牌名，同品牌多设备自动补型号，无品牌不编造）。"""
    if (custom_label or "").strip():
        return custom_label.strip()
    if (alias or "").strip():
        return alias.strip()
    if device is None:
        return "未连接外设"

    full_name = (getattr(device, "name", "") or "").strip()
    brand = canonical_brand_name(getattr(device, "brand", ""), full_name)
    if not brand:
        return full_name or "外设"

    my_group = _canonical_icon_group(getattr(device, "kind", ""))
    same_brand_peers = [
        d for d in (all_devices or [])
        if canonical_brand_name(getattr(d, "brand", ""), getattr(d, "name", "")) == brand
        and _canonical_icon_group(getattr(d, "kind", "")) == my_group
    ]
    if len(same_brand_peers) >= 2 and full_name:
        return full_name
    return brand


_ALERT_TRAILING_FLUFF_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\s*\((?:Wireless|Dongle|Receiver|2\.4\s*GHz?|BT|Bluetooth)\)\s*$", re.IGNORECASE),
    re.compile(r"\s+Wireless\s+Gaming\s+(?:Mouse|Headset|Headphones|Keyboard|Earbuds|Controller|Gamepad)\s*$", re.IGNORECASE),
    re.compile(r"\s+Wireless\s+Mechanical\s+(?:Gaming\s+)?Keyboard\s*$", re.IGNORECASE),
    re.compile(r"\s+Mechanical\s+Gaming\s+Keyboard\s*$", re.IGNORECASE),
    re.compile(r"\s+Gaming\s+(?:Mouse|Headset|Headphones|Keyboard|Earbuds|Controller|Gamepad)\s*$", re.IGNORECASE),
    re.compile(r"\s+Wireless\s+(?:Mouse|Headset|Headphones|Keyboard|Earbuds|Controller|Gamepad|Speaker|Receiver|Dongle|Adapter)\s*$", re.IGNORECASE),
    re.compile(r"\s+2\.4\s*GHz?\s+(?:Wireless\s+)?(?:Receiver|Dongle|Adapter)\s*$", re.IGNORECASE),
    re.compile(r"\s+USB\s+(?:Wireless\s+)?(?:Receiver|Dongle|Adapter)\s*$", re.IGNORECASE),
    re.compile(r"\s+(?:Nano|Lightspeed|HyperSpeed|Slipstream|Unifying|Bolt)\s+(?:USB\s+)?(?:Receiver|Dongle)\s*$", re.IGNORECASE),
    re.compile(r"\s+(?:Special|Collector'?s|Esports|Limited)\s+Edition\s*$", re.IGNORECASE),
    re.compile(r"\s+(?:RGB|2\.4\s*GHz?|Bluetooth|Dongle|Receiver|Adapter|Edition)\s*$", re.IGNORECASE),
    re.compile(r"\s+Wireless\s*$", re.IGNORECASE),
)

_GENERIC_REMAINDER_TOKENS = frozenset({
    "usb", "hid", "wireless", "bluetooth", "bt", "rf", "2.4g", "2.4ghz",
    "audio", "gaming", "dongle", "receiver", "adapter", "device",
})


def _strip_trailing_redundant_suffixes(name: str, brand: str = "") -> str:
    """在不损失品牌与型号辨识度的前提下，循环裁剪末尾冗余连接/营销后缀词。"""
    trimmed = re.sub(r"\s+", " ", (name or "").strip())
    if not trimmed:
        return ""
    brand_only = canonical_brand_name(brand, trimmed).lower()
    changed = True
    while changed:
        changed = False
        for pat in _ALERT_TRAILING_FLUFF_PATTERNS:
            candidate = pat.sub("", trimmed).strip(" -/·")
            if not candidate or candidate == trimmed:
                continue
            cand_low = candidate.lower()
            if cand_low == brand_only or cand_low in _GENERIC_REMAINDER_TOKENS:
                continue
            trimmed = candidate
            changed = True
            break
    return trimmed


def format_main_device_name(
    device_or_name,
    alias: str = "",
    brand: str = "",
) -> str:
    """生成主页面设备显示名称：用户自定义别名最高优先，其余自动裁剪末尾冗余后缀词。"""
    custom = re.sub(r"\s+", " ", (alias or "").strip())
    if custom:
        return custom
    if device_or_name is None:
        return "未知设备"
    if isinstance(device_or_name, str):
        full_name = normalize_device_display_name(device_or_name, brand=brand)
        eff_brand = brand
    else:
        raw_name = (getattr(device_or_name, "name", "") or "").strip()
        vid = getattr(device_or_name, "vid", None)
        pid = getattr(device_or_name, "pid", None)
        eff_brand = (getattr(device_or_name, "brand", "") or brand or "").strip()
        full_name = normalize_device_display_name(raw_name, vid=vid, pid=pid, brand=eff_brand)
    return _strip_trailing_redundant_suffixes(full_name, brand=eff_brand) or full_name


def format_alert_device_name(
    device,
    alias: str = "",
    max_chars: int = 34,
) -> tuple[str, str]:
    """为低电量提醒弹窗生成精简设备名称，返回 (display_name, full_name)。

    规则：
    1. 用户自定义名称（alias）优先级最高。
    2. 与桌面悬浮窗 / 托盘悬停浮层统一复用精简短名（如 VGN F2 Pro Max，去掉 Dragonfly 等冗余中间词与尾部修饰词）。
    3. full_name 始终保留完整标准设备名称供悬停提示与系统通知使用。
    """
    del max_chars
    custom = re.sub(r"\s+", " ", (alias or "").strip())
    if custom:
        return custom, custom
    if device is None:
        return "无线外设", "无线外设"

    raw_name = (getattr(device, "name", "") or "").strip()
    vid = getattr(device, "vid", None)
    pid = getattr(device, "pid", None)
    brand = (getattr(device, "brand", "") or "").strip()
    full_name = normalize_device_display_name(raw_name, vid=vid, pid=pid, brand=brand)
    short_name = simplify_tray_hover_device_name(device, alias="")
    return (short_name or full_name), full_name


_TRAY_HOVER_PREFIX_SIMPLIFY: tuple[tuple[re.Pattern[str], str], ...] = (
    # 如 VGN Dragonfly F2 Pro Max -> VGN F2 Pro Max；VXE Dragonfly R1 Pro Max -> VXE R1 Pro Max
    (re.compile(r"^(VGN|VXE)\s+Dragonfly\s+([A-Z]\d+\b.*)$", re.IGNORECASE), r"\1 \2"),
    # 如 SteelSeries Arctis Nova 7 -> Arctis Nova 7
    (re.compile(r"^SteelSeries\s+(Arctis\b.*)$", re.IGNORECASE), r"\1"),
)


def _short_conn_tag(connection_mode: str) -> str:
    m = (connection_mode or "").strip().lower()
    if m in ("wired", "usb", "usb wired", "usb-wired", "cable"):
        return "有线"
    if m in ("bluetooth", "bt", "ble"):
        return "蓝牙"
    if m in ("2.4g", "2.4ghz", "2.4g无线", "dongle", "lightspeed", "hyperspeed", "slipstream", "omni", "speednova", "unifying", "bolt"):
        return "2.4G"
    return ""


def simplify_tray_hover_device_name(device, alias: str = "") -> str:
    """生成托盘悬停浮层、悬浮窗与低电量弹窗统一的精简设备名称（自定义别名优先，保留核心型号）。"""
    custom = re.sub(r"\s+", " ", (alias or "").strip())
    if custom:
        return custom
    if device is None:
        return "未知设备"

    raw_name = (getattr(device, "name", "") or "").strip()
    vid = getattr(device, "vid", None)
    pid = getattr(device, "pid", None)
    brand = (getattr(device, "brand", "") or "").strip()
    full_name = normalize_device_display_name(raw_name, vid=vid, pid=pid, brand=brand)

    simplified = full_name
    for pat, repl in _TRAY_HOVER_PREFIX_SIMPLIFY:
        m = pat.match(simplified)
        if m:
            simplified = pat.sub(repl, simplified).strip()
            break

    simplified = _strip_trailing_redundant_suffixes(simplified, brand=brand)
    return simplified or full_name


def resolve_tray_hover_device_names(
    devices: list,
    aliases: Optional[dict[str, str]] = None,
    *,
    include_brand: bool = False,
    use_full_name: bool = False,
) -> list[str]:
    """批量生成托盘悬停浮层设备简名，并确保同品牌同型号多设备可清晰区分。"""
    alias_map = aliases or {}
    base_names: list[str] = []
    full_names: list[str] = []
    for dev in devices or []:
        did = str(getattr(dev, "device_id", "") or "")
        al = (alias_map.get(did) or "").strip()
        full = al or normalize_device_display_name(
            (getattr(dev, "name", "") or "").strip(),
            vid=getattr(dev, "vid", None),
            pid=getattr(dev, "pid", None),
            brand=(getattr(dev, "brand", "") or "").strip(),
        )
        base = full if use_full_name else simplify_tray_hover_device_name(dev, alias=al)
        if include_brand and not al:
            brand = canonical_brand_name(getattr(dev, "brand", "") or "", full)
            if brand:
                prefix = brand.casefold()
                if not base.casefold().startswith(prefix):
                    base = f"{brand} {base}"
                if not full.casefold().startswith(prefix):
                    full = f"{brand} {full}"
        base_names.append(base)
        full_names.append(full)

    # 1. 仅当同组设备完整标准名确有差异时，才回退完整标准名以区分（避免两台完全同型号设备白白变长）
    base_groups: dict[str, list[int]] = {}
    for idx, nm in enumerate(base_names):
        base_groups.setdefault(nm.lower(), []).append(idx)

    resolved = list(base_names)
    for idxs in base_groups.values():
        if len(idxs) >= 2:
            distinct_full = {full_names[i].lower() for i in idxs if full_names[i]}
            if len(distinct_full) > 1:
                for i in idxs:
                    if full_names[i]:
                        resolved[i] = full_names[i]

    # 2. 若仍存在完全同型号重名，优先附加简洁连接方式标签（2.4G / 蓝牙 / 有线）
    counts2: dict[str, int] = {}
    for nm in resolved:
        k = nm.lower()
        counts2[k] = counts2.get(k, 0) + 1

    dup_groups: dict[str, list[int]] = {}
    for idx, nm in enumerate(resolved):
        k = nm.lower()
        if counts2.get(k, 0) >= 2:
            dup_groups.setdefault(k, []).append(idx)

    for idxs in dup_groups.values():
        tags = [_short_conn_tag(getattr(devices[i], "connection_mode", "")) for i in idxs]
        if all(tags) and len(set(tags)) == len(tags):
            for i, tag in zip(idxs, tags):
                resolved[i] = f"{resolved[i]} ({tag})"
        else:
            for seq, i in enumerate(idxs, start=1):
                resolved[i] = f"{resolved[i]} #{seq}"

    return resolved
