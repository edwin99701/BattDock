
import sys as _sys
from pathlib import Path as _Path

_ROOT = _Path(__file__).resolve().parents[1]
for _entry in (_ROOT, _ROOT / "src", _ROOT / "tools"):
    if str(_entry) not in _sys.path:
        _sys.path.insert(0, str(_entry))
import unittest
from unittest.mock import patch

from battdock.providers.base import (
    BatteryProvider,
    DEVICE_STATE_BATTERY_READ_FAILED,
    DEVICE_STATE_BATTERY_SUPPORTED,
    DEVICE_STATE_BATTERY_UNSUPPORTED,
    DEVICE_STATE_DISCONNECTED,
    DeviceBattery,
    STATUS_PROTOCOL,
    STATUS_UNSUPPORTED,
)
from battdock.providers.bluetooth_provider import BluetoothBatteryProvider, aggregate_bluetooth_pnp_nodes
from battdock.providers.hid_topology import hid_physical_groups, is_virtual_hid_device
from battdock.providers.logitech_hidpp import LogitechHidppProvider, SW_ID, _HidppLink, _SlotCache
from battdock.providers.manager import DeviceManager
from battdock.providers.standard_hid import StandardHidBatteryProvider
from battdock.providers.xinput_provider import XInputGamepadProvider


def collection(path, container, usage, *, name="Test keyboard", bus_type=1, usage_page=None, parent_id=None, vid=0x1234, pid=0x5678):
    row = {
        "path": path,
        "container_id": container,
        "vendor_id": vid,
        "product_id": pid,
        "usage_page": usage_page if usage_page is not None else (1 if usage else 0xFF00),
        "usage": usage or 1,
        "product_string": name,
        "bus_type": bus_type,
    }
    if parent_id is not None:
        row["parent_id"] = parent_id
    return row


class TestDeviceDiscovery(unittest.TestCase):
    @patch("battdock.providers.standard_hid.get_hid_report_lengths", return_value=(0, 0, 0))
    def test_virtual_hid_and_battery_less_receivers_filtered_from_main_list(self, _caps):
        """主列表彻底过滤 HID VHF Driver 与天生无电量通道的普通接收器，仅在手动识别模式可见真实外设。"""
        std = StandardHidBatteryProvider()
        manager = DeviceManager(providers=[std])
        vhf = collection(b"\\\\?\\hid#vhf&col01#1&0000#{4d1e55b2-f16f-11cf-88cb-001111000030}", "vhf-c", 2, name="HID VHF Driver")
        vigem = collection(b"\\\\?\\hid#vigembus#1&0000#{4d1e55b2-f16f-11cf-88cb-001111000030}", "vg-c", 5, name="Virtual Gamepad")
        plain_receiver = collection(b"mouse", "mouse", 2, name="Wireless Receiver")
        plain_kb = collection(b"key-1", "key-1", 6, name="Generic USB Keyboard")
        self.assertTrue(is_virtual_hid_device(vhf))
        self.assertTrue(is_virtual_hid_device(vigem))
        self.assertFalse(is_virtual_hid_device(plain_receiver))

        # 默认主列表：虚拟驱动与无电量普通外设均不自动塞入主界面
        self.assertEqual(manager.poll([vhf, vigem, plain_receiver, plain_kb]), [])

        # 手动识别模式 (include_unsupported=True)：仍严格过滤虚拟驱动，仅列出真实物理外设
        candidates = std.poll([vhf, vigem, plain_receiver, plain_kb], force=True, include_unsupported=True)
        self.assertCountEqual([d.name for d in candidates], ["Wireless Receiver", "Generic USB Keyboard"])
        self.assertTrue(all(d.device_state == DEVICE_STATE_BATTERY_UNSUPPORTED for d in candidates))

    @patch("battdock.providers.standard_hid.get_hid_report_lengths", return_value=(0, 0, 0))
    def test_generic_input_topology_deduplicates_collections_not_physical_devices(self, _caps):
        std = StandardHidBatteryProvider()
        mouse = collection(b"mouse", "mouse", 2, name="Test mouse")
        keyboard = collection(b"key-1", "key-1", 6)
        vendor = collection(b"key-1-feature", "key-1", 0)
        wireless_keyboard = collection(b"key-2", "key-2", 6, name="Test 2.4G keyboard")
        gamepad = collection(b"gamepad", "pad", 5, name="Test pad")
        orphan = collection(b"vendor", "orphan", 0)
        devices = std.poll([mouse, keyboard, vendor, wireless_keyboard, gamepad, orphan], force=True, include_unsupported=True)
        self.assertCountEqual([d.kind for d in devices], ["mouse", "keyboard", "keyboard", "gamepad"])
        self.assertEqual(len({d.device_id for d in devices}), 4)
        self.assertTrue(all(d.connected and d.percent is None and d.last_success_ts is None
                            and d.support_status == STATUS_UNSUPPORTED
                            and d.device_state == DEVICE_STATE_BATTERY_UNSUPPORTED for d in devices))
        old_ids = {d.name: d.device_id for d in devices}
        new_keyboard = dict(keyboard, path=b"key-1-new")
        after = std.poll([gamepad, new_keyboard, wireless_keyboard], force=True, include_unsupported=True)
        self.assertTrue(all(d.device_id == old_ids[d.name] for d in after))
        self.assertEqual(len(after), 3)

    def test_win10_parent_and_path_fallback_topology_grouping(self):
        # ContainerID 缺失/为系统 GUID 时，依赖 parent_id 或剥离 ColXX 的路径归并同一物理设备且不误合并双设备
        sys_guid = "00000000-0000-0000-ffff-ffffffffffff"
        p1 = r"USB\VID_046D&PID_C539\PORT_0001"
        p2 = r"USB\VID_046D&PID_C539\PORT_0002"
        rows = [
            collection(b"\\\\?\\hid#vid_046d&pid_c539&mi_00&col01#8&1111&0&0000#{4d1e55b2-f16f-11cf-88cb-001111000030}", sys_guid, 2, parent_id=p1, vid=0x046D, pid=0xC539),
            collection(b"\\\\?\\hid#vid_046d&pid_c539&mi_02&col02#8&1111&0&0001#{4d1e55b2-f16f-11cf-88cb-001111000030}", sys_guid, 0, parent_id=p1, vid=0x046D, pid=0xC539),
            collection(b"\\\\?\\hid#vid_046d&pid_c539&mi_00&col01#8&2222&0&0000#{4d1e55b2-f16f-11cf-88cb-001111000030}", sys_guid, 2, parent_id=p2, vid=0x046D, pid=0xC539),
        ]
        groups = hid_physical_groups(rows)
        self.assertEqual(len(groups), 2)
        self.assertCountEqual([len(v) for v in groups.values()], [2, 1])

        # 无 ContainerID 且无 ParentID 时，同接口 Col01/Col02 合并、不同端口实例不误合并
        rows_no_pnp = [
            collection(b"\\\\?\\hid#vid_1234&pid_5678&mi_01&col01#7&aaaa&0&0000#{4d1e55b2-f16f-11cf-88cb-001111000030}", "", 6),
            collection(b"\\\\?\\hid#vid_1234&pid_5678&mi_01&col02#7&aaaa&0&0001#{4d1e55b2-f16f-11cf-88cb-001111000030}", "", 2),
            collection(b"\\\\?\\hid#vid_1234&pid_5678&mi_01&col01#7&bbbb&0&0000#{4d1e55b2-f16f-11cf-88cb-001111000030}", "", 6),
        ]
        groups2 = hid_physical_groups(rows_no_pnp)
        self.assertEqual(len(groups2), 2)
        self.assertCountEqual([len(v) for v in groups2.values()], [2, 1])

    def test_enumeration_failure_keeps_presence_and_periodic_scan_recovers(self):
        class Provider(BatteryProvider):
            name = "sample"
            brand = "Sample"
            reading = True

            def poll(self, snapshot):
                if self.reading and snapshot:
                    return [DeviceBattery("known", "Sample mouse", "Sample", vid=0x1234,
                                          pid=0x5678, online=True, percent=83, timestamp=100)]
                return []

        row = collection(b"mouse", "mouse", 2, name="Sample mouse")
        provider = Provider()
        manager = DeviceManager(providers=[provider])
        with patch("battdock.providers.manager.hid.enumerate", side_effect=[[row], OSError(), [], [row]]) as scan:
            first, = manager.poll()
            self.assertEqual(first.percent, 83)
            self.assertEqual(first.device_state, DEVICE_STATE_BATTERY_SUPPORTED)
            provider.reading = False
            manager.mark_hid_dirty()
            retained, = manager.poll()
            self.assertEqual(retained.device_id, "known")
            self.assertTrue(retained.connected)
            self.assertTrue(retained.stale)
            self.assertEqual(retained.device_state, DEVICE_STATE_BATTERY_READ_FAILED)
            self.assertEqual(retained.percent, 83)
            self.assertTrue(retained.from_cache)
            self.assertEqual(retained.last_success_ts, 100)
            self.assertFalse(manager.get_poll_diagnostics()["recent_polls"][-1]["ok"])
            self.assertEqual(manager.poll(), [])
            provider.reading = True
            manager.RESCAN_INTERVAL_EMPTY_SEC = 0
            self.assertEqual(manager.poll()[0].device_id, "known")
            self.assertEqual(scan.call_count, 4)

    def test_bluetooth_identity_survives_missing_battery_until_disconnect(self):
        mouse = {"instance_id": r"BTHENUM\DEV_AABBCCDDEEFF", "name": "Test mouse",
                 "is_connected": True}
        keyboard = {"instance_id": r"BTHLE\DEV_001122334455", "name": "Test keyboard",
                    "is_connected": True}
        gamepad = {"instance_id": r"BTHENUM\DEV_123456789012", "name": "Test gamepad",
                   "is_connected": True}
        # Windows 10 经典蓝牙键鼠/手柄缺少 DEVPKEY_Aep_IsConnected，但 DN_STARTED=True
        win10_classic_kb = {
            "instance_id": r"BTHENUM\DEV_FFEEDDCCBBAA",
            "name": "Keychron K8 Keyboard",
            "is_connected": None,
            "devnode_started": True,
        }
        # 默认主列表收口：天生无电量属性的蓝牙设备不自动进入主列表
        self.assertEqual(aggregate_bluetooth_pnp_nodes([mouse, keyboard, gamepad, win10_classic_kb]), [])
        # 手动识别候选模式：支持列出全部已连接蓝牙外设，断开后自动移除
        devices = aggregate_bluetooth_pnp_nodes(
            [mouse, keyboard, gamepad, win10_classic_kb],
            include_unsupported=True,
        )
        self.assertCountEqual([d.kind for d in devices], ["mouse", "keyboard", "gamepad", "keyboard"])
        self.assertTrue(all(d.connected and d.percent is None for d in devices))
        self.assertEqual(aggregate_bluetooth_pnp_nodes([dict(keyboard, is_connected=False)], include_unsupported=True), [])
        self.assertEqual(aggregate_bluetooth_pnp_nodes([dict(win10_classic_kb, devnode_started=False)], include_unsupported=True), [])

        # 曾读出电量的蓝牙设备在临时读取失败时必须保留在主列表并显示读取失败，直到真正断开
        bt = BluetoothBatteryProvider()
        bt._ble_init_attempted = True
        headset_ok = DeviceBattery("bt:aabbccddeeff", "Sony WH-1000XM5", "Sony", kind="headset",
                                   connection_mode="蓝牙", online=True, percent=88, last_success_ts=200.0)
        headset_miss = DeviceBattery("bt:aabbccddeeff", "Sony WH-1000XM5", "Sony", kind="headset",
                                     connection_mode="蓝牙", online=True, percent=None,
                                     support_status=STATUS_UNSUPPORTED, last_success_ts=None)
        with patch("battdock.providers.bluetooth_provider.query_windows_bluetooth_pnp_batteries",
                   side_effect=[[headset_ok], [headset_miss], []]):
            first, = bt.poll([])
            self.assertEqual(first.percent, 88)
            retained, = bt.poll([])
            self.assertTrue(retained.connected and retained.stale)
            self.assertIsNone(retained.percent)
            self.assertEqual(retained.last_success_ts, 200.0)
            self.assertEqual(bt.poll([]), [])

    @patch("battdock.providers.standard_hid.get_hid_report_lengths", return_value=(0, 0, 8))
    @patch("battdock.providers.standard_hid.read_standard_hid_battery_strength", side_effect=[61, None, 66])
    def test_standard_hid_read_failure_keeps_id_and_recovers(self, read, _caps):
        manager = DeviceManager(providers=[StandardHidBatteryProvider()])
        keyboard = collection(b"kbd", "keyboard", 6)
        first, = manager.poll([keyboard])
        self.assertEqual(first.percent, 61)
        failed, = manager.poll([keyboard], reason="manual_refresh", force_query=True)
        self.assertEqual(failed.device_id, first.device_id)
        self.assertTrue(failed.connected and failed.stale)
        # 物理在线且此前已读到过 61%：偶发读取失败期间统一保留 61% 供全端展示，同时标记 stale/from_cache
        self.assertEqual(failed.percent, 61)
        self.assertTrue(failed.from_cache)
        self.assertEqual(failed.last_success_ts, first.last_success_ts)
        back, = manager.poll([dict(keyboard, path=b"kbd-new")])
        self.assertEqual((back.device_id, back.percent), (first.device_id, 66))
        self.assertEqual(read.call_count, 3)

    @patch("battdock.providers.standard_hid.get_hid_report_lengths", return_value=(0, 0, 0))
    def test_keyboard_with_macro_mouse_collection_and_gamepad_classification(self, _caps):
        std = StandardHidBatteryProvider()
        # 带虚拟鼠标宏集合的键盘，且输入集合 product_string 为空、副集合带型号名
        kb_mouse_col = collection(b"kb-m", "kb-c", 2, name="")
        kb_main_col = collection(b"kb-k", "kb-c", 6, name="Keychron Q1 Keyboard")
        # HID Game Controls 页手柄
        pad_col = collection(b"pad-1", "pad-c", 1, usage_page=0x0005, name="8BitDo Ultimate Controller", vid=0x2DC8, pid=0x3106)
        # Windows 10 蓝牙 HID 键盘（当蓝牙 PnP 未覆盖时在手动识别模式由 standard_hid 兜底识别）
        bt_hid_kb = collection(b"bt-kb", "bt-kb-c", 6, name="HHKB Hybrid Keyboard", bus_type=2, vid=0x04FE, pid=0x0021)
        devices = std.poll(
            [kb_mouse_col, kb_main_col, pad_col, bt_hid_kb],
            force=True,
            bluetooth_devices=[],
            include_unsupported=True,
        )
        by_name = {d.name: d for d in devices}
        self.assertEqual(len(devices), 3)
        self.assertEqual(by_name["Keychron Q1 Keyboard"].kind, "keyboard")
        self.assertEqual(by_name["8BitDo Ultimate Controller"].kind, "gamepad")
        self.assertEqual(by_name["HHKB Hybrid Keyboard"].kind, "keyboard")
        self.assertEqual(by_name["HHKB Hybrid Keyboard"].connection_mode, "蓝牙")

    @patch("battdock.providers.standard_hid.get_hid_report_lengths", return_value=(0, 0, 0))
    def test_xinput_gamepad_recognition_and_bluetooth_dedup(self, _caps):
        wired_pad = {"user_index": 0, "battery_type": 0x01, "battery_level": 0}
        wireless_pad = {"user_index": 1, "battery_type": 0x02, "battery_level": 0x02}
        xinput_hid = collection(
            b"\\\\?\\hid#vid_045e&pid_02ea&ig_00#7&1234&0&0000#{4d1e55b2-f16f-11cf-88cb-001111000030}",
            "xbox-c1", 5, name="Xbox Wireless Controller", vid=0x045E, pid=0x02EA,
        )
        with patch("battdock.providers.xinput_provider.query_xinput_gamepads", return_value=[wired_pad, wireless_pad]):
            # 默认主列表仅自动展示带电量的无线 XInput 手柄，有线无电池手柄不塞入主列表
            manager = DeviceManager(providers=[StandardHidBatteryProvider()])
            devices = manager.poll([xinput_hid])
            self.assertEqual(len(devices), 1)
            self.assertEqual(devices[0].device_id, "xinput:1")
            self.assertEqual(devices[0].kind, "gamepad")
            self.assertEqual(devices[0].connection_mode, "2.4G")
            self.assertEqual(devices[0].percent, 65)
            self.assertEqual(devices[0].support_status, STATUS_PROTOCOL)

            # 手动识别模式可包含有线 XInput 手柄
            all_pads = XInputGamepadProvider().poll([xinput_hid], include_wired=True)
            self.assertEqual(len(all_pads), 2)
            self.assertEqual(all_pads[0].connection_mode, "有线")
            self.assertEqual(all_pads[0].support_status, STATUS_UNSUPPORTED)

        # 若蓝牙已识别同款 Xbox 手柄，XInput 无线手柄不再重复显示
        bt_xbox = DeviceBattery("bt:aabbccddeeff", "Xbox Wireless Controller", "Xbox",
                                kind="other", connection_mode="蓝牙", online=True,
                                percent=82, provider_name="bluetooth")
        with patch("battdock.providers.xinput_provider.query_xinput_gamepads", return_value=[wireless_pad]):
            self.assertEqual(XInputGamepadProvider().poll([], existing_devices=[bt_xbox]), [])

    def test_logitech_ping_ignores_noise_and_other_sw_id_errors(self):
        link = _HidppLink.__new__(_HidppLink)
        link.short_dev = None
        link.long_dev = unittest.mock.MagicMock()
        # 模拟先收到无关鼠标事件包、再收到 G HUB (sw_id=0x0D) 的 0x8F/0x08 错误包，最后才收到本软件 SW_ID 的 ping 回包
        link.long_dev.read.side_effect = [
            [0x11, 1, 0x05, 0x00, 0x01, 0x02, 0x03],              # 异步事件包
            [0x10, 1, 0x8F, 0x00, 0x10 | 0x0D, 0x08, 0x00],        # 其他软件触发的 0x08 噪声错误
            [0x11, 1, 0x00, 0x10 | SW_ID, 0x04, 0x05, 0xAA],       # 真正的 ping 响应
        ]
        self.assertEqual(link.ping(1), "hidpp20")

    @patch("battdock.providers.logitech_hidpp.get_hid_report_lengths", return_value=(20, 20, 0))
    @patch("battdock.providers.logitech_hidpp._HidppLink")
    def test_logitech_timeout_open_error_and_empty_slot_are_distinct(self, open_link, _caps):
        provider = LogitechHidppProvider()
        manager = DeviceManager(providers=[provider])
        receiver = dict(collection(b"receiver", "receiver", 0), vendor_id=0x046D, product_id=0xC547)
        link = open_link.return_value
        slot = _SlotCache("Logitech G Pro Wireless", "mouse", True, feature_index=1, feature_id=0x1000)

        # 1. 正常识别 -> 2. 超时 unavailable 不消失 -> 3. 休眠 offline 不消失 -> 4. 单次瞬态 empty 复核恢复不消失
        # -> 5. 通道 OSError 保留设备且标记 io_error -> 6. 连续两次明确 empty 才断开移除
        with patch.object(provider, "_describe_slot", return_value=slot):
            link.ping.side_effect = lambda idx: "hidpp20" if idx == 1 else "empty"
            link.call_20.return_value = [75, 0, 0]
            devices = manager.poll([receiver])
            self.assertEqual(len(devices), 1)
            self.assertEqual(devices[0].percent, 75)

            link.ping.side_effect = lambda idx: "unavailable" if idx == 1 else "empty"
            devices = manager.poll([receiver])
            self.assertEqual(len(devices), 1)
            self.assertTrue(devices[0].stale)
            self.assertEqual(devices[0].percent, 75)
            self.assertTrue(devices[0].from_cache)

            link.ping.side_effect = lambda idx: "offline" if idx == 1 else "empty"
            devices = manager.poll([receiver])
            self.assertEqual(len(devices), 1)
            self.assertTrue(devices[0].asleep)

            # 单次瞬态 empty 复核一次即可恢复，不误删正在使用的鼠标
            slot1_calls = iter(["empty", "hidpp20"])
            link.ping.side_effect = lambda idx: next(slot1_calls) if idx == 1 else "empty"
            devices = manager.poll([receiver])
            self.assertEqual(len(devices), 1)
            self.assertEqual(devices[0].percent, 75)

            # 通道 OSError（例如路径瞬态失效）保留设备且上报 io_error 触发自动重扫
            open_link.side_effect = OSError("path stale")
            devices = manager.poll([receiver])
            self.assertEqual(len(devices), 1)
            self.assertTrue(devices[0].connected and devices[0].stale)
            self.assertTrue(provider.get_last_query_stats().get("io_error"))

            # 恢复通道后，连续两次明确 empty 才移除
            open_link.side_effect = None
            open_link.return_value = link
            link.ping.side_effect = lambda idx: "empty"
            devices = manager.poll([receiver])
            self.assertEqual(devices, [])

    @patch("battdock.providers.standard_hid.get_hid_report_lengths", return_value=(0, 0, 8))
    @patch("battdock.providers.standard_hid.read_standard_hid_battery_strength", return_value=72)
    def test_claimed_source_does_not_filter_other_same_model_input(self, _read, _caps):
        class Provider(BatteryProvider):
            name = "sample"
            brand = "Sample"

            def poll(self, snapshot):
                return [DeviceBattery("known", "Known device", "Sample", vid=0x1234,
                                      pid=0x4321, online=True, percent=55, hid_path=b"receiver")] if snapshot else []

        manager = DeviceManager(providers=[Provider(), StandardHidBatteryProvider()])
        rows = [collection(b"receiver", "one", 6), collection(b"same-model", "two", 6)]
        devices = manager.poll(rows)
        self.assertEqual(len(devices), 2)
        self.assertCountEqual([d.name for d in devices], ["Known device", "Test keyboard"])
        self.assertNotIn("hid_path", devices[0].to_dict())
        self.assertEqual(devices[0].to_dict()["device_state"], DEVICE_STATE_BATTERY_SUPPORTED)
        disconnected = DeviceBattery("gone", "Gone", "Sample", connected=False)
        self.assertEqual(disconnected.device_state, DEVICE_STATE_DISCONNECTED)


if __name__ == "__main__":
    unittest.main()
