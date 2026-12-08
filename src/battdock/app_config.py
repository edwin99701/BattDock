"""应用配置持久化、多设备独立偏好与 Windows 开机自启管理（兼容 Win10/11 与 PyInstaller 打包）。"""

from __future__ import annotations

import json
import locale
import os
import shutil
import sys
import threading
import winreg
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

from . import brand as _brand
from .brand import (
    APP_NAME,
    APP_VERSION,
    CONFIG_DIR_NAME,
    LEGACY_CONFIG_DIR_NAME,
    LEGACY_RUN_VALUE_NAME,
    RUN_REG_PATH,
    RUN_VALUE_NAME,
)

APP_AUTHOR = ""
DATA_DIR_ENV_VAR = "BATTDOCK_DATA_DIR"

IS_FROZEN = getattr(sys, "frozen", False)


def parse_cli_data_dir(argv: Optional[list[str] | tuple[str, ...]] = None) -> str:
    """从命令行参数提取显式 --data-dir <path> 或 --data-dir=<path> 覆盖路径。"""
    args = list(sys.argv[1:] if argv is None else argv)
    for idx, tok in enumerate(args):
        if tok.startswith("--data-dir="):
            val = tok.split("=", 1)[1].strip()
            if val:
                return val
        elif tok == "--data-dir" and idx + 1 < len(args):
            val = str(args[idx + 1] or "").strip()
            if val:
                return val
    return ""


def resolve_data_dir(
    *,
    argv: Optional[list[str] | tuple[str, ...]] = None,
    env: Optional[dict[str, str]] = None,
    is_frozen: Optional[bool] = None,
    app_dir: Optional[Path] = None,
    config_dir_name: Optional[str] = None,
    app_version: Optional[str] = None,
) -> tuple[Path, bool]:
    """解析用户配置与历史数据目录，返回 (data_dir, is_explicit_override)。

    规则：
    1. 显式 CLI `--data-dir` 最高优先；
    2. 显式环境变量 `BATTDOCK_DATA_DIR` 次优先（供测试框架/QA 隔离使用）；
    3. 冻结运行模式（含正式版与 `-test`/预发布版）默认共享 `%LOCALAPPDATA%\\BattDock`；
    4. 源码运行模式默认使用当前源码包目录，不触碰真实用户配置。
    """
    env_map = os.environ if env is None else env
    frozen = IS_FROZEN if is_frozen is None else bool(is_frozen)
    base_app_dir = (
        Path(sys.executable).resolve().parent if frozen else Path(__file__).resolve().parent
    ) if app_dir is None else Path(app_dir)

    cli_dir = parse_cli_data_dir(argv)
    if cli_dir:
        return Path(cli_dir).expanduser().resolve(), True

    env_dir = str(env_map.get(DATA_DIR_ENV_VAR, "") or "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve(), True

    if frozen:
        local_app = Path(env_map.get("LOCALAPPDATA", str(base_app_dir)))
        dir_name = str(CONFIG_DIR_NAME if config_dir_name is None else config_dir_name).strip() or APP_NAME
        ver = str(_brand.APP_VERSION if app_version is None else app_version)
        # 无论是否曾有旧测试 hook 改写过 CONFIG_DIR_NAME，-test/预发布版默认与正式版共享主配置目录
        if _brand.is_prerelease_version(ver) and dir_name != APP_NAME and dir_name.startswith(f"{APP_NAME}-"):
            dir_name = APP_NAME
        return local_app / dir_name, False

    return base_app_dir, False


if IS_FROZEN:
    APP_DIR = Path(sys.executable).resolve().parent
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
    _LOCAL_APP = Path(os.environ.get("LOCALAPPDATA", str(APP_DIR)))
    DATA_DIR, _EXPLICIT_DATA_DIR = resolve_data_dir(
        is_frozen=True,
        app_dir=APP_DIR,
        config_dir_name=_brand.CONFIG_DIR_NAME,
        app_version=_brand.APP_VERSION,
    )
    LEGACY_DATA_DIR = DATA_DIR if _EXPLICIT_DATA_DIR else (_LOCAL_APP / LEGACY_CONFIG_DIR_NAME)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH = DATA_DIR / "config.json"
    LEGACY_CONFIG_PATH = LEGACY_DATA_DIR / "config.json"
else:
    APP_DIR = Path(__file__).resolve().parent
    RESOURCE_DIR = APP_DIR
    DATA_DIR, _EXPLICIT_DATA_DIR = resolve_data_dir(
        is_frozen=False,
        app_dir=APP_DIR,
        config_dir_name=_brand.CONFIG_DIR_NAME,
        app_version=_brand.APP_VERSION,
    )
    if _EXPLICIT_DATA_DIR:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
    LEGACY_DATA_DIR = DATA_DIR
    CONFIG_PATH = DATA_DIR / "config.json"
    LEGACY_CONFIG_PATH = DATA_DIR / "config.json"

APP_SCRIPT = APP_DIR / "mouse_battery_app.py"

DEFAULT_ALERT_TIERS: list[int] = [30, 20, 10]
TRAY_ICON_STYLES: tuple[str, ...] = ("horizontal", "vertical", "number")
LANG_SYSTEM = "system"
LANG_ZH_CN = "zh-CN"
LANG_EN_US = "en-US"
SUPPORTED_LANGUAGES: tuple[str, ...] = (LANG_SYSTEM, LANG_ZH_CN, LANG_EN_US)
DEVICE_SORT_CUSTOM = "custom"
DEVICE_SORT_LOW_BATTERY = "low_battery"
DEVICE_SORT_MODES: tuple[str, ...] = (DEVICE_SORT_CUSTOM, DEVICE_SORT_LOW_BATTERY)
_CONFIG_WRITE_LOCK = threading.Lock()


def normalize_language(lang: Any) -> str:
    """规范化界面语言配置（system | zh-CN | en-US）。"""
    raw = str(lang or "").strip().lower().replace("_", "-")
    if raw in ("zh", "zh-cn", "zh-hans", "zh-sg"):
        return LANG_ZH_CN
    if raw in ("en", "en-us", "en-gb", "en-au", "en-ca"):
        return LANG_EN_US
    if raw in ("system", "auto", ""):
        return LANG_SYSTEM
    if raw.startswith("zh"):
        return LANG_ZH_CN
    if raw.startswith("en"):
        return LANG_EN_US
    return LANG_SYSTEM


def detect_windows_ui_language() -> str:
    """检测当前 Windows 系统显示语言，返回 'zh-CN' 或 'en-US'。"""
    if sys.platform == "win32":
        try:
            import ctypes

            lang_id = int(ctypes.windll.kernel32.GetUserDefaultUILanguage() or 0)
            # Windows LANGID 主语言标识 0x04 为中文（LANG_CHINESE）
            if (lang_id & 0x3FF) == 0x04:
                return LANG_ZH_CN
            if lang_id:
                return LANG_EN_US
        except Exception:
            pass
    try:
        loc_code = (locale.getlocale()[0] or locale.getdefaultlocale()[0] or "").lower()
        if loc_code.startswith("zh"):
            return LANG_ZH_CN
        if loc_code:
            return LANG_EN_US
    except Exception:
        pass
    return LANG_ZH_CN


def resolve_effective_language(lang_pref: Any) -> str:
    """结合用户偏好与系统语言解析最终生效语言（zh-CN 或 en-US）。"""
    norm = normalize_language(lang_pref)
    if norm in (LANG_ZH_CN, LANG_EN_US):
        return norm
    return detect_windows_ui_language()


def normalize_device_sort_mode(mode: Any) -> str:
    """规范化设备排序模式（custom | low_battery）。"""
    val = str(mode or "").strip().lower()
    return DEVICE_SORT_LOW_BATTERY if val == DEVICE_SORT_LOW_BATTERY else DEVICE_SORT_CUSTOM


def normalize_tray_icon_style(style: Any) -> str:
    """规范化任务栏托盘图标样式（horizontal | vertical | number）。"""
    val = str(style or "").strip().lower()
    return val if val in TRAY_ICON_STYLES else "horizontal"


def normalize_tiers(tiers: list[int] | tuple[int, ...] | None) -> list[int]:
    """规范化提醒阈值列表（降序去重，1..95）。"""
    if tiers is None:
        return list(DEFAULT_ALERT_TIERS)
    clean = sorted({int(t) for t in tiers if isinstance(t, (int, float)) and 1 <= int(t) <= 95}, reverse=True)
    return clean


def _default_tier_rules() -> list[dict[str, Any]]:
    return [
        {"id": "tier1", "label": "电量预警（一级）", "threshold": 30, "enabled": True, "color": "yellow"},
        {"id": "tier2", "label": "电量偏低（二级）", "threshold": 20, "enabled": True, "color": "orange"},
        {"id": "tier3", "label": "电量紧急（三级）", "threshold": 10, "enabled": True, "color": "red"},
    ]


@dataclass
class DevicePreference:
    """单台设备的独立偏好配置（优先于全局设置）。"""

    alias: str = ""  # 自定义重命名，空表示使用原设备名
    hidden: bool = False  # 是否在主列表中隐藏
    monitor_enabled: bool = True  # 是否启用监控
    order: int = 1000  # 显示排序权重（越小越靠前）
    custom_tiers_enabled: bool = False  # 是否覆盖全局提醒阈值
    custom_tiers: list[int] = field(default_factory=lambda: [30, 20, 10])
    custom_tiers_states: list[bool] = field(default_factory=lambda: [True, True, True])
    custom_icon: str = ""  # "" 默认自动 | "builtin:<key>" | "file:<filename>"


@dataclass
class FloatingWidgetConfig:
    """桌面悬浮窗配置（保留原有功能并增强透明度、尺寸、位置与设备选择）。"""

    enabled: bool = False
    topmost: bool = True
    opacity: int = 92  # 40..100
    size: str = "medium"  # small | medium | large
    position_preset: str = "bottom_right"  # top_left | top_right | bottom_left | bottom_right | custom
    x: Optional[int] = None
    y: Optional[int] = None
    device_id: str = "auto"  # "auto" 表示跟随最优先/最低电量设备
    locked: bool = True
    custom_label: str = ""  # 悬浮窗自定义设备显示名称（空则自动展示品牌名）
    auto_hide_edge: bool = False  # 靠屏幕左右边缘时自动缩进为细胶囊条，鼠标移入滑出
    dock_edge: str = ""  # 拖动贴边后的临时停靠边（仅 left / right，不覆盖正常坐标）


@dataclass
class AppConfig:
    # 窗口位置与尺寸（保留历史字段向后兼容）
    x: Optional[int] = None
    y: Optional[int] = None
    width: int = 800
    height: int = 520
    lock_position: bool = False
    topmost: bool = False

    # 常规设置
    start_minimized_to_tray: bool = True
    close_to_tray: bool = True
    auto_monitor: bool = True
    poll_interval_sec: int = 25
    auto_check_updates: bool = True
    update_source: str = "auto"  # auto | cn | github | custom
    update_custom_mirror: str = ""
    debug_logging: bool = False
    language: str = LANG_SYSTEM  # system | zh-CN | en-US

    # 电量提醒（全局）
    alerts_master_enabled: bool = True
    tier_rules: list[dict[str, Any]] = field(default_factory=_default_tier_rules)
    custom_alerts_enabled: bool = False
    custom_thresholds: list[int] = field(default_factory=list)
    popup_alert_enabled: bool = True
    windows_notify_enabled: bool = False
    sound_enabled: bool = False
    sound_name: str = "asterisk"  # asterisk（柔和提示音，默认） | exclamation（警示提示音）；兼容旧值 "default"
    repeat_alert_enabled: bool = False
    repeat_interval_min: int = 10

    # 外观设置
    theme: str = "system"  # light | dark | system
    ui_scale: int = 100  # 90 | 100 | 110 | 125
    color_scheme: str = "standard"  # standard | high_contrast | soft
    list_density: str = "comfortable"  # compact | standard | comfortable
    show_progress_bar: bool = True
    show_device_icon: bool = True
    animations_enabled: bool = True  # 界面动画开关（默认开启，并遵循系统动画偏好）
    tray_hover_popup_enabled: bool = True  # 系统托盘悬停显示紧凑设备电量浮层（默认开启）
    taskbar_strip_enabled: bool = False  # 任务栏常显电量条（默认关闭，保留系统托盘图标兜底）
    tray_icon_style: str = "horizontal"  # horizontal | vertical | number
    device_sort_mode: str = DEVICE_SORT_CUSTOM  # custom | low_battery

    # 桌面悬浮窗
    floating: dict[str, Any] = field(default_factory=lambda: asdict(FloatingWidgetConfig()))

    # 设备独立偏好（key 为 device_id）
    device_prefs: dict[str, dict[str, Any]] = field(default_factory=dict)

    # 手动识别持久化的外设绑定规则（由设置页「手动识别设备」写入，支持随时移除）
    manual_devices: list[dict[str, Any]] = field(default_factory=list)

    # 向后兼容旧版配置字段
    low_battery_threshold: int = 20
    selected_device_id: Optional[str] = None
    device_alert_tiers: dict[str, list[int]] = field(default_factory=dict)


def get_floating_config(cfg: AppConfig) -> FloatingWidgetConfig:
    raw = cfg.floating if isinstance(cfg.floating, dict) else {}
    valid = FloatingWidgetConfig.__dataclass_fields__.keys()
    return FloatingWidgetConfig(**{k: v for k, v in raw.items() if k in valid})


def normalize_tier_states(raw: Any) -> list[bool]:
    """规范化三级提醒独立开关状态为长度 3 的布尔列表（向后兼容旧配置默认全开启）。"""
    if not isinstance(raw, (list, tuple)):
        return [True, True, True]
    out = [bool(x) for x in list(raw)[:3]]
    while len(out) < 3:
        out.append(True)
    return out


def get_device_pref(
    cfg: AppConfig,
    device_id: str,
    alt_ids: tuple[str, ...] = (),
) -> DevicePreference:
    """读取单台设备独立偏好，支持双模合卡时自动从备用通道 device_id 无缝继承。"""
    from .device_icons import normalize_custom_icon_value

    prefs_map = cfg.device_prefs if isinstance(cfg.device_prefs, dict) else {}
    raw = prefs_map.get(device_id, {}) if device_id else {}
    valid = DevicePreference.__dataclass_fields__.keys()
    pref = DevicePreference(**{k: v for k, v in raw.items() if k in valid})
    pref.custom_icon = normalize_custom_icon_value(pref.custom_icon)
    pref.custom_tiers_states = normalize_tier_states(pref.custom_tiers_states)

    # 双模合卡偏好继承：主 ID 尚未配置或某项为默认值时，自动回退读取配对通道已保存的头像/别名/排序/阈值
    for alt_id in alt_ids or ():
        if not alt_id or alt_id == device_id:
            continue
        alt_raw = prefs_map.get(alt_id)
        if not isinstance(alt_raw, dict) or not alt_raw:
            continue
        alt_pref = DevicePreference(**{k: v for k, v in alt_raw.items() if k in valid})
        alt_pref.custom_icon = normalize_custom_icon_value(alt_pref.custom_icon)
        alt_pref.custom_tiers_states = normalize_tier_states(alt_pref.custom_tiers_states)
        if not raw:
            pref = alt_pref
            raw = alt_raw
            continue
        if not pref.alias and alt_pref.alias:
            pref.alias = alt_pref.alias
        if not pref.custom_icon and alt_pref.custom_icon:
            pref.custom_icon = alt_pref.custom_icon
        if pref.order == 1000 and alt_pref.order != 1000:
            pref.order = alt_pref.order
        if (not pref.custom_tiers_enabled) and alt_pref.custom_tiers_enabled:
            pref.custom_tiers_enabled = True
            pref.custom_tiers = list(alt_pref.custom_tiers)
            pref.custom_tiers_states = list(alt_pref.custom_tiers_states)
        if (not pref.hidden) and alt_pref.hidden:
            pref.hidden = True
        if pref.monitor_enabled and (not alt_pref.monitor_enabled):
            pref.monitor_enabled = False

    # 向后兼容 v2.0 的 device_alert_tiers
    if not raw:
        for cid in (device_id, *(alt_ids or ())):
            if cid and cid in cfg.device_alert_tiers:
                pref.custom_tiers_enabled = True
                pref.custom_tiers = normalize_tiers(cfg.device_alert_tiers[cid])
                pref.custom_tiers_states = [True, True, True]
                break
    return pref


def set_device_pref(cfg: AppConfig, device_id: str, updates: dict[str, Any]) -> DevicePreference:
    from .device_icons import normalize_custom_icon_value

    cur = get_device_pref(cfg, device_id)
    for k, v in updates.items():
        if hasattr(cur, k):
            if k == "custom_tiers":
                setattr(cur, k, normalize_tiers(v))
            elif k == "custom_tiers_states":
                setattr(cur, k, normalize_tier_states(v))
            elif k == "order":
                setattr(cur, k, int(v))
            elif k in ("hidden", "monitor_enabled", "custom_tiers_enabled"):
                setattr(cur, k, bool(v))
            elif k == "alias":
                setattr(cur, k, str(v).strip()[:48])
            elif k == "custom_icon":
                setattr(cur, k, normalize_custom_icon_value(v))
            else:
                setattr(cur, k, v)
    cfg.device_prefs[device_id] = asdict(cur)
    return cur


def get_global_active_tiers(cfg: AppConfig) -> list[int]:
    """返回全局生效的所有低电量阈值（降序去重）。"""
    if not cfg.alerts_master_enabled:
        return []
    vals: list[int] = []
    for rule in cfg.tier_rules:
        if isinstance(rule, dict) and rule.get("enabled", True):
            t = rule.get("threshold")
            if isinstance(t, (int, float)) and 1 <= int(t) <= 95:
                vals.append(int(t))
    if cfg.custom_alerts_enabled and isinstance(cfg.custom_thresholds, list):
        for t in cfg.custom_thresholds:
            if isinstance(t, (int, float)) and 1 <= int(t) <= 95:
                vals.append(int(t))
    return normalize_tiers(vals)


def get_device_tiers(
    cfg: AppConfig,
    device_id: str,
    alt_ids: tuple[str, ...] = (),
) -> list[int]:
    """获取指定设备实际生效的低电量提醒档位（设备独立设置与每级开关优先于全局设置，支持双模合卡继承）。"""
    if not cfg.alerts_master_enabled:
        return []
    if device_id:
        pref = get_device_pref(cfg, device_id, alt_ids=alt_ids)
        if not pref.monitor_enabled:
            return []
        if pref.custom_tiers_enabled:
            tiers = normalize_tiers(pref.custom_tiers)
            states = normalize_tier_states(pref.custom_tiers_states)
            return [t for i, t in enumerate(tiers) if (states[i] if i < len(states) else True)]
    return get_global_active_tiers(cfg)


def set_device_tiers(cfg: AppConfig, device_id: str, tiers: list[int]) -> list[int]:
    """设置单台设备独立提醒档位（保留向后兼容签名）。"""
    norm = normalize_tiers(tiers)
    if device_id:
        set_device_pref(cfg, device_id, {"custom_tiers_enabled": True, "custom_tiers": norm})
        cfg.device_alert_tiers[device_id] = norm
    cfg.low_battery_threshold = max(norm) if norm else 0
    return norm


_MANUAL_ALLOWED_KINDS = {"mouse", "keyboard", "headset", "earbuds", "gamepad", "speaker", "other"}


def normalize_manual_device_rules(raw: Any) -> list[dict[str, Any]]:
    """规范化手动识别绑定规则列表（去重、清洗非法字段，兼容旧配置）。"""
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        rule_id = str(item.get("rule_id") or "").strip()
        source = str(item.get("source") or "").strip().lower()
        if not rule_id or source not in ("hid", "bluetooth", "xinput") or rule_id in seen:
            continue
        seen.add(rule_id)
        kind = str(item.get("kind") or "other").strip().lower()
        if kind not in _MANUAL_ALLOWED_KINDS:
            kind = "other"
        vid = item.get("vid")
        pid = item.get("pid")
        out.append({
            "rule_id": rule_id,
            "source": source,
            "vid": int(vid) if isinstance(vid, int) and vid > 0 else None,
            "pid": int(pid) if isinstance(pid, int) and pid >= 0 else None,
            "identity": str(item.get("identity") or "").strip().lower(),
            "name": str(item.get("name") or "").strip()[:80],
            "raw_name": str(item.get("raw_name") or "").strip()[:120],
            "brand": str(item.get("brand") or "Wireless").strip()[:40],
            "kind": kind,
            "connection_mode": str(item.get("connection_mode") or "2.4G").strip()[:24],
            "battery_detected": bool(item.get("battery_detected", False)),
            "provider_hint": str(item.get("provider_hint") or "").strip()[:40],
        })
    return out


def upsert_manual_device_rule(cfg: AppConfig, rule: dict[str, Any]) -> list[dict[str, Any]]:
    """新增或更新单条手动识别绑定规则。"""
    cleaned_list = normalize_manual_device_rules([rule])
    if not cleaned_list:
        return normalize_manual_device_rules(getattr(cfg, "manual_devices", []))
    new_rule = cleaned_list[0]
    existing = [
        r for r in normalize_manual_device_rules(getattr(cfg, "manual_devices", []))
        if r["rule_id"] != new_rule["rule_id"]
    ]
    existing.append(new_rule)
    cfg.manual_devices = existing
    return existing


def remove_manual_device_rule(cfg: AppConfig, rule_id: str) -> list[dict[str, Any]]:
    """按 rule_id 移除手动识别绑定规则。"""
    target = str(rule_id or "").strip()
    existing = [
        r for r in normalize_manual_device_rules(getattr(cfg, "manual_devices", []))
        if r["rule_id"] != target
    ]
    cfg.manual_devices = existing
    return existing


def normalize_sound_name(value: Any) -> str:
    """将提示音配置归一化为两档明确区分的选项，并向后兼容旧版 'default'。"""
    val = str(value or "").strip().lower()
    if val == "exclamation":
        return "exclamation"
    return "asterisk"


def detect_windows_dark_mode() -> bool:
    """检测 Windows 10/11 系统应用深色模式（AppsUseLightTheme == 0 为深色）。"""
    if sys.platform != "win32":
        return False
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            0,
            winreg.KEY_READ,
        ) as key:
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(val) == 0
    except OSError:
        return False


def detect_windows_light_taskbar() -> bool:
    """检测 Windows 10/11 系统任务栏是否为浅色模式（SystemUsesLightTheme == 1 为浅色，默认深色）。"""
    if sys.platform != "win32":
        return False
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            0,
            winreg.KEY_READ,
        ) as key:
            val, _ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
            return int(val) == 1
    except OSError:
        return False


def resolve_effective_theme(theme_pref: str) -> str:
    if theme_pref == "dark":
        return "dark"
    if theme_pref == "light":
        return "light"
    return "dark" if detect_windows_dark_mode() else "light"


def detect_windows_animations_enabled() -> bool:
    """读取 Windows 系统动画偏好（SPI_GETCLIENTAREAANIMATION = 0x1042），Win10/11 通用。"""
    if sys.platform != "win32":
        return True
    try:
        import ctypes

        enabled = ctypes.c_int(1)
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0):
            return bool(enabled.value)
    except Exception:
        pass
    return True


def resolve_effective_animations(user_enabled: bool) -> bool:
    """结合用户开关与 Windows 系统动画偏好决定最终是否启用界面动画。"""
    return bool(user_enabled) and detect_windows_animations_enabled()


def migrate_legacy_config(
    target_path: Optional[Path] = None,
    legacy_path: Optional[Path] = None,
) -> bool:
    """若新版 BattDock 配置尚不存在且存在旧版 VGNMouseBattery 配置，则无损复制迁移。"""
    dst = target_path or CONFIG_PATH
    src = legacy_path or LEGACY_CONFIG_PATH
    if dst == src or dst.exists() or not src.exists():
        return False
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return True
    except OSError:
        return False


def load_config() -> AppConfig:
    migrate_legacy_config()
    if not CONFIG_PATH.exists():
        return AppConfig()
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        valid_fields = AppConfig.__dataclass_fields__.keys()
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        cfg = AppConfig(**filtered)
        # 校验 tier_rules 完整性
        if not isinstance(cfg.tier_rules, list) or len(cfg.tier_rules) < 3:
            cfg.tier_rules = _default_tier_rules()
        if not isinstance(cfg.device_prefs, dict):
            cfg.device_prefs = {}
        if not isinstance(cfg.floating, dict):
            cfg.floating = asdict(FloatingWidgetConfig())
        # 兼容极早期旧配置（若旧版将宽高写死为 356x580，不覆盖新版默认 760x480）
        if cfg.width < 600:
            cfg.width = 760
        if cfg.height < 400:
            cfg.height = 480
        # v2.7.1 起移除界面线路选项，统一走后台默认国内高速优先并静默兜底，防止老配置残留慢源或失效自定义镜像锁死
        cfg.update_source = "auto"
        cfg.update_custom_mirror = ""
        cfg.language = normalize_language(getattr(cfg, "language", LANG_SYSTEM))
        cfg.device_sort_mode = normalize_device_sort_mode(getattr(cfg, "device_sort_mode", DEVICE_SORT_CUSTOM))
        cfg.sound_name = normalize_sound_name(getattr(cfg, "sound_name", "asterisk"))
        cfg.tray_icon_style = normalize_tray_icon_style(getattr(cfg, "tray_icon_style", "horizontal"))
        cfg.taskbar_strip_enabled = bool(getattr(cfg, "taskbar_strip_enabled", False))
        return cfg
    except Exception:
        return AppConfig()


def save_config(cfg: AppConfig) -> None:
    try:
        with _CONFIG_WRITE_LOCK:
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            CONFIG_PATH.write_text(
                json.dumps(asdict(cfg), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
    except Exception:
        pass


def _get_autostart_command(minimized: bool = True) -> str:
    flag = " --background" if minimized else ""
    if IS_FROZEN:
        return f'"{Path(sys.executable).resolve()}"{flag}'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    launcher = str(pythonw) if pythonw.exists() else str(exe)
    return f'"{launcher}" "{APP_SCRIPT}"{flag}'


def _is_prerelease_runtime() -> bool:
    """动态判断当前进程是否运行在 -test / 预发布构建中（保护正式版开机自启注册表项）。"""
    return _brand.is_prerelease_version(_brand.APP_VERSION) or _brand.is_prerelease_version(APP_VERSION)


def migrate_legacy_autostart(start_minimized: bool = True) -> bool:
    """将旧版 VGNMouseBattery 开机自启项自动迁移至 BattDock 并删除旧键，避免重复自启。"""
    if sys.platform != "win32" or _is_prerelease_runtime():
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            try:
                old_val, _ = winreg.QueryValueEx(key, LEGACY_RUN_VALUE_NAME)
            except FileNotFoundError:
                return False
            use_bg = "--background" in str(old_val).lower() or bool(start_minimized)
            winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, _get_autostart_command(use_bg))
            try:
                winreg.DeleteValue(key, LEGACY_RUN_VALUE_NAME)
            except FileNotFoundError:
                pass
            return True
    except OSError:
        return False


def is_autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            for reg_name in (RUN_VALUE_NAME, LEGACY_RUN_VALUE_NAME):
                try:
                    val, _ = winreg.QueryValueEx(key, reg_name)
                except FileNotFoundError:
                    continue
                val_low = str(val).lower()
                if IS_FROZEN:
                    if str(Path(sys.executable).resolve()).lower() in val_low:
                        return True
                    if reg_name == LEGACY_RUN_VALUE_NAME and "vgnmousebattery.exe" in val_low:
                        return True
                elif str(APP_SCRIPT).lower() in val_low:
                    return True
            return False
    except OSError:
        return False


def set_autostart(enabled: bool, start_minimized: bool = True) -> bool:
    """配置 Windows 开机自启（统一写入 BattDock 键并清理旧版 VGNMouseBattery 键，默认 --background 静默启动）。"""
    if _is_prerelease_runtime():
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, RUN_VALUE_NAME, 0, winreg.REG_SZ, _get_autostart_command(start_minimized))
            else:
                try:
                    winreg.DeleteValue(key, RUN_VALUE_NAME)
                except FileNotFoundError:
                    pass
            # 无论开启或关闭，均顺手清理旧版残留注册表项，杜绝重复自启
            try:
                winreg.DeleteValue(key, LEGACY_RUN_VALUE_NAME)
            except FileNotFoundError:
                pass
        return True
    except OSError:
        return False
