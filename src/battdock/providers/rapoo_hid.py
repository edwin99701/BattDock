"""雷柏 VT 系列被动电量读取。"""

from __future__ import annotations

from hashlib import sha256
from threading import Lock

import hid

from .base import (
    DeviceBattery, KIND_MOUSE, get_hid_report_lengths, hid_descriptor_report_lengths, make_cached_device,
)
from .device_naming import normalize_device_display_name

RAPOO_VID = 0x24AE
# OpenMouse-Project/mouse-protocol docs/rapoo-vt9-pro-testing.md（第一代 VT9 Pro）。
# qu1ncky/BatteryTray src/providers/devices/passive_mice.rs（带实机报文的 Nordic 型号）。
LEGACY_PIDS = {0x1205, 0x4405}
# wushuai0802/myfinder-device-battery engine/upstream-protocols.md #120 仅验证 VT3S 接收器。
VT3S_PID = 0x1411
NORDIC_CABLE_PIDS = {VT3S_PID: 0x4611, 0x1414: 0x4614, 0x4614: 0x4614, 0x1417: 0x4617, 0x4617: 0x4617}
WIRED_PIDS = {0x4405, 0x4614, 0x4617}


def parse_rapoo_battery(pid: int, report: list[int]) -> tuple[int | None, bool] | None:
    if pid in LEGACY_PIDS:
        if len(report) != 7 or report[:2] != [0xBB, 0xB0]:
            return None
        state, level = report[5:7]
        if state not in (1, 2):
            return None
        if level == 0x7F and state == 2:
            return None, True
    elif pid in NORDIC_CABLE_PIDS:
        if len(report) not in (13, 16, 19) or report[0] != 0x07:
            return None
        if pid == VT3S_PID and len(report) != 19:
            return None
        wired = pid in WIRED_PIDS
        if report[1] & 0x0F != (2 if wired else 0):
            return None
        if len(report) == 19 and not wired and not report[18] & 0x80:
            return None
        if len(report) >= 15 and int.from_bytes(bytes(report[13:15]), "little") not in (0, NORDIC_CABLE_PIDS[pid]):
            return None
        state, level = report[7:9]
        if state not in (1, 2, 3):
            return None
        if wired and state != 1 and level == 1:
            return None, True
    else:
        return None
    if level > 100:
        return None
    return level or None, state != 1


class RapooInputReader:
    """保留输入队列以接收低频状态报告，轮询时只取各路径本轮的最后一份。"""

    def __init__(self) -> None:
        self._lock = Lock()
        self._handles: dict[bytes, hid.device] = {}
        self._vt3s_cache: dict[bytes, DeviceBattery] = {}

    def close(self) -> None:
        with self._lock:
            for path in list(self._handles):
                self._close_handle(path)
            self._vt3s_cache.clear()

    def _close_handle(self, path: bytes) -> None:
        try:
            self._handles.pop(path).close()
        except OSError:
            pass

    def _read(self, path: bytes, pid: int, length: int) -> tuple[int | None, bool] | None:
        device = self._handles.get(path)
        if device is None:
            device = hid.device()
            self._handles[path] = device
            try:
                device.open_path(path)
                if pid == VT3S_PID:
                    get_descriptor = getattr(device, "get_report_descriptor", None)
                    if get_descriptor is None or hid_descriptor_report_lengths(bytes(get_descriptor())) != {7: 19}:
                        self._close_handle(path)
                        return None
            except OSError:
                self._close_handle(path)
                return None

        sample = None
        report_id = 0xBB if pid in LEGACY_PIDS else 0x07
        try:
            for _ in range(64):
                report = device.read(length, 0)
                if not report:
                    break
                if report[0] == report_id:
                    parsed = parse_rapoo_battery(pid, report)
                    if parsed is not None:
                        sample = parsed
        except OSError:
            self._close_handle(path)
            return None
        return sample

    def poll(self, hid_snapshot: list[dict], provider_name: str) -> list[DeviceBattery]:
        candidates = {}
        for entry in hid_snapshot:
            if entry.get("vendor_id") != RAPOO_VID or entry.get("usage_page") != 0xFF00 or entry.get("usage") != 2:
                continue
            pid = entry.get("product_id")
            legacy = pid in LEGACY_PIDS
            path = entry.get("path")
            if (not legacy and pid not in NORDIC_CABLE_PIDS) or not isinstance(path, bytes) or not path:
                continue
            in_len, _, _ = get_hid_report_lengths(path)
            lengths = (7,) if legacy else (19,) if pid == VT3S_PID else (13, 16, 19)
            if in_len in lengths:
                candidates[path] = (pid, in_len)

        results = []
        with self._lock:
            for path in self._handles.keys() - candidates.keys():
                self._close_handle(path)
            for path in self._vt3s_cache.keys() - candidates.keys():
                del self._vt3s_cache[path]
            for path, (pid, length) in candidates.items():
                sample = self._read(path, pid, length)
                if sample is None and path in self._vt3s_cache:
                    results.append(make_cached_device(self._vt3s_cache[path], preserve_charging=False,
                                                      status_detail="尚未收到新电量报告"))
                    continue
                percent, charging = sample if sample is not None else (None, False)
                result = DeviceBattery(
                    device_id=f"rapoo:{RAPOO_VID:04x}:{pid:04x}:{sha256(path.lower()).hexdigest()[:16]}",
                    name=normalize_device_display_name("", RAPOO_VID, pid, "Rapoo"),
                    brand="Rapoo",
                    kind=KIND_MOUSE,
                    connection_mode="有线" if pid in WIRED_PIDS else "2.4G",
                    vid=RAPOO_VID,
                    pid=pid,
                    online=sample is not None,
                    asleep=sample is None,
                    percent=percent,
                    charging=charging,
                    stale=sample is None,
                    status_detail="尚未收到电量报告" if sample is None else "",
                    provider_name=provider_name,
                    hid_path=path,
                )
                if pid == VT3S_PID and percent is not None:
                    result.last_success_ts = result.timestamp
                    self._vt3s_cache[path] = result
                results.append(result)
        return results
