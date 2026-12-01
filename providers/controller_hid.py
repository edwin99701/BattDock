"""Sony 手柄的被动输入，以及已确认的 USB 手柄电量查询。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from time import monotonic
from typing import TypeVar
from zlib import crc32

import hid

from .base import DeviceBattery, KIND_GAMEPAD, get_hid_report_lengths, pad_report
from .device_naming import normalize_device_display_name


SONY_VID = 0x054C
SONY_DONGLE = 0x0BA0

# torvalds/linux drivers/hid/hid-ids.h、hid-playstation.c 的输入报告定义。
DUALSHOCK_PIDS = {0x05C4, 0x09CC, SONY_DONGLE}
DUALSENSE_PIDS = {0x0CE6, 0x0DF2}
Battery = tuple[int | None, bool, bool]
_T = TypeVar("_T")


def parse_sony_battery(pid: int, bluetooth: bool, report: bytes | bytearray | list[int]) -> Battery | None:
    """检验完整报告的 ID、长度及蓝牙 CRC，再返回电量、充电和满电状态。"""
    dualsense = pid in DUALSENSE_PIDS
    if not dualsense and pid not in DUALSHOCK_PIDS:
        return None
    if bluetooth:
        if pid == SONY_DONGLE or len(report) != 78 or report[0] != (0x31 if dualsense else 0x11):
            return None
        expected_crc = int.from_bytes(bytes(report[-4:]), "little")
        if crc32(bytes(report[:-4]), crc32(b"\xA1")) != expected_crc:
            return None
        status_offset = 54 if dualsense else 32
    else:
        if len(report) != 64 or report[0] != 0x01:
            return None
        status_offset = 53 if dualsense else 30
        if pid == SONY_DONGLE and report[31] & 0x04:
            return None

    status = report[status_offset]
    step = status & 0x0F
    if dualsense:
        phase = status >> 4
        if phase == 2:
            return 100, False, True
        if phase not in (0, 1):
            return None
        charging = phase == 1
    else:
        charging = bool(status & 0x10)
        if charging and step == 11:
            return 100, False, True
    if step > 10:
        return None
    return min(100, step * 10 + 5), charging, False


@dataclass(frozen=True)
class BatteryQuery:
    brand: str
    pages: tuple[int, ...]
    usage: int | None
    output: tuple[int, ...]
    report_lengths: tuple[int, int]
    mode: str = "2.4G"
    interface: int | None = None


# qu1ncky/BatteryTray src/providers/devices/controllers.rs 的 VID/PID 和 Windows 集合。
# GameSir 命令另见 AJAY0406/Gamesir-Nova-2-Lite-Battery-Detection NovaBatteryReader.cs。
# 8BitDo 命令另见 MiguelSanzBr/8bitdo-ultimate2-linux docs/PROTOCOL.md。
# 飞智的单帧查询及校验另见 mkaliaha/openflydigi flydigi/motion.py、flydigi/gpa6.py。
NOVA_QUERY = (0, 0x01, 0x01)
ULTIMATE_QUERY = (0x81, 0x04, 0x21, 0x01, 0, 0, 6)
SUPER_NOVA_QUERY = (0x07, 0x03, 0x0A, 0x01)
APEX5_QUERY = (0x03, 0x5A, 0xA5, 0x01, 0x02, 0x03)
APEX6_QUERY = (0, 0x5A, 0xA5, 0x01, 0x02) + (0,) * 27 + (0x03,)
USB_QUERIES = {
    (0x3537, 0x1098): BatteryQuery("GameSir", (0xFF7A,), None, NOVA_QUERY, (65, 65), interface=2),
    (0x3537, 0x100F): BatteryQuery("GameSir", (0xFF7A,), None, NOVA_QUERY, (65, 65), "有线"),
    (0x3537, 0x103E): BatteryQuery("GameSir", (0xFFA0,), None, SUPER_NOVA_QUERY, (64, 32)),
    (0x2DC8, 0x6013): BatteryQuery("8BitDo", (0xFF7A, 0xFFA0), 1, ULTIMATE_QUERY, (64, 64)),
    (0x2DC8, 0x310B): BatteryQuery("8BitDo", (0xFF7A, 0xFFA0), 1, ULTIMATE_QUERY, (64, 64)),
    (0x37D7, 0x2501): BatteryQuery("Flydigi", (0xFFA0,), 1, APEX5_QUERY, (32, 32)),
    (0x37D7, 0x2502): BatteryQuery("Flydigi", (0xFFA0,), 1, APEX6_QUERY, (33, 33)),
}


def _gamesir_level(level: int) -> Battery | None:
    if level == 0xFF:
        return None, True, False
    if 1 <= level <= 100:
        return level, False, False
    return None


def _parse_usb_reply(vp: tuple[int, int], report: bytes) -> tuple[Battery, str | None] | None:
    """同时校验查询响应与电量字段，忽略共享集合里的普通输入。"""
    vid, pid = vp
    mode = None
    if vid == 0x3537:
        if pid == 0x103E:
            if len(report) != 64 or report[0] != 6 or report[2:4] != b"\x0A\x01" or not 14 <= report[1] < 64:
                return None
            sample = _gamesir_level(report[13])
        else:
            if report.startswith(b"\x00"):
                report = report[1:]
            if len(report) < 19 or report[0] != 1:
                return None
            sample = _gamesir_level(report[18])
    elif vid == 0x2DC8:
        if len(report) != 64 or report[:8] != b"\x02\x04\x04\x00\x21\x01\x06\x00":
            return None
        level = report[18] & 0x7F
        charging = bool(report[18] & 0x80)
        sample = (level, charging and level < 100, charging and level == 100) if 1 <= level <= 100 else None
    else:
        if pid == 0x2501:
            if len(report) != 32 or report[0] != 4:
                return None
            report = report[1:]
            models, steps = (128, 129, 133, 134, 135), 5
            connections = {0: "2.4G", 1: "有线", 2: "2.4G"}
        else:
            if len(report) != 32 or report[31] != sum(report[2:31]) & 0xFF:
                return None
            models, steps = (149, 150, 152), 10
            connections = {0: "有线", 1: "2.4G"}
        if report[:5] != b"\x5A\xA5\x01\x01\x00" or report[5] not in models:
            return None
        mode = connections.get(report[6])
        if mode is None:
            return None
        phase, step = divmod(report[11], 16)
        if phase == 1:
            sample = (None, True, False)
        elif phase == 2:
            sample = (100, False, True)
        elif phase == 0 and step <= steps:
            sample = (step * 100 // steps, False, False)
        else:
            sample = None
    return (sample, mode) if sample is not None else None


def _open_and_read(
    path: bytes,
    length: int,
    parser: Callable[[bytes], _T | None],
    timeout_ms: int,
    request: list[int] | None = None,
) -> _T | None:
    """打开新的输入队列并在总截止时间内读取，查询路径仅发送固定的电量请求。"""
    device = hid.device()
    try:
        device.open_path(path)
        if request is not None and device.write(request) != len(request):
            return None
        deadline = monotonic() + timeout_ms / 1000
        for _ in range(1024):
            left_ms = int((deadline - monotonic()) * 1000)
            if left_ms <= 0:
                break
            frame = device.read(length, left_ms)
            if not frame:
                break
            result = parser(bytes(frame))
            if result is not None:
                return result
    except OSError:
        pass
    finally:
        try:
            device.close()
        except OSError:
            pass
    return None


def _sony_connection(entry: dict, pid: int, path: bytes) -> str | None:
    if entry.get("usage_page") != 1 or entry.get("usage") != 5:
        return None
    bus = entry.get("bus_type")
    if bus == 2 or b"{00001124-" in path:
        return None if pid == SONY_DONGLE else "蓝牙"
    if bus == 1 or b"hid#vid_" in path:
        return "2.4G" if pid == SONY_DONGLE else "有线"
    return None


def poll_controllers(hid_snapshot: list[dict], provider_name: str) -> list[DeviceBattery]:
    results = []
    seen = set()
    for entry in hid_snapshot:
        path = entry.get("path")
        if not isinstance(path, bytes) or not path or path in seen:
            continue
        vid, pid = vp = (entry.get("vendor_id"), entry.get("product_id"))
        if vid == SONY_VID and (pid in DUALSHOCK_PIDS or pid in DUALSENSE_PIDS):
            mode = _sony_connection(entry, pid, path.lower())
            if mode is None:
                continue
            bluetooth = mode == "蓝牙"
            sample = _open_and_read(path, 78 if bluetooth else 64, lambda raw: parse_sony_battery(pid, bluetooth, raw), 200)
            brand = "Sony"
            detail = "未收到完整电量报告"
        elif query := USB_QUERIES.get(vp):
            if entry.get("bus_type") == 2 or any(
                marker in path.lower() for marker in (b"{00001124-", b"{00001812-")
            ):
                continue
            if entry.get("usage_page") not in query.pages:
                continue
            if query.usage is not None and entry.get("usage") != query.usage:
                continue
            if query.interface is not None and entry.get("interface_number") != query.interface:
                continue
            in_len, out_len, feature_len = get_hid_report_lengths(path)
            if (in_len, out_len) != query.report_lengths or (pid == 0x103E and feature_len):
                continue
            request = pad_report(out_len, query.output)
            reply = _open_and_read(path, in_len, lambda raw: _parse_usb_reply(vp, raw), 650, request)
            sample, reported_mode = reply if reply else (None, None)
            mode = reported_mode or query.mode
            brand = query.brand
            detail = "设备休眠或电量查询未响应"
        else:
            continue
        seen.add(path)
        percent, charging, full = sample if sample is not None else (None, False, False)
        results.append(DeviceBattery(
            device_id=f"controller:{vid:04x}:{pid:04x}:{sha256(path.lower()).hexdigest()[:16]}",
            name=normalize_device_display_name("", vid, pid, brand),
            brand=brand,
            kind=KIND_GAMEPAD,
            connection_mode=mode,
            vid=vid,
            pid=pid,
            online=sample is not None,
            asleep=sample is None,
            percent=percent,
            charging=charging,
            full=full,
            stale=sample is None,
            status_detail=detail if sample is None else "",
            provider_name=provider_name,
            hid_path=path,
        ))
    return results
