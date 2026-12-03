"""无线耳机零写入、Continuity 播报和 Windows 聚合回归。"""

import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))

import unittest
from unittest.mock import Mock, patch

from battdock.providers import bluetooth_provider as bt
from battdock.providers import passive_hid
from battdock.providers.base import KIND_EARBUDS, KIND_HEADSET, KIND_KEYBOARD
from battdock.providers.extra_brands import ExtraBrandsProvider


def apple_packet(model, sender, other, case, *, from_left=False, charge=0):
    return bytes([7, 25, 1, model & 255, model >> 8, 0x20 if from_left else 0,
                  (other << 4) | sender, (charge << 4) | case] + [0] * 19)


def node(selector, name, battery=None, connected=None):
    return {"instance_id": selector, "name": name, "battery": battery, "is_connected": connected}


MAC = "AABBCCDDEEFF"
ROOT = rf"BTHENUM\DEV_{MAC}"
LE_ROOT = rf"BTHLE\DEV_{MAC}"
HFP = rf"BTHENUM\{{0000111E-0000-1000-8000-00805F9B34FB}}\X&{MAC}_C00000000"
AVRCP = rf"BTHENUM\{{0000110E-0000-1000-8000-00805F9B34FB}}\X&{MAC}_C00000000"
GATT = rf"BTHLEDEVICE\{{0000180F-0000-1000-8000-00805F9B34FB}}_DEV_VID&0001_{MAC}\9&001E"


class HeadsetBluetoothTests(unittest.TestCase):
    def test_powerbeats_fit_independent_parts(self):
        raw = apple_packet(0x202F, 7, 8, 6, from_left=True, charge=5)
        dev = bt.parse_airpods_continuity(bytes([0x10, 1, 0]) + raw)
        self.assertIsNotNone(dev)
        self.assertEqual((dev.name, dev.kind, dev.percent), ("Powerbeats Fit", KIND_EARBUDS, 60))
        sub = dev.sub_batteries
        self.assertEqual((sub.left_percent, sub.right_percent, sub.case_percent), (70, 80, 60))
        self.assertEqual((sub.left_charging, sub.right_charging, sub.case_charging), (True, False, True))

    def test_airpods_fifth_generation_ids(self):
        for model in (0x2030, 0x2036):
            with self.subTest(model=model):
                self.assertEqual(bt.parse_airpods_continuity(apple_packet(model, 7, 8, 6)).name, "AirPods 5")

    def test_invalid_frames_and_absent_parts(self):
        packet = apple_packet(0x2024, 11, 8, 15, charge=5)
        dev = bt.parse_airpods_continuity(packet)
        self.assertEqual((dev.sub_batteries.left_percent, dev.sub_batteries.right_percent), (80, None))
        self.assertFalse(dev.charging)
        self.assertIsNone(bt.parse_airpods_continuity(packet[:-1]))
        self.assertIsNone(bt.parse_airpods_continuity(bytes([7, 24]) + packet[2:]))
        self.assertIsNone(bt.parse_airpods_continuity(apple_packet(0x9090, 8, 8, 8)))

    def test_airpods_max_usb_c_has_one_battery(self):
        dev = bt.parse_airpods_continuity(apple_packet(0x201F, 7, 15, 15, charge=1))
        self.assertEqual((dev.kind, dev.percent, dev.charging), (KIND_HEADSET, 75, True))
        self.assertIsNone(dev.sub_batteries)

    def test_windows_prefers_battery_service_and_classic_root(self):
        data = [node(LE_ROOT, "LE-Sony WF-1000XM5", 73, False),
                node(AVRCP, "Bluetooth AVRCP Transport Driver", 59, True),
                node(ROOT, "耳机 (Sony WF-1000XM5 Stereo)", 60, True),
                node(HFP, "WF-1000XM5 Hands-Free AG Audio", 70, True),
                node(GATT, "Battery Service", 76)]
        for order in (data, data[::-1]):
            dev, = bt.aggregate_bluetooth_pnp_nodes(order)
            self.assertEqual((dev.name, dev.kind, dev.percent), ("Sony WF-1000XM5", KIND_EARBUDS, 76))
        data[2]["is_connected"] = False
        data[0]["is_connected"] = True
        self.assertEqual(bt.aggregate_bluetooth_pnp_nodes(data), [])

    def test_windows_headset_kind_and_explicit_connection_without_battery(self):
        for name, expected in (("AirPods Max USB-C", KIND_HEADSET), ("HUAWEI FreeClip", KIND_EARBUDS),
                               ("Marshall Motif II A.N.C.", KIND_EARBUDS),
                               ("MOMENTUM True Wireless 4", KIND_EARBUDS),
                               ("Bose QuietComfort Ultra Headphones", KIND_HEADSET)):
            with self.subTest(name=name):
                # 从未读到过电量的蓝牙音频设备不自动放进默认主列表，但保留在手动识别候选（include_unsupported=True）中
                self.assertEqual(bt.aggregate_bluetooth_pnp_nodes([node(ROOT, name, connected=True)]), [])
                result, = bt.aggregate_bluetooth_pnp_nodes([node(ROOT, name, connected=True)], include_unsupported=True)
                self.assertEqual(result.kind, expected)
                self.assertTrue(result.connected and result.online)
                self.assertIsNone(result.percent)
        keyboard, = bt.aggregate_bluetooth_pnp_nodes([node(ROOT, "AULA F75 Max Keyboard", 45, True)])
        self.assertEqual(keyboard.kind, KIND_KEYBOARD)
        self.assertEqual(bt.aggregate_bluetooth_pnp_nodes([node(ROOT, "Marshall Speaker", connected=True)]), [])

    def test_pnp_providers_keep_connected_on_battery_loss_and_remove_on_disconnect(self):
        provider = bt.BluetoothBatteryProvider()
        provider._ble_init_attempted = True
        reading, = bt.aggregate_bluetooth_pnp_nodes([node(ROOT, "Bose Headphones", 67, True)])
        missing, = bt.aggregate_bluetooth_pnp_nodes([node(ROOT, "Bose Headphones", connected=True)], include_unsupported=True)
        with patch.object(bt, "query_windows_bluetooth_pnp_batteries",
                          side_effect=[[missing], [reading], [missing], []]):
            # 首次从未读到过电量时不自动进入主列表
            self.assertEqual(provider.poll([]), [])
            # 读到有效电量后进入主列表，后续暂缺电量时保留显示直到真正断开
            self.assertEqual(provider.poll([])[0].percent, 67)
            failed, = provider.poll([])
            self.assertTrue(failed.stale and failed.online and failed.connected)
            self.assertIsNone(failed.percent)
            self.assertEqual(provider.poll([]), [])

    def test_ble_same_mac_merges_but_names_do_not_and_cache_expires(self):
        provider = bt.BluetoothBatteryProvider()
        provider._ble_init_attempted = True
        nearby = 0x112233445566
        raw = apple_packet(0x201B, 7, 8, 6)
        with patch.object(bt.time, "time", return_value=100) as clock:
            provider.ingest_airpods_advertisement(int(MAC, 16), raw)
            provider.ingest_airpods_advertisement(nearby, raw)
            pnp, = bt.aggregate_bluetooth_pnp_nodes([node(ROOT, "AirPods 4", 50, True)])
            with patch.object(bt, "query_windows_bluetooth_pnp_batteries", return_value=[pnp]):
                by_id = {device.device_id: device for device in provider.poll([])}
                self.assertEqual(set(by_id), {f"bt:{MAC.lower()}", f"airpods:{nearby:012x}"})
                self.assertIsNotNone(by_id[f"bt:{MAC.lower()}"].sub_batteries)
                clock.return_value = 141
                devices = provider.poll([])
                self.assertEqual([(dev.device_id, dev.percent) for dev in devices], [(f"bt:{MAC.lower()}", 50)])
        provider.stop()


def race_report(*events):
    data = []
    for key, value in events:
        data.extend([0x50, 0x49, 8, 0, 0, 0, 0, 0, 4, 0, key, 2, 1, value])
    return [2, len(data), *data] + [0] * (62 - len(data))


class BarracudaHeadsetTests(unittest.TestCase):
    def setUp(self):
        self.provider = ExtraBrandsProvider()
        self.addCleanup(self.provider.stop)
        self.device = Mock()
        self.device.read.return_value = []
        self.device.get_report_descriptor.return_value = bytes([0x85, 2, 0x75, 8, 0x95, 63, 0x81, 2])
        self.enterContext(patch.object(passive_hid.hid, "device", return_value=self.device))
        self.enterContext(patch.object(passive_hid, "get_hid_report_lengths", return_value=(64, 64, 0)))
        self.dongle = {"path": rb"\\?\hid#vid_1532&pid_0550&mi_03#mock", "vendor_id": 0x1532,
                       "product_id": 0x0550, "usage_page": 0xFF00, "usage": 1}

    def test_only_vendor_input_and_status_events(self):
        self.device.read.side_effect = [race_report((0x20, 1), (0x21, 71), (0x2A, 1)), [], [],
                                        race_report((0x2A, 0)), [], race_report((0x20, 0)), []]
        self.assertEqual(self.provider.poll([dict(self.dongle, usage=2)]), [])
        self.assertEqual(self.provider.poll([dict(self.dongle, product_id=0x0552)]), [])
        self.device.open_path.assert_not_called()
        current, = self.provider.poll([self.dongle])
        self.assertEqual((current.name, current.percent, current.charging), ("Razer Barracuda X (2022)", 71, True))
        quiet, = self.provider.poll([self.dongle])
        self.assertTrue(quiet.connected and quiet.stale)
        unplugged_cable, = self.provider.poll([self.dongle])
        self.assertEqual((unplugged_cable.percent, unplugged_cable.charging), (71, False))
        headset_off, = self.provider.poll([self.dongle])
        self.assertEqual((headset_off.percent, headset_off.asleep), (None, True))
        self.assertEqual(self.provider.poll([]), [])
        self.device.close.assert_called_once()
        self.device.write.assert_not_called()
        self.device.send_feature_report.assert_not_called()
        self.device.get_feature_report.assert_not_called()

    def test_charging_notification_preserves_last_battery_timestamp(self):
        self.device.read.side_effect = [race_report((0x21, 44)), [], race_report((0x2A, 1)), []]
        current, = self.provider.poll([self.dongle])
        charging, = self.provider.poll([self.dongle])
        self.assertEqual((charging.percent, charging.charging), (44, True))
        self.assertEqual(charging.last_success_ts, current.last_success_ts)

    def test_blackshark_playstation_listens_without_switching_mode(self):
        unit = dict(self.dongle, product_id=0x1014, interface_number=3,
                    path=self.dongle["path"].replace(b"0550", b"1014"))
        self.assertEqual(self.provider.poll([dict(unit, interface_number=2)]), [])
        self.device.read.side_effect = [race_report((0x21, 69), (0x2A, 1)), [], []]
        ready, = self.provider.poll([unit])
        self.assertEqual((ready.name, ready.percent, ready.charging, ready.hid_path),
                         ("Razer BlackShark V2 Pro (PlayStation)", 69, True, unit["path"]))
        stale, = self.provider.poll([unit])
        self.assertTrue(stale.asleep and stale.stale)
        self.assertEqual(self.provider.poll([]), [])
        self.device.write.assert_not_called()
        self.device.send_feature_report.assert_not_called()

    def test_descriptor_must_prove_report_id(self):
        self.device.get_report_descriptor.return_value = bytes([0x85, 1, 0x75, 8, 0x95, 63, 0x81, 2])
        pending, = self.provider.poll([self.dongle])
        self.assertIsNone(pending.percent)
        self.device.read.assert_not_called()
        self.device.close.assert_called_once()

    def test_ambiguous_vendor_collections_are_not_opened(self):
        dongle = dict(self.dongle, container_id="fc75f510-a763-4185-9ba9-8ae7e02454b1")
        sibling = dict(dongle, path=dongle["path"].replace(b"#mock", b"&col02#mock"))
        self.assertEqual(self.provider.poll([dongle, sibling]), [])
        self.device.open_path.assert_not_called()

    def test_malformed_frame_and_read_failure_preserve_identity(self):
        bad = race_report((0x21, 99))
        bad[1] = 63
        self.device.read.side_effect = [bad, [], race_report((0x21, 57)), [], OSError("sleep")]
        pending, = self.provider.poll([self.dongle])
        self.assertIsNone(pending.percent)
        current, = self.provider.poll([self.dongle])
        self.assertEqual(current.percent, 57)
        failed, = self.provider.poll([self.dongle])
        self.assertEqual(failed.device_id, current.device_id)
        self.assertTrue(failed.stale)
        self.device.close.assert_called_once()
