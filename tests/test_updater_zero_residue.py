"""第 3 阶段专项单元测试：在线更新原地全覆盖、零残留清理、失败回滚、启动自愈扫尾与升级兼容。"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch
import zipfile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from battdock import app_config
from battdock.app_config import AppConfig, get_device_pref, set_device_pref, upsert_manual_device_rule
from battdock import brand
from battdock import device_icons as di
from battdock import mouse_battery_app as mba
from battdock import updater
def _run_ps_updater(script_text: str, ps_path: Path) -> subprocess.CompletedProcess[str]:
    ps_path.write_text(script_text, encoding="utf-8-sig")
    return subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(ps_path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )


class TestUpdaterZeroResidueAndRollback(unittest.TestCase):
    """1. 连续多版本原地全覆盖不累积目录、失败完整回滚与零残留即时清理。"""

    @unittest.skipUnless(sys.platform == "win32", "PowerShell 更新脚本实跑仅在 Windows 下执行")
    def test_consecutive_inplace_updates_leave_zero_residue_and_preserve_user_data(self):
        cmd_exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"
        if not cmd_exe.is_file():
            self.skipTest("缺少 cmd.exe 桩程序")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target_dir = root / "BattDockApp"
            target_dir.mkdir(parents=True)

            # 初始 v3.0.0 安装目录 + 旧版遗留 VGNMouseBattery.exe + 用户数据
            shutil.copy2(cmd_exe, target_dir / "BattDock.exe")
            (target_dir / "VGNMouseBattery.exe").write_bytes(b"legacy-exe")
            (target_dir / "_internal").mkdir()
            (target_dir / "_internal" / "v300_old.dll").write_bytes(b"v300")
            (target_dir / "config.json").write_text('{"theme":"dark","taskbar_strip_enabled":true}', encoding="utf-8")
            (target_dir / "custom_icons").mkdir()
            (target_dir / "custom_icons" / "avatar.png").write_bytes(b"png-avatar")
            (target_dir / "user_notes.txt").write_text("keep-me", encoding="utf-8")

            # 连续执行两轮原地覆盖更新：v3.0.0 -> v3.1.0 -> v3.2.0
            for ver, new_dll, old_dll in (
                ("v310", "v310_mid.dll", "v300_old.dll"),
                ("v320", "v320_new.dll", "v310_mid.dll"),
            ):
                work_root = root / f"BattDockUpdate_{ver}"
                extract_dir = work_root / "extracted"
                staged_dir = extract_dir / "BattDock"
                (staged_dir / "_internal").mkdir(parents=True)
                shutil.copy2(cmd_exe, staged_dir / "BattDock.exe")
                (staged_dir / "_internal" / new_dll).write_bytes(ver.encode("ascii"))
                (work_root / f"BattDock-{ver}.zip").write_bytes(b"zip-bytes")

                ps_path = root / f"battdock_apply_update_{ver}.ps1"
                script = updater.build_windows_updater_script(
                    staged_dir=staged_dir,
                    target_dir=target_dir,
                    pid=999991,  # 不存在的已退出旧 PID
                    work_root=work_root,
                    relaunch_args="/c exit 0",
                )
                proc = _run_ps_updater(script, ps_path)
                self.assertEqual(proc.returncode, 0, f"{ver} 更新脚本失败:\n{proc.stdout}\n{proc.stderr}")

                # 磁盘上永远只占 1 份程序文件，绝无旧版 DLL、回滚目录或下载/解压临时目录残留
                self.assertTrue((target_dir / "BattDock.exe").is_file())
                self.assertTrue((target_dir / "_internal" / new_dll).is_file())
                self.assertFalse((target_dir / "_internal" / old_dll).exists())
                self.assertFalse((target_dir / "VGNMouseBattery.exe").exists())
                self.assertEqual(list(target_dir.glob("._battdock_rollback_*")), [])
                self.assertFalse(work_root.exists())
                self.assertFalse(ps_path.exists())

            # 用户配置、自定义头像与无关文件 100% 保留
            self.assertEqual(json.loads((target_dir / "config.json").read_text(encoding="utf-8"))["theme"], "dark")
            self.assertEqual((target_dir / "custom_icons" / "avatar.png").read_bytes(), b"png-avatar")
            self.assertEqual((target_dir / "user_notes.txt").read_text(encoding="utf-8"), "keep-me")
            # 更新脚本末尾会重新拉起目标程序；等待其退出后再让 TemporaryDirectory 回收，
            # 避免 Windows 上刚启动的 cmd.exe 桩程序短暂占用 BattDock.exe 造成偶发清理失败。
            time.sleep(1.5)

    @unittest.skipUnless(sys.platform == "win32", "PowerShell 更新脚本实跑仅在 Windows 下执行")
    def test_failed_update_rolls_back_completely_and_cleans_temp_artifacts(self):
        cmd_exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"
        if not cmd_exe.is_file():
            self.skipTest("缺少 cmd.exe 桩程序")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target_dir = root / "BattDockApp"
            target_dir.mkdir(parents=True)
            shutil.copy2(cmd_exe, target_dir / "BattDock.exe")
            (target_dir / "_internal").mkdir()
            (target_dir / "_internal" / "stable.dll").write_bytes(b"stable-v300")
            (target_dir / "config.json").write_text('{"theme":"light"}', encoding="utf-8")

            # 构造缺少主程序 BattDock.exe 的异常更新包以触发自动回滚
            work_root = root / "BattDockUpdate_fail"
            staged_dir = work_root / "extracted" / "BattDock"
            (staged_dir / "_internal").mkdir(parents=True)
            (staged_dir / "_internal" / "broken.dll").write_bytes(b"broken")
            (work_root / "broken.zip").write_bytes(b"broken-zip")

            ps_path = root / "battdock_apply_update_fail.ps1"
            script = updater.build_windows_updater_script(
                staged_dir=staged_dir,
                target_dir=target_dir,
                pid=999992,
                work_root=work_root,
                relaunch_args="/c exit 0",
            )
            proc = _run_ps_updater(script, ps_path)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            time.sleep(0.2)

            # 完整回滚到原可用版本，且不留任何部分新文件、回滚目录、下载包或临时脚本
            self.assertTrue((target_dir / "BattDock.exe").is_file())
            self.assertTrue((target_dir / "_internal" / "stable.dll").is_file())
            self.assertFalse((target_dir / "_internal" / "broken.dll").exists())
            self.assertEqual(json.loads((target_dir / "config.json").read_text(encoding="utf-8"))["theme"], "light")
            self.assertEqual(list(target_dir.glob("._battdock_rollback_*")), [])
            self.assertFalse(work_root.exists())
            self.assertFalse(ps_path.exists())

    def test_failed_or_cancelled_install_worker_cleans_work_dir_immediately(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            with patch.object(mba, "load_config", return_value=AppConfig()):
                app = mba.MouseBatteryApp(start_hidden=True)
            app._push_state_to_ui = MagicMock()
            app._update_state.update(
                status="available",
                asset_url="https://example.test/BattDock-v3.1.0-Windows-x64-Portable.zip",
                asset_name="BattDock-v3.1.0-Windows-x64-Portable.zip",
                sha256_url="https://example.test/SHA256SUMS.txt",
            )

            expected_work = tmp_root / f"BattDockUpdate_{os.getpid()}"

            def _fake_download_creates_junk(asset_url, dest_zip, **_kw):
                dest_zip.parent.mkdir(parents=True, exist_ok=True)
                dest_zip.write_bytes(b"bad-zip")
                dest_zip.with_suffix(".zip.part").write_bytes(b"part")
                return dest_zip

            threads: list[threading.Thread] = []
            orig_thread = mba.threading.Thread

            def _capture_thread(*a, **kw):
                t = orig_thread(*a, **kw)
                threads.append(t)
                return t

            with patch.object(mba, "IS_FROZEN", True), \
                 patch.object(mba.tempfile, "gettempdir", return_value=str(tmp_root)), \
                 patch.object(mba, "download_update_asset", side_effect=_fake_download_creates_junk), \
                 patch.object(mba, "verify_downloaded_sha256", return_value=False), \
                 patch.object(mba.threading, "Thread", side_effect=_capture_thread):
                app.download_and_install_update()
                for t in threads:
                    t.join(timeout=3)

            self.assertEqual(app._update_state["status"], "error")
            self.assertFalse(expected_work.exists(), "SHA-256 校验失败后应立即清理临时工作目录")


class TestStartupSelfHealingAndUpgradeCompat(unittest.TestCase):
    """2. 启动自愈扫尾、严格白名单防误删与用户数据/命名兼容性核验。"""

    def test_startup_cleanup_removes_orphans_only_with_strict_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app_dir = root / "BattDock"
            temp_dir = root / "Temp"
            app_dir.mkdir()
            temp_dir.mkdir()

            now = 2_000_000.0
            old_ts = now - 600.0
            fresh_ts = now - 2.0

            # 1) 遗留回滚目录（已退出 PID，超出宽限期）-> 必须清理
            orphan_rb = app_dir / "._battdock_rollback_444444"
            (orphan_rb / "_internal").mkdir(parents=True)
            (orphan_rb / "BattDock.exe").write_bytes(b"old")
            os.utime(orphan_rb, (old_ts, old_ts))

            # 2) 仍在宽限期或活动 PID 的回滚目录 -> 必须保留
            fresh_rb = app_dir / "._battdock_rollback_555555"
            fresh_rb.mkdir()
            os.utime(fresh_rb, (fresh_ts, fresh_ts))

            active_rb = app_dir / "._battdock_rollback_666666"
            active_rb.mkdir()
            os.utime(active_rb, (old_ts, old_ts))

            # 3) 受保护的用户文件与程序文件 -> 绝对不可触碰
            (app_dir / "BattDock.exe").write_bytes(b"cur")
            (app_dir / "_internal").mkdir()
            (app_dir / "_internal" / "keep.dll").write_bytes(b"keep")
            (app_dir / "config.json").write_text('{"keep":true}', encoding="utf-8")
            (app_dir / "custom_icons").mkdir()
            (app_dir / "custom_icons" / "user.png").write_bytes(b"avatar")
            (app_dir / "my_personal_notes").mkdir()
            (app_dir / "my_personal_notes" / "readme.txt").write_text("ok", encoding="utf-8")

            # 4) %TEMP% 下的过期 BattDock 更新临时目录、脚本与分片 -> 必须清理
            orphan_work = temp_dir / "BattDockUpdate_444444"
            (orphan_work / "extracted").mkdir(parents=True)
            (orphan_work / "BattDock.zip").write_bytes(b"zip")
            os.utime(orphan_work, (old_ts, old_ts))

            orphan_ps1 = temp_dir / "battdock_apply_update_444444.ps1"
            orphan_ps1.write_text("echo old", encoding="utf-8")
            os.utime(orphan_ps1, (old_ts, old_ts))

            orphan_part = temp_dir / "BattDock-v3.1.0-Windows-x64-Portable.zip.part"
            orphan_part.write_bytes(b"part")
            os.utime(orphan_part, (old_ts, old_ts))

            orphan_seg = temp_dir / "BattDock-v3.1.0-Windows-x64-Portable.zip.part.seg2"
            orphan_seg.write_bytes(b"seg")
            os.utime(orphan_seg, (old_ts, old_ts))

            # 5) %TEMP% 中非 BattDock 更新临时文件或完整手动下载包 -> 绝不误删
            user_zip = temp_dir / "BattDock-v3.0.0-Windows-x64-Portable.zip"
            user_zip.write_bytes(b"manual-zip")
            os.utime(user_zip, (old_ts, old_ts))

            other_tmp = temp_dir / "other_program_temp"
            other_tmp.mkdir()
            os.utime(other_tmp, (old_ts, old_ts))

            res = updater.cleanup_stale_update_artifacts(
                app_dir=app_dir,
                temp_dir=temp_dir,
                min_age_sec=12.0,
                now_ts=now,
                active_pids={666666},
            )

            self.assertEqual(res["removed_rollback_dirs"], [str(orphan_rb)])
            self.assertEqual(res["removed_temp_dirs"], [str(orphan_work)])
            self.assertEqual(set(res["removed_temp_files"]), {str(orphan_ps1), str(orphan_part), str(orphan_seg)})

            self.assertFalse(orphan_rb.exists())
            self.assertFalse(orphan_work.exists())
            self.assertFalse(orphan_ps1.exists())
            self.assertFalse(orphan_part.exists())
            self.assertFalse(orphan_seg.exists())

            self.assertTrue(fresh_rb.exists())
            self.assertTrue(active_rb.exists())
            self.assertTrue((app_dir / "BattDock.exe").is_file())
            self.assertTrue((app_dir / "_internal" / "keep.dll").is_file())
            self.assertTrue((app_dir / "config.json").is_file())
            self.assertTrue((app_dir / "custom_icons" / "user.png").is_file())
            self.assertTrue((app_dir / "my_personal_notes" / "readme.txt").is_file())
            self.assertTrue(user_zip.is_file())
            self.assertTrue(other_tmp.is_dir())

    def test_upgrade_preserves_user_config_avatars_manual_rules_and_cleans_legacy_shortcuts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_path = root / "BattDock" / "config.json"
            cfg_path.parent.mkdir(parents=True)
            icons_dir = di.get_custom_icons_dir(config_path=cfg_path)

            src_avatar = root / "src_avatar.png"
            Image.new("RGBA", (64, 64), (10, 150, 240, 255)).save(src_avatar)
            avatar_ref = di.save_custom_icon_image(src_avatar, icons_dir=icons_dir)

            cfg = AppConfig(taskbar_strip_enabled=True)
            set_device_pref(
                cfg,
                "vgn:3554:fb3e",
                {
                    "alias": "主力无线鼠",
                    "order": 10,
                    "custom_tiers_enabled": True,
                    "custom_tiers": [35, 25, 12],
                    "custom_icon": avatar_ref,
                },
            )
            upsert_manual_device_rule(
                cfg,
                {
                    "rule_id": "manual:1",
                    "source": "hid",
                    "vid": 0x1234,
                    "pid": 0x5678,
                    "name": "Custom Mouse",
                    "kind": "mouse",
                    "connection_mode": "2.4G",
                },
            )

            with patch.object(app_config, "CONFIG_PATH", cfg_path), \
                 patch.object(app_config, "LEGACY_CONFIG_PATH", root / "VGNMouseBattery" / "config.json"):
                app_config.save_config(cfg)
                reloaded = app_config.load_config()

            pref = get_device_pref(reloaded, "vgn:3554:fb3e")
            self.assertTrue(reloaded.taskbar_strip_enabled)
            self.assertEqual(pref.alias, "主力无线鼠")
            self.assertEqual(pref.order, 10)
            self.assertTrue(pref.custom_tiers_enabled)
            self.assertEqual(pref.custom_tiers, [35, 25, 12])
            self.assertEqual(pref.custom_icon, avatar_ref)
            self.assertEqual(len(reloaded.manual_devices), 1)
            self.assertEqual(reloaded.manual_devices[0]["rule_id"], "manual:1")
            spec_type, spec_val = di.resolve_device_icon_spec("mouse", pref.custom_icon, icons_dir=icons_dir)
            self.assertEqual(spec_type, "file")
            self.assertTrue(Path(spec_val).is_file())

            # 清理旧快捷方式但不触碰 BattDock.lnk
            desktop = root / "Desktop"
            programs = root / "Programs"
            desktop.mkdir()
            programs.mkdir()
            (desktop / "VGNMouseBattery.lnk").write_bytes(b"old-lnk")
            (programs / "VGNMouseBattery.lnk").write_bytes(b"old-lnk")
            (desktop / "BattDock.lnk").write_bytes(b"new-lnk")
            removed = updater.cleanup_legacy_shortcuts(desktop_dir=desktop, programs_dir=programs)
            self.assertEqual(len(removed), 2)
            self.assertFalse((desktop / "VGNMouseBattery.lnk").exists())
            self.assertFalse((programs / "VGNMouseBattery.lnk").exists())
            self.assertTrue((desktop / "BattDock.lnk").exists())

            # 核验仓库与发布资产命名规则未被篡改
            self.assertEqual(brand.GITHUB_OWNER, "edwin99701")
            self.assertEqual(brand.GITHUB_REPO, "BattDock")
            self.assertEqual(brand.APP_EXE_NAME, "BattDock.exe")
            self.assertEqual(brand.GITHUB_REPO_URL, "https://github.com/edwin99701/BattDock")

    def test_app_startup_cleanup_method_invokes_updater_cleanup(self):
        with patch.object(mba, "load_config", return_value=AppConfig()):
            app = mba.MouseBatteryApp(start_hidden=True)

        with patch.object(mba, "IS_FROZEN", True), \
             patch.object(mba, "cleanup_stale_update_artifacts", return_value={"removed_rollback_dirs": []}) as mock_clean, \
             patch.object(mba, "migrate_legacy_autostart") as mock_auto, \
             patch.object(mba, "cleanup_legacy_shortcuts") as mock_lnk:
            app.run_startup_update_cleanup(min_age_sec=0.0)

        mock_clean.assert_called_once_with(app_dir=mba.APP_DIR, min_age_sec=0.0)
        mock_auto.assert_called_once_with(app.cfg.start_minimized_to_tray)
        mock_lnk.assert_called_once()


if __name__ == "__main__":
    unittest.main()
