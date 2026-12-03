
import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from battdock import app_config
from battdock import mouse_battery_app as mba
from battdock.app_config import AppConfig, load_config
from battdock.providers.base import DeviceBattery, KIND_HEADSET, KIND_KEYBOARD, KIND_MOUSE, STATUS_UNSUPPORTED
from battdock.providers.bluetooth_provider import aggregate_bluetooth_pnp_nodes
from battdock.providers.manager import DeviceManager
from battdock.providers.standard_hid import StandardHidBatteryProvider


def _hid_row(path, container, up, usage, *, name="Wireless Device", vid=0x1234, pid=0x5678, iface=0):
    return {
        "path": path,
        "container_id": container,
        "vendor_id": vid,
        "product_id": pid,
        "usage_page": up,
        "usage": usage,
        "interface_number": iface,
        "product_string": name,
        "bus_type": 1,
    }


class TestManualRecognition(unittest.TestCase):
    @patch("battdock.providers.standard_hid.get_hid_report_lengths", return_value=(0, 0, 0))
    @patch("battdock.providers.manager.query_windows_bluetooth_pnp_batteries", return_value=[])
    @patch("battdock.providers.xinput_provider.query_xinput_gamepads", return_value=[])
    def test_scan_candidates_filters_virtual_and_existing_includes_wireless_headset(self, _xi, _bt, _caps):
        """手动识别候选严格过滤 HID VHF Driver 与已入主列表设备，并正确包含 0x000C 无线耳机候选。"""
        vhf = _hid_row(b"\\\\?\\hid#vhf&col01#1&0000#{4d1e55b2-f16f-11cf-88cb-001111000030}", "vhf", 1, 2, name="HID VHF Driver")
        headset = _hid_row(b"hs-1", "hs-c", 0x000C, 0x0001, name="Acme Wireless Headset", vid=0x2222, pid=0x3333)
        kb = _hid_row(b"kb-1", "kb-c", 0x0001, 0x0006, name="Keychron Wireless Keyboard", vid=0x3434, pid=0x0101)
        mgr = DeviceManager(providers=[StandardHidBatteryProvider()])

        cands = mgr.scan_manual_candidates(hid_snapshot=[vhf, headset, kb])
        self.assertCountEqual([c["name"] for c in cands], ["Acme Wireless Headset", "Keychron Wireless Keyboard"])
        by_name = {c["name"]: c for c in cands}
        self.assertEqual(by_name["Acme Wireless Headset"]["suggested_kind"], KIND_HEADSET)
        self.assertEqual(by_name["Keychron Wireless Keyboard"]["suggested_kind"], KIND_KEYBOARD)
        # 脱敏设备指纹不含 path/serial/mac
        fp = json.loads(by_name["Acme Wireless Headset"]["fingerprint"])
        self.assertEqual(fp["vid"], "0x2222")
        self.assertNotIn("path", fp)

    @patch("battdock.providers.standard_hid.get_hid_report_lengths", return_value=(0, 0, 0))
    @patch("battdock.providers.manager.query_windows_bluetooth_pnp_batteries", return_value=[])
    @patch("battdock.providers.xinput_provider.query_xinput_gamepads", return_value=[])
    def test_manual_probe_bind_persist_hotplug_and_remove(self, _xi, _bt, _caps):
        """手动探测无电量设备确认添加后持久化、热插拔自动恢复与移除生效；不阻塞调用线程。"""
        kb_row = _hid_row(b"kb-1", "kb-c", 0x0001, 0x0006, name="Custom Wireless Keyboard", vid=0x3434, pid=0x0101)
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            with patch.object(app_config, "CONFIG_PATH", cfg_path), \
                 patch.object(mba, "load_config", return_value=AppConfig()):
                app = mba.MouseBatteryApp(start_hidden=True)
                app.manager = DeviceManager(providers=[StandardHidBatteryProvider()])
                cands = app.manager.scan_manual_candidates(hid_snapshot=[kb_row])
                self.assertEqual(len(cands), 1)
                cand = cands[0]

                # 1. 仅探测不强制添加 -> 返回 battery_found=False 与脱敏指纹，未落盘
                probe_res = app.manager.probe_manual_candidate(cand, kind="keyboard", custom_name="我的机械键盘", hid_snapshot=[kb_row])
                self.assertTrue(probe_res["ok"])
                self.assertFalse(probe_res["battery_found"])
                self.assertIn("0x3434", probe_res["fingerprint"])

                # 2. 用户明确确认添加 -> 后台线程持久化并刷新列表
                done = threading.Event()
                with patch.object(app.manager, "_scan_hid", return_value=([kb_row], None)), \
                     patch.object(app, "_push_state_to_ui", side_effect=lambda *a, **kw: done.set() if app.cfg.manual_devices else None), \
                     patch.object(app, "_update_tray_visual"), \
                     patch.object(app, "_sync_floating_widget"):
                    app.probe_manual_device(cand, kind="keyboard", custom_name="我的机械键盘", commit_if_no_battery=True)
                    self.assertTrue(done.wait(3.0))
                self.assertEqual(len(app.cfg.manual_devices), 1)
                rule_id = app.cfg.manual_devices[0]["rule_id"]

                # 3. 模拟重启加载 config.json，在线显示、拔出消失、重插自动恢复
                reloaded_cfg = load_config()
                self.assertEqual(len(reloaded_cfg.manual_devices), 1)
                mgr2 = DeviceManager(providers=[StandardHidBatteryProvider()])
                mgr2.set_manual_rules(reloaded_cfg.manual_devices)
                online_devs = mgr2.poll([kb_row])
                self.assertEqual(len(online_devs), 1)
                self.assertEqual(online_devs[0].device_id, rule_id)
                self.assertEqual(online_devs[0].name, "我的机械键盘")
                self.assertEqual(online_devs[0].kind, KIND_KEYBOARD)
                self.assertIsNone(online_devs[0].percent)
                self.assertEqual(online_devs[0].support_status, STATUS_UNSUPPORTED)
                # 拔出后清理，重插自动恢复
                self.assertEqual(mgr2.poll([]), [])
                self.assertEqual(len(mgr2.poll([kb_row])), 1)

                # 4. 移除手动绑定后持久化清零
                with patch.object(app, "_push_state_to_ui"), \
                     patch.object(app, "_update_tray_visual"), \
                     patch.object(app, "_sync_floating_widget"), \
                     patch.object(app, "_poll_once"):
                    app.remove_manual_device(rule_id)
                self.assertEqual(app.cfg.manual_devices, [])
                self.assertEqual(load_config().manual_devices, [])

    def test_bluetooth_chinese_generic_service_names_and_avrcp_audio_profile(self):
        """Win10 中文蓝牙服务占位名不覆盖真实耳机型号，AVRCP/A2DP 节点正确归类为耳机。"""
        nodes = [
            {"instance_id": r"BTHENUM\{0000110E-0000-1000-8000-00805F9B34FB}_LOCALMFG&0002\7&1234&0&AABBCCDDEEFF_C00000000",
             "name": "蓝牙音频设备", "is_connected": True, "battery": 75},
            {"instance_id": r"BTHENUM\DEV_AABBCCDDEEFF", "name": "Edifier W820NB Plus", "is_connected": True},
        ]
        devs = aggregate_bluetooth_pnp_nodes(nodes)
        self.assertEqual(len(devs), 1)
        self.assertEqual(devs[0].name, "Edifier W820NB Plus")
        self.assertEqual(devs[0].kind, KIND_HEADSET)
        self.assertEqual(devs[0].percent, 75)

    def test_settings_manual_ui_script_syntax_and_api_contract(self):
        """校验单窗口 ui/index.html 手动识别入口、JS 完整语法与 _JsApi 桥接方法契约。"""
        import re
        import shutil
        import subprocess

        html_path = Path(__file__).resolve().parents[1] / "src" / "battdock" / "ui" / "index.html"
        html = html_path.read_text(encoding="utf-8")
        for token in (
            "btnManualRecognize",
            "manualRecognizeCard",
            "openManualRecognizePanel",
            "scan_manual_candidates",
            "probe_manual_device",
            "remove_manual_device",
            "copy_device_fingerprint",
        ):
            self.assertIn(token, html)

        for api_name in (
            "scan_manual_candidates",
            "probe_manual_device",
            "remove_manual_device",
            "copy_device_fingerprint",
        ):
            self.assertTrue(hasattr(mba._JsApi, api_name), f"_JsApi 缺少 {api_name}")

        scripts = re.findall(r"<script>([\s\S]*?)</script>", html)
        self.assertTrue(scripts)
        node_bin = shutil.which("node")
        if node_bin:
            proc = subprocess.run(
                [node_bin, "--check", "-"],
                input=scripts[-1],
                text=True,
                encoding="utf-8",
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(proc.returncode, 0, f"settings.html JS 语法错误:\n{proc.stderr}")

    def test_gamepad_icon_svg_pil_and_manual_kind_support(self):
        """校验游戏手柄统一黑白实心 SVG/PIL 图标、资源文件及手动绑定 gamepad 类型保留。"""
        from battdock.device_icons import canonical_device_icon_kind, get_device_icons_svg_map, render_device_icon_pil
        from battdock.providers.base import KIND_GAMEPAD

        self.assertEqual(canonical_device_icon_kind(KIND_GAMEPAD), KIND_GAMEPAD)
        self.assertEqual(canonical_device_icon_kind("controller"), KIND_GAMEPAD)
        svg_map = get_device_icons_svg_map(20)
        self.assertIn(KIND_GAMEPAD, svg_map)
        self.assertNotEqual(svg_map[KIND_GAMEPAD], svg_map["other"])

        im_l = render_device_icon_pil(KIND_GAMEPAD, 24, is_dark=False)
        im_d = render_device_icon_pil(KIND_GAMEPAD, 24, is_dark=True)
        self.assertEqual(im_l.size, (24, 24))
        self.assertNotEqual(im_l.tobytes(), im_d.tobytes())
        # 确保有明显的非透明像素（非空图）
        alpha_vals = im_l.getchannel("A").tobytes()
        self.assertGreater(sum(1 for a in alpha_vals if a > 128), 100)

        svg_asset = Path(__file__).resolve().parents[1] / "src" / "battdock" / "assets" / "icons" / "gamepad.svg"
        self.assertTrue(svg_asset.is_file())
        self.assertIn("viewBox=\"0 0 24 24\"", svg_asset.read_text(encoding="utf-8"))

        # 手动绑定选择 gamepad 不会退化为 other
        self.assertEqual(DeviceManager._normalize_manual_kind("gamepad"), KIND_GAMEPAD)


if __name__ == "__main__":
    unittest.main()
