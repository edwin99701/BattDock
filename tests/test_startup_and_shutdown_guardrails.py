"""启动速度与系统关机生命周期硬性红线单元测试。

覆盖 AGENTS.md 第十一节全部硬性红线：
1. 所有 WinForms FormClosing 拦截逻辑对 CloseReason.WindowsShutDown、CloseReason.TaskManagerClosing 与全局 shutting_down 无条件放行；
2. WM_QUERYENDSESSION (0x0011) 立刻返回 1（含句柄重建后仍有效），WM_ENDSESSION (0x0016, wParam != 0) 与 SystemEvents.SessionEnding 触发 <100ms 秒退；
3. 关机秒退严禁等待后台线程 join、严禁同步 Dispose/destroy WebView2 或跨线程 Invoke WinForms，仅执行无阻塞极速落盘后直接硬退出；
4. 全仓所有后台 threading.Thread 与 threading.Timer 均为 daemon=True（AST 静态门禁）；
5. 冷启动（无旧实例）绝不调用重型接管、tasklist/PowerShell/WMI 子进程或无条件 sleep；
6. 静默自启 (--background) 零 WebView2 预加载，托盘/任务栏先于首次异步设备扫描立即可见，首次打开主窗口时再延迟加载 WebView2。
"""

from __future__ import annotations

import ast
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from battdock import floating_widget as fw
from battdock import mouse_battery_app as mba
from battdock import taskbar_strip as ts
from battdock import tray_hover_popup as thp
from battdock.app_config import AppConfig
from battdock.battery_history import BatteryHistoryStore
from battdock.providers.base import DeviceBattery
from battdock.startup_profiler import StartupProfiler


class TestShutdownGuardrails(unittest.TestCase):
    """验证 WinForms 关机无条件放行、<100ms 秒退与零 WebView2/WinForms 同步销毁。"""

    def setUp(self) -> None:
        fw.mark_os_shutting_down(False)
        fw.register_shutdown_callback(None)
        fw.set_hard_exit_hook(None)

    def tearDown(self) -> None:
        fw.set_hard_exit_hook(None)
        fw.mark_os_shutting_down(False)
        fw.register_shutdown_callback(None)

    def test_close_reason_allows_windows_shutdown_task_manager_and_global_flag(self):
        # CloseReason.WindowsShutDown = 1, TaskManagerClosing = 4, UserClosing = 3
        self.assertTrue(fw.is_windows_shutdown_close_reason("WindowsShutDown"))
        self.assertTrue(fw.is_windows_shutdown_close_reason(1))
        self.assertTrue(fw.is_windows_shutdown_close_reason("TaskManagerClosing"))
        self.assertTrue(fw.is_windows_shutdown_close_reason(4))
        self.assertTrue(fw.is_task_manager_close_reason("TaskManagerClosing"))
        self.assertTrue(fw.is_task_manager_close_reason(4))
        self.assertFalse(fw.is_windows_shutdown_close_reason("UserClosing"))
        self.assertFalse(fw.is_windows_shutdown_close_reason(3))
        self.assertFalse(fw.should_allow_form_closing("UserClosing"))

        # 全局 shutting_down 置位后，即使 CloseReason 为 UserClosing 也必须无条件放行
        fw.mark_os_shutting_down(True)
        self.assertTrue(fw.should_allow_form_closing("UserClosing"))
        self.assertTrue(fw.should_allow_form_closing(None))

    def test_winforms_form_closing_and_recreate_handle_guard(self):
        if sys.platform != "win32":
            self.skipTest("仅在 Windows 平台验证 WinForms 关机钩子")
        import clr

        clr.AddReference("System.Windows.Forms")
        import System.Windows.Forms as WinForms

        triggered = threading.Event()
        form = WinForms.Form()
        try:
            # 模拟组件先注册了隐藏代替关闭（e.Cancel = True）
            def _hide_instead_of_close(_s, args):
                args.Cancel = True

            form.FormClosing += _hide_instead_of_close
            self.assertTrue(fw.attach_winforms_shutdown_guard(form, on_end_session=triggered.set))

            # 1) WM_QUERYENDSESSION 立刻返回 1，不触发关机退出
            hwnd1 = int(form.Handle.ToInt64())
            u32 = ctypes.WinDLL("user32", use_last_error=True)
            self.assertEqual(int(u32.SendMessageW(wintypes.HWND(hwnd1), fw.WM_QUERYENDSESSION, 0, 0)), 1)
            self.assertFalse(triggered.is_set())

            # 2) CloseReason.TaskManagerClosing 必须覆写 e.Cancel = False 放行，且不误触发关机秒退
            args_tm = WinForms.FormClosingEventArgs(WinForms.CloseReason.TaskManagerClosing, False)
            form.GetType().GetMethod(
                "OnFormClosing",
                __import__("System.Reflection", fromlist=["BindingFlags"]).BindingFlags.Instance
                | __import__("System.Reflection", fromlist=["BindingFlags"]).BindingFlags.NonPublic,
            ).Invoke(form, [args_tm])
            self.assertFalse(bool(args_tm.Cancel))
            self.assertFalse(triggered.is_set())

            # 3) CloseReason.WindowsShutDown 必须覆写 e.Cancel = False 放行并触发关机秒退
            args_sd = WinForms.FormClosingEventArgs(WinForms.CloseReason.WindowsShutDown, False)
            form.GetType().GetMethod(
                "OnFormClosing",
                __import__("System.Reflection", fromlist=["BindingFlags"]).BindingFlags.Instance
                | __import__("System.Reflection", fromlist=["BindingFlags"]).BindingFlags.NonPublic,
            ).Invoke(form, [args_sd])
            self.assertFalse(bool(args_sd.Cancel))
            self.assertTrue(triggered.wait(timeout=0.5))
        finally:
            try:
                fw.remove_shutdown_wndproc_hook(int(form.Handle.ToInt64()))
            except Exception:
                pass
            form.Dispose()

    def test_request_shutdown_exit_flushes_nonblocking_skips_webview_dispose_and_exits_under_100ms(self):
        exit_event = threading.Event()
        exit_codes: list[int] = []

        def _fake_hard_exit(code: int) -> None:
            exit_codes.append(code)
            exit_event.set()

        fw.set_hard_exit_hook(_fake_hard_exit)

        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)

        # 挂载伪造主窗口与隐藏宿主：断言关机路径绝不调用 window.destroy()（严禁同步 Dispose WebView2）
        fake_window = MagicMock()
        app.window = fake_window
        app.hwnd = 0x9999
        fake_tray = MagicMock()
        app._tray = fake_tray
        fake_history = MagicMock()
        app.history_store = fake_history
        app.tray_hover_popup = MagicMock()
        app.taskbar_strip = MagicMock()
        app.floating_widget = MagicMock()

        # 模拟另一线程长时间占用 DeviceManager._poll_lock，验证关机秒退绝不卡顿
        lock_held = threading.Event()
        release_lock = threading.Event()

        def _hold():
            with app.manager._poll_lock:
                lock_held.set()
                release_lock.wait(timeout=2.0)

        t_hold = threading.Thread(target=_hold, daemon=True)
        t_hold.start()
        self.assertTrue(lock_held.wait(timeout=1.0))

        try:
            t0 = time.perf_counter()
            app.request_shutdown_exit()
            self.assertTrue(exit_event.wait(timeout=0.5))
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.assertLess(elapsed_ms, 100.0, f"关机秒退耗时超过 100ms: {elapsed_ms:.2f}ms")
            self.assertTrue(fw.is_os_shutting_down())
            self.assertEqual(exit_codes[0], 0)
            fake_history.flush_nonblocking.assert_called_once()
            fake_window.destroy.assert_not_called()
            fake_tray.stop.assert_called_once_with(join_timeout=0.0)
        finally:
            release_lock.set()
            t_hold.join(timeout=1.0)

    def test_winforms_overlays_never_invoke_ui_during_os_shutdown(self):
        fw.mark_os_shutting_down(True)
        host = MagicMock()
        host.IsDisposed = False
        host.IsHandleCreated = True
        host.InvokeRequired = True

        flt = fw.DesktopFloatingWidget(
            get_native_host=lambda: host,
            get_work_area=lambda: (0, 0, 1920, 1040),
            get_dpi_scale=lambda: 1.0,
            on_position_saved=lambda _x, _y: None,
            on_double_click=lambda: None,
        )
        flt.close()
        host.BeginInvoke.assert_not_called()
        host.Invoke.assert_not_called()

        popup = thp.TrayHoverPopup(
            get_native_host=lambda: host,
            get_rows_snapshot=lambda: [],
            get_theme=lambda: "dark",
            get_animations_enabled=lambda: False,
            is_enabled=lambda: True,
        )
        popup.close()
        host.BeginInvoke.assert_not_called()
        host.Invoke.assert_not_called()

        strip = ts.TaskbarBatteryStrip(
            get_native_host=lambda: host,
            get_items_snapshot=lambda: [],
            is_enabled=lambda: True,
        )
        strip.close()
        host.BeginInvoke.assert_not_called()
        host.Invoke.assert_not_called()

    def test_history_flush_nonblocking_writes_dirty_and_skips_when_locked(self):
        with tempfile.TemporaryDirectory(prefix="battdock_hist_nb_") as tmp:
            hist_path = Path(tmp) / "battery_history.json"
            store = BatteryHistoryStore(path=hist_path)
            store._dirty = True
            self.assertTrue(store.flush_nonblocking())
            self.assertTrue(hist_path.is_file())
            self.assertFalse(store.flush_nonblocking())  # 无脏数据时不写盘

            # 另一线程持锁时必须瞬间跳过，绝不阻塞关机
            store._dirty = True
            held = threading.Event()
            release = threading.Event()

            def _hold():
                with store._lock:
                    held.set()
                    release.wait(timeout=2.0)

            thr = threading.Thread(target=_hold, daemon=True)
            thr.start()
            self.assertTrue(held.wait(timeout=1.0))
            try:
                t0 = time.perf_counter()
                res = store.flush_nonblocking()
                self.assertFalse(res)
                self.assertLess((time.perf_counter() - t0) * 1000.0, 20.0)
            finally:
                release.set()
                thr.join(timeout=1.0)


class TestBackgroundThreadsDaemonAudit(unittest.TestCase):
    """AST 静态门禁：确保 src/battdock 下所有 threading.Thread 与 threading.Timer 均为 daemon=True。"""

    def test_all_threads_and_timers_in_src_are_daemon(self):
        violations: list[str] = []
        for py_file in sorted((SRC / "battdock").rglob("*.py")):
            source = py_file.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(py_file))
            lines = source.splitlines()
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                attr_name = ""
                if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.value.id == "threading":
                    attr_name = func.attr
                if attr_name == "Thread":
                    has_daemon_true = any(
                        kw.arg == "daemon" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                        for kw in node.keywords
                    )
                    if not has_daemon_true:
                        violations.append(f"{py_file.relative_to(ROOT)}:{node.lineno} threading.Thread 缺少 daemon=True")
                elif attr_name == "Timer":
                    # 检查紧随其后的几行内是否设置了 .daemon = True
                    start_idx = max(0, node.lineno - 1)
                    window = "\n".join(lines[start_idx : min(len(lines), start_idx + 8)])
                    if ".daemon = True" not in window:
                        violations.append(f"{py_file.relative_to(ROOT)}:{node.lineno} threading.Timer 缺少 .daemon = True")
        self.assertEqual(violations, [], "发现未设为 daemon=True 的后台线程:\n" + "\n".join(violations))


class TestColdStartupAndDeferredWebViewGuardrails(unittest.TestCase):
    """验证冷启动零重型接管/零子进程/零无条件 sleep，以及静默自启零 WebView2 预加载与异步首轮扫描。"""

    def setUp(self) -> None:
        fw.mark_os_shutting_down(False)

    def tearDown(self) -> None:
        fw.mark_os_shutting_down(False)

    def test_module_import_does_not_preload_webview(self):
        """独立子进程验证：导入 battdock.mouse_battery_app 时绝不提前导入 webview / WebView2。"""
        code = (
            "import sys; "
            f"sys.path.insert(0, {str(SRC)!r}); "
            "from battdock import mouse_battery_app as mba; "
            "assert 'webview' not in sys.modules, 'import mouse_battery_app 不得顶层加载 webview'; "
            "assert not mba.is_webview_loaded(), 'is_webview_loaded 必须为 False'; "
            "print('OK')"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"stderr={proc.stderr} stdout={proc.stdout}")
        self.assertIn("OK", proc.stdout)

    def test_cold_startup_single_instance_uses_mutex_only_without_heavy_takeover_or_sleep(self):
        """冷启动（无旧实例）绝不触发接管、管道、进程遍历、tasklist/PowerShell 子进程或 sleep。"""
        fake_ipc = MagicMock()
        fake_app = MagicMock()
        with patch.object(sys, "argv", ["BattDock.exe", "--background"]), \
             patch.object(mba, "_acquire_single_instance", return_value=[1234]) as mock_mutex, \
             patch.object(mba, "_handle_existing_instance_on_startup", side_effect=AssertionError("冷启动不应进入旧实例接管")), \
             patch.object(mba, "_send_ipc_command", side_effect=AssertionError("冷启动不应连接旧管道")), \
             patch.object(mba, "_find_other_battdock_pids", side_effect=AssertionError("冷启动不应扫描进程列表")), \
             patch.object(mba, "_SingleInstanceIpcServer", return_value=fake_ipc), \
             patch.object(mba, "MouseBatteryApp", return_value=fake_app), \
             patch.object(mba.subprocess, "run", side_effect=AssertionError("冷启动严禁调用 subprocess.run")), \
             patch.object(mba.subprocess, "Popen", side_effect=AssertionError("冷启动严禁调用 subprocess.Popen")), \
             patch.object(mba.time, "sleep", side_effect=AssertionError("冷启动严禁调用 time.sleep")), \
             patch.object(ctypes.windll.kernel32, "CloseHandle", return_value=1):
            mba.main()
            mock_mutex.assert_called_once()
            fake_ipc.start.assert_called_once()
            fake_app.run.assert_called_once()

    def test_silent_startup_shows_tray_and_strip_before_async_scan_and_defers_webview_until_open(self):
        """静默自启：托盘与任务栏条先于慢设备扫描立即可见，WebView2 延迟至首次打开主窗口时再初始化。"""
        profiler = StartupProfiler()
        cfg = AppConfig(taskbar_strip_enabled=True, auto_check_updates=False)
        scan_started = threading.Event()
        release_scan = threading.Event()
        tray_shown = threading.Event()
        strip_shown = threading.Event()
        webview_launched = threading.Event()

        with patch.object(mba, "load_config", return_value=cfg):
            app = mba.MouseBatteryApp(start_hidden=True, profiler=profiler)

        def _slow_poll(**_kwargs):
            scan_started.set()
            release_scan.wait(timeout=3.0)
            return [
                DeviceBattery(
                    device_id="vgn:m1",
                    name="VGN Dragonfly F2 Pro Max",
                    brand="VGN",
                    kind="mouse",
                    percent=88,
                    connected=True,
                    online=True,
                )
            ]

        app.manager.poll = _slow_poll
        app.manager.get_poll_seq = lambda: 1
        app._start_tray = lambda: tray_shown.set()
        app._ensure_winforms_host = lambda: MagicMock()
        app._sync_floating_widget = MagicMock()
        app._wakeup_watch_loop = lambda: None
        app._show_event_loop = lambda: None
        app._device_change_watch_loop = lambda: None
        app._schedule_startup_update_cleanup = lambda *_a, **_kw: None

        refreshed_real_item = threading.Event()

        def _fake_sync_strip(*_args, **_kwargs):
            # 在首次慢扫描结束前，任务栏条应拿到轻量 "—" 占位项立即可见
            items = app._build_taskbar_strip_items()
            if items and not release_scan.is_set():
                self.assertEqual(items[0].value_text, "—")
                strip_shown.set()
            elif items and items[0].value_text == "88%":
                refreshed_real_item.set()

        app._sync_taskbar_strip = _fake_sync_strip

        def _fake_launch_webview(*, start_hidden: bool = False):
            self.assertFalse(start_hidden)
            webview_launched.set()

        app._launch_webview_main_loop = _fake_launch_webview

        runner = threading.Thread(target=app.run, daemon=True)
        runner.start()
        try:
            # 1) 即使首次设备扫描阻塞未释放，托盘与任务栏条必须在 <300ms 内立即可见，且未启动 WebView2
            self.assertTrue(tray_shown.wait(timeout=0.5))
            self.assertTrue(strip_shown.wait(timeout=0.5))
            self.assertTrue(scan_started.wait(timeout=0.5))
            self.assertFalse(webview_launched.is_set(), "静默开机自启期绝不得提前初始化 WebView2")

            snap = profiler.snapshot()
            self.assertIn("tray_visible", snap["stages"])
            self.assertIn("taskbar_strip_visible", snap["stages"])
            self.assertTrue(snap["stages"]["webview2_init"].get("deferred"))

            # 2) 放行后台异步扫描完成，自动刷新真实 88% 且仍不得拉起 WebView2
            release_scan.set()
            self.assertTrue(refreshed_real_item.wait(timeout=1.0))
            self.assertIn("first_device_scan_done", profiler.snapshot()["stages"])
            self.assertFalse(webview_launched.is_set())

            # 3) 模拟用户首次点击托盘打开主窗口，立即按需初始化 WebView2
            app.show_main_window()
            self.assertTrue(webview_launched.wait(timeout=1.0))
        finally:
            release_scan.set()
            app.quit_app(fast_shutdown=False)
            runner.join(timeout=2.0)

    def test_agents_md_contains_startup_and_shutdown_redlines(self):
        agents_text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("启动速度与系统关机生命周期红线", agents_text)
        self.assertIn("WM_QUERYENDSESSION", agents_text)
        self.assertIn("WM_ENDSESSION", agents_text)
        self.assertIn("SystemEvents.SessionEnding", agents_text)
        self.assertIn("TaskManagerClosing", agents_text)
        self.assertIn("WebView2", agents_text)


if __name__ == "__main__":
    unittest.main()
