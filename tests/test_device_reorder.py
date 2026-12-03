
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

    def test_settings_drag_algorithm_and_freeze_invariants(self):
        """验证单窗口 ui/index.html 设置视图拖拽中线插入纯函数（3/4 项首中末位）、冻结重绘与防飞顶飞底不变量。"""
        html_path = Path(__file__).resolve().parent.parent / "src" / "battdock" / "ui" / "index.html"
        html = html_path.read_text(encoding="utf-8")
        self.assertIn("isDeviceDragging", html)
        self.assertIn("pendingDeviceMgrData", html)
        self.assertIn("dev-drop-line", html)
        self.assertIn("dev-move-btn", html)

        # 提取 _computeDeviceReorderTarget 并在本机 Node.js（若可用）直接执行边界断言
        match = re.search(r"(function _computeDeviceReorderTarget\([\s\S]*?\n  \})", html)
        self.assertIsNotNone(match, "_computeDeviceReorderTarget 未找到")
        node = shutil.which("node")
        if node:
            js_code = match.group(1) + r"""
const assert = require("assert");
// 4 张卡片（含一张展开高度不同的卡片），验证中线精确插入首位、中间位、末位与原位
const snaps = [
  { did: "a", top: 100, bottom: 160, height: 60, midY: 130 },
  { did: "b", top: 168, bottom: 288, height: 120, midY: 228 },
  { did: "c", top: 296, bottom: 356, height: 60, midY: 326 },
  { did: "d", top: 364, bottom: 424, height: 60, midY: 394 },
];
// 将 a 拖到 b 的下半区 (240 > b.midY 228, < c.midY 326) -> 精准插在 b 与 c 之间，绝不飞到底部
let r = _computeDeviceReorderTarget(snaps, 0, 240);
assert.deepStrictEqual(r.newIds, ["b", "a", "c", "d"]);
assert.strictEqual(r.changed, true);

// 将 d 拖到 a 的上半区 (110 < a.midY 130) -> 精准插在首位
r = _computeDeviceReorderTarget(snaps, 3, 110);
assert.deepStrictEqual(r.newIds, ["d", "a", "b", "c"]);

// 将 d 拖到 b 的上半区 (180 > a.midY 130, < b.midY 228) -> 精准插在 a 与 b 之间，绝不飞到顶部
r = _computeDeviceReorderTarget(snaps, 3, 180);
assert.deepStrictEqual(r.newIds, ["a", "d", "b", "c"]);

// 将 b 拖到 c 的下半区 (340 > c.midY 326, < d.midY 394) -> 精准插在 c 与 d 之间
r = _computeDeviceReorderTarget(snaps, 1, 340);
assert.deepStrictEqual(r.newIds, ["a", "c", "b", "d"]);

// 将 a 拖到最底部下方 (500 > d.midY 394) -> 精准落在末位
r = _computeDeviceReorderTarget(snaps, 0, 500);
assert.deepStrictEqual(r.newIds, ["b", "c", "d", "a"]);

// 将 b 停在自身原位区间 (200 在 a.midY 130 与 c.midY 326 之间) -> 原位不变
r = _computeDeviceReorderTarget(snaps, 1, 200);
assert.deepStrictEqual(r.newIds, ["a", "b", "c", "d"]);
assert.strictEqual(r.changed, false);
console.log("JS_REORDER_OK");
"""
            res = subprocess.run([node, "-e", js_code], capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, f"Node.js 排序算法断言失败: {res.stderr}")
            self.assertIn("JS_REORDER_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
