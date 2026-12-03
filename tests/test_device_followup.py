"""本轮市售外设的实测报文字段与共用接收器回归。"""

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
from battdock.providers.manager import DeviceManager
from test_deep_battery_queries import collection, descriptor, padded


def rk_reply(command, payload):
    raw = padded([0x13, command, 1, 0, len(payload), *payload], 20)
    raw[-1] = sum(raw[:-1]) & 255
    return raw


class FollowupDeviceTests(unittest.TestCase):
    def setUp(self):
        self.provider = ExtraBrandsProvider()
        self.addCleanup(self.provider.stop)
        self.dev = Mock()
        self.dev.write.side_effect = len
        self.dev.send_feature_report.side_effect = len
        self.dev.read.return_value = []
        self.dev.get_feature_report.return_value = []
        self.caps = self.enterContext(patch.object(queries, "get_hid_report_lengths"))
        self.enterContext(patch.object(queries.hid, "device", return_value=self.dev))
        self.enterContext(patch.object(queries, "hid_drain"))
        self.enterContext(patch.object(queries, "sleep"))

    def io(self, length, report_id):
        self.caps.return_value = (length, length, 0)
        self.dev.get_report_descriptor.return_value = descriptor(
            (0x81, report_id, length), (0x91, report_id, length))

    def feature(self, length, report_id):
        self.caps.return_value = (0, 0, length)
        self.dev.get_report_descriptor.return_value = descriptor((0xB1, report_id, length))

    def test_rk_replaced_keyboard_evicts_previous_manager_reading(self):
        self.io(20, 0x13)
        manager = DeviceManager()
        self.addCleanup(manager.stop)
        unit = collection(0x258A, 0x01BB, 0xFF02, 2)
        rk = rk_reply(5, [0x0A, 0, 0, 0, 0, 0x46])
        foreign = rk_reply(5, [3, 0, 0, 0, 0, 0x77])
        battery = rk_reply(0x4A, [64, 0x10])
        corrupt = rk.copy()
        corrupt[-1] ^= 1
        self.dev.read.side_effect = [foreign, corrupt, [], rk, battery, [], foreign, []]
        self.assertEqual(manager.poll([unit]), [])
        self.assertEqual(manager.poll([unit]), [])
        current, = manager.poll([unit])
        self.assertEqual((current.name, current.percent, current.charging, current.hid_path),
                         ("Royal Kludge R98Pro V2", 64, False, unit["path"]))
        old, = manager.poll([unit])
        self.assertTrue(old.connected and old.asleep and old.stale)
        self.assertEqual(old.percent, 64)
        self.assertEqual(manager.poll([unit]), [])
        self.assertEqual(manager.poll([unit]), [])
        self.assertEqual(manager.poll([]), [])
        self.assertEqual([call.args[0] for call in self.dev.write.call_args_list],
                         [rk_reply(5, [])] * 3 + [rk_reply(0x4A, [])] + [rk_reply(5, [])] * 3)

    def test_rk_shared_pid_requires_output_descriptor_and_never_overrides_name(self):
        from battdock.providers.device_naming import normalize_device_display_name

        self.io(20, 0x12)
        unit = collection(0x258A, 0x0233, 0xFF02, 2)
        self.assertEqual(self.provider.poll([unit]), [])
        self.dev.write.assert_not_called()
        self.assertEqual(normalize_device_display_name("Other Keyboard", 0x258A, 0x0233), "Other Keyboard")

    def test_sora_v3_feature_only_and_offline_cleanup(self):
        self.feature(16, 6)
        unit = collection(0x093A, 0xEB02, 0xFF01, 1)
        request = padded([6, 0x12, 0, 0, 1], 16)
        reply = request.copy()
        reply[8] = 56
        self.dev.get_feature_report.side_effect = [request, reply, [], []]
        result, = self.provider.poll([unit])
        self.assertEqual((result.percent, result.charging, result.hid_path), (56, False, unit["path"]))
        stale, = self.provider.poll([unit])
        self.assertTrue(stale.asleep and stale.stale and stale.connected)
        self.assertEqual(stale.percent, 56)
        self.assertEqual(self.provider.poll([]), [])
        fresh, = self.provider.poll([unit])
        self.assertIsNone(fresh.percent)
        self.assertEqual([call.args[0] for call in self.dev.send_feature_report.call_args_list], [request] * 3)
        self.dev.write.assert_not_called()

    def test_akitsu_models_use_only_battery_feature(self):
        self.feature(65, 0)
        unit = collection(0x373E, 0x0067, 0xFFFF, 0)
        self.dev.get_feature_report.side_effect = [
            padded([0, 0xA2, 0, 2, 2, 0, 0x83, 1, 61], 65),
            padded([0, 0xA0, 0, 2, 2, 0, 0x83], 65)]
        result, = self.provider.poll([unit])
        self.assertEqual((result.percent, result.charging, result.hid_path), (61, True, unit["path"]))
        stale, = self.provider.poll([unit])
        self.assertTrue(stale.asleep and not stale.charging)
        self.assertEqual(stale.percent, 61)
        self.assertEqual(self.provider.poll([]), [])
        self.assertEqual([call.args[0][:7] for call in self.dev.send_feature_report.call_args_list],
                         [[0, 0, 0, 2, 2, 0, 0x83]] * 2)
        self.dev.write.assert_not_called()

    def test_crociris_status_ignores_unlinked_level(self):
        self.io(65, 0)
        unit = collection(0x36F9, 0xAA20, 0xFF0A, 1)
        self.dev.read.side_effect = [padded([0x55, 0x12, 5, 0, 1, 53, 0, 1], 64),
                                     padded([0x55, 0x12, 5, 0, 1, 12, 0, 0], 64), []]
        result, = self.provider.poll([unit])
        self.assertEqual((result.percent, result.charging), (53, True))
        stale, = self.provider.poll([unit])
        self.assertTrue(stale.asleep and stale.stale)
        self.assertEqual(stale.percent, 53)
        self.assertEqual(self.provider.poll([]), [])
        self.assertEqual(self.dev.write.call_args.args[0], padded([0, 0xAA, 0x12, 0, 0], 65))

    def test_nordic_directions_checksum_and_variant_offset(self):
        self.io(65, 0)
        unit = collection(0x1915, 0x073C, 0xFF0A, 1)
        reply = padded([0x41, 0, 0x81, 1, 0, 0, 0x15, 0x19, 0, 0, 0, 63], 64)
        reply[-1] = (0xA1 - sum(reply[:-1])) & 255
        corrupt = reply.copy()
        corrupt[11] = 10
        self.dev.read.side_effect = [corrupt, reply]
        result, = self.provider.poll([unit])
        self.assertEqual((result.percent, result.charging, result.connection_mode), (63, False, "有线"))
        self.assertEqual(self.dev.write.call_args.args[0], padded([0, 1, 0, 0x81, 1], 64) + [0x1E])
        self.assertEqual(self.provider.poll([]), [])
        wireless = collection(0x1915, 0x0728, 0xFF0A, 1)
        reply[6] = 48
        reply[-1] = (0xA1 - sum(reply[:-1])) & 255
        self.dev.read.side_effect = [reply]
        reading, = self.provider.poll([wireless])
        self.assertEqual((reading.percent, reading.connection_mode), (48, "2.4G"))
        self.assertEqual(self.dev.write.call_args.args[0], padded([0, 0x41, 0, 0x81, 1], 64) + [0xDE])

    def test_mg6_pro_read_access_and_usb_presence(self):
        self.io(65, 0)
        unit = collection(0x2E3C, 0x00A5, 0xFFF2, 1)
        reply = padded([1, 1, 2, 0x10, 0x50, 0x0F, 42, 0, 0, 0, 1], 64)
        offline = reply.copy()
        offline[3] = 0
        self.dev.read.side_effect = [reply, offline, []]
        result, = self.provider.poll([unit])
        self.assertEqual((result.percent, result.charging, result.connection_mode), (42, False, "有线"))
        stale, = self.provider.poll([unit])
        self.assertTrue(stale.asleep and stale.stale and stale.connected)
        self.assertEqual(stale.percent, 42)
        self.assertEqual(self.provider.poll([]), [])
        self.assertEqual(self.dev.write.call_args.args[0], padded([0, 1, 1, 2, 1], 65))

    def test_motospeed_only_asks_receiver_and_reads_keychron_status(self):
        self.caps.return_value = (64, 64, 0)
        self.dev.get_report_descriptor.return_value = descriptor((0x81, 0xB4, 64), (0x91, 0xB3, 64))
        unit = collection(0x0BDA, 0xFFE0, 0xFFC1, 1)
        cable = collection(0x0BDA, 0xFFF1, 0xFFF1, 1)
        reply = padded([0xB4, 6], 64)
        reply[20] = 0x80 | 41
        self.dev.read.side_effect = [reply]
        reading, = self.provider.poll([unit, cable])
        self.assertEqual((reading.name, reading.percent, reading.charging), ("Motospeed X6", 41, True))
        self.dev.open_path.assert_called_once_with(unit["path"])
        self.dev.write.assert_called_once_with(padded([0xB3, 6], 64))
