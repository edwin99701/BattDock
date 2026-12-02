"""单窗口双视图极简 UI、直角外框与生命周期回归测试。"""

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

from app_config import AppConfig
import mouse_battery_app as mba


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
        index_html = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
        common_css = (ROOT / "ui" / "common.css").read_text(encoding="utf-8")

        # 废弃的独立设置页已移除
        self.assertFalse((ROOT / "ui" / "settings.html").exists())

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

        # 2. Win10/11 原生 Fluent 视觉令牌与控件规格（46×32 零圆角控制区、#C42B1C 红底、40×20 胶囊开关、5px 细滚动条）
        common_css = (ROOT / "ui" / "common.css").read_text(encoding="utf-8")
        for token in (
            "--bg-app: #F3F3F3;",
            "--bg-app: #202020;",
            "--bg-card: #2B2B2B;",
            "--brand: #0067C0;",
            "--brand: #4CC2FF;",
            "width: 46px;",
            "height: 32px;",
            "background: #C42B1C;",
            "width: 40px;",
            "height: 20px;",
            "width: 5px;",
            ".ui-tooltip",
        ):
            self.assertIn(token, common_css, f"common.css 缺少 Fluent 令牌: {token}")

        # 3. 逐页精简核验（去冗长 page-desc 副标题，各核心页精简项数精确匹配）
        index_html = (ROOT / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn('class="page-desc"', index_html)

        def _sec(sec_id: str) -> str:
            return index_html.split(f'id="{sec_id}"', 1)[1].split("</section>", 1)[0]

        gen = _sec("page-general")
        self.assertEqual(gen.count('class="setting-card'), 3)
        for hidden_id in ("sw-startMin", "sw-autoMon"):
            self.assertNotIn(hidden_id, gen)

        alerts = _sec("page-alerts")
        for keep_id in ("sw-alertMaster", "tier-sw-0", "tier-sw-1", "tier-sw-2", "sw-popup", "sw-winNotify", "sw-sound"):
            self.assertIn(keep_id, alerts)
        for hidden_id in ("sw-customAlert", "customBar", "customTags"):
            self.assertNotIn(hidden_id, alerts)

        appearance = _sec("page-appearance")
        self.assertEqual(appearance.count('class="setting-card'), 5)
        for keep_id in ("seg-theme", "seg-trayStyle", "sw-trayHover", "cs-colors", "cs-scale"):
            self.assertIn(keep_id, appearance)
        for hidden_id in ("sw-anim", "seg-density", "sw-showBar", "sw-showIcon"):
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


if __name__ == "__main__":
    unittest.main()
