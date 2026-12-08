import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import battdock.app_config as ac
import battdock.mouse_battery_app as mba
from battdock.battery_history import (
    HEARTBEAT_INTERVAL_SEC,
    RETENTION_SECONDS,
    BatteryHistoryStore,
    canonical_device_history_id,
)
from battdock.app_config import get_floating_config
from battdock.device_icons import SVG_ICONS, render_device_icon_pil
from battdock.floating_widget import FloatingDeviceItem
from battdock.i18n import format_relative_charge_time, get_ui_translations, tr
from battdock.providers.base import (
    KIND_EARBUDS,
    KIND_GAMEPAD,
    KIND_HEADSET,
    KIND_KEYBOARD,
    KIND_MOUSE,
    KIND_OTHER,
    KIND_SPEAKER,
    DeviceBattery,
)
from battdock.providers.device_naming import format_connection_mode_cn, format_device_subtitle
from battdock.taskbar_strip import (
    TopLevelWindowProbe,
    evaluate_taskbar_occlusion_state,
)
from battdock.tray_hover_popup import _empty_hover_row, build_tray_hover_rows
from battdock.tray_icon import TrayIconController


def _make_dev(
    did: str,
    name: str,
    percent: int | None,
    *,
    kind: str = KIND_MOUSE,
    mode: str = "2.4GHz 无线连接",
    connected: bool = True,
    online: bool = True,
    asleep: bool = False,
    charging: bool = False,
    full: bool = False,
    stale: bool = False,
    alt_ids: tuple[str, ...] = (),
) -> DeviceBattery:
    return DeviceBattery(
        device_id=did,
        name=name,
        brand=name.split()[0],
        kind=kind,
        connection_mode=mode,
        connected=connected,
        online=online,
        asleep=asleep,
        percent=percent,
        charging=charging,
        full=full,
        stale=stale,
        alt_device_ids=alt_ids,
    )


class TestV320BilingualI18n(unittest.TestCase):
    def test_language_config_detection_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "config.json"
            with patch.object(ac, "DATA_DIR", Path(tmp)), \
                 patch.object(ac, "CONFIG_PATH", p), \
                 patch.object(ac, "LEGACY_CONFIG_PATH", Path(tmp) / "legacy.json"):
                cfg = ac.AppConfig()
                self.assertEqual(cfg.language, "system")
                self.assertEqual(cfg.device_sort_mode, "custom")

                with patch.object(ac, "detect_windows_ui_language", return_value="en-US"):
                    self.assertEqual(ac.resolve_effective_language("system"), "en-US")
                with patch.object(ac, "detect_windows_ui_language", return_value="zh-CN"):
                    self.assertEqual(ac.resolve_effective_language("system"), "zh-CN")

                cfg.language = "en-US"
                ac.save_config(cfg)
                loaded = ac.load_config()
                self.assertEqual(loaded.language, "en-US")

                # 异常或旧格式值安全回退
                self.assertEqual(ac.normalize_language("en_GB"), "en-US")
                self.assertEqual(ac.normalize_language("zh-TW"), "zh-CN")
                self.assertEqual(ac.normalize_language("invalid"), "system")

    def test_all_surfaces_translate_cleanly_preserving_device_names(self):
        dev = _make_dev("vgn:3554:fb3e", "VGN Dragonfly F2 Pro Max", 18, mode="2.4G", charging=False)
        self.assertEqual(format_connection_mode_cn("2.4GHz", lang="en-US"), "2.4GHz Wireless")
        self.assertEqual(format_connection_mode_cn("bluetooth", lang="en-US"), "Bluetooth")
        self.assertEqual(format_device_subtitle("bluetooth", True, True, True, False, False, 50, lang="en-US"), "Bluetooth · Asleep")

        rows_en = build_tray_hover_rows([dev], tier_lookup=lambda _d: (30, 20, 10), lang="en-US")
        self.assertEqual(len(rows_en), 1)
        self.assertEqual(rows_en[0].name, "VGN F2 Pro Max")

        empty_row_en = _empty_hover_row(lang="en-US")
        self.assertEqual(empty_row_en.name, "No devices connected")

        flt_asleep = FloatingDeviceItem(
            "vgn:1", KIND_MOUSE, "VGN", 60, False, False, True, True, True, False, lang="en-US"
        )
        self.assertEqual(flt_asleep.value_text, "60%")
        flt_none = FloatingDeviceItem(
            "vgn:2", KIND_MOUSE, "VGN", None, False, False, True, True, True, False, lang="en-US"
        )
        self.assertEqual(flt_none.value_text, "Asleep")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with patch.object(ac, "DATA_DIR", tmp_path), \
                 patch.object(ac, "CONFIG_PATH", tmp_path / "config.json"), \
                 patch.object(ac, "LEGACY_CONFIG_PATH", tmp_path / "legacy.json"), \
                 patch.object(mba, "DATA_DIR", tmp_path), \
                 patch.object(mba, "load_config", return_value=ac.AppConfig(language="en-US")), \
                 patch.object(mba, "save_config"):
                app = mba.MouseBatteryApp(start_hidden=True)
                app.devices = [dev]
                st = app._build_state_dict()
                self.assertEqual(st["effective_language"], "en-US")
                self.assertEqual(st["i18n"]["sec.general"], "General")
                self.assertEqual(st["devices"][0]["connection_label"], "2.4GHz Wireless")
                self.assertEqual(app._resolve_alert_tier(5, dev.device_id), (3, "Critical Battery"))
                labels = [e.resolved_label() for e in app._build_tray_menu_entries() if not e.separator]
                self.assertIn("Open BattDock", labels)
                self.assertIn("Desktop Overlay", labels)
                self.assertIn("Taskbar Battery Strip", labels)
                self.assertIn("Quit BattDock", labels)

        self.assertIn("Last charged", get_ui_translations("en-US")["history.last_charged"])


class TestV320TaskbarOcclusionAndMutex(unittest.TestCase):
    def test_zorder_fullscreen_occlusion_win_key_and_mini_player(self):
        tb_rect = (0, 1032, 1920, 1080)
        scr_rect = (0, 0, 1920, 1080)
        tb_hwnd = 0x1000
        game_hwnd = 0x2000
        start_hwnd = 0x3000
        mini_hwnd = 0x4000

        # 场景 1a：无边框全屏游戏直接盖住 Shell_TrayWnd -> 判定被遮挡，电量条必须隐藏
        probes_game_top = [
            TopLevelWindowProbe(hwnd=game_hwnd, class_name="UnrealWindow", rect=(0, 0, 1920, 1080), process_name="game.exe"),
            TopLevelWindowProbe(hwnd=tb_hwnd, class_name="Shell_TrayWnd", rect=tb_rect, process_name="explorer.exe"),
        ]
        self.assertTrue(
            evaluate_taskbar_occlusion_state(
                tb_hwnd, scr_rect, tb_rect, probes_game_top,
                fg_hwnd=game_hwnd, fg_class="UnrealWindow", fg_process="game.exe",
            )
        )

        # 场景 1b：全屏游戏中按 Win 键弹出系统开始菜单/任务栏（Shell_TrayWnd 回到游戏之上） -> 返回 False，电量条立即可见
        probes_winkey = [
            TopLevelWindowProbe(hwnd=start_hwnd, class_name="Windows.UI.Core.CoreWindow", rect=(600, 300, 1300, 1020), process_name="StartMenuExperienceHost.exe"),
            TopLevelWindowProbe(hwnd=tb_hwnd, class_name="Shell_TrayWnd", rect=tb_rect, process_name="explorer.exe"),
            TopLevelWindowProbe(hwnd=game_hwnd, class_name="UnrealWindow", rect=(0, 0, 1920, 1080), process_name="game.exe"),
        ]
        self.assertFalse(
            evaluate_taskbar_occlusion_state(
                tb_hwnd, scr_rect, tb_rect, probes_winkey,
                fg_hwnd=start_hwnd, fg_class="Windows.UI.Core.CoreWindow", fg_process="StartMenuExperienceHost.exe",
            )
        )

        # 场景 2：全屏游戏 + 用户把迷你播放器点到前景，但 Shell_TrayWnd 仍被游戏压在底下 -> 依然返回 True，电量条不漏出！
        probes_mini_over_game = [
            TopLevelWindowProbe(hwnd=mini_hwnd, class_name="MiniPlayerClass", rect=(1300, 720, 1720, 990), process_name="cloudmusic.exe"),
            TopLevelWindowProbe(hwnd=game_hwnd, class_name="UnrealWindow", rect=(0, 0, 1920, 1080), process_name="game.exe"),
            TopLevelWindowProbe(hwnd=tb_hwnd, class_name="Shell_TrayWnd", rect=tb_rect, process_name="explorer.exe"),
        ]
        self.assertTrue(
            evaluate_taskbar_occlusion_state(
                tb_hwnd, scr_rect, tb_rect, probes_mini_over_game,
                fg_hwnd=mini_hwnd, fg_class="MiniPlayerClass", fg_process="cloudmusic.exe",
            )
        )

        # 场景 3：自身提示浮层 / 悬浮窗不误触发任务栏遮挡
        probes_own = [
            TopLevelWindowProbe(hwnd=0x9001, class_name="WindowsForms10.Window.8.app", rect=(0, 0, 1920, 1080), process_name="python.exe", pid=9999),
            TopLevelWindowProbe(hwnd=tb_hwnd, class_name="Shell_TrayWnd", rect=tb_rect, process_name="explorer.exe"),
        ]
        self.assertFalse(
            evaluate_taskbar_occlusion_state(
                tb_hwnd, scr_rect, tb_rect, probes_own, own_pid=9999
            )
        )

    def test_tray_controller_respects_initial_suppressed_flag(self):
        from PIL import Image

        notify_ops: list[int] = []
        ctrl = TrayIconController(
            name="BattDock",
            initial_icon=Image.new("RGBA", (16, 16), (255, 255, 255, 255)),
            title="",
            menu_entries=[],
            suppressed=True,
            _notify_api=lambda msg, _nid: (notify_ops.append(int(msg)), True)[1],
            _icon_factory=lambda _im: 101,
            _icon_destroyer=lambda _h: None,
        )
        self.assertTrue(ctrl.is_suppressed())


class TestV320BatteryHistoryAndCharts(unittest.TestCase):
    def test_canonical_id_throttling_gaps_charges_and_7day_trim(self):
        with tempfile.TemporaryDirectory() as tmp:
            hpath = Path(tmp) / "battery_history.json"
            store = BatteryHistoryStore(hpath)
            t0 = 1_700_000_000.0

            # 1) 双模统一 canonical_id（无线优先）
            self.assertEqual(
                canonical_device_history_id("vgn:usb:3554:fb3d", ("vgn:3554:fb3e",)),
                "vgn:3554:fb3e",
            )

            # 2) 首次轮询落盘 + 同值高频轮询节流不重复写盘 + 达到 30 分钟心跳稳定写入
            d_w = _make_dev("vgn:3554:fb3e", "VGN F2", 80, alt_ids=("vgn:usb:3554:fb3d",))
            self.assertTrue(store.record_poll([d_w], now_ts=t0))
            self.assertFalse(store.record_poll([d_w], now_ts=t0 + 25))
            self.assertFalse(store.record_poll([d_w], now_ts=t0 + 900))
            self.assertTrue(store.record_poll([d_w], now_ts=t0 + HEARTBEAT_INTERVAL_SEC + 10))

            # 3) 休眠/断连写入单一 gap 标记且绝不写 0%
            d_sleep = _make_dev("vgn:3554:fb3e", "VGN F2", None, online=False, asleep=True, stale=True)
            self.assertTrue(store.record_poll([d_sleep], now_ts=t0 + 4000))
            # 连续休眠不再写多余点
            self.assertFalse(store.record_poll([d_sleep], now_ts=t0 + 4200))

            # 4) 离线充电回血（重连净涨 >= 15%）自动更新上次充电至 XX%
            d_recharged = _make_dev("vgn:3554:fb3e", "VGN F2", 97, charging=False)
            self.assertTrue(store.record_poll([d_recharged], now_ts=t0 + 7200))
            pct, ts_at = store.get_charge_summary("vgn:3554:fb3e")
            self.assertEqual(pct, 97)
            self.assertEqual(ts_at, t0 + 7200)

            # 5) 切换 USB 有线充电并充满（alt_ids 映射到同一条记录）
            d_usb_chg = _make_dev("vgn:usb:3554:fb3d", "VGN F2", 99, mode="USB 有线", charging=True, alt_ids=("vgn:3554:fb3e",))
            self.assertTrue(store.record_poll([d_usb_chg], now_ts=t0 + 7600))
            d_usb_full = _make_dev("vgn:usb:3554:fb3d", "VGN F2", 100, mode="USB 有线", charging=True, full=True, alt_ids=("vgn:3554:fb3e",))
            self.assertTrue(store.record_poll([d_usb_full], now_ts=t0 + 8000))
            pct2, ts_at2 = store.get_charge_summary("vgn:usb:3554:fb3d", ("vgn:3554:fb3e",))
            self.assertEqual(pct2, 100)
            self.assertEqual(ts_at2, t0 + 8000)

            series_24 = store.get_history_series("vgn:3554:fb3e", range_hours=24, now_ts=t0 + 8100)
            self.assertGreaterEqual(series_24["valid_count"], 4)
            self.assertTrue(any(p.get("gap") for p in series_24["points"]))
            self.assertFalse(any((not p.get("gap")) and p.get("pct") == 0 for p in series_24["points"]))

            # 6) 滚动保留 7 天自动清理旧点位
            future = t0 + RETENTION_SECONDS + 10000
            store.record_poll([_make_dev("vgn:3554:fb3e", "VGN F2", 95)], now_ts=future)
            series_7d = store.get_history_series("vgn:3554:fb3e", range_hours=168, now_ts=future)
            self.assertEqual(series_7d["valid_count"], 1)

            # 验证持久化文件已写出且结构完整
            raw = json.loads(hpath.read_text(encoding="utf-8"))
            self.assertIn("vgn:3554:fb3e", raw["devices"])

    def test_relative_time_formatting_and_no_chart_lib_ui_contract(self):
        base_now = 1_700_050_000.0
        self.assertTrue(format_relative_charge_time(base_now, "zh-CN", now_ts=base_now).startswith("今天"))
        self.assertTrue(format_relative_charge_time(base_now, "en-US", now_ts=base_now).startswith("Today"))
        self.assertTrue(format_relative_charge_time(base_now - 86400, "en-US", now_ts=base_now).startswith("Yesterday"))

        html = (ROOT / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("echarts", html.lower())
        self.assertNotIn("chart.js", html.lower())
        self.assertNotIn("暂无充电记录", html)
        self.assertIn("main-history-panel", html)
        self.assertIn("main-card-caret", html)
        self.assertIn("history-svg", html)
        self.assertIn("get_device_battery_history", html)

        # 验证去除嵌套套娃外框与浅色层次
        devices_sec = html.split('id="page-devices"', 1)[1].split("</section>", 1)[0]
        self.assertIn('id="deviceMgrList"', devices_sec)
        self.assertNotIn('<div class="card">\n            <div id="deviceMgrList">', devices_sec)


class TestV320Icons(unittest.TestCase):
    EXPECTED_MOUSE_PATH = (
        "M12 2.5 C8.686 2.5 6 5.186 6 8.5 V15.5 C6 18.814 8.686 21.5 12 21.5 "
        "C15.314 21.5 18 18.814 18 15.5 V8.5 C18 5.186 15.314 2.5 12 2.5 Z "
        "M12 6 C11.448 6 11 6.448 11 7 V9.2 C11 9.752 11.448 10.2 12 10.2 "
        "C12.552 10.2 13 9.752 13 9.2 V7 C13 6.448 12.552 6 12 6 Z"
    )

    def test_six_builtin_filled_icons_distinct_and_clean(self):
        # 鼠标采用流畅对称胶囊外轮廓 + 居中滚轮镂空（无顶部中缝、无收腰）
        self.assertEqual(SVG_ICONS[KIND_MOUSE].count(" M"), 1)
        self.assertIn(self.EXPECTED_MOUSE_PATH, SVG_ICONS[KIND_MOUSE])
        mouse_svg_file = (ROOT / "src" / "battdock" / "assets" / "icons" / "mouse.svg").read_text(encoding="utf-8")
        self.assertIn(self.EXPECTED_MOUSE_PATH, mouse_svg_file)
        html = (ROOT / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn(self.EXPECTED_MOUSE_PATH, html)

        rendered = {}
        for k in (KIND_MOUSE, KIND_KEYBOARD, KIND_HEADSET, KIND_EARBUDS, KIND_GAMEPAD, KIND_SPEAKER):
            im = render_device_icon_pil(k, size=16, is_dark=False, color=(27, 27, 27, 255))
            try:
                rendered[k] = im.tobytes()
            finally:
                im.close()
        self.assertEqual(len(set(rendered.values())), 6)
        self.assertEqual(len(SVG_ICONS), 7)

        # 验证 48x48 鼠标图标中上部滚轮镂空、顶部中央无中缝、中腰不内收
        im_m = render_device_icon_pil(KIND_MOUSE, size=48, is_dark=False, color=(27, 27, 27, 255))
        try:
            # 顶部居中 (x=24, y=8 -> 对应 24x24 的 y=4.0) 应为实心（无顶部中缝）
            self.assertGreater(im_m.getpixel((24, 8))[3], 200)
            # 滚轮居中 (x=24, y=16 -> 对应 24x24 的 y=8.0) 应透明镂空
            self.assertLess(im_m.getpixel((24, 16))[3], 40)
            # 中腰高度 (y=24 -> y=12.0) 宽度应与上下一致（x=13..34 为实心，无内收腰）
            row_mid = sum(1 for x in range(48) if im_m.getpixel((x, 24))[3] > 128)
            row_upper = sum(1 for x in range(48) if im_m.getpixel((x, 18))[3] > 128)
            self.assertGreaterEqual(row_mid, row_upper)
        finally:
            im_m.close()


class TestV320I18nCompleteness(unittest.TestCase):
    def test_all_ui_and_python_i18n_keys_exist_and_non_empty(self):
        import re
        from battdock.i18n import _EN, _ZH, localize_connection_text, localize_status_text

        self.assertEqual(set(_ZH.keys()), set(_EN.keys()))
        for k in _ZH:
            self.assertTrue(str(_ZH[k]).strip(), f"Empty zh-CN value for key: {k}")
            self.assertTrue(str(_EN[k]).strip(), f"Empty en-US value for key: {k}")

        html = (ROOT / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        used_keys = set()
        for m in re.finditer(r'data-i18n(?:-[a-z]+)?="([^"]+)"', html):
            used_keys.add(m.group(1))
        for m in re.finditer(r'\bT\(\s*["\']([a-z0-9_.-]+)["\']', html):
            used_keys.add(m.group(1))
        for m in re.finditer(r'roleKey:\s*["\']([a-z0-9_.-]+)["\']', html):
            used_keys.add(m.group(1))

        for py_path in (ROOT / "src" / "battdock").rglob("*.py"):
            src = py_path.read_text(encoding="utf-8")
            for m in re.finditer(r'\btr\(\s*["\']([a-z0-9_.-]+)["\']', src):
                used_keys.add(m.group(1))

        self.assertGreater(len(used_keys), 150)
        missing_zh = sorted(k for k in used_keys if k not in _ZH)
        missing_en = sorted(k for k in used_keys if k not in _EN)
        self.assertEqual(missing_zh, [], f"Missing keys in zh-CN: {missing_zh}")
        self.assertEqual(missing_en, [], f"Missing keys in en-US: {missing_en}")

        # 验证 JS 代码区（排除注释与 _ZH_FALLBACK）无残留硬编码中文
        script = html.split("<script>", 1)[1].rsplit("</script>", 1)[0]
        script_no_fb = re.sub(r"const _ZH_FALLBACK = \{.*?\n  \};", "", script, flags=re.S)
        cn_re = re.compile(r"[\u4e00-\u9fff]+")
        leftover_cn = []
        for idx, line in enumerate(script_no_fb.splitlines(), 1):
            code_part = re.sub(r"//.*$", "", line)
            code_part = re.sub(r"/\*.*?\*/", "", code_part)
            if cn_re.search(code_part):
                leftover_cn.append((idx, code_part.strip()))
        self.assertEqual(leftover_cn, [], f"Leftover hardcoded Chinese in JS: {leftover_cn}")

        # 验证状态/连接文本英文映射无中文残留
        for zh_txt in ("读取失败", "电量不可读", "电量读取失败", "电量读取中", "休眠中", "暂不支持读取电量"):
            en_txt = localize_status_text(zh_txt, "en-US")
            self.assertFalse(cn_re.search(en_txt), f"Unlocalized status in en-US: {zh_txt} -> {en_txt}")
        for zh_conn in ("2.4GHz 无线", "蓝牙", "USB 有线", "无线"):
            en_conn = localize_connection_text(zh_conn, "en-US")
            self.assertFalse(cn_re.search(en_conn), f"Unlocalized conn in en-US: {zh_conn} -> {en_conn}")


class TestV320VgnWiredHealAndAntiSpike(unittest.TestCase):
    @staticmethod
    def _vgn_reply(pct: int, charging: bool = False, mv: int = 3980) -> list[int]:
        frame = [0] * 17
        frame[0] = 0x08
        frame[1] = 0x04
        frame[6] = int(pct)
        frame[7] = 1 if charging else 0
        frame[8] = (mv >> 8) & 0xFF
        frame[9] = mv & 0xFF
        return frame

    def test_vgn_wired_io_error_triggers_self_heal_rescan(self):
        from battdock.vgn_battery import VgnBatteryReader, VENDOR_COMPX

        reader = VgnBatteryReader()
        old_wireless = {
            "vendor_id": VENDOR_COMPX,
            "product_id": 0xFB3E,
            "usage_page": 0xFF02,
            "usage": 0x0002,
            "interface_number": 2,
            "path": b"vgn-old-24g",
            "product_string": "VGN Dragonfly F2 Pro Max",
        }
        new_wired = {
            "vendor_id": VENDOR_COMPX,
            "product_id": 0xFB3D,
            "usage_page": 0xFF02,
            "usage": 0x0002,
            "interface_number": 2,
            "path": b"vgn-new-wired",
            "product_string": "VGN Dragonfly F2 Pro Max",
        }

        def fake_query(path, max_attempts=2):
            if path == b"vgn-old-24g":
                return None, {"ok": False, "duration_ms": 2.0, "timeouts": 0, "retries": 0, "io_error": True, "skipped_backoff": False}
            if path == b"vgn-new-wired":
                return self._vgn_reply(78, charging=True, mv=4120), {
                    "ok": True, "duration_ms": 3.0, "timeouts": 0, "retries": 0, "io_error": False, "skipped_backoff": False
                }
            return None, {"ok": False, "duration_ms": 1.0, "timeouts": 1, "retries": 0, "io_error": False, "skipped_backoff": False}

        with mock.patch.object(reader, "_query_once", side_effect=fake_query), \
             mock.patch("battdock.vgn_battery.hid.enumerate", side_effect=lambda vid, pid: [new_wired] if vid == VENDOR_COMPX else []):
            readings = reader.read_all(hid_snapshot=[old_wireless], force=False)

        self.assertEqual(len(readings), 1)
        r = readings[0]
        self.assertTrue(r.online)
        self.assertTrue(r.charging)
        self.assertEqual(r.percent, 78)
        self.assertEqual(r.pid, 0xFB3D)
        self.assertEqual(r.connection_mode, "有线")
        self.assertTrue(reader.get_last_query_stats().get("healed_rescan"))

    def test_vgn_sibling_fallback_when_wired_handle_reads_empty(self):
        from battdock.vgn_battery import VgnBatteryReader, VENDOR_COMPX

        reader = VgnBatteryReader()
        wired_dev = {
            "vendor_id": VENDOR_COMPX,
            "product_id": 0xFB3D,
            "usage_page": 0xFF02,
            "usage": 0x0002,
            "interface_number": 2,
            "path": b"vgn-wired-empty",
            "product_string": "VGN Dragonfly F2 Pro Max",
        }
        wireless_dev = {
            "vendor_id": VENDOR_COMPX,
            "product_id": 0xFB3E,
            "usage_page": 0xFF02,
            "usage": 0x0002,
            "interface_number": 2,
            "path": b"vgn-24g-ok",
            "product_string": "VGN Dragonfly F2 Pro Max",
        }

        def fake_query(path, max_attempts=2):
            if path == b"vgn-wired-empty":
                return None, {"ok": False, "duration_ms": 2.0, "timeouts": 1, "retries": 1, "io_error": False, "skipped_backoff": False}
            if path == b"vgn-24g-ok":
                return self._vgn_reply(82, charging=False, mv=4010), {
                    "ok": True, "duration_ms": 2.0, "timeouts": 0, "retries": 0, "io_error": False, "skipped_backoff": False
                }
            return None, {"ok": False, "duration_ms": 1.0, "timeouts": 1, "retries": 0, "io_error": False, "skipped_backoff": False}

        with mock.patch.object(reader, "_query_once", side_effect=fake_query):
            readings = reader.read_all(hid_snapshot=[wired_dev, wireless_dev], force=True)

        self.assertEqual(len(readings), 1)
        self.assertTrue(readings[0].online)
        self.assertEqual(readings[0].percent, 82)
        self.assertEqual(readings[0].pid, 0xFB3E)

    def test_device_manager_same_round_self_heal_rescan_on_io_error(self):
        from battdock.providers.manager import DeviceManager
        from battdock.providers.base import BatteryProvider, DeviceBattery, KIND_MOUSE

        class FlakyHidProvider(BatteryProvider):
            name = "flaky_vgn"
            priority = 1

            def __init__(self):
                self._stats = {"ok": False, "io_error": False, "timeouts": 0, "retries": 0, "skipped_backoff": False}

            def poll(self, hid_snapshot=None, force=False):
                paths = [r.get("path") for r in (hid_snapshot or [])]
                if b"fresh-wired" in paths:
                    self._stats = {"ok": True, "io_error": False, "timeouts": 0, "retries": 0, "skipped_backoff": False}
                    return [
                        DeviceBattery(
                            device_id="vgn:usb:3554:fb3d",
                            name="VGN Dragonfly F2 Pro Max",
                            brand="VGN",
                            kind=KIND_MOUSE,
                            connection_mode="USB 有线",
                            percent=81,
                            charging=True,
                            connected=True,
                            online=True,
                            provider_name=self.name,
                            vid=0x3554,
                            pid=0xFB3D,
                            hid_path=b"fresh-wired",
                        )
                    ]
                self._stats = {"ok": False, "io_error": True, "timeouts": 0, "retries": 0, "skipped_backoff": False}
                return []

            def get_last_query_stats(self):
                return dict(self._stats)

        mgr = DeviceManager(providers=[FlakyHidProvider()])
        mgr._cached_hid_snapshot = [{"vendor_id": 0x3554, "product_id": 0xFB3E, "path": b"stale-24g"}]
        mgr._last_hid_scan_mono = time.monotonic()
        mgr._last_devices = [
            DeviceBattery(
                device_id="vgn:3554:fb3e",
                name="VGN Dragonfly F2 Pro Max",
                brand="VGN",
                kind=KIND_MOUSE,
                connection_mode="2.4GHz 无线",
                percent=80,
                connected=True,
                online=True,
                provider_name="flaky_vgn",
                vid=0x3554,
                pid=0xFB3E,
                hid_path=b"stale-24g",
            )
        ]

        fresh_row = {"vendor_id": 0x3554, "product_id": 0xFB3D, "path": b"fresh-wired"}
        with mock.patch.object(mgr, "_scan_hid", return_value=([fresh_row], None)) as scan_mock:
            devs = mgr.poll(reason="scheduled", force_rescan=False, force_query=False)

        self.assertEqual(scan_mock.call_count, 1)
        self.assertEqual(len(devs), 1)
        self.assertTrue(devs[0].online)
        self.assertTrue(devs[0].charging)
        self.assertEqual(devs[0].percent, 81)

    def test_battery_history_anti_voltage_spike_on_brief_plug_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = BatteryHistoryStore(Path(tmp) / "history.json")
            t0 = 1_700_100_000.0
            did = "vgn:3554:fb3e"
            usb_id = "vgn:usb:3554:fb3d"

            # 1) 无线正常放电在 60%
            store.record_poll([_make_dev(did, "VGN F2", 60, charging=False, alt_ids=(usb_id,))], now_ts=t0)
            # 2) 插线后 30s 内电压虚高跳报 95%
            store.record_poll([_make_dev(usb_id, "VGN F2", 95, mode="USB 有线", charging=True, alt_ids=(did,))], now_ts=t0 + 30)
            # 3) 60s 拔线首帧尚未完全回落报 88%，90s 稳定回落到 64%
            store.record_poll([_make_dev(did, "VGN F2", 88, charging=False, alt_ids=(usb_id,))], now_ts=t0 + 60)
            store.record_poll([_make_dev(did, "VGN F2", 64, charging=False, alt_ids=(usb_id,))], now_ts=t0 + 90)
            pct, _ = store.get_charge_summary(did)
            self.assertEqual(pct, 64)
            self.assertNotEqual(pct, 95)

            # 4) 超过 120s 稳定窗口后继续正常放电至 50%，不应再修改已锁定的上次充电记录 64%
            store.record_poll([_make_dev(did, "VGN F2", 50, charging=False, alt_ids=(usb_id,))], now_ts=t0 + 400)
            pct_locked, _ = store.get_charge_summary(did)
            self.assertEqual(pct_locked, 64)

            # 5) 短暂误插 40s 电压虚高跳到 100%，拔线回落至 51%（净增仅 1% < 3%），不覆盖旧记录 64%
            store.record_poll([_make_dev(usb_id, "VGN F2", 100, mode="USB 有线", charging=True, full=True, alt_ids=(did,))], now_ts=t0 + 430)
            store.record_poll([_make_dev(did, "VGN F2", 51, charging=False, alt_ids=(usb_id,))], now_ts=t0 + 460)
            pct_restored, _ = store.get_charge_summary(did)
            self.assertEqual(pct_restored, 64)


if __name__ == "__main__":
    unittest.main()
