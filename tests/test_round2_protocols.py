"""第二轮上游外设协议的 Mock 回归。"""

import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))

import unittest
from unittest.mock import patch
from zlib import crc32

from battdock.providers import DeviceManager, STATUS_PROTOCOL
from battdock.providers.device_naming import normalize_device_display_name


class TestPlayStationBattery(unittest.TestCase):
    def test_supported_sony_transports_read_without_sending_commands(self):
        cases = (
            (0x05C4, False, 0x01, 30, 0x04, 45, False, False),
            (0x09CC, True, 0x11, 32, 0x17, 75, True, False),
            (0x0BA0, False, 0x01, 30, 0x1B, 100, False, True),
            (0x0CE6, False, 0x01, 53, 0x15, 55, True, False),
            (0x0DF2, True, 0x31, 54, 0x2A, 100, False, True),
        )
        for pid, bluetooth, report_id, offset, status, percent, charging, full in cases:
            with self.subTest(pid=pid), patch("battdock.providers.controller_hid.hid.device") as device:
                from battdock.providers.extra_brands import ExtraBrandsProvider

                provider = ExtraBrandsProvider()
                path = b"hid#{00001124-gamepad}" if bluetooth else b"hid#vid_gamepad"
                entry = {"vendor_id": 0x054C, "product_id": pid, "usage_page": 1, "usage": 5, "path": path}
                frame = bytearray(78 if bluetooth else 64)
                frame[0], frame[offset] = report_id, status
                if bluetooth:
                    frame[-4:] = crc32(b"\xA1" + frame[:-4]).to_bytes(4, "little")
                handle = device.return_value
                handle.read.side_effect = [list(frame), OSError("设备休眠")]
                [live] = provider.poll([dict(entry, usage=2), entry])
                self.assertEqual((live.percent, live.charging, live.full), (percent, charging, full))
                self.assertEqual(live.support_status, STATUS_PROTOCOL)
                self.assertTrue(live.online)
                handle.open_path.assert_called_once_with(path)
                [offline] = provider.poll([entry])
                self.assertEqual(offline.device_id, live.device_id)
                self.assertTrue(offline.connected and offline.asleep and offline.stale)
                self.assertIsNone(offline.percent)
                self.assertEqual(provider.poll([]), [])
                handle.write.assert_not_called()
                handle.send_feature_report.assert_not_called()
                handle.get_feature_report.assert_not_called()
                self.assertEqual(handle.close.call_count, 2)

    def test_minimal_bad_crc_and_disconnected_dongle_have_no_battery(self):
        from battdock.providers.controller_hid import parse_sony_battery

        for pid, rid, offset in ((0x05C4, 0x11, 32), (0x0CE6, 0x31, 54)):
            with self.subTest(pid=pid):
                padded_short = bytearray(78)
                padded_short[0] = 0x01
                self.assertIsNone(parse_sony_battery(pid, True, padded_short))
                corrupt = bytearray(78)
                corrupt[0], corrupt[offset] = rid, 0x15
                self.assertIsNone(parse_sony_battery(pid, True, corrupt))

        adapter = bytearray(64)
        adapter[0], adapter[31] = 0x01, 0x04
        self.assertIsNone(parse_sony_battery(0x0BA0, False, adapter))
        fault = bytearray(64)
        fault[0], fault[53] = 0x01, 0xA0
        self.assertIsNone(parse_sony_battery(0x0CE6, False, fault))

    def test_device_manager_uses_passive_sony_mapping(self):
        with patch("battdock.providers.controller_hid.hid.device") as device:
            manager = DeviceManager()
            entry = {"vendor_id": 0x054C, "product_id": 0x0DF2, "usage_page": 1, "usage": 5,
                     "path": b"hid#vid_sony"}
            report = [0] * 64
            report[0], report[53] = 1, 7
            device.return_value.read.return_value = report
            [reading] = manager.poll(hid_snapshot=[entry])
            self.assertEqual((reading.name, reading.percent), ("Sony DualSense Edge", 75))
            self.assertEqual(normalize_device_display_name("Wireless Controller", 0x054C, 0x05C4), "Sony DualShock 4 v1")
            manager.stop()


class TestReadOnlyControllerQueries(unittest.TestCase):
    def test_gamesir_nova2_level_charging_and_sleep(self):
        from battdock.providers.extra_brands import ExtraBrandsProvider

        for pid, prefix, mode in ((0x1098, [], "2.4G"), (0x100F, [0], "有线")):
            with (
                self.subTest(pid=pid),
                patch("battdock.providers.controller_hid.hid.device") as device,
                patch("battdock.providers.controller_hid.get_hid_report_lengths", return_value=(65, 65, 0)),
            ):
                provider = ExtraBrandsProvider()
                handle = device.return_value
                handle.write.return_value = 65
                handle.read.side_effect = [
                    [0xF4, 0] + [0] * 62,
                    prefix + [1] + [0] * 17 + [62] + [0] * 45,
                    prefix + [1] + [0] * 17 + [0xFF] + [0] * 45,
                    [],
                ]
                entry = {"vendor_id": 0x3537, "product_id": pid, "path": b"nova", "usage_page": 0xFF7A,
                         "interface_number": 2}
                self.assertEqual(provider.poll([dict(entry, usage_page=1)]), [])
                device.assert_not_called()
                [live] = provider.poll([entry])
                [charging] = provider.poll([entry])
                [sleeping] = provider.poll([entry])
                self.assertEqual((live.percent, live.charging, live.connection_mode), (62, False, mode))
                self.assertEqual((charging.percent, charging.charging, charging.online), (None, True, True))
                self.assertEqual((sleeping.device_id, sleeping.asleep, sleeping.percent), (live.device_id, True, None))
                self.assertEqual(provider.poll([]), [])
                self.assertEqual([c.args[0] for c in handle.write.call_args_list], [[0, 1, 1] + [0] * 62] * 3)

    def test_8bitdo_and_flydigi_use_only_documented_query(self):
        from battdock.providers.extra_brands import ExtraBrandsProvider

        tests = (
            (0x2DC8, 0x6013, 0xFFA0, 64, [0x81, 4, 0x21, 1, 0, 0, 6],
             [2, 4, 4, 0, 0x21, 1, 6] + [0] * 11 + [86] + [0] * 45, 86),
            (0x37D7, 0x2501, 0xFFA0, 32, [3, 0x5A, 0xA5, 1, 2, 3],
             [4, 0x5A, 0xA5, 1, 1, 0, 128, 2, 0, 0, 0, 0, 4] + [0] * 19, 80),
            (0x37D7, 0x2502, 0xFFA0, 33, [0, 0x5A, 0xA5, 1, 2] + [0] * 27 + [3],
             [0x5A, 0xA5, 1, 1, 0, 149, 1, 0, 0, 0, 0, 8] + [0] * 19 + [160], 80),
        )
        for vid, pid, page, size, command, reply, percent in tests:
            with (
                self.subTest(pid=pid),
                patch("battdock.providers.controller_hid.hid.device") as device,
                patch("battdock.providers.controller_hid.get_hid_report_lengths", return_value=(size, size, 0)),
            ):
                provider = ExtraBrandsProvider()
                handle = device.return_value
                handle.write.return_value = size
                charged = reply.copy()
                if vid == 0x2DC8:
                    charged[18] |= 0x80
                else:
                    charged[12 if pid == 0x2501 else 11] |= 0x10
                if pid == 0x2502:
                    charged[31] = 176
                handle.read.side_effect = [reply, charged, []]
                entry = {"vendor_id": vid, "product_id": pid, "path": b"pad", "usage_page": page, "usage": 1}
                self.assertEqual(provider.poll([dict(entry, usage=2)]), [])
                device.assert_not_called()
                [live] = provider.poll([entry])
                [charging] = provider.poll([entry])
                [sleeping] = provider.poll([entry])
                self.assertEqual((live.percent, live.charging), (percent, False))
                self.assertTrue(charging.charging and charging.online)
                self.assertEqual((sleeping.device_id, sleeping.asleep), (live.device_id, True))
                self.assertEqual(provider.poll([]), [])
                frame = command + [0] * (size - len(command))
                self.assertEqual([c.args[0] for c in handle.write.call_args_list], [frame] * 3)
                handle.send_feature_report.assert_not_called()


class TestPassiveRapooBattery(unittest.TestCase):
    def test_both_report_families_and_cleanup(self):
        from battdock.providers.vgn_provider import VgnCompxProvider

        cases = (
            (0x1205, [0xBB, 0xB0, 0, 0, 0, 1, 62], 5, 2, 62),
            (0x1417, [7, 0x20, 0, 0, 0, 0, 0, 1, 53, 0, 0, 0, 0, 0x17, 0x46, 0, 0, 0, 0x80],
             7, 3, 53),
        )
        for pid, frame, state_offset, charge_state, percent in cases:
            with (
                self.subTest(pid=pid),
                patch("battdock.providers.rapoo_hid.hid.device") as device,
                patch("battdock.providers.rapoo_hid.get_hid_report_lengths", return_value=(len(frame), 0, 0)),
            ):
                provider = VgnCompxProvider()
                handle = device.return_value
                charging_frame = frame.copy()
                charging_frame[state_offset] = charge_state
                handle.read.side_effect = [frame, [], charging_frame, [], OSError("设备休眠")]
                entry = {"vendor_id": 0x24AE, "product_id": pid, "path": b"rapoo", "usage_page": 0xFF00,
                         "usage": 2}
                self.assertEqual(provider.poll([dict(entry, usage=1)]), [])
                device.assert_not_called()
                [live] = provider.poll([entry])
                [charging] = provider.poll([entry])
                [asleep] = provider.poll([entry])
                self.assertEqual((live.percent, charging.percent, live.charging), (percent, percent, False))
                self.assertTrue(charging.charging and asleep.asleep and asleep.stale)
                self.assertEqual(asleep.device_id, live.device_id)
                self.assertEqual(provider.poll([]), [])
                handle.write.assert_not_called()
                self.assertEqual(handle.close.call_count, 1)

    def test_unplug_and_resume_close_live_handles(self):
        from battdock.providers.vgn_provider import VgnCompxProvider

        with (
            patch("battdock.providers.rapoo_hid.hid.device") as device,
            patch("battdock.providers.rapoo_hid.get_hid_report_lengths", return_value=(7, 0, 0)),
        ):
            provider = VgnCompxProvider()
            entry = {"vendor_id": 0x24AE, "product_id": 0x1205, "path": b"rapoo", "usage_page": 0xFF00,
                     "usage": 2}
            device.return_value.read.return_value = []
            [placeholder] = provider.poll([entry])
            self.assertTrue(placeholder.asleep)
            provider.on_power_resume()
            self.assertEqual(device.return_value.close.call_count, 1)
            provider.poll([entry])
            self.assertEqual(provider.poll([]), [])
            self.assertEqual(device.return_value.close.call_count, 2)


class TestAdditionalPeripherals(unittest.TestCase):
    def test_aula_f108_pro_exact_shared_receiver_survives_silence(self):
        from battdock.providers.wireless_keyboards import WirelessKeyboardsProvider

        with (
            patch("battdock.providers.wireless_keyboards.hid.device") as device,
            patch("battdock.providers.wireless_keyboards.get_hid_report_lengths", return_value=(33, 33, 0)),
            patch("battdock.providers.wireless_keyboards.hid_drain"),
        ):
            provider = WirelessKeyboardsProvider()
            handle = device.return_value
            reply = [0x20, 0x01, 0, 72] + [0] * 27 + [105]
            handle.read.side_effect = [[], reply, []]
            entry = {"vendor_id": 0x05AC, "product_id": 0x024F, "path": b"sonix", "usage_page": 0xFF60,
                     "usage": 0x61, "interface_number": 3, "product_string": "F108Pro Dongle"}
            self.assertEqual(provider.poll([dict(entry, interface_number=1)]), [])
            device.assert_not_called()
            [placeholder] = provider.poll([entry])
            [live] = provider.poll([entry], force=True)
            [sleeping] = provider.poll([entry], force=True)
            self.assertEqual((live.name, live.percent, live.brand), ("AULA F108 Pro", 72, "AULA"))
            self.assertEqual(placeholder.device_id, live.device_id)
            self.assertEqual(sleeping.device_id, live.device_id)
            self.assertTrue(placeholder.asleep and sleeping.asleep)
            self.assertEqual(provider.poll([]), [])
            query = [0, 0x20, 1] + [0] * 29 + [0x21]
            self.assertEqual([c.args[0] for c in handle.write.call_args_list], [query] * 3)

    def test_poly_bt700_only_uses_report_07_on_interface_3(self):
        from battdock.providers.wireless_headsets import WirelessHeadsetsProvider

        with (
            patch("battdock.providers.wireless_headsets.hid.device") as device,
            patch("battdock.providers.wireless_headsets.get_hid_report_lengths", return_value=(64, 504, 0)),
            patch("battdock.providers.wireless_headsets.hid_drain"),
        ):
            provider = WirelessHeadsetsProvider()
            handle = device.return_value
            handle.write.return_value = 504
            ack_dongle = [7, 1, 1, 0x10, 7, 0, 0, 0, 8, 1, 2] + [0] * 53
            ack_headset = ack_dongle.copy()
            ack_headset[5] = 2
            data = [7, 1, 1, 0x10, 12, 2, 0, 0, 3, 0x0A, 0x1A, 7, 11, 1] + [0] * 50
            handle.read.side_effect = [ack_dongle, ack_headset, data, [], []]
            entry = {"vendor_id": 0x047F, "product_id": 0x02E6, "path": b"poly", "usage_page": 0xFFA2,
                     "usage": 3, "interface_number": 3}
            self.assertEqual(provider.poll([dict(entry, interface_number=0)]), [])
            device.assert_not_called()
            [live] = provider.poll([entry])
            [sleeping] = provider.poll([entry])
            self.assertEqual((live.name, live.percent, live.charging), ("Poly Voyager Focus 2 (BT700)", 70, True))
            self.assertEqual((sleeping.device_id, sleeping.asleep), (live.device_id, True))
            self.assertEqual(provider.poll([]), [])
            writes = [c.args[0] for c in handle.write.call_args_list]
            self.assertEqual([(len(r), r[0], r[5], r[8]) for r in writes],
                             [(504, 7, 0, 1), (504, 7, 0x20, 1), (504, 7, 0x20, 2), (504, 7, 0, 1)])

    def test_edifier_halo_space_rejects_wrong_collection_and_checksum(self):
        from battdock.providers.wireless_headsets import WirelessHeadsetsProvider

        with (
            patch("battdock.providers.wireless_headsets.hid.device") as device,
            patch("battdock.providers.wireless_headsets.get_hid_report_lengths", return_value=(64, 64, 0)),
        ):
            provider = WirelessHeadsetsProvider()
            handle = device.return_value
            handle.write.return_value = 64
            reply = [0x2F, 0xBB, 0xEC, 0xD0, 0, 1, 0x86, 0xFE]
            handle.read.side_effect = [reply[:-1] + [0], reply, [], []]
            path = b"edifier"
            entry = {"vendor_id": 0x2D99, "product_id": 0xE049, "path": path, "usage_page": 0xFF14,
                     "usage": 1, "interface_number": 4}
            self.assertEqual(provider.poll([dict(entry, interface_number=1)]), [])
            device.assert_not_called()
            [live] = provider.poll([entry])
            self.assertEqual(live.hid_path, path)
            [sleeping] = provider.poll([entry])
            self.assertEqual((live.name, live.percent), ("Edifier Halo Space", 35))
            self.assertEqual((sleeping.device_id, sleeping.asleep, sleeping.percent), (live.device_id, True, None))
            self.assertEqual(provider.poll([]), [])
            query = [0x2E, 0xAA, 0xEC, 0xD0, 0, 0, 0x66] + [0] * 57
            self.assertEqual([c.args[0] for c in handle.write.call_args_list], [query] * 2)

    def test_mchose_v9_turbo_plus_uses_only_confirmed_cmedia_query(self):
        from battdock.providers.wireless_headsets import WirelessHeadsetsProvider

        with (
            patch("battdock.providers.wireless_headsets.hid.device") as device,
            patch("battdock.providers.wireless_headsets.get_hid_report_lengths", return_value=(64, 64, 0)),
            patch("battdock.providers.wireless_headsets.get_hid_output_report_id", return_value=0x55),
            patch("battdock.providers.wireless_headsets.hid_drain"),
        ):
            provider = WirelessHeadsetsProvider()
            handle = device.return_value
            handle.write.return_value = 64
            handle.read.side_effect = [
                [0x55, 0x65, 80, 2] + [0] * 60,
                [0x55, 0x65, 80, 3] + [0] * 60,
                [], [],
            ]
            entry = {"vendor_id": 0x3837, "product_id": 0x600A, "path": b"turbo", "usage_page": 0xFF90,
                     "usage": 1, "interface_number": 0, "product_string": "MCHOSE V9 Turbo+"}
            self.assertEqual(provider.poll([dict(entry, usage_page=0xFF82), dict(entry, product_id=0x6008)]), [])
            device.assert_not_called()
            [live] = provider.poll([entry])
            [charging] = provider.poll([entry])
            [sleeping] = provider.poll([entry])
            self.assertEqual((live.name, live.percent, live.charging), ("MCHOSE V9 Turbo+", 80, False))
            self.assertTrue(charging.charging)
            self.assertEqual((sleeping.device_id, sleeping.asleep, sleeping.percent), (live.device_id, True, None))
            self.assertEqual(provider.poll([]), [])
            query = [0x55, 0x65, 1] + [0] * 61
            self.assertEqual([c.args[0] for c in handle.write.call_args_list], [query] * 3)

    def test_hyperx_haste_usb_wired_pid_reuses_battery_heartbeat(self):
        from battdock.providers.hyperx_hid import HyperXHidProvider

        with (
            patch("battdock.providers.hyperx_hid.hid.device") as device,
            patch("battdock.providers.hyperx_hid.get_hid_report_lengths", return_value=(65, 65, 0)),
            patch("battdock.providers.hyperx_hid.hid_drain"),
        ):
            provider = HyperXHidProvider()
            handle = device.return_value
            handle.read.side_effect = [[0x51, 0, 0, 0, 57, 0], [0x51, 0, 0, 0, 58, 1], []]
            entry = {"vendor_id": 0x03F0, "product_id": 0x048E, "path": b"haste", "usage_page": 0xFF00,
                     "usage": 1, "interface_number": 2}
            self.assertEqual(provider.poll([dict(entry, interface_number=1)]), [])
            device.assert_not_called()
            [live] = provider.poll([entry])
            [charging] = provider.poll([entry])
            [sleeping] = provider.poll([entry])
            self.assertEqual((live.percent, live.connection_mode), (57, "有线"))
            self.assertTrue(charging.charging and sleeping.asleep)
            self.assertEqual(sleeping.device_id, live.device_id)
            self.assertEqual(provider.poll([]), [])
            query = [0, 0x51] + [0] * 63
            self.assertEqual([c.args[0] for c in handle.write.call_args_list], [query] * 3)

    def test_gamesir_super_nova_uses_fixed_get_device_info(self):
        from battdock.providers.extra_brands import ExtraBrandsProvider

        with (
            patch("battdock.providers.controller_hid.hid.device") as device,
            patch("battdock.providers.controller_hid.get_hid_report_lengths", return_value=(64, 32, 0)),
        ):
            provider = ExtraBrandsProvider()
            handle = device.return_value
            handle.write.return_value = 32
            reply = [6, 14, 0x0A, 1] + [0] * 9 + [76] + [0] * 50
            charge = reply.copy()
            charge[13] = 0xFF
            handle.read.side_effect = [reply, charge, []]
            entry = {"vendor_id": 0x3537, "product_id": 0x103E, "path": b"super-nova", "usage_page": 0xFFA0}
            [live] = provider.poll([entry])
            [charging] = provider.poll([entry])
            [sleeping] = provider.poll([entry])
            self.assertEqual(live.percent, 76)
            self.assertTrue(charging.charging and sleeping.asleep)
            self.assertEqual(sleeping.device_id, live.device_id)
            self.assertEqual(provider.poll([]), [])
            query = [7, 3, 0x0A, 1] + [0] * 28
            self.assertEqual([c.args[0] for c in handle.write.call_args_list], [query] * 3)
