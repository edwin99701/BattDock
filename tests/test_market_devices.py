"""按公开报文和真实集合形状验证市场增补，设备本身仍待实测。"""

import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))

import unittest
from unittest.mock import Mock, patch

from battdock.providers import battery_queries as queries
from battdock.providers.extra_brands import ExtraBrandsProvider
from test_deep_battery_queries import collection, descriptor, padded


class MarketDevicesTests(unittest.TestCase):
    def setUp(self):
        self.provider = ExtraBrandsProvider()
        self.addCleanup(self.provider.stop)
        self.dev = Mock()
        self.dev.write.side_effect = len
        self.dev.read.return_value = []
        self.caps = self.enterContext(patch.object(queries, "get_hid_report_lengths"))
        self.enterContext(patch.object(queries.hid, "device", return_value=self.dev))
        self.enterContext(patch.object(queries, "hid_drain"))

    def reports(self, length, inp, out=None):
        self.caps.return_value = (length, length, 0)
        self.dev.get_report_descriptor.return_value = descriptor(
            (0x81, inp, length), (0x91, inp if out is None else out, length))

    def cycle(self, unit, request, normal, expected, charging=None, charged_level=None):
        self.assertEqual(self.provider.poll([dict(unit, usage_page=0xFFFF)]), [])
        self.dev.write.assert_not_called()
        echo = request if request[0] else request[1:]
        self.dev.read.side_effect = [echo, normal]
        result, = self.provider.poll([unit])
        self.assertEqual((result.percent, result.charging, result.hid_path), (expected, False, unit["path"]))
        if charging is not None:
            self.dev.read.side_effect = [charging]
            result, = self.provider.poll([unit])
            self.assertEqual((result.percent, result.charging), (charged_level, True))
        self.dev.read.side_effect = [OSError("sleep")]
        idle, = self.provider.poll([unit])
        self.assertTrue(idle.connected and idle.stale and idle.asleep)
        self.assertEqual(idle.last_success_ts, result.last_success_ts)
        self.assertEqual(self.provider.poll([]), [])
        self.dev.read.side_effect = [[]]
        replugged, = self.provider.poll([unit])
        self.assertTrue(replugged.connected and replugged.asleep)
        self.assertIsNone(replugged.percent)
        self.assertEqual([c.args[0] for c in self.dev.write.call_args_list],
                         [request] * (3 + int(charging is not None)))
        self.assertEqual(self.dev.close.call_count, self.dev.write.call_count)
        self.dev.send_feature_report.assert_not_called()

    def test_atk_keyboard_charging_has_no_measured_percentage(self):
        self.reports(33, 0)
        self.cycle(collection(0x373B, 0x111F, 0xFF60, 0x61), padded([0, 2, 0x96, 0x24], 33),
                   padded([2, 0x96, 0x24, 72, 0], 32), 72, padded([2, 0x96, 0x24, 255, 1], 32), None)

    def test_wh80_checksum_and_charge_bit(self):
        self.reports(65, 0)
        unit = collection(0x19F5, 0xA011, 1, 0, 1)
        request = padded([0, 0x55, 5, 0, 0x21, 1, 0x20], 65)
        normal = padded([0xAA, 5, 0, 0x53, 1, 0x20, 0, 0, 50], 64)
        charged = padded([0xAA, 5, 0, 5, 1, 0x20, 0, 0, 0xE4], 64)
        corrupt = normal.copy()
        corrupt[-1] ^= 1
        self.dev.read.side_effect = [corrupt, []]
        invalid, = self.provider.poll([unit])
        self.assertIsNone(invalid.percent)
        self.dev.reset_mock()
        self.cycle(unit, request, normal, 50, charged, 100)

    def test_byte_chips_keep_report_id_and_usb_mode(self):
        self.reports(64, 7)
        for pid, brand, name in [(0x201C, "VGN", "VGN V98 Pro V4 TIMI"),
                                 (0x10E5, "GravaStar", "GravaStar Mercury K98 Pro")]:
            vid = 0x391D if brand == "VGN" else 0x372E
            with self.subTest(pid=pid):
                unit = collection(vid, pid, 0xFF60, 0x61)
                reply = padded([7, 0x87, 0, 0, 1, 0, 2, 64, 16], 64)
                self.dev.read.side_effect = [reply]
                reading, = self.provider.poll([unit])
                self.assertEqual((reading.name, reading.percent, reading.charging, reading.connection_mode),
                                 (name, 64, True, "有线"))
                packet = self.dev.write.call_args.args[0]
                self.assertEqual((packet[:7], sum(packet) & 255), ([7, 0x87, 0, 0, 1, 0, 0], 255))
                self.assertEqual(self.provider.poll([]), [])

    def test_akko_mouse_and_genuine_zero(self):
        self.reports(64, 4)
        self.cycle(collection(0x38EE, 0x000C, 0xFF1C, 0x92), padded([4, 0x72, 0, 0x1A, 3, 0, 0, 0x55], 64),
                   padded([4, 0x1A, 0, 0x1A], 64), 0, padded([4, 0, 0, 0x1A, 0, 0, 0, 88, 56, 1], 64), 56)

    def test_vgn_falcon_ldms_only_reports_level(self):
        self.reports(33, 0xA0)
        self.cycle(collection(0x391D, 0x1A29, 0xFFA0, 2), padded([0xA0, 2, 0x25], 33),
                   padded([0xA0, 2, 0x25, 87], 33), 87)

    def test_g325_ignores_ack_and_hidpp_interface(self):
        from battdock.providers.logitech_hidpp import LogitechHidppProvider

        self.reports(64, 0x50)
        unit = collection(0x046D, 0x0B21, 0xFFA0, 1, 3)
        with patch("battdock.providers.logitech_hidpp.get_hid_report_lengths", return_value=(7, 7, 0)) as caps:
            self.assertEqual(LogitechHidppProvider().poll([dict(unit, usage_page=0xFF00, usage=1)]), [])
            caps.assert_not_called()
        request = padded([0x50, 0x23, 11, 0, 3, 0x1A, 0, 3, 0, 7, 10], 64)
        normal = padded([0x50, 0x23, 11, 0, 3, 16, 0, 6, 0, 7, 10, 0, 80, 0], 64)
        self.dev.read.side_effect = [padded([0x50, 0x23, 3], 64), []]
        self.assertIsNone(self.provider.poll([unit])[0].percent)
        self.dev.reset_mock()
        charged = normal.copy()
        charged[13] = 2
        self.cycle(unit, request, normal, 80, charged, 80)

    def test_keychron_asymmetric_reports_and_jingzao(self):
        for unit in [collection(0x3434, 0xD060, 0xFFC1, 1), collection(0x362D, 0xD107, 0xFFC1, 1)]:
            with self.subTest(vid=unit["vendor_id"]):
                self.reports(64, 0xB3, 0xB4)
                self.assertEqual(self.provider.poll([unit]), [])
                self.dev.write.assert_not_called()
                self.dev.reset_mock()
                self.reports(64, 0xB4, 0xB3)
                normal = padded([0xB4, 6], 64)
                normal[20] = 35
                charged = normal.copy()
                charged[20] |= 128
                self.cycle(unit, padded([0xB3, 6], 64), normal, 35, charged, 35)
                self.dev.reset_mock()

    def test_beitong_encoded_status_and_padding(self):
        self.reports(64, 2)
        self.cycle(collection(0x20BC, 0x5128, 0xFF, 3), padded([2, 0xAD], 64),
                   padded([2, 0xAD, 0x6B, 8, 8], 64), 35, padded([2, 0xAD, 0x12, 8, 9], 64), 74)

    def test_dareu_queries_battery_only_on_proven_online_link(self):
        self.reports(17, 8)
        unit = collection(0x260D, 0x1175, 0xFF02, 2, 1, "DAREU Receiver")
        def reply(cmd, value, charge=0):
            raw = padded([8, cmd, 0, 0, 0, 0, value, charge], 17)
            raw[-1] = (0x55 - sum(raw[:-1])) & 255
            return raw
        self.assertEqual(self.provider.poll([dict(unit, product_string="Mouse")]), [])
        self.dev.read.side_effect = [reply(3, 1), reply(4, 68), reply(3, 1), reply(4, 11, 2),
                                     reply(3, 0), []]
        normal, = self.provider.poll([unit])
        charged, = self.provider.poll([unit])
        idle, = self.provider.poll([unit])
        self.assertEqual((normal.percent, normal.charging, charged.percent, charged.charging), (68, False, 11, True))
        self.assertTrue(idle.asleep and idle.stale and idle.connected)
        self.assertEqual(idle.hid_path, unit["path"])
        self.assertEqual([c.args[0] for c in self.dev.write.call_args_list],
                         [reply(3, 0), reply(4, 0), reply(3, 0), reply(4, 0), reply(3, 0)])
        self.assertEqual(self.provider.poll([]), [])

    def test_non_usb_and_overlapping_collections_are_silent(self):
        self.reports(33, 0)
        unit = collection(0x373B, 0x114E, 0xFF60, 0x61)
        self.assertEqual(self.provider.poll([dict(unit, path=b"bluetooth", bus_type=2)]), [])
        self.assertEqual(self.provider.poll([dict(unit, container_id="one"),
                                             dict(unit, path=unit["path"] + b"b", container_id="one")]), [])
        self.dev.write.assert_not_called()

    def test_ajazz_shared_receiver_needs_exact_product_and_collection(self):
        from battdock.providers.device_naming import normalize_device_display_name
        from battdock.providers.wireless_keyboards import WirelessKeyboardsProvider

        self.reports(33, 0)
        vid, pid = 0x05AC, 0x024F
        raw_name = "AJAZZ AK820 MAX 2.4G"
        unit = collection(vid, pid, 0xFF60, 0x61, 3, raw_name)
        self.assertEqual(self.provider.poll([dict(unit, product_string="2.4G Dongle"),
                                             dict(unit, interface_number=1)]), [])
        self.dev.open_path.assert_not_called()
        keyboard = WirelessKeyboardsProvider()
        self.addCleanup(keyboard.stop)
        with patch("battdock.providers.wireless_keyboards.get_hid_report_lengths") as caps:
            self.assertEqual(keyboard.poll([unit, dict(unit, usage_page=0xFF02, usage=2)]), [])
            caps.assert_not_called()
        self.assertEqual(normalize_device_display_name(raw_name, vid, pid), "AJAZZ AK820 MAX")
        self.assertEqual(normalize_device_display_name("普通键盘", vid, pid), "普通键盘")
        request = padded([0, 0x20, 1], 33)
        request[-1] = 0x21
        self.cycle(unit, request, padded([0x20, 1, 0, 71], 32), 71)

    def test_gamesir_sapjoy_variants_reuse_status_and_prove_both_reports(self):
        self.caps.return_value = (64, 32, 0)
        self.dev.get_report_descriptor.return_value = descriptor((0x81, 6, 64), (0x91, 7, 32))
        for pid, name, mode in [(0x100E, "GameSir Super Nova", "有线"),
                                (0x1050, "GameSir Tarantula Pro", "2.4G")]:
            with self.subTest(pid=pid):
                unit = collection(0x3537, pid, 0xFFA0, 1)
                normal = padded([6, 14, 0x0A, 1], 64)
                normal[13] = 87
                charged = normal.copy()
                charged[13] = 255
                self.cycle(unit, padded([7, 3, 0x0A, 1], 32), normal, 87, charged, None)
                self.dev.read.side_effect = [normal]
                reading, = self.provider.poll([unit])
                self.assertEqual((reading.name, reading.connection_mode), (name, mode))
                self.provider.poll([])
                self.dev.reset_mock()
        self.caps.return_value = (64, 32, 8)
        self.assertEqual(self.provider.poll([unit]), [])
        self.dev.write.assert_not_called()

    def test_kp20_suppresses_only_xinput_from_its_own_receiver(self):
        from battdock.providers.manager import DeviceManager
        from battdock.providers.base import DeviceBattery

        self.reports(64, 2)
        vendor = dict(collection(0x20BC, 0x5128, 0xFF, 3), container_id="kp20")
        sibling = dict(collection(0x20BC, 0x5128, 1, 5, suffix="&ig_00"), container_id="kp20")
        other = collection(0x045E, 0x028E, 1, 5, suffix="&ig_01")
        duplicate = DeviceBattery(device_id="xinput:0", name="KP20 XInput", brand="XInput",
                                  kind="gamepad", hid_path=sibling["path"], provider_name="xinput_gamepad",
                                  vid=0x20BC, pid=0x5128, percent=50)
        independent = DeviceBattery(device_id="xinput:1", name="Xbox", brand="Xbox", kind="gamepad",
                                    hid_path=other["path"], provider_name="xinput_gamepad",
                                    vid=0x045E, pid=0x028E, percent=76)
        self.dev.read.side_effect = [padded([2, 0xAD, 0x12, 8, 9], 64)]
        manager = DeviceManager()
        self.addCleanup(manager.stop)
        with patch("battdock.providers.xinput_provider.XInputGamepadProvider.poll", return_value=[duplicate, independent]):
            devices = manager.poll([vendor, sibling, other])
        self.assertEqual({device.hid_path: device.percent for device in devices},
                         {vendor["path"]: 74, other["path"]: 76})
        self.dev.open_path.assert_called_once_with(vendor["path"])
