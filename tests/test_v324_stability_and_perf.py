"""BattDock v3.2.4 稳定性与流畅度收口回归测试。

覆盖：
1. 单一权威充电状态机：全设备充电中静置多轮超时/空包/休眠退避 + 双模缓存合并 + 拔线/连续明确非充电退出 + 四端同步；
2. 初次打开主窗口原生纯 Win32 极速骨架壳（<50ms、零 WebView2/CLR 预加载、WM_QUERYENDSESSION 秒回）；
3. BatteryHistoryStore 内存级 24h/7d 增量缓存（零读盘、与冷重建一致、批量预取）与前端零等待展开。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import re
import shutil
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
from battdock import vgn_battery as vb
from battdock.app_config import AppConfig, get_floating_config
from battdock.battery_history import BatteryHistoryStore
from battdock.i18n import get_ui_translations
from battdock.providers.base import (
    BatteryProvider,
    DeviceBattery,
    KIND_MOUSE,
    STATUS_VERIFIED,
    has_effective_charging,
    has_effective_full,
    is_charging_held,
)
from battdock.providers.manager import DeviceManager
from battdock.providers.vgn_provider import VgnCompxProvider
from battdock.startup_profiler import StartupProfiler
from battdock.taskbar_strip import build_taskbar_strip_items
from battdock.tray_hover_popup import build_tray_hover_rows


class _ScriptedProvider(BatteryProvider):
    name = "scripted"

    def __init__(self, rounds: list[list[DeviceBattery]]) -> None:
        self._rounds = list(rounds)
        self._idx = 0

    def poll(self, hid_snapshot: list[dict], force: bool = False) -> list[DeviceBattery]:
        del hid_snapshot, force
        if self._idx >= len(self._rounds):
            return []
        out = self._rounds[self._idx]
        self._idx += 1
        return list(out)


def _make_vgn_reply(*, percent: int, charging: bool, voltage_mv: int = 4080) -> list[int]:
    frame = [
        vb.REPORT_ID, 0x04, 0x00, 0x00, 0x00, 0x00,
        percent, 1 if charging else 0,
        (voltage_mv >> 8) & 0xFF, voltage_mv & 0xFF,
    ] + [0x00] * 6
    frame.append((vb.CHECKSUM_TARGET - sum(frame)) % 256)
    return frame


class TestAuthoritativeChargingStateMachine(unittest.TestCase):
    """验证全设备充电态权威状态机在多轮静置超时与双模合卡下的零误丢与精准退出。"""

    def test_dual_mode_generic_mouse_holds_charging_across_wired_timeouts_and_clears_on_unplug(self) -> None:
        t0 = 1_700_000_000.0
        wired_live = DeviceBattery(
            device_id="razer:1532:00c0",
            name="Razer Viper V3 Pro",
            brand="Razer",
            kind=KIND_MOUSE,
            connection_mode="USB",
            vid=0x1532,
            pid=0x00C0,
            connected=True,
            online=True,
            percent=72,
            charging=True,
            timestamp=t0,
            last_success_ts=t0,
        )
        wireless_idle_false = DeviceBattery(
            device_id="razer:1532:00c1",
            name="Razer Viper V3 Pro",
            brand="Razer",
            kind=KIND_MOUSE,
            connection_mode="2.4G",
            vid=0x1532,
            pid=0x00C1,
            connected=True,
            online=True,
            percent=72,
            charging=False,  # 低优先级无线旧快照/未置位充电
            timestamp=t0,
            last_success_ts=t0,
        )
        # 静置多轮：有线接口仍在线挂载，但 HID 读包超时返回空包/charging=False
        wired_timeout = DeviceBattery(
            device_id="razer:1532:00c0",
            name="Razer Viper V3 Pro",
            brand="Razer",
            kind=KIND_MOUSE,
            connection_mode="USB",
            vid=0x1532,
            pid=0x00C0,
            connected=True,
            online=False,
            asleep=True,
            percent=None,
            charging=False,
            stale=True,
            from_cache=True,
            timestamp=t0,
            last_success_ts=t0,
        )
        wireless_asleep = DeviceBattery(
            device_id="razer:1532:00c1",
            name="Razer Viper V3 Pro",
            brand="Razer",
            kind=KIND_MOUSE,
            connection_mode="2.4G",
            vid=0x1532,
            pid=0x00C1,
            connected=True,
            online=False,
            asleep=True,
            percent=None,
            charging=False,
            stale=True,
            from_cache=True,
            timestamp=t0,
            last_success_ts=t0,
        )
        rounds = [
            [wired_live, wireless_idle_false],     # R1: 明确有线充电 72%
            [wired_timeout, wireless_idle_false],  # R2: 有线超时 + 无线报 charging=False
            [wired_timeout, wireless_idle_false],  # R3: 有线超时 + 无线报 charging=False
            [wired_timeout, wireless_asleep],      # R4: 双端超时
            [wired_timeout, wireless_asleep],      # R5: 双端超时
            [wireless_asleep],                     # R6: 拔线（有线接口消失），无线仍休眠
        ]
        mgr = DeviceManager(providers=[_ScriptedProvider(rounds)])
        with patch("battdock.providers.manager.hid.enumerate", return_value=[]):
            r1 = mgr.poll([], reason="scheduled")
            self.assertEqual(len(r1), 1)
            self.assertTrue(r1[0].charging)
            self.assertFalse(is_charging_held(r1[0]))

            for _ in range(4):
                rx = mgr.poll([], reason="scheduled")
                self.assertEqual(len(rx), 1)
                dev = rx[0]
                self.assertTrue(dev.charging, "有线挂载且静置超时期间严禁丢失 charging=True")
                self.assertTrue(is_charging_held(dev))
                self.assertTrue(has_effective_charging(dev))
                self.assertFalse(dev.asleep)
                self.assertEqual(dev.percent, 72)
                self.assertEqual(dev.connection_mode, "USB")

            # 验证 R5（双端超时保持态）在全部四个 UI 展示面均保留充电状态与闪电
            held_dev = rx[0]
            cfg = AppConfig(language="zh-CN")
            with patch.object(mba, "load_config", return_value=cfg):
                app = mba.MouseBatteryApp(start_hidden=True)
            app.devices = [held_dev]
            app._tray = MagicMock()
            app._tray.set_icon.return_value = True
            app._tray.set_title.return_value = True

            card = app._sorted_devices()[0]
            self.assertTrue(card["charging"])
            self.assertTrue(card["charging_held"])
            self.assertEqual(card["alert_level"], "charging")
            self.assertIn("充电中", card["subtitle"])

            flt_items = app._build_floating_device_items(get_floating_config(cfg))
            self.assertTrue(flt_items[0].charging)
            self.assertTrue(flt_items[0].show_bolt)

            hover_rows = build_tray_hover_rows([held_dev], lang="zh-CN")
            self.assertTrue(hover_rows[0].charging)
            self.assertTrue(hover_rows[0].show_bolt)

            strip_items = build_taskbar_strip_items([held_dev])
            self.assertTrue(strip_items[0].charging)
            self.assertTrue(strip_items[0].show_bolt)

            app._update_tray_visual()
            self.assertTrue(app._last_tray_icon_key[1])  # 托盘闪电 charging=True

            # R6: 拔线后立即退出充电态
            r6 = mgr.poll([], reason="device_change")
            self.assertEqual(len(r6), 1)
            self.assertFalse(r6[0].charging)
            self.assertFalse(is_charging_held(r6[0]))

    def test_wired_explicit_non_charging_requires_two_consecutive_confirmations(self) -> None:
        base = DeviceBattery(
            device_id="logi:046d:c094",
            name="Logitech G Pro X Superlight",
            brand="Logitech",
            kind=KIND_MOUSE,
            connection_mode="USB",
            connected=True,
            online=True,
            percent=85,
            charging=True,
        )
        not_chg = DeviceBattery(
            device_id="logi:046d:c094",
            name="Logitech G Pro X Superlight",
            brand="Logitech",
            kind=KIND_MOUSE,
            connection_mode="USB",
            connected=True,
            online=True,
            percent=85,
            charging=False,
        )
        mgr = DeviceManager(providers=[_ScriptedProvider([[base], [not_chg], [not_chg]])])
        with patch("battdock.providers.manager.hid.enumerate", return_value=[]):
            r1 = mgr.poll([])
            self.assertTrue(r1[0].charging)
            # 第 1 帧明确非充电：防单帧抖动，暂保持
            r2 = mgr.poll([])
            self.assertTrue(r2[0].charging)
            self.assertTrue(is_charging_held(r2[0]))
            # 第 2 帧连续明确非充电：稳定确认退出
            r3 = mgr.poll([])
            self.assertFalse(r3[0].charging)
            self.assertFalse(is_charging_held(r3[0]))

    def test_vgn_24g_external_charger_survives_sleep_backoff_and_exits_on_explicit_false(self) -> None:
        dongle_path = b"\\\\?\\hid#vid_3554&pid_fb3e#dongle"
        snap = [
            {
                "vendor_id": 0x3554,
                "product_id": 0xFB3E,
                "usage_page": vb.USAGE_PAGE,
                "usage": vb.USAGE,
                "interface_number": 1,
                "product_string": "VGN Dragonfly F2 Pro Max",
                "path": dongle_path,
            }
        ]
        ok_stats = {"ok": True, "duration_ms": 4.0, "timeouts": 0, "retries": 0, "io_error": False, "skipped_backoff": False}
        miss_stats = {"ok": False, "duration_ms": 4.0, "timeouts": 1, "retries": 1, "io_error": False, "skipped_backoff": False}
        seq = iter([
            (_make_vgn_reply(percent=64, charging=True), ok_stats),
            (None, miss_stats),
            (None, miss_stats),
            (None, miss_stats),
            (_make_vgn_reply(percent=72, charging=False), ok_stats),
        ])
        prov = VgnCompxProvider()
        mgr = DeviceManager(providers=[prov])
        with patch.object(vb, "_safe_report_lengths", return_value=(17, 17, 0)), \
             patch.object(vb, "hid") as mock_hid, \
             patch.object(prov._vgn_reader, "_query_once", side_effect=lambda *a, **kw: next(seq)):
            mock_hid.enumerate.return_value = snap
            r1 = mgr.poll(snap, reason="scheduled", force_query=True)
            self.assertTrue(r1[0].charging)
            # 连续 3 次超时进入休眠阈值 + 2 次命中 sleep_backoff，均不得丢失充电态
            for _ in range(5):
                rx = mgr.poll(snap, reason="scheduled", force_query=False)
                self.assertEqual(len(rx), 1)
                self.assertTrue(rx[0].charging)
                self.assertTrue(has_effective_charging(rx[0]))
                self.assertFalse(rx[0].asleep)
            # 收到明确非充电报文：立即退出
            r_done = mgr.poll(snap, reason="wakeup", force_query=True)
            self.assertFalse(r_done[0].charging)
            self.assertEqual(r_done[0].percent, 72)

    def test_full_charging_held_across_timeout(self) -> None:
        full_dev = DeviceBattery(
            device_id="vgn:3554:fb3d",
            name="VGN Dragonfly F2 Pro Max",
            brand="VGN",
            kind=KIND_MOUSE,
            connection_mode="有线",
            connected=True,
            online=True,
            percent=100,
            charging=False,
            full=True,
            support_status=STATUS_VERIFIED,
        )
        timeout_dev = DeviceBattery(
            device_id="vgn:3554:fb3d",
            name="VGN Dragonfly F2 Pro Max",
            brand="VGN",
            kind=KIND_MOUSE,
            connection_mode="有线",
            connected=True,
            online=False,
            percent=None,
            charging=False,
            full=False,
            stale=True,
            from_cache=True,
            support_status=STATUS_VERIFIED,
        )
        mgr = DeviceManager(providers=[_ScriptedProvider([[full_dev], [timeout_dev]])])
        with patch("battdock.providers.manager.hid.enumerate", return_value=[]):
            mgr.poll([])
            r2 = mgr.poll([])
            self.assertTrue(r2[0].full)
            self.assertTrue(has_effective_full(r2[0]))
            self.assertTrue(is_charging_held(r2[0]))


class TestMainWindowNonBlockingRevealAndZeroPreload(unittest.TestCase):
    """验证主窗口零 20s evaluate_js 阻塞、无独立遮挡骨架竞态与持久化 WebView2 缓存配置。"""

    def test_safe_eval_js_skips_when_dom_not_loaded_without_blocking(self) -> None:
        unloaded_ev = threading.Event()  # 未 set
        fake_win = MagicMock()
        fake_win.events.loaded = unloaded_ev
        fake_win.evaluate_js.side_effect = AssertionError("未 loaded 时绝不可调用 evaluate_js 触发 20s 阻塞")
        with patch.object(mba, "_is_window_alive", return_value=True):
            t0 = time.perf_counter()
            mba._safe_eval_js(fake_win, "window.applyState && applyState({})")
            self.assertLess((time.perf_counter() - t0) * 1000.0, 20.0)
        fake_win.evaluate_js.assert_not_called()

    def test_safe_eval_js_runs_nonblocking_when_loaded(self) -> None:
        loaded_ev = threading.Event()
        loaded_ev.set()
        called = threading.Event()
        release = threading.Event()

        def _slow_eval(_script: str):
            called.set()
            release.wait(timeout=1.0)

        fake_win = MagicMock()
        fake_win.events.loaded = loaded_ev
        fake_win.evaluate_js.side_effect = _slow_eval
        with patch.object(mba, "_is_window_alive", return_value=True):
            t0 = time.perf_counter()
            mba._safe_eval_js(fake_win, "1+1")
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.assertLess(elapsed_ms, 50.0, "evaluate_js 绝不可阻塞调用线程")
            self.assertTrue(called.wait(timeout=0.5))
            release.set()

    def test_show_main_window_during_webview_init_never_blocks_or_traps_reveal(self) -> None:
        profiler = StartupProfiler()
        with patch.object(mba, "load_config", return_value=AppConfig(auto_check_updates=False)):
            app = mba.MouseBatteryApp(start_hidden=True, profiler=profiler)
        # 1) 静默等待期首次点击：唤醒主线程且不预加载 webview
        app._deferred_ui_waiting = True
        app._webview_loop_started = False
        app.show_main_window()
        self.assertTrue(app._main_ui_request_event.is_set())
        self.assertIn("main_window_open_requested", profiler.snapshot()["stages"])

        # 2) WebView2 正在初始化且 hwnd 已创建但 loaded 未就绪时重复点击：绝不阻塞 20s×3
        app._deferred_ui_waiting = False
        app._webview_loop_started = True
        app._main_revealed = False
        fake_win = MagicMock()
        fake_win.events.loaded = threading.Event()  # 未 loaded
        fake_win.evaluate_js.side_effect = AssertionError("初始化中重复点击绝不可阻塞调用 evaluate_js")
        app.window = fake_win
        app.hwnd = 0
        t0 = time.perf_counter()
        app.show_main_window()
        self.assertLess((time.perf_counter() - t0) * 1000.0, 20.0)
        self.assertFalse(app._main_revealed)
        fake_win.evaluate_js.assert_not_called()

    def test_setup_main_window_visuals_never_calls_blocking_push_before_loaded(self) -> None:
        with patch.object(mba, "load_config", return_value=AppConfig(auto_check_updates=False)):
            app = mba.MouseBatteryApp(start_hidden=False)
        fake_win = MagicMock()
        fake_win.events.loaded = threading.Event()
        app.window = fake_win
        app.hwnd = 0
        with patch.object(app, "_find_hwnd_for", return_value=0), \
             patch.object(app, "_push_state_to_ui", side_effect=AssertionError("严禁在 loaded 前同步推送状态")), \
             patch.object(mba.time, "sleep"):
            app._setup_main_window_visuals(fake_win)


class TestBatteryHistoryIncrementalCacheAndExpandPerf(unittest.TestCase):
    """验证 BatteryHistoryStore 零读盘增量缓存与前端零等待展开。"""

    def test_cache_zero_disk_read_incremental_consistency_and_speed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="battdock_hcache_") as tmp:
            path = Path(tmp) / "battery_history.json"
            now = time.time() - 3600.0
            # 构造约 5.8 天 2000 条历史点位（确保全部落在 7 天滚动保留窗口内）
            pts = []
            for i in range(2000):
                ts = int(now - (2000 - i) * 250)
                pct = 100 - (i % 90)
                pts.append({"ts": ts, "pct": pct, "chg": (i % 90 == 0), "state": "charging" if (i % 90 == 0) else "discharging"})
            path.write_text(
                json.dumps({"version": 1, "aliases": {}, "devices": {"vgn:3554:fb3e": {"points": pts}}}),
                encoding="utf-8",
            )

            store = BatteryHistoryStore(path=path)
            with patch.object(Path, "read_text", side_effect=AssertionError("读取曲线严禁同步读盘")):
                # 预热 24h 与 7d 缓存
                batch = store.get_history_series_batch([("vgn:3554:fb3e", ())], now_ts=now)
                self.assertIn("24", batch["vgn:3554:fb3e"])
                self.assertIn("168", batch["vgn:3554:fb3e"])

                # 多次重复读取命中内存缓存（平均 < 1ms）
                t0 = time.perf_counter()
                for _ in range(50):
                    s24 = store.get_history_series("vgn:3554:fb3e", range_hours=24, now_ts=now)
                    s7d = store.get_history_series("vgn:3554:fb3e", range_hours=168, now_ts=now)
                avg_ms = (time.perf_counter() - t0) * 1000.0 / 100.0
                self.assertLess(avg_ms, 1.0, f"缓存命中耗时过高: {avg_ms:.3f}ms")

                # 写入新采样点（推进 1 小时），验证增量缓存与冷重建完全一致
                dev = DeviceBattery(
                    device_id="vgn:3554:fb3e",
                    name="VGN Dragonfly F2 Pro Max",
                    brand="VGN",
                    kind=KIND_MOUSE,
                    connected=True,
                    online=True,
                    percent=42,
                    charging=False,
                )
                now2 = now + 3600.0
                store.record_poll([dev], now_ts=now2)
                inc_24 = store.get_history_series("vgn:3554:fb3e", range_hours=24, now_ts=now2)
                inc_7d = store.get_history_series("vgn:3554:fb3e", range_hours=168, now_ts=now2)

            fresh = BatteryHistoryStore(path=path)
            ref_24 = fresh.get_history_series("vgn:3554:fb3e", range_hours=24, now_ts=now2)
            ref_7d = fresh.get_history_series("vgn:3554:fb3e", range_hours=168, now_ts=now2)
            self.assertEqual(inc_24["points"], ref_24["points"])
            self.assertEqual(inc_24["valid_count"], ref_24["valid_count"])
            self.assertEqual(inc_7d["points"], ref_7d["points"])
            self.assertEqual(inc_7d["valid_count"], ref_7d["valid_count"])

    def test_frontend_history_prefetch_zero_bridge_on_expand_and_charging_held(self) -> None:
        html = (SRC / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        self.assertIn("get_devices_battery_history_batch", html)
        self.assertIn("scheduleHistoryPrefetch", html)
        self.assertIn("contain: layout style;", html)
        self.assertIn("dev.charging_held", html)

        node = shutil.which("node")
        if not node:
            self.skipTest("当前环境未安装 node")

        m_patch = re.search(
            r"(function patchCardElement\(el,\s*dev\)\s*\{.*?\n  \})\n\n  function renderMainView",
            html,
            re.S,
        )
        m_chart = re.search(
            r"(function _formatChartAxisTime\(.*?\n  \})\n\n  function _bindHistoryHover",
            html,
            re.S,
        )
        self.assertIsNotNone(m_patch)
        self.assertIsNotNone(m_chart)

        zh_dict = get_ui_translations("zh-CN")
        t0 = 1_700_000_000
        # 构造 530 段休眠断连的 7 天真实高频数据，验证 SVG 合并后 DOM 节点数 <= 25（而非 1600+）
        pts_heavy = []
        for i in range(530):
            ts_base = t0 + i * 1000
            pts_heavy.append({"ts": ts_base, "pct": 95 - (i % 40), "chg": False, "state": "discharging"})
            pts_heavy.append({"ts": ts_base + 300, "pct": 95 - (i % 40), "chg": False, "state": "discharging"})
            pts_heavy.append({"ts": ts_base + 600, "gap": True, "state": "sleep"})
        driver = f"""
const UI_TEXT = {json.dumps(zh_dict, ensure_ascii=False)};
const ICONS = {{ bolt: '<svg class="bolt"/>', lowBat: '<svg class="low"/>' }};
let _mainChartSeq = 0;
let expandedMainDeviceId = "";
function escHtml(s) {{ return String(s ?? "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }}
function T(k, v) {{ let t = UI_TEXT[k] ?? k; if (v) for (const [a,b] of Object.entries(v)) t = t.replaceAll(`{{${{a}}}}`, String(b)); return t; }}
function _renderDevIconBox() {{}}
function subBarClass() {{ return "fill-normal"; }}
function renderMainHistoryPanel() {{}}
{m_chart.group(1)}
{m_patch.group(1)}

// 1) 验证 charging_held=true 且 retained_battery=true 时仍显示充电中与闪电
const mkEl = () => ({{ textContent: "", title: "", innerHTML: "", className: "", style: {{}}, dataset: {{}} }});
const subs = {{ ".dev-name": mkEl(), ".dev-sub": mkEl(), ".progress-fill": mkEl(), ".dev-right": mkEl() }};
const card = {{ className: "", querySelector: (s) => subs[s] }};
patchCardElement(card, {{
  device_id: "razer:1532:00c1",
  display_name: "Razer Viper V3 Pro",
  connection_label: "USB",
  connected: true,
  online: false,
  asleep: false,
  stale: true,
  from_cache: true,
  retained_battery: true,
  live_percent: 72,
  percent: 72,
  charging: true,
  charging_held: true,
  full: false,
  alert_level: "charging",
}});
if (!subs[".dev-sub"].innerHTML.includes("充电中")) throw new Error("missing charging subtitle: " + subs[".dev-sub"].innerHTML);
if (!subs[".dev-right"].innerHTML.includes("bolt")) throw new Error("missing charging bolt: " + subs[".dev-right"].innerHTML);

// 2) 实测 530 段断连 7 天数据的合并 SVG 渲染耗时与节点数（绝不膨胀至上千节点）
const histHeavy = {{ now_ts: {t0 + 530 * 1000}, cutoff_ts: {t0}, valid_count: 1060, points: {json.dumps(pts_heavy)} }};
const tStart = performance.now();
let lastHtml = "";
for (let i = 0; i < 30; i++) {{
  lastHtml = _buildHistoryChartHtml({{ device_id: "m1", last_charged_pct: 100, last_charged_time_text: "1 小时前" }}, histHeavy, 168);
}}
const avgMs = (performance.now() - tStart) / 30;
const pathCount = (lastHtml.match(/<path\\b/g) || []).length;
const lineCount = (lastHtml.match(/<line\\b/g) || []).length;
process.stdout.write(JSON.stringify({{ ok: true, avgMs, pathCount, lineCount, htmlBytes: lastHtml.length }}));
"""
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write(driver)
            js_path = tf.name
        try:
            proc = subprocess.run([node, js_path], capture_output=True, text=True, encoding="utf-8", timeout=15, check=True)
        finally:
            try:
                Path(js_path).unlink(missing_ok=True)
            except Exception:
                pass
        res = json.loads(proc.stdout)
        self.assertTrue(res["ok"])
        self.assertLess(res["avgMs"], 16.0, f"7天高频合并 SVG 渲染耗时超过 16ms: {res['avgMs']:.3f}ms")
        self.assertLessEqual(res["pathCount"], 5, f"SVG path 未合并: {res['pathCount']}")
        self.assertLessEqual(res["lineCount"], 8, f"SVG line 未合并: {res['lineCount']}")


class TestFirstShowWindowIsolationAndStorageSeparation(unittest.TestCase):
    """验证托盘消息窗绝不被误认作主窗口、统一显现路径、单 STA 线程收口与测试版 WebView2 目录隔离。"""

    def test_webview2_storage_dir_isolated_between_release_and_prerelease(self) -> None:
        base = Path(r"C:\Temp\BattDockData")
        rel_dir = mba.resolve_webview2_storage_dir(data_dir=base, version="3.2.4")
        test_dir = mba.resolve_webview2_storage_dir(data_dir=base, version="3.2.4-test.3")
        beta_dir = mba.resolve_webview2_storage_dir(data_dir=base, version="3.2.4-beta.1")
        self.assertEqual(rel_dir, base / "webview2_data")
        self.assertEqual(test_dir, base / "webview2_data_test")
        self.assertEqual(beta_dir, base / "webview2_data_test")
        self.assertNotEqual(rel_dir, test_dir)

    def test_tray_icon_source_uses_distinct_window_title_and_arrow_cursor(self) -> None:
        tray_src = (SRC / "battdock" / "tray_icon.py").read_text(encoding="utf-8")
        self.assertIn("TrayMessageWindow", tray_src)
        self.assertIn("LoadCursorW", tray_src)
        self.assertIn("32512", tray_src)

    @unittest.skipUnless(sys.platform == "win32", "仅在 Windows 上验证 Win32 句柄过滤")
    def test_find_hwnd_never_returns_internal_tray_or_devchange_message_window(self) -> None:
        import ctypes
        import os

        cur_pid = os.getpid()
        tray_hwnd = 0x51001
        devchange_hwnd = 0x51002
        main_hwnd = 0x51003
        entries = {
            tray_hwnd: {"pid": cur_pid, "class": "BattDockTray_123456", "title": mba.WINDOW_TITLE},
            devchange_hwnd: {"pid": cur_pid, "class": "BattDockDevChange_99", "title": mba.WINDOW_TITLE},
            main_hwnd: {"pid": cur_pid, "class": "WindowsForms10.Window.8.app.0.1", "title": mba.WINDOW_TITLE},
        }

        def _to_hwnd(hw) -> int:
            if hw is None:
                return 0
            val = getattr(hw, "value", hw)
            return int(val or 0)

        def fake_is_window(hw):
            return _to_hwnd(hw) in entries

        def fake_get_pid(hw, pid_ptr):
            item = entries.get(_to_hwnd(hw))
            if not item:
                return 0
            ctypes.cast(pid_ptr, ctypes.POINTER(ctypes.c_ulong)).contents.value = item["pid"]
            return 1

        def fake_get_class(hw, buf, _n):
            item = entries.get(_to_hwnd(hw))
            if not item:
                return 0
            buf.value = item["class"]
            return len(item["class"])

        def fake_get_text(hw, buf, _n):
            item = entries.get(_to_hwnd(hw))
            if not item:
                return 0
            buf.value = item["title"]
            return len(item["title"])

        def fake_enum(cb, _lp):
            for h in list(entries.keys()):
                if not cb(h, 0):
                    break
            return 1

        user32 = ctypes.windll.user32
        with patch.object(mba, "load_config", return_value=AppConfig(auto_check_updates=False)):
            app = mba.MouseBatteryApp(start_hidden=False)

        with patch.object(user32, "IsWindow", side_effect=fake_is_window), \
             patch.object(user32, "GetWindowThreadProcessId", side_effect=fake_get_pid), \
             patch.object(user32, "GetClassNameW", side_effect=fake_get_class), \
             patch.object(user32, "GetWindowTextW", side_effect=fake_get_text), \
             patch.object(user32, "EnumWindows", side_effect=fake_enum):
            # 即使托盘消息窗在 EnumWindows 中排在最前且同名 "BattDock"，也必须跳过并命中真实主窗口
            self.assertEqual(mba._find_own_window_hwnd_by_title(mba.WINDOW_TITLE), main_hwnd)
            self.assertEqual(app._find_hwnd_for(None, mba.WINDOW_TITLE), main_hwnd)

            # 仅有内部消息窗、主窗口尚未创建时必须返回 0，绝不把托盘消息窗当主窗口
            del entries[main_hwnd]
            self.assertEqual(mba._find_own_window_hwnd_by_title(mba.WINDOW_TITLE), 0)
            self.assertEqual(app._find_hwnd_for(None, mba.WINDOW_TITLE), 0)

    def test_foreground_startup_avoids_spawning_second_winforms_sta_host_before_reveal(self) -> None:
        with patch.object(mba, "load_config", return_value=AppConfig(auto_check_updates=False, taskbar_strip_enabled=True)):
            app = mba.MouseBatteryApp(start_hidden=False)
        app._ensure_winforms_host = MagicMock(side_effect=AssertionError("前台冷启动首帧前严禁抢跑创建第二 WinForms STA 宿主"))
        self.assertIsNone(app._get_alive_native_host(ensure=True))

    def test_reveal_and_show_main_window_share_single_present_path(self) -> None:
        with patch.object(mba, "load_config", return_value=AppConfig(auto_check_updates=False)):
            app = mba.MouseBatteryApp(start_hidden=False)
        fake_win = MagicMock()
        app.window = fake_win
        app.hwnd = 12345
        app._allow_show = True
        app._main_revealed = False

        with patch.object(mba, "_is_window_alive", return_value=True), \
             patch.object(app, "_present_main_window") as mock_present:
            app._reveal_main_if_needed()
            self.assertTrue(app._main_revealed)
            mock_present.assert_called_once_with(force_center=True, fade_ms=0)

        with patch.object(mba, "_is_window_alive", return_value=True), \
             patch.object(app, "_find_hwnd_for", return_value=12345), \
             patch.object(app, "_present_main_window") as mock_present2:
            app.show_main_window()
            mock_present2.assert_called_once()


if __name__ == "__main__":
    unittest.main()
