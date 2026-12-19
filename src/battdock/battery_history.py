"""BattDock 轻量级外设电量历史记录与自适应上次充电完成检测模块。

设计约束：
1. 在电量/充电状态变化、休眠/断连状态切换或达到 30 分钟在线心跳间隔时记录点位并落盘，避免高频写盘同时防止在线稳态放电被误判为断连；
2. 滚动保留最近 7 天（7 * 86400s）历史记录，按合卡后统一设备 ID（canonical_id）归档；
3. 自动记录最近一次充电完成（last_charged_pct + last_charged_at），同时覆盖：
   - 插线/底座充电结束或充满；
   - 设备断连/休眠重连后电量净上涨 >= 15% 的离线充电回血。
4. 仅在设备真正进入休眠或断开连接时写入一次断线标记（gap=True），绝不把在线正常放电记成休眠，也绝不伪造 0%。
"""

from __future__ import annotations

from bisect import bisect_left
from collections import deque
import json
import threading
import time
from pathlib import Path
from typing import Any, Iterable, Optional

from . import app_config as _app_config
from .app_config import DATA_DIR
from .providers.base import DeviceBattery, has_retained_battery

HISTORY_PATH = DATA_DIR / "battery_history.json"
_INITIAL_HISTORY_PATH = HISTORY_PATH
RETENTION_SECONDS = 7 * 24 * 3600
HEARTBEAT_INTERVAL_SEC = 1800
OFFLINE_RECHARGE_DELTA_PCT = 15
MAX_POINTS_PER_DEVICE = 2400
_OFFLINE_REAPPEAR_GAP_SEC = 120.0
# 抗无线鼠标插线瞬时电压虚高参数（如 60% 插线 1 分钟内跳报 95%，拔线后回落至 64%）
CHARGE_SPIKE_WINDOW_SEC = 180.0
CHARGE_SPIKE_JUMP_PCT = 15
CHARGE_FULL_CONFIRM_SEC = 120.0
POST_UNPLUG_SETTLE_SEC = 120.0
BRIEF_PLUG_MAX_SEC = 120.0
MIN_EFFECTIVE_CHARGE_GAIN_PCT = 3


def _clean_ts(ts: float) -> float | int:
    t = float(ts)
    it = int(t)
    return it if abs(t - it) < 0.005 else round(t, 2)


def canonical_device_history_id(
    device_id: str,
    alt_ids: Iterable[str] = (),
    existing_keys: Iterable[str] = (),
) -> str:
    """将双模（有线 + 2.4G）通道解析为统一的持久化历史设备 ID。"""
    did = str(device_id or "").strip()
    if not did:
        return ""
    alts = [str(a).strip() for a in (alt_ids or ()) if str(a).strip() and str(a).strip() != did]
    candidates = [did, *alts]
    # 优先选择非 USB 有线的无线主 ID（与 DeviceManager 双模合卡主键策略一致）
    non_usb = [c for c in candidates if ":usb:" not in c.lower()]
    if non_usb:
        return non_usb[0]
    existing_set = set(existing_keys or ())
    for c in candidates:
        if c in existing_set:
            return c
    return did


def get_history_path() -> Path:
    """动态解析当前生效的电量历史文件路径（兼容 --data-dir、BATTDOCK_DATA_DIR 与测试版共享数据目录）。"""
    if HISTORY_PATH != _INITIAL_HISTORY_PATH:
        return Path(HISTORY_PATH)
    return Path(_app_config.DATA_DIR) / "battery_history.json"


class BatteryHistoryStore:
    """线程安全的 7 天外设电量历史与最近充电记录管理器（按变化/30 分钟在线心跳节流写盘）。"""

    def __init__(self, path: Optional[Path] = None) -> None:
        self._path = Path(path) if path is not None else get_history_path()
        self._lock = threading.RLock()
        self._dirty = False
        self._revision: int = 0
        self._devices: dict[str, dict[str, Any]] = {}
        self._aliases: dict[str, str] = {}
        self._normalized_ids: set[str] = set()
        # 内存级精简 24h / 7d 曲线增量缓存：canon -> {24|168: entry}
        self._series_cache: dict[str, dict[int, dict[str, Any]]] = {}
        self._load()

    @property
    def path(self) -> Path:
        return self._path

    @property
    def revision(self) -> int:
        return self._revision

    def _empty_bucket(self) -> dict[str, Any]:
        return {
            "points": [],
            "last_charged_pct": None,
            "last_charged_at": None,
            "was_charging": False,
            "charge_peak_pct": None,
            "charge_start_ts": None,
            "charge_start_pct": None,
            "charge_sustained_peak_pct": None,
            "charge_full_since_ts": None,
            "charge_settle_until_ts": None,
            "charge_session_dur_sec": None,
            "charge_prev_last_pct": None,
            "charge_prev_last_at": None,
            "full_recorded": False,
            "prev_live_pct": None,
            "last_live_ts": None,
            "saw_gap": False,
        }

    def _invalidate_series_cache_locked(self, canon: Optional[str] = None) -> None:
        if canon is None:
            self._series_cache.clear()
        else:
            self._series_cache.pop(canon, None)

    def _prune_bucket_locked(self, bucket: dict[str, Any], now_ts: float, *, canon: Optional[str] = None) -> bool:
        cutoff = float(now_ts) - float(RETENTION_SECONDS)
        pts = bucket.get("points")
        if not isinstance(pts, list):
            bucket["points"] = []
            if canon:
                self._normalized_ids.add(canon)
                self._invalidate_series_cache_locked(canon)
            return True
        if not pts:
            if canon:
                self._normalized_ids.add(canon)
            return False

        # O(1) 快速路径：已规范化且首尾时间戳与点数均在有效范围内，无需分配新列表
        if canon and canon in self._normalized_ids:
            first_ts = float(pts[0].get("ts", 0))
            last_ts = float(pts[-1].get("ts", 0))
            if first_ts >= cutoff and last_ts <= now_ts + 300.0 and len(pts) <= MAX_POINTS_PER_DEVICE:
                return False
            if last_ts <= now_ts + 300.0:
                drop_idx = 0
                n_pts = len(pts)
                if first_ts < cutoff:
                    ts_list = [float(p.get("ts", 0)) for p in pts]
                    drop_idx = bisect_left(ts_list, cutoff)
                if n_pts - drop_idx > MAX_POINTS_PER_DEVICE:
                    drop_idx = n_pts - MAX_POINTS_PER_DEVICE
                while drop_idx < n_pts and pts[drop_idx].get("gap"):
                    drop_idx += 1
                if drop_idx > 0:
                    del pts[:drop_idx]
                    self._invalidate_series_cache_locked(canon)
                    return True
                return False

        orig_len = len(pts)
        cleaned: list[dict[str, Any]] = []
        for p in pts:
            if not isinstance(p, dict):
                continue
            try:
                pts_ts = float(p.get("ts", 0))
            except Exception:
                continue
            if pts_ts < cutoff or pts_ts > now_ts + 300.0:
                continue
            if p.get("gap"):
                if cleaned and not cleaned[-1].get("gap"):
                    gap_entry: dict[str, Any] = {"ts": _clean_ts(pts_ts), "gap": True}
                    st_val = str(p.get("state") or "").strip()
                    if st_val in ("sleep", "disconnected"):
                        gap_entry["state"] = st_val
                    cleaned.append(gap_entry)
            else:
                raw_pct = p.get("pct")
                if raw_pct is None:
                    continue
                pct = max(0, min(100, int(raw_pct)))
                chg_flag = bool(p.get("chg"))
                cleaned.append({
                    "ts": _clean_ts(pts_ts),
                    "pct": pct,
                    "chg": chg_flag,
                    "state": "charging" if chg_flag else "discharging",
                })
        if len(cleaned) > MAX_POINTS_PER_DEVICE:
            cleaned = cleaned[-MAX_POINTS_PER_DEVICE:]
            while cleaned and cleaned[0].get("gap"):
                cleaned.pop(0)
        bucket["points"] = cleaned
        if canon:
            self._normalized_ids.add(canon)
            if len(cleaned) != orig_len:
                self._invalidate_series_cache_locked(canon)
        return len(cleaned) != orig_len

    def _load(self) -> None:
        with self._lock:
            if not self._path.is_file():
                return
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    return
                aliases = raw.get("aliases")
                if isinstance(aliases, dict):
                    self._aliases = {str(k): str(v) for k, v in aliases.items() if k and v}
                devs = raw.get("devices")
                now_ts = time.time()
                if isinstance(devs, dict):
                    for k, v in devs.items():
                        if not isinstance(v, dict) or not k:
                            continue
                        bucket = self._empty_bucket()
                        bucket.update({
                            "points": v.get("points") if isinstance(v.get("points"), list) else [],
                            "last_charged_pct": v.get("last_charged_pct"),
                            "last_charged_at": v.get("last_charged_at"),
                            "was_charging": bool(v.get("was_charging", False)),
                            "charge_peak_pct": v.get("charge_peak_pct"),
                            "charge_start_ts": v.get("charge_start_ts"),
                            "charge_start_pct": v.get("charge_start_pct"),
                            "charge_sustained_peak_pct": v.get("charge_sustained_peak_pct"),
                            "charge_full_since_ts": v.get("charge_full_since_ts"),
                            "charge_settle_until_ts": v.get("charge_settle_until_ts"),
                            "charge_session_dur_sec": v.get("charge_session_dur_sec"),
                            "charge_prev_last_pct": v.get("charge_prev_last_pct"),
                            "charge_prev_last_at": v.get("charge_prev_last_at"),
                            "full_recorded": bool(v.get("full_recorded", False)),
                            "prev_live_pct": v.get("prev_live_pct"),
                            "last_live_ts": v.get("last_live_ts"),
                            "saw_gap": bool(v.get("saw_gap", False)),
                        })
                        canon_k = str(k)
                        self._prune_bucket_locked(bucket, now_ts, canon=canon_k)
                        self._devices[canon_k] = bucket
                self._revision += 1
            except Exception:
                self._devices = {}
                self._aliases = {}
                self._normalized_ids.clear()
                self._series_cache.clear()

    def _save_locked(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": 1,
                "aliases": self._aliases,
                "devices": self._devices,
            }
            tmp_path = self._path.with_name(f".{self._path.name}.tmp")
            tmp_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            tmp_path.replace(self._path)
            self._dirty = False
        except Exception:
            pass

    def flush(self) -> None:
        """若存在未落盘变更，立即原子写入磁盘。"""
        with self._lock:
            if self._dirty:
                self._save_locked()

    def flush_nonblocking(self) -> bool:
        """关机秒退专用极速落盘：无阻塞尝试获取锁，仅在存在未落盘脏数据时快速写盘，绝不卡顿等待。"""
        if not self._dirty:
            return False
        if not self._lock.acquire(blocking=False):
            return False
        try:
            if self._dirty:
                self._save_locked()
                return True
            return False
        except Exception:
            return False
        finally:
            self._lock.release()

    def _merge_buckets_locked(self, target_id: str, source_id: str) -> None:
        src = self._devices.pop(source_id, None)
        if not src:
            return
        dst = self._devices.setdefault(target_id, self._empty_bucket())
        merged_pts = list(dst.get("points") or []) + list(src.get("points") or [])
        merged_pts.sort(key=lambda item: float(item.get("ts", 0)))
        # 相邻重复 gap 去重
        dedup_pts: list[dict[str, Any]] = []
        for p in merged_pts:
            if p.get("gap") and (not dedup_pts or dedup_pts[-1].get("gap")):
                continue
            dedup_pts.append(p)
        dst["points"] = dedup_pts

        src_at = src.get("last_charged_at")
        dst_at = dst.get("last_charged_at")
        if src_at is not None and (dst_at is None or float(src_at) > float(dst_at)):
            dst["last_charged_at"] = src_at
            dst["last_charged_pct"] = src.get("last_charged_pct")
        if src.get("last_live_ts") is not None and (
            dst.get("last_live_ts") is None or float(src["last_live_ts"]) > float(dst["last_live_ts"])
        ):
            dst["prev_live_pct"] = src.get("prev_live_pct")
            dst["last_live_ts"] = src.get("last_live_ts")
            dst["was_charging"] = src.get("was_charging")
            dst["charge_peak_pct"] = src.get("charge_peak_pct")
            dst["saw_gap"] = src.get("saw_gap")
        self._normalized_ids.discard(source_id)
        self._normalized_ids.discard(target_id)
        self._invalidate_series_cache_locked(source_id)
        self._invalidate_series_cache_locked(target_id)
        self._dirty = True

    def resolve_canonical_id(self, device_id: str, alt_ids: Iterable[str] = ()) -> str:
        with self._lock:
            canon = canonical_device_history_id(device_id, alt_ids, self._devices.keys())
            if not canon:
                return ""
            all_ids = [str(device_id or "").strip(), *(str(a).strip() for a in (alt_ids or ()))]
            for cid in all_ids:
                if not cid or cid == canon:
                    continue
                if cid in self._devices:
                    self._merge_buckets_locked(canon, cid)
                if self._aliases.get(cid) != canon:
                    self._aliases[cid] = canon
                    self._dirty = True
            return canon

    def record_poll(
        self,
        devices: Iterable[DeviceBattery],
        now_ts: Optional[float] = None,
        *,
        persist: bool = True,
    ) -> bool:
        """处理一轮轮询设备快照；仅在变化/心跳/充电状态变迁时更新历史并落盘，返回是否写入磁盘。"""
        now = float(time.time() if now_ts is None else now_ts)
        ts_val = _clean_ts(now)
        wrote = False
        with self._lock:
            changed = False
            seen_canons: set[str] = set()

            for dev in devices or ():
                did = str(getattr(dev, "device_id", "") or "").strip()
                if not did:
                    continue
                alt_ids = tuple(getattr(dev, "alt_device_ids", ()) or ())
                canon = self.resolve_canonical_id(did, alt_ids)
                if not canon or canon in seen_canons:
                    continue
                seen_canons.add(canon)
                bucket = self._devices.setdefault(canon, self._empty_bucket())
                if self._prune_bucket_locked(bucket, now, canon=canon):
                    changed = True

                retained = has_retained_battery(dev)
                is_live = bool(
                    dev.connected
                    and dev.online
                    and (not dev.asleep)
                    and (not getattr(dev, "stale", False))
                    and (not retained)
                    and dev.percent is not None
                )

                pts: list[dict[str, Any]] = bucket["points"]
                if is_live:
                    pct = max(0, min(100, int(dev.percent)))
                    is_full_now = bool(dev.full or (dev.charging and pct >= 100))
                    is_chg = bool(dev.charging and not is_full_now)
                    was_chg = bool(bucket.get("was_charging", False))
                    peak = bucket.get("charge_peak_pct")
                    prev_pct = bucket.get("prev_live_pct")
                    prev_ts = bucket.get("last_live_ts")
                    saw_gap = bool(bucket.get("saw_gap", False))

                    # 1. 充电完成判定（插线充电结束 / 充满 / 离线充电回血 >= 15%，含抗插线瞬时电压虚高保护）
                    if is_chg:
                        if not was_chg:
                            bucket["charge_start_ts"] = ts_val
                            bucket["charge_start_pct"] = int(prev_pct) if prev_pct is not None else pct
                            bucket["charge_sustained_peak_pct"] = None
                            bucket["charge_full_since_ts"] = None
                            bucket["charge_settle_until_ts"] = None
                            bucket["charge_session_dur_sec"] = None
                            bucket["charge_prev_last_pct"] = None
                            bucket["charge_prev_last_at"] = None
                        start_ts = bucket.get("charge_start_ts")
                        start_pct = bucket.get("charge_start_pct")
                        elapsed = (now - float(start_ts)) if start_ts is not None else 0.0
                        jump = (pct - int(start_pct)) if start_pct is not None else 0
                        is_transient_spike = (
                            start_pct is not None
                            and elapsed < CHARGE_SPIKE_WINDOW_SEC
                            and jump >= CHARGE_SPIKE_JUMP_PCT
                        )
                        if not is_transient_spike:
                            prev_sust = bucket.get("charge_sustained_peak_pct")
                            bucket["charge_sustained_peak_pct"] = (
                                max(pct, int(prev_sust)) if prev_sust is not None else pct
                            )
                        bucket["was_charging"] = True
                        bucket["charge_peak_pct"] = max(pct, int(peak)) if peak is not None else pct
                        bucket["charge_full_since_ts"] = None
                        bucket["full_recorded"] = False
                    elif is_full_now and (was_chg or bool(dev.charging) or bool(dev.full)):
                        if not was_chg and bucket.get("charge_start_ts") is None:
                            bucket["charge_start_ts"] = ts_val
                            bucket["charge_start_pct"] = int(prev_pct) if prev_pct is not None else pct
                        start_ts = bucket.get("charge_start_ts")
                        start_pct = bucket.get("charge_start_pct")
                        elapsed = (now - float(start_ts)) if start_ts is not None else 0.0
                        is_spike_full = (
                            start_pct is not None
                            and int(start_pct) <= (100 - CHARGE_SPIKE_JUMP_PCT)
                            and elapsed < CHARGE_SPIKE_WINDOW_SEC
                        )
                        can_commit_full = True
                        if is_spike_full:
                            full_since = bucket.get("charge_full_since_ts")
                            if full_since is None:
                                bucket["charge_full_since_ts"] = ts_val
                                can_commit_full = False
                            elif (now - float(full_since)) < CHARGE_FULL_CONFIRM_SEC:
                                can_commit_full = False
                        if can_commit_full and not bucket.get("full_recorded"):
                            bucket["last_charged_pct"] = 100 if pct >= 100 else pct
                            bucket["last_charged_at"] = ts_val
                            bucket["full_recorded"] = True
                            bucket["charge_sustained_peak_pct"] = 100 if pct >= 100 else pct
                            bucket["charge_settle_until_ts"] = None
                            changed = True
                        bucket["was_charging"] = bool(dev.charging)
                        bucket["charge_peak_pct"] = max(pct, int(peak)) if peak is not None else pct
                    else:
                        if was_chg:
                            start_ts = bucket.get("charge_start_ts")
                            start_pct = bucket.get("charge_start_pct")
                            chg_dur = max(0.0, (now - float(start_ts)) if start_ts is not None else 0.0)
                            sust_peak = bucket.get("charge_sustained_peak_pct")
                            # 优先采用拔线后真实电量，杜绝采信插线瞬时电压虚高 peak；
                            # 仅当已持续稳定充电 >= 180s 且回落幅度 <= 3% 时才保留稳定峰值。
                            if (
                                sust_peak is not None
                                and chg_dur >= CHARGE_SPIKE_WINDOW_SEC
                                and pct <= int(sust_peak) <= pct + 3
                            ):
                                final_pct = int(sust_peak)
                            else:
                                final_pct = pct

                            net_gain = (final_pct - int(start_pct)) if start_pct is not None else MIN_EFFECTIVE_CHARGE_GAIN_PCT
                            is_negligible_brief = (
                                start_pct is not None
                                and chg_dur < BRIEF_PLUG_MAX_SEC
                                and final_pct < 95
                                and net_gain < MIN_EFFECTIVE_CHARGE_GAIN_PCT
                                and bucket.get("last_charged_pct") is not None
                            )
                            if not is_negligible_brief:
                                bucket["charge_prev_last_pct"] = bucket.get("last_charged_pct")
                                bucket["charge_prev_last_at"] = bucket.get("last_charged_at")
                                bucket["last_charged_pct"] = final_pct
                                bucket["last_charged_at"] = ts_val
                                bucket["charge_settle_until_ts"] = _clean_ts(now + POST_UNPLUG_SETTLE_SEC)
                                bucket["charge_session_dur_sec"] = round(chg_dur, 1)
                                changed = True
                            else:
                                bucket["charge_settle_until_ts"] = None
                                bucket["charge_session_dur_sec"] = None
                                bucket["charge_prev_last_pct"] = None
                                bucket["charge_prev_last_at"] = None
                            bucket["was_charging"] = False
                            bucket["charge_peak_pct"] = None
                            bucket["charge_sustained_peak_pct"] = None
                            bucket["charge_full_since_ts"] = None
                            bucket["full_recorded"] = False
                        else:
                            # 拔线后 120s 稳定回落观测窗口：若刚拔线时电压尚未回落，随真实电量稳定自动修正 last_charged_pct
                            settle_until = bucket.get("charge_settle_until_ts")
                            if settle_until is not None:
                                if now <= float(settle_until):
                                    cur_last = bucket.get("last_charged_pct")
                                    if cur_last is not None and pct < int(cur_last):
                                        start_pct = bucket.get("charge_start_pct")
                                        chg_dur = float(bucket.get("charge_session_dur_sec") or 0.0)
                                        net_gain = (pct - int(start_pct)) if start_pct is not None else MIN_EFFECTIVE_CHARGE_GAIN_PCT
                                        prev_saved_pct = bucket.get("charge_prev_last_pct")
                                        prev_saved_at = bucket.get("charge_prev_last_at")
                                        if (
                                            start_pct is not None
                                            and chg_dur < BRIEF_PLUG_MAX_SEC
                                            and pct < 95
                                            and net_gain < MIN_EFFECTIVE_CHARGE_GAIN_PCT
                                            and prev_saved_pct is not None
                                        ):
                                            bucket["last_charged_pct"] = prev_saved_pct
                                            bucket["last_charged_at"] = prev_saved_at
                                            bucket["charge_settle_until_ts"] = None
                                            bucket["charge_prev_last_pct"] = None
                                            bucket["charge_prev_last_at"] = None
                                        else:
                                            bucket["last_charged_pct"] = pct
                                        changed = True
                                else:
                                    bucket["charge_settle_until_ts"] = None
                                    bucket["charge_start_ts"] = None
                                    bucket["charge_start_pct"] = None
                                    bucket["charge_session_dur_sec"] = None
                                    bucket["charge_prev_last_pct"] = None
                                    bucket["charge_prev_last_at"] = None

                            if prev_pct is not None and (pct - int(prev_pct)) >= OFFLINE_RECHARGE_DELTA_PCT:
                                long_absence = prev_ts is not None and (now - float(prev_ts)) >= _OFFLINE_REAPPEAR_GAP_SEC
                                if saw_gap or long_absence:
                                    bucket["last_charged_pct"] = pct
                                    bucket["last_charged_at"] = ts_val
                                    bucket["charge_settle_until_ts"] = None
                                    changed = True
                        bucket["was_charging"] = False
                        bucket["charge_peak_pct"] = None
                        bucket["charge_sustained_peak_pct"] = None
                        bucket["charge_full_since_ts"] = None
                        bucket["full_recorded"] = False

                    bucket["prev_live_pct"] = pct
                    bucket["last_live_ts"] = ts_val
                    bucket["saw_gap"] = False

                    # 2. 点位采样节流：首点 / 恢复活跃 / 电量变化 / 充电状态变化 / 每 30 分钟在线心跳稳定落盘
                    last_pt = pts[-1] if pts else None
                    need_point = (
                        last_pt is None
                        or bool(last_pt.get("gap"))
                        or int(last_pt.get("pct", -1)) != pct
                        or bool(last_pt.get("chg")) != is_chg
                        or (now - float(last_pt.get("ts", 0))) >= float(HEARTBEAT_INTERVAL_SEC)
                    )
                    if need_point:
                        new_pt = {
                            "ts": ts_val,
                            "pct": pct,
                            "chg": is_chg,
                            "state": "charging" if is_chg else "discharging",
                        }
                        pts.append(new_pt)
                        self._append_point_to_series_cache_locked(canon, new_pt, now)
                        self._prune_bucket_locked(bucket, now, canon=canon)
                        changed = True
                else:
                    # 仅在设备真正进入休眠或断开连接时写入断线标记；短暂在线读失败绝不误记为休眠/断连
                    is_true_gap = (not bool(dev.connected)) or bool(dev.asleep)
                    if is_true_gap:
                        if not bucket.get("saw_gap"):
                            bucket["saw_gap"] = True
                            changed = True
                        if pts and not pts[-1].get("gap"):
                            last_live_ts = bucket.get("last_live_ts")
                            prev_live_pct = bucket.get("prev_live_pct")
                            if (
                                last_live_ts is not None
                                and prev_live_pct is not None
                                and float(last_live_ts) > float(pts[-1].get("ts", 0))
                                and float(last_live_ts) < now
                            ):
                                prev_was_chg = bool(bucket.get("was_charging", False))
                                close_pt = {
                                    "ts": _clean_ts(float(last_live_ts)),
                                    "pct": max(0, min(100, int(prev_live_pct))),
                                    "chg": prev_was_chg,
                                    "state": "charging" if prev_was_chg else "discharging",
                                }
                                pts.append(close_pt)
                                self._append_point_to_series_cache_locked(canon, close_pt, now)
                            gap_pt = {
                                "ts": ts_val,
                                "gap": True,
                                "state": "sleep" if bool(dev.asleep) else "disconnected",
                            }
                            pts.append(gap_pt)
                            self._append_point_to_series_cache_locked(canon, gap_pt, now)
                            changed = True

            # 对当前未出现在快照中的历史设备同样推进 7 天过期清理
            for canon, bucket in list(self._devices.items()):
                if canon not in seen_canons:
                    if self._prune_bucket_locked(bucket, now, canon=canon):
                        changed = True

            if changed:
                self._revision += 1
                self._dirty = True
            if persist and self._dirty:
                self._save_locked()
                wrote = True
        return wrote

    def get_charge_summary(
        self,
        device_id: str,
        alt_ids: Iterable[str] = (),
    ) -> tuple[Optional[int], Optional[float]]:
        """返回最近一次充电完成电量与时间戳。"""
        with self._lock:
            canon = self._resolve_existing_key_locked(device_id, alt_ids)
            if not canon:
                return None, None
            bucket = self._devices.get(canon)
            if not bucket:
                return None, None
            pct = bucket.get("last_charged_pct")
            at = bucket.get("last_charged_at")
            return (int(pct) if pct is not None else None), (float(at) if at is not None else None)

    def _resolve_existing_key_locked(self, device_id: str, alt_ids: Iterable[str] = ()) -> str:
        did = str(device_id or "").strip()
        if not did:
            return ""
        for cand in (did, *(str(a).strip() for a in (alt_ids or ()))):
            if not cand:
                continue
            if cand in self._devices:
                return cand
            mapped = self._aliases.get(cand)
            if mapped and mapped in self._devices:
                return mapped
        canon = canonical_device_history_id(did, alt_ids, self._devices.keys())
        return canon if canon in self._devices else ""

    def _append_point_to_series_cache_locked(
        self,
        canon: str,
        point: dict[str, Any],
        now_ts: float,
    ) -> None:
        """仅在写入新采样点/断连点时 O(1) 均摊增量维护已构建的 24h / 7d 曲线缓存。"""
        by_range = self._series_cache.get(canon)
        if not by_range:
            return
        pts_ts = float(point.get("ts", 0))
        is_gap = bool(point.get("gap"))
        for hours, entry in list(by_range.items()):
            cutoff = float(now_ts) - float(hours * 3600)
            if pts_ts < entry["cutoff_ts"]:
                by_range.pop(hours, None)
                continue
            raw_win: deque[dict[str, Any]] = entry["raw_window"]
            if is_gap:
                if raw_win and not raw_win[-1].get("gap"):
                    raw_win.append(dict(point))
            else:
                raw_win.append(dict(point))
                entry["valid_count_raw"] = int(entry["valid_count_raw"]) + 1
            self._advance_cache_entry_locked(entry, cutoff)
            entry["response"] = None
            entry["response_key"] = None

    @staticmethod
    def _advance_cache_entry_locked(entry: dict[str, Any], cutoff: float) -> None:
        """推进窗口左边界，均摊 O(1) 淘汰过期前缀并维护平滑锚点。"""
        raw_win: deque[dict[str, Any]] = entry["raw_window"]
        anchor: Optional[dict[str, Any]] = entry["anchor_before"]
        moved = False
        while raw_win and float(raw_win[0].get("ts", 0)) < cutoff:
            dropped = raw_win.popleft()
            moved = True
            if dropped.get("gap"):
                anchor = None
            else:
                anchor = dropped
                entry["valid_count_raw"] = max(0, int(entry["valid_count_raw"]) - 1)
        entry["anchor_before"] = anchor
        entry["cutoff_ts"] = float(cutoff)
        if moved:
            entry["response"] = None
            entry["response_key"] = None

    def _build_series_cache_entry_locked(
        self,
        canon: str,
        bucket: dict[str, Any],
        hours: int,
        now: float,
    ) -> dict[str, Any]:
        """首次读取或缓存失效时使用二分定位构造指定窗口的内存缓存条目。"""
        cutoff = now - float(hours * 3600)
        all_pts: list[dict[str, Any]] = bucket.get("points") or []
        anchor_before: Optional[dict[str, Any]] = None
        raw_win: deque[dict[str, Any]] = deque()
        valid_count_raw = 0
        if all_pts:
            ts_list = [float(p.get("ts", 0)) for p in all_pts]
            start_idx = bisect_left(ts_list, cutoff)
            if start_idx > 0:
                prev_p = all_pts[start_idx - 1]
                if not prev_p.get("gap"):
                    anchor_before = dict(prev_p)
            for p in all_pts[start_idx:]:
                cp = dict(p)
                raw_win.append(cp)
                if not cp.get("gap"):
                    valid_count_raw += 1
        entry: dict[str, Any] = {
            "raw_window": raw_win,
            "anchor_before": anchor_before,
            "valid_count_raw": valid_count_raw,
            "cutoff_ts": float(cutoff),
            "built_at_ts": float(now),
            "response": None,
            "response_key": None,
        }
        self._series_cache.setdefault(canon, {})[hours] = entry
        return entry

    def _get_history_series_locked(
        self,
        device_id: str,
        alt_ids: Iterable[str],
        hours: int,
        now: float,
        *,
        exact_now: bool,
    ) -> dict[str, Any]:
        cutoff = now - float(hours * 3600)
        canon = self._resolve_existing_key_locked(device_id, alt_ids)
        bucket = self._devices.get(canon) if canon else None
        if not bucket:
            return {
                "canonical_id": canon or str(device_id or ""),
                "range_hours": hours,
                "now_ts": _clean_ts(now),
                "cutoff_ts": _clean_ts(cutoff),
                "points": [],
                "valid_count": 0,
                "last_charged_pct": None,
                "last_charged_at": None,
                "revision": self._revision,
            }

        if canon not in self._normalized_ids:
            self._prune_bucket_locked(bucket, now, canon=canon)

        entry = self._series_cache.get(canon, {}).get(hours)
        if entry is None or cutoff < float(entry["cutoff_ts"]):
            entry = self._build_series_cache_entry_locked(canon, bucket, hours, now)
        elif cutoff > float(entry["cutoff_ts"]):
            self._advance_cache_entry_locked(entry, cutoff)

        pct = bucket.get("last_charged_pct")
        at = bucket.get("last_charged_at")
        clean_now = _clean_ts(now)
        clean_cutoff = _clean_ts(cutoff)
        cached_resp = entry.get("response")
        cached_key = entry.get("response_key")
        if cached_resp is not None and cached_key is not None:
            if exact_now:
                if cached_key == (self._revision, clean_cutoff, clean_now, pct, at):
                    return dict(cached_resp)
            else:
                if cached_key[0] == self._revision and cached_key[3] == pct and cached_key[4] == at:
                    if abs(now - float(entry.get("built_at_ts", 0.0))) <= 15.0:
                        return dict(cached_resp)

        raw_win: deque[dict[str, Any]] = entry["raw_window"]
        anchor_before: Optional[dict[str, Any]] = entry["anchor_before"]
        window_pts: list[dict[str, Any]] = []
        valid_count = int(entry["valid_count_raw"])
        for p in raw_win:
            if not window_pts:
                if p.get("gap"):
                    continue
                if anchor_before is not None and (float(p.get("ts", 0)) - float(anchor_before.get("ts", 0))) <= 4500.0:
                    a_chg = bool(anchor_before.get("chg"))
                    window_pts.append({
                        "ts": clean_cutoff,
                        "pct": int(anchor_before["pct"]),
                        "chg": a_chg,
                        "state": "charging" if a_chg else "discharging",
                    })
                    valid_count += 1
            window_pts.append(p)

        while window_pts and window_pts[-1].get("gap"):
            window_pts.pop()

        resp = {
            "canonical_id": canon,
            "range_hours": hours,
            "now_ts": clean_now,
            "cutoff_ts": clean_cutoff,
            "points": window_pts,
            "valid_count": valid_count,
            "last_charged_pct": int(pct) if pct is not None else None,
            "last_charged_at": float(at) if at is not None else None,
            "revision": self._revision,
        }
        entry["built_at_ts"] = float(now)
        entry["response"] = resp
        entry["response_key"] = (self._revision, clean_cutoff, clean_now, pct, at)
        return dict(resp)

    def get_history_series(
        self,
        device_id: str,
        alt_ids: Iterable[str] = (),
        *,
        range_hours: int = 24,
        now_ts: Optional[float] = None,
    ) -> dict[str, Any]:
        """提取指定时间窗口（24 小时 / 7 天）内的折线点位、有效点数及上次充电摘要（零读盘、命中增量缓存）。"""
        now = float(time.time() if now_ts is None else now_ts)
        hours = 168 if int(range_hours or 24) > 24 else 24
        with self._lock:
            return self._get_history_series_locked(
                device_id,
                alt_ids,
                hours,
                now,
                exact_now=(now_ts is not None),
            )

    def get_history_series_batch(
        self,
        device_specs: Iterable[tuple[str, Iterable[str]]],
        *,
        ranges: tuple[int, ...] = (24, 168),
        now_ts: Optional[float] = None,
    ) -> dict[str, dict[str, dict[str, Any]]]:
        """单次加锁批量读取多台设备的 24h / 7d 曲线缓存，供主窗口就绪后异步预取。"""
        now = float(time.time() if now_ts is None else now_ts)
        exact = now_ts is not None
        out: dict[str, dict[str, dict[str, Any]]] = {}
        with self._lock:
            for did, alt_ids in device_specs:
                key = str(did or "").strip()
                if not key:
                    continue
                per_dev: dict[str, dict[str, Any]] = {}
                for rh in ranges:
                    hours = 168 if int(rh or 24) > 24 else 24
                    per_dev[str(hours)] = self._get_history_series_locked(
                        key, alt_ids, hours, now, exact_now=exact
                    )
                out[key] = per_dev
        return out
