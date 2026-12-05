
import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))
import ctypes
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from battdock import floating_widget as fw
from battdock import mouse_battery_app as mba
def _hwnd_int(hwnd) -> int:
    if isinstance(hwnd, ctypes.c_void_p):
        return int(hwnd.value or 0)
    return int(hwnd or 0)


class _WindowTableStub:
    """模拟多进程顶层窗口表，用于确定性验证 EnumWindows / DWM / 激活隔离逻辑。"""

    def __init__(self, entries: dict[int, dict]):
        self.entries = entries
        self.dwm_attr_calls: list[int] = []
        self.dwm_extend_calls: list[int] = []
        self.set_rgn_calls: list[int] = []
        self.set_long_calls: list[int] = []
        self.set_pos_calls: list[int] = []
        self.show_calls: list[tuple[int, int]] = []
        self.fg_calls: list[int] = []

    def is_window(self, hwnd) -> int:
        return 1 if _hwnd_int(hwnd) in self.entries else 0

    def get_pid(self, hwnd, pid_ptr) -> int:
        info = self.entries.get(_hwnd_int(hwnd))
        if not info:
            return 0
        ctypes.cast(pid_ptr, ctypes.POINTER(ctypes.c_ulong))[0] = int(info["pid"])
        return 1

    def get_class(self, hwnd, buf, max_cnt) -> int:
        info = self.entries.get(_hwnd_int(hwnd))
        if not info:
            return 0
        cls_name = str(info["class"])[: max_cnt - 1]
        buf[: len(cls_name)] = cls_name
        buf[len(cls_name)] = "\0"
        return len(cls_name)

    def get_text(self, hwnd, buf, max_cnt) -> int:
        info = self.entries.get(_hwnd_int(hwnd))
        if not info:
            return 0
        title = str(info["title"])[: max_cnt - 1]
        buf[: len(title)] = title
        buf[len(title)] = "\0"
        return len(title)

    def enum_windows(self, cb, lparam) -> int:
        for hwnd in list(self.entries.keys()):
            if not cb(hwnd, lparam):
                break
        return 1

    def get_exe(self, pid: int) -> str:
        for info in self.entries.values():
            if int(info["pid"]) == int(pid):
                return str(info.get("exe", "")).lower()
        return ""


class TestWindowIsolation(unittest.TestCase):
    def test_no_title_based_findwindow_remains_in_codebase(self):
        root = Path(__file__).resolve().parent.parent
        for py_path in root.rglob("*.py"):
            rel = py_path.relative_to(root)
            if rel.parts[0] in ("tests", "archive", "release"):
                continue
            text = py_path.read_text(encoding="utf-8")
            self.assertNotIn("FindWindowW(None", text, f"{rel} 不应按标题调用 FindWindowW")
            self.assertNotIn("FindWindowA(None", text, f"{rel} 不应按标题调用 FindWindowA")

    @unittest.skipUnless(sys.platform == "win32", "仅在 Windows 上验证 Win32 句柄隔离")
    def test_find_hwnd_for_prefers_native_handle_and_ignores_explorer(self):
        cur_pid = os.getpid()
        explorer_hwnd = 0x10001
        own_main_hwnd = 0x20002
        same_pid_explorer_hwnd = 0x30003
        table = _WindowTableStub(
            {
                explorer_hwnd: {"pid": cur_pid + 500, "class": "CabinetWClass", "title": mba.WINDOW_TITLE},
                same_pid_explorer_hwnd: {"pid": cur_pid, "class": "ExploreWClass", "title": mba.WINDOW_TITLE},
                own_main_hwnd: {
                    "pid": cur_pid,
                    "class": "WindowsForms10.Window.8.app.0.1",
                    "title": mba.WINDOW_TITLE,
                },
            }
        )
        app = mba.MouseBatteryApp(start_hidden=True)
        user32 = ctypes.windll.user32

        with patch.object(user32, "IsWindow", side_effect=table.is_window), \
             patch.object(user32, "GetWindowThreadProcessId", side_effect=table.get_pid), \
             patch.object(user32, "GetClassNameW", side_effect=table.get_class), \
             patch.object(user32, "GetWindowTextW", side_effect=table.get_text), \
             patch.object(user32, "EnumWindows", side_effect=table.enum_windows) as mock_enum, \
             patch.object(user32, "FindWindowW", side_effect=AssertionError("禁止调用 FindWindowW")):
            # 1. 优先直接使用自身 WinForms/pywebview native.Handle，不触发 EnumWindows
            win_with_native = SimpleNamespace(
                native=SimpleNamespace(
                    IsDisposed=False,
                    Handle=SimpleNamespace(ToInt64=lambda: own_main_hwnd),
                )
            )
            self.assertEqual(app._find_hwnd_for(win_with_native, mba.WINDOW_TITLE), own_main_hwnd)
            mock_enum.assert_not_called()

            # 2. 若 native 传入了资源管理器句柄或外部进程句柄，必须拒绝并回落到安全的自身窗口枚举
            bad_win = SimpleNamespace(
                native=SimpleNamespace(
                    IsDisposed=False,
                    Handle=SimpleNamespace(ToInt64=lambda: explorer_hwnd),
                )
            )
            self.assertEqual(app._find_hwnd_for(bad_win, mba.WINDOW_TITLE), own_main_hwnd)
            mock_enum.assert_called_once()

            # 3. 仅有外部/资源管理器同名窗口时必须返回 0，绝不返回资源管理器句柄
            del table.entries[own_main_hwnd]
            self.assertEqual(app._find_hwnd_for(None, mba.WINDOW_TITLE), 0)

    @unittest.skipUnless(sys.platform == "win32", "仅在 Windows 上验证 DWM/圆角隔离")
    def test_dwm_rounded_corners_and_chrome_never_touch_external_or_explorer_windows(self):
        cur_pid = os.getpid()
        explorer_cabinet = 0x40001
        explorer_explore = 0x40002
        other_proc_win = 0x40003
        table = _WindowTableStub(
            {
                explorer_cabinet: {"pid": cur_pid + 777, "class": "CabinetWClass", "title": "BattDock"},
                explorer_explore: {"pid": cur_pid, "class": "ExploreWClass", "title": "BattDock"},
                other_proc_win: {"pid": cur_pid + 888, "class": "WindowsForms10.Window.8.app.0.1", "title": "BattDock"},
            }
        )
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi

        with patch.object(user32, "IsWindow", side_effect=table.is_window), \
             patch.object(user32, "GetWindowThreadProcessId", side_effect=table.get_pid), \
             patch.object(user32, "GetClassNameW", side_effect=table.get_class), \
             patch.object(dwmapi, "DwmSetWindowAttribute", side_effect=lambda hw, *_: table.dwm_attr_calls.append(_hwnd_int(hw))) as mock_dwm_attr, \
             patch.object(dwmapi, "DwmExtendFrameIntoClientArea", side_effect=lambda hw, *_: table.dwm_extend_calls.append(_hwnd_int(hw))) as mock_dwm_ext, \
             patch.object(user32, "SetWindowRgn", side_effect=lambda hw, *_: table.set_rgn_calls.append(_hwnd_int(hw)) or 1) as mock_rgn, \
             patch.object(user32, "SetWindowLongW", side_effect=lambda hw, *_: table.set_long_calls.append(_hwnd_int(hw)) or 0) as mock_long, \
             patch.object(user32, "SetWindowPos", side_effect=lambda hw, *_: table.set_pos_calls.append(_hwnd_int(hw)) or 1) as mock_pos, \
             patch.object(user32, "ShowWindow", side_effect=lambda hw, cmd: table.show_calls.append((_hwnd_int(hw), int(cmd))) or 1) as mock_show, \
             patch.object(user32, "SetForegroundWindow", side_effect=lambda hw: table.fg_calls.append(_hwnd_int(hw)) or 1) as mock_fg:
            for ext_hwnd in (explorer_cabinet, explorer_explore, other_proc_win):
                self.assertFalse(fw.is_own_process_window(ext_hwnd))
                self.assertEqual(fw.apply_window_rounded_corners(ext_hwnd, radius_dip=10, force_region=True), "noop")
                self.assertEqual(fw.apply_window_rounded_corners(ext_hwnd, radius_dip=10, force_region=False), "noop")
                self.assertEqual(fw.apply_non_activating_tool_style(ext_hwnd), 0)
                self.assertFalse(fw.set_layered_window_alpha(ext_hwnd, 0.9))
                self.assertFalse(fw.set_window_topmost_noactivate(ext_hwnd, True, show=True))
                mba._apply_window_chrome(ext_hwnd, True)
                self.assertFalse(mba._ensure_taskbar_toggle_style(ext_hwnd))
                mba._set_window_pos(ext_hwnd, 10, 10, 400, 300)
                mba._bring_hwnd_to_foreground(ext_hwnd)

            mock_dwm_attr.assert_not_called()
            mock_dwm_ext.assert_not_called()
            mock_rgn.assert_not_called()
            mock_long.assert_not_called()
            mock_pos.assert_not_called()
            mock_show.assert_not_called()
            mock_fg.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "仅在 Windows 上验证初始化等待真实句柄")
    def test_setup_main_window_visuals_never_latches_onto_explorer_while_waiting(self):
        cur_pid = os.getpid()
        explorer_hwnd = 0x50001
        own_hwnd = 0x50002
        table = _WindowTableStub(
            {
                explorer_hwnd: {"pid": cur_pid + 321, "class": "CabinetWClass", "title": mba.WINDOW_TITLE},
            }
        )
        win = SimpleNamespace(native=None)
        attempts = {"n": 0}

        def _enum_and_delayed_attach(cb, lparam):
            attempts["n"] += 1
            if attempts["n"] >= 2 and win.native is None:
                table.entries[own_hwnd] = {
                    "pid": cur_pid,
                    "class": "WindowsForms10.Window.8.app.0.1",
                    "title": mba.WINDOW_TITLE,
                }
                win.native = SimpleNamespace(
                    IsDisposed=False,
                    Handle=SimpleNamespace(ToInt64=lambda: own_hwnd),
                )
            return table.enum_windows(cb, lparam)

        app = mba.MouseBatteryApp(start_hidden=True)
        app._push_state_to_ui = MagicMock()
        app._reset_window_interaction_state = MagicMock()
        user32 = ctypes.windll.user32
        chrome_targets: list[int] = []
        rgn_targets: list[int] = []

        with patch.object(user32, "IsWindow", side_effect=table.is_window), \
             patch.object(user32, "GetWindowThreadProcessId", side_effect=table.get_pid), \
             patch.object(user32, "GetClassNameW", side_effect=table.get_class), \
             patch.object(user32, "GetWindowTextW", side_effect=table.get_text), \
             patch.object(user32, "EnumWindows", side_effect=_enum_and_delayed_attach), \
             patch.object(user32, "FindWindowW", side_effect=AssertionError("禁止调用 FindWindowW")), \
             patch.object(mba, "time") as mock_time, \
             patch.object(mba, "_apply_window_chrome", side_effect=lambda h, *a, **kw: chrome_targets.append(h)), \
             patch.object(mba, "apply_window_rounded_corners", side_effect=lambda h, *a, **kw: rgn_targets.append(h) or "ok"), \
             patch.object(mba, "_set_window_pos"), \
             patch.object(mba, "_attach_rounded_resize_hook"), \
             patch.object(mba, "_set_form_visibility"), \
             patch.object(mba, "_get_window_monitor_work_area_and_scale", return_value=((0, 0, 1920, 1040), 1.0)):
            mock_time.sleep = MagicMock()
            app._setup_main_window_visuals(win)

        self.assertEqual(app.hwnd, own_hwnd)
        self.assertEqual(chrome_targets, [own_hwnd])
        # 主窗口已改为利落直角外框，不再调用硬裁圆角 apply_window_rounded_corners
        self.assertEqual(rgn_targets, [])
        self.assertNotIn(explorer_hwnd, chrome_targets)
        self.assertNotIn(explorer_hwnd, rgn_targets)

    @unittest.skipUnless(sys.platform == "win32", "仅在 Windows 上验证单实例唤出隔离")
    def test_activate_existing_window_never_activates_explorer_with_same_title(self):
        cur_pid = os.getpid()
        explorer_hwnd = 0x60001
        browser_hwnd = 0x60002
        existing_app_hwnd = 0x60003
        table = _WindowTableStub(
            {
                explorer_hwnd: {
                    "pid": cur_pid + 100,
                    "class": "CabinetWClass",
                    "title": mba.WINDOW_TITLE,
                    "exe": "explorer.exe",
                },
                browser_hwnd: {
                    "pid": cur_pid + 101,
                    "class": "Chrome_WidgetWin_1",
                    "title": mba.WINDOW_TITLE,
                    "exe": "msedge.exe",
                },
            }
        )
        k32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32

        with patch.object(k32, "OpenEventW", return_value=0), \
             patch.object(user32, "IsWindow", side_effect=table.is_window), \
             patch.object(user32, "GetWindowThreadProcessId", side_effect=table.get_pid), \
             patch.object(user32, "GetClassNameW", side_effect=table.get_class), \
             patch.object(user32, "GetWindowTextW", side_effect=table.get_text), \
             patch.object(user32, "EnumWindows", side_effect=table.enum_windows), \
             patch.object(user32, "FindWindowW", side_effect=AssertionError("禁止调用 FindWindowW")), \
             patch.object(mba, "_get_process_image_basename", side_effect=table.get_exe), \
             patch.object(user32, "ShowWindow", side_effect=lambda hw, cmd: table.show_calls.append((_hwnd_int(hw), int(cmd))) or 1), \
             patch.object(user32, "SetForegroundWindow", side_effect=lambda hw: table.fg_calls.append(_hwnd_int(hw)) or 1):
            # 1. 只有同标题的资源管理器/浏览器时，绝不误激活
            mba._activate_existing_window()
            self.assertEqual(table.show_calls, [])
            self.assertEqual(table.fg_calls, [])

            # 2. 同时存在同名资源管理器和真实 BattDock.exe 实例时，仅激活真实 BattDock 窗口
            table.entries[existing_app_hwnd] = {
                "pid": cur_pid + 200,
                "class": "WindowsForms10.Window.8.app.0.1",
                "title": mba.WINDOW_TITLE,
                "exe": "BattDock.exe",
            }
            mba._activate_existing_window()
            self.assertEqual(table.show_calls, [(existing_app_hwnd, 9)])
            self.assertEqual(table.fg_calls, [existing_app_hwnd])

    @unittest.skipUnless(sys.platform == "win32", "仅在 Windows 上验证真实 WinForms/Win32 句柄行为")
    def test_real_winforms_handle_and_real_shell_window_isolation(self):
        import clr

        clr.AddReference("System.Windows.Forms")
        import System.Windows.Forms as WinForms

        form = WinForms.Form()
        try:
            test_title = f"{mba.WINDOW_TITLE} [SelfTest-{os.getpid()}]"
            form.Text = test_title
            form.FormBorderStyle = getattr(WinForms.FormBorderStyle, "None")
            form.ShowInTaskbar = False
            real_hwnd = int(form.Handle.ToInt64())
            self.assertGreater(real_hwnd, 0)
            self.assertTrue(fw.is_own_process_window(real_hwnd))

            app = mba.MouseBatteryApp(start_hidden=True)
            win = SimpleNamespace(native=form)
            self.assertEqual(app._find_hwnd_for(win, test_title), real_hwnd)
            self.assertEqual(mba._find_own_window_hwnd_by_title(test_title), real_hwnd)

            # 当前进程自身窗口不应被 _find_existing_app_window_for_activation 当作“另一个已运行实例”
            self.assertEqual(mba._find_existing_app_window_for_activation((test_title,)), 0)

            # 真实系统外壳窗口（若存在）绝不允许被判定为自身窗口或执行圆角修改
            tray_hwnd = int(ctypes.windll.user32.FindWindowW("Shell_TrayWnd", None) or 0)
            if tray_hwnd:
                self.assertFalse(fw.is_own_process_window(tray_hwnd))
                self.assertEqual(fw.apply_window_rounded_corners(tray_hwnd, radius_dip=10, force_region=True), "noop")
        finally:
            form.Close()
            form.Dispose()


if __name__ == "__main__":
    unittest.main()
