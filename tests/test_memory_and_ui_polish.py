"""后台内存瘦身、隔离选图子进程、清单懒加载、工作集修剪、手动识别精简、阈值下拉与设备短名单元测试。"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))

import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battdock.app_config import AppConfig, set_device_pref
from battdock import device_icons as di
from battdock import floating_widget as fw
from battdock import mouse_battery_app as mba
from battdock.providers.base import DeviceBattery, KIND_HEADSET, KIND_KEYBOARD, KIND_MOUSE, KIND_SPEAKER
from battdock.providers.device_naming import format_alert_device_name, format_main_device_name
from battdock.providers.manager import DeviceManager
from battdock import tray_hover_popup as thp
class TestBackgroundMemorySlimming(unittest.TestCase):
    def _make_stub_app(self) -> mba.MouseBatteryApp:
        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)
        app.window = MagicMock()
        app.hwnd = 0x54321
        return app

    def test_pick_icon_dialog_cli_entry_writes_utf8_json_without_single_instance_lock(self):
        """验证 --pick-icon-dialog 极简入口直接输出 UTF-8 路径 JSON，不碰单实例互斥量。"""
        out = io.BytesIO()
        fake_stdout = MagicMock()
        fake_stdout.buffer = out
        with patch.object(mba, "_open_native_icon_file_dialog", return_value=r"C:\测试目录\图标.png") as mock_dlg, \
             patch.object(sys, "stdout", fake_stdout):
            rc = mba._run_pick_icon_dialog_cli(["--pick-icon-dialog"])
        self.assertEqual(rc, 0)
        mock_dlg.assert_called_once()
        parsed = json.loads(out.getvalue().decode("utf-8"))
        self.assertEqual(parsed, {"path": r"C:\测试目录\图标.png"})

        # main() 遇到 --pick-icon-dialog 时应立即退出且绝不申请单实例互斥量
        with patch.object(sys, "argv", ["BattDock.exe", "--pick-icon-dialog"]), \
             patch.object(mba, "_run_pick_icon_dialog_cli", return_value=0) as mock_cli, \
             patch.object(mba, "_acquire_single_instance") as mock_mutex:
            with self.assertRaises(SystemExit) as cm:
                mba.main()
        self.assertEqual(cm.exception.code, 0)
        mock_cli.assert_called_once_with(["--pick-icon-dialog"])
        mock_mutex.assert_not_called()

    def test_choose_device_icon_file_runs_isolated_subprocess_and_updates_icon(self):
        """验证选图改为短命子进程隔离，选完后即时更新并推送前端，主进程绝不直接调用 OpenFileDialog。"""
        app = self._make_stub_app()
        done = threading.Event()

        def _fake_set(did: str, path: str):
            done.set()
            return {"ok": True, "custom_icon": "file:demo.png"}

        with patch.object(mba, "_run_pick_icon_dialog_subprocess", return_value=r"D:\avatar.png") as mock_sub, \
             patch.object(app, "set_device_custom_icon_from_path", side_effect=_fake_set) as mock_set, \
             patch.object(mba, "_is_window_alive", return_value=True), \
             patch.object(mba, "_safe_eval_js") as mock_eval:
            res = app.choose_device_icon_file("mouse:1")
            self.assertEqual(res, {"ok": True, "pending": True})
            self.assertTrue(done.wait(3.0))
        mock_sub.assert_called_once()
        mock_set.assert_called_once_with("mouse:1", r"D:\avatar.png")
        self.assertTrue(any("onCustomIconPickDone" in c.args[1] for c in mock_eval.call_args_list))

        # 确认主源码中不再存在主进程内 WinForms.OpenFileDialog 调用
        src = (ROOT / "src" / "battdock" / "mouse_battery_app.py").read_text(encoding="utf-8")
        self.assertNotIn("WinForms.OpenFileDialog", src)

    def test_supported_devices_catalog_lazy_loaded_via_bridge_and_released_on_close(self):
        """验证支持设备清单不静态内嵌在 ui/index.html，改由 JS 桥按需拉取并在离开视图时释放。"""
        app = self._make_stub_app()
        api = mba._JsApi(app, "main")
        catalog = api.get_supported_devices_catalog()
        self.assertIsInstance(catalog, list)
        self.assertGreaterEqual(len(catalog), 25)
        total_items = sum(len(g.get("items", [])) for g in catalog)
        self.assertGreaterEqual(total_items, 200)

        html = (ROOT / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("const BRAND_CATALOG = [", html)
        self.assertIn("get_supported_devices_catalog", html)
        self.assertIn("function releaseSupportedCatalog()", html)
        self.assertIn("brandCatalog = null;", html)
        self.assertIn('wrap.innerHTML = ""', html)

    def test_working_set_trim_calls_gc_and_win32_apis_and_respects_visibility(self):
        """验证隐藏后延迟修剪闲置工作集、唤出时取消定时器、可见态跳过修剪。"""
        app = self._make_stub_app()

        # 1. trim_process_working_set 调用 gc.collect + SetProcessWorkingSetSize(-1, -1) + K32EmptyWorkingSet
        fake_k32 = MagicMock()
        fake_k32.GetCurrentProcess.return_value = 0x100
        fake_k32.SetProcessWorkingSetSize.return_value = 1
        fake_k32.K32EmptyWorkingSet.return_value = 1
        with patch.object(mba.gc, "collect") as mock_gc, \
             patch.object(mba.ctypes.windll, "kernel32", fake_k32):
            ok = mba.trim_process_working_set()
        self.assertTrue(ok)
        mock_gc.assert_called_once()
        fake_k32.SetProcessWorkingSetSize.assert_called_once()
        fake_k32.K32EmptyWorkingSet.assert_called_once_with(0x100)

        # 2. _hide_main_window 触发延迟修剪定时器，show_main_window 取消未执行定时器
        with patch.object(mba, "_is_window_alive", return_value=True), \
             patch.object(app, "_reset_window_interaction_state"), \
             patch.object(mba, "_set_form_visibility"), \
             patch.object(app, "_schedule_background_memory_trim") as mock_sched:
            app._hide_main_window()
        mock_sched.assert_called_once_with(mba.BACKGROUND_TRIM_DELAY_SEC)

        # 3. 隐藏态执行 _run_background_memory_trim 清理缓存并修剪；可见态直接跳过
        app._allow_show = True
        with patch.object(mba, "trim_process_working_set") as mock_trim:
            self.assertFalse(app._run_background_memory_trim())
        mock_trim.assert_not_called()

        app._allow_show = False
        with patch.object(app, "_is_ui_window_visible", return_value=False), \
             patch.object(mba, "clear_custom_icon_cache") as mock_clear_ico, \
             patch.object(app.tray_hover_popup, "trim_caches") as mock_trim_hover, \
             patch.object(app.floating_widget, "trim_caches") as mock_trim_flt, \
             patch.object(mba, "trim_process_working_set", return_value=True) as mock_trim:
            self.assertTrue(app._run_background_memory_trim())
        mock_clear_ico.assert_called_once()
        mock_trim_hover.assert_called_once()
        mock_trim_flt.assert_called_once()
        mock_trim.assert_called_once()

    def test_custom_icon_and_gdi_caches_are_bounded_and_disposed(self):
        """验证 device_icons、floating_widget 与 tray_hover_popup 缓存均有上限且正确释放。"""
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            di.clear_custom_icon_cache()
            for i in range(di.MAX_DATA_URL_CACHE_ENTRIES + 8):
                fp = tdir / f"ico_{i}.png"
                Image.new("RGBA", (16, 16), (i % 255, 80, 120, 255)).save(fp)
                url = di.get_custom_icon_data_url(f"file:ico_{i}.png", icons_dir=tdir)
                self.assertTrue(url.startswith("data:image/png;base64,"))
            with di._DATA_URL_CACHE_LOCK:
                self.assertLessEqual(len(di._DATA_URL_CACHE), di.MAX_DATA_URL_CACHE_ENTRIES)
            di.clear_custom_icon_cache()
            with di._DATA_URL_CACHE_LOCK:
                self.assertEqual(len(di._DATA_URL_CACHE), 0)

        # 验证 floating_widget 与 tray_hover_popup 隐藏时 trim_caches 释放全部缓存位图
        flt = fw.DesktopFloatingWidget(
            get_native_host=lambda: None,
            get_work_area=lambda: (0, 0, 1920, 1040),
            get_dpi_scale=lambda: 1.0,
            on_position_saved=lambda x, y: None,
            on_double_click=lambda: None,
        )
        flt._visible = False
        mock_bmp = MagicMock()
        flt._icon_cache[("mouse", "", 20, False, False, 0.0)] = mock_bmp
        with patch.object(flt, "_run_on_ui", side_effect=lambda fn: fn()):
            flt.trim_caches()
        self.assertEqual(len(flt._icon_cache), 0)
        mock_bmp.Dispose.assert_called_once()

        pop = thp.TrayHoverPopup(
            get_native_host=lambda: None,
            get_rows_snapshot=lambda: [],
            get_theme=lambda: "light",
            get_animations_enabled=lambda: False,
            is_enabled=lambda: True,
        )
        pop._visible_logical = False
        mock_bmp2 = MagicMock()
        pop._icon_cache[("mouse", "", 16, False, False)] = mock_bmp2
        with patch.object(pop, "_run_on_ui", side_effect=lambda fn: fn()):
            pop.trim_caches()
        self.assertEqual(len(pop._icon_cache), 0)
        mock_bmp2.Dispose.assert_called_once()


class TestManualPanelTierDropdownsAndShortNames(unittest.TestCase):
    def test_manual_recognition_panel_copy_dedup_and_speaker_kind(self):
        """验证手动识别面板移除灰框、精简按钮、去重复制按钮、补全音箱并支持 speaker 探测。"""
        html = (ROOT / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("manual-safety-note", html)
        self.assertNotIn("已过滤系统虚拟 HID，仅执行安全只读探测。", html)
        self.assertNotIn("只读探测并添加", html)
        self.assertNotIn("复制脱敏指纹", html)
        self.assertNotIn("复制脱敏设备指纹", html)
        self.assertNotIn("仍添加到主列表（电量显示 —）", html)

        manual_block = html.split('id="manualRecognizeCard"', 1)[1].split("</section>", 1)[0]
        self.assertIn(">添加设备</button>", manual_block)
        self.assertIn(">复制设备信息</button>", manual_block)
        seg_block = manual_block.split('id="manualKindSeg"', 1)[1].split("</div>", 1)[0]
        for k, label in (
            ("mouse", "鼠标"),
            ("keyboard", "键盘"),
            ("headset", "耳机"),
            ("gamepad", "手柄"),
            ("speaker", "音箱"),
            ("other", "其他"),
        ):
            self.assertIn(f'data-val="{k}"', seg_block)
            self.assertIn(label, seg_block)

        from battdock.i18n import tr
        self.assertIn("manual.no_battery", html)
        self.assertEqual(tr("manual.no_battery", "zh-CN"), "暂不支持读取电量")
        self.assertIn("manual.add_anyway", html)
        self.assertEqual(tr("manual.add_anyway", "zh-CN"), "仍要添加")
        self.assertNotIn("暂未检测到该设备的公开只读电量通道", html)
        self.assertNotIn("manual-result-box ok", html)
        for fn_tok in (
            "function clearManualProbeState",
            "function onManualDeviceAdded",
            "clear_manual_probe_result",
        ):
            self.assertIn(fn_tok, html)

        # 后端 probe_manual_candidate 保留 speaker 类型且使用极简提示
        mgr = DeviceManager(providers=[])
        cand = {
            "candidate_id": "manual:bluetooth:aabbccddeeff",
            "source": "bluetooth",
            "identity": "aabbccddeeff",
            "name": "JBL Flip 6",
            "raw_name": "JBL Flip 6",
            "brand": "JBL",
            "connection_mode": "蓝牙",
        }
        with patch("battdock.providers.manager.query_windows_bluetooth_pnp_batteries", return_value=[]):
            res = mgr.probe_manual_candidate(cand, kind=KIND_SPEAKER)
        self.assertEqual(res["rule"]["kind"], KIND_SPEAKER)
        self.assertEqual(res["message"], "暂不支持读取电量")

        # 验证仍要添加（commit_if_no_battery=True）成功后立即清空 probe_result 并触发 onManualDeviceAdded
        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)
        app.window = MagicMock()
        app.hwnd = 0x12345
        app._manual_scan_state["candidates"] = [cand]
        app._manual_scan_state["probe_result"] = {"message": "暂不支持读取电量", "battery_found": False, "committed": False}

        # clear_manual_probe_result 清空探测结果与错误
        app._manual_scan_state["error"] = "旧错误"
        cleared = mba._JsApi(app, "main").clear_manual_probe_result()
        self.assertIsNone(cleared["probe_result"])
        self.assertEqual(cleared["error"], "")

        done = threading.Event()
        with tempfile.TemporaryDirectory() as tmp:
            from battdock import app_config
            cfg_path = Path(tmp) / "config.json"
            with patch.object(app_config, "CONFIG_PATH", cfg_path), \
                 patch.object(app.manager, "probe_manual_candidate", return_value=res), \
                 patch.object(app, "_poll_once"), \
                 patch.object(app, "_push_state_to_ui", side_effect=lambda *a, **kw: done.set() if app.cfg.manual_devices else None), \
                 patch.object(mba, "_is_window_alive", return_value=True), \
                 patch.object(mba, "_safe_eval_js") as mock_eval:
                app.probe_manual_device(cand, kind=KIND_SPEAKER, commit_if_no_battery=True)
                self.assertTrue(done.wait(3.0))
        self.assertIsNone(app._manual_scan_state["probe_result"])
        self.assertEqual(app._manual_scan_state["candidates"], [])
        self.assertTrue(any("onManualDeviceAdded" in c.args[1] for c in mock_eval.call_args_list))

    def test_tier_threshold_dropdowns_presets_and_legacy_custom_value_compat(self):
        """验证三级阈值改用统一 cselect 下拉框，预设完整且自动保留老配置非预设数值。"""
        html = (ROOT / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        alerts_block = html.split('id="page-alerts"', 1)[1].split("</section>", 1)[0]
        for idx in (0, 1, 2):
            self.assertIn(f'id="cs-tier-{idx}"', alerts_block)
            self.assertNotIn(f'id="tier-val-{idx}"', alerts_block)
        self.assertNotIn("pct-spins", alerts_block)
        self.assertNotIn('type="number"', alerts_block)

        # 使用 Node 执行真实前端 buildTierSelectOptions 校验预设与老配置非预设兼容
        node_bin = shutil.which("node")
        if node_bin:
            m = re.search(
                r"(const TIER_PRESETS = \[[\s\S]*?\];\s*function buildTierSelectOptions[\s\S]*?\n  \})",
                html,
            )
            self.assertIsNotNone(m, "未找到 buildTierSelectOptions 定义")
            js_test = (
                m.group(1)
                + "\n"
                + "const r0 = buildTierSelectOptions(0, 30).map(o => o.label);\n"
                + "const r1 = buildTierSelectOptions(1, 20).map(o => o.label);\n"
                + "const r2 = buildTierSelectOptions(2, 10).map(o => o.label);\n"
                + "const leg0 = buildTierSelectOptions(0, 28).map(o => o.value);\n"
                + "const leg1 = buildTierSelectOptions(1, 18).map(o => o.value);\n"
                + "const leg2 = buildTierSelectOptions(2, 7).map(o => o.value);\n"
                + "console.log(JSON.stringify({r0, r1, r2, leg0, leg1, leg2}));\n"
            )
            proc = subprocess.run(
                [node_bin, "-e", js_test],
                text=True,
                encoding="utf-8",
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            res = json.loads(proc.stdout)
            self.assertEqual(res["r0"], ["50%", "40%", "35%", "30%", "25%"])
            self.assertEqual(res["r1"], ["25%", "20%", "15%"])
            self.assertEqual(res["r2"], ["15%", "10%", "5%"])
            self.assertEqual(res["leg0"], ["50", "40", "35", "30", "28", "25"])
            self.assertEqual(res["leg1"], ["25", "20", "18", "15"])
            self.assertEqual(res["leg2"], ["15", "10", "7", "5"])

    def test_alert_popup_and_main_page_short_device_names(self):
        """验证弹窗精简短名与主页面末尾冗余后缀裁剪，且用户自定义别名始终最高优先。"""
        d_vgn = DeviceBattery("vgn:1", "VGN Dragonfly F2 Pro Max", "VGN", KIND_MOUSE, vid=0x3554, pid=0xFB3E)
        d_vxe = DeviceBattery("vxe:1", "VXE Dragonfly R1 Pro Max", "VXE", KIND_MOUSE)
        d_logi = DeviceBattery("logi:1", "Logitech G Pro X Superlight 2 Wireless Gaming Mouse", "Logitech", KIND_MOUSE)
        d_razer = DeviceBattery("rz:1", "Razer Viper V3 Pro Wireless Receiver", "Razer", KIND_MOUSE)
        d_kb = DeviceBattery("kb:1", "Keychron K2 Pro Wireless Mechanical Keyboard", "Keychron", KIND_KEYBOARD)
        d_sony = DeviceBattery("sony:1", "Sony Wireless Controller", "Sony", KIND_MOUSE)

        # 弹窗短名：去掉 Dragonfly 等冗余中间词，别名最高优先
        self.assertEqual(format_alert_device_name(d_vgn), ("VGN F2 Pro Max", "VGN Dragonfly F2 Pro Max"))
        self.assertEqual(format_alert_device_name(d_vxe), ("VXE R1 Pro Max", "VXE Dragonfly R1 Pro Max"))
        self.assertEqual(format_alert_device_name(d_vgn, alias="主力鼠标"), ("主力鼠标", "主力鼠标"))
        self.assertEqual(format_alert_device_name(None), ("无线外设", "无线外设"))

        # 主页面短名：自动裁剪末尾冗余后缀，不损失品牌型号辨识度，不退化为纯品牌名
        self.assertEqual(format_main_device_name(d_logi), "Logitech G Pro X Superlight 2")
        self.assertEqual(format_main_device_name(d_razer), "Razer Viper V3 Pro")
        self.assertEqual(format_main_device_name(d_kb), "Keychron K2 Pro")
        self.assertEqual(format_main_device_name(d_vgn), "VGN Dragonfly F2 Pro Max")
        self.assertEqual(format_main_device_name(d_sony), "Sony Wireless Controller")
        self.assertEqual(format_main_device_name(d_logi, alias="办公主力"), "办公主力")

        # MouseBatteryApp._sorted_devices 集成校验
        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)
        app.devices = [d_logi, d_razer]
        set_device_pref(app.cfg, "rz:1", {"alias": "自定义雷蛇"})
        rows = app._sorted_devices(include_hidden=True)
        by_id = {r["device_id"]: r for r in rows}
        self.assertEqual(by_id["logi:1"]["display_name"], "Logitech G Pro X Superlight 2")
        self.assertEqual(by_id["logi:1"]["original_name"], "Logitech G Pro X Superlight 2 Wireless Gaming Mouse")
        self.assertEqual(by_id["rz:1"]["display_name"], "自定义雷蛇")


if __name__ == "__main__":
    unittest.main()
