"""BattDock v3.2.1 专项回归测试：Windows 关机无阻塞放行、单实例安全接管、自启保护与顶栏初始焦点修复。

所有单实例 IPC 与进程等待/结束测试均严格隔离（完全 Mock 或使用进程专属临时测试管道名），
绝不触碰或干扰桌面真实运行的 BattDock。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from battdock import app_config, brand
from battdock import floating_widget as fw
from battdock import mouse_battery_app as mba
from battdock import tray_icon as ti
from battdock.app_config import AppConfig
from battdock.providers.manager import DeviceManager
from PIL import Image


class TestV321WindowsShutdownUnblocking(unittest.TestCase):
    """验证原生 Win32 关机消息、WinForms FormClosing、pywebview closing 与快速无阻塞退出链路。"""

    def setUp(self) -> None:
        fw.mark_os_shutting_down(False)
        fw.register_shutdown_callback(None)

    def tearDown(self) -> None:
        fw.mark_os_shutting_down(False)
        fw.register_shutdown_callback(None)

    def test_win32_shutdown_message_handler_allows_query_and_triggers_end(self):
        triggered = threading.Event()
        self.assertEqual(fw.handle_shutdown_win32_message(fw.WM_QUERYENDSESSION, 0), 1)
        self.assertFalse(fw.is_os_shutting_down())

        # wParam == 0 表示系统取消关机，不应触发退出
        self.assertEqual(
            fw.handle_shutdown_win32_message(fw.WM_ENDSESSION, 0, on_end_session=triggered.set),
            0,
        )
        self.assertFalse(triggered.wait(timeout=0.05))
        self.assertFalse(fw.is_os_shutting_down())

        # wParam != 0 表示确认关机/重启/注销，必须标记全局关机并异步触发退出
        self.assertEqual(
            fw.handle_shutdown_win32_message(fw.WM_ENDSESSION, 1, on_end_session=triggered.set),
            0,
        )
        self.assertTrue(fw.is_os_shutting_down())
        self.assertTrue(triggered.wait(timeout=1.0))

    def test_tray_icon_controller_handles_query_and_end_session(self):
        triggered = threading.Event()
        tray = ti.TrayIconController(
            name="BattDockTest",
            initial_icon=Image.new("RGBA", (16, 16), (0, 0, 0, 0)),
            title="BattDockTest",
            menu_entries=[],
            on_session_ending=triggered.set,
            _notify_api=lambda _code, _nid: True,
            _icon_factory=lambda _img: 101,
            _icon_destroyer=lambda _h: None,
        )
        self.assertEqual(tray._handle_session_message(ti.WM_QUERYENDSESSION, 0), 1)
        self.assertFalse(triggered.wait(timeout=0.05))

        with patch.object(ti._user32, "PostQuitMessage", return_value=None) as mock_post_quit:
            self.assertEqual(tray._handle_session_message(ti.WM_ENDSESSION, 0), 0)
            mock_post_quit.assert_not_called()

            self.assertEqual(tray._handle_session_message(ti.WM_ENDSESSION, 1), 0)
            self.assertTrue(triggered.wait(timeout=1.0))
            mock_post_quit.assert_called_once_with(0)

    def test_winforms_shutdown_guard_intercepts_query_end_session_and_form_closing(self):
        if sys.platform != "win32":
            self.skipTest("仅在 Windows 平台验证 WinForms 原生钩子")
        import clr
        clr.AddReference("System.Windows.Forms")
        import System.Windows.Forms as WinForms

        triggered = threading.Event()
        form = WinForms.Form()
        try:
            hwnd = int(form.Handle.ToInt64())
            self.assertTrue(fw.attach_winforms_shutdown_guard(form, on_end_session=triggered.set))
            u32 = ctypes.WinDLL("user32", use_last_error=True)
            res = int(u32.SendMessageW(wintypes.HWND(hwnd), fw.WM_QUERYENDSESSION, 0, 0))
            self.assertEqual(res, 1)

            # 模拟 FormClosing 携带 CloseReason.WindowsShutDown 时强制 Cancel=False
            self.assertTrue(fw.is_windows_shutdown_close_reason(WinForms.CloseReason.WindowsShutDown))
            self.assertFalse(fw.is_windows_shutdown_close_reason(WinForms.CloseReason.UserClosing))
        finally:
            try:
                fw.remove_shutdown_wndproc_hook(int(form.Handle.ToInt64()))
            except Exception:
                pass
            form.Dispose()

    def test_main_and_settings_closing_never_intercept_during_shutdown(self):
        cfg = AppConfig(close_to_tray=True)
        with patch.object(mba, "load_config", return_value=cfg):
            app = mba.MouseBatteryApp(start_hidden=True)

        # 正常关闭走 close_to_tray 隐藏
        with patch.object(app, "_hide_main_window") as mock_hide:
            self.assertFalse(app._on_main_window_closing())
            mock_hide.assert_called_once()

        # 全局关机态下无条件放行，绝不触发 close_to_tray 隐藏拦截
        fw.mark_os_shutting_down(True)
        with patch.object(app, "_hide_main_window") as mock_hide:
            self.assertTrue(app._on_main_window_closing())
            self.assertTrue(app._on_settings_window_closing())
            mock_hide.assert_not_called()

    def test_fast_shutdown_quit_skips_blocking_hid_lock_and_exits_sub_second(self):
        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)

        fake_tray = MagicMock()
        app._tray = fake_tray
        app.tray_hover_popup = MagicMock()
        app.taskbar_strip = MagicMock()
        app.floating_widget = MagicMock()
        app.history_store = MagicMock()
        fake_upd_timer = MagicMock()
        app._auto_update_timer = fake_upd_timer

        # 模拟另一线程正长时间持有 DeviceManager._poll_lock（慢 HID/蓝牙查询）
        lock_acquired = threading.Event()
        release_lock = threading.Event()

        def _hold_poll_lock():
            with app.manager._poll_lock:
                lock_acquired.set()
                release_lock.wait(timeout=3.0)

        holder = threading.Thread(target=_hold_poll_lock, daemon=True)
        holder.start()
        self.assertTrue(lock_acquired.wait(timeout=1.0))

        try:
            t0 = time.monotonic()
            app.quit_app(fast_shutdown=True)
            elapsed = time.monotonic() - t0
            self.assertLess(elapsed, 0.5, f"关机退出耗时过长: {elapsed:.3f}s")
            fake_tray.stop.assert_called_once_with(join_timeout=0.0)
            app.tray_hover_popup.close.assert_called_once()
            app.taskbar_strip.close.assert_called_once()
            app.floating_widget.close.assert_called_once()
            fake_upd_timer.cancel.assert_called_once()
        finally:
            release_lock.set()
            holder.join(timeout=1.0)


class TestV321SingleInstanceTakeoverAndAutostart(unittest.TestCase):
    """验证单实例跨版本自动接管规则、IPC 握手、PID 等待、老版本兜底与测试版自启隔离。"""

    def test_same_version_same_path_never_restarts_only_wakes_window(self):
        sent_cmds: list[str] = []
        wait_calls: list[tuple[int, int]] = []
        legacy_calls: list[int] = []
        activate_calls: list[int] = []

        def fake_ipc(cmd: str):
            sent_cmds.append(cmd)
            if cmd == "INFO":
                return (
                    {
                        "ok": True,
                        "ack": "INFO",
                        "version": "3.2.0",
                        "exe_path": r"C:\Program Files\BattDock\BattDock.exe",
                        "pid": 43210,
                        "is_test": False,
                    },
                    "ok",
                )
            if cmd == "SHOW":
                return ({"ok": True, "ack": "SHOW", "pid": 43210}, "ok")
            return (None, "unexpected")

        res = mba._handle_existing_instance_on_startup(
            start_hidden=False,
            force_replace=False,
            current_version="3.2.0",
            current_exe_path=r"c:\program files\battdock\..\battdock\battdock.exe",
            current_pid=99999,
            send_ipc_fn=fake_ipc,
            wait_pid_fn=lambda pid, ms: (wait_calls.append((pid, ms)), True)[1],
            terminate_legacy_fn=lambda ms: (legacy_calls.append(ms), True)[1],
            activate_fn=lambda: activate_calls.append(1),
            acquire_mutex_fn=lambda: [1],
        )
        self.assertIsNone(res)
        self.assertEqual(sent_cmds, ["INFO", "SHOW"])
        self.assertEqual(wait_calls, [])
        self.assertEqual(legacy_calls, [])
        self.assertEqual(activate_calls, [])

    def test_test_build_takes_over_release_waits_pid_and_reacquires_mutex(self):
        sent_cmds: list[str] = []
        wait_calls: list[tuple[int, int]] = []
        acquire_attempts = [0]

        def fake_ipc(cmd: str):
            sent_cmds.append(cmd)
            if cmd == "INFO":
                return (
                    {
                        "ok": True,
                        "ack": "INFO",
                        "version": "3.2.0",
                        "exe_path": r"C:\Program Files\BattDock\BattDock.exe",
                        "pid": 12345,
                        "is_test": False,
                    },
                    "ok",
                )
            if cmd == "QUIT":
                return ({"ok": True, "ack": "QUIT", "pid": 12345}, "ok")
            return (None, "unexpected")

        def fake_acquire():
            acquire_attempts[0] += 1
            return [777] if acquire_attempts[0] >= 2 else None

        res = mba._handle_existing_instance_on_startup(
            start_hidden=False,
            force_replace=False,
            current_version="3.2.1-test.1",
            current_exe_path=r"E:\Temp\BattDock-v3.2.1-test.1\BattDock.exe",
            current_pid=88888,
            send_ipc_fn=fake_ipc,
            wait_pid_fn=lambda pid, ms: (wait_calls.append((pid, ms)), True)[1],
            terminate_legacy_fn=lambda _ms: False,
            activate_fn=lambda: None,
            acquire_mutex_fn=fake_acquire,
        )
        self.assertEqual(res, [777])
        self.assertEqual(sent_cmds, ["INFO", "QUIT"])
        self.assertEqual(wait_calls, [(12345, 3000)])

    def test_release_takes_over_running_test_build_and_replace_flag_forces_takeover(self):
        # 1) 正式版接管运行中的测试版
        takeover, reason = mba.should_takeover_running_instance(
            current_version="3.2.1",
            current_exe_path=r"C:\Program Files\BattDock\BattDock.exe",
            current_is_test=False,
            peer_info={
                "version": "3.2.1-test.1",
                "exe_path": r"D:\Test\BattDock.exe",
                "pid": 22222,
                "is_test": True,
            },
            force_replace=False,
        )
        self.assertTrue(takeover)
        self.assertEqual(reason, "release_takeover")

        # 2) 同版本同路径的测试版重复启动：绝不重启，仅唤醒
        takeover_same_test, reason_same_test = mba.should_takeover_running_instance(
            current_version="3.2.1-test.1",
            current_exe_path=r"D:\Test\BattDock.exe",
            current_is_test=True,
            peer_info={
                "version": "3.2.1-test.1",
                "exe_path": r"d:\test\battdock.exe",
                "pid": 22222,
                "is_test": True,
            },
            force_replace=False,
        )
        self.assertFalse(takeover_same_test)
        self.assertEqual(reason_same_test, "same_instance")

        # 3) 显式 --replace 即便同版本同路径也触发接管
        takeover_force, reason_force = mba.should_takeover_running_instance(
            current_version="3.2.0",
            current_exe_path=r"C:\Program Files\BattDock\BattDock.exe",
            current_is_test=False,
            peer_info={
                "version": "3.2.0",
                "exe_path": r"C:\Program Files\BattDock\BattDock.exe",
                "pid": 22222,
                "is_test": False,
            },
            force_replace=True,
        )
        self.assertTrue(takeover_force)
        self.assertEqual(reason_force, "force_replace")

    def test_legacy_v320_fallback_terminates_only_when_ipc_not_supported(self):
        legacy_calls: list[int] = []
        res = mba._handle_existing_instance_on_startup(
            start_hidden=False,
            force_replace=False,
            current_version="3.2.1-test.1",
            current_exe_path=r"E:\Test\BattDock.exe",
            current_pid=88888,
            send_ipc_fn=lambda _cmd: (None, "not_supported"),
            wait_pid_fn=lambda _pid, _ms: True,
            terminate_legacy_fn=lambda ms: (legacy_calls.append(ms), True)[1],
            activate_fn=lambda: None,
            acquire_mutex_fn=lambda: [999],
        )
        self.assertEqual(res, [999])
        self.assertEqual(legacy_calls, [3000])

    def test_isolated_named_pipe_ipc_handshake_info_show_quit(self):
        if sys.platform != "win32":
            self.skipTest("仅在 Windows 平台验证 Named Pipe IPC")
        pipe_name = f"\\\\.\\pipe\\BattDock_UnitTest_IPC_{os.getpid()}_{time.monotonic_ns()}"
        show_ev = threading.Event()
        quit_ev = threading.Event()
        srv = mba._SingleInstanceIpcServer(
            pipe_name=pipe_name,
            get_info=lambda: {
                "version": "3.2.1-test.1",
                "exe_path": r"E:\Isolated\BattDock.exe",
                "pid": 54321,
                "is_test": True,
            },
            on_show=show_ev.set,
            on_quit=quit_ev.set,
        )
        srv.start()
        try:
            # 给管道线程短暂就绪时间
            info, st = None, ""
            for _ in range(20):
                info, st = mba._send_ipc_command("INFO", timeout_ms=400, pipe_name=pipe_name)
                if st == "ok":
                    break
                time.sleep(0.03)
            self.assertEqual(st, "ok")
            self.assertIsNotNone(info)
            self.assertEqual(info["ack"], "INFO")
            self.assertEqual(info["version"], "3.2.1-test.1")
            self.assertEqual(info["pid"], 54321)
            self.assertTrue(info["is_test"])

            resp_show, st_show = mba._send_ipc_command("SHOW", timeout_ms=400, pipe_name=pipe_name)
            self.assertEqual(st_show, "ok")
            self.assertEqual(resp_show["ack"], "SHOW")
            self.assertTrue(show_ev.wait(timeout=1.0))

            resp_quit, st_quit = mba._send_ipc_command("QUIT", timeout_ms=400, pipe_name=pipe_name)
            self.assertEqual(st_quit, "ok")
            self.assertEqual(resp_quit["ack"], "QUIT")
            self.assertTrue(quit_ev.wait(timeout=1.0))
        finally:
            srv.stop()

    def test_prerelease_never_modifies_windows_autostart_registry(self):
        real_open_key = app_config.winreg.OpenKey

        def _guarded_open_key(key, sub_key, *args, **kwargs):
            if str(sub_key).lower() == str(brand.RUN_REG_PATH).lower():
                raise AssertionError("测试版绝不应打开开机自启注册表 Run 键")
            return real_open_key(key, sub_key, *args, **kwargs)

        with patch.object(brand, "APP_VERSION", "3.2.1-test.1"), \
             patch.object(app_config, "APP_VERSION", "3.2.1-test.1"), \
             patch.object(mba, "APP_VERSION", "3.2.1-test.1"), \
             patch.object(app_config.winreg, "OpenKey", side_effect=_guarded_open_key) as mock_open, \
             patch.object(app_config.winreg, "SetValueEx", side_effect=AssertionError("测试版绝不应写入注册表")) as mock_set, \
             patch.object(app_config.winreg, "DeleteValue", side_effect=AssertionError("测试版绝不应删除注册表")) as mock_del:
            self.assertFalse(app_config.set_autostart(True, True))
            self.assertFalse(app_config.set_autostart(False, True))
            self.assertFalse(app_config.migrate_legacy_autostart(True))
            mock_open.assert_not_called()
            mock_set.assert_not_called()
            mock_del.assert_not_called()

            with patch.object(mba, "load_config", return_value=AppConfig()), \
                 patch.object(mba, "save_config"), \
                 patch.object(mba, "is_autostart_enabled", return_value=True), \
                 patch.object(mba, "set_autostart", side_effect=AssertionError("测试版更新设置绝不应调用 set_autostart")):
                app = mba.MouseBatteryApp(start_hidden=True)
                app.update_settings({"autostart": True, "start_minimized_to_tray": False})

            with patch.object(mba, "load_config", return_value=AppConfig()), \
                 patch.object(mba, "IS_FROZEN", True), \
                 patch.object(mba, "cleanup_stale_update_artifacts", return_value={}), \
                 patch.object(mba, "cleanup_legacy_shortcuts"), \
                 patch.object(mba, "migrate_legacy_autostart", side_effect=AssertionError("测试版启动扫尾绝不应迁移自启")):
                app = mba.MouseBatteryApp(start_hidden=True)
                app.run_startup_update_cleanup(min_age_sec=0.0)
            mock_set.assert_not_called()
            mock_del.assert_not_called()


class TestV321TopbarInitialFocusGuard(unittest.TestCase):
    """验证首次打开主窗口与鼠标点击顶栏按钮时不出现蓝色焦点框，仅 Tab 键盘导航时显示。"""

    def test_focus_ring_gated_behind_keyboard_navigation_and_topbar_focus_cleared(self):
        css = (SRC / "battdock" / "ui" / "common.css").read_text(encoding="utf-8")
        html = (SRC / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")

        self.assertIn("#appShell:focus,", css)
        self.assertIn(".win-btn:focus-visible,", css)
        self.assertIn(":root.ui-kbd-nav .win-btn:focus-visible,", css)
        self.assertIn('id="appShell" class="app-shell density-standard" tabindex="-1"', html)
        self.assertIn('if (e.key === "Tab")', html)
        self.assertIn('document.documentElement.classList.add("ui-kbd-nav")', html)
        self.assertIn('document.documentElement.classList.remove("ui-kbd-nav")', html)
        self.assertIn("function clearInitialTopbarFocus()", html)
        self.assertIn('closest(".titlebar .win-btn")', html)


if __name__ == "__main__":
    unittest.main()
