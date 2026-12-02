"""VGN / VXE / ATK / CompX / MCHOSE / LAMZU / Rapoo 无线鼠标适配器。

核心保护说明：
- VGN Dragonfly F2 Pro Max (0x3554:0xFB3E / 0xFB3D) 直接复用现有已实机验证的
  `vgn_battery.VgnBatteryReader`（17 字节会话协议 0x02 -> 0x03 -> 0x04 -> 0x02），
  绝不改动或破坏已验证的底层通信。
- 额外兼容同属 CompX/Nordic52 族的 VXE / ATK / LAMZU / Zaopin / Scyrox / Dareu，
  以及 MCHOSE (XOR 0xFF Feature Report 0x11) 与雷柏 Rapoo 无线鼠标。
"""

from __future__ import annotations

import time
from typing import Optional

import hid

from vgn_battery import VgnBatteryReader

from .base import (
    BatteryProvider,
    DeviceBattery,
    KIND_MOUSE,
    STATUS_PROTOCOL,
    STATUS_VERIFIED,
    get_hid_report_lengths,
    make_cached_device,
)
from .battery_queries import DEDICATED_COMPX_IDS
from .rapoo_hid import RapooInputReader

# 已知其他 CompX 17 字节鼠标（非主 VGN F2 Pro Max，供扩展识别）
EXTRA_COMPX_MODELS: dict[tuple[int, int], tuple[str, str, bool]] = {
    # (vid, pid): (型号名, 品牌, 是否为有线 PID)
    (0x373B, 0x1031): ("ATK F1 Ultimate", "ATK", False),
    (0x373B, 0x102E): ("ATK F1 Ultimate", "ATK", True),
    (0x373B, 0x11D9): ("ATK A9 Ultimate", "ATK", False),
    (0x373B, 0x11B6): ("ATK A9 Ultimate", "ATK", True),
    (0x373B, 0x104D): ("VXE MAD R", "VXE", False),
    (0x373B, 0x103F): ("VXE MAD R", "VXE", True),
    (0x373B, 0x1040): ("VXE MAD R Major+", "VXE", False),
    (0x373B, 0x104C): ("VXE MAD R Major+", "VXE", True),
    (0x373B, 0x1085): ("VXE R1 SE+ (1K)", "VXE", False),
    (0x3554, 0xF524): ("Zaopin Z2 Mini", "Zaopin", False),
    (0x3554, 0xF526): ("Zaopin Z2 Mini", "Zaopin", True),
    (0x3554, 0xF5F7): ("Scyrox V8", "Scyrox", False),
    (0x3554, 0xF5F6): ("Scyrox V8", "Scyrox", True),
    (0x373E, 0x001E): ("LAMZU Maya / Thorn (4K)", "LAMZU", False),
    (0x373E, 0x001C): ("LAMZU Atlantis Mini 4K", "LAMZU", False),
    (0x373E, 0x0015): ("LAMZU Atlantis OG V2", "LAMZU", False),
}

# MCHOSE 迈从无线鼠标 (参考 MIT: JKWTCN/BatteryMonitor MchoseHidProvider.cpp)
MCHOSE_MODELS: dict[tuple[int, int], str] = {
    (0x3837, 0x4018): "MCHOSE A7 V2 Pro",
    (0x3837, 0x4023): "MCHOSE A7 V2 Pro+",
    (0x3837, 0x4019): "MCHOSE A7 V2 Ultra",
    (0x3837, 0x4021): "MCHOSE A7 V2 Ultra+",
    (0x3837, 0x100A): "MCHOSE A7 V2 (1K Dongle)",
    (0x3837, 0x100B): "MCHOSE A7 V2 (8K Dongle)",
    (0x5253, 0x1020): "MCHOSE L7 / A7 V2 (Dongle)",
}

MCHOSE_LOGICAL_NAMES: dict[int, str] = {
    0x4018: "MCHOSE A7 V2 Pro",
    0x4023: "MCHOSE A7 V2 Pro+",
    0x4019: "MCHOSE A7 V2 Ultra",
    0x4021: "MCHOSE A7 V2 Ultra+",
}

# 雷柏 Rapoo 2.4G 无线鼠标（VID 0x24AE，公开 32 字节命令协议）
RAPOO_MODELS: dict[int, str] = {
    0x412C: "Rapoo VT9 Pro / VT9 Air",
    0x412D: "Rapoo VT9 Pro (Wired)",
    0x4132: "Rapoo VT1 Pro Max / Air Max",
    0x4133: "Rapoo VT1 Pro Max (Wired)",
    0x4126: "Rapoo VT3 Pro Max",
}


def parse_mchose_feature_reply(raw: list[int] | bytes) -> Optional[tuple[int, int, int, bool]]:
    """解析 MCHOSE Feature Report 0x11 回包（XOR 0xFF 编码），返回 (vid, pid, percent, charging)。"""
    if not raw:
        return None
    offset = 1 if raw[0] == 0x11 else 0
    if len(raw) < offset + 12:
        return None
    decoded = [raw[offset + i] ^ 0xFF for i in range(12)]
    if decoded[0] != 0x06:
        return None
    logical_vid = decoded[1] | (decoded[2] << 8)
    logical_pid = decoded[3] | (decoded[4] << 8)
    pct = decoded[10]
    charging = decoded[11] != 0
    if logical_vid == 0 or logical_pid == 0 or not (0 <= pct <= 100):
        return None
    if pct == 0 and not charging:
        return None
    return logical_vid, logical_pid, pct, charging


class VgnCompxProvider(BatteryProvider):
    """主 VGN 适配（直通已验证的 VgnBatteryReader）+ 扩展 CompX / MCHOSE / Rapoo 鼠标。"""

    name = "vgn_compx"
    brand = "VGN"

    def __init__(self) -> None:
        self._vgn_reader = VgnBatteryReader()
        self._rapoo_reader = RapooInputReader()
        self._mchose_cache: dict[str, DeviceBattery] = {}
        self._last_query_stats: dict[str, object] = {}

    def get_last_query_stats(self) -> dict[str, object]:
        return dict(self._last_query_stats)

    def on_device_change(self) -> None:
        self._vgn_reader.reset_backoff_for_reconnect()
        self._mchose_cache.clear()
        self._rapoo_reader.close()

    def on_power_resume(self) -> None:
        self.on_device_change()

    def stop(self) -> None:
        self._rapoo_reader.close()

    def _poll_primary_vgn(self, hid_snapshot: list[dict], force: bool = False) -> list[DeviceBattery]:
        candidates = [entry for entry in hid_snapshot
                      if (entry.get("vendor_id"), entry.get("product_id")) not in DEDICATED_COMPX_IDS]
        readings = self._vgn_reader.read_all(hid_snapshot=candidates, force=force)
        self._last_query_stats = self._vgn_reader.get_last_query_stats()
        if not readings:
            self._last_query_stats = {}
            return []

        results: list[DeviceBattery] = []
        seen_vp_ids: dict[str, int] = {}
        for r in readings:
            if not r.connected:
                continue
            # 严格使用本次实际选中的 HID 设备自身 VID / PID，杜绝从快照列表盲取首个匹配项
            matched_vid = int(r.vid or 0x3554)
            matched_pid = int(r.pid or 0xFB3E)

            brand = "VGN"
            if (matched_vid, matched_pid) in EXTRA_COMPX_MODELS:
                _, brand, _ = EXTRA_COMPX_MODELS[(matched_vid, matched_pid)]
            elif "VXE" in r.device_name.upper():
                brand = "VXE"
            elif "ATK" in r.device_name.upper():
                brand = "ATK"

            # 仅 3554:FB3E / 3554:FB3D 标记为已实机验证，其余诚实标记为协议已实现待实测
            support_status = (
                STATUS_VERIFIED
                if (matched_vid == 0x3554 and matched_pid in (0xFB3E, 0xFB3D))
                else STATUS_PROTOCOL
            )

            base_id = f"vgn:{matched_vid:04x}:{matched_pid:04x}"
            cnt = seen_vp_ids.get(base_id, 0)
            seen_vp_ids[base_id] = cnt + 1
            device_id = base_id if cnt == 0 else f"{base_id}:{r.instance_key or cnt}"

            is_full = bool(r.online and r.charging and r.percent is not None and r.percent >= 100)
            detail = r.status_detail or ("" if r.online else ("休眠中" if r.asleep else "读取失败"))
            results.append(
                DeviceBattery(
                    device_id=device_id,
                    name=r.device_name.replace("DragonFly", "Dragonfly"),
                    brand=brand,
                    kind=KIND_MOUSE,
                    connection_mode=r.connection_mode,
                    vid=matched_vid,
                    pid=matched_pid,
                    connected=True,
                    online=r.online,
                    asleep=r.asleep,
                    percent=r.percent,
                    charging=r.charging and not is_full,
                    full=is_full,
                    voltage_mv=r.voltage_mv,
                    support_status=support_status,
                    status_detail=detail,
                    provider_name=self.name,
                    timestamp=r.timestamp or time.time(),
                    last_success_ts=r.last_success_ts,
                    from_cache=r.from_cache,
                    stale=r.stale,
                    diagnostic=r.diagnostic,
                )
            )
        return results

    def _poll_mchose(self, hid_snapshot: list[dict]) -> list[DeviceBattery]:
        results: list[DeviceBattery] = []
        grouped: dict[tuple[int, int], list[dict]] = {}
        for d in hid_snapshot:
            vid = int(d.get("vendor_id", 0))
            pid = int(d.get("product_id", 0))
            if (vid, pid) not in MCHOSE_MODELS or not d.get("path"):
                continue
            if d.get("usage_page", 0) < 0xFF00:
                continue
            if d.get("interface_number") not in (-1, 2) and d.get("usage_page") not in (0xFF01, 0xFF0B):
                continue
            grouped.setdefault((vid, pid), []).append(d)

        # 清理已拔出 MCHOSE 设备的旧缓存，防止重插/换鼠串用
        present_keys = {f"mchose:{vid:04x}:{pid:04x}" for (vid, pid) in grouped.keys()}
        for old_k in list(self._mchose_cache.keys()):
            if old_k not in present_keys:
                del self._mchose_cache[old_k]

        for (vid, pid), colls in grouped.items():
            # 优先尝试 Interface 2 + FF01/FF0B + FeatureReport >= 21 的集合，避免多集合锁死
            colls.sort(
                key=lambda item: (
                    0 if (item.get("interface_number") == 2 and item.get("usage_page") in (0xFF01, 0xFF0B)) else 1,
                    0 if get_hid_report_lengths(item["path"])[2] >= 21 else 1,
                )
            )
            parsed = None
            t0 = time.perf_counter()
            hit_feat_len = 21
            for d in colls:
                path = d["path"]
                _, _, feat_len = get_hid_report_lengths(path)
                req_len = max(21, feat_len) if feat_len > 0 else 21
                dev = hid.device()
                try:
                    dev.open_path(path)
                    req = [0xFF] * req_len
                    req[0] = 0x11
                    req[1] = 0x06 ^ 0xFF
                    if dev.send_feature_report(req) >= 21:
                        time.sleep(0.012)
                        raw = dev.get_feature_report(0x11, max(65, feat_len))
                        parsed = parse_mchose_feature_reply(raw)
                        if parsed is not None:
                            hit_feat_len = max(21, feat_len)
                            break
                except OSError:
                    parsed = None
                finally:
                    try:
                        dev.close()
                    except Exception:
                        pass
            dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            dev_id = f"mchose:{vid:04x}:{pid:04x}"
            now_ts = time.time()
            if parsed is not None:
                lvid, lpid, pct, charging = parsed
                name = MCHOSE_LOGICAL_NAMES.get(lpid, MCHOSE_MODELS[(vid, pid)])
                is_full = charging and pct >= 100
                item = DeviceBattery(
                    device_id=f"mchose:{lvid:04x}:{lpid:04x}",
                    name=name,
                    brand="MCHOSE",
                    kind=KIND_MOUSE,
                    connection_mode="有线" if charging else "2.4G",
                    vid=vid,
                    pid=pid,
                    connected=True,
                    online=True,
                    percent=pct,
                    charging=charging and not is_full,
                    full=is_full,
                    support_status=STATUS_PROTOCOL,
                    provider_name=self.name,
                    timestamp=now_ts,
                    last_success_ts=now_ts,
                    from_cache=False,
                    stale=False,
                    diagnostic={
                        "charging_state": charging and not is_full,
                        "raw_percent": pct,
                        "source_interface": f"feature_0x11({vid:04X}:{pid:04X})",
                        "report_length": hit_feat_len,
                        "from_cache": False,
                        "read_duration_ms": dur_ms,
                        "last_success_ts": now_ts,
                        "current_sample_ts": now_ts,
                        "anomaly_detected": False,
                        "failure_reason": "",
                    },
                )
                self._mchose_cache[dev_id] = item
                results.append(item)
            elif dev_id in self._mchose_cache:
                prev = self._mchose_cache[dev_id]
                results.append(
                    make_cached_device(
                        prev,
                        connected=True,
                        online=False,
                        asleep=True,
                        connection_mode="休眠",
                        status_detail="休眠中",
                        stale=True,
                        failure_reason="read_failed_or_asleep",
                        preserve_charging=True,
                        now_ts=now_ts,
                    )
                )
            else:
                results.append(
                    DeviceBattery(
                        device_id=dev_id,
                        name=MCHOSE_MODELS[(vid, pid)],
                        brand="MCHOSE",
                        kind=KIND_MOUSE,
                        connection_mode="2.4G",
                        vid=vid,
                        pid=pid,
                        connected=True,
                        online=False,
                        asleep=True,
                        percent=None,
                        support_status=STATUS_PROTOCOL,
                        status_detail="未响应",
                        provider_name=self.name,
                        timestamp=now_ts,
                        last_success_ts=None,
                        from_cache=False,
                        stale=True,
                    )
                )
        return results

    def _poll_rapoo(self, hid_snapshot: list[dict]) -> list[DeviceBattery]:
        """检测已知雷柏 2.4G 鼠标；若无法确认私有回报长度则仅安全报告连接状态，绝不盲写。"""
        results: list[DeviceBattery] = []
        seen: set[int] = set()
        for d in hid_snapshot:
            if d.get("vendor_id") != 0x24AE:
                continue
            pid = d.get("product_id", 0)
            if pid not in RAPOO_MODELS or pid in seen:
                continue
            if d.get("usage_page", 0) < 0xFF00:
                continue
            in_len, out_len, _ = get_hid_report_lengths(d.get("path", b""))
            if out_len not in (32, 33, 64, 65) or in_len == 0:
                continue
            seen.add(pid)
            results.append(
                DeviceBattery(
                    device_id=f"rapoo:24ae:{pid:04x}",
                    name=RAPOO_MODELS[pid],
                    brand="Rapoo",
                    kind=KIND_MOUSE,
                    connection_mode="有线" if "Wired" in RAPOO_MODELS[pid] else "2.4G",
                    vid=0x24AE,
                    pid=pid,
                    connected=True,
                    online=False,
                    percent=None,
                    support_status=STATUS_PROTOCOL,
                    status_detail="待实机抓包确认电量帧",
                    provider_name=self.name,
                )
            )
        return results

    def poll(self, hid_snapshot: list[dict], force: bool = False) -> list[DeviceBattery]:
        out: list[DeviceBattery] = []
        out.extend(self._poll_primary_vgn(hid_snapshot, force=force))
        out.extend(self._poll_mchose(hid_snapshot))
        out.extend(self._poll_rapoo(hid_snapshot))
        out.extend(self._rapoo_reader.poll(hid_snapshot, self.name))
        return out
