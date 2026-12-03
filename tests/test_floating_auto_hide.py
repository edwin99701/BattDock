
import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from battdock.app_config import AppConfig, FloatingWidgetConfig, get_floating_config, load_config, save_config
from battdock import floating_widget as fw
from battdock.floating_widget import (
    AUTO_HIDE_COLLAPSE_DELAY_MS,
    AUTO_HIDE_EXPAND_DELAY_MS,
    AUTO_HIDE_PEEK_DIP,
    DesktopFloatingWidget,
    FloatingDeviceItem,
    _floating_palette,
    compute_edge_dock_geometry,
    detect_dock_edge,
    find_nearest_work_edge,
    render_edge_capsule_pil,
    resolve_capsule_battery_state,
    snap_floating_position,
)
from battdock.providers.base import KIND_HEADSET, KIND_KEYBOARD, KIND_MOUSE


class _FakeTimer:
    def __init__(self):
        self.stopped = False
        self.disposed = False

    def Stop(self):
        self.stopped = True

    def Dispose(self):
        self.disposed = True


def _point(x: int, y: int):
    return SimpleNamespace(X=x, Y=y)


class _FakeForm:
    def __init__(self, x=0, y=0, w=232, h=64):
        from tests.test_floating_drag import Event

        for name in ("MouseDown", "MouseMove", "MouseUp", "MouseCaptureChanged", "MouseDoubleClick", "HandleDestroyed"):
            setattr(self, name, Event())
        self._capture = False
        self.Location = _point(x, y)
        self.Width = w
        self.Height = h
        self.IsDisposed = False
        self.invalidated = 0
        self.updated = 0

    @property
    def Capture(self):
        return self._capture

    @Capture.setter
    def Capture(self, value):
        if value != self._capture:
            self._capture = value
            self.MouseCaptureChanged.fire()

    def Invalidate(self):
        self.invalidated += 1

    def Update(self):
        self.updated += 1


class TestFloatingAutoHide(unittest.TestCase):
    def test_config_compatibility_and_settings_ui_contract(self):
        default_flt = FloatingWidgetConfig()
        self.assertFalse(default_flt.auto_hide_edge)

        with tempfile.TemporaryDirectory() as area:
            cfg_path = Path(area) / "config.json"
            # 模拟旧版无 auto_hide_edge 字段的 config.json
            legacy_payload = {
                "floating": {
                    "enabled": True,
                    "topmost": True,
                    "opacity": 88,
                    "size": "medium",
                    "position_preset": "custom",
                    "x": 120,
                    "y": 240,
                    "device_id": "auto",
                    "locked": False,
                }
            }
            cfg_path.write_text(json.dumps(legacy_payload), encoding="utf-8")
            with patch("battdock.app_config.CONFIG_PATH", cfg_path):
                cfg = load_config()
                fcfg = get_floating_config(cfg)
                self.assertFalse(fcfg.auto_hide_edge)
                self.assertEqual((fcfg.x, fcfg.y), (120, 240))

                from battdock.mouse_battery_app import MouseBatteryApp

                app = MouseBatteryApp(start_hidden=True)
                app.cfg = cfg
                with patch("battdock.mouse_battery_app.save_config", side_effect=save_config), \
                     patch.object(app, "_push_state_to_ui"), \
                     patch.object(app, "_update_tray_visual"), \
                     patch.object(app, "_refresh_tray_menu"), \
                     patch.object(app, "_sync_floating_widget") as mock_sync:
                    app.update_settings({"floating": {"auto_hide_edge": True}})
                    self.assertTrue(get_floating_config(app.cfg).auto_hide_edge)
                    mock_sync.assert_called_once()
                    app.update_settings({"floating": {"auto_hide_edge": False}})
                    self.assertFalse(get_floating_config(app.cfg).auto_hide_edge)
                reloaded = load_config()
                self.assertFalse(get_floating_config(reloaded).auto_hide_edge)

        settings_html = (Path(__file__).resolve().parent.parent / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn("左右贴边自动隐藏", settings_html)
        self.assertIn("toggleFloating('auto_hide_edge')", settings_html)
        self.assertIn("sw-fltAutoHide", settings_html)

    def test_left_right_only_edges_and_multimonitor_work_area(self):
        wa_primary = (0, 0, 1920, 1040)  # 底部留出 40px 任务栏
        wa_second = (1920, 0, 3840, 1080)  # 第二屏工作区
        w, h = 232, 64

        # 1. 仅左/右两边缘触发 12px 逻辑阈值判定（含 DPI 缩放），顶/底边不触发缩进
        self.assertEqual(detect_dock_edge(12, 300, w, h, wa_primary, scale=1.0), "left")
        self.assertIsNone(detect_dock_edge(13, 300, w, h, wa_primary, scale=1.0))
        self.assertEqual(detect_dock_edge(1920 - w - 12, 300, w, h, wa_primary, scale=1.0), "right")
        self.assertIsNone(detect_dock_edge(400, 0, w, h, wa_primary, scale=1.0))
        self.assertIsNone(detect_dock_edge(400, 12, w, h, wa_primary, scale=1.0))
        self.assertIsNone(detect_dock_edge(400, 1040 - h, w, h, wa_primary, scale=1.0))
        self.assertIsNone(detect_dock_edge(400, 1040 - h - 12, w, h, wa_primary, scale=1.0))
        # 150% DPI 下阈值为 18px
        self.assertEqual(detect_dock_edge(18, 300, w, h, wa_primary, scale=1.5), "left")
        self.assertIsNone(detect_dock_edge(19, 300, w, h, wa_primary, scale=1.5))

        # 2. 角落靠近顶/底但同时靠近左/右时，只认左/右边
        self.assertEqual(detect_dock_edge(10, 3, w, h, wa_primary, scale=1.0), "left")
        self.assertEqual(detect_dock_edge(2, 9, w, h, wa_primary, scale=1.0), "left")
        self.assertEqual(detect_dock_edge(5, 5, w, h, wa_primary, scale=1.0), "left")
        self.assertEqual(detect_dock_edge(1920 - w - 5, 1040 - h - 5, w, h, wa_primary, scale=1.0), "right")
        self.assertEqual(detect_dock_edge(1920 - w - 9, 1040 - h - 2, w, h, wa_primary, scale=1.0), "right")

        # 3. 贴边开启与关闭的拖动吸附语义
        self.assertEqual(
            snap_floating_position(1920 - w - 8, 500, w, h, wa_primary, scale=1.0, auto_hide_edge=True),
            (1920 - w, 500),
        )
        # 拖到顶边/底边中间（不在左右 12px 内）不吸附到 0 像素
        self.assertEqual(
            snap_floating_position(500, 5, w, h, wa_primary, scale=1.0, auto_hide_edge=True),
            (500, 5),
        )
        self.assertEqual(
            snap_floating_position(500, 1040 - h - 5, w, h, wa_primary, scale=1.0, auto_hide_edge=True),
            (500, 1040 - h - 5),
        )
        # 多屏工作区右贴边独立计算
        self.assertEqual(
            detect_dock_edge(3840 - w - 6, 400, w, h, wa_second, scale=1.0),
            "right",
        )

    def test_left_right_capsule_hot_zone_and_rejects_top_bottom(self):
        wa = (0, 0, 1920, 1040)
        w, h = 232, 64
        peek = AUTO_HIDE_PEEK_DIP

        g_left = compute_edge_dock_geometry(10, 300, w, h, "left", wa, scale=1.0)
        self.assertEqual(g_left["expanded_pos"], (0, 300))
        self.assertEqual(g_left["collapsed_pos"], (-w + peek, 300))
        # 垂直热区精准贴合 30px 胶囊（加 2px 上下抗锯齿/命中余量），不再拉满整个大卡片 64px 高度
        self.assertEqual(g_left["hot_zone_local"], (w - peek, 15, w, 49))
        self.assertEqual(g_left["hot_zone_screen"], (0, 315, peek, 349))

        g_right = compute_edge_dock_geometry(1920 - w, 300, w, h, "right", wa, scale=1.0)
        self.assertEqual(g_right["expanded_pos"], (1920 - w, 300))
        self.assertEqual(g_right["collapsed_pos"], (1920 - peek, 300))
        self.assertEqual(g_right["hot_zone_local"], (0, 15, peek, 49))
        self.assertEqual(g_right["hot_zone_screen"], (1920 - peek, 315, 1920, 349))

        with self.assertRaises(ValueError):
            compute_edge_dock_geometry(500, 0, w, h, "top", wa, scale=1.0)
        with self.assertRaises(ValueError):
            compute_edge_dock_geometry(500, 1040 - h, w, h, "bottom", wa, scale=1.0)

    def test_capsule_multidevice_lowest_battery_semantics_and_liquid_rendering(self):
        pal_dark = _floating_palette(True)
        pal_light = _floating_palette(False)

        full_dev = FloatingDeviceItem("m0", KIND_MOUSE, "Mouse0", 100, False, True, True, True, False, False)
        half_dev = FloatingDeviceItem("m_half", KIND_MOUSE, "MouseHalf", 50, False, False, True, True, False, False)
        normal = FloatingDeviceItem("m1", KIND_MOUSE, "Mouse", 80, False, False, True, True, False, False)
        t1 = FloatingDeviceItem("k1", KIND_KEYBOARD, "KB", 28, False, False, True, True, False, False, low_t1=30, low_t2=20, low_t3=10)
        t2 = FloatingDeviceItem("h1", KIND_HEADSET, "Headset", 16, False, False, True, True, False, False, low_t1=30, low_t2=20, low_t3=10)
        t3 = FloatingDeviceItem("m2", KIND_MOUSE, "Mouse2", 8, False, False, True, True, False, False, low_t1=30, low_t2=20, low_t3=10)
        charging = FloatingDeviceItem("m3", KIND_MOUSE, "Mouse3", 12, True, False, True, True, False, False)
        offline = FloatingDeviceItem("m4", KIND_MOUSE, "Mouse4", None, False, False, False, False, False, True)

        # 多设备自动取有效电量最低的在线设备（忽略离线，优先反映最低电量与对应预警色）
        st_t2 = resolve_capsule_battery_state([normal, offline, t1, t2], is_dark=True)
        self.assertEqual(st_t2["device_id"], "h1")
        self.assertAlmostEqual(st_t2["ratio"], 0.16)
        self.assertEqual(st_t2["fill_rgb"], pal_dark["bar_t2"])

        st_t3 = resolve_capsule_battery_state([normal, t2, t3], is_dark=False)
        self.assertEqual(st_t3["device_id"], "m2")
        self.assertEqual(st_t3["fill_rgb"], pal_light["bar_t3"])

        # 指定设备（单设备充电态）显示柔和绿
        st_chg = resolve_capsule_battery_state([charging], is_dark=True)
        self.assertEqual(st_chg["fill_rgb"], pal_dark["charging_bar"])

        # 无有效电量显示低调中性灰
        st_off = resolve_capsule_battery_state([offline], is_dark=False)
        self.assertTrue(st_off["inactive"])
        self.assertEqual(st_off["fill_rgb"], pal_light["muted"])

        # 验证仅 left / right 渲染，胶囊热区之外（含同列大卡片上下留白）全透明，绝无大灰框
        w, h = 232, 64
        bar_top = (h - fw.AUTO_HIDE_CAPSULE_LEN_DIP) // 2       # 17
        bar_bot = bar_top + fw.AUTO_HIDE_CAPSULE_LEN_DIP - 1    # 46
        bar_mid_upper = bar_top + 6                             # 23 (上半段)
        bar_mid_lower = bar_bot - 6                             # 40 (下半段)

        for edge, bar_x, outside_card_pt, outside_above_bar_pt in (
            ("left", w - 3, (10, 10), (w - 3, 2)),
            ("right", 3, (w - 10, 10), (3, 2)),
        ):
            # A. 100% 满电：整条从底到顶 100% 填满绿色，上下零空隙
            img_full = render_edge_capsule_pil(w, h, edge, [full_dev], is_dark=True, scale=1.0)
            self.assertEqual(img_full.size, (w, h))
            self.assertEqual(img_full.getpixel(outside_card_pt)[3], 0)
            self.assertEqual(img_full.getpixel(outside_above_bar_pt)[3], 0)
            for py in (bar_top + 1, bar_mid_upper, bar_mid_lower, bar_bot - 1):
                r, g, b, a = img_full.getpixel((bar_x, py))
                self.assertGreater(a, 180)
                self.assertGreater(g, r + 40, f"100% 满电在 y={py} 应为纯绿无底槽空隙，实际={(r, g, b, a)}")
                self.assertGreater(g, b + 40)

            # B. 50% 电量：严格贴底占下半段（下半段绿色液面，上半段为清晰底槽而非绿色）
            img_half = render_edge_capsule_pil(w, h, edge, [half_dev], is_dark=True, scale=1.0)
            ur, ug, ub, ua = img_half.getpixel((bar_x, bar_mid_upper))
            lr, lg, lb, la = img_half.getpixel((bar_x, bar_mid_lower))
            self.assertGreater(ua, 35, "50% 上半段应露出清晰底槽")
            self.assertLess(abs(ug - ur), 25, f"50% 上半段应为中性底槽而非绿色，实际={(ur, ug, ub, ua)}")
            self.assertGreater(la, 180, "50% 下半段应为饱满绿色液面")
            self.assertGreater(lg, lr + 40, f"50% 下半段应为绿色液面，实际={(lr, lg, lb, la)}")
            self.assertGreater(lg, lb + 40)

            # C. 离线/无有效电量：整条显示低调中性灰
            img_off = render_edge_capsule_pil(w, h, edge, [offline], is_dark=False, scale=1.0)
            orr, org, orb, ora = img_off.getpixel((bar_x, bar_mid_lower))
            self.assertGreater(ora, 80)
            self.assertLess(abs(org - orr), 20)

        with self.assertRaises(ValueError):
            render_edge_capsule_pil(w, h, "top", [full_dev], is_dark=True, scale=1.0)
        with self.assertRaises(ValueError):
            render_edge_capsule_pil(w, h, "bottom", [full_dev], is_dark=True, scale=1.0)

    def test_state_machine_delays_drag_exclusion_locked_hover_and_expanded_persistence(self):
        saved = []
        dock_edges = []
        widget = DesktopFloatingWidget(
            lambda: None,
            lambda: (0, 0, 1920, 1040),
            lambda: 1.0,
            lambda x, y: saved.append((x, y)),
            lambda: None,
            on_dock_edge_changed=lambda edge: dock_edges.append(edge),
        )
        form = _FakeForm(x=1920 - 232, y=300, w=232, h=64)
        widget._form = form
        widget._auto_hide_edge = True
        widget._animations_enabled = False
        widget._locked = True
        widget._refresh_dock_geometry_ui(1920 - 232 - 16, 300, 232, 64, (0, 0, 1920, 1040), 1.0, dock_edge_override="right")
        self.assertEqual(widget._dock_edge, "right")
        self.assertEqual(widget._normal_pos, (1920 - 232 - 16, 300))
        self.assertEqual(widget._expanded_pos, (1920 - 232, 300))

        with patch.dict("sys.modules", {"System.Drawing": SimpleNamespace(Point=_point)}):
            # 1. 锁定状态下仍正常支持移开 350ms 缩回 & 悬停 110ms 滑出，且滑出前已切回非缩回绘制态并触发重绘
            self.assertEqual(widget._step_edge_hover_state((1920 - 100, 320), now=1.0, fullscreen_active=False), "stay_expanded")
            self.assertEqual(widget._step_edge_hover_state((500, 500), now=2.0, fullscreen_active=False), "wait_collapse")
            self.assertEqual(widget._step_edge_hover_state((500, 500), now=2.2, fullscreen_active=False), "wait_collapse")
            self.assertEqual(widget._edge_state, "expanded")
            res = widget._step_edge_hover_state((500, 500), now=2.0 + AUTO_HIDE_COLLAPSE_DELAY_MS / 1000.0, fullscreen_active=False)
            self.assertEqual(res, "start_collapse")
            self.assertEqual(widget._edge_state, "collapsed")
            self.assertEqual((form.Location.X, form.Location.Y), (1920 - AUTO_HIDE_PEEK_DIP, 300))

            # 快速划过露边热区（< 110ms）不误展开
            self.assertEqual(widget._step_edge_hover_state((1918, 320), now=3.0, fullscreen_active=False), "wait_expand")
            self.assertEqual(widget._step_edge_hover_state((1500, 320), now=3.05, fullscreen_active=False), "stay_collapsed")
            self.assertEqual(widget._edge_state, "collapsed")

            # 悬停满 110ms 后滑出回到展开位置，验证 _ensure_expanded_visuals_ui 调用时 _edge_state 已非 collapsed
            paint_states = []
            orig_ensure = widget._ensure_expanded_visuals_ui

            def _spy_ensure():
                paint_states.append((widget._edge_state, widget._layered_bitmap_active))
                return orig_ensure()

            widget._ensure_expanded_visuals_ui = _spy_ensure
            inv_before = form.invalidated
            self.assertEqual(widget._step_edge_hover_state((1918, 320), now=4.0, fullscreen_active=False), "wait_expand")
            res_exp = widget._step_edge_hover_state((1918, 320), now=4.0 + AUTO_HIDE_EXPAND_DELAY_MS / 1000.0, fullscreen_active=False)
            widget._ensure_expanded_visuals_ui = orig_ensure
            self.assertEqual(res_exp, "start_expand")
            self.assertEqual(widget._edge_state, "expanded")
            self.assertFalse(widget._layered_bitmap_active)
            self.assertTrue(all(st != "collapsed" and not bmp for st, bmp in paint_states))
            self.assertGreater(form.invalidated, inv_before)
            self.assertEqual((form.Location.X, form.Location.Y), (1920 - 232, 300))

            # 2. 拖动期间互斥暂停隐藏，释放后仅保存带标准边距的正常展开坐标，绝不覆盖为 0px 死贴边或缩回坐标
            cursor = SimpleNamespace(Position=_point(1920 - 100, 320))
            forms = SimpleNamespace(Cursor=cursor, MouseButtons=SimpleNamespace(Left="Left"))
            widget._bind_drag_events_ui(form, forms)
            widget._set_locked_ui(False)
            left = SimpleNamespace(Button="Left", Clicks=1)
            form.MouseDown.fire(left)
            self.assertTrue(widget._dragging)
            self.assertEqual(widget._step_edge_hover_state((10, 10), now=10.0, fullscreen_active=False), "noop")

            # 拖至底边附近（非左右 12px 内）释放：上下边不再触发贴边，自动解除贴边状态
            cursor.Position = _point(1050, 1040 - 30)
            form.Location = _point(1000, 1040 - 64 - 5)
            widget._drag_moved = True
            form.MouseUp.fire(left)
            self.assertFalse(widget._dragging)
            self.assertIsNone(widget._dock_edge)
            self.assertEqual(saved[-1], (1000, 1040 - 64 - fw.EDGE_MARGIN))
            self.assertEqual(dock_edges[-1], "")

            # 拖至左边 5px 内释放：临时展开在左边，但持久化为标准 16px 边距坐标 + dock_edge="left"
            cursor.Position = _point(50, 400)
            form.MouseDown.fire(left)
            form.Location = _point(5, 400)
            widget._drag_moved = True
            form.MouseUp.fire(left)
            self.assertEqual(widget._dock_edge, "left")
            self.assertEqual((form.Location.X, form.Location.Y), (0, 400))
            self.assertEqual(saved[-1], (fw.EDGE_MARGIN, 400))
            self.assertEqual(dock_edges[-1], "left")

            # 再次拖到屏幕中央（> 12px）释放：自动解除贴边状态并清空 dock_edge
            cursor.Position = _point(650, 420)
            form.MouseDown.fire(left)
            form.Location = _point(600, 400)
            widget._drag_moved = True
            form.MouseUp.fire(left)
            self.assertIsNone(widget._dock_edge)
            self.assertEqual(saved[-1], (600, 400))
            self.assertEqual(dock_edges[-1], "")

    def test_disabling_auto_hide_while_collapsed_restores_card_and_normal_position(self):
        import sys

        widget = DesktopFloatingWidget(
            lambda: None,
            lambda: (0, 0, 1920, 1040),
            lambda: 1.0,
            lambda x, y: None,
            lambda: None,
        )
        form = _FakeForm(x=1920 - AUTO_HIDE_PEEK_DIP, y=300, w=232, h=58)
        form.Handle = SimpleNamespace(ToInt64=lambda: 0)
        form.Size = SimpleNamespace(Width=232, Height=58)
        widget._form = form
        widget._auto_hide_edge = True
        widget._dock_edge = "right"
        widget._edge_state = "collapsed"
        widget._layered_bitmap_active = True
        widget._normal_pos = (1920 - 232 - fw.EDGE_MARGIN, 300)
        widget._expanded_pos = (1920 - 232, 300)
        widget._collapsed_pos = (1920 - AUTO_HIDE_PEEK_DIP, 300)
        widget._last_layout_sig = (232, 58, 1920 - 232 - fw.EDGE_MARGIN, 300, 1.0, "medium", 1)
        widget._last_style_sig = (True, True, 0.92, "medium", True)

        fake_winforms = SimpleNamespace(
            Form=lambda: form,
            ToolTip=MagicMock,
            Timer=MagicMock,
            MouseButtons=SimpleNamespace(Left="Left"),
            Cursor=SimpleNamespace(Position=_point(0, 0)),
        )
        fake_drawing = SimpleNamespace(Color=SimpleNamespace(FromArgb=lambda *a: a), Point=_point, Size=lambda w, h: SimpleNamespace(Width=w, Height=h))
        item = FloatingDeviceItem("m1", KIND_MOUSE, "VGN F2", 80, False, False, True, True, False, False)

        # 关闭 auto_hide_edge 时即使坐标配置未变，也必须立刻停止隐藏、切回完整绘制并移回正常 16px 边距坐标
        fcfg_off = FloatingWidgetConfig(
            enabled=True,
            topmost=True,
            opacity=92,
            size="medium",
            position_preset="custom",
            x=1920 - 232 - fw.EDGE_MARGIN,
            y=300,
            locked=True,
            auto_hide_edge=False,
            dock_edge="",
        )
        fake_sys = SimpleNamespace(Windows=SimpleNamespace(Forms=fake_winforms), Drawing=fake_drawing)
        sys_mods = {
            "System": fake_sys,
            "System.Windows": fake_sys.Windows,
            "System.Windows.Forms": fake_winforms,
            "System.Drawing": fake_drawing,
        }
        with patch.dict(sys.modules, sys_mods), \
             patch.object(widget, "_run_on_ui", side_effect=lambda fn: fn()), \
             patch.object(fw.ctypes.windll.user32, "IsWindowVisible", return_value=1), \
             patch.object(fw, "apply_non_activating_tool_style"), \
             patch.object(fw, "apply_window_rounded_corners"), \
             patch.object(fw, "set_layered_window_alpha"), \
             patch.object(fw, "set_window_topmost_noactivate"):
            inv_before = form.invalidated
            widget.sync(fcfg_off, None, "VGN F2", "dark", animations_enabled=True, items=[item])

        self.assertEqual(widget._edge_state, "expanded")
        self.assertIsNone(widget._dock_edge)
        self.assertFalse(widget._layered_bitmap_active)
        self.assertGreater(form.invalidated, inv_before)
        self.assertEqual((form.Location.X, form.Location.Y), (1920 - 232 - fw.EDGE_MARGIN, 300))

        # 若历史配置残留了 0px 死贴边坐标，关闭 auto_hide_edge 同步后也自动恢复到标准 16px 边距
        fcfg_flush = FloatingWidgetConfig(
            enabled=True,
            topmost=True,
            opacity=92,
            size="medium",
            position_preset="custom",
            x=1920 - 232,
            y=300,
            locked=True,
            auto_hide_edge=False,
            dock_edge="",
        )
        with patch.dict(sys.modules, sys_mods), \
             patch.object(widget, "_run_on_ui", side_effect=lambda fn: fn()), \
             patch.object(fw.ctypes.windll.user32, "IsWindowVisible", return_value=1), \
             patch.object(fw, "apply_non_activating_tool_style"), \
             patch.object(fw, "apply_window_rounded_corners"), \
             patch.object(fw, "set_layered_window_alpha"), \
             patch.object(fw, "set_window_topmost_noactivate"):
            widget.sync(fcfg_flush, None, "VGN F2", "dark", animations_enabled=True, items=[item])
        self.assertEqual((form.Location.X, form.Location.Y), (1920 - 232 - fw.EDGE_MARGIN, 300))

        # 若原为预设四角（bottom_right），即使之前临时处于缩回态，关闭后立即精准回到预设边距位置
        widget._edge_state = "collapsed"
        widget._dock_edge = "right"
        widget._layered_bitmap_active = True
        form.Location = _point(1920 - AUTO_HIDE_PEEK_DIP, 1040 - 58)
        fcfg_preset_off = FloatingWidgetConfig(
            enabled=True,
            topmost=True,
            opacity=92,
            size="medium",
            position_preset="bottom_right",
            locked=True,
            auto_hide_edge=False,
            dock_edge="",
        )
        with patch.dict(sys.modules, sys_mods), \
             patch.object(widget, "_run_on_ui", side_effect=lambda fn: fn()), \
             patch.object(fw.ctypes.windll.user32, "IsWindowVisible", return_value=1), \
             patch.object(fw, "apply_non_activating_tool_style"), \
             patch.object(fw, "apply_window_rounded_corners"), \
             patch.object(fw, "set_layered_window_alpha"), \
             patch.object(fw, "set_window_topmost_noactivate"):
            widget.sync(fcfg_preset_off, None, "VGN F2", "dark", animations_enabled=True, items=[item])
        self.assertEqual(widget._edge_state, "expanded")
        self.assertEqual((form.Location.X, form.Location.Y), (1920 - 232 - fw.EDGE_MARGIN, 1040 - 58 - fw.EDGE_MARGIN))

    def test_real_winforms_expand_collapse_expand_and_disable_paints_non_hollow(self):
        import sys
        import time
        if sys.platform != "win32":
            self.skipTest("仅在 Windows 上验证真实 WinForms 展开重绘")
        import clr

        clr.AddReference("System.Windows.Forms")
        clr.AddReference("System.Drawing")
        import System.Windows.Forms as WinForms

        wa = (0, 0, 1920, 1040)
        host = WinForms.Form()
        host.FormBorderStyle = getattr(WinForms.FormBorderStyle, "None")
        host.ShowInTaskbar = False
        host.Opacity = 0.0
        host.Show()
        widget = DesktopFloatingWidget(lambda: host, lambda: wa, lambda: 1.0, lambda x, y: None, lambda: None)
        items = [FloatingDeviceItem("m1", KIND_MOUSE, "VGN F2", 80, False, False, True, True, False, False)]
        try:
            fcfg = FloatingWidgetConfig(
                enabled=True,
                topmost=True,
                opacity=92,
                size="medium",
                position_preset="custom",
                x=1920 - 232 - 16,
                y=300,
                locked=True,
                auto_hide_edge=True,
                dock_edge="right",
            )
            widget.sync(fcfg, None, "VGN F2", "dark", animations_enabled=False, items=items)
            for _ in range(5):
                WinForms.Application.DoEvents()
            t0 = time.monotonic() + 10.0
            widget._step_edge_hover_state((100, 100), now=t0, fullscreen_active=False)
            widget._step_edge_hover_state((100, 100), now=t0 + 1.0, fullscreen_active=False)
            for _ in range(5):
                WinForms.Application.DoEvents()
            self.assertEqual(widget._edge_state, "collapsed")
            self.assertTrue(widget._layered_bitmap_active)

            # 移入热区滑出展开，必须清空裁剪区域并执行完整重绘
            widget._step_edge_hover_state((1917, 329), now=t0 + 2.0, fullscreen_active=False)
            widget._step_edge_hover_state((1917, 329), now=t0 + 2.5, fullscreen_active=False)
            for _ in range(5):
                WinForms.Application.DoEvents()
            self.assertEqual(widget._edge_state, "expanded")
            self.assertFalse(widget._layered_bitmap_active)
            self.assertEqual((widget._form.Location.X, widget._form.Location.Y), (1920 - widget._form.Width, 300))

            # 验证滑出展开后调用 DrawToBitmap 确实绘制了背景和设备文字/进度条（绝非空心透明）
            from System.Drawing import Bitmap

            bmp = Bitmap(widget._form.Width, widget._form.Height)
            try:
                widget._form.DrawToBitmap(bmp, widget._form.ClientRectangle)
                c = bmp.GetPixel(widget._form.Width // 2, widget._form.Height // 2)
                self.assertEqual((c.R, c.G, c.B), (43, 43, 43))
            finally:
                bmp.Dispose()
        finally:
            widget.close()
            for _ in range(5):
                WinForms.Application.DoEvents()
            host.Close()
            host.Dispose()

    def test_fullscreen_and_close_clean_up_edge_and_slide_timers(self):
        widget = DesktopFloatingWidget(
            lambda: None,
            lambda: (0, 0, 1920, 1040),
            lambda: 1.0,
            lambda x, y: None,
            lambda: None,
        )
        form = _FakeForm(x=1920 - 6, y=300, w=232, h=64)
        edge_tmr = _FakeTimer()
        slide_tmr = _FakeTimer()
        widget._form = form
        widget._edge_timer = edge_tmr
        widget._slide_timer = slide_tmr
        widget._edge_state = "collapsed"
        widget._dock_edge = "right"
        widget._expanded_pos = (1920 - 232, 300)
        widget._auto_hide_edge = True

        # 验证定时器清理与状态重置（无句柄泄漏）
        widget._stop_timers_ui()
        self.assertTrue(edge_tmr.stopped and edge_tmr.disposed)
        self.assertTrue(slide_tmr.stopped and slide_tmr.disposed)
        self.assertIsNone(widget._edge_timer)
        self.assertIsNone(widget._slide_timer)

    def test_enabling_auto_hide_and_startup_auto_dock_nearest_edge_without_overwriting_config(self):
        import sys

        wa = (0, 0, 1920, 1040)
        # 1. find_nearest_work_edge：仅在 left / right 中择近，上下位置按水平距离归左或右
        self.assertEqual(find_nearest_work_edge(1920 - 232 - 16, 1040 - 58 - 16, 232, 58, wa), "right")
        self.assertEqual(find_nearest_work_edge(16, 1040 - 58 - 16, 232, 58, wa), "left")
        self.assertEqual(find_nearest_work_edge(500, 60, 232, 58, wa), "left")
        self.assertEqual(find_nearest_work_edge(1200, 900, 232, 58, wa), "right")

        saved = []
        dock_edges = []
        widget = DesktopFloatingWidget(
            lambda: None,
            lambda: wa,
            lambda: 1.0,
            lambda x, y: saved.append((x, y)),
            lambda: None,
            on_dock_edge_changed=lambda edge: dock_edges.append(edge),
        )
        form = _FakeForm(x=1920 - 232 - fw.EDGE_MARGIN, y=1040 - 58 - fw.EDGE_MARGIN, w=232, h=58)
        form.Handle = SimpleNamespace(ToInt64=lambda: 0)
        form.Size = SimpleNamespace(Width=232, Height=58)
        widget._form = form
        fake_winforms = SimpleNamespace(
            Form=lambda: form,
            ToolTip=MagicMock,
            Timer=MagicMock,
            MouseButtons=SimpleNamespace(Left="Left"),
            Cursor=SimpleNamespace(Position=_point(0, 0)),
        )
        fake_drawing = SimpleNamespace(Color=SimpleNamespace(FromArgb=lambda *a: a), Point=_point, Size=lambda w, h: SimpleNamespace(Width=w, Height=h))
        fake_sys = SimpleNamespace(Windows=SimpleNamespace(Forms=fake_winforms), Drawing=fake_drawing)
        sys_mods = {
            "System": fake_sys,
            "System.Windows": fake_sys.Windows,
            "System.Windows.Forms": fake_winforms,
            "System.Drawing": fake_drawing,
        }
        item = FloatingDeviceItem("m1", KIND_MOUSE, "VGN F2", 80, False, False, True, True, False, False)

        # 2. 原先处于预设角落 bottom_right（带 16px 边距），运行中开启 auto_hide_edge=True 立即贴齐右边并可缩回
        fcfg_off = FloatingWidgetConfig(enabled=True, topmost=True, opacity=92, size="medium", position_preset="bottom_right", locked=True, auto_hide_edge=False)
        fcfg_on = FloatingWidgetConfig(enabled=True, topmost=True, opacity=92, size="medium", position_preset="bottom_right", locked=True, auto_hide_edge=True)

        with patch.dict(sys.modules, sys_mods), \
             patch.object(widget, "_run_on_ui", side_effect=lambda fn: fn()), \
             patch.object(fw.ctypes.windll.user32, "IsWindowVisible", return_value=1), \
             patch.object(fw.ctypes.windll.user32, "ShowWindow"), \
             patch.object(fw, "apply_non_activating_tool_style"), \
             patch.object(fw, "apply_window_rounded_corners"), \
             patch.object(fw, "set_layered_window_alpha"), \
             patch.object(fw, "set_window_topmost_noactivate"):
            widget.sync(fcfg_off, None, "VGN F2", "dark", animations_enabled=False, items=[item])
            self.assertEqual((form.Location.X, form.Location.Y), (1920 - 232 - 16, 1040 - 58 - 16))
            self.assertIsNone(widget._dock_edge)

            widget.sync(fcfg_on, None, "VGN F2", "dark", animations_enabled=False, items=[item])
            self.assertEqual(widget._dock_edge, "right")
            self.assertEqual((form.Location.X, form.Location.Y), (1920 - 232, 1040 - 58 - 16))
            # 严禁回写或覆盖 config.json 的预设坐标
            self.assertEqual(saved, [])
            self.assertEqual(dock_edges, [])

            # 鼠标不在悬浮窗上，350ms 后平滑缩回为边缘胶囊位置
            widget._step_edge_hover_state((200, 200), now=1.0, fullscreen_active=False)
            res = widget._step_edge_hover_state((200, 200), now=1.0 + AUTO_HIDE_COLLAPSE_DELAY_MS / 1000.0, fullscreen_active=False)
            self.assertEqual(res, "start_collapse")
            self.assertEqual(widget._edge_state, "collapsed")
            self.assertEqual((form.Location.X, form.Location.Y), (1920 - AUTO_HIDE_PEEK_DIP, 1040 - 58 - 16))

            # 取消勾选后立即弹回原本带 16px 边距的预设位置
            widget.sync(fcfg_off, None, "VGN F2", "dark", animations_enabled=False, items=[item])
            self.assertEqual(widget._edge_state, "expanded")
            self.assertIsNone(widget._dock_edge)
            self.assertEqual((form.Location.X, form.Location.Y), (1920 - 232 - 16, 1040 - 58 - 16))

        # 3. 首次启动（尚未可见）即已开启 auto_hide_edge=True 且带自定义坐标 (500, 60)（距左边更近，绝不贴顶）
        widget2 = DesktopFloatingWidget(lambda: None, lambda: wa, lambda: 1.0, lambda x, y: saved.append((x, y)), lambda: None)
        form2 = _FakeForm(x=0, y=0, w=232, h=58)
        form2.Handle = SimpleNamespace(ToInt64=lambda: 0)
        form2.Size = SimpleNamespace(Width=232, Height=58)
        widget2._form = form2
        fcfg_start = FloatingWidgetConfig(enabled=True, topmost=True, opacity=92, size="medium", position_preset="custom", x=500, y=60, locked=True, auto_hide_edge=True)
        with patch.dict(sys.modules, sys_mods), \
             patch.object(widget2, "_run_on_ui", side_effect=lambda fn: fn()), \
             patch.object(fw.ctypes.windll.user32, "IsWindowVisible", return_value=0), \
             patch.object(fw.ctypes.windll.user32, "ShowWindow"), \
             patch.object(fw, "apply_non_activating_tool_style"), \
             patch.object(fw, "apply_window_rounded_corners"), \
             patch.object(fw, "set_layered_window_alpha"), \
             patch.object(fw, "set_window_topmost_noactivate"):
            widget2.sync(fcfg_start, None, "VGN F2", "dark", animations_enabled=False, items=[item])
            self.assertEqual(widget2._dock_edge, "left")
            self.assertEqual((form2.Location.X, form2.Location.Y), (0, 60))
            self.assertEqual(saved, [])

            # 关闭开关后立刻回到原始 (500, 60)
            fcfg_start_off = FloatingWidgetConfig(enabled=True, topmost=True, opacity=92, size="medium", position_preset="custom", x=500, y=60, locked=True, auto_hide_edge=False)
            with patch.object(fw.ctypes.windll.user32, "IsWindowVisible", return_value=1):
                widget2.sync(fcfg_start_off, None, "VGN F2", "dark", animations_enabled=False, items=[item])
            self.assertEqual((form2.Location.X, form2.Location.Y), (500, 60))


if __name__ == "__main__":
    unittest.main()
