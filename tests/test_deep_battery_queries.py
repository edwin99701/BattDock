"""带固定协议出处的电量查询及拓扑回归。"""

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
from battdock.providers.wireless_keyboards import WirelessKeyboardsProvider


def collection(vid, pid, page, usage, interface=2, product="", suffix=""):
    path = rf"\\?\hid#vid_{vid:04x}&pid_{pid:04x}&mi_{interface:02x}{suffix}#mock".encode()
    return dict(path=path, vendor_id=vid, product_id=pid, usage_page=page, usage=usage,
                interface_number=interface, product_string=product)


def descriptor(*reports):
    raw = bytearray()
    for report, identifier, size in reports:
        if identifier:
            raw.extend((0x85, identifier))
        raw.extend((0x75, 8, 0x96, (size - 1) & 255, (size - 1) >> 8, report, 2))
    return bytes(raw)


def padded(prefix, length):
    return list(prefix) + [0] * (length - len(prefix))


def compx(command, level, charge=0):
    raw = padded([8, command, 0, 0, 0, 2, level, charge], 17)
    raw[-1] = (0x55 - sum(raw[:-1])) & 255
    return raw


class DeepBatteryQueriesTests(unittest.TestCase):
    def setUp(self):
        self.provider = ExtraBrandsProvider()
        self.addCleanup(self.provider.stop)
        self.device = Mock()
        self.device.write.side_effect = len
        self.device.send_feature_report.side_effect = len
        self.device.read.return_value = []
        self.caps = self.enterContext(patch.object(queries, "get_hid_report_lengths"))
        self.open = self.enterContext(patch.object(queries.hid, "device", return_value=self.device))
        self.enterContext(patch.object(queries, "sleep"))
        self.enterContext(patch.object(queries, "hid_drain"))

    def test_atk_cmedia_charging_then_sleep_and_disconnect(self):
        dongle = collection(0x373B, 0x12D4, 0xFF90, 1)
        self.caps.return_value = (64, 64, 0)
        self.device.get_report_descriptor.return_value = descriptor((0x81, 0x55, 64), (0x91, 0x55, 64))
        self.device.read.side_effect = [padded([0x55, 0x65, 68, 3], 64), OSError("idle"), []]
        wrong = dict(dongle, usage_page=0xFF82)
        reading, = self.provider.poll([wrong, dongle])
        self.assertEqual((reading.percent, reading.charging, reading.hid_path), (68, True, dongle["path"]))
        sleeping, = self.provider.poll([dongle])
        self.assertTrue(sleeping.stale and sleeping.asleep and sleeping.connected)
        self.assertFalse(sleeping.charging)
        self.assertEqual(sleeping.last_success_ts, reading.last_success_ts)
        self.assertEqual(self.provider.poll([]), [])
        replugged, = self.provider.poll([dongle])
        self.assertIsNone(replugged.percent)
        self.assertEqual(self.device.close.call_count, 3)
        self.assertEqual([c.args[0] for c in self.device.write.call_args_list], [padded([0x55, 0x65, 1], 64)] * 3)
        self.device.send_feature_report.assert_not_called()

    def test_xiberia_requires_exact_name_and_constant_only_output(self):
        item = collection(0x36F9, 0xC001, 0xFF90, 1, product="XIBERIA K03S Wireless 7.1")
        self.caps.return_value = (64, 64, 0)
        self.device.get_report_descriptor.return_value = descriptor((0x81, 0x55, 64))
        self.assertEqual(self.provider.poll([dict(item, product_string="Other product")]), [])
        self.open.assert_not_called()
        with patch.object(queries, "has_constant_hid_output", side_effect=[False, True]):
            self.assertEqual(self.provider.poll([item]), [])
            self.device.write.assert_not_called()
            self.device.read.return_value = padded([0x55, 0x65, 100, 4], 64)
            reading, = self.provider.poll([item])
        self.assertTrue(reading.full and not reading.charging)
        self.device.write.assert_called_once_with(padded([0x55, 0x65, 1], 64))

    def test_g930_feature_read_rejects_echo_and_closes(self):
        item = collection(0x046D, 0x0A1F, 0xFF00, 1)
        self.caps.return_value = (0, 0, 64)
        self.device.get_report_descriptor.return_value = descriptor((0xB1, 0xFF, 64))
        reply = padded([0xFF], 64)
        reply[13] = 91
        echo = padded([0xFF, 9, 0, 0xFD, 0xF4, 0x10, 5, 0xB1, 0xBF, 0xA0, 4], 64)
        self.device.get_feature_report.side_effect = [reply] * 3 + [echo] * 3
        reading, = self.provider.poll([item])
        self.assertEqual((reading.name, reading.percent, reading.hid_path), ("Logitech G930", 100, item["path"]))
        sleeping, = self.provider.poll([item])
        self.assertTrue(sleeping.stale)
        self.assertEqual(self.provider.poll([]), [])
        self.assertEqual(self.device.close.call_count, 2)
        self.device.write.assert_not_called()
        self.assertTrue(all(c.args == (0xFF, 64) for c in self.device.get_feature_report.call_args_list))

    def test_oem_mouse_link_battery_and_invalid_checksum(self):
        item = collection(0x3554, 0xF508, 0xFF02, 2)
        self.caps.return_value = (17, 17, 0)
        self.device.get_report_descriptor.return_value = descriptor((0x81, 8, 17), (0x91, 8, 17))
        corrupt = compx(4, 89)
        corrupt[-1] ^= 1
        self.device.read.side_effect = [compx(3, 1), corrupt, compx(4, 74, 1), compx(3, 0)]
        self.assertEqual(self.provider.poll([dict(item, usage=1)]), [])
        reading, = self.provider.poll([item])
        self.assertEqual((reading.percent, reading.charging), (74, True))
        asleep, = self.provider.poll([item])
        self.assertTrue(asleep.asleep and asleep.stale)
        self.assertEqual([c.args[0][1] for c in self.device.write.call_args_list], [3, 4, 3])
        self.assertTrue(all(sum(c.args[0]) & 255 == 0x55 for c in self.device.write.call_args_list))
        self.assertEqual(self.provider.poll([]), [])

    def test_page_feature_query_echo_and_charge(self):
        for vid, pid in ((0x258A, 0x2035), (0x37B0, 0x0009), (0x36A7, 0xA871)):
            with self.subTest(vid=vid, pid=pid):
                item = collection(vid, pid, 0xFFFF, 0)
                self.caps.return_value = (0, 0, 65)
                self.device.get_report_descriptor.return_value = descriptor((0xB1, 0, 65))
                request = padded([0, 0, 0, 2, 2, 0, 0x83], 65)
                reply = padded([0, 0xA1, 0, 2, 2, 0, 0x83, 1, 48], 65)
                self.device.get_feature_report.side_effect = [request, reply]
                self.device.send_feature_report.reset_mock()
                result, = self.provider.poll([item])
                self.device.send_feature_report.assert_called_once_with(request)
                self.assertEqual((result.percent, result.charging, result.hid_path), (48, True, item["path"]))
                self.assertEqual(self.provider.poll([]), [])

    def test_page_duplicates_are_not_opened(self):
        item = collection(0x258A, 0x2022, 0xFFFF, 0)
        sibling = collection(0x258A, 0x2022, 0xFFFF, 0, suffix="&col02")
        for row in (item, sibling):
            row["container_id"] = "f71ae797-ce51-454e-9d62-f0154d31429d"
        self.caps.return_value = (0, 0, 65)
        self.assertEqual(self.provider.poll([item, sibling]), [])
        self.open.assert_not_called()

    def test_ninjutso_status_report_and_offline_link(self):
        item = collection(0x1915, 0xAE1C, 0xFFA0, 1)
        self.caps.return_value = (0, 0, 705)
        self.device.get_report_descriptor.return_value = descriptor((0xB1, 4, 705), (0xB1, 5, 32))
        reply = padded([5, 0x15], 32)
        reply[9:13] = [50, 1, 0, 1]
        offline = reply.copy()
        offline[12] = 0
        self.device.get_feature_report.side_effect = [reply, offline]
        reading, = self.provider.poll([item])
        self.assertEqual((reading.percent, reading.charging), (50, True))
        asleep, = self.provider.poll([item])
        self.assertTrue(asleep.stale)
        self.assertEqual(self.device.send_feature_report.call_args.args[0][:5], [5, 0x15, 0, 0, 1])
        self.device.write.assert_not_called()

    def test_kone_unnumbered_and_mismatched_battery_fields(self):
        item = collection(0x1E7D, 0x2C8E, 0xFF00, 1)
        self.caps.return_value = (65, 65, 0)
        self.device.get_report_descriptor.return_value = descriptor((0x81, 0, 65), (0x91, 0, 65))
        reply = padded([0x90, 0x0A, 4, 0, 0, 80], 64)
        reply[10] = 80
        uncertain = reply.copy()
        uncertain[10] = 70
        self.device.read.side_effect = [reply, uncertain, []]
        self.assertEqual(self.provider.poll([dict(item, interface_number=1)]), [])
        known, = self.provider.poll([item])
        self.assertEqual(known.percent, 80)
        unknown, = self.provider.poll([item])
        self.assertTrue(unknown.stale)
        self.assertTrue(all(c.args[0] == padded([0, 0x90, 0x0A], 65) for c in self.device.write.call_args_list))

    def test_ajazz_shared_pid_routes_only_proven_collection(self):
        item = collection(0x0C45, 0xFEFE, 0xFF60, 0x61, 3, "AJAZZ AK980 PRO 2.4G")
        self.caps.return_value = (33, 33, 0)
        self.device.get_report_descriptor.return_value = descriptor((0x81, 0, 33), (0x91, 0, 33))
        reply = padded([0x20, 1, 0, 64], 32)
        reply[-1] = sum(reply[:-1]) & 255
        self.device.read.return_value = reply
        with patch("battdock.providers.wireless_keyboards.get_hid_report_lengths", return_value=(33, 33, 0)):
            self.assertEqual(WirelessKeyboardsProvider().poll([item]), [])
        self.open.assert_not_called()
        wrong = dict(item, interface_number=4)
        known, = self.provider.poll([wrong, item])
        self.assertEqual((known.percent, known.hid_path), (64, item["path"]))
        self.device.open_path.assert_called_once_with(item["path"])
        self.assertEqual(self.device.write.call_args.args[0][-1], 0x21)

    def test_nari_uses_only_feature_status_and_hides_charging_percentage(self):
        unit = collection(0x1532, 0x051C, 0xFF00, 1, 5)
        self.caps.return_value = (0, 0, 64)
        self.device.get_report_descriptor.return_value = descriptor((0xB1, 0xFF, 64))
        prefix = [0xFF, 0x0F, 5, 0xFE, 0x12, 4, 0x1F, 8, 5, 0, 0]
        cooling = padded(prefix + [2, 0x0D, 0xE0, 30], 64)
        wired = padded(prefix + [9, 0x10, 0x80, 80], 64)
        self.device.get_feature_report.side_effect = [cooling, wired]
        self.assertEqual(self.provider.poll([dict(unit, interface_number=4)]), [])
        normal, = self.provider.poll([unit])
        self.assertEqual(normal.percent, 30)
        charging, = self.provider.poll([unit])
        self.assertTrue(charging.online and charging.charging)
        self.assertIsNone(charging.percent)
        self.device.write.assert_not_called()
        self.assertEqual(self.provider.poll([]), [])

    def test_chroma_checks_property_echo_and_reply_xor(self):
        unit = collection(0x1532, 0x0574, 0xFF14, 1)
        self.caps.return_value = (64, 64, 0)
        self.device.get_report_descriptor.return_value = descriptor((0x81, 2, 64), (0x91, 2, 64))

        def reply(prop, value):
            raw = padded([2, 2, 0x60, 0, 0, 0, 5, 0, 0x80, 0x80, prop, 1, 1, value], 64)
            for byte in raw[1:62]:
                raw[62] ^= byte
            return raw

        corrupt = reply(0x21, 90)
        corrupt[62] ^= 1
        self.device.read.side_effect = [corrupt, reply(0x21, 76), reply(0x2A, 1)]
        reading, = self.provider.poll([unit])
        self.assertEqual((reading.percent, reading.charging, reading.hid_path), (76, True, unit["path"]))
        self.assertEqual([c.args[0][10] for c in self.device.write.call_args_list], [0x21, 0x2A])
        self.assertEqual(self.provider.poll([]), [])

    def test_comp_x_mouse_is_not_sent_to_legacy_vgn_reader(self):
        from battdock.providers.vgn_provider import VgnCompxProvider

        item = collection(0x3554, 0xF508, 0xFF02, 2)
        known_vgn = collection(0x3554, 0xFB3E, 0xFF02, 2)
        vgn = VgnCompxProvider()
        with patch.object(vgn._vgn_reader, "read_all", return_value=[]) as read:
            vgn.poll([item, known_vgn])
        self.assertEqual(read.call_args.kwargs["hid_snapshot"], [known_vgn])

    def test_steelseries_new_variants_use_only_status_query_and_path(self):
        from battdock.providers.steelseries_hid import SteelSeriesHidProvider

        for pid, raw, expected, charging in ((0x2317, [0, 0, 0, 3, 3, 77, 80], 77, False),
                                              (0x22AB, [0, 0, 48, 1, 0, 0, 0], 48, True)):
            with self.subTest(pid=pid):
                provider = SteelSeriesHidProvider()
                item = collection(0x1038, pid, 0xFFC0, 1, 3)
                self.device.read.side_effect = [raw, []]
                self.device.write.reset_mock()
                with (patch("battdock.providers.steelseries_hid.get_hid_report_lengths", return_value=(65, 65, 0)),
                      patch("battdock.providers.steelseries_hid.hid_drain")):
                    self.assertEqual(provider.poll([dict(item, usage=2)]), [])
                    normal, = provider.poll([item])
                    self.assertEqual((normal.percent, normal.charging, normal.hid_path),
                                     (expected, charging, item["path"]))
                    if pid == 0x2317:
                        self.assertEqual((normal.sub_batteries.left_percent, normal.sub_batteries.right_percent), (77, 80))
                    stale, = provider.poll([item])
                    self.assertTrue(stale.stale)
                    self.assertEqual(provider.poll([]), [])
                self.assertEqual([c.args[0][:2] for c in self.device.write.call_args_list], [[0, 0xB0]] * 2)

    def test_hyperx_cloud_iii_new_receiver_isolated_and_cached(self):
        from battdock.providers.hyperx_hid import HyperXHidProvider

        provider = HyperXHidProvider()
        unit = collection(0x03F0, 0x0FCC, 0xFF13, 1)
        self.device.read.side_effect = [[0x66, 0x82, 1], [0x66, 0x8A, 1], [0x66, 0x89, 0x10, 1, 90], []]
        with (patch("battdock.providers.hyperx_hid.get_hid_report_lengths", return_value=(62, 62, 0)),
              patch("battdock.providers.hyperx_hid.hid_drain")):
            self.assertEqual(provider.poll([dict(unit, usage_page=1)]), [])
            reading, = provider.poll([unit])
            self.assertEqual((reading.percent, reading.charging, reading.hid_path), (90, True, unit["path"]))
            stale, = provider.poll([unit])
            self.assertTrue(stale.stale and stale.connected)
            self.assertEqual(provider.poll([]), [])
        self.assertEqual([c.args[0][1] for c in self.device.write.call_args_list], [0x82, 0x8A, 0x89, 0x82])
        self.assertEqual(self.device.close.call_count, 2)

    def test_hyperx_cloud_core_dts_feature_charge_and_full(self):
        from battdock.providers.hyperx_hid import HyperXHidProvider

        provider = HyperXHidProvider()
        unit = collection(0x0951, 0x173F, 0xFF00, 1)
        self.device.get_report_descriptor.return_value = descriptor((0xB1, 0xFF, 64))
        link = padded([0xFF, 0x12, 0x05], 64)
        link[11] = 1
        frame = link.copy()
        frame[9] = 6
        frame[11:13] = (4130).to_bytes(2, "little")
        self.device.get_feature_report.side_effect = [link, frame]
        with (patch("battdock.providers.hyperx_hid.get_hid_report_lengths", return_value=(0, 0, 64)),
              patch("battdock.providers.hyperx_hid.hid_drain")):
            reading, = provider.poll([unit])
        self.assertTrue(reading.full)
        self.assertEqual(reading.percent, 100)
        self.device.write.assert_not_called()
        self.assertEqual(len(self.device.send_feature_report.call_args_list), 2)

    def test_astro_gen3_uses_descriptor_framing_and_current_ui_read(self):
        unit = collection(0x9886, 0x0015, 0xFF32, 0x74, 6)
        self.caps.return_value = (65, 65, 0)
        self.device.get_report_descriptor.return_value = descriptor((0x81, 0, 65), (0x91, 0, 65))
        state = padded([2, 2, 1, 2], 64)
        battery = padded([2, 2, 16], 64)
        battery[15:19] = [2, 4, 128 | 66, 0]
        self.device.read.side_effect = [state, battery]
        self.assertEqual(self.provider.poll([dict(unit, interface_number=0)]), [])
        reading, = self.provider.poll([unit])
        self.assertEqual((reading.percent, reading.charging, reading.hid_path), (66, True, unit["path"]))
        self.assertEqual([c.args[0][:5] for c in self.device.write.call_args_list],
                         [[0, 2, 0x54, 0, 0], [0, 2, 0x72, 1, 1]])
        self.assertEqual(self.provider.poll([]), [])

    def test_roccat_headset_strips_report_id_and_quiet_fallback(self):
        unit = collection(0x1E7D, 0x3A3F, 0xFF00, 1)
        self.caps.return_value = (65, 65, 0)
        self.device.get_report_descriptor.return_value = descriptor((0x81, 0, 65), (0x91, 0, 65))
        incoming = padded([0x8A, 0x83, 6, 2, 3, 0, 0xA0, 0x0F, 0, 0, 0], 64)
        charged = incoming.copy()
        charged[10] = 1
        self.device.read.side_effect = [incoming, charged, []]
        reading, = self.provider.poll([unit])
        charging, = self.provider.poll([unit])
        asleep, = self.provider.poll([unit])
        self.assertEqual(reading.percent, 92)
        self.assertTrue(charging.charging and charging.online)
        self.assertIsNone(charging.percent)
        self.assertTrue(asleep.stale and asleep.asleep)
        self.assertEqual(self.device.write.call_args.args[0][:5], [0, 0x8A, 7, 6, 1])
        self.assertEqual(self.provider.poll([]), [])
