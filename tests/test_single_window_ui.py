"""单窗口双视图极简 UI、直角外框与生命周期回归测试。"""

import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))

import ctypes
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battdock.app_config import AppConfig
from battdock import mouse_battery_app as mba
class TestSingleWindowDualViewAndSquareChrome(unittest.TestCase):
    def _make_stub_app(self) -> mba.MouseBatteryApp:
        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)
        app.window = MagicMock()
        app.hwnd = 0x12345
        return app

    def test_open_and_close_settings_reuse_single_window_without_second_webview(self):
        app = self._make_stub_app()
        app._push_state_to_ui = MagicMock()
        app._reset_window_interaction_state = MagicMock()
        app._center_main_hwnd = MagicMock()
        app._hide_tray_hover_popup = MagicMock()

        with patch.object(mba.webview, "create_window") as mock_create, \
             patch.object(mba, "_is_window_alive", return_value=True), \
             patch.object(app, "_find_hwnd_for", return_value=app.hwnd), \
             patch.object(mba, "_apply_window_chrome"), \
             patch.object(mba, "_bring_hwnd_to_foreground"), \
             patch.object(mba, "_set_form_visibility"), \
             patch.object(mba, "_safe_eval_js") as mock_eval, \
             patch.object(ctypes.windll.user32, "IsWindowVisible", return_value=1), \
             patch.object(ctypes.windll.user32, "IsIconic", return_value=0):
            # 1. 打开设置（默认 general）
            app.open_settings_window("general")
            mock_create.assert_not_called()
            self.assertIsNone(app.settings_window)
            self.assertEqual(app._active_view, "settings")
            self.assertEqual(app._active_settings_section, "general")
            self.assertTrue(any('enterSettingsView("general"' in c.args[1] for c in mock_eval.call_args_list))

            # 2. 托盘“检查更新”直达 about 分页，同样不创建第二窗口
            mock_eval.reset_mock()
            app.open_settings_window("about")
            mock_create.assert_not_called()
            self.assertIsNone(app.settings_window)
            self.assertEqual(app._active_view, "settings")
            self.assertEqual(app._active_settings_section, "about")
            self.assertTrue(any('enterSettingsView("about"' in c.args[1] for c in mock_eval.call_args_list))

            # 3. 返回主视图
            mock_eval.reset_mock()
            app.close_settings_window()
            self.assertEqual(app._active_view, "main")
            self.assertTrue(any("exitSettingsView(" in c.args[1] for c in mock_eval.call_args_list))

            # 4. 托盘左键 / 单实例唤出主窗口复用同一主窗
            mock_eval.reset_mock()
            app.show_main_window()
            mock_create.assert_not_called()
            self.assertIsNone(app.settings_window)
            self.assertEqual(app._active_view, "main")

    def test_single_click_close_and_js_api_contract(self):
        app = self._make_stub_app()
        app.close_main_window = MagicMock()
        api = mba._JsApi(app, "main")

        # 点击右上角 × 一次直接走 close_main_window
        api.close_window()
        app.close_main_window.assert_called_once()

        # set_active_view 同步当前视图与设置分页
        api.set_active_view("settings", "devices")
        self.assertEqual((app._active_view, app._active_settings_section), ("settings", "devices"))
        api.set_active_view("main")
        self.assertEqual(app._active_view, "main")

    @unittest.skipUnless(sys.platform == "win32", "仅在 Windows 上验证 DWM 直角外框调用")
    def test_apply_window_chrome_uses_crisp_square_frame_without_rgn_clipping(self):
        dwm_calls: list[tuple[int, int]] = []

        def _fake_dwm_set_attr(_hwnd, attr, ptr, _size):
            val = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_int)).contents.value
            dwm_calls.append((int(attr), int(val)))
            return 0

        fake_dwmapi = MagicMock()
        fake_dwmapi.DwmSetWindowAttribute.side_effect = _fake_dwm_set_attr
        fake_dwmapi.DwmExtendFrameIntoClientArea.return_value = 0

        # Win11: 显式设置 DWMWCP_DONOTROUND (1) + DWMWA_BORDER_COLOR = NONE，且绝不调用 SetWindowRgn
        with patch.object(mba, "is_own_process_window", return_value=True), \
             patch.object(mba, "is_windows_11", return_value=True), \
             patch.object(ctypes.windll, "dwmapi", fake_dwmapi), \
             patch.object(mba, "apply_window_rounded_corners") as mock_rgn:
            mba._apply_window_chrome(0x2222, is_dark=True)
            mock_rgn.assert_not_called()

        attrs_win11 = dict(dwm_calls)
        self.assertEqual(attrs_win11.get(33), 1)  # DWMWA_WINDOW_CORNER_PREFERENCE = DWMWCP_DONOTROUND
        self.assertEqual(attrs_win11.get(34), -2)  # DWMWA_BORDER_COLOR = 0xFFFFFFFE (c_int -> -2)

        # Win10: 禁用非客户区渲染 + 零边距扩展，绝不调用 CreateRoundRectRgn / SetWindowRgn
        dwm_calls.clear()
        fake_dwmapi.DwmExtendFrameIntoClientArea.reset_mock()
        with patch.object(mba, "is_own_process_window", return_value=True), \
             patch.object(mba, "is_windows_11", return_value=False), \
             patch.object(ctypes.windll, "dwmapi", fake_dwmapi), \
             patch.object(mba, "apply_window_rounded_corners") as mock_rgn:
            mba._apply_window_chrome(0x2222, is_dark=False)
            mock_rgn.assert_not_called()

        attrs_win10 = dict(dwm_calls)
        self.assertEqual(attrs_win10.get(2), 1)  # DWMWA_NCRENDERING_POLICY = DWMNCRP_DISABLED
        fake_dwmapi.DwmExtendFrameIntoClientArea.assert_called_once()

    def test_minimalist_ui_no_statusbar_square_outer_frame_and_js_syntax(self):
        index_html = (ROOT / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        common_css = (ROOT / "src" / "battdock" / "ui" / "common.css").read_text(encoding="utf-8")

        # 废弃的独立设置页已移除
        self.assertFalse((ROOT / "src" / "battdock" / "ui" / "settings.html").exists())

        # 无底部常驻状态栏
        self.assertNotIn("<footer", index_html)
        self.assertNotIn("class=\"statusbar\"", index_html)

        # 顶栏具备刷新、设置按钮与双视图切换结构 + 按需轻量可关闭提示条
        for token in (
            'id="refreshBtn"',
            'id="settingsBtn"',
            'id="viewMain"',
            'id="viewSettings"',
            'id="noticeStrip"',
            'id="updateNoticeBar"',
            'id="pausedNoticeBar"',
            "function enterSettingsView",
            "function exitSettingsView",
            "function dismissPausedNotice",
        ):
            self.assertIn(token, index_html)

        # 外框为统一利落直角（border-radius: 0），内部卡片仍保留柔和圆角
        shell_css = common_css.split(".app-shell {", 1)[1].split("}", 1)[0]
        self.assertIn("border-radius: 0;", shell_css)
        self.assertNotIn("calc(10px / var(--ui-zoom))", common_css)
        self.assertIn("border-radius: 6px;", index_html)

        # 完整 JS 语法校验
        scripts = re.findall(r"<script>([\s\S]*?)</script>", index_html)
        self.assertEqual(len(scripts), 1)
        node_bin = shutil.which("node")
        if node_bin:
            proc = subprocess.run(
                [node_bin, "--check", "-"],
                input=scripts[0],
                text=True,
                encoding="utf-8",
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(proc.returncode, 0, f"ui/index.html JS 语法错误:\n{proc.stderr}")

    def test_fluent_polish_window_size_and_slimmed_settings_pages(self):
        """验证 800×520 默认尺寸、Win10/11 原生 Fluent 控件规范与 6 个精简设置页不变量。"""
        # 1. 默认窗口尺寸升级至 800×520，旧版 760×480 自动平滑升级，自定义尺寸保持不变
        self.assertEqual(mba.MAIN_DEFAULT_SIZE, (800, 520))
        cfg = AppConfig()
        self.assertEqual((cfg.width, cfg.height), (800, 520))
        app = self._make_stub_app()
        app.cfg.width, app.cfg.height = 760, 480
        self.assertEqual(app._resolve_main_logical_size(), (800, 520))
        app.cfg.width, app.cfg.height = 960, 640
        self.assertEqual(app._resolve_main_logical_size(), (960, 640))

        # 2. Win10/11 官方标准 Fluent 视觉令牌与控件规格
        common_css = (ROOT / "src" / "battdock" / "ui" / "common.css").read_text(encoding="utf-8")
        for token in (
            '"Segoe UI Variable Text", "Segoe UI", "Microsoft YaHei UI", sans-serif',
            "--bg-app: #F0F2F5;",
            "--bg-sidebar: #E8ECF1;",
            "--bg-card: #FFFFFF;",
            "--bg-card-hover: #F7F8FA;",
            "--border-window: #C9CFD9;",
            "--text-primary: #1B1B1B;",
            "--text-secondary: #5C616B;",
            "--brand: #005FB8;",
            "--bg-app: #202020;",
            "--bg-card: #2B2B2B;",
            "--bg-card-hover: #323232;",
            "--border-window: #3D3D3D;",
            "--text-primary: #FFFFFF;",
            "--text-secondary: #C5C5C5;",
            "--brand: #60CDFF;",
            "--brand-on: #000000;",
            "width: 46px;",
            "height: 32px;",
            "background: #C42B1C;",
            "width: 40px;",
            "height: 20px;",
            "width: 5px;",
            ".ui-tooltip",
        ):
            self.assertIn(token, common_css, f"common.css 缺少 Fluent 令牌: {token}")

        # 3. 逐页精简核验（去冗长 page-desc 副标题，外观页隐藏配色方案精简至 4 项）
        index_html = (ROOT / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('class="page-desc"', index_html)

        def _sec(sec_id: str) -> str:
            return index_html.split(f'id="{sec_id}"', 1)[1].split("</section>", 1)[0]

        gen = _sec("page-general")
        self.assertEqual(gen.count('class="setting-card'), 4)
        self.assertIn('id="cs-language"', gen)
        for hidden_id in ("sw-startMin", "sw-autoMon"):
            self.assertNotIn(hidden_id, gen)

        alerts = _sec("page-alerts")
        for keep_id in ("sw-alertMaster", "tier-sw-0", "tier-sw-1", "tier-sw-2", "sw-popup", "sw-winNotify", "sw-sound"):
            self.assertIn(keep_id, alerts)
        for hidden_id in ("sw-customAlert", "customBar", "customTags"):
            self.assertNotIn(hidden_id, alerts)

        appearance = _sec("page-appearance")
        self.assertEqual(appearance.count('class="setting-card'), 4)
        for keep_id in ("seg-theme", "seg-trayStyle", "sw-taskbarStrip", "cs-scale"):
            self.assertIn(keep_id, appearance)
        for hidden_id in ("sw-trayHover", "sw-anim", "seg-density", "sw-showBar", "sw-showIcon", "cs-colors"):
            self.assertNotIn(hidden_id, appearance)

        floating = _sec("page-floating")
        self.assertEqual(floating.count('class="setting-card'), 6)
        for keep_tok in ("sw-fltEnable", "rng-fltOpacity", "seg-fltSize", "cs-fltDev", "sw-fltLock", "resetFloatingPosition()", "sw-fltAutoHide"):
            self.assertIn(keep_tok, floating)
        for hidden_id in ("sw-fltTop", "cs-fltPos", "inp-fltLabel"):
            self.assertNotIn(hidden_id, floating)

        about = _sec("page-about")
        self.assertEqual(about.count("about-bar-btn"), 5)
        for label in ("检查更新", "支持设备清单", "项目主页", "本地目录", "开源许可", "复制诊断", "导出诊断"):
            self.assertIn(label, about)
        self.assertNotIn("sw-autoUpdate", about)

        # 设备管理卡片移除重复的「启用电量监控」且单设备默认折叠
        self.assertNotIn("启用电量监控", index_html)
        self.assertNotIn("allDevices.length === 1", index_html)

    def test_final_ui_polish_connected_pill_empty_state_floating_and_alert(self):
        """验证 WinUI 3 弹性指示条、极简空状态、悬浮窗圆角头像/ClearType 绘制与低电量直角弹窗精修。"""
        import tempfile
        from PIL import Image
        from battdock import device_icons as di
        from battdock import floating_widget as fw
        index_html = (ROOT / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        # 1. WinUI 3 Connected Pill 弹性蓝色指示条
        for tok in (
            'id="navIndicator"',
            "function _moveNavIndicator",
            "cubic-bezier(0.2, 0.9, 0.2, 1)",
            "110ms",
            "130ms",
            "_reducedMotionOn",
        ):
            self.assertIn(tok, index_html)
        self.assertNotIn(".nav-item::before", index_html)

        # 2. 极简无虚线框空状态
        empty_css = index_html.split(".empty-state {", 1)[1].split("}", 1)[0]
        self.assertNotIn("dashed", empty_css)
        self.assertIn("background: transparent;", empty_css)
        for tok in ("暂未检测到无线外设", "重新扫描", "手动识别", "openManualRecognizeFromMain"):
            self.assertIn(tok, index_html)

        # 3. 悬浮窗官方浅/深配色、垂直居中与 TextRenderer ClearType 绘制
        pal_light = fw._floating_palette(False)
        pal_dark = fw._floating_palette(True)
        self.assertEqual(pal_light["bg"], (255, 255, 255))
        self.assertEqual(pal_light["border"], (214, 216, 222))
        self.assertEqual(pal_light["text"], (27, 27, 27))
        self.assertEqual(pal_dark["bg"], (43, 43, 43))
        self.assertEqual(pal_dark["border"], (61, 61, 61))
        self.assertEqual(pal_dark["text"], (255, 255, 255))
        fw_src = (ROOT / "src" / "battdock" / "floating_widget.py").read_text(encoding="utf-8")
        self.assertIn("WinForms.TextRenderer.DrawText", fw_src)
        self.assertIn("iy0 + (item_h - icon_px) // 2", fw_src)
        self.assertIn("corner_radius=avatar_radius", fw_src)

        # 4. 自定义上传头像平滑圆角裁切（四角透明、中心保持原色不反色）
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            src = tdir / "avatar.png"
            Image.new("RGBA", (64, 64), (220, 40, 60, 255)).save(src)
            saved = di.save_custom_icon_image(str(src), icons_dir=tdir)
            rounded = di.render_custom_or_device_icon_pil(
                "mouse", custom_icon=saved, size=24, is_dark=True, icons_dir=tdir, corner_radius=5.0
            )
            self.assertEqual(rounded.getpixel((0, 0))[3], 0)
            self.assertEqual(rounded.getpixel((23, 23))[3], 0)
            cr, cg, cb, ca = rounded.getpixel((12, 12))
            self.assertEqual(ca, 255)
            self.assertGreater(cr, 200)
            self.assertLess(cg, 60)

        # 5. 低电量提醒弹窗：无按钮点击任意位置即关、54px 高、190-260px 紧贴宽且右侧 16px、8px 微圆角、左侧胶囊竖条、自定义圆角头像与防抢焦点
        app_src = (ROOT / "src" / "battdock" / "mouse_battery_app.py").read_text(encoding="utf-8")
        alert_fn = app_src.split("def _show_mini_alert(", 1)[1].split("def _dispatch_alert(", 1)[0]
        self.assertNotIn("知道了", alert_fn)
        self.assertIn("form.Click += lambda _s, _e: self._close_alert_window()", alert_fn)
        self.assertIn("apply_non_activating_tool_style(hwnd, layered=True)", alert_fn)
        self.assertIn("apply_window_rounded_corners(hwnd, radius_dip=8, scale=scale)", alert_fn)
        self.assertIn("_apply_win11_border_color_rgb(hwnd, border_rgb)", alert_fn)
        self.assertIn("paint_winforms_rounded_border(g, form.Width, form.Height, 8.0 * scale, border_col)", alert_fn)
        self.assertIn("TextRenderingHint.ClearTypeGridFit", alert_fn)
        self.assertIn("WinForms.TextRenderer.DrawText", alert_fn)
        self.assertIn("corner_radius=5.0 * scale", alert_fn)
        self.assertIn("spath.AddArc(sx, sy, sw, sw, 180.0, 180.0)", alert_fn)
        self.assertNotIn("剩余", alert_fn)

    def test_minimal_alert_layout_sound_options_and_earbuds_copy_polish(self):
        """验证 4 处细节精修：极简弹窗几何、提示音 2 档与兼容映射、蓝牙耳机文案与纯正文数字字体。"""
        import json
        import tempfile
        import winsound
        from battdock import app_config
        from battdock import device_icons as di
        from battdock import floating_widget as fw
        from battdock.providers.base import DeviceBattery, KIND_EARBUDS, KIND_MOUSE

        # 1. 极简低电量弹窗尺寸与边距计算（1.0x 与 1.5x DPI）
        lay_short = mba.MouseBatteryApp._compute_mini_alert_layout(48, 70, (0, 0, 1920, 1040), 1.0)
        self.assertEqual(lay_short["ah"], 54)
        self.assertEqual(lay_short["aw"], 190)  # 下限 190px
        self.assertEqual(lay_short["pad_right"], 16)
        self.assertEqual((lay_short["stripe_w"], lay_short["stripe_top"]), (3, 10))
        self.assertEqual(lay_short["stripe_h"], 34)  # 54 - 10*2

        lay_mid = mba.MouseBatteryApp._compute_mini_alert_layout(165, 80, (0, 0, 1920, 1040), 1.0)
        self.assertGreater(lay_mid["aw"], 190)
        self.assertLessEqual(lay_mid["aw"], 260)
        self.assertEqual(lay_mid["aw"] - (lay_mid["text_x"] + lay_mid["text_w"]), 16)
        self.assertEqual(lay_mid["text_w"], 165)  # 紧贴内容 + 严格 16px 右边距

        lay_long = mba.MouseBatteryApp._compute_mini_alert_layout(340, 80, (0, 0, 1920, 1040), 1.0)
        self.assertEqual(lay_long["aw"], 260)  # 上限 260px，超长触发 EndEllipsis

        lay_hidpi = mba.MouseBatteryApp._compute_mini_alert_layout(200, 110, (0, 0, 2880, 1560), 1.5)
        self.assertEqual(lay_hidpi["ah"], 81)  # 54 * 1.5
        self.assertGreaterEqual(lay_hidpi["aw"], 285)
        self.assertLessEqual(lay_hidpi["aw"], 390)

        # 2. test_low_battery 优先预览已设置自定义图标的设备
        app = self._make_stub_app()
        d1 = DeviceBattery(device_id="mouse:1", name="Mouse One", brand="VGN", kind=KIND_MOUSE, connected=True, online=True, percent=80)
        d2 = DeviceBattery(device_id="tws:2", name="EarFun Free", brand="EarFun", kind=KIND_EARBUDS, connected=True, online=True, percent=95)
        app.devices = [d1, d2]
        app_config.set_device_pref(app.cfg, "tws:2", {"custom_icon": "builtin:speaker"})
        with patch.object(app, "_dispatch_alert") as mock_disp:
            app.test_low_battery()
        mock_disp.assert_called_once()
        self.assertEqual(mock_disp.call_args.kwargs.get("device_id"), "tws:2")
        self.assertEqual(mock_disp.call_args.args[2], KIND_EARBUDS)

        # 3. 提示音精简为 2 档并兼容旧值 "default"
        self.assertEqual(app_config.normalize_sound_name("default"), "asterisk")
        self.assertEqual(app_config.normalize_sound_name("asterisk"), "asterisk")
        self.assertEqual(app_config.normalize_sound_name("exclamation"), "exclamation")
        self.assertEqual(app_config.normalize_sound_name("unknown"), "asterisk")

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg_path.write_text(json.dumps({"sound_name": "default"}), encoding="utf-8")
            with patch.object(app_config, "CONFIG_PATH", cfg_path), patch.object(app_config, "LEGACY_CONFIG_PATH", cfg_path):
                loaded = app_config.load_config()
                self.assertEqual(loaded.sound_name, "asterisk")

        with patch.object(winsound, "MessageBeep") as mock_beep:
            fw.play_alert_sound("default")
            fw.play_alert_sound("asterisk")
            fw.play_alert_sound("exclamation")
        self.assertEqual(
            [c.args[0] for c in mock_beep.call_args_list],
            [winsound.MB_ICONASTERISK, winsound.MB_ICONASTERISK, winsound.MB_ICONHAND],
        )

        # 4. 图标标签改为「蓝牙耳机」且保留内部 earbuds key；前端提示音下拉仅含 2 档
        self.assertEqual(di.BUILTIN_ICON_LABELS[KIND_EARBUDS], "蓝牙耳机")
        html = (ROOT / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("分体耳塞", html)
        self.assertNotIn("默认提示音", html)
        self.assertIn("柔和提示音", html)
        self.assertIn("警示提示音", html)
        self.assertNotIn("var(--font-mono)", html)

    def test_tray_context_menu_three_groups_and_unified_update_ui(self):
        """验证托盘/任务栏右键 3 组菜单排版、统一更新图标风格、浏览器下载与发版文案规范。"""
        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)

        # 1) 正式版右键菜单：精准 3 组 + 2 条分割线，绝不含测试项
        with patch.object(mba, "IS_FROZEN", True), patch.object(mba, "APP_VERSION", "3.1.1"):
            entries = app._build_tray_menu_entries()
        groups: list[list] = [[]]
        for e in entries:
            if e.separator:
                groups.append([])
            else:
                groups[-1].append(e)
        self.assertEqual(len(groups), 3)
        self.assertEqual([e.resolved_label() for e in groups[0]], ["打开 BattDock", "显示桌面悬浮窗", "任务栏常显电量条"])
        self.assertTrue(groups[0][0].default)
        self.assertIsNotNone(groups[0][1].checked)
        self.assertIsNotNone(groups[0][2].checked)
        self.assertEqual([e.resolved_label() for e in groups[1]], ["立即刷新电量", "设置", "检查更新", "导出诊断报告"])
        self.assertEqual([e.resolved_label() for e in groups[2]], ["退出 BattDock"])

        # 2) 测试版/源码模式在第二组保留测试低电量弹窗
        with patch.object(mba, "IS_FROZEN", True), patch.object(mba, "APP_VERSION", "3.1.1-test.1"):
            test_entries = app._build_tray_menu_entries()
        self.assertIn("测试低电量弹窗", [e.resolved_label() for e in test_entries if not e.separator])

        # 3) 托盘快捷切换任务栏常显电量条同步持久化
        with patch.object(mba, "save_config"):
            self.assertFalse(app._is_taskbar_strip_enabled())
            self.assertTrue(app.toggle_taskbar_strip())
            self.assertTrue(app._is_taskbar_strip_enabled())
            self.assertFalse(app.toggle_taskbar_strip())

        # 4) 前端统一更新图标、浏览器下载、瞬时取消与剔除废话文案
        html = (ROOT / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("个人配置完整保留", html)
        self.assertNotIn("配置完整保留", html)
        self.assertIn('id="btnBrowserDownload"', html)
        self.assertIn("浏览器下载", html)
        self.assertIn("upd.cancelling", html)
        self.assertIn('stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/>', html)

        # 5) 发版规范文档明确写入禁废话要求
        agents_md = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        checklist_md = (ROOT / "docs" / "RELEASE_CHECKLIST.md").read_text(encoding="utf-8")
        self.assertIn("完整保留个人配置", agents_md)
        self.assertIn("完整保留个人配置", checklist_md)

    def test_settings_titlebar_back_button_and_tooltip_align_with_sidebar_left_edge(self):
        """验证设置页顶栏返回按钮热区与左侧导航菜单项（8px）严格垂直对齐，且主窗口 Logo 左边距保持 14px 不变。"""
        common_css = (ROOT / "src" / "battdock" / "ui" / "common.css").read_text(encoding="utf-8")
        html = (ROOT / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")

        # 主窗口顶栏保持 14px 左内边距不变
        self.assertIn("padding: 0 0 0 14px;", common_css)
        # 设置页左侧导航栏 padding-left 为 8px，设置页顶栏同步设为 8px 使「←」按钮热区与导航项左缘严格对齐
        self.assertIn("padding: 10px 8px;", html)
        self.assertIn(".app-shell.in-settings .titlebar { padding-left: 8px; }", html)
        self.assertIn(".titlebar-settings-left { display: none; align-items: center; gap: 6px; min-width: 0; }", html)
        # 悬停提示「返回主窗口」水平安全边界同步为 8px，与返回按钮及导航项三线对齐
        self.assertIn("Math.max(8, Math.min((rect.left + rect.right) / 2 - tw / 2, vw - tw - 8))", html)


if __name__ == "__main__":
    unittest.main()
