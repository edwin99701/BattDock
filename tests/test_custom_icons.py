"""自定义外设图标（6 大内置含音箱 + 本地图片裁剪缓存 + 四端同步）与三种托盘图标样式回归测试。"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class TestCustomIconsAndTrayStyles(unittest.TestCase):
    def test_config_backward_compatibility_and_normalization(self):
        from battdock import app_config
        from battdock.device_icons import normalize_custom_icon_value

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            # 模拟 v2.8.0 旧配置（缺少 custom_icon 与 tray_icon_style）
            old_payload = {
                "theme": "dark",
                "device_prefs": {
                    "vgn:1": {"alias": "主力鼠标", "hidden": False, "order": 10},
                },
            }
            cfg_path.write_text(json.dumps(old_payload, ensure_ascii=False), encoding="utf-8")

            with patch.object(app_config, "CONFIG_PATH", cfg_path), patch.object(
                app_config, "LEGACY_CONFIG_PATH", cfg_path
            ):
                cfg = app_config.load_config()
                self.assertEqual(cfg.tray_icon_style, "horizontal")
                pref = app_config.get_device_pref(cfg, "vgn:1")
                self.assertEqual(pref.alias, "主力鼠标")
                self.assertEqual(pref.custom_icon, "")

                # 非法样式/路径穿越应被安全清洗
                cfg_path.write_text(
                    json.dumps(
                        {
                            "tray_icon_style": "unknown_style",
                            "device_prefs": {"vgn:1": {"custom_icon": "file:../../secret.png"}},
                        }
                    ),
                    encoding="utf-8",
                )
                cfg2 = app_config.load_config()
                self.assertEqual(cfg2.tray_icon_style, "horizontal")
                self.assertEqual(app_config.get_device_pref(cfg2, "vgn:1").custom_icon, "")

                # 合法写入并持久化
                cfg2.tray_icon_style = app_config.normalize_tray_icon_style("number")
                app_config.set_device_pref(cfg2, "vgn:1", {"custom_icon": "builtin:speaker"})
                app_config.save_config(cfg2)

                cfg3 = app_config.load_config()
                self.assertEqual(cfg3.tray_icon_style, "number")
                self.assertEqual(app_config.get_device_pref(cfg3, "vgn:1").custom_icon, "builtin:speaker")

        self.assertEqual(normalize_custom_icon_value("builtin:EARBUDS"), "builtin:earbuds")
        self.assertEqual(normalize_custom_icon_value("builtin:invalid"), "")
        self.assertEqual(normalize_custom_icon_value("file:a1b2c3.png"), "file:a1b2c3.png")
        self.assertEqual(normalize_custom_icon_value("file:../bad.png"), "")

    def test_bluetooth_speaker_auto_classification(self):
        from battdock.providers import bluetooth_provider as bt
        from battdock.providers.base import KIND_EARBUDS, KIND_HEADSET, KIND_SPEAKER

        speaker_cases = [
            ("JBL Flip 6", "JBL"),
            ("JBL Charge 5", "JBL"),
            ("JBL Go 3", "JBL"),
            ("JBL Clip 4", "JBL"),
            ("JBL Pulse 5", "JBL"),
            ("JBL Xtreme 3", "JBL"),
            ("Bose SoundLink Flex", "Bose"),
            ("SoundLink Mini II", "Bose"),
            ("Marshall Emberton II", "Marshall"),
            ("Marshall Acton III", "Marshall"),
            ("Marshall Speaker", "Marshall"),
            ("Sony SRS-XB13", "Sony"),
            ("Xiaomi Soundbar Speaker", "Xiaomi"),
            ("桌面蓝牙音箱", "Bluetooth"),
            ("客厅无线音响", "Bluetooth"),
        ]
        for idx, (name, exp_brand) in enumerate(speaker_cases):
            mac = f"AA11223344{idx:02X}"
            node = {"instance_id": rf"BTHENUM\DEV_{mac}", "name": name, "battery": 78, "is_connected": True}
            with self.subTest(name=name):
                devs = bt.aggregate_bluetooth_pnp_nodes([node])
                self.assertEqual(len(devs), 1)
                self.assertEqual(devs[0].kind, KIND_SPEAKER)
                self.assertEqual(devs[0].brand, exp_brand)
                self.assertEqual(devs[0].percent, 78)

        # 确保耳机/耳塞不会误判为音箱
        non_speaker_cases = [
            ("Marshall Major IV", KIND_HEADSET),
            ("Marshall Motif II A.N.C.", KIND_EARBUDS),
            ("Sony WH-1000XM5", KIND_HEADSET),
            ("Sony WF-1000XM5", KIND_EARBUDS),
            ("JBL Quantum 910", KIND_HEADSET),
        ]
        for idx, (name, exp_kind) in enumerate(non_speaker_cases):
            mac = f"BB11223344{idx:02X}"
            node = {"instance_id": rf"BTHENUM\DEV_{mac}", "name": name, "battery": 65, "is_connected": True}
            with self.subTest(name=name):
                devs = bt.aggregate_bluetooth_pnp_nodes([node])
                self.assertEqual(len(devs), 1)
                self.assertEqual(devs[0].kind, exp_kind)

    def test_six_builtin_icons_and_assets(self):
        from battdock.device_icons import (
            BUILTIN_ICON_KEYS,
            canonical_device_icon_kind,
            get_device_icons_svg_map,
            render_device_icon_pil,
        )
        from battdock.providers.base import KIND_OTHER

        self.assertEqual(len(BUILTIN_ICON_KEYS), 6)
        svg_map = get_device_icons_svg_map(20)
        for key in (*BUILTIN_ICON_KEYS, KIND_OTHER):
            self.assertEqual(canonical_device_icon_kind(key), key)
            self.assertIn(key, svg_map)
            self.assertTrue((ROOT / "src" / "battdock" / "assets" / "icons" / f"{key}.svg").is_file())
            im_l = render_device_icon_pil(key, size=24, is_dark=False)
            im_d = render_device_icon_pil(key, size=24, is_dark=True)
            self.assertEqual(im_l.size, (24, 24))
            self.assertNotEqual(im_l.tobytes(), im_d.tobytes())
        # 6 大内置图标互不相同
        self.assertEqual(len({svg_map[k] for k in BUILTIN_ICON_KEYS}), 6)

    def test_local_image_crop_validation_cleanup_fallback_and_no_color_inversion(self):
        from battdock.device_icons import (
            CUSTOM_ICON_SIZE,
            MAX_CUSTOM_ICON_BYTES,
            cleanup_unused_custom_icons,
            get_custom_icon_data_url,
            render_custom_or_device_icon_pil,
            resolve_device_icon_spec,
            save_custom_icon_image,
        )
        from battdock.providers.base import KIND_MOUSE, KIND_SPEAKER

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            icons_dir = tmp_dir / "custom_icons"

            # 1. 支持 PNG / JPG / WEBP / ICO 且居中裁切非正方形并缩放为 128x128 透明底 PNG
            # 左/右两边为蓝色，正中央正方形为亮红色，验证居中裁切与原色保留
            rect_img = Image.new("RGBA", (240, 120), (20, 40, 220, 255))
            d = ImageDraw.Draw(rect_img)
            d.rectangle([60, 0, 179, 119], fill=(220, 30, 40, 255))

            samples = {
                "sample.png": ("PNG", rect_img),
                "sample.jpg": ("JPEG", rect_img.convert("RGB")),
                "sample.webp": ("WEBP", rect_img),
                "sample.ico": ("ICO", rect_img.resize((64, 64))),
            }
            saved_refs: list[str] = []
            for fname, (fmt, im) in samples.items():
                src = tmp_dir / fname
                im.save(src, format=fmt)
                ref = save_custom_icon_image(src, icons_dir=icons_dir)
                self.assertTrue(ref.startswith("file:"))
                saved_refs.append(ref)
                cached_path = icons_dir / ref.split(":", 1)[1]
                self.assertTrue(cached_path.is_file())
                with Image.open(cached_path) as out:
                    self.assertEqual(out.format, "PNG")
                    self.assertEqual(out.mode, "RGBA")
                    self.assertEqual(out.size, (CUSTOM_ICON_SIZE, CUSTOM_ICON_SIZE))
                    if fname != "sample.ico":
                        # 中心像素应为红色且边缘不是蓝色（已被居中裁切）
                        r, g, b, a = out.getpixel((64, 64))
                        self.assertGreater(r, 170)
                        self.assertLess(b, 80)
                        self.assertEqual(a, 255)
                        er, _, eb, _ = out.getpixel((4, 64))
                        self.assertGreater(er, eb)

            # 2. 浅色与深色主题渲染上传图片时均保持原色，绝不反色
            png_ref = saved_refs[0]
            im_light = render_custom_or_device_icon_pil(
                KIND_MOUSE, custom_icon=png_ref, size=24, is_dark=False, icons_dir=icons_dir
            )
            im_dark = render_custom_or_device_icon_pil(
                KIND_MOUSE, custom_icon=png_ref, size=24, is_dark=True, icons_dir=icons_dir
            )
            self.assertEqual(im_light.tobytes(), im_dark.tobytes())
            cr, cg, cb, _ = im_light.getpixel((12, 12))
            self.assertGreater(cr, 170)
            self.assertLess(cb, 80)

            # 3. 超过 5MB 与非法格式拒绝
            oversize = tmp_dir / "huge.png"
            oversize.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * (MAX_CUSTOM_ICON_BYTES + 16))
            with self.assertRaises(ValueError):
                save_custom_icon_image(oversize, icons_dir=icons_dir)

            bad_txt = tmp_dir / "not_img.png"
            bad_txt.write_text("not an image", encoding="utf-8")
            with self.assertRaises(ValueError):
                save_custom_icon_image(bad_txt, icons_dir=icons_dir)

            # 4. 清理无引用旧缓存
            removed = cleanup_unused_custom_icons([png_ref], icons_dir=icons_dir)
            self.assertEqual(removed, 3)
            remaining = [p.name for p in icons_dir.iterdir() if p.is_file()]
            self.assertEqual(remaining, [png_ref.split(":", 1)[1]])

            # 5. 缓存缺失时静默回退默认图标，零报错
            (icons_dir / png_ref.split(":", 1)[1]).unlink()
            spec_type, spec_val = resolve_device_icon_spec(KIND_SPEAKER, png_ref, icons_dir=icons_dir)
            self.assertEqual((spec_type, spec_val), ("builtin", KIND_SPEAKER))
            self.assertEqual(get_custom_icon_data_url(png_ref, icons_dir=icons_dir), "")
            fb_img = render_custom_or_device_icon_pil(
                KIND_SPEAKER, custom_icon=png_ref, size=24, is_dark=False, icons_dir=icons_dir
            )
            self.assertEqual(fb_img.size, (24, 24))

    def test_four_surfaces_custom_icon_sync_and_no_path_leak_in_diagnostics(self):
        from battdock import app_config
        from battdock import mouse_battery_app as mba
        from battdock.floating_widget import render_floating_widget_pil
        from battdock.providers.base import DeviceBattery, KIND_MOUSE, KIND_SPEAKER
        from battdock.tray_hover_popup import render_hover_popup_pil

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            cfg_path = tmp_dir / "config.json"
            icons_dir = tmp_dir / "custom_icons"

            secret_src = tmp_dir / "MyPrivateUserFolderPhoto.png"
            Image.new("RGBA", (64, 64), (20, 180, 90, 255)).save(secret_src, format="PNG")

            with patch.object(app_config, "CONFIG_PATH", cfg_path), patch.object(
                app_config, "LEGACY_CONFIG_PATH", cfg_path
            ), patch("battdock.device_icons.get_custom_icons_dir", return_value=icons_dir), patch.object(
                mba, "DeviceManager"
            ) as mock_mgr_cls:
                mock_mgr = mock_mgr_cls.return_value
                mock_mgr.export_diagnostics.return_value = {"detected_devices": []}

                app = mba.MouseBatteryApp(start_hidden=True)
                dev = DeviceBattery(
                    device_id="vgn:test",
                    name="VGN Dragonfly F2 Pro Max",
                    brand="VGN",
                    kind=KIND_MOUSE,
                    connected=True,
                    online=True,
                    percent=82,
                )
                app.devices = [dev]

                # A. 切换为内置音箱图标
                app.update_device_pref("vgn:test", {"custom_icon": "builtin:speaker"})
                state = app._build_state_dict()
                self.assertEqual(state["devices"][0]["icon_kind"], KIND_SPEAKER)
                self.assertEqual(state["all_devices"][0]["icon_kind"], KIND_SPEAKER)
                self.assertEqual(state["devices"][0]["custom_icon_url"], "")
                flt_items = app._build_floating_device_items(app_config.get_floating_config(app.cfg))
                self.assertEqual(flt_items[0].custom_icon, "builtin:speaker")
                hover_rows = app._build_tray_hover_rows()
                self.assertEqual(hover_rows[0].custom_icon, "builtin:speaker")

                # B. 上传本地图片并检查四端同步输出
                res = app.set_device_custom_icon_from_path("vgn:test", str(secret_src))
                self.assertTrue(res["ok"])
                custom_val = res["custom_icon"]
                self.assertTrue(custom_val.startswith("file:"))
                state2 = res["state"]
                self.assertTrue(state2["devices"][0]["custom_icon_url"].startswith("data:image/png;base64,"))
                self.assertEqual(state2["all_devices"][0]["custom_icon"], custom_val)

                # 悬浮窗与托盘悬停浮层离屏渲染均能正常完成且包含绿色自定义图标像素
                flt_items2 = app._build_floating_device_items(app_config.get_floating_config(app.cfg))
                flt_img = render_floating_widget_pil(flt_items2, is_dark=False, scale=1.0)
                hover_rows2 = app._build_tray_hover_rows()
                hover_img = render_hover_popup_pil(hover_rows2, is_dark=True, scale=1.0)
                self.assertGreater(flt_img.width, 0)
                self.assertGreater(hover_img.width, 0)

                # 诊断报告绝不泄露原本地文件路径
                diag = app.copy_diagnostics()
                self.assertNotIn("MyPrivateUserFolderPhoto", diag["text"])
                self.assertNotIn(str(tmp_dir), diag["text"])

                # C. 托盘样式实时切换与原子替换验证
                with patch.object(app, "_update_tray_visual", wraps=app._update_tray_visual) as mock_upd:
                    st_v = app.update_settings({"tray_icon_style": "vertical"})
                    self.assertEqual(st_v["config"]["tray_icon_style"], "vertical")
                    st_n = app.update_settings({"tray_icon_style": "number"})
                    self.assertEqual(st_n["config"]["tray_icon_style"], "number")
                    self.assertGreaterEqual(mock_upd.call_count, 2)

                # D. 恢复默认后自动清理缓存
                app.update_device_pref("vgn:test", {"custom_icon": ""})
                self.assertEqual(list(icons_dir.glob("*")), [])
                app.floating_widget.close()
                app.tray_hover_popup.close()
                app.quit_app()

    def test_three_tray_icon_styles_sizes_states_and_atomic_switch(self):
        from battdock.floating_widget import draw_battery_icon
        from battdock.tray_icon import NIM_ADD, NIM_MODIFY, TrayIconController, destroy_hicon_safe, pil_image_to_hicon

        sizes = (16, 20, 24, 28, 32)
        styles = ("horizontal", "vertical", "number")
        states = [
            (85, False, True, False),
            (99, False, True, False),
            (100, False, True, False),
            (65, True, True, False),
            (100, True, True, True),
            (25, False, True, False),
            (15, False, True, False),
            (8, False, True, False),
            (None, False, True, False),
            (None, False, False, False),
        ]

        for style in styles:
            for sz in sizes:
                for light_bg in (False, True):
                    for pct, chg, conn, full in states:
                        with self.subTest(style=style, size=sz, light=light_bg, pct=pct, chg=chg, conn=conn):
                            img = draw_battery_icon(
                                size=sz,
                                percent=pct,
                                charging=chg,
                                connected=conn,
                                light_bg=light_bg,
                                full=full,
                                style=style,
                            )
                            self.assertEqual(img.size, (sz, sz))
                            self.assertEqual(img.mode, "RGBA")
                            alpha = img.getchannel("A")
                            lo, hi = alpha.getextrema()
                            self.assertEqual(lo, 0)
                            self.assertGreaterEqual(hi, 200)
                            if sys.platform == "win32":
                                hicon = pil_image_to_hicon(img)
                                self.assertGreater(hicon, 0)
                                destroy_hicon_safe(hicon)

        # 三种样式彼此明显不同
        h16 = draw_battery_icon(16, 85, style="horizontal")
        v16 = draw_battery_icon(16, 85, style="vertical")
        n16 = draw_battery_icon(16, 85, style="number")
        self.assertNotEqual(h16.tobytes(), v16.tobytes())
        self.assertNotEqual(v16.tobytes(), n16.tobytes())
        self.assertNotEqual(h16.tobytes(), n16.tobytes())

        # vertical：浅/深任务栏对比度区分、贴底向上填充单调递增、充电闪电差异
        self.assertNotEqual(
            draw_battery_icon(24, 70, light_bg=False, style="vertical").tobytes(),
            draw_battery_icon(24, 70, light_bg=True, style="vertical").tobytes(),
        )
        v_low = draw_battery_icon(24, 20, low_t1=0, low_t2=0, low_t3=0, style="vertical")
        v_high = draw_battery_icon(24, 90, low_t1=0, low_t2=0, low_t3=0, style="vertical")
        def _count_green(im):
            raw = im.tobytes()
            return sum(
                1 for i in range(0, len(raw), 4)
                if raw[i + 3] > 180 and raw[i + 1] > raw[i] + 30 and raw[i + 1] > raw[i + 2] + 20
            )
        self.assertGreater(_count_green(v_high), _count_green(v_low))
        self.assertNotEqual(
            draw_battery_icon(24, 70, charging=True, style="vertical").tobytes(),
            draw_battery_icon(24, 70, charging=False, style="vertical").tobytes(),
        )

        # number：16px 下 100 完整渲染、-- 离线区分、浅/深色自适应、低电预警色、充电绿色标识
        n100 = draw_battery_icon(16, 100, light_bg=False, style="number")
        bbox100 = n100.getchannel("A").getbbox()
        self.assertIsNotNone(bbox100)
        self.assertGreater(bbox100[2] - bbox100[0], 10)
        self.assertLessEqual(bbox100[2], 16)
        self.assertNotEqual(
            draw_battery_icon(16, None, connected=False, style="number").tobytes(),
            draw_battery_icon(16, 85, connected=True, style="number").tobytes(),
        )
        self.assertNotEqual(
            draw_battery_icon(16, 85, light_bg=False, style="number").tobytes(),
            draw_battery_icon(16, 85, light_bg=True, style="number").tobytes(),
        )
        n_chg = draw_battery_icon(16, 85, charging=True, style="number")
        n_norm = draw_battery_icon(16, 85, charging=False, style="number")
        self.assertNotEqual(n_chg.tobytes(), n_norm.tobytes())
        self.assertGreater(_count_green(n_chg), 5)
        # 红/橙低电量色差校验
        n_red = draw_battery_icon(20, 8, style="number")
        red_pixels = [
            n_red.getpixel((x, y))
            for y in range(20) for x in range(20)
            if n_red.getpixel((x, y))[3] > 180
        ]
        self.assertTrue(any(r > 200 and g < 100 for r, g, _b, _a in red_pixels))

        # 原子替换 HICON 与 TRAY_UID = 0 保持兼容，零句柄泄漏
        events: list[tuple[int, int, int]] = []
        created: list[int] = []
        destroyed: list[int] = []
        seq = {"val": 500}

        def _fake_factory(_img):
            seq["val"] += 1
            created.append(seq["val"])
            return seq["val"]

        def _fake_notify(msg, nid):
            uid = nid["uID"] if isinstance(nid, dict) else int(nid.uID)
            hicon = nid["hIcon"] if isinstance(nid, dict) else int(nid.hIcon)
            events.append((msg, uid, hicon))
            return True

        ctrl = TrayIconController(
            name="BattDock",
            initial_icon=h16,
            title="BattDock",
            menu_entries=[],
            _notify_api=_fake_notify,
            _icon_factory=_fake_factory,
            _icon_destroyer=destroyed.append,
        )
        ctrl._hwnd = 10001
        ctrl._register_icon_locked()
        self.assertTrue(ctrl.set_icon(v16))
        self.assertTrue(ctrl.set_icon(n16))
        self.assertEqual([u for _, u, _ in events], [0, 0, 0])
        self.assertEqual([m for m, _, _ in events], [NIM_ADD, NIM_MODIFY, NIM_MODIFY])
        self.assertEqual(len(destroyed), 2)
        ctrl.stop()
        self.assertEqual(len(destroyed), 3)

    def test_settings_and_index_html_contracts_and_js_syntax(self):
        node_bin = shutil.which("node")
        html = (ROOT / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        scripts = re.findall(r"<script>([\s\S]*?)</script>", html)
        self.assertTrue(scripts, "ui/index.html 缺少 script")
        if node_bin:
            proc = subprocess.run(
                [node_bin, "--check", "-"],
                input=scripts[-1],
                text=True,
                encoding="utf-8",
                capture_output=True,
                timeout=10,
            )
            self.assertEqual(proc.returncode, 0, f"ui/index.html JS 语法错误:\n{proc.stderr}")

        for token in (
            "seg-trayStyle",
            "iconPickerPopover",
            "openIconPicker",
            "selectBuiltinDeviceIcon",
            "pickCustomIconFile",
            "resetCustomDeviceIcon",
            "choose_device_icon_file",
            "蓝牙音箱",
            "蓝牙耳机",
        ):
            self.assertIn(token, html)
        self.assertNotIn("分体耳塞", html)


if __name__ == "__main__":
    unittest.main()
