"""被动 HID 输入与零访问权限 GET_FEATURE 电量读取。"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, replace
from hashlib import sha256
from threading import Lock

import hid

from .base import (
    DeviceBattery, KIND_EARBUDS, KIND_HEADSET, KIND_KEYBOARD, KIND_MOUSE, SubBattery,
    get_hid_feature_report, get_hid_report_lengths, hid_descriptor_report_lengths, make_cached_device,
)
from .device_naming import normalize_device_display_name
from .hid_topology import hid_physical_groups


@dataclass(frozen=True)
class Model:
    brand: str
    kind: str
    protocol: str
    usage: tuple[int, int]
    input_length: int
    interface: int | None = None
    product: str = ""
    caps: tuple[int, int, int] | None = None
    wired: bool = False


# 固定提交与报文出处见 SUPPORTED_DEVICES.md 第三轮巡检。
MODELS = {
    (0x093A, 0x522C): Model("Incott", KIND_MOUSE, "incott", (0xFF05, 1), 8, 3, "incott 8K wireless mouse"),
    (0x7768, 0x642C): Model("Inphic", KIND_MOUSE, "inphic", (0xFFB2, 1), 64, 1),
    (0x7768, 0x6D2C): Model("Inphic", KIND_MOUSE, "inphic", (0xFFB2, 1), 64, 1, wired=True),
    (0x04F3, 0x026F): Model("EWEADN", KIND_MOUSE, "eweadn", (0x000A, 0), 32, 1, "X23 Pro Receiver"),
    (0x36B0, 0x3071): Model("WOB", KIND_KEYBOARD, "rainy", (0xFF60, 0x61), 257),
    (0x3151, 0x5026): Model("Veekos", KIND_KEYBOARD, "shine", (0xFFFF, 2), 0, 2,
                           "Veekos 2.4G Wireless Keyboard", (0, 0, 65)),
    (0x054C, 0x0ECC): Model("Sony", KIND_EARBUDS, "pulse", (0xFF01, 0x20), 64, caps=(64, 0, 64)),
    (0x054C, 0x0ED0): Model("Sony", KIND_EARBUDS, "pulse", (0xFF13, 1), 64, product="PULSE Explore",
                           caps=(64, 62, 64), wired=True),
    # BatteryTray barracuda.rs 与 MyFinder barracuda_x.py。仅监听 YS-Tech 的通知。
    (0x1532, 0x0550): Model("Razer", KIND_HEADSET, "barracuda", (0xFF00, 1), 64),
    # HeadsetControl: razer_blackshark_v2_pro_ps.hpp 证实默认模式也收到通知。
    (0x1532, 0x1014): Model("Razer", KIND_HEADSET, "barracuda", (0xFF00, 1), 64, interface=3),
}


def is_veekos_shine60(entry: dict) -> bool:
    """共享 PID 里的 Shine 60 必须避开 Rongyuan SET_FEATURE 路径。"""
    identity = (entry.get("vendor_id"), entry.get("product_id"))
    return identity == (0x3151, 0x5026) and entry.get("product_string") == MODELS[identity].product


def _matches_usb_path(path: bytes, vid: int, pid: int, model: Model) -> bool:
    hardware = rb"vid_%04x&pid_%04x" % (vid, pid) + rb"(?:&rev_[0-9a-f]{4})?"
    if model.interface is not None:
        hardware += rb"&mi_%02x" % model.interface
    else:
        hardware += rb"(?:&mi_[0-9a-f]{2})?"
    hardware += b"&col04" if model.protocol == "eweadn" else rb"(?:&col[0-9a-f]{2})?"
    return re.fullmatch(rb"\\\\\?\\hid#" + hardware + rb"#[^#\x00]+(?:#[^#\x00]+)?", path.lower()) is not None


def _get_report_id(device: hid.device, model: Model) -> int | None:
    get_descriptor = getattr(device, "get_report_descriptor", None)
    if get_descriptor is None:
        return None
    feature = model.protocol == "shine"
    lengths = hid_descriptor_report_lengths(bytes(get_descriptor()), feature=feature)
    if feature:
        if lengths == {0: 65}:
            return 0
        return 0x83 if lengths.get(0x83) == 65 else None
    if model.protocol == "eweadn":
        return next(iter(lengths)) if list(lengths.values()) == [32] else None
    expected_id = {"incott": 9, "inphic": 6, "rainy": 0, "barracuda": 2}[model.protocol]
    return expected_id if lengths.get(expected_id) == model.input_length else None


@dataclass(frozen=True)
class Reading:
    level: int | None
    charging: bool = False
    full: bool = False
    buds: SubBattery | None = None
    level_timestamp: float | None = None


def _barracuda_events(raw: list[int]) -> list[tuple[int, int]]:
    """提取 YS-Tech Input 02 封装内的完整 RACE 状态通知。"""
    if len(raw) != 64 or raw[0] != 2 or raw[1] > 62:
        return []
    events = []
    cursor, limit = 2, 2 + raw[1]
    while cursor < limit:
        header_end = cursor + 10
        if header_end > limit or raw[cursor:cursor + 2] != [0x50, 0x49]:
            return []
        size = raw[cursor + 8] | (raw[cursor + 9] << 8)
        end = header_end + size
        if end > limit:
            return []
        if raw[cursor + 2] == 8 and size == 4 and raw[header_end + 1:end - 1] == [2, 1]:
            key, value = raw[header_end], raw[end - 1]
            if (key == 0x21 and value <= 100) or (key in (0x20, 0x2A) and value <= 1):
                events.append((key, value))
        cursor = end
    return events


@dataclass
class BarracudaState:
    linked: bool | None = None
    level: int | None = None
    charging: bool = False
    level_timestamp: float | None = None

    def apply(self, events: list[tuple[int, int]]) -> Reading | None:
        changed = False
        for key, value in events:
            if key == 0x20:
                self.linked = bool(value)
                if not self.linked:
                    self.level, self.charging = None, False
                    self.level_timestamp = None
            elif self.linked is False:
                continue
            elif key == 0x21:
                self.level = value
                self.level_timestamp = time.time()
            else:
                self.charging = bool(value)
            changed = True
        return Reading(self.level, self.charging, level_timestamp=self.level_timestamp) if changed else None


def _parse_input(protocol: str, raw: list[int], identifier: int, size: int) -> Reading | None:
    if len(raw) != size - (identifier == 0) or (identifier and raw[0] != identifier):
        return None
    if protocol == "incott":
        level = raw[1] & 0x7F
        if any(raw[1:]) and level <= 100:
            return Reading(level, bool(raw[1] & 0x80))
    elif protocol == "inphic":
        if raw[1:6] == [0xFA, 3, 0, 0, 3] and 1 <= raw[6] <= 100 and raw[7] in (0, 1):
            return Reading(raw[6])
    elif protocol == "eweadn":
        level = raw[4 if identifier else 3]
        if any(raw) and level <= 100:
            return Reading(level)
    elif protocol == "rainy":
        end, level, state = raw[2:5]
        end = end or 6
        if raw[:2] == [0xBE, 0xBB] and end in (6, 10, 14) and raw[end - 1] == 0xED:
            if level <= 100 and state in (0, 1, 2):
                return Reading(level, state == 2, state == 1 and level == 100)
    return None


def _parse_pulse(raw: list[int], wired: bool) -> Reading:
    levels = []
    for index, nibble in enumerate((raw[55] & 0x0F, raw[55] >> 4)):
        present = raw[56] & (0x10 << index) and (wired or raw[39] & 1)
        levels.append((nibble * 100 + 7) // 15 if present and nibble else None)
    left, right = levels
    left_charging = wired and left is not None and left < 100
    right_charging = wired and right is not None and right < 100
    level = min((level for level in levels if level is not None), default=None)
    return Reading(level, left_charging or right_charging, wired and level == 100,
                   SubBattery(left, left_charging, right, right_charging))


class PassiveHidReader:
    """保留输入队列以接收低频报告，断连时释放句柄与读数。"""

    def __init__(self) -> None:
        self._handles: dict[bytes, tuple[hid.device, int]] = {}
        self._cache: dict[bytes, DeviceBattery] = {}
        self._barracuda: dict[bytes, BarracudaState] = {}
        self._lock = Lock()

    def close(self, *, clear_cache: bool = True) -> None:
        with self._lock:
            for path in list(self._handles):
                self._close_handle(path)
            if clear_cache:
                self._cache.clear()
                self._barracuda.clear()

    def _close_handle(self, path: bytes) -> None:
        device, _ = self._handles.pop(path)
        try:
            device.close()
        except OSError:
            pass

    def _open_input(self, path: bytes, model: Model) -> tuple[hid.device, int] | None:
        device = hid.device()
        try:
            device.open_path(path)
            identifier = _get_report_id(device, model)
            if identifier is not None:
                self._handles[path] = (device, identifier)
                return device, identifier
        except OSError:
            pass
        finally:
            if path not in self._handles:
                try:
                    device.close()
                except OSError:
                    pass
        return None

    def _read(self, path: bytes, model: Model) -> Reading | None:
        if model.protocol == "pulse":
            raw = get_hid_feature_report(path, 0xB0, 64)
            if raw and len(raw) == 64 and raw[:3] == [0xB0, 0x50, 1]:
                if raw[29:31] == [0x11, int(model.wired)]:
                    return _parse_pulse(raw, model.wired)
                if not model.wired:
                    self._cache.pop(path, None)
            return None
        opened = self._handles.get(path) or self._open_input(path, model)
        if opened is None:
            return None
        device, identifier = opened
        if model.protocol == "shine":
            raw = get_hid_feature_report(path, identifier, 65)
            if raw and len(raw) == 65 and raw[:2] == [identifier, 0] and raw[3] == 100 and raw[2] <= 100:
                return Reading(raw[2])
            return None
        latest = None
        barracuda = self._barracuda.setdefault(path, BarracudaState()) if model.protocol == "barracuda" else None
        try:
            for _ in range(64):
                raw = device.read(model.input_length, 1 if barracuda is not None else 0)
                if not raw:
                    break
                reading = (barracuda.apply(_barracuda_events(raw)) if barracuda is not None
                           else _parse_input(model.protocol, raw, identifier, model.input_length))
                if reading is not None:
                    latest = reading
        except OSError:
            self._close_handle(path)
        return latest

    def poll(self, snapshot: list[dict], provider_name: str) -> list[DeviceBattery]:
        candidates = {}
        barracuda_entries = []
        for entry in snapshot:
            vid, pid = entry.get("vendor_id"), entry.get("product_id")
            model = MODELS.get((vid, pid))
            path = entry.get("path")
            if model is None or not isinstance(path, bytes) or not _matches_usb_path(path, vid, pid, model):
                continue
            if model.usage != (entry.get("usage_page"), entry.get("usage")):
                continue
            if model.interface is not None and model.interface != entry.get("interface_number"):
                continue
            product = entry.get("product_string") or ""
            if model.product and product != model.product:
                continue
            caps = get_hid_report_lengths(path)
            if model.protocol == "barracuda" and caps[:2] != (64, 64):
                continue
            if (caps == model.caps if model.caps is not None else caps[0] == model.input_length):
                candidates[path] = (vid, pid, model, product)
                if model.protocol == "barracuda":
                    barracuda_entries.append(entry)
        for entries in hid_physical_groups(barracuda_entries).values():
            paths = {entry["path"] for entry in entries}
            if len(paths) > 1:
                for path in paths:
                    del candidates[path]
        with self._lock:
            for path in self._handles.keys() - candidates.keys():
                self._close_handle(path)
            for path in self._cache.keys() - candidates.keys():
                del self._cache[path]
            for path in self._barracuda.keys() - candidates.keys():
                del self._barracuda[path]
            results = []
            for path, (vid, pid, model, product) in candidates.items():
                reading = self._read(path, model)
                previous = self._cache.get(path)
                if reading is None and previous is not None and previous.percent is not None:
                    cached = make_cached_device(previous, preserve_charging=bool(model.wired), status_detail="尚未收到新电量报告")
                    if cached.sub_batteries:
                        cached.sub_batteries = replace(cached.sub_batteries, left_charging=False, right_charging=False)
                    results.append(cached)
                    continue
                if reading is None and previous is None and model.protocol == "pulse" and not model.wired:
                    continue  # PS Link 接收器也可用于 PULSE Elite，型号未确认。
                results.append(self._make_result(path, vid, pid, model, product, reading, provider_name))
                if reading is not None:
                    self._cache[path] = results[-1]
            return results

    @staticmethod
    def _make_result(path, vid, pid, model, product, reading, provider_name) -> DeviceBattery:
        sample = reading or Reading(None)
        fresh = sample.level is not None
        name = "PULSE Explore" if model.protocol == "pulse" else product
        result = DeviceBattery(
            device_id=f"passive:{vid:04x}:{pid:04x}:{sha256(path.lower()).hexdigest()[:16]}",
            name=normalize_device_display_name(name, vid, pid, model.brand),
            brand=model.brand, kind=model.kind, connection_mode="有线" if model.wired else "2.4G",
            vid=vid, pid=pid, raw_name=product, provider_name=provider_name,
            online=fresh, asleep=not fresh, stale=not fresh, percent=sample.level,
            charging=sample.charging, full=sample.full, sub_batteries=sample.buds,
            status_detail="" if fresh else "尚未收到电量报告",
            hid_path=path,
        )
        if fresh:
            if sample.level_timestamp is not None:
                result.timestamp = sample.level_timestamp
            result.last_success_ts = result.timestamp
        return result
