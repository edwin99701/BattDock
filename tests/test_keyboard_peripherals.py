"""无线键盘和办公外设新增只读路径回归。"""

import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))

import unittest
from unittest.mock import Mock, patch

from battdock.providers import battery_queries as queries
from battdock.providers.wireless_keyboards import WirelessKeyboardsProvider
from test_deep_battery_queries import collection, descriptor, padded


class TestKeyboardPeripherals(unittest.TestCase):
    def setUp(self):
        self.reader = queries.BatteryQueryReader()
        self.dev = Mock()
        self.dev.write.side_effect = len
        self.open = self.enterContext(patch.object(queries.hid, "device", return_value=self.dev))
        self.caps = self.enterContext(patch.object(queries, "get_hid_report_lengths"))
        self.enterContext(patch.object(queries, "hid_drain"))

    def reports(self, number, length):
        self.dev.get_report_descriptor.return_value = descriptor((0x81, number, length), (0x91, number, length))
        self.caps.return_value = (length, length, 0)

    def test_f99_charging_sleep_and_exclusion_from_legacy_query(self):
        row = collection(0x05AC, 0x024F, 0xFF60, 0x61, 3, "F99 MAX Dongle")
        self.reports(0, 33)
        first = padded([0x55, 0x10, 0x18, 0], 32)
        first[12:16] = [0x45, 0x0C, 0x0A, 0x80]
        first[25:27] = [61, 1]
        second = padded([0x55, 0x10, 0x18, 0x18, 0, 0, 1], 32)
        self.dev.read.side_effect = [first, second, []]
        self.assertEqual(WirelessKeyboardsProvider().poll([row]), [])
        self.open.assert_not_called()
        live, = self.reader.poll([dict(row, interface_number=4), row], "test")
        self.assertEqual((live.percent, live.charging, live.hid_path), (61, True, row["path"]))
        sleeping, = self.reader.poll([row], "test")
        self.assertTrue(sleeping.connected and sleeping.asleep and sleeping.stale)
        self.assertEqual(sleeping.last_success_ts, live.last_success_ts)
        self.assertEqual(self.reader.poll([], "test"), [])
        self.assertEqual([c.args[0][:8] for c in self.dev.write.call_args_list],
                         [[0, 0xAA, 0x10, 0x18, 0, 0, 0, 0],
                          [0, 0xAA, 0x10, 0x18, 0x18, 0, 0, 1],
                          [0, 0xAA, 0x10, 0x18, 0, 0, 0, 0]])

    def test_aula_f87_v2_c_receives_only_its_own_identity(self):
        for vid, pid, page, usage, suffix, length in (
            (0x38A6, 0x2712, 0xFF68, 0x61, "", 65), (0x0C45, 0xFEFC, 0xFF80, 1, " Dongle", 33),
        ):
            with self.subTest(pid=pid):
                row = collection(vid, pid, page, usage, 2, "AULA F87ProV2C" + suffix)
                self.reports(0, length)
                reply = padded([0x55, 0x10, 0x38 if length == 65 else 0x18, 0], length - 1)
                foreign = reply.copy()
                reply[12:16], reply[25] = [0xA6, 0x38, 0x12, 0x27], 48
                self.dev.read.side_effect = [foreign, reply]
                self.dev.open_path.reset_mock()
                live, = self.reader.poll([dict(row, product_string="Generic HID"), row], "test")
                self.dev.open_path.assert_called_once_with(row["path"])
                self.assertEqual((live.percent, live.charging), (48, False))

    def test_weikav_requires_unnumbered_descriptor_and_usb_path(self):
        row = collection(0x0C45, 0xFEF9, 0xFF60, 0x61, 3, "NUT75 2.4G")
        self.reports(1, 65)
        self.assertEqual(self.reader.poll([row], "test"), [])
        self.dev.write.assert_not_called()
        self.reports(0, 65)
        self.assertEqual(self.reader.poll([dict(row, path=b"other")], "test"), [])
        reply = padded([0x55, 0x10], 64)
        reply[25] = 81
        self.dev.read.side_effect = [reply]
        live, = self.reader.poll([row], "test")
        self.assertEqual(live.percent, 81)

    def test_vgn_v98_v4_one_direct_status_query(self):
        row = collection(0x391D, 0x2A03, 0xFF60, 0x61)
        self.reports(7, 64)
        frame = padded([7, 0x87, 0, 0, 1, 0, 2, 94, 0x10], 64)
        self.dev.read.side_effect = [frame]
        live, = self.reader.poll([row], "test")
        self.assertEqual((live.percent, live.charging), (94, True))
        request, = self.dev.write.call_args.args
        self.assertEqual(request[:7], [7, 0x87, 0, 0, 1, 0, 0])
        self.assertEqual(sum(request) & 255, 255)

    def test_vgn_y2_does_not_send_handshake(self):
        row = collection(0x3554, 0xFB49, 0xFF02, 2, 1)
        self.reports(8, 17)
        frame = padded([8, 4, 0, 0, 0, 2, 79], 17)
        frame[-1] = (0x55 - sum(frame)) & 255
        self.dev.read.side_effect = [frame]
        live, = self.reader.poll([row], "test")
        self.assertEqual(live.percent, 79)
        self.assertEqual(self.dev.write.call_count, 1)
        self.assertEqual(self.dev.write.call_args.args[0][:2], [8, 4])

    def test_mchose_g3_requires_online_status_before_battery(self):
        row = collection(0x3837, 0x4245, 0xFF01, 0x10, 2, "MCHOSE G3 A")
        self.reports(0, 65)
        status = padded([0xAA, 0xED], 64)
        charge = padded([0xAA, 0x30], 64)
        charge[8:10] = [68, 1]
        asleep = status.copy()
        asleep[8] = 1
        self.dev.read.side_effect = [status, charge, asleep]
        live, = self.reader.poll([row], "test")
        self.assertEqual((live.name, live.percent, live.charging), ("MCHOSE G3 A", 70, True))
        offline, = self.reader.poll([row], "test")
        self.assertTrue(offline.asleep)
        self.assertEqual([c.args[0][1:3] for c in self.dev.write.call_args_list],
                         [[0x55, 0xED], [0x55, 0x30], [0x55, 0xED]])

    def test_g915_hidpp_retains_keyboard_kind_without_name_feature(self):
        from battdock.providers.logitech_hidpp import LogitechHidppProvider

        link = Mock()
        link.get_feature.side_effect = lambda index, feature: 6 if feature == 0x1001 else None
        slot = LogitechHidppProvider()._describe_slot(link, 0xFF, 0xC33E)
        self.assertEqual((slot.kind, slot.feature_id), ("keyboard", 0x1001))

    def test_lofree_shared_receiver_has_separate_link_and_power_reads(self):
        row = collection(0x05AC, 0x024F, 0xFF02, 2, 1, "2.4G Wireless Receiver")
        self.reports(8, 17)
        def response(command, value, charge=0):
            frame = padded([8, command, 0, 0, 0, 0, value, charge], 17)
            frame[-1] = (0x55 - sum(frame)) & 255
            return frame

        self.assertEqual(self.reader.poll([dict(row, interface_number=2)], "test"), [])
        self.open.assert_not_called()
        self.dev.read.side_effect = [response(3, 1), response(4, 64, 1), response(3, 0)]
        live, = self.reader.poll([row], "test")
        self.assertEqual((live.name, live.percent, live.charging), ("Lofree Flow Lite84", 64, True))
        stale, = self.reader.poll([row], "test")
        self.assertTrue(stale.asleep)
        self.assertEqual([call.args[0][-1] for call in self.dev.write.call_args_list], [0xCA, 0xC9, 0xCA])
        self.assertEqual(self.reader.poll([], "test"), [])
