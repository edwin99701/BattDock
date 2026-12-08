"""BattDock v3.2.2 电量趋势在线心跳与测试版数据目录共享回归测试。

覆盖：
1. 设备在线连续放电 3 小时且电量恒定 75%（5% 分档外设），后端每 30 分钟稳定写入 discharging 心跳点且零 gap，
   前端 `_segmentHistoryRuns` 与 `_buildHistoryChartHtml` 渲染连续蓝色放电实线、绝不误画灰色休眠虚线；
2. 短暂在线读失败不误写 gap；真正休眠/断连先收口再写单一 gap，与 >75 分钟超阈值断档一样渲染灰色虚线；
3. 连续充电稳定渲染绿色实线；
4. `-test` 预发布版默认共享正式版 `%LOCALAPPDATA%\\BattDock` 配置与历史数据目录，支持 `--data-dir` 与
   `BATTDOCK_DATA_DIR` 显式隔离，并继续严格禁止写入 Windows 开机自启注册表。
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from battdock import app_config as ac
from battdock import battery_history as bh
from battdock import brand
from battdock.battery_history import BatteryHistoryStore, HEARTBEAT_INTERVAL_SEC
from battdock.i18n import get_ui_translations
from battdock.providers.base import DeviceBattery, KIND_MOUSE, STATUS_VERIFIED


def _make_dev(
    device_id: str = "vgn:3554:fb3e",
    percent: int | None = 75,
    *,
    connected: bool = True,
    online: bool = True,
    asleep: bool = False,
    stale: bool = False,
    charging: bool = False,
    full: bool = False,
) -> DeviceBattery:
    return DeviceBattery(
        device_id=device_id,
        name="VGN Dragonfly F2 Pro Max",
        brand="VGN",
        kind=KIND_MOUSE,
        connection_mode="2.4G",
        provider_name="vgn_compx",
        percent=percent,
        connected=connected,
        online=online,
        asleep=asleep,
        stale=stale,
        charging=charging,
        full=full,
        support_status=STATUS_VERIFIED,
    )


def _extract_history_chart_js() -> str:
    html = (SRC / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
    m = re.search(
        r"(function _formatChartAxisTime\(.*?\n  \})\n\n  function _bindHistoryHover",
        html,
        re.S,
    )
    if not m:
        raise AssertionError("未能从 src/battdock/ui/index.html 提取电量趋势图 JS 函数")
    return m.group(1)


def _run_frontend_history_chart(cases: list[dict], lang: str = "zh-CN") -> dict:
    node = shutil.which("node")
    if not node:
        raise unittest.SkipTest("当前环境未安装 node，跳过前端 JS 真实执行校验")
    js_src = _extract_history_chart_js()
    translations = get_ui_translations(lang)
    driver = r"""
const fs = require("fs");
const payload = JSON.parse(fs.readFileSync(0, "utf8"));
const UI_TEXT = payload.translations || {};
let _mainChartSeq = 0;
function escHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
function T(key, vars) {
  let txt = Object.prototype.hasOwnProperty.call(UI_TEXT, key) ? String(UI_TEXT[key]) : String(key);
  if (vars && typeof vars === "object") {
    for (const [k, v] of Object.entries(vars)) {
      txt = txt.replaceAll(`{${k}}`, String(v));
    }
  }
  return txt;
}
""" + js_src + r"""
const out = {
  threshold: HISTORY_GAP_THRESHOLD_SEC,
  results: payload.cases.map((c) => {
    const runs = _segmentHistoryRuns(c.hist.points, c.gapThresholdSec);
    const html = _buildHistoryChartHtml(c.dev, c.hist, c.rangeHours || 24);
    return {
      name: c.name,
      runCount: runs.length,
      runLengths: runs.map((r) => r.length),
      html,
    };
  }),
};
process.stdout.write(JSON.stringify(out));
"""
    proc = subprocess.run(
        [node, "-e", driver],
        input=json.dumps({"translations": translations, "cases": cases}, ensure_ascii=False),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
        check=True,
    )
    return json.loads(proc.stdout)


class TestBatteryHistoryHeartbeatAndTrendSegmentation(unittest.TestCase):
    def test_3h_online_flat_discharging_records_30min_heartbeats_and_renders_solid_blue(self):
        self.assertEqual(HEARTBEAT_INTERVAL_SEC, 1800)
        with tempfile.TemporaryDirectory() as tmp:
            store = BatteryHistoryStore(Path(tmp) / "battery_history.json")
            t0 = 1_700_000_000.0
            dev = _make_dev(percent=75, charging=False)

            # 连续在线放电 3 小时（每 5 分钟轮询一次，电量始终停留在 75%）
            write_offsets: list[int] = []
            for minute in range(0, 181, 5):
                wrote = store.record_poll([dev], now_ts=t0 + minute * 60)
                if wrote:
                    write_offsets.append(minute)

            # 0, 30, 60, 90, 120, 150, 180 分钟共 7 个在线心跳点
            self.assertEqual(write_offsets, [0, 30, 60, 90, 120, 150, 180])

            series = store.get_history_series("vgn:3554:fb3e", range_hours=24, now_ts=t0 + 180 * 60)
            pts = series["points"]
            self.assertEqual(len(pts), 7)
            self.assertEqual(series["valid_count"], 7)
            self.assertFalse(any(p.get("gap") for p in pts))
            for idx, p in enumerate(pts):
                self.assertEqual(p["ts"], int(t0 + idx * 1800))
                self.assertEqual(p["pct"], 75)
                self.assertFalse(p["chg"])
                self.assertEqual(p["state"], "discharging")

            # 用真实前端分段与 SVG 生成函数验证渲染为连续蓝色实线，绝不出现休眠断开虚线
            res = _run_frontend_history_chart([
                {
                    "name": "flat_3h_discharge",
                    "dev": {"device_id": "vgn:3554:fb3e", "last_charged_pct": None},
                    "hist": series,
                    "rangeHours": 24,
                }
            ])
            self.assertEqual(res["threshold"], 75 * 60)
            item = res["results"][0]
            self.assertEqual(item["runCount"], 1)
            self.assertEqual(item["runLengths"], [7])
            self.assertIn('stroke="#3B82F6"', item["html"])
            self.assertNotIn('stroke-dasharray="4 4"', item["html"])
            self.assertNotIn("history-dash-line", item["html"])
            self.assertIn("history-dot-blue", item["html"])

    def test_transient_awake_read_miss_not_gap_while_real_sleep_and_disconnect_create_gap(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = BatteryHistoryStore(Path(tmp) / "battery_history.json")
            t0 = 1_700_000_000.0
            dev_online = _make_dev(percent=75, charging=False)
            dev_transient_miss = _make_dev(percent=None, connected=True, online=False, asleep=False, stale=True)
            dev_sleep = _make_dev(percent=None, connected=True, online=False, asleep=True, stale=True)
            dev_wake = _make_dev(percent=70, charging=False)
            dev_disc = _make_dev(percent=None, connected=False, online=False, asleep=False, stale=True)
            dev_back = _make_dev(percent=65, charging=False)

            self.assertTrue(store.record_poll([dev_online], now_ts=t0))
            # 第 15 分钟在线但电量不变 -> 节流不写盘但刷新 last_live_ts
            self.assertFalse(store.record_poll([dev_online], now_ts=t0 + 900))
            # 第 20 分钟短暂在线读失败（未休眠且仍连接）-> 绝不误写 gap
            self.assertFalse(store.record_poll([dev_transient_miss], now_ts=t0 + 1200))
            # 第 25 分钟恢复在线 75%
            self.assertFalse(store.record_poll([dev_online], now_ts=t0 + 1500))
            # 第 40 分钟真正进入休眠 -> 先在 last_live_ts(25m) 收口，再记 1 条 sleep gap
            self.assertTrue(store.record_poll([dev_sleep], now_ts=t0 + 2400))
            # 休眠期间重复轮询不重复写 gap
            self.assertFalse(store.record_poll([dev_sleep], now_ts=t0 + 2700))
            # 第 100 分钟唤醒到 70%
            self.assertTrue(store.record_poll([dev_wake], now_ts=t0 + 6000))
            # 第 120 分钟真正断开连接 -> 记 1 条 disconnected gap
            self.assertTrue(store.record_poll([dev_disc], now_ts=t0 + 7200))
            # 第 150 分钟重连 65%
            self.assertTrue(store.record_poll([dev_back], now_ts=t0 + 9000))

            series = store.get_history_series("vgn:3554:fb3e", range_hours=24, now_ts=t0 + 9000)
            pts = series["points"]
            gap_pts = [p for p in pts if p.get("gap")]
            self.assertEqual(len(gap_pts), 2)
            self.assertEqual(gap_pts[0].get("state"), "sleep")
            self.assertEqual(gap_pts[1].get("state"), "disconnected")
            # 确认休眠前已在 t0+1500 收口在线放电段
            self.assertEqual(pts[1]["ts"], int(t0 + 1500))
            self.assertEqual(pts[1]["pct"], 75)
            self.assertEqual(pts[1]["state"], "discharging")

            res = _run_frontend_history_chart([
                {
                    "name": "sleep_and_disconnect",
                    "dev": {"device_id": "vgn:3554:fb3e", "last_charged_pct": None},
                    "hist": series,
                    "rangeHours": 24,
                }
            ])
            item = res["results"][0]
            self.assertEqual(item["runCount"], 3)
            self.assertEqual(item["html"].count('stroke-dasharray="4 4"'), 2)
            self.assertIn("history-dash-line", item["html"])

    def test_frontend_threshold_boundary_and_charging_green_solid_line(self):
        t0 = 1_700_000_000
        cases = [
            {
                "name": "exact_75m_still_solid",
                "dev": {"device_id": "vgn:3554:fb3e", "last_charged_pct": None},
                "hist": {
                    "now_ts": t0 + 4500,
                    "cutoff_ts": t0 - 3600,
                    "valid_count": 2,
                    "points": [
                        {"ts": t0, "pct": 75, "chg": False, "state": "discharging"},
                        {"ts": t0 + 4500, "pct": 75, "chg": False, "state": "discharging"},
                    ],
                },
            },
            {
                "name": "over_75m_becomes_dashed_gap",
                "dev": {"device_id": "vgn:3554:fb3e", "last_charged_pct": None},
                "hist": {
                    "now_ts": t0 + 4501,
                    "cutoff_ts": t0 - 3600,
                    "valid_count": 2,
                    "points": [
                        {"ts": t0, "pct": 75, "chg": False, "state": "discharging"},
                        {"ts": t0 + 4501, "pct": 75, "chg": False, "state": "discharging"},
                    ],
                },
            },
            {
                "name": "continuous_charging_solid_green",
                "dev": {"device_id": "vgn:3554:fb3e", "last_charged_pct": None},
                "hist": {
                    "now_ts": t0 + 5400,
                    "cutoff_ts": t0 - 3600,
                    "valid_count": 4,
                    "points": [
                        {"ts": t0, "pct": 50, "chg": True, "state": "charging"},
                        {"ts": t0 + 1800, "pct": 70, "chg": True, "state": "charging"},
                        {"ts": t0 + 3600, "pct": 85, "chg": True, "state": "charging"},
                        {"ts": t0 + 5400, "pct": 95, "chg": True, "state": "charging"},
                    ],
                },
            },
        ]
        res = _run_frontend_history_chart(cases)
        by_name = {r["name"]: r for r in res["results"]}

        # 刚好 75 分钟（4500s）不误判为休眠断开
        self.assertEqual(by_name["exact_75m_still_solid"]["runCount"], 1)
        self.assertNotIn('stroke-dasharray="4 4"', by_name["exact_75m_still_solid"]["html"])
        self.assertIn('stroke="#3B82F6"', by_name["exact_75m_still_solid"]["html"])

        # 超过 75 分钟（4501s）才画灰色虚线
        self.assertEqual(by_name["over_75m_becomes_dashed_gap"]["runCount"], 2)
        self.assertIn('stroke-dasharray="4 4"', by_name["over_75m_becomes_dashed_gap"]["html"])
        self.assertIn("history-dash-line", by_name["over_75m_becomes_dashed_gap"]["html"])

        # 充电区间渲染绿色实线且无虚线
        chg_res = by_name["continuous_charging_solid_green"]
        self.assertEqual(chg_res["runCount"], 1)
        self.assertIn('stroke="#16A34A"', chg_res["html"])
        self.assertIn("history-dot-green", chg_res["html"])
        self.assertNotIn('stroke-dasharray="4 4"', chg_res["html"])
        self.assertNotIn("history-dash-line", chg_res["html"])


class TestPrereleaseDataDirSharingAndGuardrails(unittest.TestCase):
    def test_frozen_test_build_shares_release_data_dir_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_local = Path(tmp) / "LocalAppData"
            fake_exe_dir = Path(tmp) / "PortableTest"
            env = {"LOCALAPPDATA": str(fake_local)}

            release_dir, rel_explicit = ac.resolve_data_dir(
                argv=[],
                env=env,
                is_frozen=True,
                app_dir=fake_exe_dir,
                config_dir_name="BattDock",
                app_version="3.2.2",
            )
            test_dir, test_explicit = ac.resolve_data_dir(
                argv=[],
                env=env,
                is_frozen=True,
                app_dir=fake_exe_dir,
                config_dir_name="BattDock",
                app_version="3.2.2-test.2",
            )
            legacy_hook_dir, legacy_explicit = ac.resolve_data_dir(
                argv=[],
                env=env,
                is_frozen=True,
                app_dir=fake_exe_dir,
                config_dir_name="BattDock-v3.2.2-test.2",
                app_version="3.2.2-test.2",
            )

            expected = fake_local / "BattDock"
            self.assertEqual(release_dir, expected)
            self.assertEqual(test_dir, expected)
            self.assertEqual(legacy_hook_dir, expected)
            self.assertFalse(rel_explicit)
            self.assertFalse(test_explicit)
            self.assertFalse(legacy_explicit)

    def test_cli_and_env_override_isolate_data_dir_and_history_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            cli_dir = Path(tmp) / "cli_isolated"
            env_dir = Path(tmp) / "env_isolated"
            local_dir = Path(tmp) / "LocalAppData"

            # 1) --data-dir 优先级最高（支持空格与等号两种形式）
            d1, ex1 = ac.resolve_data_dir(
                argv=["--background", "--data-dir", str(cli_dir)],
                env={"LOCALAPPDATA": str(local_dir), ac.DATA_DIR_ENV_VAR: str(env_dir)},
                is_frozen=True,
                app_version="3.2.2-test.2",
            )
            self.assertEqual(d1, cli_dir.resolve())
            self.assertTrue(ex1)

            d2, ex2 = ac.resolve_data_dir(
                argv=[f"--data-dir={cli_dir}"],
                env={"LOCALAPPDATA": str(local_dir), ac.DATA_DIR_ENV_VAR: str(env_dir)},
                is_frozen=True,
                app_version="3.2.2-test.2",
            )
            self.assertEqual(d2, cli_dir.resolve())
            self.assertTrue(ex2)

            # 2) 未传 --data-dir 时，BATTDOCK_DATA_DIR 生效（供单测与 QA 隔离）
            d3, ex3 = ac.resolve_data_dir(
                argv=[],
                env={"LOCALAPPDATA": str(local_dir), ac.DATA_DIR_ENV_VAR: str(env_dir)},
                is_frozen=True,
                app_version="3.2.2-test.2",
            )
            self.assertEqual(d3, env_dir.resolve())
            self.assertTrue(ex3)

            # 3) battery_history.get_history_path() 跟随 app_config.DATA_DIR
            with patch.object(ac, "DATA_DIR", env_dir), \
                 patch.object(bh, "HISTORY_PATH", bh._INITIAL_HISTORY_PATH):
                self.assertEqual(bh.get_history_path(), env_dir / "battery_history.json")

    def test_test_artifacts_hook_preserves_config_dir_and_run_test_sets_isolation_env(self):
        src = (ROOT / "tools" / "test_artifacts.py").read_text(encoding="utf-8")
        # 运行时 hook 不再覆写 CONFIG_DIR_NAME，使测试便携包默认共享正式版目录
        self.assertNotIn("brand.CONFIG_DIR_NAME=", src)
        self.assertNotIn("brand.LEGACY_CONFIG_DIR_NAME=", src)
        # 仍保留测试版本号与独立自启键名标记
        self.assertIn("brand.APP_VERSION=", src)
        self.assertIn("brand.RUN_VALUE_NAME=", src)
        # 自动化测试框架 run_test 显式注入 BATTDOCK_DATA_DIR 隔离目录，绝不污染真实数据
        self.assertIn("BATTDOCK_DATA_DIR=", src)

    def test_prerelease_still_blocks_windows_autostart_registry_writes(self):
        real_open = ac.winreg.OpenKey

        def _forbid_run_reg(key, sub_key, *args, **kwargs):
            if str(sub_key).lower() == brand.RUN_REG_PATH.lower():
                raise AssertionError(f"预发布版禁止访问自启注册表项: {sub_key}")
            return real_open(key, sub_key, *args, **kwargs)

        with patch.object(brand, "APP_VERSION", "3.2.2-test.2"), \
             patch.object(ac, "IS_FROZEN", True), \
             patch.object(ac.winreg, "OpenKey", side_effect=_forbid_run_reg), \
             patch.object(ac.winreg, "SetValueEx", side_effect=AssertionError("禁止 SetValueEx")), \
             patch.object(ac.winreg, "DeleteValue", side_effect=AssertionError("禁止 DeleteValue")):
            self.assertFalse(ac.set_autostart(True))
            self.assertFalse(ac.set_autostart(False))
            self.assertFalse(ac.migrate_legacy_autostart())


if __name__ == "__main__":
    unittest.main()
