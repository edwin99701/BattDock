"""BattDock 品牌常量与版本信息单一真值来源（集中定义，禁止在其他模块重复硬编码）。"""

from __future__ import annotations

APP_NAME = "BattDock"
APP_VERSION = "3.2.1"
APP_VERSION_TUPLE = (3, 2, 1, 0)
APP_DESCRIPTION_ZH = "轻量化 Windows 无线外设电量管理工具"

_PRERELEASE_TAGS: tuple[str, ...] = ("-test", "-layout", "-alpha", "-beta", "-rc")


def is_prerelease_version(version: str = APP_VERSION) -> bool:
    """判断版本号是否为测试或预发布版本（含 -test / -alpha / -beta / -rc）。"""
    ver = str(version or "").strip().lower()
    return any(tag in ver for tag in _PRERELEASE_TAGS)


def is_release_build(is_frozen: bool, version: str = APP_VERSION) -> bool:
    """判断当前是否运行于正式打包发布版（已冻结且非测试/预发布版本）。"""
    return bool(is_frozen) and not is_prerelease_version(version)

APP_EXE_NAME = "BattDock.exe"
LEGACY_EXE_NAME = "VGNMouseBattery.exe"

# Windows AppUserModelID（任务栏分组、Alt+Tab 与系统通知来源标识）
APP_USER_MODEL_ID = "BattDock.App"

# 窗口与托盘标题
APP_MAIN_TITLE = APP_NAME
APP_SETTINGS_TITLE = f"{APP_NAME} 设置"
APP_FLOATING_TITLE = f"{APP_NAME} 悬浮窗"
APP_ALERT_TITLE = f"{APP_NAME} 低电量提醒"
APP_TRAY_NAME = APP_NAME

# 配置目录与开机自启注册表项（保留旧版标识用于无缝迁移与防重复）
CONFIG_DIR_NAME = APP_NAME
LEGACY_CONFIG_DIR_NAME = "VGNMouseBattery"

RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE_NAME = APP_NAME
LEGACY_RUN_VALUE_NAME = "VGNMouseBattery"

# 单实例互斥量与唤醒事件（同时持有新旧标识，彻底避免新旧版本同时运行）
MUTEX_NAME = "Local\\BattDock_SingleInstance"
LEGACY_MUTEX_NAME = "Local\\VGNMouseBatteryMonitor_SingleInstance"
SHOW_EVENT_NAME = "Local\\BattDock_ShowEvent"
LEGACY_SHOW_EVENT_NAME = "Local\\VGNMouseBatteryMonitor_ShowEvent"
IPC_PIPE_NAME = r"\\.\pipe\BattDock_SingleInstance_IPC"

# GitHub 公开仓库与 Releases 更新源（已由原仓库 wireless-peripheral-battery-monitor 正式更名为 BattDock；
# GitHub 自动保留旧地址 301 重定向，且经实测 v2.2.0–v2.7.3 直连与 4 个国内加速节点均兼容；切勿重建同名旧仓库）
GITHUB_OWNER = "edwin99701"
GITHUB_REPO = "BattDock"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}"
RELEASES_PAGE_URL = f"{GITHUB_REPO_URL}/releases"
LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
LATEST_DOWNLOAD_BASE = f"{GITHUB_REPO_URL}/releases/latest/download"

# 经实测可用的公开 HTTPS 国内 GitHub Release 下载加速节点（按实测吞吐与稳定性排序，运行时并发测速择优并支持低速熔断切源与官方直连兜底）
CN_GITHUB_MIRRORS: tuple[tuple[str, str], ...] = (
    ("gh-proxy.com", "https://gh-proxy.com/"),
    ("hk.gh-proxy.org", "https://hk.gh-proxy.org/"),
    ("gh-proxy.org", "https://gh-proxy.org/"),
    ("ghfile.geekertao.top", "https://ghfile.geekertao.top/"),
    ("ghfast.top", "https://ghfast.top/"),
)
