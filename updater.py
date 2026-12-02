"""BattDock 基于 GitHub Releases 的轻量在线检查更新、简明摘要解析与 Windows 安全原地升级模块。

核心修复与设计原则（v2.4.0）：
1. 零第三方依赖、不内置 GitHub Token、自动兼容系统代理；仅识别正式稳定版本（过滤 draft/prerelease）。
2. 两层更新说明：
   - 优先解析 Release 中的结构化简明摘要（`<!-- BATTDOCK_SUMMARY_START -->` 块或 `update-summary.json`）；
   - 对历史无摘要版本自动清洗 Markdown 符号、文件名与提交号，提取 3-5 条简短面向普通用户的中文条目。
3. 仅通过 HTTPS 下载并校验 SHA256SUMS.txt 与 ZIP 完整性（含防 Zip Slip 路径遍历检查）。
4. 彻底修复跨盘符覆盖失败 Bug：
   - 回滚备份目录建立在目标程序同盘同目录下（`._battdock_rollback_<pid>`），不再跨盘 `Move-Item` 到系统临时目录；
   - 仅替换更新包内包含的文件，绝不删除用户目录中的其他文件；失败时自动完整回滚；
   - 等待旧进程及子进程释放锁后替换、自动重启新版 `BattDock.exe`、确认新进程运行并清理全部临时文件。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
import http.client
import time
from urllib.parse import urlparse

from brand import (
    APP_EXE_NAME,
    APP_NAME,
    CN_GITHUB_MIRRORS,
    GITHUB_OWNER,
    GITHUB_REPO,
    GITHUB_REPO_URL,
    LATEST_DOWNLOAD_BASE,
    LATEST_RELEASE_API,
    LEGACY_EXE_NAME,
    LEGACY_RUN_VALUE_NAME,
    RELEASES_PAGE_URL,
    RUN_REG_PATH,
    RUN_VALUE_NAME,
)

SUMMARY_START_MARKER = "<!-- BATTDOCK_SUMMARY_START"
SUMMARY_END_MARKER = "BATTDOCK_SUMMARY_END -->"

UPDATE_SOURCE_AUTO = "auto"      # 自动优选：优先国内加速节点，失败自动切换备用节点并兜底 GitHub 直连
UPDATE_SOURCE_CN = "cn"          # 仅使用国内加速节点
UPDATE_SOURCE_GITHUB = "github"  # 始终直连 GitHub 官方
UPDATE_SOURCE_CUSTOM = "custom"  # 使用用户自定义的国内 HTTPS 加速前缀
DOWNLOAD_PROBE_BYTES = 128 * 1024
SLOW_DOWNLOAD_WINDOW_SEC = 5.0
SLOW_DOWNLOAD_MIN_BPS = 150 * 1024
MULTIPART_WORKERS = 4
MULTIPART_MIN_SIZE = 256 * 1024

_PROBE_CAP_LOCK = threading.Lock()
_PROBE_CAPABILITIES: dict[str, tuple[bool, int]] = {}


def normalize_mirror_prefix(raw: str) -> str:
    """规范化用户自定义的加速前缀，仅允许合法 HTTPS 地址，保证以 '/' 结尾。"""
    s = (raw or "").strip()
    if not s:
        return ""
    if not s.lower().startswith("https://"):
        return ""
    parsed = urlparse(s)
    if not parsed.netloc:
        return ""
    return s if s.endswith("/") else (s + "/")


def build_candidate_urls(
    original_url: str,
    update_source: str = UPDATE_SOURCE_AUTO,
    custom_mirror: str = "",
) -> list[tuple[str, str]]:
    """按更新线路策略生成候选下载列表 [(展示名称, 完整HTTPS链接)]，严格校验 HTTPS。"""
    url = (original_url or "").strip()
    if not url.startswith("https://"):
        return []

    is_github_download = url.startswith("https://github.com/")
    src = (update_source or UPDATE_SOURCE_AUTO).strip().lower()
    candidates: list[tuple[str, str]] = []

    if src == UPDATE_SOURCE_GITHUB or not is_github_download:
        candidates.append(("GitHub 官方", url))
        return candidates

    if src == UPDATE_SOURCE_CUSTOM:
        prefix = normalize_mirror_prefix(custom_mirror)
        if prefix:
            host = urlparse(prefix).netloc or "自定义镜像"
            candidates.append((f"自定义加速（{host}）", f"{prefix}{url}"))
        for name, m_prefix in CN_GITHUB_MIRRORS:
            candidates.append((f"国内加速（{name}）", f"{m_prefix}{url}"))
        candidates.append(("GitHub 官方", url))
        return candidates

    for name, m_prefix in CN_GITHUB_MIRRORS:
        candidates.append((f"国内加速（{name}）", f"{m_prefix}{url}"))

    if src != UPDATE_SOURCE_CN:
        candidates.append(("GitHub 官方", url))
    return candidates


def _parse_content_range_total(header_val: Optional[str]) -> int:
    """解析 Content-Range（如 'bytes 0-131071/37458030'）中的完整文件字节数。"""
    if not header_val:
        return 0
    m = re.search(r"/(\d+)\s*$", str(header_val).strip())
    if not m:
        return 0
    try:
        return int(m.group(1))
    except ValueError:
        return 0


def _detect_range_capability(resp: Any) -> tuple[bool, int]:
    """从响应状态码与响应头判定服务端是否支持 Range 分片及完整文件长度。"""
    status = getattr(resp, "status", 200)
    headers = getattr(resp, "headers", None) or {}
    cr_total = _parse_content_range_total(headers.get("Content-Range"))
    if status == 206 and cr_total > 0:
        return True, cr_total
    cl_raw = headers.get("Content-Length")
    cl = int(cl_raw) if (cl_raw and str(cl_raw).isdigit()) else 0
    accept_ranges = str(headers.get("Accept-Ranges") or "").lower()
    if "bytes" in accept_ranges and cl > 0:
        return True, cl
    return False, cr_total or cl


def rank_candidate_urls(
    candidates: list[tuple[str, str]],
    probe_timeout: float = 3.5,
) -> list[tuple[str, str]]:
    """按更新包样本真实吞吐带宽对候选节点排序。"""
    return [item for _, item in _measure_candidate_urls(candidates, probe_timeout)]


def _measure_candidate_urls(
    candidates: list[tuple[str, str]], probe_timeout: float
) -> list[tuple[float, tuple[str, str]]]:
    if len(candidates) <= 1:
        return [(0.0, item) for item in candidates]

    def _probe(item: tuple[str, str]) -> tuple[float, tuple[str, str]]:
        started = time.perf_counter()
        req = urllib.request.Request(
            item[1],
            headers={
                "User-Agent": f"{APP_NAME}-Updater/1.0",
                "Range": f"bytes=0-{DOWNLOAD_PROBE_BYTES - 1}",
            },
        )
        sample = bytearray()
        supports_range = False
        total_size = 0
        try:
            with urllib.request.urlopen(req, timeout=probe_timeout) as resp:
                if resp.status not in (200, 206):
                    return 0.0, item
                supports_range, total_size = _detect_range_capability(resp)
                while len(sample) < DOWNLOAD_PROBE_BYTES and time.perf_counter() - started < probe_timeout:
                    chunk = resp.read1(min(65536, DOWNLOAD_PROBE_BYTES - len(sample)))
                    if not chunk:
                        break
                    sample.extend(chunk)
                    if len(sample) >= 4 and not sample.startswith(b"PK\x03\x04"):
                        return 0.0, item
        except (OSError, ValueError, http.client.HTTPException):
            pass  # 仍可使用超时前已收到的更新包样本估算吞吐。
        if sample.startswith(b"PK\x03\x04"):
            with _PROBE_CAP_LOCK:
                _PROBE_CAPABILITIES[item[1]] = (supports_range, total_size)
            return len(sample) / max(time.perf_counter() - started, 0.001), item
        return 0.0, item

    with ThreadPoolExecutor(max_workers=min(6, len(candidates))) as pool:
        return sorted(pool.map(_probe, candidates), key=lambda result: result[0], reverse=True)


@dataclass
class UpdateCheckResult:
    ok: bool
    current_version: str
    latest_version: str = ""
    has_update: bool = False
    release_url: str = RELEASES_PAGE_URL
    release_notes: str = ""
    summary_items: list[str] = field(default_factory=list)
    important_notice: str = ""
    asset_name: str = ""
    asset_url: str = ""
    asset_size: int = 0
    sha256_url: str = ""
    summary_url: str = ""
    published_at: str = ""
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_version_str(raw: str) -> str:
    """规范化版本字符串，去除前导 v/V 与首尾空白。"""
    s = (raw or "").strip()
    if s.lower().startswith("v"):
        s = s[1:].strip()
    return s


def parse_version(raw: str) -> tuple[int, ...]:
    """将版本号（如 'v2.4.0' 或 '2.1.0-beta1'）解析为可比较的整数元组。"""
    clean = normalize_version_str(raw)
    if not clean:
        return (0,)
    core = re.split(r"[-+]", clean, maxsplit=1)[0]
    nums = [int(m) for m in re.findall(r"\d+", core)]
    return tuple(nums) if nums else (0,)


def is_newer_version(latest: str, current: str) -> bool:
    """判断 latest 是否严格高于 current。"""
    a = list(parse_version(latest))
    b = list(parse_version(current))
    max_len = max(len(a), len(b))
    a.extend([0] * (max_len - len(a)))
    b.extend([0] * (max_len - len(b)))
    return tuple(a) > tuple(b)


def select_release_asset(assets: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """从 GitHub Release assets 中挑选 BattDock 的 Windows 便携版 HTTPS ZIP 包（排除旧版桥接包）。"""
    zip_assets = [
        a for a in (assets or [])
        if isinstance(a, dict)
        and str(a.get("name", "")).lower().endswith(".zip")
        and str(a.get("browser_download_url", "")).startswith("https://")
    ]
    if not zip_assets:
        return None
    for a in zip_assets:
        name = str(a.get("name", "")).lower()
        if "battdock" in name and "portable" in name and "bridge" not in name:
            return a
    for a in zip_assets:
        name = str(a.get("name", "")).lower()
        if "battdock" in name and "bridge" not in name:
            return a
    for a in zip_assets:
        name = str(a.get("name", "")).lower()
        if "win64" in name or "windows" in name:
            return a
    return zip_assets[0]


def select_checksum_asset(assets: list[dict[str, Any]]) -> str:
    """查找 Release 中随附的 SHA256SUMS.txt 校验文件 HTTPS 地址。"""
    for a in (assets or []):
        if not isinstance(a, dict):
            continue
        name = str(a.get("name", "")).lower()
        url = str(a.get("browser_download_url", ""))
        if name in ("sha256sums.txt", "checksums.txt") and url.startswith("https://"):
            return url
    return ""


def select_summary_asset(assets: list[dict[str, Any]]) -> str:
    """查找 Release 中随附的机器可读简明更新摘要 update-summary.json 地址。"""
    for a in (assets or []):
        if not isinstance(a, dict):
            continue
        name = str(a.get("name", "")).lower()
        url = str(a.get("browser_download_url", ""))
        if name == "update-summary.json" and url.startswith("https://"):
            return url
    return ""


def _strip_markdown_and_tech_noise(line: str) -> str:
    """去除原始 Markdown 标记、HTML 标签、代码标识符与文件路径，输出自然中文短句。"""
    s = (line or "").strip()
    s = re.sub(r"<!--.*?-->", "", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"`[^`]*`", "", s)
    s = re.sub(r"[*_~#>]+", "", s)
    s = re.sub(r"^\s*[-•·\d.、]+\s*", "", s)
    # 去除括号中纯英文文件/路径/哈希注释，如（updater.py）
    s = re.sub(r"[（(]\s*[A-Za-z0-9_./\\-]+\.(?:py|js|html|css|json|bat|ps1|exe|zip)\s*[）)]", "", s)
    s = re.sub(r"\s+", " ", s).strip(" ：:;-—。")
    return s


def extract_user_summary(body: str, max_items: int = 5) -> tuple[list[str], str]:
    """从 Release 正文中提取面向普通用户的简明摘要（3-5 条、无 Markdown、无技术路径）。

    优先级：
    1. 正文内嵌结构化 JSON 块（`<!-- BATTDOCK_SUMMARY_START {...} BATTDOCK_SUMMARY_END -->`）；
    2. 兼容历史 Release：从要点行中自动去噪提炼前 3-5 条用户可感知变更。
    """
    text = body or ""
    # 1. 优先解析结构化摘要块
    m = re.search(
        r"<!--\s*BATTDOCK_SUMMARY_START\s*(\{.*?\})\s*BATTDOCK_SUMMARY_END\s*-->",
        text,
        flags=re.DOTALL,
    )
    if m:
        try:
            obj = json.loads(m.group(1))
            if isinstance(obj, dict):
                raw_items = obj.get("summary") or obj.get("items") or []
                clean_items = [_strip_markdown_and_tech_noise(str(x)) for x in raw_items]
                clean_items = [x for x in clean_items if x][:max_items]
                notice = _strip_markdown_and_tech_noise(str(obj.get("important_notice") or ""))
                if clean_items:
                    return clean_items, notice
        except Exception:
            pass

    # 2. 兼容无结构化块的历史 Release：移除代码块后提取简明条目
    stripped = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    items: list[str] = []
    seen: set[str] = set()
    for raw_line in stripped.splitlines():
        line = raw_line.strip()
        if not line.startswith(("-", "*", "•")):
            continue
        cleaned = _strip_markdown_and_tech_noise(line)
        if not cleaned or len(cleaned) < 4:
            continue
        # 若为“标题：冗长解释”格式，仅取简明核心短语
        if "：" in cleaned and len(cleaned) > 26:
            head = cleaned.split("：", 1)[0].strip()
            if 4 <= len(head) <= 26:
                cleaned = head
        if len(cleaned) > 28:
            cleaned = cleaned[:26].rstrip("，,、；; ") + "…"
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            items.append(cleaned)
        if len(items) >= max_items:
            break

    return items, ""


def fetch_remote_summary_json(
    summary_url: str,
    timeout: float = 6.0,
    update_source: str = UPDATE_SOURCE_AUTO,
    custom_mirror: str = "",
) -> tuple[list[str], str]:
    """若 Release 随附 update-summary.json，按加速线路拉取其中的结构化用户摘要与重要提示。"""
    candidates = build_candidate_urls(summary_url, update_source=update_source, custom_mirror=custom_mirror)
    for _label, url in candidates:
        req = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}-Updater/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                obj = json.loads(resp.read().decode("utf-8", errors="replace"))
            if isinstance(obj, dict):
                raw_items = obj.get("summary") or []
                clean = [_strip_markdown_and_tech_noise(str(x)) for x in raw_items if str(x).strip()][:5]
                notice = _strip_markdown_and_tech_noise(str(obj.get("important_notice") or ""))
                if clean or notice:
                    return clean, notice
        except Exception:
            continue
    return [], ""


def parse_sha256_manifest(text: str) -> dict[str, str]:
    """解析标准 `sha256  filename` 校验清单，返回 {小写文件名: 小写64位hex}。"""
    result: dict[str, str] = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+)$", line)
        if m:
            digest = m.group(1).lower()
            fname = Path(m.group(2).strip()).name.lower()
            result[fname] = digest
    return result


def compute_file_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        while True:
            chunk = f.read(131072)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def verify_downloaded_sha256(
    file_path: Path,
    asset_name: str,
    sha256_url: str,
    timeout: float = 10.0,
    update_source: str = UPDATE_SOURCE_AUTO,
    custom_mirror: str = "",
) -> Optional[bool]:
    """如存在 SHA256SUMS.txt，则核对下载文件哈希（支持国内镜像回退读取校验文件）。返回 True=通过，False=不匹配，None=未提供。"""
    candidates = build_candidate_urls(sha256_url, update_source=update_source, custom_mirror=custom_mirror)
    manifest_text = ""
    for _label, url in candidates:
        req = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}-Updater/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                txt = resp.read().decode("utf-8", errors="replace")
            if parse_sha256_manifest(txt):
                manifest_text = txt
                break
        except Exception:
            continue
    if not manifest_text:
        return None
    table = parse_sha256_manifest(manifest_text)
    expected = table.get(Path(asset_name or file_path.name).name.lower())
    if not expected:
        return None
    actual = compute_file_sha256(file_path)
    return actual == expected


def parse_github_release_payload(payload: dict[str, Any], current_version: str) -> UpdateCheckResult:
    """解析 GitHub Releases API JSON 负载（自动过滤 draft 与 prerelease，提取简明用户摘要）。"""
    cur = normalize_version_str(current_version)
    if payload.get("draft") or payload.get("prerelease"):
        return UpdateCheckResult(
            ok=True,
            current_version=cur,
            latest_version=cur,
            has_update=False,
            release_url=RELEASES_PAGE_URL,
            error="",
        )

    tag = str(payload.get("tag_name") or payload.get("name") or "").strip()
    latest = normalize_version_str(tag)
    html_url = str(payload.get("html_url") or RELEASES_PAGE_URL).strip() or RELEASES_PAGE_URL
    body = str(payload.get("body") or "").strip()
    published_at = str(payload.get("published_at") or "").strip()
    assets = payload.get("assets") or []
    asset = select_release_asset(assets)
    sha256_url = select_checksum_asset(assets)
    summary_url = select_summary_asset(assets)
    summary_items, important_notice = extract_user_summary(body)
    has_upd = bool(latest) and is_newer_version(latest, cur)

    return UpdateCheckResult(
        ok=True,
        current_version=cur,
        latest_version=latest or cur,
        has_update=has_upd,
        release_url=html_url,
        release_notes=body[:1500],
        summary_items=summary_items,
        important_notice=important_notice,
        asset_name=str(asset.get("name", "")) if asset else "",
        asset_url=str(asset.get("browser_download_url", "")) if asset else "",
        asset_size=int(asset.get("size", 0) or 0) if asset else 0,
        sha256_url=sha256_url,
        summary_url=summary_url,
        published_at=published_at,
        error="",
    )


def _check_via_mirror_summary(
    cur: str,
    timeout: float,
    update_source: str,
    custom_mirror: str,
) -> Optional[UpdateCheckResult]:
    """纯国内加速通道检查更新：通过 releases/latest/download/update-summary.json 获取最新版本，免直连 api.github.com。"""
    latest_summary_url = f"{LATEST_DOWNLOAD_BASE}/update-summary.json"
    candidates = build_candidate_urls(
        latest_summary_url,
        update_source=update_source,
        custom_mirror=custom_mirror,
    )
    for _label, url in candidates:
        req = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}/{cur or '2.6'}"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                obj = json.loads(resp.read().decode("utf-8", errors="replace"))
            if not isinstance(obj, dict):
                continue
            latest = normalize_version_str(str(obj.get("version") or ""))
            if not latest:
                continue
            raw_items = obj.get("summary") or []
            clean_items = [_strip_markdown_and_tech_noise(str(x)) for x in raw_items if str(x).strip()][:5]
            notice = _strip_markdown_and_tech_noise(str(obj.get("important_notice") or ""))
            asset_name = str(obj.get("asset_name") or f"{APP_NAME}-v{latest}-Windows-x64-Portable.zip").strip()
            asset_size = int(obj.get("asset_size") or 0)
            tag_base = f"{GITHUB_REPO_URL}/releases/download/v{latest}"
            return UpdateCheckResult(
                ok=True,
                current_version=cur,
                latest_version=latest,
                has_update=is_newer_version(latest, cur),
                release_url=f"{GITHUB_REPO_URL}/releases/tag/v{latest}",
                release_notes="\n".join(f"• {x}" for x in clean_items),
                summary_items=clean_items,
                important_notice=notice,
                asset_name=asset_name,
                asset_url=f"{tag_base}/{asset_name}",
                asset_size=asset_size,
                sha256_url=f"{tag_base}/SHA256SUMS.txt",
                summary_url=f"{tag_base}/update-summary.json",
                published_at=str(obj.get("published_at") or ""),
                error="",
            )
        except Exception:
            continue
    return None


def check_for_update(
    current_version: str,
    timeout: float = 10.0,
    update_source: str = UPDATE_SOURCE_AUTO,
    custom_mirror: str = "",
) -> UpdateCheckResult:
    """请求最新稳定版本信息：默认国内高速通道优先，失败静默回退 GitHub 官方接口。"""
    cur = normalize_version_str(current_version)
    src = (update_source or UPDATE_SOURCE_AUTO).strip().lower()

    if src in (UPDATE_SOURCE_AUTO, UPDATE_SOURCE_CN, UPDATE_SOURCE_CUSTOM):
        mir_src = UPDATE_SOURCE_CN if src == UPDATE_SOURCE_AUTO else src
        mir_res = _check_via_mirror_summary(cur, min(timeout, 6.0), mir_src, custom_mirror)
        if mir_res is not None:
            return mir_res
        if src == UPDATE_SOURCE_CN:
            return UpdateCheckResult(ok=False, current_version=cur, error="无法连接更新服务器，请稍后重试。")

    req = urllib.request.Request(
        LATEST_RELEASE_API,
        headers={
            "User-Agent": f"{APP_NAME}/{cur or '2.7'}",
            "Accept": "application/vnd.github+json",
        },
    )
    api_err: Optional[str] = None
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            if not isinstance(data, dict):
                api_err = "更新接口返回数据格式异常。"
            else:
                res = parse_github_release_payload(data, cur)
                if res.ok and res.summary_url and (not res.summary_items or not res.important_notice):
                    ext_items, ext_notice = fetch_remote_summary_json(
                        res.summary_url,
                        timeout=6.0,
                        update_source=src,
                        custom_mirror=custom_mirror,
                    )
                    if ext_items:
                        res.summary_items = ext_items
                    if ext_notice and not res.important_notice:
                        res.important_notice = ext_notice
                return res
    except urllib.error.HTTPError as e:
        if e.code == 404:
            api_err = "尚未发布正式版本。"
        elif e.code == 403:
            api_err = "更新接口请求频率受限，请稍后再试。"
        else:
            api_err = f"检查更新失败（HTTP {e.code}）。"
    except (urllib.error.URLError, TimeoutError, OSError):
        api_err = "无法连接更新服务器，请检查网络连接或稍后重试。"
    except Exception as e:
        api_err = f"检查更新出错：{e}"

    return UpdateCheckResult(ok=False, current_version=cur, error=api_err or "检查更新失败。")


class _SlowUpdateDownload(RuntimeError):
    """连续低速且存在备用节点时，结束当前下载并切源。"""


class _RangeUnsupportedError(RuntimeError):
    """服务端实际不支持 Range 分片（例如返回 200），需回退单线程流式下载。"""


class _SlidingSpeedGuard:
    """线程安全的滑动窗口下载速率监控与低速熔断器。"""

    def __init__(
        self,
        total_size: int,
        has_fallback: bool,
        window_sec: float = SLOW_DOWNLOAD_WINDOW_SEC,
        min_bps: float = SLOW_DOWNLOAD_MIN_BPS,
        on_progress: Optional[Callable[[int, int], None]] = None,
    ) -> None:
        self._lock = threading.Lock()
        self._total = int(total_size or 0)
        self._has_fallback = bool(has_fallback)
        self._window_sec = max(0.5, float(window_sec))
        self._min_bps = max(1.0, float(min_bps))
        self._on_progress = on_progress
        self._downloaded = 0
        self._samples: deque[tuple[float, int]] = deque()
        self._started_ts: Optional[float] = None

    @property
    def downloaded(self) -> int:
        with self._lock:
            return self._downloaded

    def reset_start(self, now: Optional[float] = None) -> None:
        ts = time.monotonic() if now is None else float(now)
        with self._lock:
            self._started_ts = ts
            self._samples.clear()
            self._samples.append((ts, self._downloaded))

    def record(self, nbytes: int, total_override: int = 0) -> None:
        now = time.monotonic()
        report_done = 0
        report_total = 0
        slow_triggered = False
        with self._lock:
            if total_override > 0 and self._total <= 0:
                self._total = int(total_override)
            if self._started_ts is None:
                self._started_ts = now
                self._samples.append((now, 0))
            self._downloaded += int(nbytes)
            report_done = self._downloaded
            report_total = self._total
            if self._has_fallback and (self._total <= 0 or self._downloaded < self._total):
                self._samples.append((now, self._downloaded))
                cutoff = now - self._window_sec
                while len(self._samples) >= 2 and self._samples[1][0] <= cutoff:
                    self._samples.popleft()
                base_ts, base_bytes = self._samples[0]
                elapsed = now - base_ts
                if elapsed >= self._window_sec:
                    rate = (self._downloaded - base_bytes) / elapsed
                    if rate < self._min_bps:
                        slow_triggered = True
        if self._on_progress:
            self._on_progress(report_done, report_total)
        if slow_triggered:
            raise _SlowUpdateDownload("更新下载连续低速，自动切换备用节点")


def _probe_url_range_support(url: str, timeout: float) -> tuple[bool, int]:
    """探测单链接是否支持 Range 分片及文件总长度（优先复用测速阶段结果）。"""
    with _PROBE_CAP_LOCK:
        cached = _PROBE_CAPABILITIES.get(url)
    if cached is not None:
        return cached
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"{APP_NAME}-Updater/1.0",
            "Range": "bytes=0-0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=min(timeout, 4.0)) as resp:
            supports_range, total_size = _detect_range_capability(resp)
            with _PROBE_CAP_LOCK:
                _PROBE_CAPABILITIES[url] = (supports_range, total_size)
            return supports_range, total_size
    except Exception:
        return False, 0


def _download_stream_url(
    url: str,
    part_path: Path,
    expected_size: int,
    on_progress: Optional[Callable[[int, int], None]],
    cancel_event: Optional[threading.Event],
    timeout: float,
    fallback_rate: float = 0.0,
) -> int:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": f"{APP_NAME}-Updater/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp, part_path.open("wb") as f:
        total_hdr = resp.headers.get("Content-Length")
        total = int(total_hdr) if (total_hdr and total_hdr.isdigit()) else int(expected_size or 0)
        guard = _SlidingSpeedGuard(
            total_size=expected_size or total,
            has_fallback=fallback_rate > 0,
            on_progress=on_progress,
        )
        guard.reset_start()
        if on_progress:
            on_progress(0, total)
        while True:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("更新下载已取消")
            chunk = resp.read1(65536)
            if not chunk:
                break
            f.write(chunk)
            guard.record(len(chunk), total_override=total)
    downloaded = guard.downloaded
    if downloaded <= 0 or (expected_size > 0 and downloaded < int(expected_size * 0.9)):
        raise RuntimeError("更新包下载不完整，请重试")
    return downloaded


def _download_multipart_url(
    url: str,
    part_path: Path,
    total_size: int,
    on_progress: Optional[Callable[[int, int], None]],
    cancel_event: Optional[threading.Event],
    timeout: float,
    fallback_rate: float = 0.0,
    workers: int = MULTIPART_WORKERS,
) -> int:
    """使用纯标准库 4 线程 HTTP Range 分片并发下载，支持低速熔断与无泄漏中止。"""
    num_parts = max(1, min(int(workers or MULTIPART_WORKERS), total_size // (64 * 1024)))
    if num_parts <= 1:
        raise _RangeUnsupportedError("文件体积较小，直接单线程下载")

    base_chunk = total_size // num_parts
    ranges: list[tuple[int, int, int]] = []
    for idx in range(num_parts):
        start = idx * base_chunk
        end = (total_size - 1) if idx == num_parts - 1 else (start + base_chunk - 1)
        ranges.append((idx, start, end))

    seg_paths = [part_path.with_name(f"{part_path.name}.seg{idx}") for idx, _, _ in ranges]
    abort_event = threading.Event()
    resp_lock = threading.Lock()
    active_resps: set[Any] = set()
    guard = _SlidingSpeedGuard(
        total_size=total_size,
        has_fallback=fallback_rate > 0,
        on_progress=on_progress,
    )
    guard.reset_start()
    if on_progress:
        on_progress(0, total_size)

    def _abort_all() -> None:
        abort_event.set()
        with resp_lock:
            resps = list(active_resps)
        for r in resps:
            try:
                r.close()
            except Exception:
                pass

    def _fetch_segment(idx: int, start: int, end: int) -> int:
        seg_file = seg_paths[idx]
        expected_len = end - start + 1
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": f"{APP_NAME}-Updater/1.0",
                "Range": f"bytes={start}-{end}",
            },
        )
        written = 0
        resp = None
        try:
            if abort_event.is_set() or (cancel_event is not None and cancel_event.is_set()):
                return 0
            resp = urllib.request.urlopen(req, timeout=timeout)
            with resp_lock:
                active_resps.add(resp)
            if getattr(resp, "status", 200) != 206:
                raise _RangeUnsupportedError(f"分片请求返回 HTTP {getattr(resp, 'status', 200)}，不支持 Range")
            with seg_file.open("wb") as sf:
                while written < expected_len:
                    if cancel_event is not None and cancel_event.is_set():
                        raise RuntimeError("更新下载已取消")
                    if abort_event.is_set():
                        return written
                    read_size = min(65536, expected_len - written)
                    chunk = resp.read1(read_size)
                    if not chunk:
                        break
                    sf.write(chunk)
                    written += len(chunk)
                    guard.record(len(chunk))
        except Exception:
            _abort_all()
            raise
        finally:
            if resp is not None:
                with resp_lock:
                    active_resps.discard(resp)
                try:
                    resp.close()
                except Exception:
                    pass
        if abort_event.is_set():
            return written
        if written != expected_len:
            _abort_all()
            raise RuntimeError(f"分片 {idx} 下载不完整（{written}/{expected_len}）")
        return written

    first_error: Optional[Exception] = None
    try:
        with ThreadPoolExecutor(max_workers=num_parts, thread_name_prefix="BattDock-DlSeg") as pool:
            futs = [pool.submit(_fetch_segment, idx, start, end) for idx, start, end in ranges]
            for fut in as_completed(futs):
                try:
                    fut.result()
                except Exception as exc:
                    if first_error is None or isinstance(exc, (_SlowUpdateDownload, _RangeUnsupportedError)):
                        first_error = exc
                    _abort_all()
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("更新下载已取消")
        if first_error is not None:
            raise first_error

        total_merged = 0
        with part_path.open("wb") as out_f:
            for seg_file in seg_paths:
                with seg_file.open("rb") as sf:
                    while True:
                        buf = sf.read(262144)
                        if not buf:
                            break
                        out_f.write(buf)
                        total_merged += len(buf)
        if total_merged != total_size:
            raise RuntimeError(f"分片拼接大小不匹配（{total_merged}/{total_size}）")
        return total_merged
    finally:
        for seg_file in seg_paths:
            try:
                if seg_file.exists():
                    seg_file.unlink()
            except OSError:
                pass


def _download_single_url(
    url: str,
    part_path: Path,
    expected_size: int,
    on_progress: Optional[Callable[[int, int], None]],
    cancel_event: Optional[threading.Event],
    timeout: float,
    fallback_rate: float = 0.0,
) -> int:
    supports_range, probed_total = _probe_url_range_support(url, timeout=timeout)
    effective_total = probed_total or int(expected_size or 0)
    if supports_range and effective_total >= MULTIPART_MIN_SIZE:
        try:
            return _download_multipart_url(
                url=url,
                part_path=part_path,
                total_size=effective_total,
                on_progress=on_progress,
                cancel_event=cancel_event,
                timeout=timeout,
                fallback_rate=fallback_rate,
                workers=MULTIPART_WORKERS,
            )
        except _RangeUnsupportedError:
            pass  # 平滑退回单线程流式下载
    return _download_stream_url(
        url=url,
        part_path=part_path,
        expected_size=expected_size,
        on_progress=on_progress,
        cancel_event=cancel_event,
        timeout=timeout,
        fallback_rate=fallback_rate,
    )


def download_update_asset(
    asset_url: str,
    dest_zip: Path,
    expected_size: int = 0,
    on_progress: Optional[Callable[[int, int], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    timeout: float = 25.0,
    update_source: str = UPDATE_SOURCE_AUTO,
    custom_mirror: str = "",
    on_source_change: Optional[Callable[[str], None]] = None,
    probe_mirrors: bool = True,
) -> Path:
    """仅通过 HTTPS 下载 Release ZIP 压缩包：并发真实带宽测速、4 线程 Range 分片下载、低速熔断切源与自动退回单流。"""
    if not asset_url.startswith("https://"):
        raise ValueError("出于安全限制，仅允许通过 HTTPS 下载更新包")

    candidates = build_candidate_urls(asset_url, update_source=update_source, custom_mirror=custom_mirror)
    if not candidates:
        raise ValueError("未找到可用的 HTTPS 下载地址")
    with _PROBE_CAP_LOCK:
        for _lbl, u in candidates:
            _PROBE_CAPABILITIES.pop(u, None)
    ranked = (
        _measure_candidate_urls(candidates, probe_timeout=3.5)
        if probe_mirrors else [(0.0, item) for item in candidates]
    )

    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest_zip.with_suffix(".zip.part")
    last_error: Optional[Exception] = None
    slow_retried: set[str] = set()

    # 单调进度包装，确保切源重下时 UI 进度平滑不倒退
    progress_lock = threading.Lock()
    high_water = [0]

    def _monotonic_progress(done: int, total: int) -> None:
        if not on_progress:
            return
        with progress_lock:
            eff_done = max(int(done), high_water[0])
            if total > 0:
                eff_done = min(eff_done, int(total))
            high_water[0] = eff_done
        on_progress(eff_done, total)

    progress_cb = _monotonic_progress if on_progress is not None else None

    for index, (rate, (label, url)) in enumerate(ranked):
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("更新下载已取消")
        if on_source_change:
            on_source_change(label)
        has_next = (index + 1 < len(ranked)) and (url not in slow_retried)
        next_rate = ranked[index + 1][0] if index + 1 < len(ranked) else 0.0
        fallback_rate = (next_rate if next_rate > 0 else 1.0) if has_next else 0.0
        try:
            _download_single_url(
                url=url,
                part_path=part_path,
                expected_size=expected_size,
                on_progress=progress_cb,
                cancel_event=cancel_event,
                timeout=timeout,
                fallback_rate=fallback_rate,
            )
            if dest_zip.exists():
                dest_zip.unlink()
            part_path.replace(dest_zip)
            return dest_zip
        except Exception as exc:
            try:
                if part_path.exists():
                    part_path.unlink()
            except OSError:
                pass
            for seg_file in part_path.parent.glob(f"{part_path.name}.seg*"):
                try:
                    if seg_file.is_file():
                        seg_file.unlink()
                except OSError:
                    pass
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError("更新下载已取消") from exc
            if isinstance(exc, _SlowUpdateDownload) and url not in slow_retried:
                # 若所有备用节点均失败，允许该低速节点作为保底完成下载（不再二次熔断）。
                slow_retried.add(url)
                ranked.append((0.0, (label, url)))
            last_error = exc
            continue

    raise RuntimeError(f"所有更新下载节点均不可用：{last_error}") from last_error


def extract_and_verify_update(
    zip_path: Path,
    extract_dir: Path,
    exe_name: str = APP_EXE_NAME,
) -> Path:
    """校验 ZIP 完整性与路径安全性（防 Zip Slip），解压并返回包含主程序的根目录。"""
    if extract_dir.exists():
        shutil.rmtree(extract_dir, ignore_errors=True)
    extract_dir.mkdir(parents=True, exist_ok=True)
    root_resolved = extract_dir.resolve()

    with zipfile.ZipFile(zip_path, "r") as zf:
        bad_member = zf.testzip()
        if bad_member is not None:
            raise ValueError(f"更新压缩包损坏：{bad_member}")
        for info in zf.infolist():
            dest = (extract_dir / info.filename).resolve()
            if root_resolved != dest and root_resolved not in dest.parents:
                raise ValueError(f"检测到不安全的压缩包路径：{info.filename}")
        zf.extractall(extract_dir)

    direct_exe = extract_dir / exe_name
    if direct_exe.is_file():
        return extract_dir
    for candidate in extract_dir.rglob(exe_name):
        if candidate.is_file():
            return candidate.parent
    raise FileNotFoundError(f"更新包中未找到主程序 {exe_name}")


def cleanup_update_work_dir(work_root: Optional[Path]) -> bool:
    """即时清理失败、取消或校验未通过的临时下载/分片/解压工作目录。"""
    if work_root is None:
        return False
    p = Path(work_root)
    if not p.exists():
        return False
    try:
        if p.is_symlink():
            p.unlink(missing_ok=True)
            return True
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        else:
            p.unlink(missing_ok=True)
        return not p.exists()
    except OSError:
        return False


def _is_pid_alive(pid: int) -> bool:
    """安全检测指定 PID 进程是否仍在运行（仅查询退出码，绝不强杀无关进程）。"""
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            k32 = ctypes.windll.kernel32
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            STILL_ACTIVE = 259
            h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if not h:
                err = int(k32.GetLastError())
                return err == 5  # ERROR_ACCESS_DENIED 保守视为存活
            try:
                code = wintypes.DWORD(0)
                if k32.GetExitCodeProcess(wintypes.HANDLE(h), ctypes.byref(code)):
                    return int(code.value) == STILL_ACTIVE
                return False
            finally:
                k32.CloseHandle(wintypes.HANDLE(h))
        except Exception:
            return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return True


def cleanup_legacy_shortcuts(
    desktop_dir: Optional[Path] = None,
    programs_dir: Optional[Path] = None,
) -> list[str]:
    """清理旧版 VGNMouseBattery 桌面与开始菜单遗留快捷方式（绝不触碰 BattDock.lnk）。"""
    removed: list[str] = []
    candidates: list[Path] = []
    if desktop_dir is not None:
        candidates.append(Path(desktop_dir) / "VGNMouseBattery.lnk")
    else:
        user_prof = os.environ.get("USERPROFILE", "")
        if user_prof:
            candidates.append(Path(user_prof) / "Desktop" / "VGNMouseBattery.lnk")
    if programs_dir is not None:
        candidates.append(Path(programs_dir) / "VGNMouseBattery.lnk")
    else:
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            candidates.append(
                Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "VGNMouseBattery.lnk"
            )
    for lnk in candidates:
        try:
            if lnk.is_file() and not lnk.is_symlink():
                lnk.unlink()
                removed.append(str(lnk))
        except OSError:
            pass
    return removed


def cleanup_stale_update_artifacts(
    app_dir: Optional[Path] = None,
    temp_dir: Optional[Path] = None,
    *,
    min_age_sec: float = 12.0,
    now_ts: Optional[float] = None,
    active_pids: Optional[set[int]] = None,
) -> dict[str, list[str]]:
    """启动自愈扫尾：仅按严格白名单清理异常中断遗留的同盘回滚目录与系统临时更新目录/脚本。

    安全红线：
    - 仅匹配 `._battdock_rollback_<pid>`、`BattDockUpdate_<pid>`、`battdock_apply_update_<pid>.ps1`
      以及 `BattDock-*.zip.part*` 临时分片；
    - 绝不触碰 `config.json`、`custom_icons/`、`hid_diagnostics.log`、`_internal/`、`BattDock.exe`
      或任何用户无关文件；
    - 对仍在运行或处于宽限期内的进程产物一律跳过。
    """
    removed_rollback: list[str] = []
    removed_temp_dirs: list[str] = []
    removed_temp_files: list[str] = []
    cur_pid = os.getpid()
    now = float(time.time() if now_ts is None else now_ts)
    grace = max(0.0, float(min_age_sec))

    def _pid_active(pid: int) -> bool:
        if pid == cur_pid:
            return True
        if active_pids is not None:
            return pid in active_pids
        return _is_pid_alive(pid)

    re_rollback = re.compile(r"^\._battdock_rollback_(\d+)$")
    re_work_dir = re.compile(r"^BattDockUpdate_(\d+)$")
    re_ps1 = re.compile(r"^battdock_apply_update_(\d+)\.ps1$")
    re_part = re.compile(r"^BattDock-.*\.zip\.part(?:\.seg\d+)?$")

    if app_dir is not None:
        app_path = Path(app_dir)
        if app_path.is_dir():
            try:
                entries = list(app_path.iterdir())
            except OSError:
                entries = []
            for entry in entries:
                if entry.is_symlink() or not entry.is_dir():
                    continue
                m = re_rollback.match(entry.name)
                if not m:
                    continue
                pid = int(m.group(1))
                if _pid_active(pid):
                    continue
                try:
                    age = max(0.0, now - float(entry.stat().st_mtime))
                except OSError:
                    continue
                if age < grace:
                    continue
                shutil.rmtree(entry, ignore_errors=True)
                if not entry.exists():
                    removed_rollback.append(str(entry))

    tmp_path = Path(temp_dir) if temp_dir is not None else Path(tempfile.gettempdir())
    if tmp_path.is_dir():
        try:
            t_entries = list(tmp_path.iterdir())
        except OSError:
            t_entries = []
        for entry in t_entries:
            if entry.is_symlink():
                continue
            name = entry.name
            m_dir = re_work_dir.match(name)
            if m_dir and entry.is_dir():
                pid = int(m_dir.group(1))
                if _pid_active(pid):
                    continue
                try:
                    age = max(0.0, now - float(entry.stat().st_mtime))
                except OSError:
                    continue
                if age < grace:
                    continue
                shutil.rmtree(entry, ignore_errors=True)
                if not entry.exists():
                    removed_temp_dirs.append(str(entry))
                continue

            m_ps1 = re_ps1.match(name)
            if m_ps1 and entry.is_file():
                pid = int(m_ps1.group(1))
                if _pid_active(pid):
                    continue
                try:
                    age = max(0.0, now - float(entry.stat().st_mtime))
                except OSError:
                    continue
                if age < grace:
                    continue
                try:
                    entry.unlink(missing_ok=True)
                    if not entry.exists():
                        removed_temp_files.append(str(entry))
                except OSError:
                    pass
                continue

            if re_part.match(name) and entry.is_file():
                try:
                    age = max(0.0, now - float(entry.stat().st_mtime))
                except OSError:
                    continue
                if age < grace:
                    continue
                try:
                    entry.unlink(missing_ok=True)
                    if not entry.exists():
                        removed_temp_files.append(str(entry))
                except OSError:
                    pass

    return {
        "removed_rollback_dirs": removed_rollback,
        "removed_temp_dirs": removed_temp_dirs,
        "removed_temp_files": removed_temp_files,
    }


def build_windows_updater_script(
    staged_dir: Path,
    target_dir: Path,
    pid: int,
    exe_name: str = APP_EXE_NAME,
    work_root: Optional[Path] = None,
    relaunch_args: str = "",
) -> str:
    """生成同盘回滚、安全替换、清理遗留与自动重启新版 BattDock.exe 的 PowerShell 更新脚本。"""
    cleanup_root = work_root or staged_dir.parent

    def _ps_quote(p: Path) -> str:
        return "'" + str(p.resolve()).replace("'", "''") + "'"

    arg_line = (
        f"$newProc = Start-Process -FilePath $NewExe -ArgumentList '{relaunch_args}' -WorkingDirectory $TargetDir -PassThru"
        if relaunch_args
        else "$newProc = Start-Process -FilePath $NewExe -WorkingDirectory $TargetDir -PassThru"
    )

    return f"""$ErrorActionPreference = 'Stop'
$TargetPid = {int(pid)}
$StagedDir = {_ps_quote(staged_dir)}
$TargetDir = {_ps_quote(target_dir)}
$CleanupDir = {_ps_quote(cleanup_root)}
$ExeName = '{exe_name}'
$LegacyExeName = '{LEGACY_EXE_NAME}'
$LogFile = Join-Path $env:TEMP 'battdock_updater.log'
# 回滚目录必须与 TargetDir 位于同一磁盘卷，彻底避免跨盘 Move-Item 抛出根路径不一致异常
$RollbackDir = Join-Path $TargetDir ('._battdock_rollback_' + $TargetPid)
$ProtectedUserEntries = @('config.json', 'custom_icons', 'hid_diagnostics.log')

function Write-Log([string]$msg) {{
    try {{
        Add-Content -Path $LogFile -Value ("[" + (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + "] " + $msg) -Encoding UTF8
    }} catch {{}}
}}

function Remove-TreeWithRetry([string]$pathToRemove, [int]$maxTries = 10) {{
    if (-not $pathToRemove) {{ return }}
    for ($i = 0; $i -lt $maxTries; $i++) {{
        if (-not (Test-Path $pathToRemove)) {{ return }}
        try {{
            Remove-Item -Path $pathToRemove -Recurse -Force -ErrorAction Stop
            if (-not (Test-Path $pathToRemove)) {{ return }}
        }} catch {{
            Start-Sleep -Milliseconds 250
        }}
    }}
    try {{ if (Test-Path $pathToRemove) {{ Remove-Item -Path $pathToRemove -Recurse -Force -ErrorAction SilentlyContinue }} }} catch {{}}
}}

Write-Log "开始应用 BattDock 更新：$StagedDir -> $TargetDir (等待 PID=$TargetPid 退出)"

# 1. 等待旧进程安全退出（最多 10 秒，超时则温和强制结束）
for ($i = 0; $i -lt 40; $i++) {{
    $proc = Get-Process -Id $TargetPid -ErrorAction SilentlyContinue
    if (-not $proc) {{ break }}
    Start-Sleep -Milliseconds 250
}}
$proc = Get-Process -Id $TargetPid -ErrorAction SilentlyContinue
if ($proc) {{
    try {{ Stop-Process -Id $TargetPid -Force -ErrorAction SilentlyContinue }} catch {{}}
    Start-Sleep -Milliseconds 500
}}
# 额外等待 WebView2 / CLR 文件句柄完全释放
Start-Sleep -Milliseconds 400

# 2. 在同盘建立回滚目录（仅移出本软件自身程序文件及待覆盖项，绝不触碰用户配置、自定义头像或无关文件）
if (Test-Path $RollbackDir) {{ Remove-TreeWithRetry $RollbackDir 5 }}
New-Item -ItemType Directory -Path $RollbackDir -Force | Out-Null

$CurExe = Join-Path $TargetDir $ExeName
$CurInternal = Join-Path $TargetDir '_internal'
$BackedUp = $false
$StagedTopNames = @(Get-ChildItem -Path $StagedDir -Force | ForEach-Object {{ $_.Name }})

for ($try = 0; $try -lt 15; $try++) {{
    try {{
        if ((Test-Path $CurInternal) -and (-not (Test-Path (Join-Path $RollbackDir '_internal')))) {{
            Move-Item -Path $CurInternal -Destination (Join-Path $RollbackDir '_internal') -Force
        }}
        if ((Test-Path $CurExe) -and (-not (Test-Path (Join-Path $RollbackDir $ExeName)))) {{
            Move-Item -Path $CurExe -Destination (Join-Path $RollbackDir $ExeName) -Force
        }}
        foreach ($itemName in $StagedTopNames) {{
            if (($itemName -eq $ExeName) -or ($itemName -eq '_internal') -or ($ProtectedUserEntries -contains $itemName)) {{ continue }}
            $curItem = Join-Path $TargetDir $itemName
            $bakItem = Join-Path $RollbackDir $itemName
            if ((Test-Path $curItem) -and (-not (Test-Path $bakItem))) {{
                Move-Item -Path $curItem -Destination $bakItem -Force
            }}
        }}
        $BackedUp = $true
        Write-Log "旧版文件已同盘移入回滚区（第 $($try + 1) 次尝试）"
        break
    }} catch {{
        Write-Log "等待文件锁释放（第 $($try + 1) 次）：$($_.Exception.Message)"
        Start-Sleep -Milliseconds 400
    }}
}}

# 3. 逐项复制新版程序文件（仅替换更新包包含的文件，失败自动完整回滚）
$Applied = $false
if ($BackedUp) {{
    for ($try = 0; $try -lt 10; $try++) {{
        try {{
            Get-ChildItem -Path $StagedDir -Force | ForEach-Object {{
                if ($ProtectedUserEntries -contains $_.Name) {{ return }}
                Copy-Item -Path $_.FullName -Destination $TargetDir -Recurse -Force
            }}
            if (Test-Path (Join-Path $TargetDir $ExeName)) {{
                $Applied = $true
                Write-Log "新版本文件替换成功（第 $($try + 1) 次尝试）"
                break
            }}
        }} catch {{
            Write-Log "复制新版文件重试（第 $($try + 1) 次）：$($_.Exception.Message)"
            Start-Sleep -Milliseconds 400
        }}
    }}
}}

if (-not $Applied) {{
    Write-Log "更新失败，正在自动回滚至原可用版本..."
    try {{
        foreach ($bakItem in (Get-ChildItem -Path $RollbackDir -Force -ErrorAction SilentlyContinue)) {{
            $dstItem = Join-Path $TargetDir $bakItem.Name
            if (Test-Path $dstItem) {{ Remove-TreeWithRetry $dstItem 5 }}
            Move-Item -Path $bakItem.FullName -Destination $dstItem -Force
        }}
        Write-Log "已恢复旧版本"
    }} catch {{
        Write-Log "回滚时发生异常：$($_.Exception.Message)"
    }}
}} else {{
    # 清理旧版残留主程序、旧快捷方式与重复开机自启项
    $LegacyExe = Join-Path $TargetDir $LegacyExeName
    if (Test-Path $LegacyExe) {{ Remove-Item -Path $LegacyExe -Force -ErrorAction SilentlyContinue }}
    try {{
        $DesktopDir = [Environment]::GetFolderPath('Desktop')
        if ($DesktopDir) {{
            $LegacyDesktopLnk = Join-Path $DesktopDir 'VGNMouseBattery.lnk'
            if (Test-Path $LegacyDesktopLnk) {{ Remove-Item -Path $LegacyDesktopLnk -Force -ErrorAction SilentlyContinue }}
        }}
        $ProgramsDir = [Environment]::GetFolderPath('Programs')
        if ($ProgramsDir) {{
            $LegacyProgramsLnk = Join-Path $ProgramsDir 'VGNMouseBattery.lnk'
            if (Test-Path $LegacyProgramsLnk) {{ Remove-Item -Path $LegacyProgramsLnk -Force -ErrorAction SilentlyContinue }}
        }}
    }} catch {{}}
    try {{
        $RunKey = 'HKCU:\\{RUN_REG_PATH}'
        $oldRun = Get-ItemProperty -Path $RunKey -Name '{LEGACY_RUN_VALUE_NAME}' -ErrorAction SilentlyContinue
        if ($oldRun) {{
            $isBg = $oldRun.'{LEGACY_RUN_VALUE_NAME}' -like '*--background*'
            $newExePath = Join-Path $TargetDir $ExeName
            $cmd = if ($isBg) {{ '"' + $newExePath + '" --background' }} else {{ '"' + $newExePath + '"' }}
            Set-ItemProperty -Path $RunKey -Name '{RUN_VALUE_NAME}' -Value $cmd
            Remove-ItemProperty -Path $RunKey -Name '{LEGACY_RUN_VALUE_NAME}' -ErrorAction SilentlyContinue
        }}
    }} catch {{}}
}}

# 4. 自动启动新版（或回滚恢复版）BattDock.exe 并确认进程运行
$NewExe = Join-Path $TargetDir $ExeName
if (Test-Path $NewExe) {{
    Write-Log "正在启动程序：$NewExe"
    {arg_line}
    Start-Sleep -Milliseconds 600
    if ($newProc -and (-not $newProc.HasExited)) {{
        Write-Log "程序已正常运行 (PID=$($newProc.Id))"
    }}
}}

# 5. 确认启动后重试清理全部回滚缓存、下载/分片/解压临时目录与更新脚本，确保零残留
Remove-TreeWithRetry $RollbackDir 10
Remove-TreeWithRetry $CleanupDir 10
try {{ Remove-Item -Path $MyInvocation.MyCommand.Path -Force -ErrorAction SilentlyContinue }} catch {{}}
"""


def launch_windows_updater(
    staged_dir: Path,
    target_dir: Path,
    pid: int,
    exe_name: str = APP_EXE_NAME,
    work_root: Optional[Path] = None,
    relaunch_args: str = "",
) -> Path:
    """生成并启动隐藏 PowerShell 覆盖更新脚本（UTF-8 BOM，同盘回滚，兼容中文路径与任意盘符）。"""
    if sys.platform != "win32":
        raise RuntimeError("仅支持 Windows 平台执行原地自动更新")

    script_path = Path(tempfile.gettempdir()) / f"battdock_apply_update_{os.getpid()}.ps1"
    ps_script = build_windows_updater_script(
        staged_dir=staged_dir,
        target_dir=target_dir,
        pid=pid,
        exe_name=exe_name,
        work_root=work_root,
        relaunch_args=relaunch_args,
    )
    script_path.write_text(ps_script, encoding="utf-8-sig")

    # 注意：Windows 下 CREATE_NO_WINDOW 与 DETACHED_PROCESS 互斥，同时传入会导致 powershell.exe 启动即退出！
    # 使用 CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP + DEVNULL 可稳定隐藏运行并在父进程退出后存活。
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
    subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            str(script_path),
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )
    return script_path
