"""任务栏常显电量条专项单元测试：配置兼容、无电池框排版、自定义圆角头像、防遮挡退避、交互与全屏/重建自愈。"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))

import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battdock import app_config
from battdock.app_config import AppConfig, set_device_pref
from battdock import device_icons as di
from battdock import mouse_battery_app as mba
from battdock.providers.base import (
    DeviceBattery,
    KIND_EARBUDS,
    KIND_GAMEPAD,
    KIND_HEADSET,
    KIND_KEYBOARD,
    KIND_MOUSE,
    KIND_OTHER,
)
from battdock import taskbar_strip as ts
from battdock.taskbar_strip import (
    STRIP_BOLT_GAP_DIP,
    STRIP_BOLT_WIDTH_DIP,
    STRIP_CUSTOM_ICON_RADIUS_DIP,
    STRIP_ICON_DIP,
    STRIP_MAX_DEVICES,
    STRIP_SAFE_GAP_LEFT_DIP,
    STRIP_SAFE_GAP_RIGHT_DIP,
    SLIDE_ANIM_DURATION_SEC,
    SLIDE_ANIM_MIN_DELTA_PX,
    WATCHDOG_INTERVAL_SEC,
    TaskbarBatteryStrip,
    TaskbarCandidateWindow,
    TaskbarGeometry,
    TaskbarStripItem,
    WM_DISPLAYCHANGE,
    WM_DPICHANGED,
    WM_SETTINGCHANGE,
    WM_TASKBARCREATED,
    _strip_palette,
    _strip_value_rgb,
    build_taskbar_strip_items,
    compute_slide_animation_x,
    compute_strip_item_width_dip,
    compute_strip_logical_size,
    compute_taskbar_strip_placement,
    estimate_occupied_left_x,
    extract_third_party_taskbar_obstacles,
    render_strip_icon_pil,
    render_taskbar_strip_pil,
)


def _make_device(
    did: str,
    kind: str = KIND_MOUSE,
    percent: int | None = 85,
    *,
    name: str = "Test Device",
    brand: str = "VGN",
    connected: bool = True,
    online: bool = True,
    charging: bool = False,
    full: bool = False,
    asleep: bool = False,
    stale: bool = False,
    from_cache: bool = False,
) -> DeviceBattery:
    return DeviceBattery(
        device_id=did,
        name=name,
        brand=brand,
        kind=kind,
        percent=percent,
        connected=connected,
        online=online,
        charging=charging,
        full=full,
        asleep=asleep,
        stale=stale,
        from_cache=from_cache,
    )


def _make_geom(
    *,
    tb_rect: tuple[int, int, int, int] = (0, 1032, 1920, 1080),
    notify_rect: tuple[int, int, int, int] | None = (1680, 1032, 1920, 1080),
    occupied_left_x: int = 1150,
    right_anchor_x: int | None = None,
    scale: float = 1.0,
    is_win11: bool = True,
    taskbar_align: str = "center",
    is_horizontal: bool = True,
    is_visible: bool = True,
    occluded_by_fullscreen: bool = False,
    obstacles: tuple[tuple[int, int], ...] = (),
) -> TaskbarGeometry:
    if right_anchor_x is None:
        right_anchor_x = (notify_rect[0] - int(round(6 * scale))) if notify_rect else tb_rect[2]
    return TaskbarGeometry(
        taskbar_hwnd=0x1001,
        taskbar_rect=tb_rect,
        notify_rect=notify_rect,
        occupied_left_x=occupied_left_x,
        right_anchor_x=right_anchor_x,
        scale=scale,
        is_win11=is_win11,
        taskbar_align=taskbar_align,
        is_horizontal=is_horizontal,
        is_visible=is_visible,
        occluded_by_fullscreen=occluded_by_fullscreen,
        obstacles=obstacles,
    )


class TestTaskbarStripConfigAndUI(unittest.TestCase):
    """1. 配置向后兼容、外观设置开关与托盘兜底保留。"""

    def test_config_default_false_and_legacy_json_compatibility(self):
        self.assertFalse(AppConfig().taskbar_strip_enabled)

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            # 旧版配置文件中不包含 taskbar_strip_enabled 字段
            cfg_path.write_text(
                json.dumps({"theme": "dark", "tray_hover_popup_enabled": True}),
                encoding="utf-8",
            )
            with patch.object(app_config, "CONFIG_PATH", cfg_path), \
                 patch.object(app_config, "LEGACY_CONFIG_PATH", cfg_path):
                loaded = app_config.load_config()
                self.assertEqual(loaded.theme, "dark")
                self.assertFalse(loaded.taskbar_strip_enabled)

                loaded.taskbar_strip_enabled = True
                app_config.save_config(loaded)
                reloaded = app_config.load_config()
                self.assertTrue(reloaded.taskbar_strip_enabled)

    def test_appearance_settings_ui_switch_and_app_settings_toggle(self):
        html = (ROOT / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        appearance = html.split('id="page-appearance"', 1)[1].split("</section>", 1)[0]
        self.assertIn("任务栏常显电量条", appearance)
        self.assertIn('id="sw-taskbarStrip"', appearance)
        self.assertIn("toggleBool('taskbar_strip_enabled')", appearance)
        self.assertIn('setSw("sw-taskbarStrip", Boolean(cfg.taskbar_strip_enabled))', html)

        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)
        app._push_state_to_ui = MagicMock()
        app._update_tray_visual = MagicMock()
        app._sync_floating_widget = MagicMock()
        app._sync_taskbar_strip = MagicMock()

        with patch.object(mba, "save_config"):
            app.update_settings({"taskbar_strip_enabled": True})
        self.assertTrue(app.cfg.taskbar_strip_enabled)
        app._sync_taskbar_strip.assert_called_once()
        # 开启任务栏电量条绝不移除原有系统托盘图标刷新
        app._update_tray_visual.assert_called_once()

        app._sync_taskbar_strip.reset_mock()
        with patch.object(mba, "save_config"):
            app.update_settings({"taskbar_strip_enabled": False})
        self.assertFalse(app.cfg.taskbar_strip_enabled)
        app._sync_taskbar_strip.assert_called_once()


class TestTaskbarStripLayoutAndItems(unittest.TestCase):
    """2. 极简无电池框排版、最多 4 台排序、休眠保留电量不变灰与充电绿色闪电。"""

    def test_build_items_max_four_order_sleep_retained_and_low_battery(self):
        devs = [
            _make_device("m1", KIND_MOUSE, 85, name="VGN F2 Pro Max"),
            _make_device("k1", KIND_KEYBOARD, 18, name="AULA F99"),
            _make_device("h1", KIND_HEADSET, 96, name="Sony WH-1000XM4", charging=True),
            # 休眠保留上次有效电量：不应变灰
            _make_device(
                "m2",
                KIND_MOUSE,
                62,
                name="Logitech GPW",
                connected=True,
                online=False,
                asleep=True,
                stale=True,
                from_cache=True,
            ),
            # 第 5 台应被截断至前 4 台
            _make_device("e1", KIND_EARBUDS, 50, name="AirPods Pro"),
            # 断连设备应被过滤
            _make_device("off1", KIND_MOUSE, 40, connected=False, online=False),
        ]
        items = build_taskbar_strip_items(
            devs,
            custom_icons={"m1": "file:avatar.png"},
        )
        self.assertEqual(len(items), STRIP_MAX_DEVICES)
        self.assertEqual([it.device_id for it in items], ["m1", "k1", "h1", "m2"])
        self.assertEqual([it.value_text for it in items], ["85%", "18%", "96%", "62%"])
        self.assertEqual([it.show_bolt for it in items], [False, False, True, False])
        self.assertEqual(items[0].custom_icon, "file:avatar.png")

        # 18% 命中二级预警，62% 休眠保留电量保持正常色不变灰
        self.assertEqual(items[1].color_role, "tier2")
        self.assertTrue(items[3].retained_sleep)
        self.assertEqual(items[3].color_role, "normal")

        dark_pal = _strip_palette(light_taskbar=False)
        light_pal = _strip_palette(light_taskbar=True)
        self.assertEqual(_strip_value_rgb(items[1], dark_pal), dark_pal["tier2"])
        self.assertEqual(_strip_value_rgb(items[1], light_pal), light_pal["tier2"])
        self.assertEqual(_strip_value_rgb(items[3], dark_pal), dark_pal["text"])
        self.assertEqual(_strip_value_rgb(items[3], light_pal), light_pal["text"])

    def test_app_user_sort_order_and_hidden_filter(self):
        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)
        d1 = _make_device("dev:a", KIND_MOUSE, 80)
        d2 = _make_device("dev:b", KIND_KEYBOARD, 45)
        d3 = _make_device("dev:c", KIND_HEADSET, 90)
        app.devices = [d1, d2, d3]
        set_device_pref(app.cfg, "dev:c", {"order": 0})
        set_device_pref(app.cfg, "dev:a", {"order": 10})
        set_device_pref(app.cfg, "dev:b", {"hidden": True})

        items = app._build_taskbar_strip_items()
        self.assertEqual([it.device_id for it in items], ["dev:c", "dev:a"])

    def test_no_battery_frame_and_charging_green_bolt_pixels(self):
        src = (ROOT / "src" / "battdock" / "taskbar_strip.py").read_text(encoding="utf-8")
        # 绝不调用托盘电池外框绘制函数，全程采用每像素 Alpha 纯透明分层工具窗与纤细线框图标
        self.assertNotIn("draw_battery_icon", src)
        self.assertIn("apply_non_activating_tool_style(hwnd, layered=True)", src)
        self.assertIn("_apply_layered_bitmap_ui", src)
        self.assertIn("render_taskbar_icon_or_custom_pil", src)

        idle_item = TaskbarStripItem("d1", KIND_HEADSET, 96, False, False, False, False, "96%", False)
        chg_item = TaskbarStripItem("d1", KIND_HEADSET, 96, True, False, False, False, "96%", True)

        w_idle = compute_strip_item_width_dip(idle_item)
        w_chg = compute_strip_item_width_dip(chg_item)
        self.assertAlmostEqual(w_chg - w_idle, STRIP_BOLT_GAP_DIP + STRIP_BOLT_WIDTH_DIP, places=2)

        def _count_green_pixels(img: Image.Image) -> int:
            px = img.load()
            cnt = 0
            for y in range(img.height):
                for x in range(img.width):
                    r, g, b, a = px[x, y]
                    if a > 120 and g > r + 45 and g > b + 35:
                        cnt += 1
            return cnt

        img_idle = render_taskbar_strip_pil([idle_item], light_taskbar=False, scale=1.0)
        img_chg = render_taskbar_strip_pil([chg_item], light_taskbar=False, scale=1.0)
        try:
            self.assertEqual(_count_green_pixels(img_idle), 0)
            self.assertGreater(_count_green_pixels(img_chg), 10)
        finally:
            img_idle.close()
            img_chg.close()


class TestTaskbarStripIcons(unittest.TestCase):
    """3. 自定义圆角头像（原色 + 3～4px 圆角）与内置图标浅/深任务栏自适应渲染。"""

    def test_builtin_icon_adapts_light_and_dark_taskbar(self):
        dark_ic = render_strip_icon_pil(KIND_MOUSE, "", size=STRIP_ICON_DIP, light_taskbar=False, scale=1.0)
        light_ic = render_strip_icon_pil(KIND_MOUSE, "", size=STRIP_ICON_DIP, light_taskbar=True, scale=1.0)
        try:
            self.assertEqual(dark_ic.size, (16, 16))
            self.assertEqual(light_ic.size, (16, 16))

            def _avg_luma_opaque(im: Image.Image) -> float:
                px = im.load()
                vals = []
                for y in range(im.height):
                    for x in range(im.width):
                        r, g, b, a = px[x, y]
                        if a >= 200:
                            vals.append(0.299 * r + 0.587 * g + 0.114 * b)
                return sum(vals) / max(1, len(vals))

            self.assertGreater(_avg_luma_opaque(dark_ic), 200.0)
            self.assertLess(_avg_luma_opaque(light_ic), 70.0)
        finally:
            dark_ic.close()
            light_ic.close()

    def test_custom_avatar_preserves_original_color_and_soft_rounded_corners(self):
        self.assertGreaterEqual(STRIP_CUSTOM_ICON_RADIUS_DIP, 3.0)
        self.assertLessEqual(STRIP_CUSTOM_ICON_RADIUS_DIP, 4.0)

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            src_png = tdir / "avatar_src.png"
            # 鲜明蓝色自定义头像，验证在深/浅任务栏下均不被反色或单色化
            Image.new("RGBA", (64, 64), (35, 130, 235, 255)).save(src_png)
            saved_ref = di.save_custom_icon_image(str(src_png), icons_dir=tdir)

            for light_tb in (False, True):
                ic = render_strip_icon_pil(
                    KIND_MOUSE,
                    saved_ref,
                    size=STRIP_ICON_DIP,
                    light_taskbar=light_tb,
                    icons_dir=tdir,
                    scale=1.0,
                )
                try:
                    self.assertEqual(ic.size, (16, 16))
                    # 四角柔和圆角透明裁切
                    self.assertEqual(ic.getpixel((0, 0))[3], 0)
                    self.assertEqual(ic.getpixel((15, 0))[3], 0)
                    self.assertEqual(ic.getpixel((0, 15))[3], 0)
                    self.assertEqual(ic.getpixel((15, 15))[3], 0)
                    # 中心保持原色
                    cr, cg, cb, ca = ic.getpixel((8, 8))
                    self.assertEqual(ca, 255)
                    self.assertLess(cr, 60)
                    self.assertGreater(cb, 210)
                finally:
                    ic.close()

            # 完整渲染含自定义头像 + 内置图标的任务栏条不抛异常
            items = [
                TaskbarStripItem("m1", KIND_MOUSE, 85, False, False, False, False, "85%", False, custom_icon=saved_ref),
                TaskbarStripItem("k1", KIND_KEYBOARD, 18, False, False, False, False, "18%", False, low_tier="tier2", color_role="tier2"),
            ]
            strip_img = render_taskbar_strip_pil(items, light_taskbar=True, scale=1.5, icons_dir=tdir)
            try:
                self.assertGreater(strip_img.width, 120)
                self.assertGreaterEqual(strip_img.height, 40)
            finally:
                strip_img.close()


class TestTaskbarStripAnchoringAndAntiOverlap(unittest.TestCase):
    """4. Win10/11 锚定、动态缩减与空间不足安全退避（绝不遮挡任务栏应用按钮）。"""

    def test_win11_center_left_and_win10_classic_anchoring(self):
        items = build_taskbar_strip_items([
            _make_device("m1", KIND_MOUSE, 85),
            _make_device("k1", KIND_KEYBOARD, 18),
            _make_device("h1", KIND_HEADSET, 96, charging=True),
        ])
        tb = (0, 1032, 1920, 1080)
        notify = (1680, 1032, 1920, 1080)

        # Win11 居中任务栏
        occ_center = estimate_occupied_left_x(
            tb, notify, scale=1.0, is_win11=True, taskbar_align="center", app_button_count=6
        )
        # Win11 居左任务栏
        occ_left = estimate_occupied_left_x(
            tb, notify, scale=1.0, is_win11=True, taskbar_align="left", app_button_count=6
        )
        # Win10 经典任务栏（合并图标）
        occ_win10 = estimate_occupied_left_x(
            tb, notify, scale=1.0, is_win11=False, taskbar_align="left", left_controls_right=320, app_button_count=5
        )
        # Win10 不合并宽按钮占用更宽
        occ_win10_wide = estimate_occupied_left_x(
            tb, notify, scale=1.0, is_win11=False, taskbar_align="left", left_controls_right=320, app_button_count=5, taskbar_glom_level=2
        )
        self.assertGreater(occ_win10_wide, occ_win10)

        for occ, win11, align in (
            (occ_center, True, "center"),
            (occ_left, True, "left"),
            (occ_win10, False, "left"),
        ):
            geom = _make_geom(tb_rect=tb, notify_rect=notify, occupied_left_x=occ, is_win11=win11, taskbar_align=align)
            pl = compute_taskbar_strip_placement(items, geom, enabled=True)
            self.assertTrue(pl.visible)
            self.assertEqual(len(pl.visible_items), 3)
            assert pl.rect is not None
            x, y, w, h = pl.rect
            # 紧靠 TrayNotifyWnd 左侧且绝不越界覆盖左侧应用按钮
            self.assertLessEqual(x + w, geom.right_anchor_x)
            self.assertGreaterEqual(x, geom.occupied_left_x + STRIP_SAFE_GAP_LEFT_DIP)
            self.assertGreaterEqual(y, tb[1])
            self.assertLessEqual(y + h, tb[3])

    def test_dynamic_shrinking_and_fallback_hide_when_space_tight(self):
        items = build_taskbar_strip_items([
            _make_device("d1", KIND_MOUSE, 85),
            _make_device("d2", KIND_KEYBOARD, 18),
            _make_device("d3", KIND_HEADSET, 96, charging=True),
            _make_device("d4", KIND_EARBUDS, 72),
        ])
        w1, _ = compute_strip_logical_size(items[:1])
        w2, _ = compute_strip_logical_size(items[:2])
        w3, _ = compute_strip_logical_size(items[:3])
        w4, _ = compute_strip_logical_size(items[:4])
        self.assertLess(w1, w2)
        self.assertLess(w2, w3)
        self.assertLess(w3, w4)

        right_anchor = 1674
        for expected_count, avail in (
            (4, w4 + 20),
            (3, w3 + 2),
            (2, w2 + 2),
            (1, w1 + 2),
        ):
            occ = right_anchor - STRIP_SAFE_GAP_LEFT_DIP - avail
            geom = _make_geom(occupied_left_x=occ, right_anchor_x=right_anchor)
            pl = compute_taskbar_strip_placement(items, geom, enabled=True)
            self.assertTrue(pl.visible)
            self.assertEqual(len(pl.visible_items), expected_count)
            self.assertEqual([it.device_id for it in pl.visible_items], [it.device_id for it in items[:expected_count]])
            assert pl.rect is not None
            self.assertGreaterEqual(pl.rect[0], occ + STRIP_SAFE_GAP_LEFT_DIP)
            self.assertLessEqual(pl.rect[0] + pl.rect[2], right_anchor)

        # 空间连 1 台都不足时，安全隐藏由托盘兜底
        tiny_occ = right_anchor - STRIP_SAFE_GAP_LEFT_DIP - (w1 - 10)
        geom_tiny = _make_geom(occupied_left_x=tiny_occ, right_anchor_x=right_anchor)
        pl_tiny = compute_taskbar_strip_placement(items, geom_tiny, enabled=True)
        self.assertFalse(pl_tiny.visible)
        self.assertEqual(pl_tiny.reason, "insufficient_space")
        self.assertEqual(pl_tiny.visible_items, ())

        # 垂直任务栏安全隐藏
        geom_vert = _make_geom(tb_rect=(0, 0, 62, 1080), notify_rect=(0, 900, 62, 1080), is_horizontal=False)
        pl_vert = compute_taskbar_strip_placement(items, geom_vert, enabled=True)
        self.assertFalse(pl_vert.visible)
        self.assertEqual(pl_vert.reason, "vertical_taskbar")


class TestTaskbarStripLifecycleAndSelfHealing(unittest.TestCase):
    """5. 全屏避让、悬停/左右键联动、系统消息自愈重挂与退出零句柄泄漏。"""

    def test_fullscreen_hide_restore_and_system_message_self_healing(self):
        items = build_taskbar_strip_items([_make_device("m1", KIND_MOUSE, 85)])
        fullscreen_flag = [False]
        geom_state = [_make_geom()]
        applied_rects: list[tuple[int, int, int, int]] = []
        hide_calls: list[int] = []

        strip = TaskbarBatteryStrip(
            get_native_host=lambda: None,
            get_items_snapshot=lambda: items,
            is_enabled=lambda: True,
            query_geometry=lambda: geom_state[0],
            detect_light_taskbar=lambda: False,
            check_fullscreen=lambda: fullscreen_flag[0],
        )
        # 桩替换 WinForms UI 调用以便在无桌面会话的单测中完整验证状态机
        strip._run_on_ui = lambda fn: (fn(), True)[1]
        strip._apply_on_ui = lambda **kw: (
            applied_rects.append(kw["placement"].rect),
            setattr(strip, "_visible_logical", True),
            setattr(strip, "_strip_rect", kw["placement"].rect),
        )
        strip._hide_on_ui = lambda: (
            hide_calls.append(1),
            setattr(strip, "_visible_logical", False),
            setattr(strip, "_strip_rect", None),
        )
        try:
            pl1 = strip.sync()
            self.assertIsNotNone(pl1)
            self.assertTrue(pl1.visible)
            self.assertEqual(len(applied_rects), 1)

            # 进入 Direct3D 独占全屏自动隐藏
            fullscreen_flag[0] = True
            pl_fs = strip.sync()
            self.assertFalse(pl_fs.visible)
            self.assertEqual(pl_fs.reason, "fullscreen")
            self.assertEqual(len(hide_calls), 1)

            # 退出全屏自动恢复显示
            fullscreen_flag[0] = False
            pl_back = strip.sync()
            self.assertTrue(pl_back.visible)
            self.assertEqual(len(applied_rects), 2)

            # 全屏无边框窗口遮挡任务栏同样自动隐藏
            geom_state[0] = _make_geom(occluded_by_fullscreen=True)
            pl_occ = strip.sync()
            self.assertFalse(pl_occ.visible)
            self.assertEqual(pl_occ.reason, "fullscreen")
            geom_state[0] = _make_geom(occluded_by_fullscreen=False)

            # 响应 WM_DISPLAYCHANGE / WM_DPICHANGED / WM_SETTINGCHANGE / WM_TASKBARCREATED 自愈重挂
            with patch.object(ts, "REANCHOR_RETRY_DELAYS_SEC", (0.05,)):
                self.assertTrue(strip.handle_window_message(WM_DISPLAYCHANGE))
                self.assertTrue(strip.handle_window_message(WM_DPICHANGED))
                self.assertTrue(strip.handle_window_message(WM_SETTINGCHANGE))
                if WM_TASKBARCREATED:
                    self.assertTrue(strip.handle_window_message(WM_TASKBARCREATED))
                    self.assertEqual(len(strip._reanchor_timers), 1)
                self.assertFalse(strip.handle_window_message(0x9999))

            snap = strip.get_health_snapshot()
            self.assertGreaterEqual(snap["reanchor_count"], 3)
        finally:
            strip.close()

    def test_interactions_hover_popup_and_zero_handle_leak_on_close(self):
        left_ev = threading.Event()
        right_ev = threading.Event()
        inter_calls: list[int] = []
        hover_calls: list[tuple[tuple[int, int], tuple[int, int, int, int] | None]] = []
        menu_open = [False]

        strip = TaskbarBatteryStrip(
            get_native_host=lambda: None,
            get_items_snapshot=lambda: [],
            is_enabled=lambda: True,
            is_menu_open=lambda: menu_open[0],
            on_left_click=left_ev.set,
            on_right_click=right_ev.set,
            on_hover_move=lambda pos, rect: hover_calls.append((pos, rect)),
            on_interaction_start=lambda: inter_calls.append(1),
        )
        strip._strip_rect = (1400, 1041, 1660, 1071)

        # 悬停正常联动 TrayHoverPopup 并传入电量条锚定矩形
        strip._handle_mouse_hover()
        self.assertEqual(len(hover_calls), 1)
        self.assertEqual(hover_calls[0][1], (1400, 1041, 1660, 1071))

        # 右键菜单打开期间抑制悬停联动
        menu_open[0] = True
        strip._handle_mouse_hover()
        self.assertEqual(len(hover_calls), 1)
        menu_open[0] = False

        # 左键唤出主窗口、右键弹出与托盘一致快捷菜单，均先收起悬停浮层
        strip._handle_left_click()
        strip._handle_right_click()
        self.assertTrue(left_ev.wait(timeout=1.5))
        self.assertTrue(right_ev.wait(timeout=1.5))
        self.assertEqual(len(inter_calls), 2)

        # 注入伪造 WinForms Form 与 GDI 字体/位图缓存，验证 close() 全部释放零句柄泄漏
        fake_form = MagicMock()
        fake_form.IsDisposed = False
        fake_font = MagicMock()
        fake_bmp = MagicMock()
        strip._form = fake_form
        strip._hwnd = 0x55AA
        strip._font_cache[12] = fake_font
        strip._icon_cache[("mouse", "", 16, False, False)] = fake_bmp
        strip._watchdog_timer = threading.Timer(60.0, lambda: None)
        strip._watchdog_timer.daemon = True
        strip._watchdog_timer.start()

        with patch.object(ts, "set_window_topmost_noactivate") as mock_topmost:
            strip.close()

        mock_topmost.assert_called_once_with(0x55AA, False, show=False)
        fake_form.Close.assert_called_once()
        fake_form.Dispose.assert_called_once()
        fake_font.Dispose.assert_called_once()
        fake_bmp.Dispose.assert_called_once()
        self.assertEqual(len(strip._font_cache), 0)
        self.assertEqual(len(strip._icon_cache), 0)
        self.assertIsNone(strip._form)
        self.assertEqual(strip._hwnd, 0)
        self.assertIsNone(strip._watchdog_timer)
        self.assertFalse(strip.get_health_snapshot()["handle_alive"])


class TestV310FinalPolishFourItems(unittest.TestCase):
    """6. 第 3 阶段收官 4 项精修专项验收：1.5px 线框/纯透明、托盘互斥兜底、充电清退避与蓝牙插电过滤。"""

    def test_unified_solid_icons_bold_text_and_smooth_transparent_hover_surface(self):
        # 1) 6 大精致修长实心单色图标全端一致（深色纯白 #FFFFFF，浅色深炭黑 #1B1B1B）
        dark_pal = _strip_palette(light_taskbar=False)
        light_pal = _strip_palette(light_taskbar=True)
        self.assertEqual(dark_pal["icon"], (255, 255, 255))
        self.assertEqual(dark_pal["text"], (255, 255, 255))
        self.assertEqual(light_pal["icon"], (27, 27, 27))
        self.assertEqual(light_pal["text"], (27, 27, 27))

        for kind in ("mouse", "keyboard", "headset", "earbuds", "gamepad", "speaker"):
            svg = di.get_device_svg(kind, size=16)
            self.assertIn('fill="currentColor"', svg)
            ic_dark = render_strip_icon_pil(kind, "", size=16, light_taskbar=False, scale=1.0)
            ic_light = render_strip_icon_pil(kind, "", size=16, light_taskbar=True, scale=1.0)
            ref_dark = di.render_device_icon_pil(kind, size=16, is_dark=True, color=(255, 255, 255, 255))
            try:
                self.assertEqual(ic_dark.size, (16, 16))
                self.assertEqual(ic_light.size, (16, 16))
                # 任务栏实心图标与主界面/悬浮窗完全同源一致
                self.assertEqual(ic_dark.tobytes(), ref_dark.tobytes())
                px_d = ic_dark.load()
                solid_cnt = sum(1 for y in range(16) for x in range(16) if px_d[x, y][3] >= 200)
                self.assertGreaterEqual(solid_cnt, 40, f"{kind} 应为清晰饱满的实心单色图标")
            finally:
                ic_dark.close()
                ic_light.close()
                ref_dark.close()

        # 2) 平时纯透明无厚重灰底框，悬停时 4x 超采样平滑浮现极淡原生悬停微底色
        item = TaskbarStripItem("m1", KIND_MOUSE, 95, True, False, False, False, "95%", True)
        im_idle = render_taskbar_strip_pil([item], light_taskbar=False, scale=1.0, hovered=False)
        im_hover_dark = render_taskbar_strip_pil([item], light_taskbar=False, scale=1.0, hovered=True)
        im_hover_light = render_taskbar_strip_pil([item], light_taskbar=True, scale=1.0, hovered=True)
        try:
            self.assertLessEqual(im_idle.getpixel((2, 2))[3], 1)
            self.assertGreaterEqual(im_hover_dark.getpixel((5, 5))[3], 15)
            self.assertLessEqual(im_hover_dark.getpixel((5, 5))[3], 40)
            self.assertGreaterEqual(im_hover_light.getpixel((5, 5))[3], 10)
            self.assertLessEqual(im_hover_light.getpixel((5, 5))[3], 35)
            # 圆角外角平滑透明过渡（绝无直角/硬边残留）
            self.assertLess(im_hover_dark.getpixel((0, 0))[3], im_hover_dark.getpixel((5, 5))[3])
        finally:
            im_idle.close()
            im_hover_dark.close()
            im_hover_light.close()

    def test_zorder_recovery_after_clicking_tray_chevron(self):
        # 守护间隔已提速至 150~200ms 区间，且 Shell_TrayWnd / ^ 托盘折叠窗绝不抑制 Z-Order 恢复
        self.assertGreaterEqual(ts.WATCHDOG_INTERVAL_SEC, 0.15)
        self.assertLessEqual(ts.WATCHDOG_INTERVAL_SEC, 0.20)
        self.assertNotIn("Shell_TrayWnd", ts._SYSTEM_FLYOUT_CLASSES)
        self.assertNotIn("NotifyIconOverflowWindow", ts._SYSTEM_FLYOUT_CLASSES)

        fs_flag = [False]
        strip = TaskbarBatteryStrip(
            get_native_host=lambda: None,
            get_items_snapshot=lambda: [],
            is_enabled=lambda: True,
            check_fullscreen=lambda: fs_flag[0],
        )
        strip._visible_logical = True
        strip._hwnd = 0x2222
        strip._taskbar_hwnd = 0x1001

        try:
            # 模拟点击 ^ 箭头后电量条掉到 Shell_TrayWnd 下方 -> 立即无激活浮回 HWND_TOPMOST
            with patch.object(ts, "is_hwnd_above_target", return_value=False), \
                 patch.object(ts, "is_system_flyout_foreground", return_value=False), \
                 patch.object(ts, "set_window_topmost_noactivate", return_value=True) as mock_top:
                recovered = strip.ensure_above_taskbar()
            self.assertTrue(recovered)
            mock_top.assert_called_once_with(0x2222, True, show=False)
            self.assertEqual(strip._zorder_recovery_count, 1)

            # 全屏游戏态绝不强行置顶
            fs_flag[0] = True
            strip.sync = MagicMock()
            with patch.object(ts, "is_hwnd_above_target", return_value=False), \
                 patch.object(ts, "set_window_topmost_noactivate", return_value=True) as mock_top_fs:
                self.assertFalse(strip.ensure_above_taskbar())
            mock_top_fs.assert_not_called()
            strip.sync.assert_called_once()
        finally:
            strip.close()

    def test_vgn_idle_sleep_no_false_failure_and_all_surfaces_retain_battery(self):
        from battdock.floating_widget import FloatingDeviceItem
        from battdock.tray_hover_popup import build_tray_hover_rows
        from battdock.vgn_battery import VgnBatteryReader

        snap = [{
            "vendor_id": 0x3554, "product_id": 0xFB3E, "usage_page": 0xFF02, "usage": 0x0002,
            "interface_number": 1, "path": b"vgn-24g", "product_string": "VGN DragonFly F2 Pro Max",
        }]
        reader = VgnBatteryReader()
        ok_stats = {"ok": True, "duration_ms": 6.0, "timeouts": 0, "retries": 0, "io_error": False, "skipped_backoff": False}
        timeout_stats = {"ok": False, "duration_ms": 18.0, "timeouts": 1, "retries": 1, "io_error": False, "skipped_backoff": False}
        # 构造合法 17 字节 VGN 95% 未充电帧（Byte[6]=95, Byte[7]=0 未充电, Byte[8..9]=4000mV, 校验和 0x55）
        frame = bytearray(17)
        frame[0] = 0x08
        frame[1] = 0x04
        frame[6] = 95
        frame[7] = 0x00
        frame[8] = 0x0F
        frame[9] = 0xA0
        frame[16] = (0x55 - sum(frame[:16])) & 0xFF

        with patch("battdock.vgn_battery._safe_report_lengths", return_value=(17, 17, 0)):
            with patch.object(reader, "_query_once", return_value=(bytes(frame), ok_stats)):
                r1 = reader.read(hid_snapshot=snap, force=True)
            self.assertEqual((r1.online, r1.percent, r1.charging), (True, 95, False))

            # 鼠标静止不到 1 分钟首次无应答：2.4G 接收器仍在线，归类为正常「休眠中」并保留 95%，不再误报「读取失败」
            with patch.object(reader, "_query_once", return_value=(None, timeout_stats)):
                r2 = reader.read(hid_snapshot=snap, force=True)
            self.assertTrue(r2.connected)
            self.assertTrue(r2.asleep)
            self.assertEqual(r2.status_detail, "休眠中")
            self.assertEqual(r2.percent, 95)

        # 统一全端保底展示语义：无论休眠还是偶发单次超时（asleep=False, stale=True），四端均保留 95% 与对应颜色
        transient_fail = _make_device(
            "vgn:3554:fb3e", KIND_MOUSE, 95,
            name="VGN Dragonfly F2 Pro Max", connected=True, online=False,
            asleep=False, stale=True, from_cache=True,
        )
        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)
        app.devices = [transient_fail]

        # 1) 主界面
        main_item, = app._sorted_devices()
        self.assertEqual(main_item["live_percent"], 95)
        self.assertEqual(main_item["alert_level"], "normal")
        self.assertTrue(main_item["retained_battery"])
        # 2) 任务栏常显电量条
        strip_item, = build_taskbar_strip_items([transient_fail])
        self.assertEqual((strip_item.value_text, strip_item.color_role), ("95%", "normal"))
        # 3) 桌面悬浮窗
        flt_item, = app._build_floating_device_items(app_config.get_floating_config(app.cfg))
        self.assertEqual(flt_item.value_text, "95%")
        self.assertFalse(flt_item.is_inactive)
        # 4) 悬停浮层
        hover_row, = build_tray_hover_rows([transient_fail])
        self.assertEqual((hover_row.value_text, hover_row.percent), ("95%", 95))
        # 5) 缓存/超时数据仍绝不触发低电量弹窗提醒
        low_stale = _make_device("vgn:low", KIND_MOUSE, 8, connected=True, online=False, stale=True, from_cache=True)
        self.assertEqual(mba.evaluate_tiered_alerts([low_stale], app.cfg, {}), [])

        # 仅在真正拔出断连或从未读到电量时才显示 —
        unplugged = _make_device("vgn:off", KIND_MOUSE, 95, connected=False, online=False, stale=True)
        never_read = _make_device("vgn:unk", KIND_MOUSE, None, connected=True, online=False, stale=True)
        app.devices = [unplugged, never_read]
        s_off, s_unk = app._sorted_devices()
        self.assertIsNone(s_off["live_percent"])
        self.assertIsNone(s_unk["live_percent"])
        self.assertEqual(build_taskbar_strip_items([unplugged]), [])
        self.assertEqual(build_taskbar_strip_items([never_read])[0].value_text, "—")
        flt_unk = FloatingDeviceItem("vgn:unk", KIND_MOUSE, "VGN", None, False, False, True, False, False, True)
        self.assertEqual(flt_unk.value_text, "—")

    def test_tray_icon_auto_hides_when_strip_active_and_restores_on_fallback_or_disable(self):
        from battdock.tray_icon import NIM_ADD, NIM_DELETE, TrayIconController

        notify_ops: list[int] = []
        tray = TrayIconController(
            name="BattDock",
            initial_icon=Image.new("RGBA", (16, 16), (255, 255, 255, 255)),
            title="",
            menu_entries=[],
            _notify_api=lambda msg, _nid: (notify_ops.append(int(msg)), True)[1],
            _icon_factory=lambda _im: 101,
            _icon_destroyer=lambda _h: None,
        )
        tray._hwnd = 0x1111
        tray._running = True
        tray._hicon = 101
        tray._registered = True
        tray._visible = True

        with patch.object(mba, "load_config", return_value=AppConfig(taskbar_strip_enabled=True)):
            app = mba.MouseBatteryApp(start_hidden=True)
        app._tray = tray
        app.devices = [_make_device("m1", KIND_MOUSE, 85)]
        geom_box = [_make_geom()]
        app.taskbar_strip._query_geometry = lambda: geom_box[0]
        app.taskbar_strip._check_fullscreen = lambda: False
        app.taskbar_strip._detect_light_taskbar = lambda: False
        app.taskbar_strip._run_on_ui = lambda fn: True

        try:
            # 1) 开启且任务栏空间充足 -> 电量条可见，严格隐藏重复系统托盘图标
            app._sync_taskbar_strip()
            self.assertTrue(tray.is_suppressed())
            self.assertFalse(tray.get_health_snapshot()["visible"])
            self.assertIn(NIM_DELETE, notify_ops)

            # 2) 全屏/空间不足导致电量条避让隐藏 -> 托盘图标仍保持严格抑制，绝不中途冒出双重入口
            notify_ops.clear()
            geom_box[0] = _make_geom(occupied_left_x=1660, right_anchor_x=1674)
            app._sync_taskbar_strip()
            self.assertTrue(tray.is_suppressed())
            self.assertFalse(tray.get_health_snapshot()["visible"])
            self.assertNotIn(NIM_ADD, notify_ops)

            # 3) 空间恢复 -> 电量条重现且托盘依然严格抑制；仅关闭开关后 -> 立即恢复托盘图标
            geom_box[0] = _make_geom(occupied_left_x=1000, right_anchor_x=1674)
            app._sync_taskbar_strip()
            self.assertTrue(tray.is_suppressed())

            app.cfg.taskbar_strip_enabled = False
            app._sync_taskbar_strip()
            self.assertFalse(tray.is_suppressed())
            self.assertTrue(tray.get_health_snapshot()["visible"])
        finally:
            app.taskbar_strip.close()

    def test_usb_charge_resets_sleep_backoff_immediately_and_max_backoff_capped_45s(self):
        from battdock.providers.manager import DeviceManager
        from battdock.providers.vgn_provider import VgnCompxProvider
        from battdock.vgn_battery import VgnBatteryReader, _VgnDeviceState

        # 休眠态最大退避探测上限缩短至 45s（绝不再是 180s）
        self.assertLessEqual(max(VgnBatteryReader.SLEEP_BACKOFF_STEPS_SEC), 45.0)
        self.assertEqual(VgnBatteryReader.SLEEP_BACKOFF_STEPS_SEC[-1], 45.0)

        vgn_prov = VgnCompxProvider()
        vgn_prov._vgn_reader._device_states["vgn:3554:fb3e"] = _VgnDeviceState(
            consecutive_misses=5,
            last_query_mono=12345.0,
        )
        mgr = DeviceManager(providers=[vgn_prov])
        mgr.reset_all_sleep_backoffs("device_change")
        self.assertEqual(vgn_prov._vgn_reader._device_states["vgn:3554:fb3e"].last_query_mono, 0.0)

        # 验证 MouseBatteryApp 收到硬件插拔回调会立即调用 reset_all_sleep_backoffs
        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)
        app.cfg.auto_monitor = False
        with patch.object(app.manager, "reset_all_sleep_backoffs") as mock_reset, \
             patch.object(app.manager, "mark_hid_dirty"):
            app._on_hardware_device_change(fast=True)
        mock_reset.assert_called_once_with("interface_change")

    def test_plugged_in_bluetooth_speaker_without_battery_filtered_from_main_but_in_manual(self):
        from battdock.providers import bluetooth_provider as bt

        xiaoai_nodes = [
            {
                "instance_id": r"BTHENUM\{0000110B-0000-1000-8000-00805F9B34FB}_LOCALMFG&0002\7&1234&0&112233445566_C00000000",
                "name": "小爱音箱 Play",
                "is_connected": True,
                "battery": None,
            },
            {
                "instance_id": r"BTHENUM\DEV_112233445566",
                "name": "小爱音箱 Play",
                "is_connected": True,
                "battery": None,
            },
        ]
        # 默认主列表过滤从未读到过电量的插电音箱
        self.assertEqual(bt.aggregate_bluetooth_pnp_nodes(xiaoai_nodes), [])

        # 手动识别候选（include_unsupported=True）中保留
        manual_candidates = bt.aggregate_bluetooth_pnp_nodes(xiaoai_nodes, include_unsupported=True)
        self.assertEqual(len(manual_candidates), 1)
        self.assertEqual(manual_candidates[0].name, "小爱音箱 Play")
        self.assertEqual(manual_candidates[0].kind, "speaker")

        # BluetoothBatteryProvider.poll() 不将从未读到电量的插电音箱放入主列表
        prov = bt.BluetoothBatteryProvider()
        prov._ble_init_attempted = True
        with patch.object(bt, "query_windows_bluetooth_pnp_batteries", return_value=manual_candidates):
            self.assertEqual(prov.poll([]), [])

    def test_instant_toggle_handoff_no_gap_and_fast_snap_reanchor(self):
        # 1) 关闭电量条时先同步恢复系统托盘（_notify_visibility(False)），再隐藏电量条窗体，消除空白空档
        events: list[str] = []
        enabled = [True]
        strip = TaskbarBatteryStrip(
            get_native_host=lambda: None,
            get_items_snapshot=lambda: [TaskbarStripItem("m1", KIND_MOUSE, 95, True, False, False, False, "95%", True)],
            is_enabled=lambda: enabled[0],
            on_visibility_changed=lambda vis: events.append(f"vis:{vis}"),
            query_geometry=lambda: _make_geom(occupied_left_x=900, right_anchor_x=1680),
            detect_light_taskbar=lambda: False,
            check_fullscreen=lambda: False,
        )
        strip._run_on_ui = lambda fn: (events.append(f"ui:{getattr(fn, '__name__', 'lambda')}"), True)[1]
        try:
            # 开启时显示并自动安排短脉冲秒回填定时器（<=0.5s）
            pl_on = strip.sync()
            self.assertTrue(pl_on.visible)
            self.assertEqual(events[-1], "vis:True")
            self.assertGreaterEqual(len(strip._snap_timers), 1)
            self.assertTrue(all(d <= 0.5 for d in ts.FAST_SNAP_DELAYS_SEC))

            # 关闭时：必须先恢复托盘（vis:False），后执行隐藏（ui:_hide_on_ui）
            events.clear()
            strip._visible_logical = True
            enabled[0] = False
            strip.sync()
            self.assertIn("vis:False", events)
            self.assertIn("ui:_hide_on_ui", events)
            self.assertLess(events.index("vis:False"), events.index("ui:_hide_on_ui"))
            self.assertEqual(len(strip._snap_timers), 0)
        finally:
            strip.close()

    def test_third_party_taskbar_widget_obstacle_avoidance(self):
        items = [
            TaskbarStripItem("h1", KIND_HEADSET, 60, False, False, False, False, "60%", False),
            TaskbarStripItem("k1", KIND_KEYBOARD, 100, False, False, False, False, "100%", False),
            TaskbarStripItem("g1", KIND_GAMEPAD, 100, False, False, False, False, "100%", False),
            TaskbarStripItem("m1", KIND_MOUSE, 94, False, False, False, False, "94%", False),
        ]

        # 场景 1：Win10 通知区左侧存在 QQ 音乐任务栏模式 (1220..1670) -> 电量条整体避让到其左侧，绝不重叠
        geom_qq = _make_geom(
            is_win11=False,
            taskbar_align="left",
            occupied_left_x=520,
            right_anchor_x=1674,
            obstacles=((1220, 1670),),
        )
        pl_qq = compute_taskbar_strip_placement(items, geom_qq)
        self.assertTrue(pl_qq.visible)
        self.assertEqual(len(pl_qq.visible_items), 4)
        self.assertIsNotNone(pl_qq.rect)
        x, _y, w, _h = pl_qq.rect
        self.assertLessEqual(x + w, 1220 - ts.STRIP_SAFE_GAP_RIGHT_DIP)
        self.assertGreaterEqual(x, 520 + ts.STRIP_SAFE_GAP_LEFT_DIP)

        # 场景 2：左侧应用按钮 + 右侧音乐任务栏模式夹击，剩余仅够 2 台 -> 自动缩减且零重叠
        geom_tight = _make_geom(
            is_win11=False,
            taskbar_align="left",
            occupied_left_x=1040,
            right_anchor_x=1674,
            obstacles=((1220, 1670),),
        )
        pl_tight = compute_taskbar_strip_placement(items, geom_tight)
        self.assertTrue(pl_tight.visible)
        self.assertLess(len(pl_tight.visible_items), 4)
        self.assertGreaterEqual(len(pl_tight.visible_items), 1)
        tx, _ty, tw, _th = pl_tight.rect
        self.assertLessEqual(tx + tw, 1220 - ts.STRIP_SAFE_GAP_RIGHT_DIP)
        self.assertGreaterEqual(tx, 1040 + ts.STRIP_SAFE_GAP_LEFT_DIP)

        # 场景 3：无任何无遮挡区段能放下 1 台 -> 自动隐藏并交由托盘兜底
        geom_blocked = _make_geom(
            is_win11=False,
            taskbar_align="left",
            occupied_left_x=1180,
            right_anchor_x=1674,
            obstacles=((1220, 1670),),
        )
        pl_blocked = compute_taskbar_strip_placement(items, geom_blocked)
        self.assertFalse(pl_blocked.visible)
        self.assertEqual(pl_blocked.reason, "insufficient_space")

    def test_win10_crisp_keyboard_icon_and_bluetooth_keyboard_classification(self):
        from battdock.providers import bluetooth_provider as bt

        # 1) 16x16（Win10 100% DPI）下键盘图标与 other 图标清晰区分且按键镂空分明
        kb_16 = di.render_device_icon_pil(KIND_KEYBOARD, size=16, is_dark=True, color=(255, 255, 255, 255))
        other_16 = di.render_device_icon_pil(KIND_OTHER, size=16, is_dark=True, color=(255, 255, 255, 255))
        try:
            self.assertNotEqual(kb_16.tobytes(), other_16.tobytes())
            px = kb_16.load()
            # 顶部/中部/底部行均有明显暗色键帽镂空（非整块纯实心）
            hollow_mid = sum(1 for x in range(2, 14) if px[x, 5][3] < 160)
            hollow_space = sum(1 for x in range(5, 11) if px[x, 10][3] < 160)
            self.assertGreaterEqual(hollow_mid, 3)
            self.assertGreaterEqual(hollow_space, 3)
        finally:
            kb_16.close()
            other_16.close()

        # 2) 蓝牙键盘通过 CoD / 子节点提示 / 蓝牙 HID Usage(0x0001:0x0006) / 型号词精准归类为 keyboard，绝不退化为 other
        nodes_cod = [
            {
                "instance_id": r"BTHENUM\DEV_AABBCCDDEEFF",
                "name": "MyCustom75",
                "is_connected": True,
                "battery": 100,
                "cod": 0x002540,  # Peripheral: Keyboard
            },
        ]
        devs_cod = bt.aggregate_bluetooth_pnp_nodes(nodes_cod)
        self.assertEqual(len(devs_cod), 1)
        self.assertEqual(devs_cod[0].kind, KIND_KEYBOARD)

        nodes_hint = [
            {
                "instance_id": r"BTHLE\DEV_112233AABBCC",
                "name": "OfficePro",
                "is_connected": True,
                "battery": 100,
            },
            {
                "instance_id": r"BTHLEDEVICE\{00001812-0000-1000-8000-00805F9B34FB}_DEV_112233AABBCC",
                "name": "Bluetooth HID Keyboard",
                "is_connected": True,
                "battery": None,
            },
        ]
        devs_hint = bt.aggregate_bluetooth_pnp_nodes(nodes_hint)
        self.assertEqual(len(devs_hint), 1)
        self.assertEqual(devs_hint[0].kind, KIND_KEYBOARD)

        # 3) BLE 键盘无 CoD 且名称中性 -> 通过 _hid_snapshot 的蓝牙 HID Keyboard 集合自动修正为 keyboard
        raw_ble_kb = DeviceBattery(
            device_id="bt:a1b2c3d4e5f6",
            name="Studio75",
            brand="Bluetooth",
            kind=KIND_OTHER,
            connection_mode="蓝牙",
            connected=True,
            online=True,
            percent=100,
        )
        hid_rows = [
            {
                "path": b"\\\\?\\hid#{00001812-0000-1000-8000-00805f9b34fb}_dev_vid&02046d_pid&b369_a1b2c3d4e5f6&col01#9&1",
                "usage_page": 0x0001,
                "usage": 0x0006,
                "product_string": "Studio75",
            },
        ]
        refined = bt.refine_bluetooth_kinds_from_hid([raw_ble_kb], hid_rows)
        self.assertEqual(refined[0].kind, KIND_KEYBOARD)

        # 4) 常见蓝牙键盘型号精准识别为 keyboard，同时不误判同品牌鼠标
        self.assertEqual(bt._infer_bt_brand_and_kind("BT5.0 KB")[1], KIND_KEYBOARD)
        self.assertEqual(bt._infer_bt_brand_and_kind("AULA F75")[1], KIND_KEYBOARD)
        self.assertEqual(bt._infer_bt_brand_and_kind("AJAZZ AK820")[1], KIND_KEYBOARD)
        self.assertNotEqual(bt._infer_bt_brand_and_kind("AJAZZ AJ199")[1], KIND_KEYBOARD)


class TestThirdPartyTaskbarAvoidanceAndSlide(unittest.TestCase):
    """第三方任务栏挂件精准避让（汽水音乐 / TrafficMonitor）、动态限流、快速响应与丝滑滑位。"""

    def test_extract_third_party_obstacles_filters_native_and_own_windows(self):
        tb_rect = (0, 1032, 1920, 1080)
        notify_rect = (1680, 1032, 1920, 1080)
        own_pid = 4242
        explorer_pid = 1000

        candidates = [
            # 1) 必须排除：Windows 原生任务栏容器与按钮
            TaskbarCandidateWindow(101, explorer_pid, "ReBarWindow32", (0, 1032, 1680, 1080), is_child=True, is_explorer_process=True),
            TaskbarCandidateWindow(102, explorer_pid, "MSTaskSwWClass", (400, 1032, 1600, 1080), is_child=True, is_explorer_process=True),
            TaskbarCandidateWindow(103, explorer_pid, "MSTaskListWClass", (400, 1032, 1600, 1080), is_child=True, is_explorer_process=True),
            TaskbarCandidateWindow(104, explorer_pid, "Start", (0, 1032, 48, 1080), is_child=True, is_explorer_process=True),
            TaskbarCandidateWindow(105, explorer_pid, "TrayButton", (1620, 1032, 1660, 1080), is_child=True, is_explorer_process=True),
            TaskbarCandidateWindow(106, explorer_pid, "Button", (1580, 1032, 1618, 1080), is_child=True, is_explorer_process=True),
            TaskbarCandidateWindow(107, explorer_pid, "TrayNotifyWnd", (1680, 1032, 1920, 1080), is_child=True, is_explorer_process=True, inside_notify=True),
            # 2) 必须排除：BattDock 自身窗口、桌面窗口、全屏/超大窗口、最小化/Cloaked/全透明窗口
            TaskbarCandidateWindow(201, own_pid, "WindowsForms10.Window.8", (1450, 1041, 1670, 1071), is_child=False),
            TaskbarCandidateWindow(202, 7777, "Chrome_WidgetWin_1", (1450, 1041, 1670, 1071), is_child=False),  # 将被 exclude_hwnd 排除
            TaskbarCandidateWindow(203, explorer_pid, "Progman", (0, 1032, 1670, 1080), is_child=False),
            TaskbarCandidateWindow(204, explorer_pid, "WorkerW", (1200, 1032, 1670, 1080), is_child=False),
            TaskbarCandidateWindow(205, 8888, "GameFullscreenWnd", (0, 0, 1920, 1080), is_child=False),
            TaskbarCandidateWindow(206, 8889, "NormalAppWnd", (1200, 400, 1670, 1080), is_child=False),
            TaskbarCandidateWindow(207, 8890, "Chrome_WidgetWin_1", (1300, 1036, 1500, 1076), is_child=False, is_minimized=True),
            TaskbarCandidateWindow(208, 8891, "Chrome_WidgetWin_1", (1300, 1036, 1500, 1076), is_child=False, is_cloaked=True),
            TaskbarCandidateWindow(209, 8892, "Chrome_WidgetWin_1", (1300, 1036, 1500, 1076), is_child=False, alpha=0),
            # 3) 必须命中：汽水音乐顶层贴靠任务栏播控条 + TrafficMonitor 任务栏内部子窗
            TaskbarCandidateWindow(301, 9001, "Chrome_WidgetWin_1", (1420, 1034, 1676, 1078), is_child=False),
            TaskbarCandidateWindow(302, 9002, "TrafficMonitorTaskBar", (1310, 1034, 1410, 1076), is_child=True, is_explorer_process=False),
        ]

        obstacles, left_right = extract_third_party_taskbar_obstacles(
            candidates,
            tb_rect,
            notify_rect,
            own_pid=own_pid,
            exclude_hwnd=202,
            scale=1.0,
        )
        # 仅保留 TrafficMonitor (1310..1410) 与汽水音乐 (1420..1676)，零误判原生控件与自身窗口
        self.assertEqual(obstacles, ((1310, 1410), (1420, 1676)))
        # Start 按钮位于左半区 -> 更新 left_controls_right=48，而不成为右侧障碍物
        self.assertEqual(left_right, 48)

    def test_avoidance_shift_left_reset_and_device_throttling(self):
        items = build_taskbar_strip_items([
            _make_device("m1", KIND_MOUSE, 85),
            _make_device("k1", KIND_KEYBOARD, 92),
            _make_device("h1", KIND_HEADSET, 68),
            _make_device("e1", KIND_EARBUDS, 75),
        ])
        tb = (0, 1032, 1920, 1080)
        notify = (1680, 1032, 1920, 1080)
        default_right_anchor = notify[0] - STRIP_SAFE_GAP_RIGHT_DIP  # 1674

        # 1) 默认无第三方挂件：右边界紧贴 TrayNotifyWnd 左侧留 6px，完整显示 4 台
        geom_clean = _make_geom(tb_rect=tb, notify_rect=notify, occupied_left_x=960, right_anchor_x=default_right_anchor, obstacles=())
        pl_clean = compute_taskbar_strip_placement(items, geom_clean, enabled=True)
        self.assertTrue(pl_clean.visible)
        self.assertEqual(len(pl_clean.visible_items), 4)
        assert pl_clean.rect is not None
        self.assertEqual(pl_clean.rect[0] + pl_clean.rect[2], default_right_anchor)

        # 2) 汽水音乐播控条固定在托盘左侧 (1420..1676)：电量条自动左移紧贴其左边界并留 6px (1414)
        geom_soda = _make_geom(
            tb_rect=tb,
            notify_rect=notify,
            occupied_left_x=960,
            right_anchor_x=default_right_anchor,
            obstacles=((1420, 1676),),
        )
        pl_soda = compute_taskbar_strip_placement(items, geom_soda, enabled=True)
        self.assertTrue(pl_soda.visible)
        self.assertEqual(len(pl_soda.visible_items), 4)
        assert pl_soda.rect is not None
        self.assertEqual(pl_soda.rect[0] + pl_soda.rect[2], 1420 - STRIP_SAFE_GAP_RIGHT_DIP)
        self.assertLess(pl_soda.rect[0], pl_clean.rect[0])
        self.assertGreaterEqual(pl_soda.rect[0], 960 + STRIP_SAFE_GAP_LEFT_DIP)

        # 3) 避让后左侧空间紧张（中间程序图标扩展至 1240）：自动限流缩减设备数，不遮挡中间图标也不叠压汽水音乐
        geom_narrow = _make_geom(
            tb_rect=tb,
            notify_rect=notify,
            occupied_left_x=1240,
            right_anchor_x=default_right_anchor,
            obstacles=((1420, 1676),),
        )
        pl_narrow = compute_taskbar_strip_placement(items, geom_narrow, enabled=True)
        self.assertTrue(pl_narrow.visible)
        self.assertLess(len(pl_narrow.visible_items), 4)
        self.assertGreaterEqual(len(pl_narrow.visible_items), 1)
        assert pl_narrow.rect is not None
        self.assertEqual(pl_narrow.rect[0] + pl_narrow.rect[2], 1420 - STRIP_SAFE_GAP_RIGHT_DIP)
        self.assertGreaterEqual(pl_narrow.rect[0], 1240 + STRIP_SAFE_GAP_LEFT_DIP)

        # 4) 汽水音乐关闭/取消固定（obstacles 变回空）：右边界自动复位紧贴 TrayNotifyWnd 左侧 (1674)
        pl_reset = compute_taskbar_strip_placement(items, geom_clean, enabled=True)
        self.assertTrue(pl_reset.visible)
        assert pl_reset.rect is not None
        self.assertEqual(pl_reset.rect[0] + pl_reset.rect[2], default_right_anchor)
        self.assertEqual(pl_reset.rect, pl_clean.rect)

    def test_slide_animation_ease_out_monotonic_and_fast_response_without_redraw(self):
        # 1) 快速检测周期严格 <= 200ms，不依赖 25s 电量轮询
        self.assertLessEqual(WATCHDOG_INTERVAL_SEC, 0.20)
        self.assertGreaterEqual(WATCHDOG_INTERVAL_SEC, 0.14)
        self.assertEqual(SLIDE_ANIM_MIN_DELTA_PX, 4)

        # 2) Cubic Ease-Out 水平插值：左移与右移均严格单调无回弹，终点精准落位
        xs_left = [compute_slide_animation_x(1500, 1240, t, SLIDE_ANIM_DURATION_SEC)[0] for t in (0.0, 0.03, 0.07, 0.11, 0.14)]
        self.assertEqual(xs_left[0], 1500)
        self.assertEqual(xs_left[-1], 1240)
        self.assertTrue(all(xs_left[i] >= xs_left[i + 1] for i in range(len(xs_left) - 1)))
        # Ease-Out 前半段位移应大于总位移一半（快速起步、平滑减速）
        mid_x, mid_done = compute_slide_animation_x(1500, 1240, SLIDE_ANIM_DURATION_SEC * 0.5, SLIDE_ANIM_DURATION_SEC)
        self.assertFalse(mid_done)
        self.assertLess(mid_x, 1500 - (1500 - 1240) // 2)

        xs_right = [compute_slide_animation_x(1240, 1500, t, SLIDE_ANIM_DURATION_SEC)[0] for t in (0.0, 0.04, 0.09, 0.14)]
        self.assertEqual(xs_right[0], 1240)
        self.assertEqual(xs_right[-1], 1500)
        self.assertTrue(all(xs_right[i] <= xs_right[i + 1] for i in range(len(xs_right) - 1)))
        _, end_done = compute_slide_animation_x(1240, 1500, SLIDE_ANIM_DURATION_SEC, SLIDE_ANIM_DURATION_SEC)
        self.assertTrue(end_done)

        # 3) _apply_on_ui 纯水平位移路径：变化 > 4px 时触发滑位动画且零位图重绘；变化 <= 4px 直接 SetWindowPos 落位
        import clr

        clr.AddReference("System.Windows.Forms")
        clr.AddReference("System.Drawing")
        item = TaskbarStripItem("m1", KIND_MOUSE, 85, False, False, False, False, "85%", False)
        strip = TaskbarBatteryStrip(
            get_native_host=lambda: None,
            get_items_snapshot=lambda: [item],
            is_enabled=lambda: True,
            query_geometry=lambda: _make_geom(occupied_left_x=900, right_anchor_x=1674),
            detect_light_taskbar=lambda: False,
            check_fullscreen=lambda: False,
        )
        fake_form = MagicMock()
        fake_form.IsDisposed = False
        fake_form.Handle.ToInt64.return_value = 0x1234
        strip._form = fake_form
        strip._hwnd = 0x1234
        strip._visible_logical = True
        strip._layered_initialized = True
        strip._taskbar_hwnd = 1001
        strip._scale = 1.0
        strip._light_taskbar = False
        strip._hovered = False
        strip._strip_rect = (1590, 1041, 1674, 1071)
        strip._last_style_sig = (False, 1.0, False)
        strip._last_content_sig = ((item.device_id, item.kind, item.custom_icon, item.value_text, item.show_bolt, item.color_role, item.percent),)
        strip._last_layout_sig = (1590, 1041, 84, 30, 1.0, 1001)

        try:
            pl_shift = ts.TaskbarStripPlacement(True, "ok", (1330, 1041, 84, 30), (item,), 400, 84)
            with patch.object(ts.ctypes.windll.user32, "IsWindowVisible", return_value=1), \
                 patch.object(strip, "_ensure_form_ui", return_value=fake_form), \
                 patch.object(strip, "_commit_layered_bitmap_ui") as mock_commit, \
                 patch.object(strip, "_start_slide_animation_ui") as mock_slide, \
                 patch.object(ts, "move_window_pos_noactivate") as mock_move:
                strip._apply_on_ui(
                    placement=pl_shift,
                    geom=None,
                    light_taskbar=False,
                    scale=1.0,
                    taskbar_hwnd=1001,
                    force_reanchor=False,
                )
            mock_commit.assert_not_called()
            mock_slide.assert_called_once_with(0x1234, 1590, 1330, 1041, 84, 30)
            mock_move.assert_not_called()

            # 微小偏移 (<= 4px)：直接单步 SetWindowPos，不启动滑位动画也不重绘
            strip._strip_rect = (1330, 1041, 1414, 1071)
            pl_micro = ts.TaskbarStripPlacement(True, "ok", (1333, 1041, 84, 30), (item,), 400, 84)
            with patch.object(ts.ctypes.windll.user32, "IsWindowVisible", return_value=1), \
                 patch.object(strip, "_ensure_form_ui", return_value=fake_form), \
                 patch.object(strip, "_commit_layered_bitmap_ui") as mock_commit2, \
                 patch.object(strip, "_start_slide_animation_ui") as mock_slide2, \
                 patch.object(ts, "move_window_pos_noactivate", return_value=True) as mock_move2:
                strip._apply_on_ui(
                    placement=pl_micro,
                    geom=None,
                    light_taskbar=False,
                    scale=1.0,
                    taskbar_hwnd=1001,
                    force_reanchor=False,
                )
            mock_commit2.assert_not_called()
            mock_slide2.assert_not_called()
            mock_move2.assert_called_once_with(0x1234, 1333, 1041)
            self.assertEqual(strip.get_strip_rect(), (1333, 1041, 1417, 1071))
        finally:
            strip._form = None
            strip._hwnd = 0
            strip.close()

        # 4) _on_watchdog_tick 探测到第三方障碍物变化时（即使通知区和前台窗口都未变化），立即触发 sync()
        sync_calls: list[bool] = []
        strip2 = TaskbarBatteryStrip(
            get_native_host=lambda: None,
            get_items_snapshot=lambda: [item],
            is_enabled=lambda: True,
            check_fullscreen=lambda: False,
        )
        strip2._visible_logical = True
        strip2._taskbar_hwnd = 500
        strip2._last_taskbar_rect = (0, 1032, 1920, 1080)
        strip2._last_notify_rect = (1680, 1032, 1920, 1080)
        strip2._last_obstacles = ()
        strip2._last_fg_hwnd = 999
        try:
            with patch.object(ts.ctypes.windll.user32, "GetForegroundWindow", return_value=999), \
                 patch.object(ts.ctypes.windll.user32, "FindWindowExW", return_value=501), \
                 patch.object(ts.ctypes.windll.user32, "GetWindowRect", side_effect=lambda _h, r: (setattr(r._obj, "left", 1680), setattr(r._obj, "top", 1032), setattr(r._obj, "right", 1920), setattr(r._obj, "bottom", 1080), 1)[-1]), \
                 patch.object(ts, "_probe_taskbar_obstacles_fast", return_value=(((1420, 1676),), {301})), \
                 patch.object(strip2, "ensure_above_taskbar", return_value=False), \
                 patch.object(strip2, "sync", side_effect=lambda force_reanchor=False: sync_calls.append(force_reanchor)), \
                 patch.object(strip2, "_ensure_watchdog_locked"):
                strip2._on_watchdog_tick()
            self.assertEqual(sync_calls, [False])
        finally:
            strip2.close()

    def test_live_captured_soda_music_bottom_overflow_window_avoidance(self):
        """回归验证本机实测抓取的汽水音乐任务栏播控条真实几何：
        Shell_TrayWnd=(0,1032,1920,1080) 高 48px，SodaMusic.exe=(1190,1036,1578,1100) 高 64px（底边超出屏幕底沿 20px、owner=Shell_TrayWnd）。
        """
        tray_hwnd = 0x101E8
        tb_rect = (0, 1032, 1920, 1080)
        notify_rect = (1590, 1032, 1920, 1080)
        own_pid = 14484
        explorer_pid = 14612

        live_candidates = [
            # Shell_TrayWnd 原生子窗
            TaskbarCandidateWindow(0x10344, explorer_pid, "Windows.UI.Composition.DesktopWindowContentBridge", (0, 1032, 1920, 1080), is_child=True, is_explorer_process=True),
            TaskbarCandidateWindow(0x101FE, explorer_pid, "TrayNotifyWnd", (1590, 1032, 1920, 1080), is_child=True, is_explorer_process=True, inside_notify=True),
            TaskbarCandidateWindow(0x1020A, explorer_pid, "ReBarWindow32", (55, 1032, 337, 1080), is_child=True, is_explorer_process=True),
            TaskbarCandidateWindow(0x30208, explorer_pid, "MSTaskSwWClass", (55, 1032, 337, 1080), is_child=True, is_explorer_process=True),
            # BattDock 自身电量条窗口（必须严格排除，绝不计入 obstacles）
            TaskbarCandidateWindow(0x90D82, own_pid, "WindowsForms10.Window.8.app.0.aec740_r24_ad1", (1517, 1041, 1584, 1071), is_child=False, owner_hwnd=0x90D84),
            # 汽水音乐任务栏播控条（总高 64px，底边 1100 超出任务栏底边 1080，owner=Shell_TrayWnd）
            TaskbarCandidateWindow(0x1D0C26, 32988, "Chrome_WidgetWin_1", (1190, 1036, 1578, 1100), is_child=False, owner_hwnd=tray_hwnd),
            # 汽水音乐离屏伴随窗与主窗口（必须排除）
            TaskbarCandidateWindow(0x70C1E, 32988, "Chrome_WidgetWin_1", (-32000, -32000, -31612, -31936), is_child=False, owner_hwnd=tray_hwnd),
            TaskbarCandidateWindow(0x503C4, 32988, "Chrome_WidgetWin_1", (410, 156, 1510, 876), is_child=False),
            # 网易云最大化主窗（必须排除）
            TaskbarCandidateWindow(0x41134, 24316, "OrpheusBrowserHost", (0, 0, 1920, 1032), is_child=False),
            # 即使没有设置 owner=Shell_TrayWnd，只要垂直交集 >= 50% 任务栏高且总高 <= 2 倍任务栏高也必须识别
            TaskbarCandidateWindow(0x101E8, explorer_pid, "Shell_TrayWnd", (0, 1032, 1920, 1080), is_child=False),
        ]

        obstacles, _left = extract_third_party_taskbar_obstacles(
            live_candidates,
            tb_rect,
            notify_rect,
            own_pid=own_pid,
            exclude_hwnd=0x90D82,
            taskbar_hwnd=tray_hwnd,
            scale=1.0,
        )
        self.assertEqual(obstacles, ((1190, 1578),))

        # 同步验证即使第三方挂件未设 owner=Shell_TrayWnd（owner_hwnd=0），底边略超底沿 (1036..1100, 交集 44px >= 24px) 仍能精准识别
        no_owner_soda = TaskbarCandidateWindow(0x1D0C26, 32988, "Chrome_WidgetWin_1", (1190, 1036, 1578, 1100), is_child=False, owner_hwnd=0)
        obs_no_owner, _ = extract_third_party_taskbar_obstacles(
            [no_owner_soda],
            tb_rect,
            notify_rect,
            own_pid=own_pid,
            taskbar_hwnd=tray_hwnd,
            scale=1.0,
        )
        self.assertEqual(obs_no_owner, ((1190, 1578),))

        # 使用本机真实 occupied_left_x=1051 与 right_anchor_x=1584，验证单设备 45% 稳定左移至右边界 1184 (紧贴 1190 留 6px)
        items = [TaskbarStripItem("m1", KIND_MOUSE, 45, False, False, False, False, "45%", False)]
        geom_with_soda = TaskbarGeometry(
            taskbar_hwnd=tray_hwnd,
            taskbar_rect=tb_rect,
            notify_rect=notify_rect,
            occupied_left_x=1051,
            right_anchor_x=1584,
            scale=1.0,
            is_win11=True,
            taskbar_align="left",
            is_horizontal=True,
            is_visible=True,
            occluded_by_fullscreen=False,
            obstacles=obstacles,
        )
        pl_soda = compute_taskbar_strip_placement(items, geom_with_soda, enabled=True)
        self.assertTrue(pl_soda.visible)
        assert pl_soda.rect is not None
        sx, _sy, sw, _sh = pl_soda.rect
        self.assertEqual(sx + sw, 1184)
        self.assertGreaterEqual(sx, 1051 + STRIP_SAFE_GAP_LEFT_DIP)

        # 汽水音乐关闭后自动复位至右边界 1584（紧贴 TrayNotifyWnd=1590 左侧留 6px）
        geom_clear = TaskbarGeometry(
            taskbar_hwnd=tray_hwnd,
            taskbar_rect=tb_rect,
            notify_rect=notify_rect,
            occupied_left_x=1051,
            right_anchor_x=1584,
            scale=1.0,
            is_win11=True,
            taskbar_align="left",
            is_horizontal=True,
            is_visible=True,
            occluded_by_fullscreen=False,
            obstacles=(),
        )
        pl_clear = compute_taskbar_strip_placement(items, geom_clear, enabled=True)
        self.assertTrue(pl_clear.visible)
        assert pl_clear.rect is not None
        self.assertEqual(pl_clear.rect[0] + pl_clear.rect[2], 1584)


if __name__ == "__main__":
    unittest.main()
