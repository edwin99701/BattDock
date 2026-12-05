
import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from battdock import app_config
from battdock import mouse_battery_app as mba
from battdock.app_config import AppConfig, get_floating_config, load_config
from battdock.providers.base import DeviceBattery, KIND_HEADSET, KIND_KEYBOARD, KIND_MOUSE


class TestDeviceReorder(unittest.TestCase):
    def test_reorder_and_move_persist_and_sync_all_views(self):
        """3+ 设备任意调整至首/中/末位、微调、落盘重启后，主窗口/托盘浮层/悬浮窗顺序完全一致。"""
        d1 = DeviceBattery("dev:1", "Logitech G Pro Wireless", "Logitech", KIND_MOUSE, online=True, percent=80)
        d2 = DeviceBattery("dev:2", "Keychron K8", "Keychron", KIND_KEYBOARD, online=True, percent=65)
        d3 = DeviceBattery("dev:3", "Sony WH-1000XM5", "Sony", KIND_HEADSET, online=True, percent=50)
        d4 = DeviceBattery("dev:4", "Razer Viper V3 Pro", "Razer", KIND_MOUSE, online=True, percent=40)

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            with patch.object(app_config, "CONFIG_PATH", cfg_path), \
                 patch.object(mba, "load_config", return_value=AppConfig()):
                app = mba.MouseBatteryApp(start_hidden=True)
                app.devices = [d1, d2, d3, d4]
                with patch.object(app, "_push_state_to_ui"), \
                     patch.object(app, "_update_tray_visual"), \
                     patch.object(app, "_sync_floating_widget"):
                    # 拖到中间位：[d1, d3, d2, d4]
                    app.reorder_devices(["dev:1", "dev:3", "dev:2", "dev:4"])
                    self.assertEqual([d["device_id"] for d in app._sorted_devices()], ["dev:1", "dev:3", "dev:2", "dev:4"])
                    # 拖到首位：[d4, d1, d3, d2]
                    app.reorder_devices(["dev:4", "dev:1", "dev:3", "dev:2"])
                    self.assertEqual([d["device_id"] for d in app._sorted_devices()], ["dev:4", "dev:1", "dev:3", "dev:2"])
                    # 拖到末位：[d1, d3, d2, d4]
                    app.reorder_devices(["dev:1", "dev:3", "dev:2", "dev:4"])
                    # 上移/下移微调兜底：dev:2 上移一位 -> [d1, d2, d3, d4]；再下移一位 -> [d1, d3, d2, d4]
                    app.move_device_order("dev:2", -1)
                    self.assertEqual([d["device_id"] for d in app._sorted_devices()], ["dev:1", "dev:2", "dev:3", "dev:4"])
                    app.move_device_order("dev:2", 1)
                    expected = ["dev:1", "dev:3", "dev:2", "dev:4"]
                    self.assertEqual([d["device_id"] for d in app._sorted_devices()], expected)

                    # 托盘悬停浮层与桌面悬浮窗顺序严格同步
                    tray_rows = app._build_tray_hover_rows()
                    self.assertEqual([r.device_id for r in tray_rows], expected)
                    flt_items = app._build_floating_device_items(get_floating_config(app.cfg))
                    self.assertEqual([it.device_id for it in flt_items], expected)

                # 模拟重启后从 config.json 恢复，顺序完全一致
                reloaded_cfg = load_config()
                with patch.object(mba, "load_config", return_value=reloaded_cfg):
                    app2 = mba.MouseBatteryApp(start_hidden=True)
                    app2.devices = [d1, d2, d3, d4]
                    self.assertEqual([d["device_id"] for d in app2._sorted_devices()], expected)
                    self.assertEqual([r.device_id for r in app2._build_tray_hover_rows()], expected)
                    self.assertEqual([it.device_id for it in app2._build_floating_device_items(get_floating_config(app2.cfg))], expected)

    def test_settings_three_button_sort_and_no_drag_contract(self):
        """验证设备管理页已移除拖拽手柄并替换为「排序」下拉 + 「置顶 / 上移 / 下移」三按钮且逻辑正确。"""
        html_path = Path(__file__).resolve().parent.parent / "src" / "battdock" / "ui" / "index.html"
        html = html_path.read_text(encoding="utf-8")
        self.assertNotIn("dev-drag-handle", html)
        self.assertNotIn("isDeviceDragging", html)
        self.assertNotIn("dev-drop-line", html)
        self.assertIn("cs-devSort", html)
        self.assertIn("dev-sort-btn", html)
        self.assertIn("pinDevTop", html)
        self.assertIn("moveDev", html)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with patch.object(app_config, "DATA_DIR", tmp_path), \
                 patch.object(app_config, "CONFIG_PATH", tmp_path / "config.json"), \
                 patch.object(app_config, "LEGACY_CONFIG_PATH", tmp_path / "legacy.json"), \
                 patch.object(mba, "DATA_DIR", tmp_path), \
                 patch.object(mba, "save_config", app_config.save_config), \
                 patch.object(mba, "load_config", app_config.load_config):
                app = mba.MouseBatteryApp(start_hidden=True)
                d1 = DeviceBattery("vgn:m1", "Mouse A", "VGN", KIND_MOUSE, online=True, percent=90)
                d2 = DeviceBattery("vgn:k1", "Keyboard B", "Keychron", KIND_KEYBOARD, online=True, percent=25)
                d3 = DeviceBattery("vgn:h1", "Headset C", "Sony", KIND_HEADSET, online=True, percent=55)
                app.devices = [d1, d2, d3]
                app.cfg.device_prefs["vgn:m1"] = {"order": 0}
                app.cfg.device_prefs["vgn:k1"] = {"order": 10}
                app.cfg.device_prefs["vgn:h1"] = {"order": 20}

                app.pin_device_to_top("vgn:h1")
                self.assertEqual([d["device_id"] for d in app._sorted_devices()], ["vgn:h1", "vgn:m1", "vgn:k1"])

                app.update_settings({"device_sort_mode": "low_battery"})
                self.assertEqual([d["device_id"] for d in app._sorted_devices()], ["vgn:k1", "vgn:h1", "vgn:m1"])
                self.assertEqual([r.device_id for r in app._build_tray_hover_rows()], ["vgn:k1", "vgn:h1", "vgn:m1"])
                self.assertEqual([it.device_id for it in app._build_taskbar_strip_items()], ["vgn:k1", "vgn:h1", "vgn:m1"])
                self.assertEqual([it.device_id for it in app._build_floating_device_items(get_floating_config(app.cfg))], ["vgn:k1", "vgn:h1", "vgn:m1"])


if __name__ == "__main__":
    unittest.main()
