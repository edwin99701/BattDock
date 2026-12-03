"""第三轮 HID 电量协议的零写入与生命周期回归。"""

import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))

import unittest
from unittest.mock import Mock, patch

from battdock.providers import base, passive_hid
from battdock.providers.extra_brands import ExtraBrandsProvider
from battdock.providers.rapoo_hid import RapooInputReader
from battdock.providers.wireless_keyboards import WirelessKeyboardsProvider


def entry(vid, pid, page, usage, interface=None, product="", collection=""):
    hardware = f"vid_{vid:04x}&pid_{pid:04x}"
    if interface is not None:
        hardware += f"&mi_{interface:02x}"
    return {
        "vendor_id": vid, "product_id": pid, "usage_page": page, "usage": usage,
        "interface_number": interface, "product_string": product,
        "path": f"\\\\?\\hid#{hardware}{collection}#mock".encode(),
    }


def descriptor(report_id, size, feature=False):
    identifier = bytes([0x85, report_id]) if report_id else b""
    return identifier + bytes([0x75, 8, 0x96]) + size.to_bytes(2, "little") + bytes([
        0xB1 if feature else 0x81, 2,
    ])


class Round3ProtocolsTests(unittest.TestCase):
    def setUp(self):
        self.provider = ExtraBrandsProvider()
        self.addCleanup(self.provider.stop)
        self.device = Mock()
        self.open_device = self.enterContext(patch.object(passive_hid.hid, "device", return_value=self.device))
        self.caps = self.enterContext(patch.object(passive_hid, "get_hid_report_lengths"))
        self.feature = self.enterContext(patch.object(passive_hid, "get_hid_feature_report"))

    def assert_no_writes(self):
        self.device.write.assert_not_called()
        self.device.send_feature_report.assert_not_called()

    def test_incott_charging_sleep_and_disconnect(self):
        mouse = entry(0x093A, 0x522C, 0xFF05, 1, 3, "incott 8K wireless mouse")
        self.caps.return_value = (8, 8, 8)
        self.device.get_report_descriptor.return_value = descriptor(9, 7)
        self.device.read.side_effect = [[], [9, 95, 16, 4, 0, 15, 15, 16], [],
                                        [9, 225, 16, 4, 0, 15, 15, 16], [9, 255, 0, 0, 0, 0, 0, 0], [],
                                        OSError("sleep"), []]
        pending, = self.provider.poll([mouse])
        self.assertIsNone(pending.percent)
        normal, = self.provider.poll([mouse])
        self.assertEqual((normal.name, normal.percent, normal.charging), ("Incott 8K Wireless Mouse", 95, False))
        charging, = self.provider.poll([mouse])
        self.assertEqual((charging.percent, charging.charging), (97, True))
        sleeping, = self.provider.poll([mouse])
        self.assertEqual((sleeping.device_id, sleeping.percent, sleeping.stale, sleeping.charging),
                         (charging.device_id, 97, True, False))
        after_reopen, = self.provider.poll([mouse])
        self.assertTrue(after_reopen.stale)
        self.assertEqual(self.provider.poll([]), [])
        self.assertEqual(self.device.close.call_count, 2)
        self.device.read.side_effect = None
        self.device.read.return_value = []
        plugged_back, = self.provider.poll([mouse])
        self.assertIsNone(plugged_back.percent)
        self.assert_no_writes()

    def test_rainy75_requires_descriptor_and_rejects_wrong_collection(self):
        keyboard = entry(0x36B0, 0x3071, 0xFF60, 0x61, 1)
        wrong = {**keyboard, "usage": 0x60, "path": keyboard["path"] + b"-wrong"}
        self.caps.return_value = (257, 257, 0)
        self.device.get_report_descriptor.return_value = descriptor(1, 256)
        unknown, = self.provider.poll([wrong, keyboard])
        self.assertIsNone(unknown.percent)
        self.device.open_path.assert_called_once_with(keyboard["path"])
        self.device.read.assert_not_called()
        self.device.get_report_descriptor.return_value = descriptor(0, 256)
        raw = [0xBE, 0xBB, 0, 63, 2, 0xED] + [0] * 250
        self.device.read.side_effect = [raw, [], [0xBE, 0xBB, 0, 10, 0, 0] + [0] * 250, []]
        current, = self.provider.poll([wrong, keyboard])
        self.assertEqual((current.name, current.percent, current.charging), ("WOB Rainy75 V2", 63, True))
        old, = self.provider.poll([keyboard])
        self.assertTrue(old.stale)
        self.assertEqual(old.last_success_ts, current.last_success_ts)
        self.provider.on_power_resume()
        self.assertEqual(self.device.close.call_count, 2)
        self.assert_no_writes()

    def test_inphic_wired_handoff_and_wrong_report_id(self):
        mouse = entry(0x7768, 0x6D2C, 0xFFB2, 1, 1)
        self.caps.return_value = (64, 0, 0)
        self.device.get_report_descriptor.return_value = descriptor(6, 63)
        raw = [6, 0xFA, 3, 0, 0, 3, 71, 1] + [0] * 56
        self.device.read.side_effect = [raw, [], raw[:6] + [0] + raw[7:], [7] + raw[1:], []]
        wired, = self.provider.poll([mouse])
        self.assertEqual((wired.percent, wired.connection_mode, wired.charging), (71, "有线", False))
        cached, = self.provider.poll([mouse])
        self.assertEqual((cached.percent, cached.stale), (71, True))
        self.assert_no_writes()

    def test_eweadn_unnumbered_payload_and_sibling_isolation(self):
        mouse = entry(0x04F3, 0x026F, 0xA, 0, 1, "X23 Pro Receiver", "&col04")
        sibling = {**mouse, "path": mouse["path"].replace(b"col04", b"col03")}
        self.caps.return_value = (32, 0, 0)
        self.device.get_report_descriptor.return_value = descriptor(0, 31)
        self.device.read.side_effect = [[1, 0, 0, 70] + [0] * 27, []]
        current, = self.provider.poll([sibling, mouse])
        self.device.open_path.assert_called_once_with(mouse["path"])
        self.assertEqual((current.name, current.percent), ("EWEADN X23 Pro", 70))
        self.assert_no_writes()

    def test_eweadn_numbered_report_rejects_foreign_input(self):
        mouse = entry(0x04F3, 0x026F, 0xA, 0, 1, "X23 Pro Receiver", "&col04")
        self.caps.return_value = (32, 0, 0)
        self.device.get_report_descriptor.return_value = descriptor(4, 31)
        self.device.read.side_effect = [[3, 0, 0, 0, 66] + [0] * 27, [], [4, 0, 0, 0, 69] + [0] * 27, []]
        unknown, = self.provider.poll([mouse])
        self.assertIsNone(unknown.percent)
        current, = self.provider.poll([mouse])
        self.assertEqual(current.percent, 69)

    def test_veekos_shared_pid_only_reads_proven_feature_page(self):
        keyboard = entry(0x3151, 0x5026, 0xFFFF, 2, 2, "Veekos 2.4G Wireless Keyboard")
        self.caps.return_value = (0, 0, 65)
        self.device.get_report_descriptor.return_value = descriptor(0x83, 64, feature=True)
        self.feature.return_value = [0x83, 0, 82, 100] + [0] * 61
        self.assertEqual(self.provider.poll([{**keyboard, "product_string": "Other keyboard"}]), [])
        self.feature.assert_not_called()
        current, = self.provider.poll([keyboard])
        self.assertEqual((current.name, current.percent), ("Veekos Shine 60", 82))
        self.feature.assert_called_once_with(keyboard["path"], 0x83, 65)
        with patch("battdock.providers.wireless_keyboards.get_hid_report_lengths", return_value=(0, 0, 65)):
            self.assertEqual(WirelessKeyboardsProvider().poll([keyboard]), [])
        self.assert_no_writes()

    def test_veekos_ignores_unproven_id_and_reads_unnumbered_page(self):
        keyboard = entry(0x3151, 0x5026, 0xFFFF, 2, 2, "Veekos 2.4G Wireless Keyboard")
        self.caps.return_value = (0, 0, 65)
        self.device.get_report_descriptor.return_value = descriptor(0x82, 64, feature=True)
        unknown, = self.provider.poll([keyboard])
        self.assertIsNone(unknown.percent)
        self.feature.assert_not_called()
        self.device.get_report_descriptor.return_value = descriptor(0, 64, feature=True)
        self.feature.return_value = [0, 0, 48, 100] + [0] * 61
        current, = self.provider.poll([keyboard])
        self.assertEqual(current.percent, 48)
        self.feature.assert_called_once_with(keyboard["path"], 0, 65)
        self.assert_no_writes()

    def test_pulse_explore_shared_receiver_sleeps_and_model_change_clears_cache(self):
        receiver = entry(0x054C, 0x0ECC, 0xFF01, 0x20)
        self.caps.return_value = (64, 0, 64)
        raw = [0xB0, 0x50, 1] + [0] * 61
        raw[29] = 0x11
        raw[39] = 1
        raw[55:57] = [0xDF, 0x20]
        other = raw.copy()
        other[29] = 0x10
        asleep = raw.copy()
        asleep[39] = 0
        self.feature.side_effect = [other, raw, None, asleep, other, None]
        self.assertEqual(self.provider.poll([receiver]), [])
        active, = self.provider.poll([receiver])
        self.assertEqual((active.name, active.percent), ("Sony PULSE Explore", 87))
        self.assertIsNone(active.sub_batteries.left_percent)
        cached, = self.provider.poll([receiver])
        self.assertTrue(cached.stale)
        sleeping, = self.provider.poll([receiver])
        self.assertEqual((sleeping.percent, sleeping.asleep), (None, True))
        self.assertEqual(self.provider.poll([receiver]), [])
        self.assertEqual(self.provider.poll([receiver]), [])
        self.open_device.assert_not_called()

    def test_pulse_explore_case_charging_and_unplug(self):
        case = entry(0x054C, 0x0ED0, 0xFF13, 1, product="PULSE Explore")
        self.caps.return_value = (64, 62, 64)
        raw = [0xB0, 0x50, 1] + [0] * 61
        raw[29:31] = [0x11, 1]
        raw[55:57] = [0xBF, 0x30]
        self.feature.side_effect = [raw, None, None]
        active, = self.provider.poll([case])
        self.assertEqual((active.percent, active.charging), (73, True))
        self.assertEqual(active.sub_batteries.left_percent, 100)
        self.assertTrue(active.sub_batteries.right_charging)
        self.assertIsNone(active.sub_batteries.case_percent)
        sleeping, = self.provider.poll([case])
        self.assertFalse(sleeping.sub_batteries.right_charging)
        self.assertEqual(self.provider.poll([]), [])
        unknown, = self.provider.poll([case])
        self.assertIsNone(unknown.percent)
        self.assert_no_writes()

    def test_windows_feature_read_uses_zero_access_and_releases_handle(self):
        dll = Mock()
        dll.kernel32.CreateFileW.return_value = 42

        def read_feature(handle, buffer, size):
            self.assertEqual((handle.value, buffer[0], size), (42, 0xB0, 64))
            buffer[1] = 0x50
            return True

        dll.hid.HidD_GetFeature.side_effect = read_feature
        with patch.object(base.sys, "platform", "win32"), patch.object(base.ctypes, "windll", dll, create=True):
            raw = base.get_hid_feature_report(b"test-path", 0xB0, 64)
        self.assertEqual(raw[:2], [0xB0, 0x50])
        dll.kernel32.CreateFileW.assert_called_once_with("test-path", 0, 3, None, 3, 0, None)
        self.assertEqual(dll.kernel32.CloseHandle.call_args.args[0].value, 42)
        dll.hid.HidD_SetFeature.assert_not_called()

    def test_rapoo_vt3s_retains_last_good_sample_until_disconnect(self):
        receiver = entry(0x24AE, 0x1411, 0xFF00, 2)
        reader = RapooInputReader()
        self.addCleanup(reader.close)
        self.device.get_report_descriptor.return_value = descriptor(7, 18)
        raw = [7, 0, 0, 0, 0, 0, 0, 1, 67, 0, 0, 0, 0, 0x11, 0x46, 0, 0, 0, 0x80]
        self.device.read.side_effect = [raw, [7] * 19, [], OSError("sleep"), []]
        with patch("battdock.providers.rapoo_hid.get_hid_report_lengths", return_value=(19, 0, 0)):
            current, = reader.poll([receiver], "test")
            self.assertEqual((current.name, current.percent), ("Rapoo VT3S", 67))
            sleeping, = reader.poll([receiver], "test")
            self.assertEqual((sleeping.percent, sleeping.stale), (67, True))
            self.assertEqual(reader.poll([], "test"), [])
            after, = reader.poll([receiver], "test")
            self.assertIsNone(after.percent)
        self.assert_no_writes()
