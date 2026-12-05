"""v3.1.0 第 1 阶段专项单元测试：紧凑托盘悬停浮窗、休眠电量保留、双模合卡与低电量提醒隔离。"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image

from battdock.app_config import AppConfig, FloatingWidgetConfig, get_device_pref, get_device_tiers, set_device_pref
from battdock.brand import is_prerelease_version, is_release_build
from battdock import mouse_battery_app as mba
from battdock.providers.base import (
    BatteryProvider,
    DeviceBattery,
    KIND_HEADSET,
    KIND_KEYBOARD,
    KIND_MOUSE,
    STATUS_VERIFIED,
    has_retained_sleep_battery,
    make_cached_device,
)
from battdock.providers.device_naming import format_alert_device_name
from battdock.providers.manager import DeviceManager
from battdock.tray_hover_popup import (
    POPUP_ICON_DIP,
    POPUP_MAX_VISIBLE_ROWS,
    POPUP_MAX_WIDTH_DIP,
    POPUP_MIN_WIDTH_DIP,
    POPUP_MULTI_PAD_Y_DIP,
    POPUP_PAD_X_DIP,
    POPUP_PAD_Y_DIP,
    POPUP_RADIUS_DIP,
    POPUP_ROW_HEIGHT_DIP,
    POPUP_STATUS_HEIGHT_DIP,
    _palette,
    _row_value_rgb,
    build_tray_hover_rows,
    compute_popup_logical_size,
    render_hover_popup_pil,
)


class _ScriptedProvider(BatteryProvider):
    name = "scripted"
    brand = "VGN"

    def __init__(self, rounds: list[list[DeviceBattery]]) -> None:
        self._rounds = list(rounds)
        self._idx = 0

    def poll(self, hid_snapshot: list[dict], force: bool = False) -> list[DeviceBattery]:
        del hid_snapshot, force
        if self._idx >= len(self._rounds):
            return []
        res = self._rounds[self._idx]
        self._idx += 1
        return list(res)


class TestV310Stage1CompactTrayHoverPopup(unittest.TestCase):
    """1. 托盘悬停浮窗紧凑化专项验证。"""

    def test_single_and_multi_device_compact_dimensions_and_inline_status(self):
        mouse = DeviceBattery(
            device_id="vgn:3554:fb3e",
            name="VGN Dragonfly F2 Pro Max",
            brand="VGN",
            kind=KIND_MOUSE,
            percent=85,
            connected=True,
            online=True,
        )
        kb = DeviceBattery(
            device_id="aula:f99",
            name="AULA F99 Pro",
            brand="AULA",
            kind=KIND_KEYBOARD,
            percent=18,
            connected=True,
            online=True,
        )
        headset_unknown = DeviceBattery(
            device_id="sony:xm4",
            name="Sony WH-1000XM4",
            brand="Sony",
            kind=KIND_HEADSET,
            percent=None,
            connected=True,
            online=False,
            asleep=True,
            stale=True,
        )
        mouse_sleep_retained = DeviceBattery(
            device_id="vgn:sleep",
            name="VGN Dragonfly F2 Pro Max",
            brand="VGN",
            kind=KIND_MOUSE,
            percent=85,
            connected=True,
            online=False,
            asleep=True,
            stale=True,
            from_cache=True,
        )

        self.assertEqual(POPUP_MIN_WIDTH_DIP, 195)
        self.assertEqual(POPUP_ROW_HEIGHT_DIP, 28)
        self.assertEqual(POPUP_STATUS_HEIGHT_DIP, 0)
        self.assertEqual(POPUP_ICON_DIP, 16)
        self.assertEqual(POPUP_PAD_X_DIP, 10)
        self.assertEqual(POPUP_PAD_Y_DIP, 6)
        self.assertEqual(POPUP_MULTI_PAD_Y_DIP, 8)
        self.assertEqual(POPUP_RADIUS_DIP, 8)

        # 单设备约 195 × 40 逻辑像素
        single_rows = build_tray_hover_rows([mouse])
        self.assertEqual(single_rows[0].name, "VGN F2 Pro Max")
        self.assertEqual(single_rows[0].value_text, "85%")
        self.assertEqual(single_rows[0].status_text, "")
        sw, sh, svis, sscroll = compute_popup_logical_size(single_rows)
        self.assertEqual((svis, sscroll, sh), (1, False, 40))
        self.assertGreaterEqual(sw, 195)
        self.assertLessEqual(sw, 210)

        # 多设备：行高 28px，上下内边距 8px -> 3 设备严格 100px，低电预警色，休眠同行显示
        rows = build_tray_hover_rows([mouse, kb, headset_unknown])
        self.assertEqual([r.name for r in rows], ["VGN F2 Pro Max", "AULA F99 Pro", "Sony WH-1000XM4"])
        self.assertEqual([r.value_text for r in rows], ["85%", "18%", "休眠 · —"])
        self.assertEqual([r.status_text for r in rows], ["", "", ""])
        mw, mh, mvis, mscroll = compute_popup_logical_size(rows)
        self.assertEqual((mvis, mscroll, mh), (3, False, 8 * 2 + 3 * 28))
        self.assertGreaterEqual(mw, POPUP_MIN_WIDTH_DIP)
        self.assertLessEqual(mw, POPUP_MAX_WIDTH_DIP)

        dark_pal = _palette(True)
        light_pal = _palette(False)
        self.assertEqual(_row_value_rgb(rows[1], dark_pal), dark_pal["tier2"])
        self.assertEqual(_row_value_rgb(rows[2], dark_pal), dark_pal["muted"])
        self.assertEqual(_row_value_rgb(rows[2], light_pal), light_pal["muted"])

        # 休眠保留电量：同行显示 "休眠 · 85%"，且不主动变灰
        retained_row, = build_tray_hover_rows([mouse_sleep_retained])
        self.assertEqual(retained_row.value_text, "休眠 · 85%")
        self.assertEqual(retained_row.status_text, "")
        self.assertEqual(_row_value_rgb(retained_row, dark_pal), dark_pal["normal"])
        self.assertEqual(_row_value_rgb(retained_row, light_pal), light_pal["normal"])

    def test_custom_alias_icon_ellipsis_and_scroll_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            icon_path = Path(tmp) / "avatar.png"
            Image.new("RGBA", (64, 64), (30, 120, 220, 255)).save(icon_path)
            long_devs = [
                DeviceBattery(
                    device_id=f"d{i}",
                    name=f"Super Long Brand Peripheral Model Ultimate Edition {i}",
                    brand="SuperLong",
                    kind=KIND_MOUSE,
                    percent=90 - i * 10,
                    connected=True,
                    online=True,
                )
                for i in range(8)
            ]
            rows = build_tray_hover_rows(
                long_devs,
                aliases={"d0": "我的主力鼠"},
                custom_icons={"d0": "builtin:gamepad"},
            )
            self.assertEqual(rows[0].name, "我的主力鼠")
            self.assertEqual(rows[0].custom_icon, "builtin:gamepad")
            w_dip, h_dip, vis, scrollable = compute_popup_logical_size(rows)
            self.assertEqual(vis, POPUP_MAX_VISIBLE_ROWS)
            self.assertTrue(scrollable)
            self.assertLessEqual(w_dip, POPUP_MAX_WIDTH_DIP)
            self.assertEqual(h_dip, POPUP_MULTI_PAD_Y_DIP * 2 + POPUP_MAX_VISIBLE_ROWS * POPUP_ROW_HEIGHT_DIP)

            for dark in (False, True):
                for scale in (1.0, 1.5):
                    im = render_hover_popup_pil(rows, is_dark=dark, scale=scale)
                    self.assertEqual(im.size, (round(w_dip * scale), round(h_dip * scale)))


class TestV310Stage1SleepBatteryRetention(unittest.TestCase):
    """2. 休眠不轻易变灰（>10 分钟持续保留、真断连清灰、防误报提醒）。"""

    def test_manager_retains_pre_sleep_battery_and_clears_on_unplug(self):
        live_kb = DeviceBattery(
            device_id="kb:1",
            name="AULA F99 Pro",
            brand="AULA",
            kind=KIND_KEYBOARD,
            connection_mode="2.4G",
            online=True,
            connected=True,
            percent=78,
            timestamp=1000.0,
            last_success_ts=1000.0,
        )
        asleep_no_pct = DeviceBattery(
            device_id="kb:1",
            name="AULA F99 Pro",
            brand="AULA",
            kind=KIND_KEYBOARD,
            connection_mode="2.4G",
            online=False,
            connected=True,
            asleep=True,
            percent=None,
            stale=True,
        )
        provider = _ScriptedProvider([[live_kb], [asleep_no_pct], [], [asleep_no_pct]])
        mgr = DeviceManager(providers=[provider])

        with patch("battdock.providers.manager.hid.enumerate", return_value=[]):
            r1 = mgr.poll(force_rescan=True)
            self.assertEqual(r1[0].percent, 78)

            # 进入休眠且适配器未带回百分比时，由管理层自动保留休眠前 78%
            r2 = mgr.poll()
            self.assertTrue(has_retained_sleep_battery(r2[0]))
            self.assertEqual(r2[0].percent, 78)
            self.assertTrue(r2[0].from_cache)
            self.assertTrue(r2[0].stale)
            self.assertFalse(r2[0].charging)

            # 真正拔出接收器（设备从列表消失）立即清空保留缓存
            r3 = mgr.poll(force_rescan=True)
            self.assertEqual(r3, [])

            # 重新插上但从未读到实时电量时，不得残留拔出前的幽灵电量
            r4 = mgr.poll(force_rescan=True)
            self.assertIsNone(r4[0].percent)

    def test_four_surfaces_retain_sleep_battery_past_ten_minutes_and_suppress_alerts(self):
        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)
        app._tray = MagicMock()
        app._tray.set_icon.return_value = True
        app._tray.set_title.return_value = True

        live_mouse = DeviceBattery(
            device_id="vgn:3554:fb3e",
            name="VGN Dragonfly F2 Pro Max",
            brand="VGN",
            kind=KIND_MOUSE,
            connection_mode="2.4G",
            online=True,
            connected=True,
            percent=85,
            charging=False,
            last_success_ts=1700000000.0,
        )
        asleep_low = make_cached_device(
            replace(live_mouse, percent=8),
            connected=True,
            online=False,
            asleep=True,
            stale=True,
            preserve_charging=False,
        )
        asleep_normal = make_cached_device(
            live_mouse,
            connected=True,
            online=False,
            asleep=True,
            stale=True,
            preserve_charging=False,
        )
        disconnected = replace(asleep_normal, connected=False)

        with patch.object(app.manager, "poll", side_effect=[[live_mouse], [asleep_normal], [asleep_low], [disconnected]]), \
             patch.object(app.manager, "get_poll_seq", side_effect=[1, 2, 3, 4]), \
             patch.object(mba.time, "monotonic", side_effect=[100.0, 5000.0, 9000.0, 9100.0]):
            # 1. 在线读到 85%
            app._poll_once()
            self.assertEqual(app._last_tray_icon_key[0], 85)

            # 2. 休眠超过 80 分钟（4900 秒 >> 10 分钟）：四端全部保留 85% 且不变灰
            app._poll_once()
            main_dev = app._sorted_devices()[0]
            self.assertEqual(main_dev["live_percent"], 85)
            self.assertTrue(main_dev["retained_sleep"])
            self.assertEqual(main_dev["alert_level"], "normal")
            self.assertIn("休眠中", main_dev["subtitle"])

            self.assertEqual(app._last_tray_icon_key[0], 85)
            self.assertTrue(app._last_tray_icon_key[2])  # connected=True -> 非灰图标
            self.assertFalse(app._last_tray_icon_key[1])  # charging=False

            flt_item, = app._build_floating_device_items(FloatingWidgetConfig(enabled=True))
            self.assertFalse(flt_item.is_inactive)
            self.assertEqual(flt_item.value_text, "85%")
            self.assertFalse(flt_item.show_bolt)

            hover_row, = app._build_tray_hover_rows()
            self.assertEqual(hover_row.percent, 85)
            self.assertEqual(hover_row.value_text, "休眠 · 85%")

            # 3. 即使休眠缓存电量低至 8%，低电量提醒状态机仍严格屏蔽防误报
            app._poll_once()
            self.assertEqual(mba.evaluate_tiered_alerts(app.devices, app.cfg, {}), [])

            # 4. 真正拔出断连后才变灰为 None / —
            app._poll_once()
            self.assertIsNone(app._last_tray_icon_key[0])
            self.assertFalse(app._last_tray_icon_key[2])
            self.assertEqual(app._sorted_devices()[0]["alert_level"], "offline")
            self.assertIsNone(app._sorted_devices()[0]["live_percent"])
            flt_off, = app._build_floating_device_items(FloatingWidgetConfig(enabled=True))
            self.assertTrue(flt_off.is_inactive)
            self.assertEqual(flt_off.value_text, "离线")


class TestV310Stage1DualModeMerging(unittest.TestCase):
    """3. 有线充电「双模合卡」与偏好配置无缝继承。"""

    def test_wired_and_24g_merge_into_single_card_and_switch_back_on_unplug(self):
        wireless_24g = DeviceBattery(
            device_id="vgn:3554:fb3e",
            name="VGN Dragonfly F2 Pro Max",
            brand="VGN",
            kind=KIND_MOUSE,
            connection_mode="2.4G",
            vid=0x3554,
            pid=0xFB3E,
            connected=True,
            online=False,
            asleep=True,
            percent=62,
            stale=True,
            support_status=STATUS_VERIFIED,
        )
        wired_usb = DeviceBattery(
            device_id="vgn:3554:fb3d",
            name="VGN Dragonfly F2 Pro Max",
            brand="VGN",
            kind=KIND_MOUSE,
            connection_mode="USB",
            vid=0x3554,
            pid=0xFB3D,
            connected=True,
            online=True,
            asleep=False,
            percent=68,
            charging=True,
            support_status=STATUS_VERIFIED,
        )
        wireless_resumed = replace(wireless_24g, online=True, asleep=False, stale=False, percent=71, charging=False)

        provider = _ScriptedProvider([
            [wireless_24g, wired_usb],  # 同时插着 2.4G 接收器 + USB 充电线
            [wireless_resumed],         # 拔掉 USB 线切回 2.4G
            [wired_usb],                # 仅插 USB 线（拔掉接收器）
        ])
        mgr = DeviceManager(providers=[provider])

        with patch("battdock.providers.manager.hid.enumerate", return_value=[]):
            # 第 1 轮：合并为单卡，主 ID 保持 2.4G 的 vgn:3554:fb3e，优先展示 USB 充电状态与 68%
            r1 = mgr.poll(force_rescan=True)
            self.assertEqual(len(r1), 1)
            card = r1[0]
            self.assertEqual(card.device_id, "vgn:3554:fb3e")
            self.assertEqual(card.alt_device_ids, ("vgn:3554:fb3d",))
            self.assertEqual(card.connection_mode, "USB")
            self.assertEqual(card.percent, 68)
            self.assertTrue(card.charging)
            self.assertTrue(card.online)
            self.assertFalse(card.asleep)

            # 第 2 轮：拔掉 USB 线，无缝切回 2.4G，仍是同一张卡片
            r2 = mgr.poll(force_rescan=True)
            self.assertEqual(len(r2), 1)
            self.assertEqual(r2[0].device_id, "vgn:3554:fb3e")
            self.assertEqual(r2[0].connection_mode, "2.4G")
            self.assertEqual(r2[0].percent, 71)
            self.assertFalse(r2[0].charging)
            self.assertIn("vgn:3554:fb3d", r2[0].alt_device_ids)

            # 第 3 轮：仅留 USB 线时也携带历史配对 alt_device_ids，确保配置无缝继承
            r3 = mgr.poll(force_rescan=True)
            self.assertEqual(len(r3), 1)
            self.assertEqual(r3[0].device_id, "vgn:3554:fb3d")
            self.assertIn("vgn:3554:fb3e", r3[0].alt_device_ids)

    def test_pref_inheritance_and_no_false_merge_for_same_transport(self):
        cfg = AppConfig()
        # 仅在有线 ID 上配置过别名、自定义图标、排序和独立阈值
        set_device_pref(cfg, "vgn:3554:fb3d", {
            "alias": "游戏主力鼠",
            "custom_icon": "builtin:mouse",
            "order": 3,
            "custom_tiers_enabled": True,
            "custom_tiers": [40, 25, 12],
        })
        # 合卡后主 ID 为无线 ID，自动继承全部偏好与阈值
        inherited = get_device_pref(cfg, "vgn:3554:fb3e", alt_ids=("vgn:3554:fb3d",))
        self.assertEqual(inherited.alias, "游戏主力鼠")
        self.assertEqual(inherited.custom_icon, "builtin:mouse")
        self.assertEqual(inherited.order, 3)
        self.assertEqual(get_device_tiers(cfg, "vgn:3554:fb3e", alt_ids=("vgn:3554:fb3d",)), [40, 25, 12])

        # 两台同型号但均为 2.4G 无线连接的鼠标绝不误合卡
        m1 = DeviceBattery("vgn:a", "VGN Dragonfly F2 Pro Max", "VGN", KIND_MOUSE, "2.4G", online=True, percent=80)
        m2 = DeviceBattery("vgn:b", "VGN Dragonfly F2 Pro Max", "VGN", KIND_MOUSE, "2.4G", online=True, percent=50)
        # 泛化名称（无具体型号）绝不误合卡
        g1 = DeviceBattery("gen:1", "Logitech Wireless Mouse", "Logitech", KIND_MOUSE, "2.4G", online=True, percent=70)
        g2 = DeviceBattery("gen:2", "Logitech Wired Mouse", "Logitech", KIND_MOUSE, "USB", online=True, percent=90)
        mgr = DeviceManager(providers=[_ScriptedProvider([[m1, m2, g1, g2]])])
        with patch("battdock.providers.manager.hid.enumerate", return_value=[]):
            res = mgr.poll(force_rescan=True)
        self.assertEqual(len(res), 4)


class TestV310Stage1AlertIsolationAndReleaseMode(unittest.TestCase):
    """4. 低电量提醒数据隔离与正式版隐藏测试弹窗按钮。"""

    def test_release_vs_prerelease_detection_and_ui_tray_hiding(self):
        self.assertFalse(is_prerelease_version("3.0.0"))
        self.assertFalse(is_prerelease_version("3.1.0"))
        for ver in ("3.1.0-test.1", "3.1.0-alpha.2", "3.1.0-beta.1", "3.1.0-rc.1"):
            self.assertTrue(is_prerelease_version(ver))
            self.assertFalse(is_release_build(True, ver))

        # 正式冻结版 -> is_release_build=True；源码模式 -> False
        self.assertTrue(is_release_build(True, "3.1.0"))
        self.assertFalse(is_release_build(False, "3.1.0"))

        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)

        # 模拟正式打包发布版：隐藏测试按钮、托盘隐藏测试菜单项、阻止 test_low_battery 触发
        with patch.object(mba, "IS_FROZEN", True), \
             patch.object(mba, "APP_VERSION", "3.1.0"), \
             patch.object(app, "_dispatch_alert") as mock_dispatch, \
             patch.object(mba, "TrayIconController") as mock_tray_cls:
            self.assertFalse(app._is_test_alert_allowed())
            self.assertFalse(app._build_state_dict()["show_test_alert_btn"])
            app.test_low_battery()
            mock_dispatch.assert_not_called()

            app._tray = None
            app._start_tray()
            menu_entries = mock_tray_cls.call_args.kwargs["menu_entries"]
            labels = [e.label for e in menu_entries if not e.separator]
            self.assertNotIn("测试低电量弹窗", labels)

        # 模拟测试冻结版：允许显示并触发测试弹窗
        with patch.object(mba, "IS_FROZEN", True), \
             patch.object(mba, "APP_VERSION", "3.1.0-test.1"), \
             patch.object(app, "_dispatch_alert") as mock_dispatch, \
             patch.object(mba, "TrayIconController") as mock_tray_cls:
            self.assertTrue(app._is_test_alert_allowed())
            self.assertTrue(app._build_state_dict()["show_test_alert_btn"])
            app.test_low_battery()
            mock_dispatch.assert_called_once()
            self.assertTrue(mock_dispatch.call_args.kwargs["is_test"])

            app._tray = None
            app._start_tray()
            menu_entries = mock_tray_cls.call_args.kwargs["menu_entries"]
            labels = [e.resolved_label() for e in menu_entries if not e.separator]
            self.assertIn("测试低电量弹窗", labels)

        # 前端合同：存在 #btnTestAlert 并按 show_test_alert_btn 控制显隐，保留提示音试听按钮
        html = (Path(__file__).resolve().parent.parent / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="btnTestAlert"', html)
        self.assertIn("state.show_test_alert_btn === false", html)
        self.assertIn("preview_sound", html)

    def test_alert_data_isolation_and_no_hardcoded_developer_device(self):
        # 无设备兜底绝不包含硬编码开发者设备型号
        self.assertEqual(format_alert_device_name(None), ("无线外设", "无线外设"))

        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)

        # 测试弹窗严格隔离：绝不污染 _alerted_tiers、_last_alert_ts，绝不调用 save_config
        with patch.object(mba, "IS_FROZEN", False), \
             patch.object(app, "_dispatch_alert") as mock_dispatch, \
             patch.object(mba, "save_config") as mock_save:
            app.devices = []
            app.test_low_battery()
            self.assertEqual(app._alerted_tiers, {})
            self.assertEqual(app._last_alert_ts, {})
            mock_save.assert_not_called()
            mock_dispatch.assert_called_once()
            self.assertEqual(mock_dispatch.call_args.args[0], "示例外设")
            self.assertTrue(mock_dispatch.call_args.kwargs["is_test"])

        # 正式提醒仅依据真实已连接在线设备的实时电量触发
        real_dev = DeviceBattery(
            device_id="real:1",
            name="Logitech G Pro X Superlight 2",
            brand="Logitech",
            kind=KIND_MOUSE,
            online=True,
            connected=True,
            percent=19,
        )
        with patch.object(mba, "is_exclusive_fullscreen_active", return_value=False), \
             patch.object(app, "_dispatch_alert") as mock_dispatch:
            app._check_low_batteries([real_dev])
            mock_dispatch.assert_called_once()
            self.assertEqual(mock_dispatch.call_args.args[0], "Logitech G Pro X Superlight 2")
            self.assertEqual(mock_dispatch.call_args.args[1], 19)
            self.assertFalse(mock_dispatch.call_args.kwargs["is_test"])
            self.assertEqual(mock_dispatch.call_args.kwargs["device_id"], "real:1")

    def test_device_custom_tiers_sync_with_global_tier_ui_and_switches(self):
        # 1) 单设备独立三级开关与阈值过滤：关闭某一级后不再触发该级提醒，旧配置无 states 字段向后兼容全开
        cfg = AppConfig()
        set_device_pref(cfg, "dev:kb", {
            "custom_tiers_enabled": True,
            "custom_tiers": [40, 20, 10],
            "custom_tiers_states": [False, True, True],
        })
        self.assertEqual(get_device_tiers(cfg, "dev:kb"), [20, 10])

        # 双模合卡同步继承每级独立开关状态
        inherited = get_device_pref(cfg, "dev:kb-wireless", alt_ids=("dev:kb",))
        self.assertEqual(inherited.custom_tiers_states, [False, True, True])
        self.assertEqual(get_device_tiers(cfg, "dev:kb-wireless", alt_ids=("dev:kb",)), [20, 10])

        # 向后兼容：旧 config.json 未包含 custom_tiers_states 时默认三级全部开启
        cfg.device_prefs["dev:legacy"] = {"custom_tiers_enabled": True, "custom_tiers": [35, 25, 10]}
        self.assertEqual(get_device_pref(cfg, "dev:legacy").custom_tiers_states, [True, True, True])
        self.assertEqual(get_device_tiers(cfg, "dev:legacy"), [35, 25, 10])

        # 2) 前端合同：设备管理独立提醒阈值与「电量提醒」页文案、下拉控件和开关完全一致
        html = (Path(__file__).resolve().parent.parent / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn("function toggleTierRule(idx)", html)
        self.assertIn("function enableDevCustomTiers(did)", html)
        self.assertIn("function updateDevTier(did, idx, newVal)", html)
        self.assertIn("function toggleDevTierRule(did, idx)", html)
        self.assertNotIn("一级提醒（电量预警）", html)
        self.assertNotIn("二级提醒（电量偏低）", html)
        self.assertNotIn("三级提醒（电量紧急）", html)
        self.assertIn("cs-dev-tier-", html)


if __name__ == "__main__":
    unittest.main()
