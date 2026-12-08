"""BattDock v3.2.x 充电状态显示与双模合卡全链路回归测试。

覆盖：
1. VGN 2.4G 外部充电器/充电宝充电（0xFB3E 回包 charging=True）全端展示；
2. VGN 插电脑 USB 有线 + 2.4G 双模合卡充电（0xFB3D + 0xFB3E）切换与合并；
3. 主窗口 index.html `patchCardElement` 在简体中文与 English 模式下真实执行渲染出充电中/已充满/闪电标识。
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from battdock import mouse_battery_app as mba
from battdock.app_config import AppConfig, get_floating_config
from battdock.i18n import get_ui_translations
from battdock.providers.base import DeviceBattery, KIND_MOUSE, STATUS_VERIFIED
from battdock.providers.manager import DeviceManager
from battdock.providers.vgn_provider import VgnCompxProvider
from battdock.taskbar_strip import build_taskbar_strip_items
from battdock.tray_hover_popup import build_tray_hover_rows
from battdock import vgn_battery as vb


def _make_vgn_reply(*, percent: int, charging: bool, voltage_mv: int = 4050) -> list[int]:
    frame = [vb.REPORT_ID, 0x04, 0x00, 0x00, 0x00, 0x00, percent, 1 if charging else 0, (voltage_mv >> 8) & 0xFF, voltage_mv & 0xFF] + [0x00] * 6
    frame.append((vb.CHECKSUM_TARGET - sum(frame)) % 256)
    return frame


def _extract_patch_card_element_js() -> str:
    html = (SRC / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
    m = re.search(
        r"(function patchCardElement\(el,\s*dev\)\s*\{.*?\n  \})\n\n  function renderMainView",
        html,
        re.S,
    )
    if not m:
        raise AssertionError("未能从 src/battdock/ui/index.html 提取 patchCardElement 函数")
    return m.group(1)


class _ScriptedFakeHidDevice:
    """按路径返回预设 17 字节回包的只读 Fake hid.device。"""

    def __init__(self, reply_by_path: dict[bytes, Optional[list[int]]]) -> None:
        self._reply_by_path = reply_by_path
        self._cur_path: Optional[bytes] = None
        self._last_cmd = 0

    def open_path(self, path: bytes) -> None:
        self._cur_path = path

    def set_nonblocking(self, _flag: int) -> None:
        return None

    def write(self, data: list[int]) -> int:
        if len(data) >= 2:
            self._last_cmd = int(data[1])
        return len(data)

    def read(self, _size: int, _timeout: int = 0) -> list[int]:
        if self._last_cmd == 0x04 and self._cur_path in self._reply_by_path:
            rep = self._reply_by_path[self._cur_path]
            return list(rep) if rep is not None else []
        if self._last_cmd in (0x02, 0x03):
            return [vb.REPORT_ID, self._last_cmd] + [0] * 15
        return []

    def close(self) -> None:
        return None


class TestV32xChargingRegression(unittest.TestCase):
    """锁定 VGN 2.4G 充电、双模合卡充电与主窗口中英文渲染的完整回归测试。"""

    def test_vgn_24g_external_charger_populates_all_four_surfaces_bilingual(self):
        dongle_path = b"\\\\?\\hid#vid_3554&pid_fb3e#dongle"
        snap = [
            {
                "vendor_id": 0x3554,
                "product_id": 0xFB3E,
                "usage_page": vb.USAGE_PAGE,
                "usage": vb.USAGE,
                "interface_number": 1,
                "product_string": "VGN Dragonfly F2 Pro Max",
                "path": dongle_path,
            }
        ]
        reply = _make_vgn_reply(percent=70, charging=True)
        prov = VgnCompxProvider()
        mgr = DeviceManager(providers=[prov])

        with patch.object(vb, "_safe_report_lengths", return_value=(17, 17, 0)), \
             patch.object(vb.hid, "device", side_effect=lambda: _ScriptedFakeHidDevice({dongle_path: reply})), \
             patch("battdock.providers.manager.hid.enumerate", return_value=snap):
            devices = mgr.poll(snap, reason="manual_refresh", force_query=True)

        self.assertEqual(len(devices), 1)
        dev = devices[0]
        self.assertEqual(dev.device_id, "vgn:3554:fb3e")
        self.assertEqual(dev.connection_mode, "2.4G")
        self.assertEqual(dev.percent, 70)
        self.assertTrue(dev.connected)
        self.assertTrue(dev.online)
        self.assertFalse(dev.asleep)
        self.assertFalse(dev.stale)
        self.assertFalse(dev.from_cache)
        self.assertTrue(dev.charging)
        self.assertFalse(dev.full)

        # 验证中英文状态下后端序列化字段、桌面悬浮窗、托盘悬停浮层与任务栏电量条全部保留充电状态
        for lang, expected_sub in (("zh-CN", "充电中"), ("en-US", "Charging")):
            cfg = AppConfig(language=lang)
            with patch.object(mba, "load_config", return_value=cfg):
                app = mba.MouseBatteryApp(start_hidden=True)
            app.devices = list(devices)

            ui_list = app._sorted_devices()
            self.assertEqual(len(ui_list), 1)
            card = ui_list[0]
            self.assertTrue(card["charging"])
            self.assertFalse(card["retained_battery"])
            self.assertFalse(card["retained_sleep"])
            self.assertEqual(card["live_percent"], 70)
            self.assertEqual(card["alert_level"], "charging")
            self.assertIn(expected_sub, card["subtitle"])

            flt_items = app._build_floating_device_items(get_floating_config(cfg))
            self.assertEqual(len(flt_items), 1)
            self.assertTrue(flt_items[0].charging)
            self.assertTrue(flt_items[0].show_bolt)
            self.assertIn(expected_sub, flt_items[0].hover_detail)

            hover_rows = build_tray_hover_rows(devices, lang=lang)
            self.assertEqual(len(hover_rows), 1)
            self.assertTrue(hover_rows[0].charging)
            self.assertTrue(hover_rows[0].show_bolt)
            self.assertEqual(hover_rows[0].alert_level, "charging")

            strip_items = build_taskbar_strip_items(devices)
            self.assertEqual(len(strip_items), 1)
            self.assertTrue(strip_items[0].charging)
            self.assertTrue(strip_items[0].show_bolt)

    def test_vgn_wired_and_24g_dual_mode_charging_and_transition(self):
        dongle_path = b"\\\\?\\hid#vid_3554&pid_fb3e#dongle"
        wired_path = b"\\\\?\\hid#vid_3554&pid_fb3d#wired"
        snap_24g = [
            {
                "vendor_id": 0x3554,
                "product_id": 0xFB3E,
                "usage_page": vb.USAGE_PAGE,
                "usage": vb.USAGE,
                "interface_number": 1,
                "product_string": "VGN Dragonfly F2 Pro Max",
                "path": dongle_path,
            }
        ]
        snap_both = snap_24g + [
            {
                "vendor_id": 0x3554,
                "product_id": 0xFB3D,
                "usage_page": vb.USAGE_PAGE,
                "usage": vb.USAGE,
                "interface_number": 1,
                "product_string": "VGN Dragonfly F2 Pro Max",
                "path": wired_path,
            }
        ]
        replies = {
            dongle_path: _make_vgn_reply(percent=65, charging=False),
            wired_path: _make_vgn_reply(percent=70, charging=True),
        }
        prov = VgnCompxProvider()
        mgr = DeviceManager(providers=[prov])

        with patch.object(vb, "_safe_report_lengths", return_value=(17, 17, 0)), \
             patch.object(vb.hid, "device", side_effect=lambda: _ScriptedFakeHidDevice(replies)):
            # 1) 纯 2.4G 非充电态
            r1 = mgr.poll(snap_24g, reason="scheduled", force_query=True)
            self.assertEqual(len(r1), 1)
            self.assertEqual(r1[0].device_id, "vgn:3554:fb3e")
            self.assertEqual(r1[0].connection_mode, "2.4G")
            self.assertFalse(r1[0].charging)

            # 2) 插上电脑 USB 线（2.4G + 有线同时在线）：保留 2.4G 主 ID 并呈现有线充电中
            r2 = mgr.poll(snap_both, reason="device_change", force_query=True)
            self.assertEqual(len(r2), 1)
            self.assertEqual(r2[0].device_id, "vgn:3554:fb3e")
            self.assertEqual(r2[0].connection_mode, "有线")
            self.assertEqual(r2[0].percent, 70)
            self.assertTrue(r2[0].online)
            self.assertFalse(r2[0].stale)
            self.assertTrue(r2[0].charging)

        # 3) 双模合卡防御：有线实时在线但未置位 charging，而无线实时通道报告 charging=True 时，合卡仍保留 charging=True
        wired_dev = DeviceBattery(
            device_id="vgn:3554:fb3d",
            name="VGN Dragonfly F2 Pro Max",
            brand="VGN",
            kind=KIND_MOUSE,
            connection_mode="有线",
            vid=0x3554,
            pid=0xFB3D,
            connected=True,
            online=True,
            percent=70,
            charging=False,
            support_status=STATUS_VERIFIED,
        )
        wireless_dev = DeviceBattery(
            device_id="vgn:3554:fb3e",
            name="VGN Dragonfly F2 Pro Max",
            brand="VGN",
            kind=KIND_MOUSE,
            connection_mode="2.4G",
            vid=0x3554,
            pid=0xFB3E,
            connected=True,
            online=True,
            percent=70,
            charging=True,
            support_status=STATUS_VERIFIED,
        )
        merged = DeviceManager(providers=[])._merge_dual_mode_devices([wired_dev, wireless_dev])
        self.assertEqual(len(merged), 1)
        self.assertTrue(merged[0].charging)

    def test_index_html_patch_card_element_renders_charging_in_zh_and_en(self):
        html = (SRC / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        # 静态护栏：retainedBattery 绝不可仅凭 live_percent 非空就把在线设备误判为保留缓存
        self.assertIn("(dev.asleep || dev.from_cache || dev.stale || !dev.online)", html)

        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("当前环境未安装 Node.js，跳过真实 JS 执行校验")

        fn_js = _extract_patch_card_element_js()
        zh_dict = get_ui_translations("zh-CN")
        en_dict = get_ui_translations("en-US")

        def _make_card_payload(lang: str, **overrides) -> dict:
            cfg = AppConfig(language=lang)
            with patch.object(mba, "load_config", return_value=cfg):
                app = mba.MouseBatteryApp(start_hidden=True)
            base_kwargs = {
                "device_id": "vgn:3554:fb3e",
                "name": "VGN Dragonfly F2 Pro Max",
                "brand": "VGN",
                "kind": KIND_MOUSE,
                "connection_mode": "2.4G",
                "vid": 0x3554,
                "pid": 0xFB3E,
                "connected": True,
                "online": True,
                "asleep": False,
                "percent": 70,
                "charging": True,
                "full": False,
                "stale": False,
                "from_cache": False,
                "support_status": STATUS_VERIFIED,
            }
            base_kwargs.update(overrides)
            app.devices = [DeviceBattery(**base_kwargs)]
            return app._sorted_devices()[0]

        cases = [
            ("zh_24g_charging", zh_dict, _make_card_payload("zh-CN")),
            ("en_24g_charging", en_dict, _make_card_payload("en-US")),
            ("zh_wired_charging", zh_dict, _make_card_payload("zh-CN", connection_mode="有线")),
            ("en_wired_charging", en_dict, _make_card_payload("en-US", connection_mode="有线")),
            ("zh_full", zh_dict, _make_card_payload("zh-CN", percent=100, charging=True, full=True)),
            ("en_full", en_dict, _make_card_payload("en-US", percent=100, charging=True, full=True)),
            (
                "zh_sleep_retained",
                zh_dict,
                _make_card_payload("zh-CN", online=False, asleep=True, stale=True, from_cache=True, charging=False),
            ),
        ]

        runner_js = f"""
const ICONS = {{
  bolt: '<svg class="status-bolt"></svg>',
  lowBat: '<svg class="low-bat"></svg>',
}};
function escHtml(s) {{
  return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}}
let _curDict = {{}};
function T(k, vars) {{
  let s = _curDict[k] || k;
  if (vars) for (const [vk, vv] of Object.entries(vars)) s = s.replace('{{' + vk + '}}', String(vv));
  return s;
}}
let expandedMainDeviceId = '';
function _renderDevIconBox() {{}}
function renderMainHistoryPanel() {{}}
function subBarClass() {{ return 'fill-normal'; }}
{fn_js}
function makeNode() {{
  return {{ textContent: '', title: '', innerHTML: '', className: '', dataset: {{}}, style: {{}} }};
}}
function makeCard() {{
  const map = {{
    '.dev-name': makeNode(),
    '.dev-sub': makeNode(),
    '.progress-fill': makeNode(),
    '.dev-right': makeNode(),
  }};
  return {{
    className: '',
    querySelector(sel) {{ return map[sel] || null; }},
    _map: map,
  }};
}}
const fs = require('fs');
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = {{}};
for (const [id, dict, dev] of cases) {{
  _curDict = dict;
  const el = makeCard();
  patchCardElement(el, dev);
  out[id] = {{
    cardClass: el.className,
    subHtml: el._map['.dev-sub'].innerHTML,
    rightHtml: el._map['.dev-right'].innerHTML,
    fillClass: el._map['.progress-fill'].className,
  }};
}}
console.log(JSON.stringify(out));
"""
        proc = subprocess.run(
            [node_bin, "-e", runner_js],
            input=json.dumps(cases, ensure_ascii=False),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        res = json.loads(proc.stdout)

        # 中文 2.4G 充电中
        zh_chg = res["zh_24g_charging"]
        self.assertIn("level-charging", zh_chg["cardClass"])
        self.assertIn("2.4GHz 无线连接", zh_chg["subHtml"])
        self.assertIn("充电中", zh_chg["subHtml"])
        self.assertIn("chg-inline is-charging", zh_chg["subHtml"])
        self.assertIn("status-bolt", zh_chg["subHtml"])
        self.assertIn("dev-pct is-charging", zh_chg["rightHtml"])
        self.assertIn("70%", zh_chg["rightHtml"])
        self.assertIn("status-bolt", zh_chg["rightHtml"])

        # 英文 2.4G 充电中
        en_chg = res["en_24g_charging"]
        self.assertIn("level-charging", en_chg["cardClass"])
        self.assertIn("2.4GHz Wireless", en_chg["subHtml"])
        self.assertIn("Charging", en_chg["subHtml"])
        self.assertIn("chg-inline is-charging", en_chg["subHtml"])
        self.assertIn("dev-pct is-charging", en_chg["rightHtml"])
        self.assertIn("70%", en_chg["rightHtml"])

        # 中英文有线充电中
        self.assertIn("USB 有线连接", res["zh_wired_charging"]["subHtml"])
        self.assertIn("充电中", res["zh_wired_charging"]["subHtml"])
        self.assertIn("USB Wired", res["en_wired_charging"]["subHtml"])
        self.assertIn("Charging", res["en_wired_charging"]["subHtml"])

        # 中英文已充满
        self.assertIn("已充满", res["zh_full"]["subHtml"])
        self.assertIn("Full", res["en_full"]["subHtml"])

        # 休眠保留电量不误显充电中
        zh_slp = res["zh_sleep_retained"]
        self.assertIn("休眠中", zh_slp["subHtml"])
        self.assertNotIn("充电中", zh_slp["subHtml"])
        self.assertNotIn("is-charging", zh_slp["rightHtml"])
        self.assertIn("70%", zh_slp["rightHtml"])


if __name__ == "__main__":
    unittest.main()
