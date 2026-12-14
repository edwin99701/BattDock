"""BattDock 启动全链路毫秒级阶段打点模块（零重依赖，可在进程最早入口加载）。"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Optional

PROCESS_START_PERF: float = time.perf_counter()
PROCESS_START_WALL: float = time.time()


class StartupProfiler:
    """记录进程入口 → 单实例 → 配置/历史 → 托盘/任务栏 → 首次扫描 → WebView2 全链路毫秒级耗时。"""

    def __init__(self, start_perf: Optional[float] = None) -> None:
        self._start_perf = float(PROCESS_START_PERF if start_perf is None else start_perf)
        self._lock = threading.Lock()
        self._stages: dict[str, dict[str, Any]] = {}
        self._order: list[str] = []
        self._meta: dict[str, Any] = {}
        self._log_path: Optional[Path] = None

    @property
    def start_perf(self) -> float:
        return self._start_perf

    def set_meta(self, key: str, value: Any) -> None:
        with self._lock:
            self._meta[str(key)] = value

    def set_log_path(self, path: Optional[Path]) -> None:
        with self._lock:
            self._log_path = Path(path) if path is not None else None

    def elapsed_ms(self) -> float:
        return round((time.perf_counter() - self._start_perf) * 1000.0, 2)

    def mark(
        self,
        stage: str,
        *,
        dur_ms: Optional[float] = None,
        note: str = "",
        once: bool = True,
        extra: Optional[dict[str, Any]] = None,
    ) -> float:
        now_ms = self.elapsed_ms()
        name = str(stage)
        with self._lock:
            if once and name in self._stages:
                return float(self._stages[name]["at_ms"])
            entry: dict[str, Any] = {"at_ms": now_ms}
            if dur_ms is not None:
                entry["dur_ms"] = round(float(dur_ms), 2)
            if note:
                entry["note"] = str(note)
            if extra:
                entry.update(extra)
            if name not in self._stages:
                self._order.append(name)
            self._stages[name] = entry
        self._maybe_append_log_line(name, entry)
        return now_ms

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "meta": dict(self._meta),
                "order": list(self._order),
                "stages": {k: dict(v) for k, v in self._stages.items()},
            }

    @staticmethod
    def is_file_logging_enabled() -> bool:
        for env_key in ("BATTDOCK_STARTUP_PROFILE", "BATTDOCK_DEBUG_LOG"):
            val = str(os.environ.get(env_key) or "").strip().lower()
            if val in ("1", "true", "yes", "on"):
                return True
        return False

    def _maybe_append_log_line(self, stage: str, entry: dict[str, Any]) -> None:
        if not self.is_file_logging_enabled():
            return
        with self._lock:
            path = self._log_path
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            dur_part = f" dur={entry['dur_ms']:.2f}ms" if "dur_ms" in entry else ""
            note_part = f" ({entry['note']})" if entry.get("note") else ""
            line = f"[pid={os.getpid()}] +{entry['at_ms']:.2f}ms {stage}{dur_part}{note_part}\n"
            with path.open("a", encoding="utf-8") as f:
                f.write(line)
        except Exception:
            pass

    def flush_summary_if_enabled(self) -> Optional[Path]:
        if not self.is_file_logging_enabled():
            return None
        with self._lock:
            path = self._log_path
        if path is None:
            return None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            snap = self.snapshot()
            with path.open("a", encoding="utf-8") as f:
                f.write("SUMMARY=" + json.dumps(snap, ensure_ascii=False) + "\n")
            return path
        except Exception:
            return None


GLOBAL_STARTUP_PROFILER = StartupProfiler(start_perf=PROCESS_START_PERF)
GLOBAL_STARTUP_PROFILER.mark("process_entry", note="python_entry")
