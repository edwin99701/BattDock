"""统一多设备管理层：聚合所有品牌适配器、单次 HID 快照共享、热插拔管理与脱敏诊断导出。"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
from inspect import signature
import json
import logging
import os
from pathlib import Path
import platform
import re
import threading
import time
from datetime import datetime
from typing import Any, Optional

import hid

from ..brand import APP_VERSION

from .base import (
    BatteryProvider,
    DeviceBattery,
    STATUS_PROTOCOL,
    STATUS_UNSUPPORTED,
    STATUS_VERIFIED,
    clear_hid_caps_cache,
    is_authoritative_battery_sample,
    is_wired_connection_mode,
    is_wired_interface_mounted,
    make_cached_device,
    redact_diagnostics_data,
)
from .bluetooth_provider import BluetoothBatteryProvider, query_windows_bluetooth_pnp_batteries
from .corsair_hid import CorsairHidProvider
from .device_naming import canonical_brand_name, normalize_device_display_name
from .extra_brands import ExtraBrandsProvider
from .hyperx_hid import HyperXHidProvider
from .hid_topology import annotate_hid_snapshot, hid_physical_groups, is_bluetooth_hid, is_virtual_hid_device
from .logitech_hidpp import LogitechHidppProvider
from .razer_hid import RazerHidProvider
from .standard_hid import StandardHidBatteryProvider, probe_standard_hid_group_battery
from .steelseries_hid import SteelSeriesHidProvider
from .vgn_provider import VgnCompxProvider
from .wireless_headsets import WirelessHeadsetsProvider
from .wireless_keyboards import WirelessKeyboardsProvider
from .xinput_provider import XInputGamepadProvider, is_xinput_hid_row

_logger = logging.getLogger(__name__)


def _device_score(dev: DeviceBattery) -> tuple[int, int, int, int, int]:
    """同 device_id 去重时的优先级评分（非过期实时 > 在线 > 有电量 > 充电中 > 已验证）。"""
    return (
        0 if dev.stale else 1,
        1 if dev.online else 0,
        1 if dev.percent is not None else 0,
        1 if dev.charging else 0,
        1 if dev.support_status == STATUS_VERIFIED else 0,
    )


_WIRED_MODE_TOKENS = ("usb", "wired", "有线", "cable")
_WIRELESS_MODE_TOKENS = (
    "2.4", "wireless", "无线", "dongle", "receiver",
    "lightspeed", "hyperspeed", "slipstream", "休眠", "sleep",
    "bluetooth", "bt", "蓝牙", "ble",
)
_GENERIC_MERGE_BRANDS = frozenset({"", "unknown", "generic", "usb", "hid", "hid 外设", "无线外设", "蓝牙外设"})
_DUAL_MODE_STRIP_RE = re.compile(
    r"\b(2\.4\s*ghz|2\.4g|wireless|wired|usb|dongle|receiver|bluetooth|bt|ble|lightspeed|hyperspeed|slipstream|"
    r"gaming\s+mouse|gaming\s+keyboard|gaming\s+headset|mouse|keyboard|headset|earbuds|gamepad|controller|"
    r"mode|dual[\s-]?mode|tri[\s-]?mode)\b|"
    r"[（(]\s*(wired|wireless|usb|2\.4g|2\.4ghz|bt|bluetooth|有线|无线|蓝牙|接收器)\s*[)）]|"
    r"(有线|无线|蓝牙|接收器|游戏鼠标|鼠标|机械键盘|键盘|耳机)",
    re.IGNORECASE,
)


def _transport_bucket(dev: DeviceBattery) -> str:
    """区分有线/无线连接通道，用于双模合卡与休眠保留判定。"""
    if is_wired_connection_mode(dev.connection_mode):
        return "wired"
    mode = (dev.connection_mode or "").strip().lower()
    if any(tok in mode for tok in _WIRELESS_MODE_TOKENS):
        return "wireless"
    return "other"


@dataclass
class _ChargingAuthorityState:
    """单设备权威充电状态机记录（严格区分明确报文与静置超时/空包）。"""

    charging: bool = False
    full: bool = False
    wired_mounted: bool = False
    wired_connection_mode: str = ""
    last_explicit_ts: float = 0.0
    non_charging_confirm_count: int = 0


def _dual_mode_identity_key(dev: DeviceBattery) -> Optional[tuple[str, str, str]]:
    """提取同一款双模/三模物理外设的身份键 (brand, core_model, kind)；无法可靠识别返回 None。"""
    brand = canonical_brand_name(dev.brand, dev.name).strip().lower()
    if brand in _GENERIC_MERGE_BRANDS:
        return None
    kind = (dev.kind or "").strip().lower()
    norm_name = normalize_device_display_name(
        dev.raw_name or dev.name,
        vid=dev.vid,
        pid=dev.pid,
        brand=dev.brand,
    )
    core = _DUAL_MODE_STRIP_RE.sub(" ", norm_name)
    core_alnum = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", core).lower()
    brand_alnum = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", brand).lower()
    if brand_alnum and core_alnum.startswith(brand_alnum):
        model_key = core_alnum[len(brand_alnum):]
    else:
        model_key = core_alnum
    if len(model_key) < 2:
        return None
    return (brand_alnum or brand, model_key, kind)


def _merge_dual_mode_pair(wired: DeviceBattery, wireless: DeviceBattery) -> DeviceBattery:
    """合并同一物理外设的有线与无线通道为单卡：保留无线主 ID 防配置漂移，优先展示有线充电与实时电量。"""
    primary_id = wireless.device_id
    alt_ids = tuple(
        sorted(
            (set(wireless.alt_device_ids) | set(wired.alt_device_ids) | {wired.device_id, wireless.device_id})
            - {primary_id}
        )
    )
    wired_live = wired.connected and wired.online and not wired.stale and wired.percent is not None
    wireless_live = wireless.connected and wireless.online and not wireless.stale and wireless.percent is not None

    if wired_live:
        telemetry = wired
        percent = wired.percent
        charging = bool(wired.charging or (wireless_live and wireless.charging))
        full = bool(wired.full or (wireless_live and wireless.full))
        online = True
        asleep = False
        stale = False
        from_cache = bool(wired.from_cache)
        conn_mode = wired.connection_mode or "USB"
        status_detail = wired.status_detail
        last_ok = wired.last_success_ts or wired.timestamp
        voltage_mv = wired.voltage_mv if wired.voltage_mv is not None else wireless.voltage_mv
    elif wired.connected and (wired.charging or wired.full):
        telemetry = wired
        percent = wired.percent if wired.percent is not None else wireless.percent
        charging = bool(wired.charging)
        full = bool(wired.full)
        online = True
        asleep = False
        stale = percent is None
        from_cache = bool(wired.from_cache if wired.percent is not None else wireless.from_cache)
        conn_mode = wired.connection_mode or "USB"
        status_detail = wired.status_detail or wireless.status_detail
        last_ok = wired.last_success_ts or wireless.last_success_ts
        voltage_mv = wired.voltage_mv if wired.voltage_mv is not None else wireless.voltage_mv
    elif wireless_live:
        telemetry = wireless
        percent = wireless.percent
        charging = bool(wired.charging or wireless.charging)
        full = bool(wired.full or wireless.full)
        online = True
        asleep = False
        stale = False
        from_cache = bool(wireless.from_cache)
        conn_mode = wired.connection_mode if (wired.connected and (wired.charging or wired.online)) else wireless.connection_mode
        status_detail = wired.status_detail if (wired.connected and wired.charging) else wireless.status_detail
        last_ok = wireless.last_success_ts or wireless.timestamp
        voltage_mv = wireless.voltage_mv if wireless.voltage_mv is not None else wired.voltage_mv
    else:
        telemetry = wired if _device_score(wired) >= _device_score(wireless) else wireless
        other = wireless if telemetry is wired else wired
        percent = telemetry.percent if telemetry.percent is not None else other.percent
        charging = bool(wired.charging or wireless.charging)
        full = bool(wired.full or wireless.full)
        online = bool(wired.online or wireless.online)
        asleep = False if online else bool(telemetry.asleep and other.asleep)
        stale = bool(telemetry.stale if telemetry.percent is not None else other.stale)
        from_cache = bool(telemetry.from_cache if telemetry.percent is not None else other.from_cache)
        conn_mode = wired.connection_mode if (wired.connected and wired.online) else telemetry.connection_mode
        status_detail = telemetry.status_detail or other.status_detail
        last_ok = telemetry.last_success_ts or other.last_success_ts
        voltage_mv = telemetry.voltage_mv if telemetry.voltage_mv is not None else other.voltage_mv

    if STATUS_VERIFIED in (wired.support_status, wireless.support_status):
        support_status = STATUS_VERIFIED
    elif STATUS_PROTOCOL in (wired.support_status, wireless.support_status):
        support_status = STATUS_PROTOCOL
    else:
        support_status = STATUS_UNSUPPORTED

    wired_explicit = is_authoritative_battery_sample(wired)
    wireless_explicit = is_authoritative_battery_sample(wireless)
    wired_mounted = bool(wired.connected)
    if wired_explicit and (wired.charging or wired.full):
        explicit_charging_signal: Optional[bool] = True
    elif wireless_explicit and (wireless.charging or wireless.full):
        explicit_charging_signal = True
    elif wired_explicit and not (wired.charging or wired.full):
        explicit_charging_signal = False
    elif wired_mounted and not wired_explicit:
        # 有线接口仍在线挂载但静置读包超时/空包：严禁让低优先级的无线非充电快照充当明确非充电信号
        explicit_charging_signal = None
    elif wireless_explicit and not (wireless.charging or wireless.full):
        explicit_charging_signal = False
    else:
        explicit_charging_signal = None

    diag = dict(telemetry.diagnostic) if isinstance(telemetry.diagnostic, dict) else {}
    diag["dual_mode_merged"] = True
    diag["merged_device_ids"] = [primary_id, *alt_ids]
    diag["merged_transports"] = [wired.connection_mode, wireless.connection_mode]
    diag["wired_mounted"] = wired_mounted
    diag["wired_connection_mode"] = wired.connection_mode or "USB"
    diag["wired_explicit"] = wired_explicit
    diag["wireless_explicit"] = wireless_explicit
    diag["explicit_charging_signal"] = explicit_charging_signal

    return DeviceBattery(
        device_id=primary_id,
        name=wireless.name or wired.name,
        brand=wireless.brand or wired.brand,
        kind=wireless.kind or wired.kind,
        connection_mode=conn_mode,
        vid=telemetry.vid if telemetry.vid is not None else wireless.vid,
        pid=telemetry.pid if telemetry.pid is not None else wireless.pid,
        connected=bool(wired.connected or wireless.connected),
        online=online,
        asleep=asleep,
        percent=percent,
        charging=charging,
        full=full,
        voltage_mv=voltage_mv,
        sub_batteries=telemetry.sub_batteries or wireless.sub_batteries or wired.sub_batteries,
        support_status=support_status,
        status_detail=status_detail,
        provider_name=telemetry.provider_name or wireless.provider_name,
        raw_name=wireless.raw_name or wired.raw_name,
        timestamp=telemetry.timestamp,
        last_success_ts=last_ok,
        from_cache=from_cache,
        stale=stale,
        diagnostic=diag,
        alt_device_ids=alt_ids,
        hid_path=telemetry.hid_path or wireless.hid_path,
    )


def sanitize_device_reading(dev: DeviceBattery) -> DeviceBattery:
    """强制数据一致性与标准显示名称规范：保留原始硬件名，离线/未知绝不伪造 0% 与 timestamp。"""
    if not dev.raw_name:
        dev.raw_name = dev.name
    if dev.provider_name != "manual_binding" or not (dev.name or "").strip():
        dev.name = normalize_device_display_name(
            dev.raw_name,
            vid=dev.vid,
            pid=dev.pid,
            brand=dev.brand,
        )
    if not dev.connected or (not dev.online and not dev.asleep):
        if dev.percent == 0:
            dev.percent = None
    if dev.percent is not None:
        dev.percent = max(0, min(100, int(dev.percent)))
        if dev.online and not dev.stale and dev.charging and dev.percent >= 100:
            dev.full = True
    if (dev.online and not dev.stale and not dev.from_cache and dev.last_success_ts is None
            and (dev.percent is not None or dev.sub_batteries is not None)):
        dev.last_success_ts = dev.timestamp
    if dev.stale and dev.last_success_ts is not None:
        # 过期/缓存数据绝不伪造为当前时间，严格对齐最后一次真实采样时间
        dev.timestamp = dev.last_success_ts
    return dev


class DeviceManager:
    """统一多品牌无线外设电量管理层（串行防并发、事件驱动 HID 缓存与轻量诊断记录）。"""

    # 仅在硬件热插拔、手动刷新、IO 异常恢复或定期全量状态校准（60s 兜底通知遗漏）时执行全量 hid.enumerate(0, 0)
    RESCAN_INTERVAL_WITH_DEVICES_SEC = 60.0
    RESCAN_INTERVAL_EMPTY_SEC = 30.0
    DEBUG_LOG_MAX_BYTES = 512 * 1024

    def __init__(
        self,
        providers: Optional[list[BatteryProvider]] = None,
        debug_log_path: Optional[Path] = None,
    ) -> None:
        self.providers: list[BatteryProvider] = providers if providers is not None else [
            VgnCompxProvider(),
            LogitechHidppProvider(),
            RazerHidProvider(),
            SteelSeriesHidProvider(),
            CorsairHidProvider(),
            HyperXHidProvider(),
            ExtraBrandsProvider(),
            WirelessHeadsetsProvider(),
            WirelessKeyboardsProvider(),
            BluetoothBatteryProvider(),
            StandardHidBatteryProvider(),
        ]
        self._poll_lock = threading.RLock()
        self._last_devices: list[DeviceBattery] = []
        self._provider_errors: dict[str, str] = {}
        self._last_hid_count: int = 0
        self._last_poll_ts: float = 0.0

        # 事件驱动 HID 拓扑缓存（消除每 25s 无故全总线 USB 描述符扫描）
        self._cached_hid_snapshot: Optional[list[dict]] = None
        self._last_hid_scan_mono: float = 0.0
        self._hid_dirty_lock = threading.Lock()
        self._hid_dirty_reason: str = "startup"

        # 轻量内存诊断环形缓冲（默认零持续磁盘写入；仅显式开启调试模式时才写本地日志）
        self._poll_history: deque[dict[str, Any]] = deque(maxlen=60)
        self._transition_events: deque[dict[str, Any]] = deque(maxlen=60)
        self._device_history: dict[str, dict[str, Any]] = {}
        self._last_tray_sync: dict[str, Any] = {}
        self._poll_seq: int = 0
        self._total_polls: int = 0
        self._total_full_scans: int = 0
        self._total_timeouts: int = 0
        self._total_retries: int = 0
        self._device_hid_groups: dict[str, tuple[int, int, str]] = {}
        self._last_valid_readings: dict[str, DeviceBattery] = {}
        self._charging_state: dict[str, _ChargingAuthorityState] = {}
        self._dual_mode_peers: dict[str, set[str]] = {}
        self._manual_rules: list[dict[str, Any]] = []
        self._debug_logging: bool = os.environ.get("BATTDOCK_DEBUG_LOG", "").strip().lower() in ("1", "true", "yes")
        self._debug_log_path: Optional[Path] = debug_log_path

    def set_manual_rules(self, rules: Optional[list[dict[str, Any]]]) -> None:
        """同步用户通过「手动识别设备」持久化的外设绑定规则。"""
        with self._poll_lock:
            self._manual_rules = [dict(r) for r in (rules or ()) if isinstance(r, dict) and r.get("rule_id")]

    def set_debug_logging(self, enabled: bool, log_path: Optional[Path] = None) -> None:
        with self._poll_lock:
            self._debug_logging = bool(enabled) or (
                os.environ.get("BATTDOCK_DEBUG_LOG", "").strip().lower() in ("1", "true", "yes")
            )
            if log_path is not None:
                self._debug_log_path = log_path

    def mark_hid_dirty(self, reason: str = "device_change") -> None:
        """请求下轮扫描。实际接口变化后才通知适配器，避免广播误清电量缓存。"""
        with self._hid_dirty_lock:
            if self._hid_dirty_reason != "interface_change":
                self._hid_dirty_reason = str(reason or "device_change")

    def reset_all_sleep_backoffs(self, reason: str = "device_change") -> None:
        """收到 WM_DEVICECHANGE / PBT_APMPOWERSTATUSCHANGE 时立即清零所有适配器的休眠/节流退避冷却。"""
        del reason
        for provider in self.providers:
            try:
                provider.reset_sleep_backoff()
            except Exception:
                pass

    def notify_power_event(self, event: str = "resume") -> None:
        """系统进入休眠或从休眠唤醒时通知全部适配器释放常驻句柄并刷新拓扑缓存。"""
        with self._poll_lock:
            self.mark_hid_dirty(f"power_{event}")
            clear_hid_caps_cache()
            for provider in self.providers:
                try:
                    provider.reset_sleep_backoff()
                    provider.on_power_resume()
                except Exception:
                    pass

    def _should_rescan_hid(self, now_mono: float, force_rescan: bool, reason: str) -> tuple[bool, str]:
        if self._cached_hid_snapshot is None:
            return True, "startup"
        if force_rescan:
            return True, reason or "manual_refresh"
        with self._hid_dirty_lock:
            if self._hid_dirty_reason:
                return True, self._hid_dirty_reason
        limit = (
            self.RESCAN_INTERVAL_WITH_DEVICES_SEC
            if self._last_devices
            else self.RESCAN_INTERVAL_EMPTY_SEC
        )
        if (now_mono - self._last_hid_scan_mono) >= limit:
            return True, "periodic_rescan"
        return False, "cached"

    def _append_debug_log(self, entry: dict[str, Any]) -> None:
        if not self._debug_logging or self._debug_log_path is None:
            return
        try:
            self._debug_log_path.parent.mkdir(parents=True, exist_ok=True)
            if self._debug_log_path.exists() and self._debug_log_path.stat().st_size > self.DEBUG_LOG_MAX_BYTES:
                # 防止调试日志长期无限增长造成磁盘 I/O 压力
                tail = self._debug_log_path.read_text(encoding="utf-8", errors="ignore").splitlines()[-120:]
                self._debug_log_path.write_text("\n".join(tail) + "\n", encoding="utf-8")
            with self._debug_log_path.open("a", encoding="utf-8") as fp:
                fp.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def _invoke_provider(
        self,
        provider: BatteryProvider,
        hid_snapshot: list[dict],
        force_query: bool,
        *,
        exclude_groups: Optional[set[tuple[int, int, str]]] = None,
        existing_devices: Optional[list[DeviceBattery]] = None,
        bluetooth_devices: Optional[list[DeviceBattery]] = None,
    ) -> list[DeviceBattery]:
        params = signature(provider.poll).parameters
        kwargs: dict[str, Any] = {}
        if force_query and "force" in params:
            kwargs["force"] = True
        if exclude_groups is not None and "exclude_groups" in params:
            kwargs["exclude_groups"] = exclude_groups
        if existing_devices is not None and "existing_devices" in params:
            kwargs["existing_devices"] = existing_devices
        if bluetooth_devices is not None and "bluetooth_devices" in params:
            kwargs["bluetooth_devices"] = bluetooth_devices
        return provider.poll(hid_snapshot, **kwargs)

    def _scan_hid(self) -> tuple[list[dict], Optional[str]]:
        """枚举失败时保留最近一次成功的接口集合，下次正常轮询重试。"""
        with self._hid_dirty_lock:
            dirty_reason = self._hid_dirty_reason
            self._hid_dirty_reason = ""
        try:
            rows = list(hid.enumerate(0, 0))
        except Exception as exc:
            _logger.warning("HID 全量枚举失败，将沿用最近成功快照并在下轮重试: %s", exc)
            self.mark_hid_dirty("enumeration_retry")
            return self._cached_hid_snapshot or [], type(exc).__name__

        try:
            rows = annotate_hid_snapshot(rows)
            error = None
        except OSError as exc:
            _logger.warning("HID 物理容器拓扑标注失败，降级使用接口路径归并: %s", exc)
            error = type(exc).__name__
        old_paths = {r.get("path") for r in self._cached_hid_snapshot or ()}
        if self._cached_hid_snapshot is not None and (
            dirty_reason == "interface_change" or {r.get("path") for r in rows} != old_paths
        ):
            clear_hid_caps_cache()
            for provider in self.providers:
                try:
                    provider.on_device_change()
                except Exception as exc:
                    self._provider_errors[provider.name] = f"on_device_change: {type(exc).__name__}"
        self._cached_hid_snapshot = rows
        self._last_hid_scan_mono = time.monotonic()
        return rows, error

    def poll(
        self,
        hid_snapshot: Optional[list[dict]] = None,
        *,
        reason: str = "scheduled",
        force_rescan: bool = False,
        force_query: bool = False,
        active_monitor_tasks: int = 0,
    ) -> list[DeviceBattery]:
        """串行执行一轮多品牌轮询，复用事件驱动 HID 缓存并返回排序去重后的设备列表。"""
        with self._poll_lock:
            start_iso = datetime.now().isoformat(timespec="milliseconds")
            t0 = time.perf_counter()
            now_mono = time.monotonic()

            external_snapshot = hid_snapshot is not None
            hid_scanned = False
            scan_reason = "external_snapshot"
            hid_enum_ms = 0.0
            hid_scan_error = None
            self._provider_errors.clear()

            if hid_snapshot is None:
                need_scan, scan_reason = self._should_rescan_hid(now_mono, force_rescan, reason)
                if need_scan:
                    te0 = time.perf_counter()
                    hid_snapshot, hid_scan_error = self._scan_hid()
                    hid_enum_ms = round((time.perf_counter() - te0) * 1000.0, 2)
                    hid_scanned = True
                    self._total_full_scans += 1
                else:
                    hid_snapshot = list(self._cached_hid_snapshot or [])

            def _prepare_hid_groups(snap: list[dict]):
                clean = [row for row in snap if not is_virtual_hid_device(row)]
                grps = hid_physical_groups(clean)
                by_vp: dict[tuple[int, int], list[tuple[int, int, str]]] = {}
                by_path = {}
                for k, rows in grps.items():
                    by_vp.setdefault(k[:2], []).append(k)
                    by_path.update((row["path"], k) for row in rows)
                return clean, grps, by_vp, by_path

            hid_snapshot, groups, groups_by_vp, groups_by_path = _prepare_hid_groups(hid_snapshot)
            self._last_hid_count = len(hid_snapshot)
            self._last_poll_ts = time.time()
            raw_devices: list[DeviceBattery] = []

            round_timeouts = 0
            round_retries = 0
            round_io_error = False
            round_healed_rescan = False
            round_skipped_backoff = False

            # 先查专用与蓝牙适配器，再按已认领的物理设备运行通用 HID / XInput 兜底适配器。
            dedicated_providers = [p for p in self.providers if p.name != "standard_hid"]
            fallback_providers = [p for p in self.providers if p.name == "standard_hid"]

            def _run_dedicated(snap: list[dict], fq: bool):
                nonlocal round_timeouts, round_retries, round_io_error, round_healed_rescan, round_skipped_backoff
                out: list[DeviceBattery] = []
                for provider in dedicated_providers:
                    try:
                        found = self._invoke_provider(provider, snap, fq)
                        if found:
                            out.extend(found)
                        get_stats = getattr(provider, "get_last_query_stats", None)
                        if callable(get_stats):
                            pstats = get_stats() or {}
                            round_timeouts += int(pstats.get("timeouts", 0) or 0)
                            round_retries += int(pstats.get("retries", 0) or 0)
                            if pstats.get("io_error"):
                                round_io_error = True
                            if pstats.get("healed_rescan"):
                                round_healed_rescan = True
                            if pstats.get("skipped_backoff"):
                                round_skipped_backoff = True
                    except Exception as exc:
                        self._provider_errors[provider.name] = f"{type(exc).__name__}: {exc}"
                        _logger.warning("适配器 %s 轮询异常: %s", provider.name, exc)
                        if isinstance(exc, OSError):
                            round_io_error = True
                return out

            raw_devices = _run_dedicated(hid_snapshot, force_query)

            # 同轮无感自愈：若本轮复用了缓存 HID 快照，却发生句柄 I/O 错误、内部自愈切换或已知专用 HID 设备失联/读空，
            # 立即刷新一次全量 HID 快照并重试专用适配器（单轮至多 1 次），杜绝插线充电需手动刷新。
            if not external_snapshot and not hid_scanned:
                reported_now = {d.device_id for d in raw_devices}
                prev_hid_missing = any(
                    prev.connected
                    and prev.provider_name not in ("bluetooth", "standard_hid", "xinput_gamepad")
                    and prev.device_id not in reported_now
                    and not any(aid in reported_now for aid in (getattr(prev, "alt_device_ids", ()) or ()))
                    for prev in self._last_devices
                )
                wired_stale_fail = any(
                    d.connected
                    and (d.stale or not d.online)
                    and (not d.asleep)
                    and (d.charging or "有线" in str(d.connection_mode or "") or "usb" in str(d.connection_mode or "").lower())
                    for d in raw_devices
                )
                if round_io_error or round_healed_rescan or prev_hid_missing or wired_stale_fail:
                    te0 = time.perf_counter()
                    fresh_snap, hid_scan_error = self._scan_hid()
                    hid_enum_ms = round(hid_enum_ms + (time.perf_counter() - te0) * 1000.0, 2)
                    hid_scanned = True
                    scan_reason = "self_heal_rescan"
                    self._total_full_scans += 1
                    hid_snapshot, groups, groups_by_vp, groups_by_path = _prepare_hid_groups(fresh_snap)
                    self._last_hid_count = len(hid_snapshot)
                    # 若仅是 VGN 自身已完成定向自愈且已在线，只需同步刷新缓存快照无需重复查硬件；
                    # 若有未解决的失联/I/O错误/有线读空，则立即基于新快照再查一次。
                    if prev_hid_missing or wired_stale_fail or (round_io_error and not round_healed_rescan):
                        self._provider_errors.clear()
                        raw_devices = _run_dedicated(hid_snapshot, True)

            assigned = {}
            for dev in raw_devices:
                if not dev.connected or not dev.vid or not dev.pid:
                    continue
                key = groups_by_path.get(dev.hid_path)
                candidates = groups_by_vp.get((dev.vid, dev.pid), ())
                if key is None and len(candidates) == 1:
                    key = candidates[0]
                if key is not None:
                    assigned[dev.device_id] = key

            reported = {dev.device_id for dev in raw_devices}
            disconnected = set().union(*(getattr(p, "disconnected_device_ids", ()) for p in dedicated_providers))
            for prev in self._last_devices:
                if not prev.connected or prev.device_id in reported or prev.provider_name in ("standard_hid", "xinput_gamepad"):
                    continue
                key = self._device_hid_groups.get(prev.device_id)
                bluetooth_error = prev.provider_name == "bluetooth" and "bluetooth" in self._provider_errors
                if (key not in groups and not bluetooth_error) or prev.device_id in disconnected:
                    continue
                if key in groups:
                    assigned[prev.device_id] = key
                if prev.support_status == STATUS_UNSUPPORTED:
                    raw_devices.append(replace(
                        prev, online=True, asleep=False, percent=None, sub_batteries=None,
                        charging=False, full=False, voltage_mv=None, stale=False,
                        status_detail="暂不支持读取电量", from_cache=False,
                    ))
                else:
                    cached = self._last_valid_readings.get(prev.device_id)
                    base_prev = cached if (cached is not None and cached.percent is not None) else prev
                    can_retain_cached = (
                        not hid_scan_error
                        and prev.provider_name not in self._provider_errors
                        and base_prev.percent is not None
                    )
                    if can_retain_cached:
                        is_sleep_keep = bool(prev.asleep)
                        raw_devices.append(make_cached_device(
                            base_prev,
                            connected=True,
                            online=False,
                            asleep=is_sleep_keep,
                            connection_mode=prev.connection_mode,
                            status_detail="休眠中" if is_sleep_keep else "读取失败",
                            stale=True,
                            failure_reason="device_asleep" if is_sleep_keep else "read_failed",
                            preserve_charging=True,
                        ))
                    else:
                        raw_devices.append(replace(
                            prev, online=False, asleep=False, percent=None, sub_batteries=None,
                            charging=False, full=False, voltage_mv=None, stale=True,
                            status_detail="读取失败", from_cache=False,
                            diagnostic={"failure_reason": "read_failed"},
                        ))
            self._device_hid_groups = assigned
            claimed_snapshot = set(assigned.values())
            bt_found = [d for d in raw_devices if d.provider_name == "bluetooth" and d.connected]
            for provider in fallback_providers:
                try:
                    found = self._invoke_provider(
                        provider,
                        hid_snapshot,
                        force_query,
                        exclude_groups=claimed_snapshot,
                        bluetooth_devices=bt_found,
                    )
                    if found:
                        raw_devices.extend(found)
                except Exception as exc:
                    self._provider_errors[provider.name] = f"{type(exc).__name__}: {exc}"
                    _logger.warning("适配器 %s 轮询异常: %s", provider.name, exc)
                    if isinstance(exc, OSError):
                        round_io_error = True

            if round_io_error:
                with self._hid_dirty_lock:
                    if not self._hid_dirty_reason:
                        self._hid_dirty_reason = "io_error_recovery"

            # 融合用户已确认绑定的手动识别规则（仅在线时呈现，不重复已自动识别设备）
            if self._manual_rules:
                manual_found = self._poll_manual_rules(hid_snapshot, groups, raw_devices)
                if manual_found:
                    raw_devices.extend(manual_found)

            # 按 device_id 智能去重（同通道多接口保留在线/充电的读数）
            dedup: dict[str, DeviceBattery] = {}
            for dev in raw_devices:
                dev = sanitize_device_reading(dev)
                prev = dedup.get(dev.device_id)
                if prev is None or _device_score(dev) > _device_score(prev):
                    dedup[dev.device_id] = dev

            # 双模/三模合卡：同一款外设同时连接 2.4G/无线 与 USB 有线充电时自动合并为单卡
            merged_list = self._merge_dual_mode_devices(list(dedup.values()))

            # 休眠前最后有效电量持久保留：接收器仍在且仅外设进入硬件休眠时继续保留上次有效电量；真拔出立即清理
            self._apply_sleep_battery_retention(merged_list)

            # 单一权威充电状态机：统一仲裁明确报文与静置超时/空包，防止充电态被低优先级旧快照或超时默认值覆盖
            poll_now_ts = time.time()
            self._apply_charging_state_machine(merged_list, now_ts=poll_now_ts)

            # 排序：已真机验证优先 -> 在线优先 -> 名称稳定排序
            ordered = sorted(
                merged_list,
                key=lambda d: (
                    0 if d.support_status == STATUS_VERIFIED else 1,
                    0 if (d.online and not d.stale) else (1 if d.asleep else 2),
                    d.brand.lower(),
                    d.name.lower(),
                ),
            )
            self._poll_seq += 1
            self._enrich_device_diagnostics(ordered, poll_now_ts=poll_now_ts, reason=reason)
            previous_ids = {d.device_id for d in self._last_devices}
            current_ids = {d.device_id for d in ordered}
            self._last_devices = ordered

            duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            end_iso = datetime.now().isoformat(timespec="milliseconds")
            self._total_polls += 1
            self._total_timeouts += round_timeouts
            self._total_retries += round_retries

            record: dict[str, Any] = {
                "poll_seq": self._poll_seq,
                "start_time": start_iso,
                "end_time": end_iso,
                "duration_ms": duration_ms,
                "reason": reason,
                "hid_scanned": hid_scanned,
                "scan_reason": scan_reason,
                "hid_enum_ms": hid_enum_ms,
                "ok": not self._provider_errors and not round_io_error and not hid_scan_error,
                "timeouts": round_timeouts,
                "retries": round_retries,
                "skipped_backoff": round_skipped_backoff,
                "device_count": len(ordered),
                "active_monitor_tasks": int(active_monitor_tasks),
                "hid_interface_count": len(hid_snapshot),
                "hid_unclaimed_groups": len(groups) - len(claimed_snapshot),
                "device_added": len(current_ids - previous_ids),
                "device_removed": len(previous_ids - current_ids),
                "battery_read_failures": sum(
                    d.connected and d.stale and not d.asleep and d.support_status != STATUS_UNSUPPORTED
                    for d in ordered
                ),
            }
            if hid_scan_error:
                record["hid_scan_error"] = hid_scan_error
            if self._provider_errors:
                record["provider_errors"] = dict(self._provider_errors)
            added_ids = sorted(current_ids - previous_ids)
            removed_ids = sorted(previous_ids - current_ids)
            if added_ids or removed_ids:
                _logger.info(
                    "设备列表变更 reason=%s added=%s removed=%s total=%d",
                    reason, added_ids, removed_ids, len(ordered),
                )
            if record["battery_read_failures"]:
                _logger.debug(
                    "本轮存在 %d 台设备电量读取失败（已保留连接状态） reason=%s",
                    record["battery_read_failures"], reason,
                )
            self._poll_history.append(record)
            self._append_debug_log(record)

            return ordered

    def _merge_dual_mode_devices(self, devices: list[DeviceBattery]) -> list[DeviceBattery]:
        """将同一款双模/三模外设同时在线的有线与无线通道合并为单张卡片，并维护跨通道偏好映射。"""
        groups: dict[tuple[str, str, str], list[DeviceBattery]] = {}
        passthrough: list[DeviceBattery] = []
        for dev in devices:
            key = _dual_mode_identity_key(dev) if dev.connected else None
            if key is None:
                passthrough.append(dev)
            else:
                groups.setdefault(key, []).append(dev)

        merged_out: list[DeviceBattery] = list(passthrough)
        for items in groups.values():
            wired_items = [d for d in items if _transport_bucket(d) == "wired"]
            wireless_items = [d for d in items if _transport_bucket(d) == "wireless"]
            other_items = [d for d in items if _transport_bucket(d) == "other"]
            if not wired_items or not wireless_items:
                merged_out.extend(items)
                continue

            # 优先将 2.4G 通道排在蓝牙前作为主 ID；有线按读数评分降序配对
            wired_items.sort(key=_device_score, reverse=True)
            wireless_items.sort(
                key=lambda d: (
                    1 if "2.4" in (d.connection_mode or "").lower() else 0,
                    _device_score(d),
                ),
                reverse=True,
            )
            pair_count = min(len(wired_items), len(wireless_items))
            for i in range(pair_count):
                w_dev = wired_items[i]
                r_dev = wireless_items[i]
                combined = _merge_dual_mode_pair(w_dev, r_dev)
                all_ids = {combined.device_id, *combined.alt_device_ids}
                for did in all_ids:
                    self._dual_mode_peers.setdefault(did, set()).update(all_ids - {did})
                merged_out.append(combined)
            merged_out.extend(wired_items[pair_count:])
            merged_out.extend(wireless_items[pair_count:])
            merged_out.extend(other_items)

        # 为历史曾合卡但当前单模在线的设备补全 alt_device_ids，确保配置与自定义头像跨模式无缝继承
        for idx, dev in enumerate(merged_out):
            known_peers = self._dual_mode_peers.get(dev.device_id)
            if known_peers:
                merged_alts = tuple(sorted((set(dev.alt_device_ids) | known_peers) - {dev.device_id}))
                if merged_alts != dev.alt_device_ids:
                    merged_out[idx] = replace(dev, alt_device_ids=merged_alts)
        return merged_out

    def _apply_sleep_battery_retention(self, devices: list[DeviceBattery]) -> None:
        """保留已连接休眠设备的休眠前最后有效电量，设备真正拔出断连时立即清除缓存。"""
        connected_ids: set[str] = set()
        for idx, dev in enumerate(devices):
            if not dev.connected:
                continue
            connected_ids.add(dev.device_id)
            connected_ids.update(dev.alt_device_ids)

            if dev.online and not dev.stale and (dev.percent is not None or dev.sub_batteries is not None):
                self._last_valid_readings[dev.device_id] = dev
                for aid in dev.alt_device_ids:
                    self._last_valid_readings[aid] = dev
            elif (dev.asleep or dev.stale or not dev.online) and dev.percent is None:
                cached = self._last_valid_readings.get(dev.device_id)
                if cached is None:
                    for aid in dev.alt_device_ids:
                        cached = self._last_valid_readings.get(aid)
                        if cached is not None:
                            break
                if cached is not None and cached.percent is not None:
                    last_ok = cached.last_success_ts or cached.timestamp
                    devices[idx] = replace(
                        dev,
                        percent=cached.percent,
                        voltage_mv=cached.voltage_mv if dev.voltage_mv is None else dev.voltage_mv,
                        last_success_ts=last_ok,
                        timestamp=last_ok,
                        from_cache=True,
                        stale=True,
                        charging=bool(dev.charging or cached.charging),
                        full=bool(dev.full or cached.full),
                    )

        # 物理拔出或彻底断连的设备立即清理保留缓存，绝不残留幽灵电量
        for stale_id in list(self._last_valid_readings.keys()):
            if stale_id not in connected_ids:
                del self._last_valid_readings[stale_id]

    def _apply_charging_state_machine(
        self,
        devices: list[DeviceBattery],
        *,
        now_ts: float,
    ) -> None:
        """全设备单一权威充电状态机（在去重、双模合卡与电量保留后统一裁决）。

        规则：
        1. 明确收到设备有效报文 charging=True / full=True -> 立即进入充电/已充满态。
        2. 静置超时 / 空包 / 休眠退避 / 有线挂载但无应答（explicit_signal is None）：
           - 若此前有线挂载且此刻已拔线（wired_mounted 由 True -> False），立即退出充电态；
           - 否则若此前处于充电/充满态（无论有线仍挂载还是无线外接充电），保持原充电态并置位 charging_held=True。
        3. 明确收到非充电报文（explicit_signal is False）：
           - 若未挂载有线接口（已拔线或纯无线外设），立即退出充电态；
           - 若有线接口仍挂载，需连续 2 轮明确非充电报文才退出充电态，防止单帧瞬时抖动误翻转。
        """
        connected_ids: set[str] = set()
        for idx, dev in enumerate(devices):
            if not dev.connected:
                continue
            all_ids = (dev.device_id, *tuple(dev.alt_device_ids or ()))
            connected_ids.update(all_ids)

            prev: Optional[_ChargingAuthorityState] = None
            for cid in all_ids:
                prev = self._charging_state.get(cid)
                if prev is not None:
                    break

            diag = dict(dev.diagnostic) if isinstance(dev.diagnostic, dict) else {}
            wired_mounted = is_wired_interface_mounted(dev)
            if "explicit_charging_signal" in diag:
                explicit_signal: Optional[bool] = diag["explicit_charging_signal"]
            elif is_authoritative_battery_sample(dev):
                explicit_signal = bool(dev.charging or dev.full)
            else:
                explicit_signal = None

            was_charging_or_full = bool(prev is not None and (prev.charging or prev.full))
            wired_mode = str(
                diag.get("wired_connection_mode")
                or (dev.connection_mode if is_wired_connection_mode(dev.connection_mode) else "")
                or (prev.wired_connection_mode if prev is not None else "")
            )

            held = False
            hold_reason = ""
            non_chg_count = 0
            last_explicit_ts = prev.last_explicit_ts if prev is not None else 0.0

            if explicit_signal is True:
                new_full = bool(dev.full or (dev.charging and dev.percent is not None and int(dev.percent) >= 100))
                new_chg = bool(dev.charging)
                last_explicit_ts = float(now_ts)
            elif explicit_signal is False:
                last_explicit_ts = float(now_ts)
                if was_charging_or_full and wired_mounted and prev is not None:
                    next_cnt = prev.non_charging_confirm_count + 1
                    if next_cnt >= 2:
                        new_chg = False
                        new_full = False
                        non_chg_count = 0
                    else:
                        new_chg = bool(prev.charging)
                        new_full = bool(prev.full)
                        held = True
                        hold_reason = "awaiting_non_charging_confirm"
                        non_chg_count = next_cnt
                else:
                    new_chg = False
                    new_full = False
            else:
                if was_charging_or_full and prev is not None:
                    if prev.wired_mounted and not wired_mounted:
                        # 明确拔线（有线接口离线）：立即退出充电态
                        new_chg = False
                        new_full = False
                    else:
                        new_chg = bool(prev.charging)
                        new_full = bool(prev.full)
                        held = True
                        hold_reason = "wired_idle_timeout" if wired_mounted else "wireless_idle_timeout"
                        non_chg_count = prev.non_charging_confirm_count
                elif prev is None and (dev.charging or dev.full) and wired_mounted:
                    # 首次观测即有线挂载且适配器报告来自缓存的充电态
                    new_full = bool(dev.full or (dev.charging and dev.percent is not None and int(dev.percent) >= 100))
                    new_chg = bool(dev.charging)
                    held = True
                    hold_reason = "wired_idle_timeout"
                else:
                    new_chg = False
                    new_full = False

            diag["wired_mounted"] = wired_mounted
            diag["charging_held"] = held
            diag["charging_hold_reason"] = hold_reason
            diag["charging_authority_state"] = "full" if new_full else ("charging" if new_chg else "discharging")

            next_asleep = False if held else bool(dev.asleep)
            next_mode = dev.connection_mode
            next_detail = dev.status_detail
            if held:
                if wired_mounted and not is_wired_connection_mode(next_mode):
                    next_mode = wired_mode or "有线"
                if next_detail == "休眠中":
                    next_detail = ""

            updated = replace(
                dev,
                charging=new_chg,
                full=new_full,
                asleep=next_asleep,
                connection_mode=next_mode,
                status_detail=next_detail,
                diagnostic=diag,
            )
            devices[idx] = updated

            next_state = _ChargingAuthorityState(
                charging=new_chg,
                full=new_full,
                wired_mounted=wired_mounted,
                wired_connection_mode=wired_mode if wired_mounted else "",
                last_explicit_ts=last_explicit_ts,
                non_charging_confirm_count=non_chg_count,
            )
            for cid in all_ids:
                self._charging_state[cid] = next_state

        for stale_id in list(self._charging_state.keys()):
            if stale_id not in connected_ids:
                del self._charging_state[stale_id]

    def _enrich_device_diagnostics(
        self,
        devices: list[DeviceBattery],
        *,
        poll_now_ts: float,
        reason: str,
    ) -> None:
        """为每台设备补齐统一充电变化、跳变与真实采样诊断记录，并清理已拔出设备历史。"""
        present_ids = {d.device_id for d in devices}
        for old_id in list(self._device_history.keys()):
            if old_id not in present_ids:
                del self._device_history[old_id]

        for d in devices:
            prev = self._device_history.get(d.device_id)
            existing = dict(d.diagnostic) if isinstance(d.diagnostic, dict) else {}

            prev_chg = existing.get("previous_charging_state", prev["charging"] if prev else None)
            prev_pct = existing.get("previous_raw_percent", prev["percent"] if prev else None)
            prev_mv = existing.get("previous_voltage_mv", prev["voltage_mv"] if prev else None)

            cur_chg = bool(d.charging)
            cur_pct = d.percent
            cur_mv = d.voltage_mv
            last_ok = d.last_success_ts if d.last_success_ts is not None else (prev["last_success_ts"] if prev else None)
            delta = existing.get("percentage_delta")
            if delta is None and cur_pct is not None and prev_pct is not None:
                delta = int(cur_pct) - int(prev_pct)

            chg_trans = existing.get("charging_transition")
            if not chg_trans:
                if prev_chg is None or bool(prev_chg) == cur_chg or not d.online or d.stale:
                    chg_trans = "none"
                elif cur_chg:
                    chg_trans = "started_charging"
                else:
                    chg_trans = "stopped_charging"

            anomaly = bool(existing.get("anomaly_detected", False))
            if not anomaly and d.online and not d.stale and delta is not None:
                if abs(int(delta)) >= 15 or ((not cur_chg) and (not bool(prev_chg)) and int(delta) >= 10):
                    anomaly = True

            src_if = existing.get("source_interface") or (
                f"{d.connection_mode}({d.vid:04X}:{d.pid:04X})"
                if (d.vid and d.pid)
                else d.connection_mode
            )
            diag: dict[str, Any] = {
                "charging_state": cur_chg,
                "previous_charging_state": prev_chg,
                "raw_percent": existing.get("raw_percent", cur_pct),
                "previous_raw_percent": prev_pct,
                "voltage_mv": cur_mv,
                "previous_voltage_mv": prev_mv,
                "last_success_ts": last_ok,
                "current_sample_ts": existing.get("current_sample_ts", poll_now_ts),
                "percentage_delta": delta,
                "charging_transition": chg_trans,
                "source_interface": src_if,
                "report_length": existing.get("report_length"),
                "from_cache": bool(d.from_cache),
                "read_duration_ms": existing.get("read_duration_ms"),
                "anomaly_detected": anomaly,
            }
            for extra_key in (
                "raw_charging_flag",
                "anomaly_resolution",
                "confirmation_reads",
                "raw_frame_hex",
                "interface_switched",
                "failure_reason",
                "charging_held",
                "charging_hold_reason",
                "wired_mounted",
                "charging_authority_state",
                "dual_mode_merged",
                "merged_device_ids",
                "merged_transports",
                "wired_connection_mode",
                "wired_explicit",
                "wireless_explicit",
                "explicit_charging_signal",
            ):
                if extra_key in existing:
                    diag[extra_key] = existing[extra_key]
            d.diagnostic = diag

            if chg_trans != "none" or anomaly:
                self._transition_events.append(
                    {
                        "event_time": datetime.fromtimestamp(poll_now_ts).isoformat(timespec="milliseconds"),
                        "poll_seq": self._poll_seq,
                        "reason": reason,
                        "device_id": d.device_id,
                        "brand": d.brand,
                        "name": d.name,
                        "charging_transition": chg_trans,
                        "anomaly_detected": anomaly,
                        "diagnostic": dict(diag),
                    }
                )

            if d.online and not d.stale and not d.from_cache and last_ok is not None:
                self._device_history[d.device_id] = {
                    "charging": cur_chg,
                    "percent": cur_pct,
                    "voltage_mv": cur_mv,
                    "last_success_ts": last_ok or poll_now_ts,
                }

    def record_tray_sync(
        self,
        device_id: Optional[str],
        *,
        percent: Optional[int],
        charging: bool,
        connected: bool,
        stale: bool = False,
        updated_ts: Optional[float] = None,
    ) -> None:
        """记录系统托盘完成图标同步的时间与状态，供充电延迟诊断核验。"""
        with self._poll_lock:
            now_ts = time.time() if updated_ts is None else float(updated_ts)
            latency_ms = round(max(0.0, (now_ts - self._last_poll_ts) * 1000.0), 2) if self._last_poll_ts > 0 else 0.0
            self._last_tray_sync = {
                "device_id": device_id or "",
                "percent": percent,
                "charging": bool(charging),
                "connected": bool(connected),
                "stale": bool(stale),
                "tray_updated_ts": now_ts,
                "tray_sync_latency_ms": latency_ms,
            }

    def get_poll_seq(self) -> int:
        with self._poll_lock:
            return self._poll_seq

    def get_last_devices(self) -> list[DeviceBattery]:
        with self._poll_lock:
            return list(self._last_devices)

    def get_poll_diagnostics(self) -> dict[str, Any]:
        """返回轻量级本地轮询、充电切换与 HID 通信诊断汇总。"""
        with self._poll_lock:
            records = list(self._poll_history)
            durations = [float(r["duration_ms"]) for r in records]
            return {
                "total_polls": self._total_polls,
                "total_full_hid_scans": self._total_full_scans,
                "total_timeouts": self._total_timeouts,
                "total_retries": self._total_retries,
                "debug_logging_enabled": self._debug_logging,
                "avg_poll_ms": round(sum(durations) / len(durations), 2) if durations else 0.0,
                "max_poll_ms": round(max(durations), 2) if durations else 0.0,
                "recent_polls": records[-20:],
                "battery_transitions": list(self._transition_events)[-20:],
                "last_tray_sync": dict(self._last_tray_sync),
            }

    def stop(self, *, non_blocking: bool = False) -> None:
        if non_blocking:
            acquired = self._poll_lock.acquire(blocking=False)
            if not acquired:
                return
            try:
                for provider in self.providers:
                    try:
                        provider.stop()
                    except Exception:
                        pass
            finally:
                self._poll_lock.release()
            return
        with self._poll_lock:
            for provider in self.providers:
                try:
                    provider.stop()
                except Exception:
                    pass

    @staticmethod
    def _normalize_manual_kind(kind: str) -> str:
        k = (kind or "other").strip().lower()
        if k in ("mouse", "keyboard", "headset", "earbuds", "gamepad", "speaker"):
            return k
        return "other"

    @staticmethod
    def _build_candidate_fingerprint(
        *,
        source: str,
        name: str,
        brand: str,
        connection_mode: str,
        vid: Optional[int],
        pid: Optional[int],
        rows: Optional[list[dict]] = None,
    ) -> str:
        """生成面向社区适配的脱敏设备指纹 JSON（绝不包含原始路径、序列号或明文 MAC）。"""
        collections: list[dict[str, Any]] = []
        for item in (rows or ()):
            col = {
                "interface": int(item.get("interface_number", -1)),
                "usage_page": f"0x{int(item.get('usage_page', 0)):04X}",
                "usage": f"0x{int(item.get('usage', 0)):04X}",
            }
            if col not in collections:
                collections.append(col)
        payload = {
            "source": source,
            "name": name,
            "brand": brand,
            "connection_mode": connection_mode,
            "vid": f"0x{int(vid):04X}" if vid else "",
            "pid": f"0x{int(pid):04X}" if pid is not None else "",
            "collections": collections,
        }
        return json.dumps(redact_diagnostics_data(payload), ensure_ascii=False, indent=2)

    def _poll_manual_rules(
        self,
        hid_snapshot: list[dict],
        groups: dict[tuple[int, int, str], list[dict]],
        existing_devices: list[DeviceBattery],
    ) -> list[DeviceBattery]:
        """按已持久化的手动绑定规则匹配在线设备，仅执行纯只读电量探测。"""
        out: list[DeviceBattery] = []
        now_ts = time.time()
        existing_ids = {d.device_id for d in existing_devices}
        existing_groups = set(self._device_hid_groups.values())
        bt_all: Optional[list[DeviceBattery]] = None
        xinput_all: Optional[list[DeviceBattery]] = None

        for rule in self._manual_rules:
            rule_id = str(rule.get("rule_id") or "")
            source = str(rule.get("source") or "")
            kind = self._normalize_manual_kind(str(rule.get("kind") or "other"))
            custom_name = str(rule.get("name") or rule.get("raw_name") or "未命名外设").strip()
            brand = str(rule.get("brand") or "Wireless").strip()
            conn_mode = str(rule.get("connection_mode") or "2.4G").strip()
            vid = rule.get("vid")
            pid = rule.get("pid")
            ident = str(rule.get("identity") or "").strip().lower()

            if source == "hid":
                matched_key = None
                matched_rows: list[dict] = []
                for gkey, grows in groups.items():
                    gvid, gpid, gdig = gkey
                    if ident and gdig == ident and (vid is None or gvid == vid) and (pid is None or gpid == pid):
                        matched_key, matched_rows = gkey, grows
                        break
                if matched_key is None and vid is not None and pid is not None:
                    cands = [(k, v) for k, v in groups.items() if k[0] == vid and k[1] == pid]
                    if len(cands) == 1:
                        matched_key, matched_rows = cands[0]
                if matched_key is None:
                    continue
                if matched_key in existing_groups or rule_id in existing_ids:
                    continue
                supported, pct, mpath = probe_standard_hid_group_battery(matched_rows)
                has_pct = pct is not None
                out.append(DeviceBattery(
                    device_id=rule_id,
                    name=custom_name,
                    brand=brand,
                    kind=kind,
                    connection_mode=conn_mode,
                    vid=matched_key[0],
                    pid=matched_key[1],
                    connected=True,
                    online=True if (has_pct or not supported) else False,
                    asleep=False,
                    percent=pct,
                    charging=False,
                    support_status=STATUS_PROTOCOL if supported else STATUS_UNSUPPORTED,
                    status_detail="" if has_pct else ("读取失败" if supported else "暂不支持读取电量"),
                    provider_name="manual_binding",
                    raw_name=str(rule.get("raw_name") or custom_name),
                    timestamp=now_ts,
                    last_success_ts=now_ts if has_pct else None,
                    from_cache=False,
                    stale=bool(supported and not has_pct),
                    hid_path=mpath,
                ))
            elif source == "bluetooth":
                if bt_all is None:
                    try:
                        bt_all = query_windows_bluetooth_pnp_batteries(provider_name="bluetooth", include_unsupported=True)
                    except Exception:
                        bt_all = []
                target_bt_id = f"bt:{ident}" if ident else rule_id
                if target_bt_id in existing_ids or rule_id in existing_ids:
                    continue
                matched_bt = next((d for d in bt_all if d.device_id.lower() == target_bt_id), None)
                if matched_bt is None:
                    continue
                has_pct = matched_bt.percent is not None
                out.append(DeviceBattery(
                    device_id=rule_id,
                    name=custom_name or matched_bt.name,
                    brand=brand or matched_bt.brand,
                    kind=kind,
                    connection_mode="蓝牙",
                    connected=True,
                    online=True,
                    asleep=False,
                    percent=matched_bt.percent,
                    charging=matched_bt.charging,
                    support_status=STATUS_PROTOCOL if has_pct else STATUS_UNSUPPORTED,
                    status_detail="Windows 蓝牙电量服务" if has_pct else "暂不支持读取电量",
                    provider_name="manual_binding",
                    raw_name=str(rule.get("raw_name") or matched_bt.name),
                    timestamp=now_ts,
                    last_success_ts=now_ts if has_pct else None,
                    from_cache=False,
                    stale=False,
                ))
            elif source == "xinput":
                if xinput_all is None:
                    try:
                        xinput_all = XInputGamepadProvider().poll(hid_snapshot, include_wired=True)
                    except Exception:
                        xinput_all = []
                target_xi_id = f"xinput:{ident}" if ident else rule_id
                if target_xi_id in existing_ids or rule_id in existing_ids:
                    continue
                matched_xi = next((d for d in xinput_all if d.device_id == target_xi_id), None)
                if matched_xi is None:
                    continue
                has_pct = matched_xi.percent is not None
                out.append(DeviceBattery(
                    device_id=rule_id,
                    name=custom_name or matched_xi.name,
                    brand=brand or matched_xi.brand,
                    kind=kind,
                    connection_mode=matched_xi.connection_mode,
                    vid=matched_xi.vid,
                    pid=matched_xi.pid,
                    connected=True,
                    online=True,
                    asleep=False,
                    percent=matched_xi.percent,
                    charging=False,
                    support_status=STATUS_PROTOCOL if has_pct else STATUS_UNSUPPORTED,
                    status_detail=matched_xi.status_detail,
                    provider_name="manual_binding",
                    raw_name=str(rule.get("raw_name") or matched_xi.name),
                    timestamp=now_ts,
                    last_success_ts=now_ts if has_pct else None,
                    from_cache=False,
                    stale=False,
                    hid_path=matched_xi.hid_path,
                ))
        return out

    def scan_manual_candidates(self, hid_snapshot: Optional[list[dict]] = None) -> list[dict[str, Any]]:
        """绕过缓存执行一次后台深度只读枚举，返回当前在线且尚未出现在主列表中的真实物理外设候选。"""
        with self._poll_lock:
            if hid_snapshot is None:
                devices = self.poll(reason="manual_scan", force_rescan=True, force_query=True)
                snapshot = list(self._cached_hid_snapshot or [])
            else:
                devices = self.poll(hid_snapshot, reason="manual_scan", force_query=True)
                snapshot = list(hid_snapshot)

            snapshot = [row for row in snapshot if not is_virtual_hid_device(row)]
            groups = hid_physical_groups(snapshot)
            claimed_groups = set(self._device_hid_groups.values())
            existing_ids = {d.device_id.lower() for d in devices if d.connected}
            existing_manual_ids = {str(r.get("rule_id") or "").lower() for r in self._manual_rules}

            candidates: list[dict[str, Any]] = []
            seen_cids: set[str] = set()

            # 1. Windows 在线蓝牙外设（尚未出现在主列表中）
            bt_all: list[DeviceBattery] = []
            try:
                bt_all = query_windows_bluetooth_pnp_batteries(provider_name="bluetooth", include_unsupported=True)
            except Exception as exc:
                _logger.warning("手动识别枚举蓝牙设备失败: %s", exc)
            for bdev in bt_all:
                if not bdev.connected or bdev.device_id.lower() in existing_ids:
                    continue
                mac = bdev.device_id.split(":", 1)[-1].lower()
                rule_id = f"manual:bt:{mac}"
                if rule_id in existing_manual_ids or rule_id in seen_cids:
                    continue
                seen_cids.add(rule_id)
                candidates.append({
                    "candidate_id": rule_id,
                    "source": "bluetooth",
                    "name": bdev.name,
                    "raw_name": bdev.raw_name or bdev.name,
                    "brand": bdev.brand,
                    "suggested_kind": bdev.kind,
                    "connection_mode": "蓝牙",
                    "vid": None,
                    "pid": None,
                    "vid_pid_text": "蓝牙外设",
                    "identity": mac,
                    "fingerprint": self._build_candidate_fingerprint(
                        source="bluetooth",
                        name=bdev.name,
                        brand=bdev.brand,
                        connection_mode="蓝牙",
                        vid=None,
                        pid=None,
                    ),
                })

            # 2. XInput 手柄（含尚未自动入表的有线/未知电量手柄）
            xinput_all: list[DeviceBattery] = []
            try:
                xinput_all = XInputGamepadProvider().poll(
                    snapshot,
                    existing_devices=[*bt_all, *devices],
                    include_wired=True,
                )
            except Exception as exc:
                _logger.warning("手动识别枚举 XInput 手柄失败: %s", exc)
            xinput_claimed_groups = set(claimed_groups)
            for xdev in xinput_all:
                slot = xdev.device_id.split(":", 1)[-1]
                for gkey, grows in groups.items():
                    if any(r.get("path") == xdev.hid_path or is_xinput_hid_row(r) for r in grows):
                        xinput_claimed_groups.add(gkey)
                if xdev.device_id.lower() in existing_ids:
                    continue
                rule_id = f"manual:xinput:{slot}"
                if rule_id in existing_manual_ids or rule_id in seen_cids:
                    continue
                seen_cids.add(rule_id)
                vp_txt = f"{xdev.vid:04X}:{xdev.pid:04X}" if (xdev.vid and xdev.pid is not None) else f"XInput #{int(slot) + 1}"
                candidates.append({
                    "candidate_id": rule_id,
                    "source": "xinput",
                    "name": xdev.name,
                    "raw_name": xdev.raw_name or xdev.name,
                    "brand": xdev.brand,
                    "suggested_kind": "gamepad",
                    "connection_mode": xdev.connection_mode,
                    "vid": xdev.vid,
                    "pid": xdev.pid,
                    "vid_pid_text": vp_txt,
                    "identity": slot,
                    "fingerprint": self._build_candidate_fingerprint(
                        source="xinput",
                        name=xdev.name,
                        brand=xdev.brand,
                        connection_mode=xdev.connection_mode,
                        vid=xdev.vid,
                        pid=xdev.pid,
                    ),
                })

            # 3. 通用 HID 真实物理外设（排除虚拟驱动、已认领物理组与已匹配蓝牙设备）
            std_provider = next((p for p in self.providers if isinstance(p, StandardHidBatteryProvider)), None)
            if std_provider is None:
                std_provider = StandardHidBatteryProvider()
            hid_cands = std_provider.poll(
                snapshot,
                force=True,
                exclude_groups=xinput_claimed_groups,
                bluetooth_devices=bt_all,
                include_unsupported=True,
            )
            groups_by_path = {row["path"]: gkey for gkey, grows in groups.items() for row in grows if row.get("path")}
            for hdev in hid_cands:
                if hdev.provider_name == "xinput_gamepad" or hdev.device_id.lower() in existing_ids:
                    continue
                gkey = groups_by_path.get(hdev.hid_path)
                ident = gkey[2] if gkey else hdev.device_id.split(":")[-1]
                vid = int(hdev.vid or 0)
                pid = int(hdev.pid or 0)
                rule_id = f"manual:hid:{vid:04x}:{pid:04x}:{ident}"
                if rule_id in existing_manual_ids or rule_id in seen_cids:
                    continue
                seen_cids.add(rule_id)
                grows = groups.get(gkey, []) if gkey else []
                sugg_kind = "gamepad" if (
                    hdev.kind == "other"
                    and any(tok in hdev.name.lower() for tok in ("gamepad", "controller", "joystick", "xbox", "dualsense", "dualshock", "手柄"))
                ) else hdev.kind
                candidates.append({
                    "candidate_id": rule_id,
                    "source": "hid",
                    "name": hdev.name,
                    "raw_name": hdev.raw_name or hdev.name,
                    "brand": hdev.brand,
                    "suggested_kind": sugg_kind,
                    "connection_mode": hdev.connection_mode,
                    "vid": vid or None,
                    "pid": pid if vid else None,
                    "vid_pid_text": f"{vid:04X}:{pid:04X}" if vid else "USB HID",
                    "identity": ident,
                    "fingerprint": self._build_candidate_fingerprint(
                        source="hid",
                        name=hdev.name,
                        brand=hdev.brand,
                        connection_mode=hdev.connection_mode,
                        vid=vid or None,
                        pid=pid if vid else None,
                        rows=grows,
                    ),
                })
            return candidates

    def probe_manual_candidate(
        self,
        candidate: dict[str, Any],
        *,
        kind: str = "other",
        custom_name: str = "",
        hid_snapshot: Optional[list[dict]] = None,
    ) -> dict[str, Any]:
        """对用户选中的候选外设执行一次严格只读电量探测，绝不向未知设备发送盲写报文。"""
        with self._poll_lock:
            source = str(candidate.get("source") or "").strip().lower()
            raw_name = str(candidate.get("raw_name") or candidate.get("name") or "未命名外设").strip()
            final_name = (custom_name or "").strip() or str(candidate.get("name") or raw_name).strip()
            brand = str(candidate.get("brand") or "Wireless").strip()
            conn_mode = str(candidate.get("connection_mode") or "2.4G").strip()
            vid = candidate.get("vid")
            pid = candidate.get("pid")
            ident = str(candidate.get("identity") or "").strip().lower()
            rule_id = str(candidate.get("candidate_id") or "").strip()
            if not rule_id:
                rule_id = f"manual:{source}:{ident or 'dev'}"

            battery_found = False
            percent: Optional[int] = None
            provider_hint = ""
            matched_rows: list[dict] = []

            if source == "bluetooth":
                try:
                    bt_all = query_windows_bluetooth_pnp_batteries(provider_name="bluetooth", include_unsupported=True)
                    target = next((d for d in bt_all if d.device_id.lower() == f"bt:{ident}"), None)
                    if target is not None and target.percent is not None:
                        battery_found = True
                        percent = int(target.percent)
                        provider_hint = "bluetooth"
                except Exception as exc:
                    _logger.warning("手动只读探测蓝牙设备失败: %s", exc)
            elif source == "xinput":
                try:
                    snap = list(hid_snapshot if hid_snapshot is not None else (self._cached_hid_snapshot or []))
                    xi_all = XInputGamepadProvider().poll(snap, include_wired=True)
                    target = next((d for d in xi_all if d.device_id == f"xinput:{ident}"), None)
                    if target is not None and target.percent is not None:
                        battery_found = True
                        percent = int(target.percent)
                        provider_hint = "xinput"
                except Exception as exc:
                    _logger.warning("手动只读探测 XInput 手柄失败: %s", exc)
            elif source == "hid":
                if hid_snapshot is None:
                    snap, _err = self._scan_hid()
                else:
                    snap = list(hid_snapshot)
                snap = [row for row in snap if not is_virtual_hid_device(row)]
                groups = hid_physical_groups(snap)
                for gkey, grows in groups.items():
                    if (ident and gkey[2] == ident) or (vid is not None and pid is not None and gkey[0] == vid and gkey[1] == pid):
                        matched_rows = grows
                        break
                if matched_rows:
                    # 1. 标准 USB HID Battery Strength (0x06:0x20) 零写操作只读探测
                    supported, pct, _path = probe_standard_hid_group_battery(matched_rows)
                    if supported and pct is not None:
                        battery_found = True
                        percent = int(pct)
                        provider_hint = "standard_hid"
                    else:
                        # 2. 复用已注册品牌只读适配器安全探测该物理设备切片
                        for provider in self.providers:
                            if provider.name in ("standard_hid", "bluetooth"):
                                continue
                            try:
                                found = self._invoke_provider(provider, matched_rows, True)
                                live = next((d for d in found if d.connected and d.percent is not None), None)
                                if live is not None:
                                    battery_found = True
                                    percent = int(live.percent)
                                    provider_hint = provider.name
                                    break
                            except Exception:
                                continue

            fingerprint = str(candidate.get("fingerprint") or "").strip() or self._build_candidate_fingerprint(
                source=source or "hid",
                name=raw_name,
                brand=brand,
                connection_mode=conn_mode,
                vid=vid,
                pid=pid,
                rows=matched_rows,
            )
            rule = {
                "rule_id": rule_id,
                "source": source or "hid",
                "vid": int(vid) if isinstance(vid, int) and vid > 0 else None,
                "pid": int(pid) if isinstance(pid, int) and pid >= 0 else None,
                "identity": ident,
                "name": final_name,
                "raw_name": raw_name,
                "brand": brand,
                "kind": kind if kind in ("mouse", "keyboard", "headset", "earbuds", "gamepad", "speaker", "other") else "other",
                "connection_mode": conn_mode,
                "battery_detected": battery_found,
                "provider_hint": provider_hint,
            }
            return {
                "ok": True,
                "battery_found": battery_found,
                "percent": percent,
                "provider_hint": provider_hint,
                "rule": rule,
                "fingerprint": fingerprint,
                "message": (
                    f"已识别并读取到实时电量 {percent}%"
                    if battery_found
                    else "暂不支持读取电量"
                ),
            }

    def export_diagnostics(
        self,
        hid_snapshot: Optional[list[dict]] = None,
        active_monitor_tasks: int = 0,
    ) -> dict:
        """生成脱敏设备诊断报告字典（不包含敏感用户路径或序列号原文）。"""
        with self._poll_lock:
            if hid_snapshot is None:
                devices = self.poll(reason="diagnostics", force_rescan=True, force_query=True,
                                    active_monitor_tasks=active_monitor_tasks)
                hid_snapshot = self._cached_hid_snapshot or []
            else:
                devices = self.poll(hid_snapshot, reason="diagnostics", force_query=True,
                                    active_monitor_tasks=active_monitor_tasks)

            # 按 (vid, pid, product_string) 汇总 HID 设备，脱敏路径和序列号
            hid_summary_map: dict[tuple[int, int, str], dict] = {}
            for item in hid_snapshot:
                vid = int(item.get("vendor_id", 0))
                pid = int(item.get("product_id", 0))
                prod = str(item.get("product_string") or "").strip()
                key = (vid, pid, prod)
                entry = hid_summary_map.setdefault(
                    key,
                    {
                        "vid": f"0x{vid:04X}",
                        "pid": f"0x{pid:04X}",
                        "manufacturer": str(item.get("manufacturer_string") or "").strip(),
                        "product": prod,
                        "collections": [],
                    },
                )
                col = {
                    "interface": int(item.get("interface_number", -1)),
                    "usage_page": f"0x{int(item.get('usage_page', 0)):04X}",
                    "usage": f"0x{int(item.get('usage', 0)):04X}",
                }
                if col not in entry["collections"]:
                    entry["collections"].append(col)

            report = {
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "app_version": APP_VERSION,
                "system": {
                    "os": platform.platform(),
                    "python": platform.python_version(),
                },
                "providers": [
                    {
                        "name": p.name,
                        "brand": p.brand,
                        "error": self._provider_errors.get(p.name, ""),
                    }
                    for p in self.providers
                ],
                "detected_devices": [d.to_dict() for d in devices],
                "poll_diagnostics": self.get_poll_diagnostics(),
                "hid_summary_count": len(hid_summary_map),
                "hid_devices": list(hid_summary_map.values()),
                "verification_legend": {
                    STATUS_VERIFIED: "已在本机真实硬件验证",
                    STATUS_PROTOCOL: "协议已实现并通过单元测试，待实机验证",
                    STATUS_UNSUPPORTED: "暂不支持读取真实电量",
                },
            }
            return redact_diagnostics_data(report)
