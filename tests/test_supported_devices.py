"""支持设备清单与运行时认领回归。"""

import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))

import re
import unittest
from pathlib import Path
from unittest.mock import patch

from battdock.providers.manager import DeviceManager
from battdock.providers.wireless_headsets import WirelessHeadsetsProvider


class TestCatalogRouting(unittest.TestCase):
    def test_razer_mode_switching_receivers_are_not_queried(self):
        rows = [
            {"vendor_id": 0x1532, "product_id": pid, "path": bytes([index]),
             "usage_page": 0xFF00, "usage": 1}
            for index, pid in enumerate((0x0555, 0x053A), 1)
        ]
        with patch("battdock.providers.wireless_headsets.get_hid_report_lengths", return_value=(64, 64, 0)), \
                patch("battdock.providers.wireless_headsets.hid.device") as hid:
            self.assertEqual(WirelessHeadsetsProvider().poll(rows), [])
            hid.assert_not_called()

    def test_recognition_only_rapoo_does_not_block_standard_battery(self):
        rows = [
            {"vendor_id": 0x24AE, "product_id": 0x412C, "path": path, "container_id": "rapoo",
             "usage_page": page, "usage": usage, "product_string": "Rapoo VT9 Pro", "bus_type": 1}
            for path, page, usage in ((b"mouse", 1, 2), (b"vendor", 0xFF00, 2))
        ]
        with patch("battdock.providers.vgn_provider.get_hid_report_lengths", return_value=(32, 32, 0)), \
                patch("battdock.providers.rapoo_hid.get_hid_report_lengths", return_value=(32, 32, 0)), \
                patch("battdock.providers.standard_hid.get_hid_report_lengths", return_value=(0, 0, 8)), \
                patch("battdock.providers.standard_hid.read_standard_hid_battery_strength", return_value=72):
            manager = DeviceManager()
            reading, = manager.poll(rows)
            self.assertEqual((reading.provider_name, reading.percent), ("standard_hid", 72))
            self.assertEqual(manager.poll([]), [])

    def test_f108_does_not_claim_other_apple_id_keyboard(self):
        f108 = {"vendor_id": 0x05AC, "product_id": 0x024F, "path": b"sonix",
                "container_id": "aula", "interface_number": 3,
                "usage_page": 0xFF60, "usage": 0x61, "product_string": "F108Pro Dongle"}
        generic = dict(f108, path=b"keyboard", container_id="other", interface_number=1,
                       usage_page=1, usage=6, product_string="Shared VID keyboard")
        with patch("battdock.providers.wireless_keyboards.get_hid_report_lengths", return_value=(33, 33, 0)), \
                patch("battdock.providers.wireless_keyboards.hid.device") as hid, \
                patch("battdock.providers.standard_hid.get_hid_report_lengths", return_value=(0, 0, 8)), \
                patch("battdock.providers.standard_hid.read_standard_hid_battery_strength", return_value=79) as read:
            hid.return_value.read.return_value = []
            manager = DeviceManager()
            readings = manager.poll([f108, generic])
            self.assertEqual(len(readings), 2)
            self.assertEqual({d.provider_name: (d.hid_path, d.percent) for d in readings},
                             {"wireless_keyboards": (b"sonix", None), "standard_hid": (b"keyboard", 79)})
            self.assertTrue(all(call.args[0] == b"keyboard" for call in read.call_args_list))
            self.assertEqual(manager.poll([]), [])


    def test_sonix_shared_receiver_reads_only_interface_three(self):
        from battdock.providers.wireless_keyboards import WirelessKeyboardsProvider

        row = {"vendor_id": 0x0C45, "product_id": 0xFEFE, "path": b"sonix",
               "interface_number": 3, "usage_page": 0xFF60, "usage": 0x61, "product_string": "EWEADN X87"}
        wrong = dict(row, interface_number=4, path=b"lighting")
        with patch("battdock.providers.wireless_keyboards.get_hid_report_lengths", return_value=(33, 33, 0)), \
                patch("battdock.providers.wireless_keyboards.hid_drain"), \
                patch("battdock.providers.wireless_keyboards.hid.device") as hid:
            hid.return_value.read.return_value = [0, 0x20, 1, 0, 80] + [0] * 27 + [0x71]
            provider = WirelessKeyboardsProvider()
            self.assertEqual(provider.poll([wrong]), [])
            hid.assert_not_called()
            reading, = provider.poll([wrong, row])
            self.assertEqual((reading.name, reading.hid_path, reading.percent), ("EWEADN X87", b"sonix", 80))
            hid.return_value.open_path.assert_called_once_with(b"sonix")
            hid.return_value.read.return_value = []
            sleeping, = provider.poll([row], force=True)
            self.assertTrue(sleeping.connected and sleeping.asleep and sleeping.stale)
            self.assertEqual(sleeping.hid_path, b"sonix")
            self.assertEqual(provider.poll([]), [])

    def test_supported_compx_mouse_uses_exact_model_name(self):
        from battdock.providers.vgn_provider import VgnCompxProvider
        from battdock.vgn_battery import BatteryReading

        model = BatteryReading(connected=True, online=True, percent=60, vid=0x3554, pid=0xF524,
                               device_name="2.4G Wireless Receiver", connection_mode="2.4G")
        provider = VgnCompxProvider()
        with patch.object(provider._vgn_reader, "read_all", return_value=[model]):
            result, = provider.poll([])
        self.assertEqual((result.name, result.brand, result.percent), ("Zaopin Z2 Mini", "Zaopin", 60))


class TestSupportedDeviceCatalog(unittest.TestCase):
    def test_versioned_documents_match_inventory(self):
        from battdock.providers.supported_devices import render_catalogs

        root = Path(__file__).resolve().parents[1]
        for path, expected in render_catalogs(root).items():
            with self.subTest(path=path.name):
                self.assertEqual(path.read_text(encoding="utf-8"), expected,
                                 "请运行 python -m providers.supported_devices")

    def test_all_round_two_headset_and_peripheral_ids_are_in_active_inventory(self):
        from battdock.providers.supported_devices import device_entries

        root = Path(__file__).resolve().parents[1]
        notes = (root / "SUPPORTED_DEVICES.md").read_text(encoding="utf-8")
        notes = notes.split("### 11. ", 1)[1].split("#### 本轮待评估与抓包", 1)[0]
        expected = set()
        for line in notes.splitlines():
            if not line.startswith("| "):
                continue
            vid = None
            columns = line.split("|")
            identifiers = "|".join(columns[2:-2])
            for match in re.findall(r"`([0-9A-F]{4}(?::[0-9A-F]{4})?)`", identifiers):
                if ":" in match:
                    vid, pid = match.split(":")
                elif vid:
                    pid = match
                else:
                    continue
                expected.add(f"{vid}:{pid}")
        self.assertEqual(len(expected), 133)
        self.assertLessEqual(expected, {e.identifier for e in device_entries()})

    def test_other_published_usb_ids_remain_in_inventory(self):
        from battdock.providers.supported_devices import device_entries

        notes = (Path(__file__).resolve().parents[1] / "SUPPORTED_DEVICES.md").read_text(encoding="utf-8")
        entries = {entry.identifier for entry in device_entries()}
        headings = (
            ("### 4. ", "### 6. ", (2, 3)),
            ("### 6. ", "### 7. ", (2,)),
            ("### 8. ", "### 9. ", (2,)),
            ("### 9. ", "#### 第三轮待真机抓包清单", (2,)),
        )
        for start, end, id_columns in headings:
            section = notes.split(start, 1)[1].split(end, 1)[0]
            for line in section.splitlines():
                if not line.startswith("|"):
                    continue
                for col in id_columns:
                    field = line.split("|")[col]
                    for vid, pid, alternates in re.findall(r"`([0-9A-F]{4}):([0-9A-F]{4})((?:/[0-9A-F]{4})*)`", field):
                        with self.subTest(model=line.split("|")[1], pid=pid):
                            self.assertIn(f"{vid}:{pid}", entries)
                            for variant in alternates.split("/")[1:]:
                                self.assertIn(f"{vid}:{variant}", entries)

    def test_supported_routes_use_default_manager(self):
        from test_deep_battery_queries import collection, descriptor
        from battdock.providers import battery_queries as queries

        # Keep routing independent of the mock device's battery protocol parser.
        # Real framing and sample validation are exercised in test_deep_battery_queries.
        feature_reports = {
            "page": (0, 65), "akitsu-page": (0, 65), "sora": (5, 32), "sora-v3": (6, 16),
            "g930": (0xFF, 64), "nari": (0xFF, 64),
        }
        io_reports = {
            "atk": (0x55, 64), "xiberia": (0x55, 64), "compx": (8, 17),
            "chroma": (2, 64), "astro-gen3": (2, 64), "astro-gen4": (2, 64),
            "kone": (0, 65), "syn-max": (0, 65), "ajazz": (0, 65),
            "rk-r98": (0x13, 20), "rk-mg6-pro": (0, 65), "crociris-x7": (0, 65),
            "nordic-mouse-usb": (0, 65), "nordic-mouse-rf": (0, 65),
            "atk-hfd": (0, 33), "nuphy-wh80": (0, 65), "gravastar-k98": (7, 64),
            "akko-evision": (4, 64), "vgn-ldms": (0xA0, 33), "g325": (0x50, 64),
            "beitong-kp20": (2, 64), "dareu-air": (8, 17), "ajazz-ak820-max": (0, 33),
            "mchose-g3": (0, 65), "nut75": (0, 65), "aula-f99": (0, 33), "vgn-v4": (7, 64), "vgn-y2": (8, 17), "lofree-flow": (8, 17),
        }
        manager = DeviceManager()
        self.addCleanup(manager.stop)
        with patch.object(queries, "get_hid_report_lengths") as caps, \
                patch.object(queries.hid, "device") as hid, \
                patch.object(queries, "_query_feature", return_value=queries.Sample(73, True)) as get_feature, \
                patch.object(queries, "_rk_r98_reply", return_value=bytes.fromhex("0A 00 00 00 00 46")), \
                patch.object(queries, "_query_output", return_value=queries.Sample(73, True)) as get_output, \
                patch("battdock.providers.logitech_hidpp.get_hid_report_lengths", return_value=(0, 0, 0)), \
                patch("battdock.providers.wireless_keyboards.get_hid_report_lengths", return_value=(0, 0, 0)), \
                patch("battdock.providers.standard_hid.get_hid_report_lengths", return_value=(0, 0, 0)):
            for (vid, pid), model in queries.CATALOG_MODELS:
                with self.subTest(vid=f"{vid:04X}", pid=f"{pid:04X}"):
                    shared_aula = (vid, pid) == (0x3554, 0xF5D5)
                    row = collection(vid, pid, model.usage[0], model.usage[1] or 0,
                                     interface=model.interface if model.interface is not None else 0,
                                     product=model.product, suffix="&col05" if shared_aula else "")
                    if model.protocol == "aula-f87-c":
                        row["product_string"] = "AULA F87ProV2C" + ("" if model.wired else " Dongle")
                    if model.protocol == "mchose-g3":
                        row["product_string"] = "MCHOSE G3 A"
                    if shared_aula:
                        row["manufacturer_string"] = "CX"
                    get_feature.reset_mock()
                    get_output.reset_mock()
                    if model.protocol in feature_reports:
                        rid, length = feature_reports[model.protocol]
                        caps.return_value = (0, 0, length)
                        reports = ((0xB1, rid, length),)
                    elif model.protocol == "keychron-status":
                        caps.return_value = (64, 64, 0)
                        reports = ((0x81, 0xB4, 64), (0x91, 0xB3, 64))
                    elif model.protocol == "gamesir-sapjoy":
                        caps.return_value = (64, 32, 0)
                        reports = ((0x81, 6, 64), (0x91, 7, 32))
                    else:
                        if model.protocol == "aula-f87-c":
                            rid, length = 0, 65 if model.wired else 33
                        else:
                            rid, length = io_reports[model.protocol]
                        caps.return_value = (length, length, 0)
                        reports = ((0x81, rid, length), (0x91, rid, length))
                    hid.return_value.get_report_descriptor.return_value = descriptor(*reports)
                    wrong_collection = dict(row, path=b"unrelated", usage_page=1, usage=2)
                    reading, = manager.poll([row, wrong_collection])
                    self.assertEqual((reading.vid, reading.pid, reading.hid_path), (vid, pid, row["path"]))
                    self.assertEqual((reading.percent, reading.charging), (73, True))
                    self.assertEqual(get_feature.call_count + get_output.call_count, 1)
                    self.assertEqual(manager.poll([]), [])

    def test_market_models_have_pinned_sources_and_inventory_entries(self):
        from battdock.providers import battery_queries as queries
        from battdock.providers.supported_devices import device_entries

        notes = (Path(__file__).resolve().parents[1] / "SUPPORTED_DEVICES.md").read_text(encoding="utf-8")
        sections = [notes.split(f"### {n}. ", 1)[1].split("#### 待真机抓包", 1)[0] for n in (13, 14)]
        pinned = set(re.findall(r"^\[([^\]]+)\]: https://github\.com/[^/]+/[^/]+/blob/[a-f0-9]{40}/\S+$",
                                notes, flags=re.MULTILINE))
        documented = {}
        for row in "\n".join(sections).splitlines():
            if not row.startswith("| ") or not (identities := re.findall(r"`([0-9A-F]{4}:[0-9A-F]{4})`", row)):
                continue
            names, _, _, sources = row.strip("|").split("|")
            references = set(re.findall(r"\]\[([^\]]+)\]", sources))
            self.assertTrue(references)
            self.assertLessEqual(references, pinned)
            documented.update((identity, names) for identity in identities)
        entries = {(entry.identifier, entry.name) for entry in device_entries() if entry.adapter == "battery_queries"}
        scoped_models = (*queries.MARKET_MODELS.items(), *queries.FOLLOWUP_MODELS.items(),
                         ((0x05AC, 0x024F), queries.AJAZZ_AK820_MAX))
        scoped_models += tuple((identity, queries.RK_R98_MODEL) for identity in queries.RK_R98_IDS)
        for (vid, pid), model in scoped_models:
            identity = f"{vid:04X}:{pid:04X}"
            with self.subTest(model=model.name, identity=identity):
                self.assertIn((identity, model.name), entries)
                self.assertIn(model.name.split(maxsplit=1)[-1], documented[identity])

    def test_supported_devices_five_categories_and_filter_counts(self):
        """验证支持设备清单完整覆盖 5 大品类（鼠标/键盘/耳机/游戏手柄/蓝牙音箱），筛选无遗漏且计数精确。"""
        import json
        from collections import Counter
        from battdock.providers.supported_devices import device_entries

        entries = device_entries()
        by_kind = Counter("headset" if e.kind == "earbuds" else e.kind for e in entries)
        expected_buckets = {"mouse", "keyboard", "headset", "gamepad", "speaker"}
        self.assertEqual(set(by_kind.keys()), expected_buckets)
        for bucket in expected_buckets:
            self.assertGreater(by_kind[bucket], 0, f"支持设备缺少分类: {bucket}")

        # 验证所有已接入常见手柄均归入 gamepad
        gamepad_names = " | ".join(f"{e.brand} {e.name}" for e in entries if e.kind == "gamepad")
        for token in ("XInput", "DualShock 4", "DualSense", "DualSense Edge", "GameSir", "8BitDo", "Flydigi"):
            self.assertIn(token, gamepad_names, f"游戏手柄分类缺少 {token}")

        # 验证蓝牙音箱归入 speaker 且无重复字样
        speaker_names = [e.name for e in entries if e.kind == "speaker"]
        self.assertIn("标准蓝牙音箱", speaker_names)
        self.assertFalse(any("蓝牙蓝牙" in n for n in speaker_names))
        self.assertTrue(any("JBL" in n and "SoundLink" in n and "Marshall" in n for n in speaker_names))

        # 验证 ui/index.html 筛选按钮与外置 ui/supported_devices.json 计数精确闭环（前端不再静态内嵌大数组）
        root = Path(__file__).resolve().parents[1]
        html = (root / "src" / "battdock" / "ui" / "index.html").read_text(encoding="utf-8")
        seg_block = html.split('id="seg-supKind"', 1)[1].split("</div>", 1)[0]
        for kind_val, label in (
            ("all", "全部"),
            ("mouse", "鼠标"),
            ("keyboard", "键盘"),
            ("headset", "耳机"),
            ("gamepad", "游戏手柄"),
            ("speaker", "蓝牙音箱"),
        ):
            self.assertIn(f'data-v="{kind_val}"', seg_block)
            self.assertIn(label, seg_block)
        self.assertIn('id="supSummaryText"', html)
        self.assertNotIn("const BRAND_CATALOG = [", html)
        self.assertIn("get_supported_devices_catalog", html)

        catalog_path = root / "src" / "battdock" / "ui" / "supported_devices.json"
        self.assertTrue(catalog_path.is_file(), "缺少按需加载的支持设备清单 ui/supported_devices.json")
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        ui_counts = Counter()
        total_items = 0
        for grp in catalog:
            for item in grp["items"]:
                k = "headset" if item["kind"] == "earbuds" else item["kind"]
                self.assertIn(k, expected_buckets, f"未知 UI 设备分类: {item}")
                ui_counts[k] += 1
                total_items += 1
        self.assertEqual(set(ui_counts.keys()), expected_buckets)
        self.assertEqual(sum(ui_counts.values()), total_items)
        self.assertGreaterEqual(ui_counts["gamepad"], 10)
        self.assertGreaterEqual(ui_counts["speaker"], 2)
