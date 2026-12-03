
import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))
from types import SimpleNamespace
import threading
import time
import unittest
from unittest.mock import patch

from battdock.floating_widget import DesktopFloatingWidget


class Event:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def __isub__(self, handler):
        if handler in self.handlers:
            self.handlers.remove(handler)
        return self

    def fire(self, args=None):
        for handler in list(self.handlers):
            handler(None, args)


def point(x, y):
    return SimpleNamespace(X=x, Y=y)


class Form:
    def __init__(self):
        for name in ("MouseDown", "MouseMove", "MouseUp", "MouseCaptureChanged", "MouseDoubleClick", "HandleDestroyed"):
            setattr(self, name, Event())
        self._capture = False
        self.Location = point(100, 100)
        self.Width, self.Height = 200, 60
        self.IsDisposed = False

    @property
    def Capture(self):
        return self._capture

    @Capture.setter
    def Capture(self, value):
        if value != self._capture:
            self._capture = value
            self.MouseCaptureChanged.fire()


class TestFloatingDrag(unittest.TestCase):
    def test_repeated_drag_releases_capture_and_finishes_once(self):
        saved = []
        widget = DesktopFloatingWidget(lambda: None, lambda: (0, 0, 1920, 1080),
                                       lambda: 1.0, lambda x, y: saved.append((x, y)), lambda: None)
        form = Form()
        widget._form = form
        cursor = SimpleNamespace(Position=point(110, 116))
        forms = SimpleNamespace(Cursor=cursor, MouseButtons=SimpleNamespace(Left="Left"))
        widget._bind_drag_events_ui(form, forms)
        left = SimpleNamespace(Button="Left", Clicks=1)
        with patch.dict("sys.modules", {"System.Drawing": SimpleNamespace(Point=point)}):
            for locked in (True, False, False, False, True, False, False):
                widget._set_locked_ui(locked)
                cursor.Position = point(110, 116)
                form.MouseDown.fire(left)
                self.assertEqual(form.Capture, not locked)
                cursor.Position = point(135, 142)
                form.MouseMove.fire()
                # 模拟切换窗口时失去捕获，不收到 MouseUp。
                if len(saved) == 1:
                    form.Capture = False
                    self.assertFalse(widget._dragging)
                    self.assertEqual(len(saved), 2)
                else:
                    form.MouseUp.fire(left)
                self.assertFalse(form.Capture)
                self.assertFalse(widget._dragging)
            self.assertEqual(len(saved), 5)
            self.assertEqual(saved[-1], (225, 230))
            widget._set_locked_ui(False)
            form.MouseDown.fire(left)
            form.HandleDestroyed.fire()
            self.assertFalse(widget._dragging)
            self.assertEqual(len(saved), 5)

    def test_position_save_and_view_sync_run_off_caller_thread(self):
        from battdock.mouse_battery_app import MouseBatteryApp

        app = MouseBatteryApp(start_hidden=True)
        caller = threading.get_ident()
        done = threading.Event()
        threads = []

        def push():
            threads.append(threading.get_ident())
            done.set()

        with patch("battdock.mouse_battery_app.save_config", side_effect=lambda _cfg: threads.append(threading.get_ident())), \
             patch.object(app, "_push_state_to_ui", side_effect=push):
            app._on_floating_position_saved(123, 456)
            self.assertEqual(app.cfg.floating["x"], 123)
            self.assertEqual(app.cfg.floating["y"], 456)
            self.assertTrue(done.wait(3))
        self.assertEqual(len(threads), 2)
        self.assertTrue(all(thread != caller for thread in threads))

    def test_concurrent_position_updates_keep_latest_position_and_device_preferences(self):
        import tempfile
        from pathlib import Path
        from battdock.app_config import load_config, save_config
        from battdock.mouse_battery_app import MouseBatteryApp

        app = MouseBatteryApp(start_hidden=True)
        app.cfg.device_prefs = {"qa": {"alias": "已保存别名", "order": 7}}
        writing = threading.Event()
        release = threading.Event()
        latest = threading.Event()

        def controlled_save(cfg):
            writing.set()
            release.wait(3)
            save_config(cfg)

        def pushed():
            if (app.cfg.floating["x"], app.cfg.floating["y"]) == (300, 400):
                latest.set()

        with tempfile.TemporaryDirectory() as area, \
             patch("battdock.app_config.CONFIG_PATH", Path(area) / "config.json"), \
             patch("battdock.mouse_battery_app.save_config", side_effect=controlled_save), \
             patch.object(app, "_push_state_to_ui", side_effect=pushed):
            try:
                app._on_floating_position_saved(100, 200)
                self.assertTrue(writing.wait(3))
                app._on_floating_position_saved(300, 400)
            finally:
                release.set()
            self.assertTrue(latest.wait(3))
            deadline = time.monotonic() + 3
            while app._floating_save_active and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertFalse(app._floating_save_active)
            restored = load_config()
            self.assertEqual((restored.floating["x"], restored.floating["y"]), (300, 400))
            self.assertEqual(restored.device_prefs, app.cfg.device_prefs)

    def test_continuous_lock_unlock_drag_tooltip_and_deferred_sync(self):
        saved = []
        widget = DesktopFloatingWidget(
            lambda: None, lambda: (0, 0, 1920, 1080),
            lambda: 1.0, lambda x, y: saved.append((x, y)), lambda: None,
        )
        form = Form()
        tooltip = SimpleNamespace(Active=True)
        widget._form = form
        widget._tooltip = tooltip
        cursor = SimpleNamespace(Position=point(200, 200))
        forms = SimpleNamespace(Cursor=cursor, MouseButtons=SimpleNamespace(Left="Left"))
        # 重复绑定必须先解绑，绝不累积重复监听器
        widget._bind_drag_events_ui(form, forms)
        widget._bind_drag_events_ui(form, forms)
        self.assertEqual(len(form.MouseDown.handlers), 1)
        self.assertEqual(len(form.MouseMove.handlers), 1)
        self.assertEqual(len(form.MouseUp.handlers), 1)

        left = SimpleNamespace(Button="Left", Clicks=1)
        resumed_syncs = []
        orig_sync = widget.sync
        with patch.dict("sys.modules", {"System.Drawing": SimpleNamespace(Point=point)}), \
             patch.object(widget, "sync", side_effect=lambda *args: resumed_syncs.append(args)):
            # 任务书 4.3 连续循环：固定 -> 取消固定 -> 第1次拖动 -> 第2次拖动 -> 连续多次拖动 -> 重新固定 -> 再次取消固定 -> 连续拖动
            sequence = [True, False, False, False, False, False, True, False, False, False]
            for idx, locked in enumerate(sequence):
                widget._set_locked_ui(locked)
                start_x, start_y = 200 + idx * 10, 200 + idx * 8
                cursor.Position = point(start_x, start_y)
                form.MouseDown.fire(left)
                self.assertEqual(form.Capture, not locked)
                self.assertEqual(tooltip.Active, locked)
                if not locked and idx == 2:
                    # 模拟第二次拖动进行中到达后台 sync 挂起请求
                    widget._pending_sync_args = ("deferred_sync",)
                cursor.Position = point(start_x + 25, start_y + 20)
                form.MouseMove.fire()
                form.MouseUp.fire(left)
                self.assertFalse(form.Capture)
                self.assertFalse(widget._dragging)
                self.assertTrue(tooltip.Active)
            self.assertEqual(len(saved), 8)
            self.assertEqual(resumed_syncs, [("deferred_sync",)])
        widget.sync = orig_sync

    def test_flush_floating_position_recovers_after_exception_and_preserves_coords_on_lock_toggle(self):
        from battdock.mouse_battery_app import MouseBatteryApp

        app = MouseBatteryApp(start_hidden=True)
        calls = []
        done = threading.Event()

        def flaky_save(_cfg):
            calls.append(len(calls))
            if len(calls) == 1:
                raise RuntimeError("transient disk busy")
            done.set()

        with patch("battdock.mouse_battery_app.save_config", side_effect=flaky_save), \
             patch.object(app, "_push_state_to_ui"), \
             patch.object(app, "_update_tray_visual"), \
             patch.object(app, "_refresh_tray_menu"), \
             patch.object(app, "_sync_floating_widget"):
            app._on_floating_position_saved(320, 420)
            deadline = time.monotonic() + 3
            while app._floating_save_active and time.monotonic() < deadline:
                time.sleep(0.01)
            # 首次异常后 _floating_save_active 必须复位，不可锁死
            self.assertFalse(app._floating_save_active)

            # 切换固定与取消固定绝不丢失刚保存的自定义坐标
            app.update_settings({"floating": {"locked": True}})
            app.update_settings({"floating": {"locked": False}})
            self.assertEqual((app.cfg.floating["x"], app.cfg.floating["y"]), (320, 420))
            self.assertEqual(app.cfg.floating["position_preset"], "custom")

            # 第二次拖动仍能正常触发后台保存
            app._on_floating_position_saved(360, 460)
            self.assertTrue(done.wait(3))
