"""外设电量监控工具：多品牌统一适配 + 主窗口/设置窗口双窗口 + 桌面悬浮窗 + Win10/11 全兼容。"""

from __future__ import annotations

import ctypes
import gc
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from ctypes import wintypes
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

PICK_ICON_DIALOG_FLAG = "--pick-icon-dialog"


def _write_cli_stdout_utf8(text: str) -> None:
    """将 UTF-8 结果可靠写入标准输出管道（兼容 --windowed 无控制台子进程）。"""
    payload = text.encode("utf-8")
    stream = getattr(sys, "stdout", None)
    buf = getattr(stream, "buffer", None) if stream is not None else None
    if buf is not None:
        try:
            buf.write(payload)
            buf.flush()
            return
        except OSError:
            pass
    if stream is not None:
        try:
            stream.write(text)
            stream.flush()
            return
        except OSError:
            pass
    if sys.platform == "win32":
        try:
            k32 = ctypes.windll.kernel32
            k32.GetStdHandle.argtypes = [wintypes.DWORD]
            k32.GetStdHandle.restype = wintypes.HANDLE
            k32.WriteFile.argtypes = [
                wintypes.HANDLE,
                ctypes.c_void_p,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
                ctypes.c_void_p,
            ]
            k32.WriteFile.restype = wintypes.BOOL
            h_out = k32.GetStdHandle(wintypes.DWORD(-11 & 0xFFFFFFFF))
            if h_out and h_out != wintypes.HANDLE(-1).value:
                written = wintypes.DWORD(0)
                k32.WriteFile(h_out, payload, len(payload), ctypes.byref(written), None)
                return
        except Exception:
            pass
    try:
        os.write(1, payload)
    except OSError:
        pass


def _open_native_icon_file_dialog(title: str = "选择设备自定义图标") -> str:
    """在极简短命子进程中调用原生 Win32 GetOpenFileNameW，退出后彻底释放系统 Shell/网盘扩展 DLL。"""
    if sys.platform != "win32":
        return ""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

    class _OPENFILENAMEW(ctypes.Structure):
        _fields_ = [
            ("lStructSize", wintypes.DWORD),
            ("hwndOwner", wintypes.HWND),
            ("hInstance", wintypes.HINSTANCE),
            ("lpstrFilter", ctypes.c_void_p),
            ("lpstrCustomFilter", ctypes.c_void_p),
            ("nMaxCustFilter", wintypes.DWORD),
            ("nFilterIndex", wintypes.DWORD),
            ("lpstrFile", ctypes.c_void_p),
            ("nMaxFile", wintypes.DWORD),
            ("lpstrFileTitle", ctypes.c_void_p),
            ("nMaxFileTitle", wintypes.DWORD),
            ("lpstrInitialDir", ctypes.c_void_p),
            ("lpstrTitle", ctypes.c_void_p),
            ("Flags", wintypes.DWORD),
            ("nFileOffset", wintypes.WORD),
            ("nFileExtension", wintypes.WORD),
            ("lpstrDefExt", ctypes.c_void_p),
            ("lCustData", ctypes.c_ssize_t),
            ("lpfnHook", ctypes.c_void_p),
            ("lpTemplateName", ctypes.c_void_p),
            ("pvReserved", ctypes.c_void_p),
            ("dwReserved", wintypes.DWORD),
            ("FlagsEx", wintypes.DWORD),
        ]

    # 可选 QA 自动取消定时（仅当显式设置 BATTDOCK_PICK_DIALOG_AUTO_CLOSE_MS 时启用）
    auto_close_raw = str(os.environ.get("BATTDOCK_PICK_DIALOG_AUTO_CLOSE_MS") or "").strip()
    auto_close_ms = int(auto_close_raw) if auto_close_raw.isdigit() else 0
    stop_watcher = threading.Event()
    if auto_close_ms > 0:
        cur_pid = os.getpid()

        def _auto_close_dialog() -> None:
            deadline = time.monotonic() + max(0.15, auto_close_ms / 1000.0)
            user32 = ctypes.windll.user32
            enum_cb_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            while not stop_watcher.is_set() and time.monotonic() < deadline:
                time.sleep(0.05)
            if stop_watcher.is_set():
                return
            for _ in range(25):
                if stop_watcher.is_set():
                    return
                closed_any = False

                def _cb(hwnd, _lp):
                    nonlocal closed_any
                    pid = wintypes.DWORD(0)
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    if int(pid.value) == cur_pid and user32.IsWindowVisible(hwnd):
                        user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
                        closed_any = True
                    return True

                cb = enum_cb_t(_cb)
                try:
                    user32.EnumWindows(cb, 0)
                except Exception:
                    break
                if closed_any:
                    break
                time.sleep(0.06)

        threading.Thread(target=_auto_close_dialog, daemon=True).start()

    ole32 = ctypes.windll.ole32
    co_inited = False
    try:
        hr = int(ole32.CoInitializeEx(None, 0x2))  # COINIT_APARTMENTTHREADED
        co_inited = hr in (0, 1)
    except Exception:
        pass
    try:
        comdlg32 = ctypes.windll.comdlg32
        comdlg32.GetOpenFileNameW.argtypes = [ctypes.POINTER(_OPENFILENAMEW)]
        comdlg32.GetOpenFileNameW.restype = wintypes.BOOL

        file_buf = ctypes.create_unicode_buffer(32768)
        filter_raw = "图片文件 (*.png;*.jpg;*.jpeg;*.webp;*.ico)\0*.png;*.jpg;*.jpeg;*.webp;*.ico\0\0"
        filter_buf = ctypes.create_unicode_buffer(filter_raw, len(filter_raw))
        title_buf = ctypes.create_unicode_buffer(title)
        ofn = _OPENFILENAMEW()
        ofn.lStructSize = ctypes.sizeof(_OPENFILENAMEW)
        ofn.hwndOwner = 0
        ofn.lpstrFilter = ctypes.addressof(filter_buf)
        ofn.nFilterIndex = 1
        ofn.lpstrFile = ctypes.addressof(file_buf)
        ofn.nMaxFile = len(file_buf)
        ofn.lpstrTitle = ctypes.addressof(title_buf)
        # OFN_EXPLORER | OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR | OFN_HIDEREADONLY
        ofn.Flags = 0x00080000 | 0x00001000 | 0x00000800 | 0x00000008 | 0x00000004
        if comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
            return str(file_buf.value or "").strip()
        return ""
    finally:
        stop_watcher.set()
        if co_inited:
            try:
                ole32.CoUninitialize()
            except Exception:
                pass


def _run_pick_icon_dialog_cli(argv: Optional[list[str]] = None) -> int:
    """极简子进程入口（--pick-icon-dialog）：仅弹系统文件选框并向 stdout 输出 JSON 路径后立即退出。"""
    args = list(sys.argv[1:] if argv is None else argv)
    if PICK_ICON_DIALOG_FLAG not in args:
        return -1
    selected = _open_native_icon_file_dialog("选择设备自定义图标")
    _write_cli_stdout_utf8(json.dumps({"path": selected}, ensure_ascii=False) + "\n")
    return 0


# 隔离文件选框子进程：在加载 webview / CLR / PIL / 外设适配器之前直接早退，保持子进程极速启动与瞬时回收
if __name__ == "__main__" and PICK_ICON_DIALOG_FLAG in sys.argv[1:]:
    sys.exit(_run_pick_icon_dialog_cli(sys.argv[1:]))


class _LazyWebviewProxy:
    """延迟加载 pywebview/WebView2：静默开机自启期绝不导入 clr/edgechromium，首次打开主窗口时再按需加载。"""

    def __init__(self) -> None:
        self._mod: Any = None
        self._lock = threading.Lock()

    def is_loaded(self) -> bool:
        return self._mod is not None

    def _load(self) -> Any:
        mod = self._mod
        if mod is not None:
            return mod
        with self._lock:
            if self._mod is None:
                import webview as _real_webview

                self._mod = _real_webview
            return self._mod

    def __getattr__(self, name: str) -> Any:
        return getattr(self._load(), name)


webview: Any = _LazyWebviewProxy()


def is_webview_loaded() -> bool:
    """返回当前进程是否已加载 pywebview / WebView2（用于验证静默自启零 WebView2 预加载）。"""
    return bool(getattr(webview, "is_loaded", lambda: "webview" in sys.modules)())


from .startup_profiler import GLOBAL_STARTUP_PROFILER, StartupProfiler  # noqa: E402
from .tray_icon import TrayIconController, TrayMenuEntry, get_tray_icon_pixel_size  # noqa: E402
from .tray_hover_popup import (
    TrayHoverPopup,
    TrayHoverRow,
    build_tray_hover_rows,
    get_tray_display_percent,
    get_tray_live_percent,
)
from .taskbar_strip import (
    TaskbarBatteryStrip,
    TaskbarStripItem,
    build_taskbar_strip_items,
)

from .app_config import (
    APP_AUTHOR,
    APP_DIR,
    APP_VERSION,
    DATA_DIR,
    DEVICE_SORT_CUSTOM,
    IS_FROZEN,
    RESOURCE_DIR,
    AppConfig,
    FloatingWidgetConfig,
    detect_windows_light_taskbar,
    get_device_pref,
    get_device_tiers,
    get_floating_config,
    is_autostart_enabled,
    load_config,
    migrate_legacy_autostart,
    normalize_device_sort_mode,
    normalize_language,
    normalize_manual_device_rules,
    normalize_sound_name,
    normalize_tiers,
    normalize_tray_icon_style,
    remove_manual_device_rule,
    resolve_effective_animations,
    resolve_effective_language,
    resolve_effective_theme,
    save_config,
    set_autostart,
    set_device_pref,
    upsert_manual_device_rule,
)
from .battery_history import BatteryHistoryStore
from .i18n import (
    format_relative_charge_time,
    get_ui_translations,
    localize_status_text,
    tr,
)
from .brand import (
    APP_ALERT_TITLE,
    APP_EXE_NAME,
    APP_MAIN_TITLE,
    APP_NAME,
    APP_SETTINGS_TITLE,
    APP_TRAY_NAME,
    APP_USER_MODEL_ID,
    IPC_PIPE_NAME,
    LEGACY_EXE_NAME,
    LEGACY_MUTEX_NAME,
    LEGACY_SHOW_EVENT_NAME,
    MUTEX_NAME,
    SHOW_EVENT_NAME,
    is_prerelease_version,
    is_release_build,
)
from .updater import (
    GITHUB_REPO_URL,
    RELEASES_PAGE_URL,
    check_for_update,
    cleanup_legacy_shortcuts,
    cleanup_stale_update_artifacts,
    cleanup_update_work_dir,
    download_update_asset,
    extract_and_verify_update,
    launch_windows_updater,
    verify_downloaded_sha256,
)
from .device_icons import (
    canonical_device_icon_kind,
    cleanup_unused_custom_icons,
    clear_custom_icon_cache,
    get_custom_icon_data_url,
    get_device_icons_svg_map,
    render_custom_or_device_icon_pil,
    resolve_device_icon_spec,
    save_custom_icon_image,
)
from .floating_widget import (
    DesktopFloatingWidget,
    EDGE_MARGIN,
    EXCLUDED_EXTERNAL_WINDOW_CLASSES,
    FloatingDeviceItem,
    WM_ENDSESSION,
    WM_QUERYENDSESSION,
    _apply_win11_border_color_rgb,
    _try_win11_round_corners,
    apply_non_activating_tool_style,
    apply_window_rounded_corners,
    attach_winforms_shutdown_guard,
    draw_battery_icon,
    get_window_class_name,
    get_window_process_id,
    handle_shutdown_win32_message,
    install_shutdown_wndproc_hook,
    is_exclusive_fullscreen_active,
    is_os_shutting_down,
    is_own_process_window,
    is_task_manager_close_reason,
    is_windows_11,
    is_windows_shutdown_close_reason,
    mark_os_shutting_down,
    paint_winforms_rounded_border,
    play_alert_sound,
    register_shutdown_callback,
    remove_shutdown_wndproc_hook,
    resolve_winforms_font_family,
    set_layered_window_alpha,
    set_window_topmost_noactivate,
    should_allow_form_closing,
    terminate_process_fast,
    trigger_os_shutdown_exit,
)
from .providers import (
    DeviceBattery,
    DeviceManager,
    KIND_EARBUDS,
    KIND_GAMEPAD,
    KIND_HEADSET,
    KIND_KEYBOARD,
    KIND_MOUSE,
    KIND_SPEAKER,
    STATUS_PROTOCOL,
    STATUS_UNSUPPORTED,
    STATUS_VERIFIED,
)
from .providers.base import (
    has_effective_charging,
    has_effective_full,
    has_retained_battery,
    has_retained_sleep_battery,
    is_charging_held,
)
from .providers.device_naming import (
    format_alert_device_name,
    format_connection_mode_cn,
    format_device_subtitle,
    format_main_device_name,
    resolve_compact_device_label,
    resolve_tray_hover_device_names,
)

if sys.platform == "win32":
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

UI_MAIN_HTML = RESOURCE_DIR / "ui" / "index.html"
UI_SUPPORTED_DEVICES_JSON = RESOURCE_DIR / "ui" / "supported_devices.json"
APP_ICON_ICO = RESOURCE_DIR / "assets" / "app_icon.ico"

WINDOW_TITLE = APP_MAIN_TITLE
SETTINGS_WINDOW_TITLE = APP_SETTINGS_TITLE
ALERT_WINDOW_TITLE = APP_ALERT_TITLE

MAIN_DEFAULT_SIZE = (800, 520)
SETTINGS_DEFAULT_SIZE = (840, 742)
ALERT_SIZE = (260, 54)
ALERT_DURATION_SEC = 5.0
TRAY_MOUSE_HOLD_SEC = 10 * 60
BACKGROUND_TRIM_DELAY_SEC = 3.0
UPDATE_INSTALL_STATUSES = ("downloading", "verifying", "preparing", "restarting")


def trim_process_working_set() -> bool:
    """触发垃圾回收并向操作系统归还当前进程闲置工作集内存页，不破坏后台监控与窗口秒开。"""
    gc.collect()
    if "System" in sys.modules:
        try:
            sys.modules["System"].GC.Collect()
        except Exception:
            pass
    if sys.platform != "win32":
        return False
    try:
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        hproc = k32.GetCurrentProcess()
        k32.SetProcessWorkingSetSize.argtypes = [wintypes.HANDLE, ctypes.c_size_t, ctypes.c_size_t]
        k32.SetProcessWorkingSetSize.restype = wintypes.BOOL
        neg1 = ctypes.c_size_t(-1).value
        ok = bool(k32.SetProcessWorkingSetSize(hproc, neg1, neg1))
        try:
            k32.K32EmptyWorkingSet.argtypes = [wintypes.HANDLE]
            k32.K32EmptyWorkingSet.restype = wintypes.BOOL
            if k32.K32EmptyWorkingSet(hproc):
                ok = True
        except Exception:
            try:
                psapi = ctypes.windll.psapi
                psapi.EmptyWorkingSet.argtypes = [wintypes.HANDLE]
                psapi.EmptyWorkingSet.restype = wintypes.BOOL
                if psapi.EmptyWorkingSet(hproc):
                    ok = True
            except Exception:
                pass
        return ok
    except Exception:
        return False


def _build_pick_icon_dialog_cmd() -> list[str]:
    """构造隔离文件选框子进程命令行（打包版复调 BattDock.exe，源码版复调当前脚本）。"""
    if IS_FROZEN:
        return [sys.executable, PICK_ICON_DIALOG_FLAG]
    return [sys.executable, str(Path(__file__).resolve().with_name("__main__.py")), PICK_ICON_DIALOG_FLAG]


def _run_pick_icon_dialog_subprocess() -> str:
    """拉起短命隔离子进程弹出系统文件选框并读取选中路径，退出后立即释放全部 Shell/网盘扩展 DLL。"""
    cmd = _build_pick_icon_dialog_cmd()
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "env": env,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    proc = subprocess.run(cmd, **kwargs)
    raw = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
    if not raw:
        return ""
    for line in reversed(raw.splitlines()):
        line = line.strip()
        if not line:
            continue
        if line.startswith("{"):
            try:
                data = json.loads(line)
                if isinstance(data, dict):
                    return str(data.get("path") or "").strip()
            except Exception:
                pass
        return line
    return ""


# ================= Windows 10 / 11 通用窗口辅助（不依赖 Win11 专属特效） =================

class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def _get_dpi_scale_for_monitor(hmon: int) -> float:
    """获取指定显示器的 DPI 缩放比例（支持 Win10/11 多显示器不同 DPI）。"""
    if sys.platform != "win32" or not hmon:
        return 1.0
    try:
        dpi_x = ctypes.c_uint(96)
        dpi_y = ctypes.c_uint(96)
        res = ctypes.windll.shcore.GetDpiForMonitor(
            wintypes.HMONITOR(hmon), 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)
        )
        if res == 0 and dpi_x.value > 0:
            return dpi_x.value / 96.0
    except Exception:
        pass
    try:
        dpi = ctypes.windll.user32.GetDpiForSystem()
        if dpi > 0:
            return dpi / 96.0
    except Exception:
        pass
    return 1.0


def _get_monitor_work_area_and_scale(hmon: int) -> tuple[tuple[int, int, int, int], float]:
    """获取指定显示器的可用工作区 (left, top, right, bottom) 与 DPI 缩放比。"""
    user32 = ctypes.windll.user32
    if hmon:
        try:
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(MONITORINFO)
            if user32.GetMonitorInfoW(wintypes.HMONITOR(hmon), ctypes.byref(info)):
                r = info.rcWork
                return (r.left, r.top, r.right, r.bottom), _get_dpi_scale_for_monitor(hmon)
        except Exception:
            pass
    rect = wintypes.RECT()
    if user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
        return (rect.left, rect.top, rect.right, rect.bottom), _get_dpi_scale_for_monitor(0)
    return (0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1) - 48), 1.0


def _get_current_monitor_work_area_and_scale() -> tuple[tuple[int, int, int, int], float]:
    """获取当前显示器（优先当前鼠标指针所在屏幕，其次托盘屏幕）的工作区与缩放比。"""
    user32 = ctypes.windll.user32
    try:
        pt = wintypes.POINT()
        if user32.GetCursorPos(ctypes.byref(pt)):
            hmon = user32.MonitorFromPoint(pt, 2)  # MONITOR_DEFAULTTONEAREST
            if hmon:
                return _get_monitor_work_area_and_scale(hmon)
    except Exception:
        pass
    try:
        tray_hwnd = user32.FindWindowW("Shell_TrayWnd", None)
        if tray_hwnd:
            hmon = user32.MonitorFromWindow(wintypes.HWND(tray_hwnd), 2)
            if hmon:
                return _get_monitor_work_area_and_scale(hmon)
    except Exception:
        pass
    return _get_monitor_work_area_and_scale(0)


def _get_window_monitor_work_area_and_scale(hwnd: int) -> tuple[tuple[int, int, int, int], float]:
    """获取指定窗口所在显示器的可用工作区与缩放比。"""
    if hwnd:
        try:
            hmon = ctypes.windll.user32.MonitorFromWindow(wintypes.HWND(hwnd), 2)
            if hmon:
                return _get_monitor_work_area_and_scale(hmon)
        except Exception:
            pass
    return _get_current_monitor_work_area_and_scale()


def _compute_centered_rect(
    work_area: tuple[int, int, int, int],
    win_w: int,
    win_h: int,
    anchor_rect: Optional[tuple[int, int, int, int]] = None,
) -> tuple[int, int, int, int]:
    """计算严格居中且不超出工作区、不被任务栏遮挡的物理坐标 (x, y, w, h)。"""
    wl, wt, wr, wb = work_area
    avail_w = max(320, wr - wl)
    avail_h = max(240, wb - wt)
    eff_w = min(int(win_w), avail_w)
    eff_h = min(int(win_h), avail_h)

    if anchor_rect is not None:
        ax, ay, aw, ah = anchor_rect
        x = ax + (aw - eff_w) // 2
        y = ay + (ah - eff_h) // 2
    else:
        x = wl + (avail_w - eff_w) // 2
        y = wt + (avail_h - eff_h) // 2

    x = max(wl, min(x, wr - eff_w))
    y = max(wt, min(y, wb - eff_h))
    return int(x), int(y), int(eff_w), int(eff_h)


def _get_tray_monitor_metrics() -> tuple[tuple[int, int, int, int], float]:
    """获取系统托盘所在显示器的物理工作区与缩放比。"""
    user32 = ctypes.windll.user32
    try:
        tray_hwnd = user32.FindWindowW("Shell_TrayWnd", None)
        if tray_hwnd:
            hmon = user32.MonitorFromWindow(wintypes.HWND(tray_hwnd), 2)
            if hmon:
                return _get_monitor_work_area_and_scale(hmon)
    except Exception:
        pass
    return _get_monitor_work_area_and_scale(0)


def _get_tray_work_area() -> tuple[int, int, int, int]:
    return _get_tray_monitor_metrics()[0]


def _get_rect_monitor_work_area_and_scale(x: int, y: int, w: int, h: int) -> tuple[tuple[int, int, int, int], float]:
    """获取指定矩形所在显示器的可用工作区与 DPI 缩放比（支持多显示器悬浮窗贴边与拖放）。"""
    if sys.platform != "win32":
        return _get_monitor_work_area_and_scale(0)
    try:
        user32 = ctypes.windll.user32
        rc = wintypes.RECT(int(x), int(y), int(x) + max(1, int(w)), int(y) + max(1, int(h)))
        hmon = user32.MonitorFromRect(ctypes.byref(rc), 2)  # MONITOR_DEFAULTTONEAREST
        if hmon:
            return _get_monitor_work_area_and_scale(hmon)
    except Exception:
        pass
    return _get_tray_monitor_metrics()


def _get_work_area_for_window(hwnd: int) -> tuple[int, int, int, int]:
    work, _ = _get_window_monitor_work_area_and_scale(hwnd)
    return work


def _get_cursor_pos() -> tuple[int, int]:
    pt = wintypes.POINT()
    if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
        return pt.x, pt.y
    return 0, 0


def _get_window_rect(hwnd: int) -> tuple[int, int, int, int]:
    rect = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def _get_dpi_scale(hwnd: int) -> float:
    try:
        dpi = ctypes.windll.user32.GetDpiForWindow(wintypes.HWND(hwnd))
        if dpi > 0:
            return dpi / 96.0
    except Exception:
        pass
    return 1.0


def _set_window_pos(hwnd: int, x: int, y: int, w: int, h: int, topmost: Optional[bool] = None) -> None:
    if not is_own_process_window(hwnd):
        return
    SWP_NOACTIVATE = 0x0010
    SWP_NOZORDER = 0x0004
    flags = SWP_NOACTIVATE
    z_after = wintypes.HWND(0)
    if topmost is None:
        flags |= SWP_NOZORDER
    else:
        z_after = wintypes.HWND(-1 if topmost else -2)
    ctypes.windll.user32.SetWindowPos(
        wintypes.HWND(hwnd),
        z_after,
        int(x),
        int(y),
        int(w),
        int(h),
        flags,
    )


def _ensure_taskbar_toggle_style(hwnd: int) -> bool:
    """为无边框 WinForms 顶层窗口补齐 WS_MINIMIZEBOX | WS_SYSMENU，启用 Windows 10/11 原生任务栏点击切换。

    说明：
    - pywebview 的 frameless=True 将 FormBorderStyle 设为 None，会移除 WS_MINIMIZEBOX 与 WS_SYSMENU，
      导致主窗口在前台可见时再次点击任务栏图标无法触发系统最小化。
    - 仅补充 WS_MINIMIZEBOX (0x00020000) 与 WS_SYSMENU (0x00080000)，不添加 WS_CAPTION/WS_THICKFRAME/WS_BORDER，
      保持纯无边框尺寸与 Win10/11 圆角零破坏，且不干扰任务栏右键菜单与关闭拦截。
    - 幂等操作：样式位已齐全时直接返回 True，不触发额外消息或界面闪动。
    """
    if not is_own_process_window(hwnd):
        return False
    try:
        user32 = ctypes.windll.user32
        hw = wintypes.HWND(hwnd)
        GWL_STYLE = -16
        WS_MINIMIZEBOX = 0x00020000
        WS_SYSMENU = 0x00080000
        required = WS_MINIMIZEBOX | WS_SYSMENU

        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = wintypes.LONG
        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
        user32.SetWindowLongW.restype = wintypes.LONG

        cur_style = int(user32.GetWindowLongW(hw, GWL_STYLE)) & 0xFFFFFFFF
        if (cur_style & required) == required:
            return True

        new_style = cur_style | required
        user32.SetWindowLongW(hw, GWL_STYLE, ctypes.c_long(new_style).value)
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_NOZORDER = 0x0004
        SWP_NOACTIVATE = 0x0010
        SWP_FRAMECHANGED = 0x0020
        user32.SetWindowPos(
            hw,
            wintypes.HWND(0),
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        after_style = int(user32.GetWindowLongW(hw, GWL_STYLE)) & 0xFFFFFFFF
        return (after_style & required) == required
    except Exception:
        return False


class _DwmMargins(ctypes.Structure):
    _fields_ = [
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    ]


def _apply_window_chrome(hwnd: int, is_dark: bool, radius_dip: int = 0) -> None:
    """Windows 10/11 统一利落直角无边框装饰：补齐任务栏切换样式，禁用强裁圆角与 1px 异色框。"""
    del radius_dip
    if not is_own_process_window(hwnd):
        return
    _ensure_taskbar_toggle_style(hwnd)
    try:
        dwmapi = ctypes.windll.dwmapi
        hw = wintypes.HWND(hwnd)
        dark_val = ctypes.c_int(1 if is_dark else 0)
        dwmapi.DwmSetWindowAttribute(hw, 20, ctypes.byref(dark_val), ctypes.sizeof(dark_val))
        if is_windows_11():
            # DWMWA_WINDOW_CORNER_PREFERENCE=33, DWMWCP_DONOTROUND=1；DWMWA_BORDER_COLOR=34, DWMWA_COLOR_NONE
            corner_pref = ctypes.c_int(1)
            dwmapi.DwmSetWindowAttribute(hw, 33, ctypes.byref(corner_pref), ctypes.sizeof(corner_pref))
            no_border = ctypes.c_uint(0xFFFFFFFE)
            dwmapi.DwmSetWindowAttribute(hw, 34, ctypes.byref(no_border), ctypes.sizeof(no_border))
        else:
            # Windows 10：禁用非客户区 DWM 渲染并清零边距，保持原生利落直角且零白边，绝不调用 SetWindowRgn 强裁圆角
            nc_disabled = ctypes.c_int(1)
            dwmapi.DwmSetWindowAttribute(hw, 2, ctypes.byref(nc_disabled), ctypes.sizeof(nc_disabled))
            margins = _DwmMargins(0, 0, 0, 0)
            dwmapi.DwmExtendFrameIntoClientArea(hw, ctypes.byref(margins))
    except Exception:
        pass


def _sync_native_form_backcolor(win: Optional[webview.Window], is_dark: bool) -> None:
    """同步 WinForms 容器背景色，防止 Windows 10 缩放或切换主题瞬间透出异色边缘。"""
    if win is None or sys.platform != "win32":
        return
    native = getattr(win, "native", None)
    if native is None:
        return
    try:
        from System import Action
        from System.Drawing import Color

        col = Color.FromArgb(32, 32, 32) if is_dark else Color.FromArgb(240, 242, 245)

        def _apply():
            try:
                if not native.IsDisposed:
                    native.BackColor = col
            except Exception:
                pass

        if getattr(native, "InvokeRequired", False):
            native.BeginInvoke(Action(_apply))
        else:
            _apply()
    except Exception:
        pass


def _attach_rounded_resize_hook(win: Optional[webview.Window], radius_dip: int = 10) -> None:
    """在 WinForms 窗口尺寸、显隐、最大化/还原及 DPI 变化时自动重算圆角外轮廓（确保 Win10 全场景零残留）。"""
    if win is None or sys.platform != "win32":
        return
    native = getattr(win, "native", None)
    if native is None or getattr(native, "_battdock_rgn_hooked", False):
        return
    try:
        def _on_rgn_refresh(_s, _e):
            try:
                if native.IsDisposed or not native.Visible:
                    return
                hwnd = int(native.Handle.ToInt64())
                if not hwnd:
                    return
                user32 = ctypes.windll.user32
                hw = wintypes.HWND(hwnd)
                # 游戏切换分辨率/DPI 广播时跳过已隐藏或最小化窗口，避免在 Win10 下对不可见窗触发多余 DWM/区域重绘
                if not user32.IsWindowVisible(hw) or user32.IsIconic(hw):
                    return
                apply_window_rounded_corners(hwnd, radius_dip=radius_dip, scale=_get_dpi_scale(hwnd))
            except Exception:
                pass

        native.SizeChanged += _on_rgn_refresh
        native.Resize += _on_rgn_refresh
        native.VisibleChanged += _on_rgn_refresh
        try:
            native.DpiChanged += _on_rgn_refresh
        except Exception:
            pass
        setattr(native, "_battdock_rgn_hooked", True)
    except Exception:
        pass


_FLICKER_PATCH_INSTALLED = False
_WINFORMS_VISUAL_STYLES_INIT = False
_WINFORMS_INIT_LOCK = threading.Lock()


def _ensure_winforms_visual_styles_once() -> None:
    """在创建任意 WinForms 窗体前安全初始化 VisualStyles，并记录全局标记供 pywebview 复用。"""
    global _WINFORMS_VISUAL_STYLES_INIT
    with _WINFORMS_INIT_LOCK:
        if _WINFORMS_VISUAL_STYLES_INIT:
            return
        try:
            import clr

            clr.AddReference("System.Windows.Forms")
            import System.Windows.Forms as WinForms

            WinForms.Application.EnableVisualStyles()
            WinForms.Application.SetCompatibleTextRenderingDefault(False)
        except Exception:
            pass
        _WINFORMS_VISUAL_STYLES_INIT = True


class _WinFormsUiHost:
    """轻量原生 WinForms 隐藏消息宿主（零 WebView2 依赖）。

    用于静默开机自启期托管任务栏电量条、桌面悬浮窗、托盘悬停浮层与低电量弹窗，
    同时挂载 Hidden Owner 窗关机守卫与 SystemEvents.SessionEnding 秒退监听。
    """

    def __init__(self, *, on_session_ending: Optional[Callable[[], Any]] = None) -> None:
        self._on_session_ending = on_session_ending
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._started = False
        self._stopped = False
        self._form: Any = None
        self._hwnd: int = 0
        self._ctx: Any = None
        self._thread: Any = None
        self._session_handler: Any = None

    def get_form(self) -> Any:
        form = self._form
        if form is None:
            return None
        try:
            if getattr(form, "IsDisposed", True) or not getattr(form, "IsHandleCreated", False):
                return None
            return form
        except Exception:
            return None

    def is_running(self) -> bool:
        return self.get_form() is not None and not self._stopped

    def start(self, wait_timeout: float = 3.0) -> bool:
        if sys.platform != "win32" or is_os_shutting_down():
            return False
        with self._lock:
            if self._stopped:
                return False
            if self._started:
                need_wait = not self._ready.is_set()
            else:
                self._started = True
                self._ready.clear()
                need_wait = True
                try:
                    import clr

                    clr.AddReference("System.Windows.Forms")
                    clr.AddReference("System.Drawing")
                    clr.AddReference("System.Threading")
                    from System.Threading import ApartmentState, Thread, ThreadStart

                    def _sta_entry() -> None:
                        try:
                            import System.Windows.Forms as WinForms
                            from Microsoft.Win32 import SystemEvents
                            from System.Drawing import Point, Size

                            _ensure_winforms_visual_styles_once()
                            form = WinForms.Form()
                            form.Text = f"{APP_NAME} Hidden Host"
                            form.FormBorderStyle = getattr(WinForms.FormBorderStyle, "None")
                            form.ShowInTaskbar = False
                            form.StartPosition = WinForms.FormStartPosition.Manual
                            form.Size = Size(0, 0)
                            form.Location = Point(-32000, -32000)
                            form.Opacity = 0.0
                            form.Enabled = False
                            # 仅强制创建隐藏句柄而不 Show()，绝不出现在任务栏或 Alt+Tab
                            form.CreateHandle()
                            hwnd = int(form.Handle.ToInt64())
                            attach_winforms_shutdown_guard(form, on_end_session=self._on_session_ending)

                            def _on_sys_session_ending(_sender, args) -> None:
                                try:
                                    if args is not None:
                                        args.Cancel = False
                                except Exception:
                                    pass
                                mark_os_shutting_down(True)
                                trigger_os_shutdown_exit(on_end_session=self._on_session_ending)

                            try:
                                SystemEvents.SessionEnding += _on_sys_session_ending
                                self._session_handler = _on_sys_session_ending
                            except Exception:
                                pass

                            ctx = WinForms.ApplicationContext()
                            self._form = form
                            self._hwnd = hwnd
                            self._ctx = ctx
                            self._ready.set()
                            WinForms.Application.Run(ctx)
                        except Exception:
                            self._ready.set()
                        finally:
                            self._form = None
                            self._hwnd = 0
                            self._ctx = None

                    t = Thread(ThreadStart(_sta_entry))
                    t.SetApartmentState(ApartmentState.STA)
                    t.IsBackground = True
                    t.Name = "BattDock-WinFormsHost"
                    self._thread = t
                    t.Start()
                except Exception:
                    self._started = False
                    self._ready.set()
                    return False
        if need_wait:
            self._ready.wait(timeout=max(0.2, float(wait_timeout)))
        return self.get_form() is not None

    def stop(self, *, fast_shutdown: bool = False) -> None:
        with self._lock:
            self._stopped = True
            form = self._form
            hwnd = self._hwnd
            ctx = self._ctx
            sess_handler = self._session_handler
            self._session_handler = None
        if fast_shutdown or is_os_shutting_down():
            self._form = None
            self._hwnd = 0
            self._ctx = None
            return
        if form is None:
            return
        try:
            from System import Action

            def _cleanup_ui() -> None:
                try:
                    if sess_handler is not None:
                        from Microsoft.Win32 import SystemEvents

                        SystemEvents.SessionEnding -= sess_handler
                except Exception:
                    pass
                try:
                    if hwnd:
                        remove_shutdown_wndproc_hook(hwnd)
                except Exception:
                    pass
                try:
                    if not getattr(form, "IsDisposed", True):
                        form.Close()
                        form.Dispose()
                except Exception:
                    pass
                try:
                    if ctx is not None:
                        ctx.ExitThread()
                except Exception:
                    pass

            if getattr(form, "IsHandleCreated", False) and not getattr(form, "IsDisposed", True):
                if getattr(form, "InvokeRequired", False):
                    form.BeginInvoke(Action(_cleanup_ui))
                else:
                    _cleanup_ui()
        except Exception:
            pass


def _install_flicker_free_patch() -> None:
    """在 WinForms BrowserForm 创建瞬间设置 Opacity=0，待页面首帧与精确居中全部就绪后再原子显现。

    彻底消除两类闪烁：
    1. WebView2 冷初始化期间先露出空白纯色框再刷出页面；
    2. WinForms 切换 frameless 时尺寸微缩后二次调整位置/大小造成的跳动，以及 hidden=True 时
       pywebview 内部 Show()/Hide() 引发的一瞬闪现。
    同时为 BrowserForm 注入完整 Windows 关机/任务管理器关闭放行与防 WebView2 关机阻塞补丁。
    """
    global _FLICKER_PATCH_INSTALLED
    if _FLICKER_PATCH_INSTALLED or sys.platform != "win32":
        return
    try:
        from webview.platforms import winforms

        # 始终经由同一把锁串行初始化 VisualStyles，并无条件置位 _already_set_up_app，
        # 彻底杜绝 _WinFormsUiHost 与 pywebview 跨线程并发调用 SetCompatibleTextRenderingDefault 冲突。
        _ensure_winforms_visual_styles_once()
        winforms._already_set_up_app = True

        orig_init = winforms.BrowserView.BrowserForm.__init__
        orig_on_closing = winforms.BrowserView.BrowserForm.on_closing
        orig_on_close = winforms.BrowserView.BrowserForm.on_close

        def _patched_init(form_self, window, cache_dir):
            orig_init(form_self, window, cache_dir)
            try:
                form_self.Opacity = 0.0
                bg_hex = str(getattr(window, "background_color", "") or "").lstrip("#")
                if len(bg_hex) == 6:
                    from System.Drawing import Color

                    form_self.BackColor = Color.FromArgb(
                        int(bg_hex[0:2], 16),
                        int(bg_hex[2:4], 16),
                        int(bg_hex[4:6], 16),
                    )
            except Exception:
                pass
            try:
                attach_winforms_shutdown_guard(form_self)
                hwnd = int(form_self.Handle.ToInt64())
                if hwnd and getattr(window, "frameless", False):
                    _ensure_taskbar_toggle_style(hwnd)
                    is_dark = str(getattr(window, "background_color", "") or "").upper() == "#202020"
                    _apply_window_chrome(hwnd, is_dark)
            except Exception:
                pass

        def _patched_on_closing(form_self, sender, args):
            # Windows 关机/重启/注销或任务管理器关闭时无条件放行，绝不进入 close_to_tray 拦截
            reason = getattr(args, "CloseReason", None)
            if should_allow_form_closing(reason):
                try:
                    args.Cancel = False
                except Exception:
                    pass
                if is_os_shutting_down() or not is_task_manager_close_reason(reason):
                    mark_os_shutting_down(True)
                    trigger_os_shutdown_exit()
                return
            orig_on_closing(form_self, sender, args)

        def _patched_on_close(form_self, *args, **kwargs):
            # 关机态跳过 WebView2 clear_user_data() 与同步 Invoke，防止关机挂起
            if is_os_shutting_down():
                return
            try:
                orig_on_close(form_self, *args, **kwargs)
            except Exception:
                # 兜底：若 WebView2 尚未完全就绪时关闭导致 pywebview clear_user_data 抛错，
                # 仍确保退出 WinForms 消息循环而不挂起主线程
                try:
                    import System.Windows.Forms as WinForms

                    if len(winforms.BrowserView.instances) == 0:
                        WinForms.Application.Exit()
                except Exception:
                    pass

        winforms.BrowserView.BrowserForm.__init__ = _patched_init
        winforms.BrowserView.BrowserForm.on_closing = _patched_on_closing
        winforms.BrowserView.BrowserForm.on_close = _patched_on_close
        _FLICKER_PATCH_INSTALLED = True
    except Exception:
        pass


_FORM_ANIM_TIMERS: dict[int, object] = {}


def _cancel_form_animation(native_form) -> None:
    """取消某 WinForms 窗体上正在运行的过渡定时器，防止快速操作动画堆积。"""
    if native_form is None:
        return
    key = id(native_form)
    timer = _FORM_ANIM_TIMERS.pop(key, None)
    if timer is not None:
        try:
            timer.Stop()
            timer.Dispose()
        except Exception:
            pass


def _animate_form_transition(
    native_form,
    start_opacity: float,
    end_opacity: float,
    duration_ms: int,
    start_pos: Optional[tuple[int, int]] = None,
    end_pos: Optional[tuple[int, int]] = None,
    on_complete=None,
) -> None:
    """在 WinForms UI 线程运行轻量非阻塞 Ease-Out 过渡动画（16ms 步进，随时可打断）。"""
    if native_form is None:
        return
    _cancel_form_animation(native_form)
    try:
        if native_form.IsDisposed:
            return
    except Exception:
        return

    if duration_ms <= 0:
        try:
            if end_pos is not None:
                from System.Drawing import Point
                native_form.Location = Point(int(end_pos[0]), int(end_pos[1]))
            native_form.Opacity = max(0.0, min(1.0, float(end_opacity)))
            if on_complete:
                on_complete()
        except Exception:
            pass
        return

    try:
        import System.Windows.Forms as WinForms
        from System.Drawing import Point

        key = id(native_form)
        t0 = time.perf_counter()
        dur_sec = max(0.05, duration_ms / 1000.0)
        if start_pos is not None:
            native_form.Location = Point(int(start_pos[0]), int(start_pos[1]))
        native_form.Opacity = max(0.0, min(1.0, float(start_opacity)))

        timer = WinForms.Timer()
        timer.Interval = 16

        def _tick(_s, _e):
            try:
                if native_form.IsDisposed:
                    _cancel_form_animation(native_form)
                    return
                p = min(1.0, (time.perf_counter() - t0) / dur_sec)
                # Cubic Ease-Out: 自然顺滑、无弹簧回弹
                eased = 1.0 - (1.0 - p) ** 3
                cur_op = start_opacity + (end_opacity - start_opacity) * eased
                native_form.Opacity = max(0.0, min(1.0, cur_op))
                if start_pos is not None and end_pos is not None:
                    cx = int(round(start_pos[0] + (end_pos[0] - start_pos[0]) * eased))
                    cy = int(round(start_pos[1] + (end_pos[1] - start_pos[1]) * eased))
                    native_form.Location = Point(cx, cy)
                if p >= 1.0:
                    _cancel_form_animation(native_form)
                    if on_complete:
                        on_complete()
            except Exception:
                _cancel_form_animation(native_form)

        timer.Tick += _tick
        _FORM_ANIM_TIMERS[key] = timer
        timer.Start()
    except Exception:
        try:
            native_form.Opacity = max(0.0, min(1.0, float(end_opacity)))
            if on_complete:
                on_complete()
        except Exception:
            pass


def _animate_layered_form_transition(
    native_form,
    hwnd: int,
    start_opacity: float,
    end_opacity: float,
    duration_ms: int,
    start_pos: Optional[tuple[int, int]] = None,
    end_pos: Optional[tuple[int, int]] = None,
    on_complete=None,
) -> None:
    """使用原生 Win32 SetLayeredWindowAttributes + SetWindowPos(SWP_NOACTIVATE) 播放淡入/淡出动画。

    专用于低电量提醒弹窗等非激活置顶工具窗，彻底避免 WinForms Form.Opacity 触发 UpdateLayered()
    覆盖 WS_EX_NOACTIVATE / WS_EX_TOOLWINDOW 扩展样式。
    """
    if native_form is None or not hwnd:
        return
    _cancel_form_animation(native_form)
    try:
        if native_form.IsDisposed:
            return
    except Exception:
        return

    SWP_NOSIZE = 0x0001
    SWP_NOZORDER = 0x0004
    SWP_NOACTIVATE = 0x0010

    def _apply_step(alpha_val: float, pos: Optional[tuple[int, int]] = None) -> None:
        clamped = max(0.0, min(1.0, float(alpha_val)))
        setattr(native_form, "_battdock_alpha", clamped)
        set_layered_window_alpha(hwnd, clamped)
        if pos is not None:
            ctypes.windll.user32.SetWindowPos(
                wintypes.HWND(hwnd),
                wintypes.HWND(0),
                int(pos[0]),
                int(pos[1]),
                0,
                0,
                SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE,
            )

    if duration_ms <= 0:
        try:
            _apply_step(end_opacity, end_pos)
            if on_complete:
                on_complete()
        except Exception:
            pass
        return

    try:
        import System.Windows.Forms as WinForms

        key = id(native_form)
        t0 = time.perf_counter()
        dur_sec = max(0.05, duration_ms / 1000.0)
        _apply_step(start_opacity, start_pos)

        timer = WinForms.Timer()
        timer.Interval = 16

        def _tick(_s, _e):
            try:
                if native_form.IsDisposed:
                    _cancel_form_animation(native_form)
                    return
                p = min(1.0, (time.perf_counter() - t0) / dur_sec)
                eased = 1.0 - (1.0 - p) ** 3
                cur_op = start_opacity + (end_opacity - start_opacity) * eased
                cur_pos = None
                if start_pos is not None and end_pos is not None:
                    cx = int(round(start_pos[0] + (end_pos[0] - start_pos[0]) * eased))
                    cy = int(round(start_pos[1] + (end_pos[1] - start_pos[1]) * eased))
                    cur_pos = (cx, cy)
                _apply_step(cur_op, cur_pos)
                if p >= 1.0:
                    _cancel_form_animation(native_form)
                    if on_complete:
                        on_complete()
            except Exception:
                _cancel_form_animation(native_form)

        timer.Tick += _tick
        _FORM_ANIM_TIMERS[key] = timer
        timer.Start()
    except Exception:
        try:
            _apply_step(end_opacity, end_pos)
            if on_complete:
                on_complete()
        except Exception:
            pass


def _set_form_visibility(
    win: Optional[webview.Window],
    visible: bool,
    opacity: float = 1.0,
    activate: bool = False,
    fade_ms: int = 0,
    on_complete: Optional[Callable[[], None]] = None,
) -> None:
    """在 WinForms UI 线程原子控制窗体显隐，并支持非阻塞淡入/淡出（随时可打断）。"""
    if win is None:
        if on_complete:
            on_complete()
        return
    native = getattr(win, "native", None)
    if native is None:
        if on_complete:
            on_complete()
        return

    def _do():
        try:
            if native.IsDisposed:
                if on_complete:
                    on_complete()
                return
            _cancel_form_animation(native)
            if visible:
                native.Enabled = True
                native.UseWaitCursor = False
                if fade_ms > 0 and opacity > 0.05:
                    native.Opacity = 0.0
                    if not native.Visible:
                        native.Show()
                    if activate:
                        native.Activate()
                    _animate_form_transition(native, 0.0, opacity, fade_ms, on_complete=on_complete)
                else:
                    if not native.Visible:
                        native.Show()
                    native.Opacity = max(0.0, min(1.0, float(opacity)))
                    if activate:
                        native.Activate()
                        try:
                            br = getattr(native, "browser", None)
                            wv = getattr(br, "webview", None) if br is not None else None
                            if wv is not None and not getattr(wv, "IsDisposed", True):
                                wv.Enabled = True
                                wv.UseWaitCursor = False
                                try:
                                    native.ActiveControl = wv
                                except Exception:
                                    pass
                                try:
                                    wv.Select()
                                except Exception:
                                    pass
                                wv.Focus()
                        except Exception:
                            pass
                    if on_complete:
                        on_complete()
            else:
                if fade_ms > 0 and native.Visible and float(native.Opacity) > 0.05:
                    def _hide_after():
                        try:
                            if not native.IsDisposed:
                                native.Opacity = 0.0
                                native.Hide()
                        except Exception:
                            pass
                    _animate_form_transition(native, float(native.Opacity), 0.0, fade_ms, on_complete=_hide_after)
                else:
                    native.Opacity = 0.0
                    if native.Visible:
                        native.Hide()
        except Exception:
            pass

    try:
        from System import Action

        if getattr(native, "InvokeRequired", False):
            native.Invoke(Action(_do))
        else:
            _do()
    except Exception:
        pass


def _is_window_alive(win: Optional[webview.Window], hwnd: int = 0) -> bool:
    """检查 pywebview 窗口与底层 WinForms / Win32 句柄是否仍然有效未销毁。"""
    if win is None:
        return False
    native = getattr(win, "native", None)
    if native is None:
        return False
    try:
        if getattr(native, "IsDisposed", True):
            return False
        h = 0
        try:
            h = int(native.Handle.ToInt64())
        except Exception:
            try:
                h = int(native.Handle)
            except Exception:
                h = int(hwnd or 0)
        if not h:
            return False
        if sys.platform == "win32" and not is_own_process_window(h):
            return False
        return True
    except Exception:
        return False


def _clear_native_pointer_state(win: Optional[webview.Window]) -> None:
    """递归向 WinForms 窗口及深层 WebView2 / Chrome_RenderWidgetHostHWND 投递取消捕获与鼠标离开消息。"""
    if win is None or sys.platform != "win32":
        return
    native = getattr(win, "native", None)
    if native is None:
        return
    try:
        if getattr(native, "IsDisposed", True):
            return
        hwnd = int(native.Handle.ToInt64())
        if not hwnd:
            return
        user32 = ctypes.windll.user32
        WM_CANCELMODE = 0x001F
        WM_MOUSELEAVE = 0x02A3
        user32.PostMessageW(wintypes.HWND(hwnd), WM_CANCELMODE, 0, 0)
        user32.PostMessageW(wintypes.HWND(hwnd), WM_MOUSELEAVE, 0, 0)

        # 使用 EnumChildWindows 递归穿透 WebView2 -> Chrome_WidgetWin_1 -> Chrome_RenderWidgetHostHWND
        descendants: list[int] = []
        ENUM_CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _collect(child_hwnd, _lp):
            if child_hwnd:
                descendants.append(int(child_hwnd))
            return len(descendants) < 64

        cb = ENUM_CB(_collect)
        user32.EnumChildWindows(wintypes.HWND(hwnd), cb, 0)
        for ch in descendants:
            user32.PostMessageW(wintypes.HWND(ch), WM_CANCELMODE, 0, 0)
            user32.PostMessageW(wintypes.HWND(ch), WM_MOUSELEAVE, 0, 0)
    except Exception:
        pass


def _bring_hwnd_to_foreground(hwnd: int, keep_topmost: bool = False) -> None:
    """将主窗口可靠置于前台（兼容从系统托盘、任务栏条或跨进程接管唤出，避免 Windows 前台锁阻拦）。"""
    if not is_own_process_window(hwnd):
        return
    try:
        user32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        hw = wintypes.HWND(hwnd)
        if user32.IsIconic(hw):
            user32.ShowWindow(hw, 9)  # SW_RESTORE
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_SHOWWINDOW = 0x0040
        if not keep_topmost:
            # 轻触 TOPMOST 再立即恢复 NOTOPMOST，稳定唤醒前台 Z 序且不改变用户置顶设置
            user32.SetWindowPos(hw, wintypes.HWND(-1), 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
            user32.SetWindowPos(hw, wintypes.HWND(-2), 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
        else:
            user32.SetWindowPos(hw, wintypes.HWND(-1), 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)

        fg_hwnd = int(user32.GetForegroundWindow() or 0)
        attached = False
        cur_tid = int(k32.GetCurrentThreadId() or 0)
        fg_tid = 0
        if fg_hwnd and fg_hwnd != hwnd:
            fg_tid = int(user32.GetWindowThreadProcessId(wintypes.HWND(fg_hwnd), None) or 0)
            if fg_tid and cur_tid and fg_tid != cur_tid:
                try:
                    attached = bool(user32.AttachThreadInput(fg_tid, cur_tid, True))
                except Exception:
                    attached = False
        try:
            try:
                user32.BringWindowToTop(hw)
            except Exception:
                pass
            user32.SetForegroundWindow(hw)
        finally:
            if attached and fg_tid and cur_tid:
                try:
                    user32.AttachThreadInput(fg_tid, cur_tid, False)
                except Exception:
                    pass
    except Exception:
        pass


def _is_webview_dom_loaded(win: Optional[webview.Window]) -> bool:
    """检查 pywebview 窗口是否已完成页面加载与桥接注入；未加载时绝不调用 evaluate_js 以防 20s 阻塞。"""
    if win is None:
        return False
    events = getattr(win, "events", None)
    loaded = getattr(events, "loaded", None) if events is not None else None
    if loaded is not None and hasattr(loaded, "is_set"):
        try:
            return bool(loaded.is_set())
        except Exception:
            return False
    return True


def _safe_eval_js(win: Optional[webview.Window], script: str) -> None:
    """非阻塞、线程安全地执行前端 JS：未就绪直接跳过（严禁触发 pywebview 20s loaded.wait），并始终异步投递不阻塞调用方。"""
    if not _is_window_alive(win):
        return
    if not _is_webview_dom_loaded(win):
        return

    def _run() -> None:
        try:
            if _is_window_alive(win) and _is_webview_dom_loaded(win):
                win.evaluate_js(script)
        except Exception:
            pass

    threading.Thread(target=_run, name="BattDock-EvalJS", daemon=True).start()


def _run_on_form_ui(win: Optional[webview.Window], fn) -> None:
    if win is None:
        return
    native = getattr(win, "native", None)
    if native is None:
        return
    try:
        from System import Action

        if getattr(native, "InvokeRequired", False):
            native.Invoke(Action(fn))
        else:
            fn()
    except Exception:
        pass


def ensure_app_ico() -> Optional[str]:
    """返回应用/文件夹 EXE 图标路径（优先保留定制的新软件 Logo 图标，不覆写已有文件）。"""
    if APP_ICON_ICO.exists() and APP_ICON_ICO.stat().st_size > 100:
        return str(APP_ICON_ICO)
    try:
        APP_ICON_ICO.parent.mkdir(parents=True, exist_ok=True)
        base = draw_battery_icon(size=256, percent=85, charging=False, connected=True)
        base.save(
            APP_ICON_ICO,
            format="ICO",
            sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)],
        )
        return str(APP_ICON_ICO)
    except Exception:
        return None


def _kind_cn(kind: str) -> str:
    return {
        KIND_MOUSE: "鼠标",
        KIND_HEADSET: "耳机",
        KIND_EARBUDS: "分体耳塞",
        KIND_KEYBOARD: "键盘",
        KIND_GAMEPAD: "手柄",
        KIND_SPEAKER: "音箱",
    }.get(kind, "外设")


def _connection_label(dev: DeviceBattery, lang: str = "zh-CN") -> str:
    """规范化本地化连接方式（绝不展示品牌技术词，无法确认则返回空字符串）。"""
    return format_connection_mode_cn(dev.connection_mode, lang=lang)


def _support_label(status: str, lang: str = "zh-CN") -> str:
    is_en = resolve_effective_language(lang) == "en-US"
    if is_en:
        return {
            STATUS_VERIFIED: "Hardware Verified",
            STATUS_PROTOCOL: "Protocol Supported",
            STATUS_UNSUPPORTED: "Unsupported",
        }.get(status, "Protocol Supported")
    return {
        STATUS_VERIFIED: "已真机验证",
        STATUS_PROTOCOL: "协议已实现待实测",
        STATUS_UNSUPPORTED: "暂不支持",
    }.get(status, "协议已实现待实测")


# ================= 三级/自定义低电量提醒状态机（含重复提醒冷却与单设备独立配置） =================

def evaluate_tiered_alerts(
    devices: list[DeviceBattery],
    cfg: AppConfig,
    alerted_map: dict[str, set[int]],
    last_alert_ts: Optional[dict[str, float]] = None,
    now_ts: Optional[float] = None,
) -> list[tuple[DeviceBattery, int]]:
    """评估本轮需要提醒的设备列表 [(device, threshold), ...]。"""
    now = time.time() if now_ts is None else now_ts
    triggered: list[tuple[DeviceBattery, int]] = []
    if not cfg.alerts_master_enabled:
        return triggered

    for dev in devices:
        tiers = get_device_tiers(cfg, dev.device_id, alt_ids=getattr(dev, "alt_device_ids", ()))
        seen = alerted_map.setdefault(dev.device_id, set())

        if (
            not tiers
            or not dev.connected
            or not dev.online
            or dev.asleep
            or getattr(dev, "stale", False)
            or getattr(dev, "from_cache", False)
            or dev.percent is None
        ):
            continue

        if dev.charging:
            seen.clear()
            if last_alert_ts is not None:
                last_alert_ts.pop(dev.device_id, None)
            continue

        pct = int(dev.percent)
        for t in list(seen):
            if pct >= t + 5:
                seen.discard(t)

        # 1. 检查是否触及新的未提醒档位
        pending = [t for t in tiers if pct <= t and t not in seen]
        if pending:
            for t in pending:
                seen.add(t)
            most_urgent = min(pending)
            if last_alert_ts is not None:
                last_alert_ts[dev.device_id] = now
            triggered.append((dev, most_urgent))
            continue

        # 2. 若用户开启了重复提醒且电量持续低于任意启用阈值，到达冷却间隔后再次提醒
        if cfg.repeat_alert_enabled and last_alert_ts is not None:
            active_hits = [t for t in tiers if pct <= t]
            if active_hits:
                interval_sec = max(60, int(cfg.repeat_interval_min) * 60)
                prev_ts = last_alert_ts.get(dev.device_id, 0.0)
                if now - prev_ts >= interval_sec:
                    last_alert_ts[dev.device_id] = now
                    triggered.append((dev, min(active_hits)))

    return triggered


# ================= 主应用控制器 =================

class MouseBatteryApp:
    def __init__(self, start_hidden: bool = False, *, profiler: Optional[StartupProfiler] = None) -> None:
        self._profiler: StartupProfiler = GLOBAL_STARTUP_PROFILER if profiler is None else profiler
        self._profiler.set_log_path(DATA_DIR / "startup_timing.log")
        self._profiler.set_meta("start_hidden", bool(start_hidden))
        self._profiler.set_meta("app_version", APP_VERSION)

        t_cfg0 = time.perf_counter()
        self.cfg: AppConfig = load_config()
        cfg_ms = (time.perf_counter() - t_cfg0) * 1000.0
        self.cfg.manual_devices = normalize_manual_device_rules(getattr(self.cfg, "manual_devices", []))
        self.start_hidden = start_hidden
        self._allow_show = not start_hidden
        self.manager = DeviceManager(debug_log_path=DATA_DIR / "hid_diagnostics.log")
        self.manager.set_debug_logging(self.cfg.debug_logging, DATA_DIR / "hid_diagnostics.log")
        self.manager.set_manual_rules(self.cfg.manual_devices)
        t_hist0 = time.perf_counter()
        self.history_store = BatteryHistoryStore()
        hist_ms = (time.perf_counter() - t_hist0) * 1000.0
        self._profiler.mark(
            "config_and_history_load",
            dur_ms=(time.perf_counter() - t_cfg0) * 1000.0,
            extra={"config_ms": round(cfg_ms, 2), "history_ms": round(hist_ms, 2)},
        )
        self.devices: list[DeviceBattery] = []
        self._manual_scan_lock = threading.Lock()
        self._icon_picker_lock = threading.Lock()
        self._icon_picker_busy = False
        self._manual_scan_state: dict[str, Any] = {
            "scanning": False,
            "probing": False,
            "candidates": [],
            "probe_result": None,
            "error": "",
        }
        self._known_devices: dict[str, DeviceBattery] = {}
        self._last_poll_ts: float = 0.0

        self.window: Optional[webview.Window] = None
        self.settings_window: Optional[webview.Window] = None  # 单窗口双视图架构下始终为 None（不再创建第二个 WebView2 窗口）
        self.hwnd: int = 0
        self.settings_hwnd: int = 0
        self._main_maximized = False
        self._settings_maximized = False
        self._main_revealed = False
        self._settings_ready = False
        self._settings_pending_reveal = False
        self._active_view: str = "main"  # main | settings
        self._active_settings_section: str = "general"
        self._reveal_lock = threading.Lock()
        self._window_lock = threading.Lock()
        self._mem_trim_lock = threading.Lock()
        self._mem_trim_timer: Optional[threading.Timer] = None
        self._recreating_main = False
        self._quitting = False
        self._os_shutting_down = False
        self._shutdown_exit_started = False
        self._shutdown_exit_completed = threading.Event()
        self._quit_lock = threading.Lock()
        self._winforms_host_lock = threading.Lock()
        self._winforms_host: Optional[_WinFormsUiHost] = None
        self._webview_loop_started = False
        self._deferred_ui_waiting = False
        self._main_ui_request_event = threading.Event()
        self._startup_scan_pending = False
        self._first_open_request_perf: float = 0.0

        # 后台监控与防并发轮询控制
        self._bg_started = False
        self._bg_lock = threading.Lock()
        self._active_bg_threads: set[str] = set()
        self._poll_lock = threading.Lock()
        self._poll_running = threading.Event()
        self._pending_lock = threading.RLock()
        self._pending_poll: Optional[tuple[str, bool, bool]] = None
        self._last_applied_poll_seq: int = 0
        self._charging_boost_until_mono: float = 0.0
        self._last_charging_map: dict[str, bool] = {}
        self._last_manual_refresh_mono: float = 0.0
        self._last_wakeup_poll_mono: float = 0.0
        self._device_change_hwnd: int = 0
        self._device_watch_error: str = ""
        self._device_change_timer: Optional[threading.Timer] = None
        self._device_settle_timer: Optional[threading.Timer] = None
        self._device_change_first_mono: float = 0.0
        self._session_hooked = False

        self._alert_window = None
        self._alert_timer: Optional[threading.Timer] = None
        self._alert_lock = threading.Lock()
        self._tray_lock = threading.RLock()
        self._tray: Optional[TrayIconController] = None
        self._floating_save_lock = threading.Lock()
        self._floating_save_pending = False
        self._floating_save_active = False
        self._stop_event = threading.Event()
        self._alerted_tiers: dict[str, set[int]] = {}
        self._last_alert_ts: dict[str, float] = {}
        self._last_cursor = _get_cursor_pos()

        # 软件在线更新状态（线程安全，推送给主窗口与设置窗口）
        self._update_lock = threading.Lock()
        self._update_cancel = threading.Event()
        self._update_abort_cb: Optional[Callable[[], None]] = None
        self._startup_cleanup_timer: Optional[threading.Timer] = None
        self._auto_update_timer: Optional[threading.Timer] = None
        self._ipc_server: Optional[_SingleInstanceIpcServer] = None
        self._last_update_check_mono: float = 0.0
        self._last_tray_icon_key: Optional[tuple[Any, ...]] = None
        self._last_tray_title: Optional[str] = None
        self._tray_mouse_missing_since: dict[str, float] = {}
        self._tray_held_mouse_percents: dict[str, int] = {}
        self._update_state: dict[str, Any] = {
            "status": "idle",  # idle | checking | up_to_date | available | downloading | verifying | preparing | restarting | error
            "current_version": APP_VERSION,
            "latest_version": "",
            "has_update": False,
            "dismissed": False,
            "cancelling": False,
            "release_url": RELEASES_PAGE_URL,
            "release_notes": "",
            "summary_items": [],
            "important_notice": "",
            "asset_name": "",
            "asset_url": "",
            "asset_size": 0,
            "sha256_url": "",
            "progress": 0,
            "downloaded_mb": 0.0,
            "total_mb": 0.0,
            "message": "",
            "checked_at": "",
            "can_auto_install": bool(IS_FROZEN),
        }

        # 拖拽状态（按窗口名区分）
        self._drag_state: dict[str, tuple[tuple[int, int], tuple[int, int], tuple[int, int]]] = {}

        # 桌面悬浮窗管理器（仅使用有效未销毁的 WinForms 宿主）
        self.floating_widget = DesktopFloatingWidget(
            get_native_host=self._get_alive_native_host,
            get_work_area=_get_tray_work_area,
            get_dpi_scale=lambda: _get_tray_monitor_metrics()[1],
            on_position_saved=self._on_floating_position_saved,
            on_double_click=self.show_main_window,
            get_work_area_for_rect=_get_rect_monitor_work_area_and_scale,
            on_dock_edge_changed=self._on_floating_dock_edge_changed,
            get_language=self._effective_language,
            on_session_ending=self.request_shutdown_exit,
        )

        # 系统托盘悬停紧凑电量浮层（独立非激活工具窗，复用当前设备快照，零新增轮询）
        self.tray_hover_popup = TrayHoverPopup(
            get_native_host=self._get_alive_native_host,
            get_rows_snapshot=self._build_tray_hover_rows,
            get_theme=self._effective_theme,
            get_animations_enabled=self._effective_animations,
            is_enabled=lambda: bool(self.cfg.tray_hover_popup_enabled),
            is_menu_open=self._is_tray_menu_open,
            get_language=self._effective_language,
            on_session_ending=self.request_shutdown_exit,
        )

        # 任务栏常显电量条（可选，默认关闭；复用统一设备快照、自定义圆角头像与托盘悬停/右键菜单）
        self.taskbar_strip = TaskbarBatteryStrip(
            get_native_host=self._get_alive_native_host,
            get_items_snapshot=self._build_taskbar_strip_items,
            is_enabled=lambda: bool(getattr(self.cfg, "taskbar_strip_enabled", False)),
            is_menu_open=self._is_tray_menu_open,
            on_left_click=self.show_main_window,
            on_right_click=self._show_tray_context_menu,
            on_hover_move=self.tray_hover_popup.on_tray_hover_move,
            on_interaction_start=lambda: self._hide_tray_hover_popup(instant=True),
            on_visibility_changed=self._on_taskbar_strip_visibility_changed,
            on_session_ending=self.request_shutdown_exit,
        )

    def _ensure_winforms_host(self) -> Any:
        """按需启动轻量原生 WinForms 隐藏宿主（零 WebView2），供托盘悬停/任务栏条/悬浮窗/弹窗使用。"""
        if self._quitting or self._os_shutting_down or is_os_shutting_down() or sys.platform != "win32":
            return None
        with self._winforms_host_lock:
            host = self._winforms_host
            if host is not None and host.is_running():
                return host.get_form()
            if host is None:
                host = _WinFormsUiHost(on_session_ending=self.request_shutdown_exit)
                self._winforms_host = host
        if host.start(wait_timeout=3.0):
            self._session_hooked = True
            return host.get_form()
        return None

    def _get_alive_native_host(self, *, ensure: bool = False):
        if self._quitting or self._os_shutting_down or is_os_shutting_down():
            return None
        host = self._winforms_host
        if host is not None:
            form = host.get_form()
            if form is not None:
                return form
        if _is_window_alive(self.window, self.hwnd):
            return getattr(self.window, "native", None)
        if ensure:
            # 前台直接启动模式在主 BrowserForm 尚未就绪前，不抢跑拉起第二个 _WinFormsUiHost STA 线程；
            # 待 _on_window_loaded 完成即直接复用主窗口单一 WinForms STA 线程。
            if not self.start_hidden and not self._main_revealed and not self._deferred_ui_waiting:
                return None
            return self._ensure_winforms_host()
        return None

    def get_startup_timing_snapshot(self) -> dict[str, Any]:
        """返回启动各阶段毫秒级打点快照（用于性能基准对比与脱敏诊断）。"""
        return self._profiler.snapshot()

    def _effective_theme(self) -> str:
        return resolve_effective_theme(self.cfg.theme)

    def _effective_language(self) -> str:
        cfg = getattr(self, "cfg", None)
        return resolve_effective_language(getattr(cfg, "language", "system"))

    def _effective_sort_mode(self) -> str:
        return normalize_device_sort_mode(getattr(self.cfg, "device_sort_mode", DEVICE_SORT_CUSTOM))

    def _sort_device_objects(
        self,
        devices: Optional[list[DeviceBattery]] = None,
        *,
        force_custom: bool = False,
    ) -> list[DeviceBattery]:
        """按当前排序模式（自定义 / 低电量优先）统一排序设备对象，同步主窗口、悬浮窗、悬停浮层与任务栏。"""
        pool = list(self.devices if devices is None else devices)
        mode = DEVICE_SORT_CUSTOM if force_custom else self._effective_sort_mode()
        if mode != "low_battery":
            ordered = sorted(
                enumerate(pool),
                key=lambda pair: (self._pref_for_device(pair[1]).order, pair[0], pair[1].device_id),
            )
            return [d for _, d in ordered]

        def _low_battery_key(pair: tuple[int, DeviceBattery]) -> tuple[int, int, int, int, int, str]:
            idx, dev = pair
            pref = self._pref_for_device(dev)
            retained = has_retained_battery(dev)
            is_stale = bool(getattr(dev, "stale", False) or not dev.online)
            live_pct = dev.percent if (dev.connected and (not is_stale or retained) and dev.percent is not None) else None
            if live_pct is not None:
                is_chg = 1 if (has_effective_charging(dev) or has_effective_full(dev)) else 0
                return (0, int(live_pct), is_chg, pref.order, idx, dev.device_id)
            return (1, 999, 1, pref.order, idx, dev.device_id)

        ordered = sorted(enumerate(pool), key=_low_battery_key)
        return [d for _, d in ordered]

    def _effective_animations(self) -> bool:
        return resolve_effective_animations(self.cfg.animations_enabled)

    def _is_test_alert_allowed(self) -> bool:
        """正式打包发布版隐藏测试弹窗入口，仅测试版或源码模式开放。"""
        return not is_release_build(IS_FROZEN, APP_VERSION)

    def _alt_ids_for(self, device_id: Optional[str]) -> tuple[str, ...]:
        """查询双模合卡设备的关联备用通道 device_id，用于跨模式无缝继承用户偏好。"""
        did = str(device_id or "").strip()
        if not did:
            return ()
        for d in self.devices:
            if d.device_id == did:
                return tuple(getattr(d, "alt_device_ids", ()) or ())
        known = self._known_devices.get(did)
        if known is not None:
            return tuple(getattr(known, "alt_device_ids", ()) or ())
        return ()

    def _pref_for_device(self, dev: DeviceBattery):
        return get_device_pref(self.cfg, dev.device_id, alt_ids=getattr(dev, "alt_device_ids", ()))

    def _sorted_devices(self, include_hidden: bool = False) -> list[dict[str, Any]]:
        """生成带独立偏好、排序、状态配色、历史充电摘要与提醒阈值的统一前端设备列表。"""
        lang = self._effective_language()
        ordered_devs = self._sort_device_objects(self.devices)
        result: list[dict[str, Any]] = []
        for dev in ordered_devs:
            pref = self._pref_for_device(dev)
            if not include_hidden and pref.hidden:
                continue
            tiers = get_device_tiers(self.cfg, dev.device_id, alt_ids=getattr(dev, "alt_device_ids", ()))
            display_name = format_main_device_name(dev, alias=pref.alias)
            retained_sleep = has_retained_sleep_battery(dev)
            retained_battery = has_retained_battery(dev)
            is_stale = bool(getattr(dev, "stale", False) or (not dev.online))
            live_pct = dev.percent if (not is_stale or retained_battery) else None
            last_ok_ts = getattr(dev, "last_success_ts", None)
            alt_ids = tuple(getattr(dev, "alt_device_ids", ()) or ())
            last_chg_pct, last_chg_at = self.history_store.get_charge_summary(dev.device_id, alt_ids)
            d = dev.to_dict()
            d["original_name"] = dev.name
            d["raw_name"] = dev.raw_name or dev.name
            d["display_name"] = display_name
            d["connection_label"] = _connection_label(dev, lang=lang)
            d["retained_sleep"] = retained_sleep
            d["retained_battery"] = retained_battery
            d["live_percent"] = live_pct
            localized_bat_status = localize_status_text(dev.battery_status_text, lang)
            d["battery_status_text"] = localized_bat_status
            d["status_detail"] = localize_status_text(dev.status_detail, lang)
            d["last_success_str"] = (
                datetime.fromtimestamp(last_ok_ts).strftime("%H:%M") if last_ok_ts else ""
            )
            d["last_charged_pct"] = last_chg_pct
            d["last_charged_at"] = last_chg_at
            d["last_charged_time_text"] = format_relative_charge_time(last_chg_at, lang) if last_chg_at else ""
            eff_chg = has_effective_charging(dev)
            eff_full = has_effective_full(dev)
            chg_held = is_charging_held(dev)
            d["charging_held"] = chg_held
            d["effective_charging"] = eff_chg
            d["effective_full"] = eff_full
            d["subtitle"] = format_device_subtitle(
                connection_mode=dev.connection_mode,
                connected=dev.connected,
                online=dev.online,
                asleep=dev.asleep,
                charging=eff_chg,
                full=eff_full,
                percent=live_pct,
                battery_status=localized_bat_status,
                lang=lang,
            )
            d["support_label"] = _support_label(dev.support_status, lang=lang)
            d["manual_rule_id"] = dev.device_id if dev.provider_name == "manual_binding" else ""
            spec_type, spec_val = resolve_device_icon_spec(dev.kind, pref.custom_icon)
            d["icon_kind"] = spec_val if spec_type == "builtin" else canonical_device_icon_kind(dev.kind)
            d["custom_icon"] = pref.custom_icon
            d["custom_icon_url"] = get_custom_icon_data_url(pref.custom_icon) if spec_type == "file" else ""
            d["pref"] = asdict(pref)
            d["effective_tiers"] = tiers
            d["alert_level"] = self._compute_alert_level(dev, tiers)
            result.append(d)
        return result

    def _compute_alert_level(self, dev: DeviceBattery, tiers: list[int]) -> str:
        """返回 normal | tier1 | tier2 | tier3 | charging | offline | unknown。"""
        retained_battery = has_retained_battery(dev)
        if not dev.connected:
            return "offline"
        if not retained_battery and (not dev.online or dev.asleep or getattr(dev, "stale", False)):
            return "offline"
        if dev.percent is None:
            return "unknown"
        if has_effective_charging(dev) or has_effective_full(dev):
            return "charging"
        pct = int(dev.percent)
        # 按 3 级规则阈值判断色阶
        t1 = int(self.cfg.tier_rules[0]["threshold"]) if len(self.cfg.tier_rules) > 0 else 30
        t2 = int(self.cfg.tier_rules[1]["threshold"]) if len(self.cfg.tier_rules) > 1 else 20
        t3 = int(self.cfg.tier_rules[2]["threshold"]) if len(self.cfg.tier_rules) > 2 else 10
        if tiers:
            sorted_t = sorted(tiers, reverse=True)
            if len(sorted_t) >= 3:
                t1, t2, t3 = sorted_t[0], sorted_t[1], sorted_t[-1]
            elif len(sorted_t) == 2:
                t1, t2, t3 = sorted_t[0], sorted_t[1], min(10, sorted_t[1])
            elif len(sorted_t) == 1:
                t1 = t2 = t3 = sorted_t[0]
        if pct <= t3:
            return "tier3"
        if pct <= t2:
            return "tier2"
        if pct <= t1:
            return "tier1"
        return "normal"

    def _pick_floating_device(
        self, devices: Optional[list[DeviceBattery]] = None, *, held_mouse_percents: Optional[dict[str, int]] = None
    ) -> tuple[Optional[DeviceBattery], str]:
        fcfg = get_floating_config(self.cfg)
        current_devices = self.devices if devices is None else devices
        if fcfg.device_id and fcfg.device_id != "auto":
            for d in current_devices:
                if d.device_id == fcfg.device_id or fcfg.device_id in getattr(d, "alt_device_ids", ()):
                    pref = self._pref_for_device(d)
                    return d, (pref.alias or d.name)
        ordered_devices = self._sort_device_objects(current_devices)
        visible = [d for d in ordered_devices if not self._pref_for_device(d).hidden]
        pool = visible or ordered_devices
        live_with_pct = [
            d for d in pool
            if d.connected and d.online and not getattr(d, "stale", False) and d.percent is not None
        ]
        if live_with_pct:
            best = min(live_with_pct, key=lambda d: (int(d.percent or 100), pool.index(d)))
            return best, (self._pref_for_device(best).alias or best.name)
        retained_candidates: list[tuple[int, int, DeviceBattery]] = []
        for idx, d in enumerate(pool):
            disp_pct = get_tray_display_percent(d, held_mouse_percents)
            if disp_pct is not None:
                retained_candidates.append((disp_pct, idx, d))
        if retained_candidates:
            retained_candidates.sort(key=lambda item: (item[0], item[1]))
            best = retained_candidates[0][2]
            return best, (self._pref_for_device(best).alias or best.name)
        if pool:
            return pool[0], (self._pref_for_device(pool[0]).alias or pool[0].name)
        return None, tr("hover.no_devices", self._effective_language())

    def _build_state_dict(self) -> dict[str, Any]:
        lang = self._effective_language()
        updated_str = ""
        if self._last_poll_ts > 0:
            hm = datetime.fromtimestamp(self._last_poll_ts).strftime("%H:%M")
            updated_str = tr("date.today_time", lang, time=hm)

        visible_devices = self._sorted_devices(include_hidden=False)
        all_devices = self._sorted_devices(include_hidden=True)

        with self._update_lock:
            upd_snapshot = dict(self._update_state)
        with self._manual_scan_lock:
            manual_scan_snapshot = dict(self._manual_scan_state)

        return {
            "app_name": APP_NAME,
            "app_version": APP_VERSION,
            "app_author": APP_AUTHOR,
            "is_win11": is_windows_11(),
            "show_test_alert_btn": self._is_test_alert_allowed(),
            "effective_theme": self._effective_theme(),
            "effective_language": lang,
            "i18n": get_ui_translations(lang),
            "effective_animations": self._effective_animations(),
            "autostart": is_autostart_enabled(),
            "config": asdict(self.cfg),
            "devices": visible_devices,
            "all_devices": all_devices,
            "manual_devices": normalize_manual_device_rules(getattr(self.cfg, "manual_devices", [])),
            "manual_scan_state": manual_scan_snapshot,
            "device_icons": get_device_icons_svg_map(20),
            "updated_str": updated_str,
            "auto_monitor": bool(self.cfg.auto_monitor),
            "main_maximized": self._main_maximized,
            "settings_maximized": self._main_maximized,
            "active_view": self._active_view,
            "active_settings_section": self._active_settings_section,
            "github_repo_url": GITHUB_REPO_URL,
            "releases_page_url": RELEASES_PAGE_URL,
            "history_revision": int(getattr(self.history_store, "revision", 0)),
            "update_state": upd_snapshot,
        }

    def _is_ui_window_visible(self, win: Optional[webview.Window], hwnd: int = 0) -> bool:
        if not _is_window_alive(win, hwnd):
            return False
        if win is self.window and not self._main_revealed:
            return False
        if sys.platform != "win32":
            return True
        try:
            h = hwnd
            if not h:
                native = getattr(win, "native", None)
                if native is not None:
                    h = int(native.Handle.ToInt64())
            if not h:
                return False
            user32 = ctypes.windll.user32
            hw = wintypes.HWND(h)
            return bool(user32.IsWindowVisible(hw) and not user32.IsIconic(hw))
        except Exception:
            return False

    def _push_state_to_ui(self, force: bool = False) -> None:
        if not _is_window_alive(self.window, self.hwnd):
            return
        if not _is_webview_dom_loaded(self.window):
            return
        if not force and not self._is_ui_window_visible(self.window, self.hwnd):
            return
        payload = json.dumps(self._build_state_dict(), ensure_ascii=False)
        script = f"window.applyState && applyState({payload});"
        _safe_eval_js(self.window, script)

    def _get_active_tier_thresholds(self, device_id: Optional[str] = None) -> tuple[int, int, int]:
        """读取当前生效的三级低电量阈值（支持单设备覆盖与用户自定义阈值）。"""
        rules = self.cfg.tier_rules if isinstance(self.cfg.tier_rules, list) else []
        t1 = int(rules[0]["threshold"]) if len(rules) > 0 else 30
        t2 = int(rules[1]["threshold"]) if len(rules) > 1 else 20
        t3 = int(rules[2]["threshold"]) if len(rules) > 2 else 10
        if device_id:
            pref = get_device_pref(self.cfg, device_id, alt_ids=self._alt_ids_for(device_id))
            if pref.custom_tiers_enabled and pref.custom_tiers:
                st = sorted(normalize_tiers(pref.custom_tiers), reverse=True)
                if len(st) >= 3:
                    return st[0], st[1], st[-1]
                if len(st) == 2:
                    return st[0], st[1], min(10, st[1])
                if len(st) == 1:
                    return st[0], st[0], st[0]
        return t1, t2, t3

    def _resolve_alert_tier(self, percent: int, device_id: Optional[str] = None) -> tuple[int, str]:
        """根据实际生效阈值判定低电量提醒等级与本地化标题。"""
        lang = self._effective_language()
        t1, t2, t3 = self._get_active_tier_thresholds(device_id)
        if percent <= t3:
            return (3, tr("alert.tier3", lang))
        if percent <= t2:
            return (2, tr("alert.tier2", lang))
        return (1, tr("alert.tier1", lang))

    def _build_floating_device_items(self, fcfg: FloatingWidgetConfig) -> list[FloatingDeviceItem]:
        """构建桌面悬浮窗设备条目列表（自动模式同时支持单设备与多设备展示，同步统一排序与双语）。"""
        lang = self._effective_language()
        ordered_devs = self._sort_device_objects(self.devices)
        visible_devs = [d for d in ordered_devs if not self._pref_for_device(d).hidden] or ordered_devs

        mode = (fcfg.device_id or "auto").strip()
        if mode == "lowest":
            picked, _ = self._pick_floating_device()
            selected_devs = [picked] if picked is not None else []
        elif mode not in ("auto", "all"):
            selected_devs = [
                d for d in ordered_devs
                if d.device_id == mode or mode in getattr(d, "alt_device_ids", ())
            ]
            if not selected_devs:
                picked, _ = self._pick_floating_device()
                selected_devs = [picked] if picked is not None else []
        else:
            selected_devs = visible_devs

        if not selected_devs:
            return []

        aliases = {
            d.device_id: self._pref_for_device(d).alias
            for d in selected_devs
            if self._pref_for_device(d).alias
        }
        if len(selected_devs) == 1 and (fcfg.custom_label or "").strip():
            labels = [(fcfg.custom_label or "").strip()]
        else:
            labels = resolve_tray_hover_device_names(selected_devs, aliases=aliases)

        items: list[FloatingDeviceItem] = []
        for dev, lbl in zip(selected_devs, labels):
            t1, t2, t3 = self._get_active_tier_thresholds(dev.device_id)
            retained_battery = has_retained_battery(dev)
            is_stale = bool(getattr(dev, "stale", False) or not dev.online)
            display_pct = dev.percent if (not is_stale or retained_battery) else None
            eff_chg = has_effective_charging(dev)
            eff_full = has_effective_full(dev)
            chg_held = is_charging_held(dev)
            sub = format_device_subtitle(
                dev.connection_mode,
                dev.connected,
                dev.online,
                dev.asleep,
                eff_chg,
                eff_full,
                display_pct,
                lang=lang,
            )
            if retained_battery and display_pct is not None:
                detail = f"{dev.name} · {sub} · {display_pct}%" if sub else f"{dev.name} · {display_pct}%"
            else:
                pct_s = f"{display_pct}%" if display_pct is not None else "—"
                detail = f"{dev.name} · {sub} · {pct_s}" if sub else f"{dev.name} · {pct_s}"

            pref = self._pref_for_device(dev)
            items.append(
                FloatingDeviceItem(
                    device_id=dev.device_id,
                    kind=dev.kind,
                    label=lbl,
                    percent=display_pct,
                    charging=eff_chg,
                    full=eff_full,
                    connected=bool(dev.connected),
                    online=bool(dev.online),
                    asleep=bool(dev.asleep),
                    stale=is_stale,
                    low_t1=t1,
                    low_t2=t2,
                    low_t3=t3,
                    hover_detail=detail,
                    custom_icon=pref.custom_icon,
                    lang=lang,
                    charging_held=chg_held,
                )
            )
        return items

    def _sync_floating_widget(self) -> None:
        if self._quitting or is_os_shutting_down():
            return
        fcfg = get_floating_config(self.cfg)
        if fcfg.enabled:
            self._get_alive_native_host(ensure=True)
        dev, _full_name = self._pick_floating_device()
        pref = self._pref_for_device(dev) if dev is not None else None
        compact_label = resolve_compact_device_label(
            dev,
            self.devices,
            custom_label=fcfg.custom_label,
            alias=(pref.alias if pref else ""),
        )
        t1, t2, t3 = self._get_active_tier_thresholds(dev.device_id if dev else None)
        floating_items = self._build_floating_device_items(fcfg)
        hover_detail = "\n".join(it.hover_detail for it in floating_items if it.hover_detail)
        self.floating_widget.sync(
            fcfg,
            dev,
            compact_label,
            self._effective_theme(),
            hover_detail=hover_detail,
            low_t1=t1,
            low_t2=t2,
            low_t3=t3,
            animations_enabled=self._effective_animations(),
            items=floating_items,
        )
        # 若低电量提醒窗正在显示，保证提醒窗始终维持独立最高优先级（高于悬浮窗且不抢焦点）
        self._keep_alert_above_other_windows()

    def _keep_alert_above_other_windows(self) -> None:
        with self._alert_lock:
            alert_form = self._alert_window
        if alert_form is None:
            return
        try:
            from System import Action

            def _reassert():
                try:
                    if alert_form.IsDisposed:
                        return
                    h = int(alert_form.Handle.ToInt64())
                    if h and ctypes.windll.user32.IsWindowVisible(wintypes.HWND(h)):
                        apply_non_activating_tool_style(h, layered=True)
                        set_window_topmost_noactivate(h, True, show=False)
                except Exception:
                    pass

            if getattr(alert_form, "InvokeRequired", False):
                alert_form.BeginInvoke(Action(_reassert))
            else:
                _reassert()
        except Exception:
            pass

    def _on_floating_position_saved(self, x: int, y: int) -> None:
        """WinForms 事件中只更新内存位置。后台合并持久化和界面同步。"""
        with self._floating_save_lock:
            if self._quitting:
                return
            self.cfg.floating = {**self.cfg.floating, "position_preset": "custom", "x": int(x), "y": int(y)}
            self._floating_save_pending = True
            if self._floating_save_active:
                return
            self._floating_save_active = True
        threading.Thread(target=self._flush_floating_position, daemon=True, name="BattDock-FloatingSave").start()

    def _on_floating_dock_edge_changed(self, edge: str) -> None:
        """记录贴边方向而不覆盖正常展开坐标或预设位置。"""
        clean_edge = str(edge or "").strip()
        if clean_edge not in ("left", "right"):
            clean_edge = ""
        with self._floating_save_lock:
            if self._quitting:
                return
            if str(self.cfg.floating.get("dock_edge", "") or "") == clean_edge:
                return
            self.cfg.floating = {**self.cfg.floating, "dock_edge": clean_edge}
            self._floating_save_pending = True
            if self._floating_save_active:
                return
            self._floating_save_active = True
        threading.Thread(target=self._flush_floating_position, daemon=True, name="BattDock-FloatingSave").start()

    def _flush_floating_position(self) -> None:
        try:
            while True:
                with self._floating_save_lock:
                    if not self._floating_save_pending:
                        self._floating_save_active = False
                        return
                    self._floating_save_pending = False
                try:
                    save_config(self.cfg)
                    if not self._quitting:
                        self._push_state_to_ui()
                except Exception:
                    logging.getLogger(__name__).exception("后台保存悬浮窗位置或推送界面失败")
        finally:
            with self._floating_save_lock:
                self._floating_save_active = False

    def _find_hwnd_for(self, win: Optional[webview.Window], title: str) -> int:
        """优先读取自身 WinForms/pywebview 句柄；仅在必要时用排除内部隐藏消息窗的 EnumWindows 兜底。"""
        if win is not None:
            native = getattr(win, "native", None)
            if native is not None and not getattr(native, "IsDisposed", False):
                hwnd = 0
                try:
                    hwnd = int(native.Handle.ToInt64())
                except Exception:
                    try:
                        hwnd = int(native.Handle)
                    except Exception:
                        hwnd = 0
                if hwnd and is_own_process_window(hwnd):
                    cls_name = get_window_class_name(hwnd)
                    if not _is_internal_message_window_class(cls_name):
                        return hwnd
        return _find_own_window_hwnd_by_title(title)

    # ================= 窗口控制（主窗口 & 独立设置窗口） =================

    def _resolve_main_logical_size(self) -> tuple[int, int]:
        """解析主窗口逻辑宽高；若沿用旧版 760x480 默认值则自动平滑升级至 800x520。"""
        raw_w = int(self.cfg.width or 0)
        raw_h = int(self.cfg.height or 0)
        if (raw_w, raw_h) in ((0, 0), (760, 480)):
            return MAIN_DEFAULT_SIZE
        return (
            max(580, raw_w or MAIN_DEFAULT_SIZE[0]),
            max(380, raw_h or MAIN_DEFAULT_SIZE[1]),
        )

    def _compute_main_initial_logical_bounds(self) -> tuple[int, int, int, int]:
        """计算主窗口首次创建时的逻辑坐标与尺寸 (log_x, log_y, log_w, log_h)，首帧直接居中无闪烁。"""
        work, scale = _get_current_monitor_work_area_and_scale()
        log_w, log_h = self._resolve_main_logical_size()
        phys_w = int(round(log_w * scale))
        phys_h = int(round(log_h * scale))
        px, py, pw, ph = _compute_centered_rect(work, phys_w, phys_h)
        return (
            int(round(px / scale)),
            int(round(py / scale)),
            max(580, int(round(pw / scale))),
            max(380, int(round(ph / scale))),
        )

    def _center_main_hwnd(self) -> None:
        """将主窗口无闪烁居中对齐到当前显示器可用工作区。"""
        if not is_own_process_window(self.hwnd):
            return
        user32 = ctypes.windll.user32
        work, scale = _get_current_monitor_work_area_and_scale()
        if user32.IsZoomed(wintypes.HWND(self.hwnd)):
            user32.ShowWindow(wintypes.HWND(self.hwnd), 9)
            self._main_maximized = False
        _wx, _wy, ww, wh = _get_window_rect(self.hwnd)
        if ww < 300 or wh < 200:
            log_w, log_h = self._resolve_main_logical_size()
            ww = int(round(log_w * scale))
            wh = int(round(log_h * scale))
        px, py, pw, ph = _compute_centered_rect(work, ww, wh)
        _set_window_pos(self.hwnd, px, py, pw, ph, topmost=self.cfg.topmost)

    def _compute_settings_target_phys_rect(self) -> tuple[int, int, int, int, float]:
        """计算设置窗口的目标物理矩形 (px, py, pw, ph, scale)：以主窗口为基准居中且严格限在工作区内。"""
        user32 = ctypes.windll.user32
        anchor: Optional[tuple[int, int, int, int]] = None
        if self.hwnd and user32.IsWindowVisible(wintypes.HWND(self.hwnd)) and not user32.IsIconic(wintypes.HWND(self.hwnd)):
            anchor = _get_window_rect(self.hwnd)
            work, scale = _get_window_monitor_work_area_and_scale(self.hwnd)
        else:
            work, scale = _get_current_monitor_work_area_and_scale()

        phys_w = int(round(SETTINGS_DEFAULT_SIZE[0] * scale))
        phys_h = int(round(SETTINGS_DEFAULT_SIZE[1] * scale))
        px, py, pw, ph = _compute_centered_rect(work, phys_w, phys_h, anchor_rect=anchor)
        return px, py, pw, ph, scale

    def _theme_bg_hex(self) -> str:
        return "#202020" if self._effective_theme() == "dark" else "#F0F2F5"

    def _present_main_window(
        self,
        *,
        view: Optional[str] = None,
        section: Optional[str] = None,
        push_state: bool = False,
        sync_view: bool = False,
        suppress_anim: bool = True,
        force_center: bool = False,
        fade_ms: int = 0,
    ) -> None:
        """统一权威的主窗口显现、激活与置前入口（首次冷启动显现与任务栏/托盘点击共用同一路径）。"""
        win = self.window
        if not _is_window_alive(win, self.hwnd):
            return

        # 始终优先从真实 BrowserForm 校准 HWND，绝不沿用历史或误判句柄
        hwnd = self._find_hwnd_for(win, WINDOW_TITLE)
        if hwnd:
            self.hwnd = hwnd
        else:
            hwnd = int(self.hwnd or 0)

        user32 = ctypes.windll.user32
        was_visible = bool(hwnd and user32.IsWindowVisible(wintypes.HWND(hwnd)))
        was_minimized = bool(hwnd and user32.IsIconic(wintypes.HWND(hwnd)))

        # 显现前清理残留交互状态，避免激活后投递 WM_CANCELMODE 打断 WebView2 焦点
        self._reset_window_interaction_state(win, hiding=False)

        if was_minimized and hwnd:
            user32.ShowWindow(wintypes.HWND(hwnd), 9)  # SW_RESTORE
            if force_center or not was_visible:
                self._center_main_hwnd()
            self._main_maximized = bool(user32.IsZoomed(wintypes.HWND(hwnd)))
        elif force_center or not was_visible:
            if hwnd:
                self._center_main_hwnd()

        if hwnd:
            _apply_window_chrome(hwnd, self._effective_theme() == "dark")

        if push_state:
            self._push_state_to_ui(force=True)
        if sync_view:
            self._sync_single_window_view_js(view, section, suppress_anim=suppress_anim)

        # 原子显现、激活 WinForms 窗体与 WebView2 焦点，并可靠置前
        _set_form_visibility(win, visible=True, opacity=1.0, activate=True, fade_ms=fade_ms)
        if hwnd:
            _bring_hwnd_to_foreground(hwnd, keep_topmost=self.cfg.topmost)

    def _reveal_main_if_needed(self) -> None:
        """在主窗口完成精确居中与首帧渲染后，走统一激活路径原子显现可交互主窗口。"""
        with self._reveal_lock:
            if self._main_revealed or not self._allow_show or not _is_window_alive(self.window, self.hwnd):
                return
            self._main_revealed = True
        # 首帧双 rAF 就绪后原子显现（fade_ms=0），消除 Opacity 0→1 反复切换 WS_EX_LAYERED 与点击吞没竞态
        self._present_main_window(force_center=True, fade_ms=0)

    def on_ui_ready(self, target: str) -> None:
        """前端首帧渲染完毕（双 requestAnimationFrame）后的就绪通知，触发无闪烁显现。"""
        del target
        now_p = time.perf_counter()
        t_wv_start = getattr(self, "_webview_init_start_perf", 0.0)
        wv_dur = (now_p - t_wv_start) * 1000.0 if t_wv_start > 0 else None
        self._profiler.mark("webview2_ready", dur_ms=wv_dur)
        if self._first_open_request_perf > 0.0:
            self._profiler.mark(
                "main_window_first_frame",
                dur_ms=(now_p - self._first_open_request_perf) * 1000.0,
            )
        self._profiler.flush_summary_if_enabled()
        self._reveal_main_if_needed()

    def _reset_window_interaction_state(
        self, win: Optional[webview.Window], hiding: bool = False, *, minimized: bool = False
    ) -> None:
        """清除窗口残留焦点、悬停、按下与文本选中状态，保持键盘导航与数据完整。"""
        if not _is_window_alive(win):
            return
        _clear_native_pointer_state(win)
        flag = "true" if hiding else "false"
        script = f"window.resetInteractionState && resetInteractionState({flag});"
        if win is self.window:
            status_hidden = "true" if hiding or minimized else "false"
            script += f"window.setStatusWindowHidden && setStatusWindowHidden({status_hidden});"
        _safe_eval_js(win, script)

    def _hook_os_session_ending(self, *, force_clr: bool = False) -> None:
        register_shutdown_callback(self.request_shutdown_exit)
        if self._session_hooked or sys.platform != "win32":
            return
        # 若当前尚未加载 .NET CLR（例如静默纯托盘冷启动），不要为了挂载 SystemEvents 而提前拉起 300ms+ CLR；
        # 此时纯 Win32 托盘与热插拔窗口已处理 WM_QUERYENDSESSION/WM_ENDSESSION，无 .NET-BroadcastEventWindow。
        if not force_clr and "clr" not in sys.modules:
            return
        try:
            from Microsoft.Win32 import SystemEvents

            def _on_session_ending(_sender, args) -> None:
                try:
                    if args is not None:
                        args.Cancel = False
                except Exception:
                    pass
                self._os_shutting_down = True
                mark_os_shutting_down(True)
                self.request_shutdown_exit()

            SystemEvents.SessionEnding += _on_session_ending
            self._session_hooked = True
        except Exception:
            pass

    def _cancel_background_memory_trim(self) -> None:
        with self._mem_trim_lock:
            tmr = self._mem_trim_timer
            self._mem_trim_timer = None
        if tmr is not None:
            try:
                tmr.cancel()
            except Exception:
                pass

    def _schedule_background_memory_trim(self, delay_sec: float = BACKGROUND_TRIM_DELAY_SEC) -> None:
        """在主窗口隐藏至托盘或静默后台启动完成后延迟修剪闲置工作集内存。"""
        if self._quitting:
            return
        self._cancel_background_memory_trim()
        wait_s = max(0.1, float(delay_sec))
        tmr = threading.Timer(wait_s, self._run_background_memory_trim)
        tmr.daemon = True
        with self._mem_trim_lock:
            if self._quitting:
                return
            self._mem_trim_timer = tmr
        tmr.start()

    def _run_background_memory_trim(self) -> bool:
        with self._mem_trim_lock:
            self._mem_trim_timer = None
        if self._quitting or self._allow_show or self._is_ui_window_visible(self.window, self.hwnd):
            return False
        clear_custom_icon_cache()
        try:
            self.tray_hover_popup.trim_caches()
        except Exception:
            pass
        try:
            self.taskbar_strip.trim_caches()
        except Exception:
            pass
        try:
            self.floating_widget.trim_caches()
        except Exception:
            pass
        return trim_process_working_set()

    def _hide_main_window(self) -> None:
        """统一隐藏主窗口至托盘（不销毁窗口实例，同时彻底清除交互残留状态并延迟修剪工作集）。"""
        self._allow_show = False
        self._drag_state.pop("main", None)
        if _is_window_alive(self.window, self.hwnd):
            self._reset_window_interaction_state(self.window, hiding=True)
            _set_form_visibility(self.window, visible=False, opacity=0.0)
        self._schedule_background_memory_trim(BACKGROUND_TRIM_DELAY_SEC)

    def _on_main_window_closing(self) -> bool:
        """拦截任务栏右键关闭、Alt+F4 与系统 WM_CLOSE，统一遵循 close_to_tray 设置；系统关机时无条件放行。"""
        if self._quitting or self._os_shutting_down or is_os_shutting_down():
            self._os_shutting_down = True
            return True
        if self.cfg.close_to_tray:
            self._hide_main_window()
            return False  # 取消原生销毁，保留有效主窗口实例并常驻托盘
        # 用户关闭“最小化至托盘”：走完整退出链路释放 HID/托盘/设置窗资源，不残留后台进程
        threading.Thread(target=self.quit_app, daemon=True).start()
        return False

    def _on_main_window_closed(self) -> None:
        with self._window_lock:
            self.window = None
            self.hwnd = 0
            self._main_maximized = False
            self._main_revealed = False
            self._recreating_main = False
        if not self._quitting and not self._os_shutting_down and not is_os_shutting_down() and not self.cfg.close_to_tray:
            threading.Thread(target=self.quit_app, daemon=True).start()

    def _on_settings_window_closing(self) -> bool:
        """设置窗口响应任务栏右键关闭或 Alt+F4 时同样隐藏复用，仅退出应用或系统关机时销毁。"""
        if self._quitting or self._os_shutting_down or is_os_shutting_down():
            return True
        self.close_settings_window()
        return False

    def _setup_main_window_visuals(self, win: webview.Window) -> None:
        """主窗口加载完成后的定位、利落直角外框装饰及显现处理（与后台监控服务启动解耦）。"""
        for _ in range(20):
            hwnd = self._find_hwnd_for(win, WINDOW_TITLE)
            if hwnd:
                self.hwnd = hwnd
                break
            time.sleep(0.04)

        if self.hwnd:
            _apply_window_chrome(self.hwnd, self._effective_theme() == "dark")
            work, scale = _get_window_monitor_work_area_and_scale(self.hwnd)
            log_w, log_h = self._resolve_main_logical_size()
            target_w = int(round(log_w * scale))
            target_h = int(round(log_h * scale))
            tpx, tpy, tpw, tph = _compute_centered_rect(work, target_w, target_h)
            _set_window_pos(self.hwnd, tpx, tpy, tpw, tph, topmost=self.cfg.topmost)
            if not self._allow_show:
                self._reset_window_interaction_state(win, hiding=True)
                _set_form_visibility(win, visible=False, opacity=0.0)

        if self._allow_show:
            # 兜底定时器（绝不先阻塞于 evaluate_js）：确保最迟 0.6s 显现真实可交互主窗口，
            # 正常情况下由前端 get_initial_state -> ui_ready() 在首帧就绪时立刻显现
            reveal_tmr = threading.Timer(0.6, self._reveal_main_if_needed)
            reveal_tmr.daemon = True
            reveal_tmr.start()

    def _on_main_window_minimized(self) -> None:
        """响应任务栏点击最小化或标题栏最小化：清理拖拽与悬停残留，绝不中断后台监控。"""
        self._drag_state.pop("main", None)
        if _is_window_alive(self.window, self.hwnd):
            self._reset_window_interaction_state(self.window, minimized=True)

    def _on_main_window_restored(self) -> None:
        """响应任务栏点击恢复或系统还原：同步圆角/最大化状态、清除残留高亮并刷新最新电量。"""
        if self._quitting or not _is_window_alive(self.window, self.hwnd):
            return
        self._cancel_background_memory_trim()
        if self.hwnd:
            try:
                user32 = ctypes.windll.user32
                if user32.IsIconic(wintypes.HWND(self.hwnd)):
                    return
                self._main_maximized = bool(user32.IsZoomed(wintypes.HWND(self.hwnd)))
            except Exception:
                pass
            _apply_window_chrome(self.hwnd, self._effective_theme() == "dark")
        self._reset_window_interaction_state(self.window, hiding=False)
        threading.Thread(target=self._push_state_to_ui, daemon=True).start()

    def _attach_main_window_events(self, win: webview.Window, is_recreate: bool = False) -> None:
        win.events.closing += self._on_main_window_closing
        win.events.closed += self._on_main_window_closed
        win.events.minimized += self._on_main_window_minimized
        win.events.restored += self._on_main_window_restored
        win.events.maximized += self._on_main_window_restored
        if is_recreate:
            def _on_recreated_loaded() -> None:
                with self._window_lock:
                    self._recreating_main = False
                self._setup_main_window_visuals(win)
            win.events.loaded += _on_recreated_loaded

    def _recreate_main_window(self) -> bool:
        """若主窗口意外被系统销毁，安全重建主窗口且绝不重复创建窗口或重复启动后台监控。"""
        if self._quitting:
            return False
        with self._window_lock:
            if _is_window_alive(self.window, self.hwnd) or self._recreating_main:
                return False
            self._recreating_main = True
            self._allow_show = True
            self._main_maximized = False
            with self._reveal_lock:
                self._main_revealed = False
            self.window = None
            self.hwnd = 0

        try:
            log_x, log_y, log_w, log_h = self._compute_main_initial_logical_bounds()
            win = webview.create_window(
                title=WINDOW_TITLE,
                url=UI_MAIN_HTML.as_uri(),
                width=log_w,
                height=log_h,
                x=log_x,
                y=log_y,
                min_size=(580, 380),
                frameless=True,
                easy_drag=False,
                shadow=is_windows_11(),
                transparent=False,
                background_color=self._theme_bg_hex(),
                hidden=False,
                on_top=self.cfg.topmost,
                resizable=True,
                js_api=_JsApi(self, "main"),
            )
            with self._window_lock:
                self.window = win
            self._attach_main_window_events(win, is_recreate=True)
            return True
        except Exception:
            with self._window_lock:
                self._recreating_main = False
            return False

    def set_active_view(self, view: str = "main", section: str = "general") -> None:
        """同步记录单窗口当前处于主视图或设置视图。"""
        self._active_view = "settings" if str(view or "").strip().lower() == "settings" else "main"
        if section:
            self._active_settings_section = str(section).strip() or "general"

    def _sync_single_window_view_js(self, view: Optional[str], section: Optional[str], suppress_anim: bool = False) -> None:
        if not view or not _is_window_alive(self.window, self.hwnd):
            return
        sup = "true" if suppress_anim else "false"
        if view == "settings":
            sec_js = json.dumps(section or self._active_settings_section or "general", ensure_ascii=False)
            _safe_eval_js(self.window, f"window.enterSettingsView && enterSettingsView({sec_js}, {sup});")
        else:
            _safe_eval_js(self.window, f"window.exitSettingsView && exitSettingsView({sup});")

    def show_main_window(self, view: Optional[str] = "main", section: Optional[str] = None) -> None:
        """从系统托盘、悬浮窗双击或重复运行 EXE 唤出单一主窗口并切换至目标视图。"""
        if self._quitting or is_os_shutting_down():
            return
        self._cancel_background_memory_trim()
        self._hide_tray_hover_popup(instant=True)
        if view in ("main", "settings"):
            self.set_active_view(view, section or ("general" if view == "settings" else self._active_settings_section))

        # 静默开机自启期尚未初始化 WebView2：唤醒主线程按需创建并启动 WebView2（零额外遮挡壳）
        if self._deferred_ui_waiting and not self._webview_loop_started:
            self._first_open_request_perf = time.perf_counter()
            self._profiler.mark("main_window_open_requested")
            self._allow_show = True
            self._main_ui_request_event.set()
            return

        # WebView2 正在首次初始化中（尚未完成首帧显现）：绝不提前置位 _main_revealed 或阻塞调用 evaluate_js
        if self._webview_loop_started and not self._main_revealed and self.window is not None:
            self._allow_show = True
            if self.hwnd and is_own_process_window(self.hwnd):
                self._reveal_main_if_needed()
            return

        if not _is_window_alive(self.window, self.hwnd):
            self._recreate_main_window()
            return

        win = self.window
        hwnd = self._find_hwnd_for(win, WINDOW_TITLE)
        if hwnd:
            self.hwnd = hwnd

        user32 = ctypes.windll.user32
        was_visible = bool(self.hwnd and user32.IsWindowVisible(wintypes.HWND(self.hwnd)))
        was_minimized = bool(self.hwnd and user32.IsIconic(wintypes.HWND(self.hwnd)))

        self._allow_show = True
        with self._reveal_lock:
            self._main_revealed = True

        # 与首次冷启动显现完全收敛为同一套 _present_main_window 激活/聚焦/置前路径
        need_fade = (not was_visible) and self._effective_animations()
        self._present_main_window(
            view=view,
            section=section,
            push_state=True,
            sync_view=True,
            suppress_anim=(not was_visible),
            force_center=(not was_visible),
            fade_ms=(150 if need_fade else 0),
        )

    def open_settings_window(self, section: str = "general") -> None:
        """单窗口双视图架构：复用唯一主窗口并切入设置视图（绝不创建第二个 WebView2 窗口）。"""
        if self._quitting:
            return
        self.show_main_window(view="settings", section=section or "general")

    def close_settings_window(self) -> None:
        """从设置视图返回主视图（同一主窗口内平滑切换，不涉及第二窗口）。"""
        self.set_active_view("main", "general")
        self._sync_single_window_view_js("main", None, suppress_anim=False)

    def minimize_window(self, target: str = "main") -> None:
        del target
        win = self.window
        hwnd = self.hwnd
        if _is_window_alive(win, hwnd):
            self._reset_window_interaction_state(win, hiding=False)
            try:
                win.minimize()
                return
            except Exception:
                pass
        if is_own_process_window(hwnd):
            ctypes.windll.user32.ShowWindow(wintypes.HWND(hwnd), 6)

    def toggle_maximize(self, target: str = "main") -> None:
        del target
        hwnd = self.hwnd
        if not is_own_process_window(hwnd):
            return
        user32 = ctypes.windll.user32
        is_max = bool(user32.IsZoomed(wintypes.HWND(hwnd)))
        user32.ShowWindow(wintypes.HWND(hwnd), 9 if is_max else 3)  # SW_RESTORE / SW_MAXIMIZE
        _apply_window_chrome(hwnd, self._effective_theme() == "dark")
        self._main_maximized = not is_max
        self._push_state_to_ui()

    def close_main_window(self) -> None:
        """按「关闭窗口时最小化至托盘」设置决定隐藏到托盘还是完整退出程序。"""
        if self.cfg.close_to_tray:
            self._hide_main_window()
        else:
            threading.Thread(target=self.quit_app, daemon=True).start()

    def begin_drag(self, target: str, _sx: int, _sy: int) -> None:
        del target
        hwnd = self.hwnd
        if not hwnd:
            return
        if ctypes.windll.user32.IsZoomed(wintypes.HWND(hwnd)):
            return
        self._drag_state["main"] = (_get_cursor_pos(), _get_window_rect(hwnd)[:2], _get_window_rect(hwnd)[2:])

    def drag_move(self, target: str, _sx: int, _sy: int) -> None:
        del target
        hwnd = self.hwnd
        state = self._drag_state.get("main")
        if not hwnd or not state:
            return
        (cx0, cy0), (wx0, wy0), (ww, wh) = state
        cx, cy = _get_cursor_pos()
        _set_window_pos(hwnd, wx0 + (cx - cx0), wy0 + (cy - cy0), ww, wh)

    def end_drag(self, target: str) -> None:
        del target
        self._drag_state.pop("main", None)
        if self.hwnd:
            wx, wy, ww, wh = _get_window_rect(self.hwnd)
            left, top, right, bottom = _get_work_area_for_window(self.hwnd)
            nx = max(left - ww + 120, min(wx, right - 120))
            ny = max(top, min(wy, bottom - 60))
            _set_window_pos(self.hwnd, nx, ny, ww, wh)
            self.cfg.x = nx
            self.cfg.y = ny
            save_config(self.cfg)

    # ================= 设置更新接口（自动保存并即时生效） =================

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        """批量更新常规/提醒/外观/悬浮窗配置，立即保存并推送给所有窗口与悬浮窗。"""
        if not isinstance(patch, dict):
            return self._build_state_dict()

        prev_strip_enabled = bool(getattr(self.cfg, "taskbar_strip_enabled", False))

        if "autostart" in patch:
            if bool(patch["autostart"]) and "start_minimized_to_tray" not in patch:
                self.cfg.start_minimized_to_tray = True
            if not is_prerelease_version(APP_VERSION):
                set_autostart(bool(patch["autostart"]), self.cfg.start_minimized_to_tray)

        if "start_minimized_to_tray" in patch:
            self.cfg.start_minimized_to_tray = bool(patch["start_minimized_to_tray"])
            if not is_prerelease_version(APP_VERSION) and is_autostart_enabled():
                set_autostart(True, self.cfg.start_minimized_to_tray)

        simple_bools = (
            "close_to_tray",
            "auto_monitor",
            "auto_check_updates",
            "debug_logging",
            "alerts_master_enabled",
            "custom_alerts_enabled",
            "popup_alert_enabled",
            "windows_notify_enabled",
            "sound_enabled",
            "repeat_alert_enabled",
            "show_progress_bar",
            "show_device_icon",
            "animations_enabled",
            "tray_hover_popup_enabled",
            "taskbar_strip_enabled",
            "topmost",
        )
        for key in simple_bools:
            if key in patch:
                setattr(self.cfg, key, bool(patch[key]))

        if "poll_interval_sec" in patch:
            self.cfg.poll_interval_sec = max(10, min(300, int(patch["poll_interval_sec"])))
        if "repeat_interval_min" in patch:
            self.cfg.repeat_interval_min = max(1, min(120, int(patch["repeat_interval_min"])))
        if "ui_scale" in patch:
            self.cfg.ui_scale = max(85, min(135, int(patch["ui_scale"])))

        for key in ("theme", "color_scheme", "list_density"):
            if key in patch and isinstance(patch[key], str):
                setattr(self.cfg, key, patch[key])

        if "language" in patch and isinstance(patch["language"], str):
            self.cfg.language = normalize_language(patch["language"])

        if "device_sort_mode" in patch and isinstance(patch["device_sort_mode"], str):
            self.cfg.device_sort_mode = normalize_device_sort_mode(patch["device_sort_mode"])

        if "sound_name" in patch and isinstance(patch["sound_name"], str):
            self.cfg.sound_name = normalize_sound_name(patch["sound_name"])

        if "tray_icon_style" in patch and isinstance(patch["tray_icon_style"], str):
            self.cfg.tray_icon_style = normalize_tray_icon_style(patch["tray_icon_style"])

        if "update_source" in patch and isinstance(patch["update_source"], str):
            val = patch["update_source"].strip().lower()
            if val in ("auto", "cn", "github", "custom"):
                self.cfg.update_source = val
        if "update_custom_mirror" in patch and isinstance(patch["update_custom_mirror"], str):
            self.cfg.update_custom_mirror = patch["update_custom_mirror"].strip()[:240]

        if "tier_rules" in patch and isinstance(patch["tier_rules"], list):
            cleaned_rules = []
            for r in patch["tier_rules"][:3]:
                if isinstance(r, dict):
                    cleaned_rules.append(
                        {
                            "id": str(r.get("id", "tier")),
                            "label": str(r.get("label", "电量提醒")),
                            "threshold": max(1, min(95, int(r.get("threshold", 20)))),
                            "enabled": bool(r.get("enabled", True)),
                            "color": str(r.get("color", "yellow")),
                        }
                    )
            if len(cleaned_rules) == 3:
                self.cfg.tier_rules = cleaned_rules
                self._alerted_tiers.clear()

        if "custom_thresholds" in patch and isinstance(patch["custom_thresholds"], list):
            self.cfg.custom_thresholds = normalize_tiers(patch["custom_thresholds"])
            self._alerted_tiers.clear()

        if "floating" in patch and isinstance(patch["floating"], dict):
            with self._floating_save_lock:
                fcfg = get_floating_config(self.cfg)
                for fk, fv in patch["floating"].items():
                    if hasattr(fcfg, fk):
                        if fk == "opacity":
                            setattr(fcfg, fk, max(40, min(100, int(fv))))
                        elif fk in ("enabled", "topmost", "locked", "auto_hide_edge"):
                            setattr(fcfg, fk, bool(fv))
                        else:
                            setattr(fcfg, fk, fv)
                if not fcfg.auto_hide_edge:
                    fcfg.dock_edge = ""
                if "position_preset" in patch["floating"] and fcfg.position_preset != "custom":
                    fcfg.dock_edge = ""
                self.cfg.floating = asdict(fcfg)

        save_config(self.cfg)
        self.manager.set_debug_logging(self.cfg.debug_logging, DATA_DIR / "hid_diagnostics.log")

        # 应用窗口深浅色与置顶状态
        is_dark = self._effective_theme() == "dark"
        _sync_native_form_backcolor(self.window, is_dark)
        if self.hwnd:
            if "topmost" in patch:
                wx, wy, ww, wh = _get_window_rect(self.hwnd)
                _set_window_pos(self.hwnd, wx, wy, ww, wh, topmost=self.cfg.topmost)
            _apply_window_chrome(self.hwnd, is_dark)

        if not self.cfg.tray_hover_popup_enabled:
            self._hide_tray_hover_popup(instant=True)
        self._push_state_to_ui()

        next_strip_enabled = bool(getattr(self.cfg, "taskbar_strip_enabled", False))
        if prev_strip_enabled and not next_strip_enabled:
            # 关闭任务栏常显电量条：先同步恢复系统托盘图标并刷新画面，再隐藏电量条，实现零空档秒回填
            self._on_taskbar_strip_visibility_changed(False)
            self._update_tray_visual()
            self._refresh_tray_menu()
            self._sync_floating_widget()
            self._sync_taskbar_strip()
        elif not prev_strip_enabled and next_strip_enabled:
            # 开启任务栏常显电量条：先更新菜单与悬浮窗，再走快速无缝交接流程（同步隐藏托盘并短脉冲贴齐通知区）
            self._refresh_tray_menu()
            self._sync_floating_widget()
            self._sync_taskbar_strip(force_reanchor=True, fast_snap=True)
            self._update_tray_visual()
        else:
            self._update_tray_visual()
            self._refresh_tray_menu()
            self._sync_floating_widget()
            self._sync_taskbar_strip()
        return self._build_state_dict()

    def _is_floating_enabled(self) -> bool:
        return bool(get_floating_config(self.cfg).enabled)

    def _is_taskbar_strip_enabled(self) -> bool:
        return bool(getattr(self.cfg, "taskbar_strip_enabled", False))

    def _refresh_tray_menu(self) -> None:
        """刷新系统托盘原生菜单勾选状态（使设置页与托盘右键菜单保持双向同步）。"""
        tray = self._tray
        if tray is not None:
            try:
                tray.update_menu()
            except Exception:
                pass

    def toggle_floating_widget(self) -> bool:
        """切换桌面悬浮窗显隐，持久化配置并双向同步设置页与托盘勾选状态。"""
        next_enabled = not self._is_floating_enabled()
        self.update_settings({"floating": {"enabled": next_enabled}})
        return next_enabled

    def toggle_taskbar_strip(self) -> bool:
        """切换任务栏常显电量条开关，持久化配置并双向同步设置页与托盘/任务栏右键菜单勾选状态。"""
        next_enabled = not self._is_taskbar_strip_enabled()
        self.update_settings({"taskbar_strip_enabled": next_enabled})
        return next_enabled

    def _cleanup_unused_custom_icons(self) -> None:
        prefs = self.cfg.device_prefs if isinstance(self.cfg.device_prefs, dict) else {}
        refs = [str(p.get("custom_icon") or "") for p in prefs.values() if isinstance(p, dict)]
        cleanup_unused_custom_icons(refs)

    def _apply_pref_updates_with_peers(self, device_id: str, clean_updates: dict[str, Any]) -> None:
        """写入设备独立偏好并同步至双模合卡的配对通道，避免拔插 USB 线后配置漂移。"""
        did = str(device_id)
        alt_ids = self._alt_ids_for(did)
        if did not in self.cfg.device_prefs and alt_ids:
            inherited = get_device_pref(self.cfg, did, alt_ids=alt_ids)
            self.cfg.device_prefs[did] = asdict(inherited)
        set_device_pref(self.cfg, did, clean_updates)
        for aid in alt_ids:
            if aid in self.cfg.device_prefs:
                set_device_pref(self.cfg, aid, clean_updates)

    def update_device_pref(self, device_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        """更新单台设备独立配置（重命名、隐藏、暂停监控、排序、独立阈值、自定义图标）。"""
        if device_id and isinstance(updates, dict):
            clean_updates = dict(updates)
            if "custom_tiers" in clean_updates and isinstance(clean_updates["custom_tiers"], list):
                raw_t = [max(1, min(95, int(v))) for v in clean_updates["custom_tiers"] if isinstance(v, (int, float))]
                # 保证严格递减顺序（t1 > t2 > t3），避免无效重复档位
                clean_updates["custom_tiers"] = sorted(set(raw_t), reverse=True)
            if "custom_tiers_states" in clean_updates and isinstance(clean_updates["custom_tiers_states"], list):
                raw_s = [bool(x) for x in clean_updates["custom_tiers_states"][:3]]
                while len(raw_s) < 3:
                    raw_s.append(True)
                clean_updates["custom_tiers_states"] = raw_s
            self._apply_pref_updates_with_peers(str(device_id), clean_updates)
            if "custom_icon" in clean_updates:
                self._cleanup_unused_custom_icons()
            self._alerted_tiers.pop(str(device_id), None)
            save_config(self.cfg)
            self._push_state_to_ui()
            self._update_tray_visual()
            self._sync_floating_widget()
            self._sync_taskbar_strip()
        return self._build_state_dict()

    def set_device_custom_icon_from_path(self, device_id: str, file_path: str) -> dict[str, Any]:
        """校验本地图片并裁切缩放为 128x128 透明 PNG 缓存，随后同步更新四端显示。"""
        did = str(device_id or "").strip()
        if not did:
            return {"ok": False, "error": tr("dev.err_no_device", self._effective_language())}
        try:
            custom_val = save_custom_icon_image(file_path)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        self._apply_pref_updates_with_peers(did, {"custom_icon": custom_val})
        self._cleanup_unused_custom_icons()
        save_config(self.cfg)
        self._push_state_to_ui()
        self._update_tray_visual()
        self._sync_floating_widget()
        self._sync_taskbar_strip()
        return {"ok": True, "custom_icon": custom_val, "state": self._build_state_dict()}

    def get_supported_devices_catalog(self) -> list[dict[str, Any]]:
        """按需读取支持设备清单 JSON（前端点击「查看清单」时才拉取，不常驻主进程/前端内存）。"""
        try:
            if UI_SUPPORTED_DEVICES_JSON.is_file():
                data = json.loads(UI_SUPPORTED_DEVICES_JSON.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
        except Exception as exc:
            logging.getLogger(__name__).warning("读取 supported_devices.json 失败，回退动态构建: %s", exc)
        try:
            from .providers.supported_devices import build_ui_catalog

            return build_ui_catalog()
        except Exception as exc:
            logging.getLogger(__name__).warning("动态构建支持设备清单失败: %s", exc)
            return []

    def choose_device_icon_file(self, device_id: str) -> dict[str, Any]:
        """拉起短命隔离子进程弹出原生文件选择框（不污染主进程内存），选定后即时更新并推送状态。"""
        lang = self._effective_language()
        did = str(device_id or "").strip()
        if not did:
            return {"ok": False, "error": tr("dev.err_no_device", lang)}
        with self._icon_picker_lock:
            if self._icon_picker_busy:
                return {"ok": False, "busy": True, "error": tr("dev.toast_picker_busy", lang)}
            self._icon_picker_busy = True

        def _worker() -> None:
            try:
                selected = _run_pick_icon_dialog_subprocess()
                if not selected:
                    return
                res = self.set_device_custom_icon_from_path(did, selected)
                msg = (
                    tr("dev.toast_icon_updated", lang)
                    if res.get("ok")
                    else str(res.get("error") or tr("dev.err_icon_process", lang))
                )
                if _is_window_alive(self.window, self.hwnd):
                    payload = json.dumps({"ok": bool(res.get("ok")), "error": res.get("error", "")}, ensure_ascii=False)
                    _safe_eval_js(
                        self.window,
                        f"window.onCustomIconPickDone && onCustomIconPickDone({payload}, {json.dumps(msg, ensure_ascii=False)});",
                    )
            except Exception as exc:
                if _is_window_alive(self.window, self.hwnd):
                    _safe_eval_js(
                        self.window,
                        f"window.onCustomIconPickDone && onCustomIconPickDone({{\"ok\": false}}, {json.dumps(str(exc), ensure_ascii=False)});",
                    )
            finally:
                with self._icon_picker_lock:
                    self._icon_picker_busy = False

        threading.Thread(target=_worker, daemon=True, name="BattDock-IconPicker").start()
        return {"ok": True, "pending": True}

    def reorder_devices(self, device_ids: list[str]) -> dict[str, Any]:
        """按指定的 device_id 顺序保存自定义显示顺序，并立即同步主窗口、悬浮窗与任务栏。"""
        if not isinstance(device_ids, list) or not device_ids:
            return self._build_state_dict()
        ordered_now = [d.device_id for d in self._sort_device_objects(self.devices, force_custom=True)]
        seen: set[str] = set()
        merged: list[str] = []
        for did in device_ids:
            s = str(did)
            if s in ordered_now and s not in seen:
                seen.add(s)
                merged.append(s)
        for did in ordered_now:
            if did not in seen:
                seen.add(did)
                merged.append(did)
        for pos, did in enumerate(merged):
            set_device_pref(self.cfg, did, {"order": pos * 10})
        save_config(self.cfg)
        self._push_state_to_ui()
        self._update_tray_visual()
        self._sync_floating_widget()
        self._sync_taskbar_strip()
        return self._build_state_dict()

    def move_device_order(self, device_id: str, direction: int) -> dict[str, Any]:
        """上下调整设备在自定义排序中的显示顺序。"""
        ids = [d.device_id for d in self._sort_device_objects(self.devices, force_custom=True)]
        if device_id not in ids:
            return self._build_state_dict()
        idx = ids.index(device_id)
        target_idx = idx + (-1 if direction < 0 else 1)
        if 0 <= target_idx < len(ids):
            ids[idx], ids[target_idx] = ids[target_idx], ids[idx]
            return self.reorder_devices(ids)
        return self._build_state_dict()

    def pin_device_to_top(self, device_id: str) -> dict[str, Any]:
        """将指定设备置顶至自定义排序第一位，并立即同步四端显示。"""
        ids = [d.device_id for d in self._sort_device_objects(self.devices, force_custom=True)]
        did = str(device_id or "").strip()
        if did not in ids:
            return self._build_state_dict()
        new_ids = [did] + [x for x in ids if x != did]
        return self.reorder_devices(new_ids)

    def get_device_battery_history(self, device_id: str, range_hours: int = 24) -> dict[str, Any]:
        """返回指定设备在 24 小时 / 7 天窗口内的轻量级电量折线点位与最近充电完成时间。"""
        did = str(device_id or "").strip()
        alt_ids = self._alt_ids_for(did)
        data = self.history_store.get_history_series(
            did,
            alt_ids=alt_ids,
            range_hours=24 if int(range_hours or 24) <= 24 else 168,
        )
        lang = self._effective_language()
        at = data.get("last_charged_at")
        data["last_charged_time_text"] = format_relative_charge_time(at, lang) if at else ""
        return data

    def get_devices_battery_history_batch(self, device_ids: list[str]) -> dict[str, dict[str, dict[str, Any]]]:
        """单次批量返回多台设备的 24h / 7d 内存级曲线缓存，供主窗口就绪后异步预取零等待展开。"""
        specs = []
        seen: set[str] = set()
        for raw_id in (device_ids or ()):
            did = str(raw_id or "").strip()
            if not did or did in seen:
                continue
            seen.add(did)
            specs.append((did, self._alt_ids_for(did)))
        batch = self.history_store.get_history_series_batch(specs, ranges=(24, 168))
        lang = self._effective_language()
        for per_dev in batch.values():
            for series in per_dev.values():
                at = series.get("last_charged_at")
                series["last_charged_time_text"] = format_relative_charge_time(at, lang) if at else ""
        return batch

    def scan_manual_candidates(self) -> dict[str, Any]:
        """在后台线程执行绕过缓存的深度只读枚举，返回未入主列表的真实物理外设候选，不阻塞 UI。"""
        with self._manual_scan_lock:
            if self._manual_scan_state["scanning"]:
                return dict(self._manual_scan_state)
            self._manual_scan_state = {
                "scanning": True,
                "probing": False,
                "candidates": [],
                "probe_result": None,
                "error": "",
            }
        self._push_state_to_ui()

        def _worker() -> None:
            try:
                cands = self.manager.scan_manual_candidates()
                with self._manual_scan_lock:
                    self._manual_scan_state = {
                        "scanning": False,
                        "probing": False,
                        "candidates": cands,
                        "probe_result": None,
                        "error": "",
                    }
            except Exception as exc:
                logging.getLogger(__name__).warning("后台手动识别深度枚举失败: %s", exc)
                with self._manual_scan_lock:
                    self._manual_scan_state = {
                        "scanning": False,
                        "probing": False,
                        "candidates": [],
                        "probe_result": None,
                        "error": tr("manual.err_enum", self._effective_language(), err=exc),
                    }
            finally:
                if not self._quitting:
                    self._push_state_to_ui()

        threading.Thread(target=_worker, daemon=True, name="BattDock-ManualScan").start()
        with self._manual_scan_lock:
            return dict(self._manual_scan_state)

    def clear_manual_probe_result(self) -> dict[str, Any]:
        """清空手动识别面板最近一次探测结果与错误提示，避免切选或收起后残留。"""
        with self._manual_scan_lock:
            self._manual_scan_state["probe_result"] = None
            self._manual_scan_state["error"] = ""
            return dict(self._manual_scan_state)

    def probe_manual_device(
        self,
        candidate: dict[str, Any],
        kind: str = "other",
        custom_name: str = "",
        commit_if_no_battery: bool = False,
    ) -> dict[str, Any]:
        """在后台线程对选中外设执行只读探测；探测到电量或用户明确确认时持久化规则并立即刷新。"""
        if not isinstance(candidate, dict):
            return {"ok": False, "message": tr("manual.err_invalid_candidate", self._effective_language())}
        with self._manual_scan_lock:
            if self._manual_scan_state["probing"]:
                return dict(self._manual_scan_state)
            self._manual_scan_state["probing"] = True
            self._manual_scan_state["probe_result"] = None
            self._manual_scan_state["error"] = ""
        self._push_state_to_ui()

        def _worker() -> None:
            committed = False
            try:
                res = self.manager.probe_manual_candidate(
                    candidate,
                    kind=str(kind or "other"),
                    custom_name=str(custom_name or ""),
                )
                if res.get("ok") and (res.get("battery_found") or commit_if_no_battery):
                    rule = res["rule"]
                    upsert_manual_device_rule(self.cfg, rule)
                    save_config(self.cfg)
                    self.manager.set_manual_rules(self.cfg.manual_devices)
                    committed = True
                    res["committed"] = True
                else:
                    res["committed"] = False
                with self._manual_scan_lock:
                    self._manual_scan_state["probing"] = False
                    if committed:
                        # 成功添加后立即清空探测结果，绝不残留旧提示框
                        self._manual_scan_state["probe_result"] = None
                        cid = str(candidate.get("candidate_id") or "")
                        self._manual_scan_state["candidates"] = [
                            c for c in self._manual_scan_state.get("candidates", [])
                            if str(c.get("candidate_id") or "") != cid
                        ]
                    else:
                        self._manual_scan_state["probe_result"] = res
            except Exception as exc:
                logging.getLogger(__name__).warning("手动只读探测外设失败: %s", exc)
                with self._manual_scan_lock:
                    self._manual_scan_state["probing"] = False
                    self._manual_scan_state["probe_result"] = None
                    self._manual_scan_state["error"] = tr("manual.err_probe", self._effective_language(), err=exc)
            finally:
                if not self._quitting:
                    if committed:
                        self._poll_once(reason="manual_refresh", force_rescan=True, force_query=True)
                    self._push_state_to_ui()
                    if committed and _is_window_alive(self.window, self.hwnd):
                        _safe_eval_js(self.window, "window.onManualDeviceAdded && onManualDeviceAdded();")

        threading.Thread(target=_worker, daemon=True, name="BattDock-ManualProbe").start()
        with self._manual_scan_lock:
            return dict(self._manual_scan_state)

    def remove_manual_device(self, rule_id: str) -> dict[str, Any]:
        """移除已绑定的手动识别外设规则，同步持久化并刷新全部界面。"""
        remove_manual_device_rule(self.cfg, str(rule_id or ""))
        save_config(self.cfg)
        self.manager.set_manual_rules(self.cfg.manual_devices)
        self.devices = [d for d in self.devices if d.device_id != str(rule_id or "")]
        self._update_tray_visual()
        self._sync_floating_widget()
        self._sync_taskbar_strip()
        self._push_state_to_ui()
        threading.Thread(
            target=self._poll_once,
            kwargs={"reason": "manual_refresh", "force_rescan": True, "force_query": False},
            daemon=True,
        ).start()
        return self._build_state_dict()

    def copy_device_fingerprint(self, fingerprint_text: str) -> dict[str, Any]:
        """一键复制脱敏设备指纹 JSON 到系统剪贴板。"""
        text = str(fingerprint_text or "").strip()
        if not text:
            return {"ok": False, "text": ""}
        copied = self._copy_text_to_clipboard(text)
        return {"ok": copied, "text": text}

    def preview_sound(self, sound_name: str = "asterisk") -> None:
        threading.Thread(target=play_alert_sound, args=(normalize_sound_name(sound_name),), daemon=True).start()

    def _copy_text_to_clipboard(self, text: str) -> bool:
        """使用 Windows 原生剪贴板 API 写入 UTF-16 文本（无需焦点或外部依赖，64 位句柄安全）。"""
        if sys.platform != "win32":
            return False
        try:
            user32 = ctypes.windll.user32
            k32 = ctypes.windll.kernel32
            user32.OpenClipboard.argtypes = [wintypes.HWND]
            user32.OpenClipboard.restype = wintypes.BOOL
            user32.EmptyClipboard.argtypes = []
            user32.EmptyClipboard.restype = wintypes.BOOL
            user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
            user32.SetClipboardData.restype = ctypes.c_void_p
            user32.CloseClipboard.argtypes = []
            user32.CloseClipboard.restype = wintypes.BOOL
            k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
            k32.GlobalAlloc.restype = ctypes.c_void_p
            k32.GlobalLock.argtypes = [ctypes.c_void_p]
            k32.GlobalLock.restype = ctypes.c_void_p
            k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
            k32.GlobalUnlock.restype = wintypes.BOOL
            k32.GlobalFree.argtypes = [ctypes.c_void_p]
            k32.GlobalFree.restype = ctypes.c_void_p

            raw = (text + "\x00").encode("utf-16-le")
            GMEM_MOVEABLE = 0x0002
            CF_UNICODETEXT = 13
            if not user32.OpenClipboard(None):
                return False
            hmem = None
            try:
                user32.EmptyClipboard()
                hmem = k32.GlobalAlloc(GMEM_MOVEABLE, len(raw))
                if not hmem:
                    return False
                ptr = k32.GlobalLock(hmem)
                if not ptr:
                    k32.GlobalFree(hmem)
                    hmem = None
                    return False
                try:
                    ctypes.memmove(ptr, raw, len(raw))
                finally:
                    k32.GlobalUnlock(hmem)
                if not user32.SetClipboardData(CF_UNICODETEXT, hmem):
                    k32.GlobalFree(hmem)
                    hmem = None
                    return False
                # SetClipboardData 成功后系统接管内存所有权，绝不可再 GlobalFree
                hmem = None
                return True
            finally:
                user32.CloseClipboard()
        except Exception:
            return False

    def copy_diagnostics(self) -> dict[str, Any]:
        """生成轻量脱敏 JSON 诊断信息并直接复制到剪贴板（不产生磁盘文件）。"""
        with self._poll_lock:
            report = self.manager.export_diagnostics(
                active_monitor_tasks=len(self._active_bg_threads),
            )
        if self._tray is not None:
            report["tray"] = self._tray.get_health_snapshot()
        payload = json.dumps(report, ensure_ascii=False, indent=2)
        copied = self._copy_text_to_clipboard(payload)
        return {"ok": copied, "length": len(payload), "text": payload}

    def export_diagnostics(self) -> dict[str, Any]:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"diagnostics_{ts}.json"
        with self._poll_lock:
            report = self.manager.export_diagnostics(
                active_monitor_tasks=len(self._active_bg_threads),
            )
        if self._tray is not None:
            report["tray"] = self._tray.get_health_snapshot()
        payload = json.dumps(report, ensure_ascii=False, indent=2)
        target = APP_DIR / filename
        try:
            target.write_text(payload, encoding="utf-8")
        except OSError:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            target = DATA_DIR / filename
            target.write_text(payload, encoding="utf-8")
        return {"ok": True, "path": str(target), "filename": target.name}

    def read_doc_file(self, doc_name: str) -> dict[str, Any]:
        """读取项目内只读说明文档（仅限白名单 Markdown，防止路径遍历）。"""
        allowed = {
            "SUPPORTED_DEVICES.md": "支持设备清单",
            "THIRD_PARTY_LICENSES.md": "第三方许可说明",
            "CHANGELOG.md": "更新日志",
        }
        if doc_name not in allowed:
            return {"ok": False, "title": "未知文档", "content": "不支持读取该文件。"}
        bases = [APP_DIR, RESOURCE_DIR]
        if not IS_FROZEN:
            # 源码模式下说明文档仍位于仓库根目录，与打包版 RESOURCE_DIR 布局不同。
            bases.append(Path(__file__).resolve().parents[2])
        for base in dict.fromkeys(bases):
            p = base / doc_name
            if p.exists():
                try:
                    return {"ok": True, "title": allowed[doc_name], "content": p.read_text(encoding="utf-8")}
                except Exception:
                    pass
        return {"ok": False, "title": allowed[doc_name], "content": f"未找到 {doc_name} 文件。"}

    def open_project_folder(self) -> None:
        try:
            os.startfile(str(APP_DIR))
        except Exception:
            pass

    def open_external_url(self, url: str) -> bool:
        """安全打开白名单内的 GitHub 项目与 Release 页面。"""
        target = (url or "").strip()
        if not target.startswith(GITHUB_REPO_URL):
            target = RELEASES_PAGE_URL
        try:
            return bool(webbrowser.open(target))
        except Exception:
            return False

    def _set_update_state(self, *, skip_if_installing: bool = False, **kwargs: Any) -> dict[str, Any]:
        with self._update_lock:
            if skip_if_installing and self._update_state["status"] in UPDATE_INSTALL_STATUSES:
                return dict(self._update_state)
            self._update_state.update(kwargs)
            snap = dict(self._update_state)
        self._push_state_to_ui()
        return snap

    def check_updates(self, silent: bool = False) -> dict[str, Any]:
        """后台异步检查 GitHub Releases 最新稳定版本（含轻量防高频请求冷却）。"""
        now_mono = time.monotonic()
        with self._update_lock:
            if self._update_state["status"] in ("checking", *UPDATE_INSTALL_STATUSES):
                return dict(self._update_state)
            if not silent and self._last_update_check_mono > 0 and (now_mono - self._last_update_check_mono) < 4.0 and self._update_state["status"] in ("up_to_date", "available"):
                self._update_state["dismissed"] = False
                snap = dict(self._update_state)
                self._push_state_to_ui()
                return snap
            self._last_update_check_mono = now_mono
            if not silent:
                self._update_state["status"] = "checking"
                self._update_state["dismissed"] = False
                self._update_state["message"] = tr("upd.checking_msg", self._effective_language())
                self._update_state["progress"] = 0
        if not silent:
            self._push_state_to_ui()

        def _worker() -> None:
            # 统一默认国内高速通道优先并静默兜底 GitHub 官方接口
            res = check_for_update(
                APP_VERSION,
                update_source="auto",
                custom_mirror="",
            )
            now_str = ""
            lang = self._effective_language()
            if not res.ok:
                if silent:
                    with self._update_lock:
                        if self._update_state["status"] == "checking":
                            self._update_state["status"] = "idle"
                    return
                self._set_update_state(
                    skip_if_installing=True,
                    status="error",
                    message=res.error or tr("upd.check_failed", lang, err=""),
                    checked_at=now_str,
                )
                return

            if res.has_update:
                found_msg = tr("upd.found_ver", lang, ver=res.latest_version)
                self._set_update_state(
                    skip_if_installing=True,
                    status="available",
                    latest_version=res.latest_version,
                    has_update=True,
                    dismissed=False,
                    release_url=res.release_url,
                    release_notes=res.release_notes,
                    summary_items=res.summary_items,
                    important_notice=res.important_notice,
                    asset_name=res.asset_name,
                    asset_url=res.asset_url,
                    asset_size=res.asset_size,
                    sha256_url=res.sha256_url,
                    progress=0,
                    message=found_msg,
                    checked_at=now_str,
                )
            else:
                self._set_update_state(
                    skip_if_installing=True,
                    status="up_to_date",
                    latest_version=res.latest_version or APP_VERSION,
                    has_update=False,
                    dismissed=False,
                    release_url=res.release_url,
                    release_notes=res.release_notes,
                    summary_items=res.summary_items,
                    important_notice=res.important_notice,
                    asset_name=res.asset_name,
                    asset_url=res.asset_url,
                    asset_size=res.asset_size,
                    sha256_url=res.sha256_url,
                    progress=0,
                    message=tr("upd.already_latest", lang),
                    checked_at=now_str,
                )

        threading.Thread(target=_worker, daemon=True).start()
        with self._update_lock:
            return dict(self._update_state)

    def dismiss_update_notice(self) -> dict[str, Any]:
        """用户点击「稍后更新」后收起更新卡片与底栏提醒胶囊（可随时再次点击检查更新）。"""
        return self._set_update_state(dismissed=True)

    def download_and_install_update(self) -> dict[str, Any]:
        """完整在线更新链路：下载 -> 校验 SHA-256 与 ZIP -> 准备安装 -> 安全退出并自动覆盖重启新版。"""
        with self._update_lock:
            st = dict(self._update_state)
            if st["status"] in UPDATE_INSTALL_STATUSES:
                return st
            asset_url = str(st.get("asset_url") or "")
            asset_name = str(st.get("asset_name") or "BattDock-update.zip")
            asset_size = int(st.get("asset_size") or 0)
            sha256_url = str(st.get("sha256_url") or "")
            release_url = str(st.get("release_url") or RELEASES_PAGE_URL)
            if asset_url and IS_FROZEN:
                # 检查状态和占用更新入口必须在同一把锁内完成。
                self._update_cancel.clear()
                self._update_abort_cb = None
                self._update_state.update(
                    status="downloading",
                    dismissed=False,
                    cancelling=False,
                    progress=0,
                    downloaded_mb=0.0,
                    total_mb=round(asset_size / (1024 * 1024), 2) if asset_size else 0.0,
                    message=tr("upd.connecting_msg", self._effective_language()),
                )

        if not asset_url:
            return self._set_update_state(
                skip_if_installing=True,
                status="error",
                cancelling=False,
                progress=0,
                message=tr("upd.no_asset", self._effective_language()),
            )

        if not IS_FROZEN:
            self.open_external_url(release_url)
            return self._set_update_state(
                status="available",
                cancelling=False,
                message=tr("upd.dev_mode_opened", self._effective_language()),
            )

        self._push_state_to_ui()

        def _worker() -> None:
            work_root = Path(tempfile.gettempdir()) / f"BattDockUpdate_{os.getpid()}"
            zip_path = work_root / asset_name
            extract_dir = work_root / "extracted"
            last_push = [0.0, -1, 0]  # [ts, pct, done_bytes]
            speed_state = [time.monotonic(), 0]  # [ts, bytes]

            def _register_abort(cb: Optional[Callable[[], None]]) -> None:
                with self._update_lock:
                    self._update_abort_cb = cb
                if cb is not None and self._update_cancel.is_set():
                    try:
                        cb()
                    except Exception:
                        pass

            def _on_source(_label: str) -> None:
                # 跨节点断点续传切源时严禁归零 progress，仅重置当前速率采样基线
                speed_state[0] = time.monotonic()
                speed_state[1] = last_push[2]

            def _on_prog(done: int, total: int) -> None:
                if self._update_cancel.is_set():
                    return
                now = time.monotonic()
                pct = int(min(99, round(done * 100 / total))) if total > 0 else 0
                dt = now - speed_state[0]
                if (now - last_push[0] >= 0.25 and (done != last_push[2] or pct != last_push[1])) or pct >= 99:
                    delta_b = max(0, done - speed_state[1])
                    speed_bps = delta_b / max(dt, 0.05) if dt > 0.05 else 0.0
                    speed_state[0] = now
                    speed_state[1] = done
                    last_push[0] = now
                    last_push[1] = pct
                    last_push[2] = done
                    done_mb = round(done / (1024 * 1024), 1)
                    tot_mb = round(total / (1024 * 1024), 1) if total > 0 else 0.0
                    if speed_bps >= 1024 * 1024:
                        spd = f" · {speed_bps / (1024 * 1024):.1f} MB/s"
                    elif speed_bps >= 1024:
                        spd = f" · {speed_bps / 1024:.0f} KB/s"
                    else:
                        spd = ""
                    msg = f"{pct}%{spd}（{done_mb:.1f} / {tot_mb:.1f} MB）" if tot_mb > 0 else f"{done_mb:.1f} MB{spd}"
                    self._set_update_state(
                        status="downloading",
                        cancelling=False,
                        progress=pct,
                        downloaded_mb=done_mb,
                        total_mb=tot_mb,
                        message=msg,
                    )

            try:
                cleanup_update_work_dir(work_root)
                # 后台默认国内高速节点与 GitHub 官方平等竞速，支持跨节点单流断点续传
                upd_src = "auto"
                upd_mirror = ""
                download_update_asset(
                    asset_url=asset_url,
                    dest_zip=zip_path,
                    expected_size=asset_size,
                    on_progress=_on_prog,
                    cancel_event=self._update_cancel,
                    update_source=upd_src,
                    custom_mirror=upd_mirror,
                    on_source_change=_on_source,
                    on_register_abort=_register_abort,
                )
                self._set_update_state(status="verifying", cancelling=False, progress=100, message=tr("upd.verifying_msg", self._effective_language()))
                if sha256_url:
                    sha_ok = verify_downloaded_sha256(
                        zip_path,
                        asset_name,
                        sha256_url,
                        update_source=upd_src,
                        custom_mirror=upd_mirror,
                    )
                    if sha_ok is False:
                        raise ValueError(tr("upd.sha256_failed", self._effective_language()))
                self._set_update_state(status="preparing", cancelling=False, progress=100, message=tr("upd.preparing_msg", self._effective_language()))
                staged_dir = extract_and_verify_update(zip_path, extract_dir)
                self._set_update_state(status="restarting", cancelling=False, progress=100, message=tr("upd.restarting_msg", self._effective_language()))
                launch_windows_updater(
                    staged_dir=staged_dir,
                    target_dir=APP_DIR,
                    pid=os.getpid(),
                    work_root=work_root,
                )
                time.sleep(0.35)
                self.quit_app()
                # 确保 WebView2 / CLR 子线程立即释放全部 DLL 文件锁，让更新脚本顺利覆盖并重启新版
                os._exit(0)
            except Exception as e:
                cleanup_update_work_dir(work_root)
                cancelled = self._update_cancel.is_set()
                lang = self._effective_language()
                self._set_update_state(
                    status="available" if cancelled else "error",
                    cancelling=False,
                    progress=0,
                    message=tr("upd.cancelled_msg", lang) if cancelled else tr("upd.failed_msg", lang, err=e),
                )
            finally:
                with self._update_lock:
                    self._update_abort_cb = None

        threading.Thread(target=_worker, daemon=True).start()
        with self._update_lock:
            return dict(self._update_state)

    def cancel_update_download(self) -> dict[str, Any]:
        """立即置位取消并强关所有活动中的 HTTP response / socket，确保 1 秒内瞬时中止下载。"""
        self._update_cancel.set()
        with self._update_lock:
            abort_cb = self._update_abort_cb
            if self._update_state.get("status") == "downloading":
                self._update_state["cancelling"] = True
                self._update_state["message"] = tr("upd.cancelling_msg", self._effective_language())
            st = dict(self._update_state)
        if abort_cb is not None:
            try:
                abort_cb()
            except Exception:
                pass
        self._push_state_to_ui()
        return st

    def refresh_now(self) -> None:
        """手动刷新电量：防连点防并发重复请求，并与自动轮询串行执行。"""
        now = time.monotonic()
        if self._poll_running.is_set() or (now - self._last_manual_refresh_mono) < 1.0:
            return
        self._last_manual_refresh_mono = now
        threading.Thread(
            target=self._poll_once,
            kwargs={"reason": "manual_refresh", "force_rescan": True, "force_query": True},
            daemon=True,
        ).start()

    # ================= 原生 WinForms 极速最高置顶低电量迷你弹窗 & 系统通知 =================

    def _close_alert_window(self, instant: bool = False) -> None:
        with self._alert_lock:
            if self._alert_timer is not None:
                self._alert_timer.cancel()
                self._alert_timer = None
            alert_form = self._alert_window
            self._alert_window = None
        if is_os_shutting_down():
            return
        if alert_form is not None:
            fade_ms = 0 if (instant or not self._effective_animations()) else 140
            try:
                from System import Action

                def _dispose_now():
                    try:
                        _cancel_form_animation(alert_form)
                        if not alert_form.IsDisposed:
                            try:
                                h_d = int(alert_form.Handle.ToInt64())
                                if h_d:
                                    # 显式解除独立置顶并隐藏，绝不遗留无效置顶层级
                                    set_window_topmost_noactivate(h_d, False, show=False)
                                    ctypes.windll.user32.ShowWindow(wintypes.HWND(h_d), 0)
                            except Exception:
                                pass
                            alert_form.Close()
                            alert_form.Dispose()
                    except Exception:
                        pass

                def _do_close():
                    try:
                        if alert_form.IsDisposed:
                            return
                        cur_alpha = float(getattr(alert_form, "_battdock_alpha", 1.0))
                        hwnd_a = int(alert_form.Handle.ToInt64())
                        if fade_ms > 0 and hwnd_a and ctypes.windll.user32.IsWindowVisible(wintypes.HWND(hwnd_a)) and cur_alpha > 0.05:
                            _animate_layered_form_transition(
                                alert_form,
                                hwnd_a,
                                cur_alpha,
                                0.0,
                                fade_ms,
                                on_complete=_dispose_now,
                            )
                        else:
                            _dispose_now()
                    except Exception:
                        _dispose_now()

                if getattr(alert_form, "InvokeRequired", False):
                    alert_form.BeginInvoke(Action(_do_close))
                else:
                    _do_close()
            except Exception:
                pass

    @staticmethod
    def _compute_mini_alert_layout(
        line1_px: int,
        line2_px: int,
        work_area: tuple[int, int, int, int],
        scale: float,
    ) -> dict[str, int]:
        """计算极简低电量弹窗布局：高 54px、宽 190~260px 紧贴文本且右侧严格留 16px。"""
        sc = max(1.0, float(scale or 1.0))
        left, top, right, bottom = work_area
        margin = int(round(EDGE_MARGIN * sc))
        work_w = max(190, right - left - margin * 2)

        ah = int(round(54 * sc))
        stripe_left = int(round(7 * sc))
        stripe_w = max(3, int(round(3 * sc)))
        stripe_v_pad = int(round(10 * sc))
        stripe_h = max(10, ah - stripe_v_pad * 2)

        gap_stripe = int(round(9 * sc))
        icon_px = int(round(22 * sc))
        gap_icon = int(round(9 * sc))
        pad_right = int(round(16 * sc))

        icon_x = stripe_left + stripe_w + gap_stripe
        icon_y = (ah - icon_px) // 2
        text_x = icon_x + icon_px + gap_icon

        min_aw = int(round(190 * sc))
        max_aw = min(int(round(260 * sc)), work_w)
        if max_aw < min_aw:
            min_aw = max_aw

        text_content_w = max(int(line1_px), int(line2_px))
        aw = max(min_aw, min(max_aw, text_x + text_content_w + pad_right))
        text_w = max(40, aw - text_x - pad_right)

        ax = max(left + margin, right - aw - margin)
        ay = max(top + margin, bottom - ah - margin)
        return {
            "ax": ax,
            "ay": ay,
            "aw": aw,
            "ah": ah,
            "stripe_left": stripe_left,
            "stripe_w": stripe_w,
            "stripe_top": stripe_v_pad,
            "stripe_h": stripe_h,
            "icon_x": icon_x,
            "icon_y": icon_y,
            "icon_px": icon_px,
            "text_x": text_x,
            "text_w": text_w,
            "pad_right": pad_right,
        }

    def _show_mini_alert(
        self,
        device_label: str,
        percent: int,
        kind: str = KIND_MOUSE,
        is_test: bool = False,
        device_id: Optional[str] = None,
        full_device_name: str = "",
    ) -> None:
        """原生 WinForms 极简低电量提示卡（无按钮点击即关、8px 微圆角、左侧胶囊色条、自定义圆角头像、不抢焦点）。"""
        self._close_alert_window(instant=True)
        pct = max(0, min(100, int(percent)))
        lang = self._effective_language()
        tier_lvl, tier_title = self._resolve_alert_tier(pct, device_id=device_id)
        is_dark = self._effective_theme() == "dark"
        anim_on = self._effective_animations()
        fallback_name = tr("main.unknown_device", lang)
        full_name = (full_device_name or device_label or "").strip() or fallback_name
        disp_name = (device_label or full_name).strip() or fallback_name
        status_text = tr("alert.status_line", lang, title=tier_title, pct=pct)

        native_main = self._get_alive_native_host(ensure=True)
        if native_main is None:
            return

        work_area = _get_tray_work_area()
        scale = _get_dpi_scale(self.hwnd) if self.hwnd else 1.0

        def _create_on_ui_thread() -> None:
            try:
                import io
                import System.Windows.Forms as WinForms
                from System.Drawing import Color, Font, FontStyle, GraphicsUnit, Image as GdiImage, Point, Rectangle, Size, SolidBrush
                from System.Drawing.Drawing2D import GraphicsPath, InterpolationMode, SmoothingMode
                from System.Drawing.Text import TextRenderingHint
                from System.IO import MemoryStream
                from System.Reflection import BindingFlags

                ui_font_fam = resolve_winforms_font_family(numeric=False)
                line1_font = Font(ui_font_fam, float(max(11, int(round(12.5 * scale)))), FontStyle.Bold, GraphicsUnit.Pixel)
                line2_font = Font(ui_font_fam, float(max(10, int(round(11.5 * scale)))), FontStyle.Regular, GraphicsUnit.Pixel)

                flags_measure = (
                    WinForms.TextFormatFlags.SingleLine
                    | WinForms.TextFormatFlags.NoPrefix
                    | WinForms.TextFormatFlags.NoPadding
                )
                w_line1 = int(WinForms.TextRenderer.MeasureText(disp_name, line1_font, Size(1000, 40), flags_measure).Width)
                w_line2 = int(WinForms.TextRenderer.MeasureText(status_text, line2_font, Size(1000, 40), flags_measure).Width)
                layout = self._compute_mini_alert_layout(w_line1, w_line2, work_area, scale)

                ax, ay, aw, ah = layout["ax"], layout["ay"], layout["aw"], layout["ah"]
                stripe_left, stripe_w = layout["stripe_left"], layout["stripe_w"]
                stripe_top, stripe_h = layout["stripe_top"], layout["stripe_h"]
                icon_x, icon_y, icon_px = layout["icon_x"], layout["icon_y"], layout["icon_px"]
                text_x, text_w = layout["text_x"], layout["text_w"]

                surface_rgb = (43, 43, 43) if is_dark else (255, 255, 255)
                border_rgb = (62, 62, 62) if is_dark else (226, 229, 236)
                surface_col = Color.FromArgb(*surface_rgb)
                border_col = Color.FromArgb(*border_rgb)
                primary_txt_col = Color.FromArgb(255, 255, 255) if is_dark else Color.FromArgb(27, 27, 27)

                # 第二行与左侧胶囊小竖条使用沉稳预警色
                if tier_lvl == 3:
                    warn_txt_col = Color.FromArgb(255, 137, 137) if is_dark else Color.FromArgb(179, 36, 43)
                    stripe_col = Color.FromArgb(239, 68, 68) if is_dark else Color.FromArgb(203, 44, 59)
                elif tier_lvl == 2:
                    warn_txt_col = Color.FromArgb(255, 158, 96) if is_dark else Color.FromArgb(162, 62, 13)
                    stripe_col = Color.FromArgb(245, 158, 11) if is_dark else Color.FromArgb(209, 90, 27)
                else:
                    warn_txt_col = Color.FromArgb(255, 210, 101) if is_dark else Color.FromArgb(129, 84, 0)
                    stripe_col = Color.FromArgb(234, 179, 8) if is_dark else Color.FromArgb(176, 116, 0)

                custom_ico = (
                    get_device_pref(self.cfg, device_id, alt_ids=self._alt_ids_for(device_id)).custom_icon
                    if device_id
                    else ""
                )
                icon_rgba = (255, 255, 255, 255) if is_dark else (27, 27, 27, 255)
                pil_ic = render_custom_or_device_icon_pil(
                    kind,
                    custom_icon=custom_ico,
                    size=icon_px,
                    is_dark=is_dark,
                    color=icon_rgba,
                    corner_radius=5.0 * scale,
                )
                try:
                    buf = io.BytesIO()
                    pil_ic.save(buf, format="PNG")
                    png_bytes = buf.getvalue()
                finally:
                    try:
                        pil_ic.close()
                    except Exception:
                        pass
                ms = MemoryStream(png_bytes)
                gdi_icon = GdiImage.FromStream(ms)

                form = WinForms.Form()
                form.Owner = None  # 独立非模态顶层窗口，绝不连带主窗口/设置窗口改变 Z-order
                form.Text = ALERT_WINDOW_TITLE
                form.FormBorderStyle = getattr(WinForms.FormBorderStyle, "None")
                form.ShowInTaskbar = False
                form.StartPosition = WinForms.FormStartPosition.Manual
                form.BackColor = surface_col
                form.Size = Size(aw, ah)
                form.Location = Point(ax, ay)
                form.Cursor = WinForms.Cursors.Hand
                try:
                    prop = form.GetType().GetProperty(
                        "DoubleBuffered",
                        BindingFlags.Instance | BindingFlags.NonPublic,
                    )
                    if prop is not None:
                        prop.SetValue(form, True, None)
                except Exception:
                    pass

                line1_h = int(round(18 * scale))
                line2_h = int(round(16 * scale))
                line_gap = int(round(2 * scale))
                block_top = max(int(round(6 * scale)), (ah - (line1_h + line_gap + line2_h)) // 2)
                flags_draw = (
                    WinForms.TextFormatFlags.SingleLine
                    | WinForms.TextFormatFlags.VerticalCenter
                    | WinForms.TextFormatFlags.EndEllipsis
                    | WinForms.TextFormatFlags.NoPrefix
                    | WinForms.TextFormatFlags.NoPadding
                )

                def _on_form_paint(_s, pe) -> None:
                    g = pe.Graphics
                    g.SmoothingMode = SmoothingMode.AntiAlias
                    g.InterpolationMode = InterpolationMode.HighQualityBicubic
                    g.TextRenderingHint = TextRenderingHint.ClearTypeGridFit

                    bg_b = SolidBrush(surface_col)
                    try:
                        g.FillRectangle(bg_b, 0, 0, form.Width, form.Height)
                    finally:
                        bg_b.Dispose()

                    # 左侧内嵌圆角胶囊竖条（宽 3px，上下各留 10px 呼吸边距）
                    sx = float(stripe_left)
                    sy = float(stripe_top)
                    sw = float(stripe_w)
                    sh = float(stripe_h)
                    spath = GraphicsPath()
                    sb = SolidBrush(stripe_col)
                    try:
                        spath.AddArc(sx, sy, sw, sw, 180.0, 180.0)
                        spath.AddArc(sx, sy + sh - sw, sw, sw, 0.0, 180.0)
                        spath.CloseFigure()
                        g.FillPath(sb, spath)
                    finally:
                        sb.Dispose()
                        spath.Dispose()

                    # 左侧设备图标 / 自定义圆角图标
                    g.DrawImage(gdi_icon, icon_x, icon_y, icon_px, icon_px)

                    # 第一行设备名 + 第二行简洁预警状态，ClearType 清晰绘制
                    WinForms.TextRenderer.DrawText(
                        g, disp_name, line1_font, Rectangle(text_x, block_top, text_w, line1_h),
                        primary_txt_col, surface_col, flags_draw,
                    )
                    WinForms.TextRenderer.DrawText(
                        g, status_text, line2_font, Rectangle(text_x, block_top + line1_h + line_gap, text_w, line2_h),
                        warn_txt_col, surface_col, flags_draw,
                    )

                    if not is_windows_11():
                        paint_winforms_rounded_border(g, form.Width, form.Height, 8.0 * scale, border_col)

                tt = None
                if disp_name != full_name or w_line1 > text_w:
                    tt = WinForms.ToolTip()
                    tt.AutoPopDelay = 5000
                    tt.InitialDelay = 250
                    tt.ShowAlways = True
                    tt.SetToolTip(form, full_name)

                def _on_form_disposed(_s, _e) -> None:
                    for obj in (tt, gdi_icon, line1_font, line2_font, ms):
                        if obj is None:
                            continue
                        try:
                            obj.Dispose()
                        except Exception:
                            pass

                form.Paint += _on_form_paint
                form.Disposed += _on_form_disposed
                form.Click += lambda _s, _e: self._close_alert_window()

                hwnd = int(form.Handle.ToInt64())
                user32 = ctypes.windll.user32
                # 使用原生 Win32 扩展样式 + SetLayeredWindowAttributes 控制透明度，
                # 彻底避免 WinForms Form.Opacity / TopMost 触发 UpdateStyles() 抹除 WS_EX_NOACTIVATE 与 WS_EX_TOOLWINDOW
                apply_non_activating_tool_style(hwnd, layered=True)
                attach_winforms_shutdown_guard(form, on_end_session=self.request_shutdown_exit)
                apply_window_rounded_corners(hwnd, radius_dip=8, scale=scale)
                _apply_win11_border_color_rgb(hwnd, border_rgb)

                slide_offset = int(round(10 * scale)) if anim_on else 0
                start_y = ay + slide_offset
                init_alpha = 0.0 if anim_on else 1.0
                setattr(form, "_battdock_alpha", init_alpha)
                set_layered_window_alpha(hwnd, init_alpha)
                user32.ShowWindow(wintypes.HWND(hwnd), 4)  # SW_SHOWNOACTIVATE
                set_window_topmost_noactivate(
                    hwnd,
                    True,
                    x=ax,
                    y=start_y,
                    w=aw,
                    h=ah,
                    show=True,
                )
                if anim_on:
                    _animate_layered_form_transition(
                        form,
                        hwnd,
                        0.0,
                        1.0,
                        220,
                        start_pos=(ax, start_y),
                        end_pos=(ax, ay),
                        on_complete=lambda: set_window_topmost_noactivate(hwnd, True, show=False),
                    )

                with self._alert_lock:
                    self._alert_window = form

                timer = threading.Timer(ALERT_DURATION_SEC, self._close_alert_window)
                timer.daemon = True
                with self._alert_lock:
                    self._alert_timer = timer
                timer.start()
            except Exception:
                pass

        try:
            from System import Action

            if getattr(native_main, "InvokeRequired", False):
                native_main.BeginInvoke(Action(_create_on_ui_thread))
            else:
                _create_on_ui_thread()
        except Exception:
            pass

    def _dispatch_alert(
        self,
        device_label: str,
        percent: int,
        kind: str,
        is_test: bool = False,
        device_id: Optional[str] = None,
        full_device_name: str = "",
    ) -> None:
        if self.cfg.sound_enabled:
            threading.Thread(
                target=play_alert_sound,
                args=(normalize_sound_name(self.cfg.sound_name),),
                daemon=True,
            ).start()
        if is_test or (self.cfg.popup_alert_enabled and not is_exclusive_fullscreen_active()):
            threading.Thread(
                target=self._show_mini_alert,
                args=(device_label, percent, kind, is_test, device_id, full_device_name),
                daemon=True,
            ).start()
        if self.cfg.windows_notify_enabled and self._tray is not None:
            try:
                lang = self._effective_language()
                _lvl, tier_title = self._resolve_alert_tier(int(percent), device_id=device_id)
                notify_name = full_device_name or device_label
                self._tray.notify(
                    tr("alert.notify_body", lang, name=notify_name, title=tier_title, pct=int(percent)),
                    tr("alert.notify_title", lang, app=APP_NAME, title=tier_title),
                )
            except Exception:
                pass

    def test_low_battery(self) -> None:
        """触发测试低电量弹窗（仅测试版或源码模式可用，严格只读隔离，不污染真实提醒状态与 config.json）。"""
        if not self._is_test_alert_allowed():
            return
        ordered_devs = self._sort_device_objects(self.devices)
        # 测试弹窗时若已有已连接设备且设了自定义图标，优先预览真实自定义图标
        custom_candidates = [
            d for d in ordered_devs
            if (d.connected or d.online) and self._pref_for_device(d).custom_icon
        ] or [
            d for d in ordered_devs if self._pref_for_device(d).custom_icon
        ]
        if custom_candidates:
            dev = custom_candidates[0]
        else:
            dev, _name = self._pick_floating_device()
        kind = dev.kind if dev else KIND_MOUSE
        pref = self._pref_for_device(dev) if dev else None
        if dev is not None:
            disp_name, full_name = format_alert_device_name(dev, alias=(pref.alias if pref else ""))
        else:
            sample_name = tr("alert.sample_device", self._effective_language())
            disp_name, full_name = sample_name, sample_name
        self._dispatch_alert(
            disp_name,
            15,
            kind,
            is_test=True,
            device_id=(dev.device_id if dev else None),
            full_device_name=full_name,
        )

    def request_shutdown_exit(self) -> None:
        """响应 Windows 关机/重启/注销通知：立即置关机态、禁止等待后台线程与销毁 WebView2，极速落盘并在 <100ms 内退出。"""
        self._os_shutting_down = True
        mark_os_shutting_down(True)
        self._stop_event.set()
        self._main_ui_request_event.set()
        with self._quit_lock:
            if self._shutdown_exit_started:
                return
            self._shutdown_exit_started = True

        # 80ms 硬退出兜底看门狗：即使磁盘 I/O 突发抖动也绝不拖延关机，彻底杜绝 .NET-BroadcastEventWindow 挂起
        def _shutdown_watchdog() -> None:
            if not self._shutdown_exit_completed.wait(timeout=0.08):
                terminate_process_fast(0)

        threading.Thread(
            target=_shutdown_watchdog,
            name="BattDock-ShutdownWatchdog",
            daemon=True,
        ).start()
        threading.Thread(
            target=lambda: self.quit_app(fast_shutdown=True, force_exit=True),
            name="BattDock-FastShutdown",
            daemon=True,
        ).start()

    def quit_app(self, *, fast_shutdown: bool = False, force_exit: bool = False) -> None:
        is_shutdown = bool(fast_shutdown or self._os_shutting_down or is_os_shutting_down())
        with self._quit_lock:
            if self._quitting:
                if is_shutdown and force_exit:
                    terminate_process_fast(0)
                return
            self._quitting = True
            if is_shutdown:
                self._os_shutting_down = True
                mark_os_shutting_down(True)
            self._stop_event.set()
            self._main_ui_request_event.set()
            self._cancel_background_memory_trim()
            if self._startup_cleanup_timer is not None:
                try:
                    self._startup_cleanup_timer.cancel()
                except Exception:
                    pass
                self._startup_cleanup_timer = None
            if self._auto_update_timer is not None:
                try:
                    self._auto_update_timer.cancel()
                except Exception:
                    pass
                self._auto_update_timer = None
            if self._device_change_timer is not None:
                try:
                    self._device_change_timer.cancel()
                except Exception:
                    pass
                self._device_change_timer = None
            if self._device_settle_timer is not None:
                try:
                    self._device_settle_timer.cancel()
                except Exception:
                    pass
                self._device_settle_timer = None
            if not is_shutdown and self._device_change_hwnd and sys.platform == "win32":
                try:
                    ctypes.windll.user32.PostMessageW(wintypes.HWND(self._device_change_hwnd), 0x0010, 0, 0)
                except Exception:
                    pass
            ipc_srv = self._ipc_server
            self._ipc_server = None
            wf_host = self._winforms_host
            self._winforms_host = None

        if ipc_srv is not None and not is_shutdown:
            try:
                ipc_srv.stop()
            except Exception:
                pass

        with self._floating_save_lock:
            position_pending = self._floating_save_pending
            self._floating_save_pending = False
        if position_pending:
            try:
                save_config(self.cfg)
            except Exception:
                pass
        if is_shutdown:
            # 关机路径仅执行无阻塞极速落盘（仅脏数据时写盘，拿不到锁立即跳过，绝不卡死）
            try:
                flush_nb = getattr(self.history_store, "flush_nonblocking", None)
                if callable(flush_nb):
                    flush_nb()
            except Exception:
                pass
        else:
            try:
                self.history_store.flush()
            except Exception:
                pass
        self._close_alert_window(instant=True)
        self.tray_hover_popup.close()
        self.taskbar_strip.close()
        self.floating_widget.close()
        # 关机路径跳过可能阻塞在 HID/蓝牙 I/O 上的锁等待与任何后台线程 join
        self.manager.stop(non_blocking=is_shutdown)
        with self._tray_lock:
            tray = self._tray
            self._tray = None
        if tray is not None:
            try:
                tray.stop(join_timeout=0.0 if is_shutdown else 0.8)
            except Exception:
                pass
        if wf_host is not None:
            try:
                wf_host.stop(fast_shutdown=is_shutdown)
            except Exception:
                pass
        if is_shutdown:
            # 关机路径严禁同步 Dispose/destroy WebView2 或等待 WinForms 窗体卸载，极速落盘后直接硬退出
            if force_exit:
                self._shutdown_exit_completed.set()
                terminate_process_fast(0)
            return
        if self.hwnd:
            remove_shutdown_wndproc_hook(self.hwnd)
        if _is_window_alive(self.window, self.hwnd):
            try:
                # 退出前先隐藏主窗口以干净释放前台焦点，再销毁 WebView2 释放用户数据目录锁
                _set_form_visibility(self.window, visible=False, opacity=0.0, activate=False, fade_ms=0)
            except Exception:
                pass
            try:
                self.window.destroy()
            except Exception:
                pass

    # ================= 后台轮询、唤醒监测与硬件热插拔监听 =================

    def _queue_pending_poll(self, reason: str, force_rescan: bool, force_query: bool) -> None:
        """合并高优先级挂起刷新请求（热插拔/唤醒/充电检查绝不因锁忙被丢弃，也不产生线程堆积）。"""
        with self._pending_lock:
            if self._pending_poll is None:
                self._pending_poll = (reason, bool(force_rescan), bool(force_query))
            else:
                prev_reason, prev_rescan, prev_query = self._pending_poll
                merged_reason = reason if reason in ("device_change", "power_resume", "charging_check") else prev_reason
                self._pending_poll = (
                    merged_reason,
                    bool(prev_rescan or force_rescan),
                    bool(prev_query or force_query),
                )

    def _compute_next_poll_interval(self) -> int:
        """根据充电状态与最近变化动态决定下一轮轮询间隔（绝不将全部设备无脑压到 1 秒）。"""
        base = max(10, int(self.cfg.poll_interval_sec))
        has_active_charging = any(has_effective_charging(d) for d in self.devices)
        if has_active_charging or time.monotonic() < self._charging_boost_until_mono:
            return min(base, 10)
        return base

    def _poll_once(
        self,
        reason: str = "scheduled",
        force_rescan: bool = False,
        force_query: bool = False,
    ) -> bool:
        """串行执行单次设备电量轮询，合并并发高优先级请求、按单调序号防旧结果覆盖新结果。"""
        if self._stop_event.is_set():
            return False
        high_priority = reason in ("startup", "manual_refresh", "device_change", "power_resume", "wakeup", "charging_check")
        blocking = reason in ("startup", "manual_refresh")
        acquired = (
            self._poll_lock.acquire(blocking=True, timeout=2.0)
            if blocking
            else self._poll_lock.acquire(blocking=False)
        )
        if not acquired:
            if high_priority:
                self._queue_pending_poll(reason, force_rescan, force_query)
            return False

        self._poll_running.set()
        pending_next: Optional[tuple[str, bool, bool]] = None
        t_poll0 = time.perf_counter()
        is_first_startup_scan = reason == "startup" and self._startup_scan_pending
        if is_first_startup_scan:
            self._profiler.mark("first_device_scan_start")
        try:
            if self._stop_event.is_set():
                return False
            devices = self.manager.poll(
                reason=reason,
                force_rescan=force_rescan,
                force_query=force_query,
                active_monitor_tasks=len(self._active_bg_threads),
            )
            poll_seq = self.manager.get_poll_seq()
            if poll_seq < self._last_applied_poll_seq:
                return False
            self._last_applied_poll_seq = poll_seq

            charging_changed = False
            next_chg_map: dict[str, bool] = {}
            for d in devices:
                if d.online and not getattr(d, "stale", False):
                    cur_chg = bool(d.charging)
                    next_chg_map[d.device_id] = cur_chg
                    if d.device_id in self._last_charging_map and self._last_charging_map[d.device_id] != cur_chg:
                        charging_changed = True
                elif d.device_id in self._last_charging_map:
                    next_chg_map[d.device_id] = self._last_charging_map[d.device_id]
            self._last_charging_map = next_chg_map
            if charging_changed:
                self._charging_boost_until_mono = time.monotonic() + 30.0

            with self._tray_lock:
                self._track_tray_mouse_misses(devices)
                self.devices = devices
                if self._startup_scan_pending:
                    self._startup_scan_pending = False
            for d in devices:
                self._known_devices[d.device_id] = d
            self._last_poll_ts = time.time()
            try:
                self.history_store.record_poll(devices, now_ts=self._last_poll_ts)
            except Exception:
                pass
            if is_first_startup_scan:
                self._profiler.mark(
                    "first_device_scan_done",
                    dur_ms=(time.perf_counter() - t_poll0) * 1000.0,
                    extra={"device_count": len(devices)},
                )
                self._profiler.flush_summary_if_enabled()
            # 充电状态或电量更新后，立即同步托盘、悬浮窗与主窗口（托盘零额外延迟）
            self._update_tray_visual()
            self._sync_floating_widget()
            self._sync_taskbar_strip()
            self._push_state_to_ui()
            self._check_low_batteries(devices)
            return True
        finally:
            self._poll_running.clear()
            self._poll_lock.release()
            with self._pending_lock:
                pending_next = self._pending_poll
                self._pending_poll = None
            if pending_next is not None and not self._stop_event.is_set():
                p_reason, p_rescan, p_query = pending_next
                threading.Thread(
                    target=self._poll_once,
                    kwargs={"reason": p_reason, "force_rescan": p_rescan, "force_query": p_query},
                    daemon=True,
                    name="BattDock-PendingPoll",
                ).start()

    def _poll_loop(self) -> None:
        self._active_bg_threads.add("poll_loop")
        try:
            # 启动后立即执行首轮扫描
            self._poll_once(reason="startup", force_rescan=True, force_query=True)
            while not self._stop_event.is_set():
                interval = self._compute_next_poll_interval()
                self._stop_event.wait(interval)
                if self._stop_event.is_set():
                    break
                if self.cfg.auto_monitor:
                    self._poll_once(reason="scheduled", force_rescan=False, force_query=False)
        finally:
            self._active_bg_threads.discard("poll_loop")

    def _wakeup_watch_loop(self) -> None:
        self._active_bg_threads.add("wakeup_watch")
        try:
            while not self._stop_event.is_set():
                pos = _get_cursor_pos()
                if pos != self._last_cursor:
                    self._last_cursor = pos
                    now_mono = time.monotonic()
                    # 仅在存在休眠/过期/未知已连接外设且距上次唤醒探测 >= 15s 且当前无轮询进行时触发，唤醒后及时补采
                    if (
                        self.cfg.auto_monitor
                        and not self._poll_running.is_set()
                        and (now_mono - self._last_wakeup_poll_mono) >= 15.0
                        and any(
                            d.connected
                            and d.support_status != STATUS_UNSUPPORTED
                            and (d.asleep or getattr(d, "stale", False) or d.percent is None)
                            for d in self.devices
                        )
                    ):
                        self._last_wakeup_poll_mono = now_mono
                        self._poll_once(reason="wakeup", force_rescan=False, force_query=True)
                self._stop_event.wait(2.0)
        finally:
            self._active_bg_threads.discard("wakeup_watch")

    def _on_hardware_device_change(self, *, fast: bool = False) -> None:
        """USB/HID 设备插拔防抖回调：立即清零休眠退避冷却并快速采样（0.25s），插线充电免动鼠标 1 秒内响应。"""
        if self._stop_event.is_set():
            return
        self.manager.reset_all_sleep_backoffs("interface_change" if fast else "device_change")
        self.manager.mark_hid_dirty("interface_change" if fast else "device_change")
        if not self.cfg.auto_monitor:
            return
        now_mono = time.monotonic()
        self._charging_boost_until_mono = max(self._charging_boost_until_mono, now_mono + 25.0)
        if (
            self._device_change_timer is not None
            and self._device_change_timer.is_alive()
            and self._device_change_first_mono > 0.0
            and (now_mono - self._device_change_first_mono) >= 0.65
        ):
            return
        if self._device_change_timer is not None:
            try:
                self._device_change_timer.cancel()
            except Exception:
                pass
        else:
            self._device_change_first_mono = now_mono
        if self._device_change_first_mono <= 0.0:
            self._device_change_first_mono = now_mono

        if self._device_settle_timer is not None:
            try:
                self._device_settle_timer.cancel()
            except Exception:
                pass
            self._device_settle_timer = None

        delay_sec = 0.25 if fast else 0.40

        def _fire() -> None:
            if self._device_change_timer is not timer or self._stop_event.is_set():
                return
            self._device_change_timer = None
            self._device_change_first_mono = 0.0
            self._poll_once(reason="device_change", force_rescan=True, force_query=True)
            # USB/HID 切口（如 VGN 0xFB3E <-> 0xFB3D 插线充电）在部分主板/集线器上可能延迟 1~2s 才就绪，
            # 安排一次轻量 2.0s 兜底复检，彻底避免短暂失联后必须手动刷新。
            if not self._stop_event.is_set() and self.cfg.auto_monitor:
                def _settle_fire() -> None:
                    if self._device_settle_timer is not settle_timer or self._stop_event.is_set():
                        return
                    self._device_settle_timer = None
                    self._poll_once(reason="device_change_settle", force_rescan=True, force_query=True)

                settle_timer = threading.Timer(2.0, _settle_fire)
                settle_timer.daemon = True
                self._device_settle_timer = settle_timer
                settle_timer.start()

        timer = threading.Timer(delay_sec, _fire)
        timer.daemon = True
        self._device_change_timer = timer
        timer.start()

    def _on_power_event(self, resuming: bool) -> None:
        """系统进入休眠或从休眠唤醒时释放常驻 HID 句柄，并在唤醒后延迟重建拓扑缓存。"""
        if self._stop_event.is_set():
            return
        self.manager.notify_power_event("resume" if resuming else "suspend")
        if resuming and self._tray is not None:
            try:
                self._tray.ensure_visible()
            except Exception:
                pass
        if not resuming or not self.cfg.auto_monitor:
            return
        if self._device_change_timer is not None:
            try:
                self._device_change_timer.cancel()
            except Exception:
                pass
        timer = threading.Timer(
            1.5,
            lambda: self._poll_once(reason="power_resume", force_rescan=True, force_query=True),
        )
        timer.daemon = True
        self._device_change_timer = timer
        timer.start()

    def _device_change_watch_loop(self) -> None:
        """轻量级 Win32 WM_DEVICECHANGE + WM_POWERBROADCAST 监听窗口：热插拔、电源切换与系统休眠唤醒即时同步。"""
        if sys.platform != "win32":
            return
        self._active_bg_threads.add("device_change_watch")
        hwnd = 0
        hdev_notifies: list[int] = []
        atom = 0
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.DefWindowProcW.restype = ctypes.c_ssize_t
            k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
            k32.GetModuleHandleW.restype = wintypes.HMODULE
            user32.CreateWindowExW.argtypes = [
                wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p,
            ]
            user32.CreateWindowExW.restype = wintypes.HWND
            user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
            user32.GetMessageW.restype = ctypes.c_int
            user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
            user32.UnregisterClassW.restype = wintypes.BOOL

            WM_POWERBROADCAST = 0x0218
            PBT_APMSUSPEND = 0x0004
            PBT_APMRESUMESUSPEND = 0x0007
            PBT_APMPOWERSTATUSCHANGE = 0x000A
            PBT_APMRESUMEAUTOMATIC = 0x0012
            WM_DEVICECHANGE = 0x0219
            DBT_DEVICEARRIVAL = 0x8000
            DBT_DEVICEREMOVECOMPLETE = 0x8004
            DBT_DEVNODES_CHANGED = 0x0007
            DBT_DEVTYP_DEVICEINTERFACE = 0x00000005

            class _GUID(ctypes.Structure):
                _fields_ = [
                    ("Data1", wintypes.DWORD),
                    ("Data2", wintypes.WORD),
                    ("Data3", wintypes.WORD),
                    ("Data4", ctypes.c_ubyte * 8),
                ]

            class _DEV_BROADCAST_DEVICEINTERFACE(ctypes.Structure):
                _fields_ = [
                    ("dbcc_size", wintypes.DWORD),
                    ("dbcc_devicetype", wintypes.DWORD),
                    ("dbcc_reserved", wintypes.DWORD),
                    ("dbcc_classguid", _GUID),
                    ("dbcc_name", ctypes.c_wchar * 1),
                ]

            WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

            class _WNDCLASSW(ctypes.Structure):
                _fields_ = [
                    ("style", wintypes.UINT),
                    ("lpfnWndProc", WNDPROC),
                    ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int),
                    ("hInstance", wintypes.HINSTANCE),
                    ("hIcon", wintypes.HICON),
                    ("hCursor", wintypes.HANDLE),
                    ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR),
                    ("lpszClassName", wintypes.LPCWSTR),
                ]

            def _wnd_proc(h, msg, wp, lp):
                if msg == WM_QUERYENDSESSION:
                    return 1
                if msg == WM_ENDSESSION:
                    if int(wp) != 0:
                        self.request_shutdown_exit()
                        user32.PostQuitMessage(0)
                    return 0
                if msg == 0x0010:  # WM_CLOSE
                    user32.PostQuitMessage(0)
                    return 0
                if msg == WM_DEVICECHANGE:
                    if wp in (DBT_DEVICEARRIVAL, DBT_DEVICEREMOVECOMPLETE):
                        self._on_hardware_device_change(fast=True)
                    elif wp == DBT_DEVNODES_CHANGED:
                        self._on_hardware_device_change(fast=False)
                elif msg == WM_POWERBROADCAST:
                    if wp == PBT_APMSUSPEND:
                        self._on_power_event(resuming=False)
                    elif wp in (PBT_APMRESUMESUSPEND, PBT_APMRESUMEAUTOMATIC):
                        self._on_power_event(resuming=True)
                    elif wp == PBT_APMPOWERSTATUSCHANGE and self.cfg.auto_monitor:
                        self.manager.reset_all_sleep_backoffs("power_status_change")
                        self._charging_boost_until_mono = max(
                            self._charging_boost_until_mono, time.monotonic() + 30.0
                        )
                        threading.Thread(
                            target=self._poll_once,
                            kwargs={"reason": "charging_check", "force_rescan": True, "force_query": True},
                            daemon=True,
                        ).start()
                return user32.DefWindowProcW(h, msg, wp, lp)

            cb = WNDPROC(_wnd_proc)
            hinst = k32.GetModuleHandleW(None)
            cls_name = f"BattDockDevChange_{os.getpid()}"
            wc = _WNDCLASSW()
            wc.lpfnWndProc = cb
            wc.hInstance = hinst
            wc.lpszClassName = cls_name
            user32.RegisterClassW.argtypes = [ctypes.POINTER(_WNDCLASSW)]
            user32.RegisterClassW.restype = wintypes.WORD
            atom = user32.RegisterClassW(ctypes.byref(wc))
            if not atom:
                raise ctypes.WinError(ctypes.get_last_error())

            WS_POPUP = 0x80000000
            WS_EX_TOOLWINDOW = 0x00000080
            WS_EX_NOACTIVATE = 0x08000000
            hwnd = int(
                user32.CreateWindowExW(
                    WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
                    cls_name,
                    "",
                    WS_POPUP,
                    0,
                    0,
                    0,
                    0,
                    None,
                    None,
                    hinst,
                    None,
                )
                or 0
            )
            self._device_change_hwnd = hwnd
            if not hwnd:
                raise ctypes.WinError(ctypes.get_last_error())
            if hwnd:
                # 同时监听 HID 与 USB 设备接口插拔通知，覆盖 2.4G 接收器、复合键鼠与 XInput 手柄
                watch_guids = (
                    ("HID", _GUID(0x4D1E55B2, 0xF16F, 0x11CF, (ctypes.c_ubyte * 8)(0x88, 0xCB, 0x00, 0x11, 0x11, 0x00, 0x00, 0x30))),
                    ("USB", _GUID(0xA5DCBF10, 0x6530, 0x11D2, (ctypes.c_ubyte * 8)(0x90, 0x1F, 0x00, 0xC0, 0x4F, 0xB9, 0x51, 0xED))),
                )
                user32.RegisterDeviceNotificationW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
                user32.RegisterDeviceNotificationW.restype = ctypes.c_void_p
                user32.UnregisterDeviceNotification.argtypes = [ctypes.c_void_p]
                user32.UnregisterDeviceNotification.restype = wintypes.BOOL
                for label, guid in watch_guids:
                    flt = _DEV_BROADCAST_DEVICEINTERFACE()
                    flt.dbcc_size = ctypes.sizeof(_DEV_BROADCAST_DEVICEINTERFACE)
                    flt.dbcc_devicetype = DBT_DEVTYP_DEVICEINTERFACE
                    flt.dbcc_classguid = guid
                    handle = user32.RegisterDeviceNotificationW(wintypes.HWND(hwnd), ctypes.byref(flt), 0)
                    if handle:
                        hdev_notifies.append(handle)
                    else:
                        self._device_watch_error = f"RegisterDeviceNotificationW({label}): {ctypes.get_last_error()}"
                        logging.getLogger(__name__).warning(self._device_watch_error)

                msg = wintypes.MSG()
                while not self._stop_event.is_set():
                    res = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                    if res == -1:
                        raise ctypes.WinError(ctypes.get_last_error())
                    if res == 0:
                        break
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:
            self._device_watch_error = f"{type(exc).__name__}: {exc}"
            logging.getLogger(__name__).warning("设备通知窗口异常 %s", self._device_watch_error)
        finally:
            for handle in hdev_notifies:
                try:
                    user32.UnregisterDeviceNotification(ctypes.c_void_p(handle))
                except Exception:
                    pass
            if hwnd:
                user32.DestroyWindow(wintypes.HWND(hwnd))
            if atom:
                user32.UnregisterClassW(cls_name, hinst)
            self._device_change_hwnd = 0
            self._active_bg_threads.discard("device_change_watch")

    def _check_low_batteries(self, devices: list[DeviceBattery]) -> None:
        # Direct3D 独占全屏游戏且仅依赖迷你弹窗提醒时暂缓评估（不消耗提醒档位），退出全屏后自然补提醒且绝不切出游戏
        if (
            is_exclusive_fullscreen_active()
            and self.cfg.popup_alert_enabled
            and not self.cfg.windows_notify_enabled
        ):
            return
        triggered = evaluate_tiered_alerts(devices, self.cfg, self._alerted_tiers, self._last_alert_ts)
        if not triggered:
            return
        dev, _tier = min(triggered, key=lambda pair: int(pair[0].percent or 100))
        pref = self._pref_for_device(dev)
        disp_name, full_name = format_alert_device_name(dev, alias=pref.alias)
        self._dispatch_alert(
            disp_name,
            int(dev.percent or 0),
            dev.kind,
            is_test=False,
            device_id=dev.device_id,
            full_device_name=full_name,
        )

    def _is_tray_menu_open(self) -> bool:
        tray = self._tray
        return bool(tray is not None and tray.is_menu_open())

    def _hide_tray_hover_popup(self, instant: bool = True) -> None:
        popup = getattr(self, "tray_hover_popup", None)
        if popup is not None:
            try:
                popup.hide(instant=instant)
            except Exception:
                pass

    def _track_tray_mouse_misses(self, devices: list[DeviceBattery]) -> None:
        """维护托盘展示用的休眠保留电量与短时读取失败保持电量。调用方持有 _tray_lock。

        - 物理连接中的休眠设备（接收器未拔出）：不设 10 分钟变灰上限，持续保留休眠前最后一次有效电量；
        - 非休眠的偶发读取失败（from_cache=True）：沿用 10 分钟内平滑保持；
        - 设备真正拔出或从未读到有效电量时立即清除。
        """
        now = time.monotonic()
        previously_readable = {
            d.device_id for d in self.devices if d.kind == KIND_MOUSE and get_tray_live_percent(d) is not None
        }
        missing_since = {}
        held_percents = {}
        for d in devices:
            if not d.connected or get_tray_live_percent(d) is not None:
                continue
            if has_retained_battery(d):
                held_percents[d.device_id] = max(0, min(100, int(d.percent)))
                continue
            if (d.kind != KIND_MOUSE or not d.from_cache or d.last_success_ts is None or d.percent is None):
                continue
            since = self._tray_mouse_missing_since.get(d.device_id)
            if since is None:
                if d.device_id not in previously_readable:
                    continue
                since = now
            missing_since[d.device_id] = since
            if now - since < TRAY_MOUSE_HOLD_SEC:
                held_percents[d.device_id] = max(0, min(100, int(d.percent)))
        self._tray_mouse_missing_since = missing_since
        self._tray_held_mouse_percents = held_percents

    def _build_tray_hover_rows(self) -> list[TrayHoverRow]:
        """直接复用统一设备管理层最新快照生成悬停浮层紧凑行（零新增轮询与 HID 通信）。"""
        with self._tray_lock:
            devices = self.devices
            held_mouse_percents = self._tray_held_mouse_percents
        return self._tray_hover_rows_from_snapshot(devices, held_mouse_percents)

    def _tray_hover_rows_from_snapshot(
        self, devices: list[DeviceBattery], held_mouse_percents: dict[str, int]
    ) -> list[TrayHoverRow]:
        lang = self._effective_language()
        ordered_devs = self._sort_device_objects(devices)
        aliases: dict[str, str] = {}
        hidden_ids: set[str] = set()
        custom_icons: dict[str, str] = {}
        for d in ordered_devs:
            pref = self._pref_for_device(d)
            if pref.alias:
                aliases[d.device_id] = pref.alias
            if pref.hidden:
                hidden_ids.add(d.device_id)
            if pref.custom_icon:
                custom_icons[d.device_id] = pref.custom_icon
        return build_tray_hover_rows(
            ordered_devs,
            aliases=aliases,
            tier_lookup=self._get_active_tier_thresholds,
            hidden_ids=hidden_ids,
            held_mouse_percents=held_mouse_percents,
            custom_icons=custom_icons,
            lang=lang,
        )

    def _show_tray_context_menu(self) -> bool:
        """在当前光标处弹出与系统托盘一致的快捷菜单（供任务栏常显电量条右键复用）。"""
        tray = self._tray
        if tray is None:
            return False
        try:
            return bool(tray.show_context_menu())
        except Exception:
            return False

    def _build_taskbar_strip_items(self) -> list[TaskbarStripItem]:
        """复用最新设备快照、用户排序、自定义图标与休眠保留电量生成任务栏电量条渲染项。"""
        with self._tray_lock:
            devices = self.devices
            held_mouse_percents = self._tray_held_mouse_percents
            scan_pending = self._startup_scan_pending
        ordered_devs = self._sort_device_objects(devices)
        hidden_ids: set[str] = set()
        custom_icons: dict[str, str] = {}
        for d in ordered_devs:
            pref = self._pref_for_device(d)
            if pref.hidden:
                hidden_ids.add(d.device_id)
            if pref.custom_icon:
                custom_icons[d.device_id] = pref.custom_icon
        items = build_taskbar_strip_items(
            ordered_devs,
            hidden_ids=hidden_ids,
            tier_lookup=self._get_active_tier_thresholds,
            held_mouse_percents=held_mouse_percents,
            custom_icons=custom_icons,
        )
        # 后台首轮异步扫描尚未完成时，立即展示轻量占位项（未知电量统一显示 "—"，绝不伪造 0%），
        # 让任务栏电量条零等待先显示，扫到真实数据后立即刷新。
        if not items and scan_pending and bool(getattr(self.cfg, "taskbar_strip_enabled", False)):
            return [
                TaskbarStripItem(
                    device_id="__startup_pending__",
                    kind=KIND_MOUSE,
                    percent=None,
                    charging=False,
                    full=False,
                    asleep=False,
                    retained_sleep=False,
                    value_text="—",
                    show_bolt=False,
                    low_tier="",
                    custom_icon="",
                    color_role="muted",
                )
            ]
        return items

    def _on_taskbar_strip_visibility_changed(self, strip_visible: bool) -> None:
        """严格任务栏电量条/托盘图标互斥：开启任务栏电量条时托盘图标始终保持抑制，仅关闭开关时才恢复托盘。"""
        with self._tray_lock:
            tray = self._tray
            if tray is None or self._quitting:
                return
            should_suppress = bool(getattr(self.cfg, "taskbar_strip_enabled", False))
            try:
                tray.set_suppressed(should_suppress)
            except Exception:
                pass

    def _sync_taskbar_strip(self, force_reanchor: bool = False, fast_snap: bool = False) -> None:
        strip = getattr(self, "taskbar_strip", None)
        if strip is None or self._quitting or is_os_shutting_down():
            return
        enabled = bool(getattr(self.cfg, "taskbar_strip_enabled", False))
        if enabled:
            # 严格互斥：只要任务栏常显电量条处于开启状态（含全屏游戏临时避让期间），始终抑制系统托盘图标
            self._on_taskbar_strip_visibility_changed(True)
            self._get_alive_native_host(ensure=True)
        try:
            pl = strip.sync(force_reanchor=force_reanchor)
            if not enabled:
                self._on_taskbar_strip_visibility_changed(False)
            elif fast_snap and pl is not None and pl.visible:
                try:
                    strip.schedule_fast_reanchor()
                except Exception:
                    pass
        except Exception:
            if not enabled:
                self._on_taskbar_strip_visibility_changed(False)

    def _on_tray_system_message(self, msg: int, wparam: int, lparam: int) -> None:
        """转发托盘顶层窗收到的 WM_TASKBARCREATED / WM_DISPLAYCHANGE / WM_DPICHANGED / WM_SETTINGCHANGE。"""
        if self._quitting:
            return
        strip = getattr(self, "taskbar_strip", None)
        if strip is not None:
            try:
                strip.handle_window_message(msg, wparam, lparam)
            except Exception:
                pass

    def _on_tray_environment_change(self) -> None:
        """响应 Windows 任务栏主题切换或 DPI/显示器变更，自动刷新托盘图标、任务栏电量条与浮层样式。"""
        if self._quitting:
            return
        self._update_tray_visual()
        if self.cfg.theme == "system":
            self._push_state_to_ui()
        self._sync_floating_widget()
        self._sync_taskbar_strip(force_reanchor=True)

    def _update_tray_visual(self) -> None:
        """托盘栏始终使用极简动态矢量电池图标，串行更新、失败保留重试状态并在需要时自愈补注册。"""
        with self._tray_lock:
            tray = self._tray
            if tray is None or self._quitting:
                return
            try:
                devices = self.devices
                held_mouse_percents = self._tray_held_mouse_percents
                td, _name = self._pick_floating_device(devices, held_mouse_percents=held_mouse_percents)
                t1, t2, t3 = self._get_active_tier_thresholds(td.device_id if td is not None else None)
                light_taskbar = detect_windows_light_taskbar()
                icon_px = get_tray_icon_pixel_size()
                tray_style = normalize_tray_icon_style(getattr(self.cfg, "tray_icon_style", "horizontal"))
                if td is not None:
                    td_stale = bool(getattr(td, "stale", False) or not td.online)
                    live_pct = get_tray_live_percent(td)
                    display_pct = get_tray_display_percent(td, held_mouse_percents)
                    live_chg = has_effective_charging(td)
                    live_full = has_effective_full(td)
                    icon_key = (display_pct, live_chg, display_pct is not None, live_full,
                                t1, t2, t3, light_taskbar, icon_px, tray_style)
                else:
                    td_stale = False
                    icon_key = (None, False, False, False, t1, t2, t3, light_taskbar, icon_px, tray_style)

                if icon_key != self._last_tray_icon_key:
                    img = draw_battery_icon(
                        size=icon_px,
                        percent=icon_key[0],
                        charging=icon_key[1],
                        connected=icon_key[2],
                        low_t1=t1,
                        low_t2=t2,
                        low_t3=t3,
                        light_bg=light_taskbar,
                        full=icon_key[3],
                        style=tray_style,
                    )
                    if tray.set_icon(img):
                        self._last_tray_icon_key = icon_key
                        self.manager.record_tray_sync(
                            td.device_id if td else None,
                            percent=icon_key[0],
                            charging=icon_key[1],
                            connected=icon_key[2],
                            stale=td_stale,
                        )
                else:
                    tray.ensure_visible()

                lang = self._effective_language()
                if self.cfg.tray_hover_popup_enabled:
                    # 开启自定义悬停浮层时清空原生 szTip，防止与 Windows 原生 Tooltip 重复弹出
                    next_title = ""
                elif not devices:
                    next_title = tr("tray.no_devices", lang, app=APP_NAME)
                else:
                    lines = []
                    for d in self._sort_device_objects(devices)[:3]:
                        pref = self._pref_for_device(d)
                        nm = pref.alias or d.name
                        d_stale = bool(getattr(d, "stale", False) or not d.online)
                        d_live_pct = get_tray_live_percent(d)
                        d_disp_pct = get_tray_display_percent(d, held_mouse_percents)
                        sub = format_device_subtitle(
                            d.connection_mode,
                            d.connected,
                            d.online,
                            d.asleep,
                            has_effective_charging(d),
                            has_effective_full(d),
                            d_disp_pct,
                            lang=lang,
                        )
                        if d_live_pct is not None:
                            lines.append(f"{nm}: {d_live_pct}% ({sub})" if sub else f"{nm}: {d_live_pct}%")
                        elif d_disp_pct is not None:
                            lines.append(f"{nm}: {d_disp_pct}% ({sub})" if sub else f"{nm}: {d_disp_pct}%")
                        elif d_stale and d.percent is not None:
                            last_txt = tr("tray.last_pct", lang, pct=d.percent)
                            lines.append(f"{nm}: — ({sub}·{last_txt})" if sub else f"{nm}: — ({last_txt})")
                        else:
                            lines.append(f"{nm}: — ({sub})" if sub else f"{nm}: —")
                    if len(devices) > 3:
                        lines.append(tr("tray.more_devices", lang, count=len(devices)))
                    next_title = "\n".join(lines)[:124]

                if next_title != self._last_tray_title:
                    if tray.set_title(next_title):
                        self._last_tray_title = next_title

                # 若悬停浮层当前处于显示状态，实时同步最新电量与充电状态
                popup = getattr(self, "tray_hover_popup", None)
                if popup is not None:
                    popup.sync_if_visible(lambda: self._tray_hover_rows_from_snapshot(devices, held_mouse_percents))
            except Exception:
                pass

    def _build_tray_menu_entries(self) -> list[TrayMenuEntry]:
        """构建托盘与任务栏电量条共用的三组有序右键菜单（原生分割线分组、动态双语、正式版隐藏测试项）。"""
        entries: list[TrayMenuEntry] = [
            # 第一组：窗口与桌面常显入口
            TrayMenuEntry(lambda: tr("menu.open", self._effective_language(), app=APP_NAME), action=self.show_main_window, default=True),
            TrayMenuEntry(
                lambda: tr("menu.floating", self._effective_language()),
                action=self.toggle_floating_widget,
                checked=self._is_floating_enabled,
            ),
            TrayMenuEntry(
                lambda: tr("menu.taskbar_strip", self._effective_language()),
                action=self.toggle_taskbar_strip,
                checked=self._is_taskbar_strip_enabled,
            ),
            TrayMenuEntry(separator=True),
            # 第二组：常用操作与工具
            TrayMenuEntry(lambda: tr("menu.refresh", self._effective_language()), action=self.refresh_now),
            TrayMenuEntry(lambda: tr("menu.settings", self._effective_language()), action=lambda: self.open_settings_window("general")),
            TrayMenuEntry(
                lambda: tr("menu.check_update", self._effective_language()),
                action=lambda: (self.open_settings_window("about"), self.check_updates(silent=False)),
            ),
            TrayMenuEntry(
                lambda: tr("menu.export_diag", self._effective_language()),
                action=lambda: threading.Thread(target=self.export_diagnostics, daemon=True).start(),
            ),
        ]
        if self._is_test_alert_allowed():
            entries.append(TrayMenuEntry(lambda: tr("menu.test_alert", self._effective_language()), action=self.test_low_battery))
        entries.extend([
            TrayMenuEntry(separator=True),
            # 第三组：退出
            TrayMenuEntry(lambda: tr("menu.quit", self._effective_language(), app=APP_NAME), action=self.quit_app),
        ])
        return entries

    def _start_tray(self) -> None:
        """幂等启动原生 Win32 动态电池托盘图标（避免重复创建，并与主窗口生命周期解耦）。"""
        with self._tray_lock:
            if self._tray is not None and self._tray.get_health_snapshot().get("running"):
                if not bool(getattr(self.cfg, "taskbar_strip_enabled", False)):
                    self._tray.ensure_visible()
                return
            entries = self._build_tray_menu_entries()
            tray = TrayIconController(
                name=APP_TRAY_NAME,
                initial_icon=draw_battery_icon(
                    size=get_tray_icon_pixel_size(),
                    percent=None,
                    charging=False,
                    connected=False,
                    light_bg=detect_windows_light_taskbar(),
                    style=normalize_tray_icon_style(getattr(self.cfg, "tray_icon_style", "horizontal")),
                ),
                title="" if self.cfg.tray_hover_popup_enabled else APP_NAME,
                menu_entries=entries,
                on_left_click=self.show_main_window,
                on_hover_move=self._on_tray_hover_move,
                on_interaction_start=lambda: self._hide_tray_hover_popup(instant=True),
                on_environment_change=self._on_tray_environment_change,
                on_system_message=self._on_tray_system_message,
                on_session_ending=self.request_shutdown_exit,
                suppressed=bool(getattr(self.cfg, "taskbar_strip_enabled", False)),
            )
            self._tray = tray
        tray.start(wait_timeout=1.5)

    def _on_tray_hover_move(
        self, cursor_pos: tuple[int, int], icon_rect: Optional[tuple[int, int, int, int]]
    ) -> None:
        """托盘悬停回调：静默纯托盘冷启动时按需初始化轻量 WinForms 宿主，不阻塞开机冷启动。"""
        if self._quitting or is_os_shutting_down() or not self.cfg.tray_hover_popup_enabled:
            return
        if self._get_alive_native_host(ensure=False) is None:
            self._get_alive_native_host(ensure=True)
        self.tray_hover_popup.on_tray_hover_move(cursor_pos, icon_rect)

    def run_startup_update_cleanup(self, *, min_age_sec: float = 12.0) -> dict[str, Any]:
        """新版启动自愈扫尾：安全清理上次异常中断遗留的回滚目录、临时更新目录与旧版遗留项。"""
        if self._quitting or self._stop_event.is_set():
            return {}
        summary = cleanup_stale_update_artifacts(
            app_dir=APP_DIR if IS_FROZEN else None,
            min_age_sec=min_age_sec,
        )
        if IS_FROZEN:
            if not is_prerelease_version(APP_VERSION):
                try:
                    migrate_legacy_autostart(self.cfg.start_minimized_to_tray)
                except Exception:
                    pass
            try:
                cleanup_legacy_shortcuts()
            except Exception:
                pass
            try:
                cur_exe = Path(sys.executable).resolve()
                legacy_exe = cur_exe.with_name(LEGACY_EXE_NAME)
                if legacy_exe != cur_exe and legacy_exe.is_file():
                    legacy_exe.unlink()
            except OSError:
                pass
        return summary

    def _schedule_startup_update_cleanup(self, delay_sec: float = 10.0) -> None:
        if self._quitting or self._stop_event.is_set():
            return
        tmr = threading.Timer(max(0.5, float(delay_sec)), self.run_startup_update_cleanup)
        tmr.daemon = True
        self._startup_cleanup_timer = tmr
        tmr.start()

    def _start_background_services_once(self) -> None:
        """保证托盘、任务栏条、轮询、唤醒监听、单实例唤出监听与热插拔监听仅启动一次，且绝不等待 WebView2 或首次扫描。"""
        with self._bg_lock:
            if self._bg_started:
                return
            self._bg_started = True
        self._hook_os_session_ending(force_clr=False)

        # 1. 原生 Win32 托盘最先启动（零 CLR/WebView2 依赖，毫秒级可见）
        t_tray0 = time.perf_counter()
        self._start_tray()
        self._profiler.mark(
            "tray_visible",
            dur_ms=(time.perf_counter() - t_tray0) * 1000.0,
            extra={"suppressed_by_strip": bool(getattr(self.cfg, "taskbar_strip_enabled", False))},
        )

        # 2. 立即拉起后台异步扫描与系统监听线程（首次 HID/蓝牙/XInput 扫描完全异步，绝不阻塞启动）
        with self._tray_lock:
            self._startup_scan_pending = True
        threading.Thread(target=self._poll_loop, name="BattDock-Poll", daemon=True).start()
        threading.Thread(target=self._wakeup_watch_loop, name="BattDock-Wakeup", daemon=True).start()
        threading.Thread(target=self._show_event_loop, name="BattDock-ShowEvent", daemon=True).start()
        threading.Thread(target=self._device_change_watch_loop, name="BattDock-DevChange", daemon=True).start()

        # 3. 静默自启期同步启动零 WebView2 的轻量 WinForms 隐藏宿主并秒显任务栏电量条/悬浮窗；
        #    前台直接启动模式则推迟至 _on_window_loaded 复用主 BrowserForm 单一 WinForms STA 线程，
        #    彻底消除双 WinForms STA 线程并发初始化竞争。
        strip_enabled = bool(getattr(self.cfg, "taskbar_strip_enabled", False))
        float_enabled = bool(get_floating_config(self.cfg).enabled)
        if strip_enabled or float_enabled:
            if self.start_hidden:
                self._init_native_overlays_once(use_hidden_host=True)
        else:
            self._profiler.mark("taskbar_strip_visible", dur_ms=0.0, note="disabled")

        self._schedule_startup_update_cleanup(10.0)
        if self.cfg.auto_check_updates:
            upd_tmr = threading.Timer(12.0, lambda: self.check_updates(silent=True))
            upd_tmr.daemon = True
            self._auto_update_timer = upd_tmr
            upd_tmr.start()

    def _init_native_overlays_once(self, *, use_hidden_host: bool) -> None:
        """按需初始化任务栏电量条与桌面悬浮窗（静默自启用轻量隐藏宿主；前台启动复用主窗口单 STA 线程）。"""
        strip_enabled = bool(getattr(self.cfg, "taskbar_strip_enabled", False))
        float_enabled = bool(get_floating_config(self.cfg).enabled)
        if not (strip_enabled or float_enabled):
            return
        t_strip0 = time.perf_counter()
        if use_hidden_host:
            self._ensure_winforms_host()
        if float_enabled:
            self._sync_floating_widget()
        if strip_enabled:
            self._sync_taskbar_strip()
            self._profiler.mark(
                "taskbar_strip_visible",
                dur_ms=(time.perf_counter() - t_strip0) * 1000.0,
            )
        else:
            self._profiler.mark("taskbar_strip_visible", dur_ms=0.0, note="disabled")

    def _on_window_loaded(self) -> None:
        t_wv_start = getattr(self, "_webview_init_start_perf", 0.0)
        wv_dur = (time.perf_counter() - t_wv_start) * 1000.0 if t_wv_start > 0 else None
        self._profiler.mark("webview2_window_created", dur_ms=wv_dur)
        self._hook_os_session_ending(force_clr=True)
        if self.window is not None:
            self._setup_main_window_visuals(self.window)
        self._start_background_services_once()
        # 前台直接启动模式：此时主 BrowserForm 的 WinForms STA 线程已就绪，直接复用单 STA 线程拉起任务栏条与悬浮窗
        if not self.start_hidden:
            self._init_native_overlays_once(use_hidden_host=False)
        if self.start_hidden and not self._allow_show:
            self._schedule_background_memory_trim(BACKGROUND_TRIM_DELAY_SEC)

    def _show_event_loop(self) -> None:
        if sys.platform != "win32":
            return
        self._active_bg_threads.add("show_event")
        k32 = ctypes.windll.kernel32
        ev_new = k32.CreateEventW(None, False, False, SHOW_EVENT_NAME)
        ev_old = k32.CreateEventW(None, False, False, LEGACY_SHOW_EVENT_NAME)
        handles = [h for h in (ev_new, ev_old) if h]
        if not handles:
            self._active_bg_threads.discard("show_event")
            return
        arr = (wintypes.HANDLE * len(handles))(*handles)
        try:
            while not self._stop_event.is_set():
                res = k32.WaitForMultipleObjects(len(handles), arr, False, 500)
                if 0 <= res < len(handles):
                    self.show_main_window()
        finally:
            for h in handles:
                k32.CloseHandle(wintypes.HANDLE(h))
            self._active_bg_threads.discard("show_event")

    def _launch_webview_main_loop(self, *, start_hidden: bool = False) -> None:
        """按需加载 pywebview/WebView2 并运行主窗口事件循环。"""
        self._webview_init_start_perf = time.perf_counter()
        self._profiler.mark("webview2_init_start")
        _install_flicker_free_patch()
        self._hook_os_session_ending(force_clr=True)
        ico_path = ensure_app_ico()
        log_x, log_y, log_w, log_h = self._compute_main_initial_logical_bounds()
        self._webview_loop_started = True
        self.window = webview.create_window(
            title=WINDOW_TITLE,
            url=UI_MAIN_HTML.as_uri(),
            width=log_w,
            height=log_h,
            x=log_x,
            y=log_y,
            min_size=(580, 380),
            frameless=True,
            easy_drag=False,
            shadow=is_windows_11(),
            transparent=False,
            background_color=self._theme_bg_hex(),
            hidden=start_hidden,
            on_top=self.cfg.topmost,
            resizable=True,
            js_api=_JsApi(self, "main"),
        )
        self._attach_main_window_events(self.window, is_recreate=False)
        # 正式版与测试版隔离 WebView2 用户数据目录（webview2_data vs webview2_data_test），
        # 共享 config.json 与 battery_history.json 的同时彻底杜绝跨渠道无感替换时的缓存目录锁冲突。
        wv_storage_path = resolve_webview2_storage_dir()
        wv_storage: Optional[str] = str(wv_storage_path)
        try:
            wv_storage_path.mkdir(parents=True, exist_ok=True)
        except Exception:
            wv_storage = None
        start_kwargs: dict[str, Any] = {
            "func": self._on_window_loaded,
            "gui": "edgechromium",
            "icon": ico_path,
            "debug": False,
        }
        if wv_storage:
            start_kwargs["private_mode"] = False
            start_kwargs["storage_path"] = wv_storage
        webview.start(**start_kwargs)

    def run(self) -> None:
        try:
            # 无论静默自启还是前台启动，先立刻显示托盘/任务栏条并启动后台异步设备扫描，绝不等待 WebView2
            self._start_background_services_once()
            if self.start_hidden:
                self._profiler.mark(
                    "webview2_init",
                    dur_ms=0.0,
                    note="deferred_until_first_open",
                    extra={"deferred": True},
                )
                self._profiler.flush_summary_if_enabled()
                self._deferred_ui_waiting = True
                try:
                    while not self._stop_event.is_set() and not self._quitting and not is_os_shutting_down():
                        if self._main_ui_request_event.wait(timeout=0.25):
                            break
                finally:
                    self._deferred_ui_waiting = False
                if self._stop_event.is_set() or self._quitting or is_os_shutting_down():
                    return
                # 用户首次打开主窗口：此时才真正加载并初始化 WebView2
                self._allow_show = True
                self._launch_webview_main_loop(start_hidden=False)
            else:
                self._first_open_request_perf = time.perf_counter()
                self._profiler.mark("main_window_open_requested")
                self._launch_webview_main_loop(start_hidden=False)
        finally:
            if not is_os_shutting_down():
                self.quit_app()


class _JsApi:
    """暴露给前端主窗口与设置窗口的统一安全 API 桥。"""

    def __init__(self, app: MouseBatteryApp, target: str) -> None:
        self._app = app
        self._target = target

    def get_initial_state(self) -> dict[str, Any]:
        return self._app._build_state_dict()

    def ui_ready(self) -> None:
        self._app.on_ui_ready(self._target)

    def begin_drag(self, sx: int, sy: int) -> None:
        self._app.begin_drag(self._target, sx, sy)

    def drag_move(self, sx: int, sy: int) -> None:
        self._app.drag_move(self._target, sx, sy)

    def end_drag(self) -> None:
        self._app.end_drag(self._target)

    def minimize_window(self) -> None:
        self._app.minimize_window(self._target)

    def toggle_maximize(self) -> None:
        self._app.toggle_maximize(self._target)

    def close_window(self) -> None:
        self._app.close_main_window()

    def open_settings(self, section: str = "general") -> None:
        self._app.open_settings_window(section or "general")

    def set_active_view(self, view: str = "main", section: str = "general") -> None:
        self._app.set_active_view(view or "main", section or "general")

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        return self._app.update_settings(patch)

    def update_device_pref(self, device_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        return self._app.update_device_pref(device_id, updates)

    def choose_device_icon_file(self, device_id: str) -> dict[str, Any]:
        return self._app.choose_device_icon_file(device_id)

    def get_supported_devices_catalog(self) -> list[dict[str, Any]]:
        return self._app.get_supported_devices_catalog()

    def reorder_devices(self, device_ids: list[str]) -> dict[str, Any]:
        return self._app.reorder_devices(device_ids)

    def move_device_order(self, device_id: str, direction: int) -> dict[str, Any]:
        return self._app.move_device_order(device_id, direction)

    def pin_device_to_top(self, device_id: str) -> dict[str, Any]:
        return self._app.pin_device_to_top(device_id)

    def get_device_battery_history(self, device_id: str, range_hours: int = 24) -> dict[str, Any]:
        return self._app.get_device_battery_history(device_id, range_hours)

    def get_devices_battery_history_batch(self, device_ids: list[str]) -> dict[str, dict[str, dict[str, Any]]]:
        return self._app.get_devices_battery_history_batch(device_ids)

    def scan_manual_candidates(self) -> dict[str, Any]:
        return self._app.scan_manual_candidates()

    def clear_manual_probe_result(self) -> dict[str, Any]:
        return self._app.clear_manual_probe_result()

    def probe_manual_device(
        self,
        candidate: dict[str, Any],
        kind: str = "other",
        custom_name: str = "",
        commit_if_no_battery: bool = False,
    ) -> dict[str, Any]:
        return self._app.probe_manual_device(candidate, kind, custom_name, commit_if_no_battery)

    def remove_manual_device(self, rule_id: str) -> dict[str, Any]:
        return self._app.remove_manual_device(rule_id)

    def copy_device_fingerprint(self, fingerprint_text: str) -> dict[str, Any]:
        return self._app.copy_device_fingerprint(fingerprint_text)

    def refresh_now(self) -> None:
        self._app.refresh_now()

    def test_low_battery(self) -> None:
        self._app.test_low_battery()

    def preview_sound(self, sound_name: str = "default") -> None:
        self._app.preview_sound(sound_name)

    def copy_diagnostics(self) -> dict[str, Any]:
        return self._app.copy_diagnostics()

    def export_diagnostics(self) -> dict[str, Any]:
        return self._app.export_diagnostics()

    def read_doc_file(self, doc_name: str) -> dict[str, Any]:
        return self._app.read_doc_file(doc_name)

    def open_project_folder(self) -> None:
        self._app.open_project_folder()

    def open_external_url(self, url: str) -> bool:
        return self._app.open_external_url(url)

    def check_updates(self, silent: bool = False) -> dict[str, Any]:
        return self._app.check_updates(silent=bool(silent))

    def dismiss_update_notice(self) -> dict[str, Any]:
        return self._app.dismiss_update_notice()

    def download_and_install_update(self) -> dict[str, Any]:
        return self._app.download_and_install_update()

    def cancel_update_download(self) -> None:
        self._app.cancel_update_download()

    def quit_app(self) -> None:
        self._app.quit_app()


def _get_window_text(hwnd: int) -> str:
    """获取指定 HWND 的 Win32 窗口标题文本。"""
    if sys.platform != "win32" or not hwnd:
        return ""
    try:
        user32 = ctypes.windll.user32
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        buf = ctypes.create_unicode_buffer(512)
        length = int(user32.GetWindowTextW(wintypes.HWND(hwnd), buf, 512) or 0)
        return str(buf.value[:length]) if length > 0 else ""
    except Exception:
        return ""


def _get_process_image_basename(pid: int) -> str:
    """获取指定 PID 的进程可执行文件名（小写）；无法获取时返回空字符串。"""
    if sys.platform != "win32" or not pid:
        return ""
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    k32 = ctypes.windll.kernel32
    hproc = None
    try:
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        k32.QueryFullProcessImageNameW.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL
        hproc = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, wintypes.DWORD(pid))
        if not hproc:
            return ""
        size = wintypes.DWORD(520)
        buf = ctypes.create_unicode_buffer(520)
        if k32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value[: size.value]).lower()
    except Exception:
        pass
    finally:
        if hproc:
            try:
                k32.CloseHandle(hproc)
            except Exception:
                pass
    return ""


_INTERNAL_MESSAGE_WINDOW_CLASS_PREFIXES = (
    "BattDockTray_",
    "BattDockDevChange_",
)


def _is_internal_message_window_class(cls_name: str) -> bool:
    """判定窗口类名是否为 BattDock 内部隐藏消息窗口（托盘/热插拔监听），绝不可误认作主窗口。"""
    text = str(cls_name or "")
    if not text:
        return False
    return any(text.startswith(prefix) for prefix in _INTERNAL_MESSAGE_WINDOW_CLASS_PREFIXES)


def resolve_webview2_storage_dir(
    data_dir: Optional[Path] = None,
    version: Optional[str] = None,
) -> Path:
    """按正式版/测试版隔离 WebView2 用户数据目录，避免无感替换交接时争抢同一缓存锁。"""
    base = Path(DATA_DIR) if data_dir is None else Path(data_dir)
    ver = APP_VERSION if version is None else str(version)
    folder = "webview2_data_test" if is_prerelease_version(ver) else "webview2_data"
    return base / folder


def _find_own_window_hwnd_by_title(title: str) -> int:
    """仅枚举当前进程顶层 WinForms 窗口查找指定标题句柄，严格排除外部同名窗口及内部隐藏消息窗。"""
    if sys.platform != "win32" or not title:
        return 0
    try:
        user32 = ctypes.windll.user32
        enum_cb_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        try:
            user32.EnumWindows.argtypes = [enum_cb_type, wintypes.LPARAM]
            user32.EnumWindows.restype = wintypes.BOOL
        except Exception:
            pass
        found = 0
        cur_pid = os.getpid()

        def _cb(hwnd, _lp):
            nonlocal found
            hw = int(hwnd or 0)
            if not hw:
                return True
            if not is_own_process_window(hw, expected_pid=cur_pid):
                return True
            cls_name = get_window_class_name(hw)
            if _is_internal_message_window_class(cls_name):
                return True
            if cls_name and not cls_name.startswith("WindowsForms10."):
                return True
            if _get_window_text(hw) == title:
                found = hw
                return False
            return True

        cb = enum_cb_type(_cb)
        user32.EnumWindows(cb, 0)
        return found
    except Exception:
        return 0


def _find_existing_app_window_for_activation(titles: tuple[str, ...] = (WINDOW_TITLE, "外设电量")) -> int:
    """在单实例事件不可用时通过 EnumWindows 精准查找已运行的 BattDock 主窗口，绝不误激活外部同名窗或托盘消息窗。"""
    if sys.platform != "win32" or not titles:
        return 0
    try:
        user32 = ctypes.windll.user32
        enum_cb_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        try:
            user32.EnumWindows.argtypes = [enum_cb_type, wintypes.LPARAM]
            user32.EnumWindows.restype = wintypes.BOOL
            user32.IsWindow.argtypes = [wintypes.HWND]
            user32.IsWindow.restype = wintypes.BOOL
        except Exception:
            pass
        found = 0
        cur_pid = os.getpid()
        allowed_exes = {APP_EXE_NAME.lower(), LEGACY_EXE_NAME.lower()}
        python_exes = {"python.exe", "pythonw.exe", "py.exe"}

        def _cb(hwnd, _lp):
            nonlocal found
            hw = int(hwnd or 0)
            if not hw or not user32.IsWindow(wintypes.HWND(hw)):
                return True
            cls_name = get_window_class_name(hw)
            if cls_name in EXCLUDED_EXTERNAL_WINDOW_CLASSES or _is_internal_message_window_class(cls_name):
                return True
            pid = get_window_process_id(hw)
            if not pid or pid == cur_pid:
                return True
            if _get_window_text(hw) not in titles:
                return True
            exe_name = _get_process_image_basename(pid)
            if exe_name:
                if exe_name in allowed_exes:
                    if cls_name and not cls_name.startswith("WindowsForms10."):
                        return True
                    found = hw
                    return False
                if exe_name in python_exes and cls_name.startswith("WindowsForms10."):
                    found = hw
                    return False
                return True
            if cls_name.startswith("WindowsForms10."):
                found = hw
                return False
            return True

        cb = enum_cb_type(_cb)
        user32.EnumWindows(cb, 0)
        return found
    except Exception:
        return 0


def normalize_instance_path(path: str) -> str:
    """规范化实例可执行文件/脚本路径，统一大小写与绝对路径以便精确比对。"""
    raw = str(path or "").strip()
    if not raw:
        return ""
    return os.path.normcase(os.path.abspath(raw))


def _current_instance_exe_path() -> str:
    if IS_FROZEN:
        return normalize_instance_path(sys.executable)
    return normalize_instance_path(str(APP_SCRIPT))


def should_takeover_running_instance(
    *,
    current_version: str,
    current_exe_path: str,
    current_is_test: bool,
    peer_info: Optional[dict[str, Any]],
    force_replace: bool = False,
    ipc_status: str = "ok",
) -> tuple[bool, str]:
    """判定是否触发跨渠道/异版本无缝接管（纯函数，严格守住同版本同路径绝不重启红线）。"""
    if force_replace:
        return (True, "force_replace")

    if isinstance(peer_info, dict) and peer_info.get("pid"):
        cur_ver = str(current_version or "").strip()
        peer_ver = str(peer_info.get("version") or "").strip()
        same_version = bool(cur_ver and peer_ver and cur_ver == peer_ver)
        cur_norm = normalize_instance_path(current_exe_path)
        peer_norm = normalize_instance_path(str(peer_info.get("exe_path") or ""))
        same_path = bool(cur_norm and peer_norm and cur_norm == peer_norm)
        peer_is_test = bool(peer_info.get("is_test")) or is_prerelease_version(peer_ver)

        if same_version and same_path:
            return (False, "same_instance")
        if current_is_test:
            return (True, "test_takeover")
        if peer_is_test or not same_version:
            return (True, "release_takeover")
        return (False, "same_release_version")

    # 旧版实例不支持新 IPC 协议（如运行中的 v3.2.0）：仅在确认协议不支持且属于异版本/测试版接管场景时走安全兜底
    if ipc_status == "not_supported":
        if current_is_test:
            return (True, "legacy_test_takeover")
        return (True, "legacy_release_takeover")
    return (False, "ipc_unavailable")


class _OVERLAPPED(ctypes.Structure):
    _fields_ = [
        ("Internal", ctypes.c_size_t),
        ("InternalHigh", ctypes.c_size_t),
        ("Offset", wintypes.DWORD),
        ("OffsetHigh", wintypes.DWORD),
        ("hEvent", wintypes.HANDLE),
    ]


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


class _SingleInstanceIpcServer:
    """基于原生 Win32 Named Pipe 的单实例握手与优雅退出服务（支持 INFO / SHOW / QUIT）。"""

    def __init__(
        self,
        *,
        pipe_name: str = IPC_PIPE_NAME,
        get_info: Optional[Callable[[], dict[str, Any]]] = None,
        on_show: Optional[Callable[[], Any]] = None,
        on_quit: Optional[Callable[[], Any]] = None,
    ) -> None:
        self._pipe_name = str(pipe_name or IPC_PIPE_NAME)
        self._get_info = get_info or self._default_info
        self._on_show = on_show
        self._on_quit = on_quit
        self._lock = threading.Lock()
        self._stop_flag = threading.Event()
        self._stop_ev: int = 0
        self._thread: Optional[threading.Thread] = None

    @staticmethod
    def _default_info() -> dict[str, Any]:
        return {
            "version": APP_VERSION,
            "exe_path": _current_instance_exe_path(),
            "pid": os.getpid(),
            "is_test": is_prerelease_version(APP_VERSION),
        }

    def bind_handlers(
        self,
        *,
        on_show: Optional[Callable[[], Any]] = None,
        on_quit: Optional[Callable[[], Any]] = None,
    ) -> None:
        with self._lock:
            if on_show is not None:
                self._on_show = on_show
            if on_quit is not None:
                self._on_quit = on_quit

    def handle_request_payload(self, payload: dict[str, Any]) -> tuple[dict[str, Any], Optional[Callable[[], Any]]]:
        """解析单实例 IPC 指令并返回响应 JSON 及需在响应写回后异步触发的回调。"""
        cmd = str((payload or {}).get("cmd") or "").strip().upper()
        info = self._get_info()
        pid = int(info.get("pid") or os.getpid())
        with self._lock:
            show_cb = self._on_show
            quit_cb = self._on_quit
        if cmd == "INFO":
            return (
                {
                    "ok": True,
                    "ack": "INFO",
                    "version": str(info.get("version") or APP_VERSION),
                    "exe_path": normalize_instance_path(str(info.get("exe_path") or "")),
                    "pid": pid,
                    "is_test": bool(info.get("is_test")),
                },
                None,
            )
        if cmd == "SHOW":
            return ({"ok": True, "ack": "SHOW", "pid": pid}, show_cb)
        if cmd == "QUIT":
            return ({"ok": True, "ack": "QUIT", "pid": pid}, quit_cb)
        return ({"ok": False, "ack": "UNKNOWN", "pid": pid}, None)

    def start(self) -> None:
        if sys.platform != "win32":
            return
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_flag.clear()
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
            k32.CreateEventW.restype = wintypes.HANDLE
            self._stop_ev = int(k32.CreateEventW(None, True, False, None) or 0)
            t = threading.Thread(target=self._serve_loop, name="BattDock-IPC", daemon=True)
            self._thread = t
            t.start()

    def stop(self) -> None:
        self._stop_flag.set()
        with self._lock:
            ev = self._stop_ev
            self._stop_ev = 0
        if ev and sys.platform == "win32":
            try:
                k32 = ctypes.WinDLL("kernel32", use_last_error=True)
                k32.SetEvent.argtypes = [wintypes.HANDLE]
                k32.SetEvent.restype = wintypes.BOOL
                k32.CloseHandle.argtypes = [wintypes.HANDLE]
                k32.CloseHandle.restype = wintypes.BOOL
                k32.SetEvent(wintypes.HANDLE(ev))
                k32.CloseHandle(wintypes.HANDLE(ev))
            except Exception:
                pass

    def _serve_loop(self) -> None:
        if sys.platform != "win32":
            return
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        PIPE_ACCESS_DUPLEX = 0x00000003
        FILE_FLAG_OVERLAPPED = 0x40000000
        PIPE_TYPE_MESSAGE = 0x00000004
        PIPE_READMODE_MESSAGE = 0x00000002
        PIPE_WAIT = 0x00000000
        PIPE_UNLIMITED_INSTANCES = 255
        INVALID_HANDLE = ctypes.c_void_p(-1).value
        ERROR_PIPE_CONNECTED = 535
        ERROR_IO_PENDING = 997
        WAIT_OBJECT_0 = 0x00000000

        k32.CreateNamedPipeW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
            wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        ]
        k32.CreateNamedPipeW.restype = wintypes.HANDLE
        k32.ConnectNamedPipe.argtypes = [wintypes.HANDLE, ctypes.POINTER(_OVERLAPPED)]
        k32.ConnectNamedPipe.restype = wintypes.BOOL
        k32.ReadFile.argtypes = [
            wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(_OVERLAPPED),
        ]
        k32.ReadFile.restype = wintypes.BOOL
        k32.WriteFile.argtypes = [
            wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(_OVERLAPPED),
        ]
        k32.WriteFile.restype = wintypes.BOOL
        k32.GetOverlappedResult.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(_OVERLAPPED), ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
        ]
        k32.GetOverlappedResult.restype = wintypes.BOOL
        k32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(_OVERLAPPED)]
        k32.CancelIoEx.restype = wintypes.BOOL
        k32.FlushFileBuffers.argtypes = [wintypes.HANDLE]
        k32.FlushFileBuffers.restype = wintypes.BOOL
        k32.DisconnectNamedPipe.argtypes = [wintypes.HANDLE]
        k32.DisconnectNamedPipe.restype = wintypes.BOOL
        k32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        k32.CreateEventW.restype = wintypes.HANDLE
        k32.ResetEvent.argtypes = [wintypes.HANDLE]
        k32.ResetEvent.restype = wintypes.BOOL
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL
        k32.WaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD]
        k32.WaitForMultipleObjects.restype = wintypes.DWORD
        k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k32.WaitForSingleObject.restype = wintypes.DWORD

        io_ev = k32.CreateEventW(None, True, False, None)
        if not io_ev:
            return
        pipe = None
        try:
            while not self._stop_flag.is_set():
                if not pipe or int(pipe) == INVALID_HANDLE:
                    pipe = k32.CreateNamedPipeW(
                        self._pipe_name,
                        PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED,
                        PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_WAIT,
                        PIPE_UNLIMITED_INSTANCES,
                        4096,
                        4096,
                        1000,
                        None,
                    )
                    if not pipe or int(pipe) == INVALID_HANDLE:
                        pipe = None
                        time.sleep(0.15)
                        continue
                post_action: Optional[Callable[[], Any]] = None
                try:
                    k32.ResetEvent(io_ev)
                    ov = _OVERLAPPED()
                    ov.hEvent = io_ev
                    connected = bool(k32.ConnectNamedPipe(pipe, ctypes.byref(ov)))
                    if not connected:
                        err = ctypes.get_last_error()
                        if err == ERROR_PIPE_CONNECTED:
                            connected = True
                        elif err == ERROR_IO_PENDING:
                            with self._lock:
                                stop_ev = self._stop_ev
                            if not stop_ev:
                                k32.CancelIoEx(pipe, ctypes.byref(ov))
                                break
                            handles = (wintypes.HANDLE * 2)(io_ev, wintypes.HANDLE(stop_ev))
                            while not self._stop_flag.is_set():
                                wait_res = k32.WaitForMultipleObjects(2, handles, False, 400)
                                if wait_res == WAIT_OBJECT_0:
                                    dummy = wintypes.DWORD(0)
                                    connected = bool(k32.GetOverlappedResult(pipe, ctypes.byref(ov), ctypes.byref(dummy), False))
                                    break
                                if wait_res == WAIT_OBJECT_0 + 1:
                                    k32.CancelIoEx(pipe, ctypes.byref(ov))
                                    connected = False
                                    break
                            else:
                                k32.CancelIoEx(pipe, ctypes.byref(ov))
                                connected = False
                    if not connected or self._stop_flag.is_set():
                        continue

                    # 读取请求 JSON（超时 500ms，防异常对端阻塞）
                    buf = ctypes.create_string_buffer(4096)
                    read_n = wintypes.DWORD(0)
                    k32.ResetEvent(io_ev)
                    ov_r = _OVERLAPPED()
                    ov_r.hEvent = io_ev
                    ok_r = bool(k32.ReadFile(pipe, buf, 4096, ctypes.byref(read_n), ctypes.byref(ov_r)))
                    if not ok_r:
                        err = ctypes.get_last_error()
                        if err == ERROR_IO_PENDING:
                            wait_r = k32.WaitForSingleObject(io_ev, 500)
                            if wait_r == WAIT_OBJECT_0:
                                ok_r = bool(k32.GetOverlappedResult(pipe, ctypes.byref(ov_r), ctypes.byref(read_n), False))
                            else:
                                k32.CancelIoEx(pipe, ctypes.byref(ov_r))
                    if not ok_r or read_n.value <= 0:
                        continue
                    try:
                        req = json.loads(buf.raw[: read_n.value].decode("utf-8", errors="ignore"))
                    except Exception:
                        req = {}
                    resp, post_action = self.handle_request_payload(req if isinstance(req, dict) else {})
                    out_bytes = json.dumps(resp, ensure_ascii=False).encode("utf-8")
                    written = wintypes.DWORD(0)
                    k32.ResetEvent(io_ev)
                    ov_w = _OVERLAPPED()
                    ov_w.hEvent = io_ev
                    ok_w = bool(k32.WriteFile(pipe, out_bytes, len(out_bytes), ctypes.byref(written), ctypes.byref(ov_w)))
                    if not ok_w and ctypes.get_last_error() == ERROR_IO_PENDING:
                        if k32.WaitForSingleObject(io_ev, 500) == WAIT_OBJECT_0:
                            k32.GetOverlappedResult(pipe, ctypes.byref(ov_w), ctypes.byref(written), False)
                        else:
                            k32.CancelIoEx(pipe, ctypes.byref(ov_w))
                    k32.FlushFileBuffers(pipe)
                except Exception:
                    try:
                        k32.CloseHandle(pipe)
                    except Exception:
                        pass
                    pipe = None
                finally:
                    if pipe:
                        try:
                            k32.DisconnectNamedPipe(pipe)
                        except Exception:
                            pass
                if post_action is not None:
                    cb_to_run = post_action

                    def _run_cb(fn: Callable[[], Any] = cb_to_run) -> None:
                        try:
                            fn()
                        except Exception:
                            pass

                    threading.Thread(target=_run_cb, name="BattDock-IPCAction", daemon=True).start()
        finally:
            if pipe:
                try:
                    k32.DisconnectNamedPipe(pipe)
                except Exception:
                    pass
                try:
                    k32.CloseHandle(pipe)
                except Exception:
                    pass
            try:
                k32.CloseHandle(io_ev)
            except Exception:
                pass


def _send_ipc_command(
    cmd: str,
    *,
    timeout_ms: int = 500,
    pipe_name: str = IPC_PIPE_NAME,
) -> tuple[Optional[dict[str, Any]], str]:
    """通过 Win32 CallNamedPipeW 向运行中实例发送单实例 IPC 指令并返回 (响应字典, 状态码)。"""
    if sys.platform != "win32":
        return (None, "unsupported_os")
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CallNamedPipeW.argtypes = [
        wintypes.LPCWSTR, wintypes.LPCVOID, wintypes.DWORD,
        wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.DWORD,
    ]
    k32.CallNamedPipeW.restype = wintypes.BOOL
    k32.WaitNamedPipeW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
    k32.WaitNamedPipeW.restype = wintypes.BOOL
    in_bytes = json.dumps({"cmd": str(cmd).upper()}, ensure_ascii=False).encode("utf-8")
    out_buf = ctypes.create_string_buffer(4096)
    bytes_read = wintypes.DWORD(0)
    wait_ms = int(max(100, timeout_ms))
    ok = False
    err = 0
    for attempt in range(2):
        ok = bool(
            k32.CallNamedPipeW(
                pipe_name,
                in_bytes,
                len(in_bytes),
                out_buf,
                4096,
                ctypes.byref(bytes_read),
                wait_ms,
            )
        )
        if ok:
            break
        err = ctypes.get_last_error()
        if err == 231 and attempt == 0:  # ERROR_PIPE_BUSY: 等待服务端完成上一请求并重试一次
            k32.WaitNamedPipeW(pipe_name, wait_ms)
            continue
        break
    if not ok:
        if err == 2:  # ERROR_FILE_NOT_FOUND: 旧版无 IPC 管道
            return (None, "not_supported")
        return (None, f"error_{err}")
    try:
        data = json.loads(out_buf.raw[: bytes_read.value].decode("utf-8", errors="ignore"))
        if isinstance(data, dict) and data.get("ack"):
            return (data, "ok")
        return (None, "invalid_payload")
    except Exception:
        return (None, "invalid_json")


def _wait_for_pid_exit(pid: int, timeout_ms: int = 3000) -> bool:
    """使用 Win32 OpenProcess + WaitForSingleObject 等待指定旧进程彻底退出并释放句柄。"""
    target_pid = int(pid or 0)
    if target_pid <= 0 or target_pid == os.getpid():
        return True
    if sys.platform != "win32":
        return True
    SYNCHRONIZE = 0x00100000
    WAIT_OBJECT_0 = 0x00000000
    ERROR_INVALID_PARAMETER = 87
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.WaitForSingleObject.restype = wintypes.DWORD
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    h = k32.OpenProcess(SYNCHRONIZE, False, target_pid)
    if not h:
        return ctypes.get_last_error() == ERROR_INVALID_PARAMETER
    try:
        res = k32.WaitForSingleObject(h, int(max(100, timeout_ms)))
        return res == WAIT_OBJECT_0
    finally:
        k32.CloseHandle(h)


def _find_other_battdock_pids(current_pid: Optional[int] = None) -> list[int]:
    """严格校验进程名为 BattDock.exe 且 PID != 当前进程的其他 BattDock 进程列表。"""
    if sys.platform != "win32":
        return []
    self_pid = os.getpid() if current_pid is None else int(current_pid)
    TH32CS_SNAPPROCESS = 0x00000002
    INVALID_HANDLE = ctypes.c_void_p(-1).value
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    k32.Process32FirstW.restype = wintypes.BOOL
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    k32.Process32NextW.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL

    snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or int(snap) == INVALID_HANDLE:
        return []
    pids: list[int] = []
    target_exe = APP_EXE_NAME.lower()
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if k32.Process32FirstW(snap, ctypes.byref(entry)):
            while True:
                pid = int(entry.th32ProcessID)
                exe_name = str(entry.szExeFile or "").strip().lower()
                if pid > 0 and pid != self_pid and exe_name == target_exe:
                    pids.append(pid)
                if not k32.Process32NextW(snap, ctypes.byref(entry)):
                    break
    finally:
        k32.CloseHandle(snap)
    return pids


def _terminate_legacy_battdock_processes(
    timeout_ms: int = 3000,
    *,
    current_pid: Optional[int] = None,
) -> bool:
    """老版本过渡兜底（兼容无 IPC 的 v3.2.0）：仅对确认为其他 BattDock.exe 的进程执行一次安全结束并等待退出。"""
    if sys.platform != "win32":
        return False
    pids = _find_other_battdock_pids(current_pid=current_pid)
    if not pids:
        return False
    PROCESS_TERMINATE = 0x0001
    SYNCHRONIZE = 0x00100000
    WAIT_OBJECT_0 = 0x00000000
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k32.TerminateProcess.restype = wintypes.BOOL
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.WaitForSingleObject.restype = wintypes.DWORD
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL

    all_exited = True
    for pid in pids:
        h = k32.OpenProcess(PROCESS_TERMINATE | SYNCHRONIZE, False, int(pid))
        if not h:
            continue
        try:
            k32.TerminateProcess(h, 0)
            res = k32.WaitForSingleObject(h, int(max(100, timeout_ms)))
            if res != WAIT_OBJECT_0:
                all_exited = False
        finally:
            k32.CloseHandle(h)
    return all_exited


def _reacquire_mutex_with_retry(
    acquire_fn: Callable[[], Optional[list[int]]],
    *,
    max_wait_sec: float = 0.8,
    interval_sec: float = 0.05,
) -> Optional[list[int]]:
    deadline = time.monotonic() + max(0.05, float(max_wait_sec))
    while True:
        mutexes = acquire_fn()
        if mutexes is not None:
            return mutexes
        if time.monotonic() >= deadline:
            return None
        time.sleep(max(0.01, float(interval_sec)))


def _handle_existing_instance_on_startup(
    *,
    start_hidden: bool,
    force_replace: bool = False,
    current_version: Optional[str] = None,
    current_exe_path: Optional[str] = None,
    current_pid: Optional[int] = None,
    send_ipc_fn: Optional[Callable[[str], tuple[Optional[dict[str, Any]], str]]] = None,
    wait_pid_fn: Optional[Callable[[int, int], bool]] = None,
    terminate_legacy_fn: Optional[Callable[[int], bool]] = None,
    activate_fn: Optional[Callable[[], None]] = None,
    acquire_mutex_fn: Optional[Callable[[], Optional[list[int]]]] = None,
) -> Optional[list[int]]:
    """检测到已有运行中实例时执行 IPC 握手、条件判定、等待旧 PID 退出与老版本兜底接管。

    返回值：
    - None：同版本同路径（已唤醒现有实例）或接管失败，当前进程应立即退出；
    - list[int]：接管成功并重新持有单实例互斥量句柄，当前进程继续启动。
    """
    cur_ver = APP_VERSION if current_version is None else str(current_version)
    cur_exe = _current_instance_exe_path() if current_exe_path is None else normalize_instance_path(current_exe_path)
    cur_pid = os.getpid() if current_pid is None else int(current_pid)
    cur_is_test = is_prerelease_version(cur_ver)

    ipc_call = send_ipc_fn or (lambda cmd: _send_ipc_command(cmd, timeout_ms=500))
    wait_pid = wait_pid_fn or _wait_for_pid_exit
    term_legacy = terminate_legacy_fn or (lambda timeout_ms=3000: _terminate_legacy_battdock_processes(timeout_ms=timeout_ms, current_pid=cur_pid))
    activate = activate_fn or _activate_existing_window
    acquire = acquire_mutex_fn or _acquire_single_instance

    peer_info, ipc_status = ipc_call("INFO")
    if peer_info is None and ipc_status == "not_supported" and send_ipc_fn is None:
        # 避免并发冷启动瞬时管道尚未就绪，短暂重试一次
        time.sleep(0.08)
        peer_info, ipc_status = ipc_call("INFO")

    need_takeover, _reason = should_takeover_running_instance(
        current_version=cur_ver,
        current_exe_path=cur_exe,
        current_is_test=cur_is_test,
        peer_info=peer_info,
        force_replace=force_replace,
        ipc_status=ipc_status,
    )

    if not need_takeover:
        if not start_hidden:
            if isinstance(peer_info, dict) and peer_info.get("ack"):
                resp, st = ipc_call("SHOW")
                if st != "ok" or not resp:
                    activate()
            else:
                activate()
        return None

    # 1) 新协议优雅接管：发 QUIT 并通过 OpenProcess + WaitForSingleObject 等待旧 PID 彻底退出
    if isinstance(peer_info, dict) and peer_info.get("pid"):
        old_pid = int(peer_info.get("pid") or 0)
        if old_pid > 0 and old_pid != cur_pid:
            ipc_call("QUIT")
            exited = bool(wait_pid(old_pid, 3000))
            if exited:
                # 仅在同渠道接管（同用正式目录或同用测试目录）且真实运行环境时，给予旧 WebView2 子进程极短锁释放缓冲
                peer_is_test = bool(peer_info.get("is_test")) or is_prerelease_version(str(peer_info.get("version") or ""))
                if send_ipc_fn is None and peer_is_test == cur_is_test:
                    time.sleep(0.12)
                return _reacquire_mutex_with_retry(acquire)
        return None

    # 2) 老版本过渡兜底（如无 IPC 的 v3.2.0）：仅安全结束确认为其他 BattDock.exe 的进程并等待退出
    if ipc_status == "not_supported" or force_replace:
        if term_legacy(3000):
            return _reacquire_mutex_with_retry(acquire)
    return None


def _activate_existing_window() -> None:
    if sys.platform != "win32":
        return
    k32 = ctypes.windll.kernel32
    for ev_name in (SHOW_EVENT_NAME, LEGACY_SHOW_EVENT_NAME):
        ev = k32.OpenEventW(0x0002, False, ev_name)
        if ev:
            k32.SetEvent(wintypes.HANDLE(ev))
            k32.CloseHandle(wintypes.HANDLE(ev))
            return
    hwnd = _find_existing_app_window_for_activation((WINDOW_TITLE, "外设电量"))
    if hwnd:
        user32 = ctypes.windll.user32
        user32.ShowWindow(wintypes.HWND(hwnd), 9)
        user32.SetForegroundWindow(wintypes.HWND(hwnd))


def _acquire_single_instance() -> Optional[list[int]]:
    """同时获取新旧单实例互斥量，确保 BattDock 与旧版 VGNMouseBattery 绝不同时运行。"""
    if sys.platform != "win32":
        return [1]
    k32 = ctypes.windll.kernel32
    acquired: list[int] = []
    for name in (MUTEX_NAME, LEGACY_MUTEX_NAME):
        m = k32.CreateMutexW(None, False, name)
        if k32.GetLastError() == 183:
            if m:
                k32.CloseHandle(m)
            for h in acquired:
                k32.CloseHandle(h)
            return None
        if m:
            acquired.append(m)
    return acquired


def _schedule_legacy_cleanup() -> None:
    """从旧版 VGNMouseBattery 升级迁移后，延迟清理同目录下的临时旧版桥接程序。"""
    if not IS_FROZEN:
        return
    cur_exe = Path(sys.executable).resolve()
    legacy_exe = cur_exe.with_name(LEGACY_EXE_NAME)
    if legacy_exe == cur_exe or not legacy_exe.is_file():
        return

    def _clean() -> None:
        for _ in range(10):
            try:
                if legacy_exe.exists():
                    legacy_exe.unlink()
                break
            except OSError:
                time.sleep(0.5)

    clean_tmr = threading.Timer(2.0, _clean)
    clean_tmr.daemon = True
    clean_tmr.start()


def main() -> None:
    if PICK_ICON_DIALOG_FLAG in sys.argv[1:]:
        sys.exit(_run_pick_icon_dialog_cli(sys.argv[1:]))
    GLOBAL_STARTUP_PROFILER.set_log_path(DATA_DIR / "startup_timing.log")
    GLOBAL_STARTUP_PROFILER.mark("module_import")
    start_hidden = "--background" in sys.argv
    force_replace = "--replace" in sys.argv
    t_si0 = time.perf_counter()
    mutexes = _acquire_single_instance()
    takeover_triggered = False
    if mutexes is None:
        takeover_triggered = True
        mutexes = _handle_existing_instance_on_startup(
            start_hidden=start_hidden,
            force_replace=force_replace,
        )
        if mutexes is None:
            GLOBAL_STARTUP_PROFILER.mark(
                "single_instance_check",
                dur_ms=(time.perf_counter() - t_si0) * 1000.0,
                note="existing_instance_handled",
            )
            return
    ipc_server = _SingleInstanceIpcServer()
    ipc_server.start()
    GLOBAL_STARTUP_PROFILER.mark(
        "single_instance_check",
        dur_ms=(time.perf_counter() - t_si0) * 1000.0,
        note="takeover" if takeover_triggered else "cold_mutex_only",
    )
    try:
        if IS_FROZEN:
            if not is_prerelease_version(APP_VERSION):
                migrate_legacy_autostart()
            if "--cleanup-legacy-exe" in sys.argv:
                _schedule_legacy_cleanup()
        app = MouseBatteryApp(start_hidden=start_hidden, profiler=GLOBAL_STARTUP_PROFILER)
        app._ipc_server = ipc_server
        ipc_server.bind_handlers(
            on_show=app.show_main_window,
            on_quit=lambda: app.quit_app(fast_shutdown=False),
        )
        app.run()
    finally:
        try:
            ipc_server.stop()
        except Exception:
            pass
        if sys.platform == "win32":
            for h in mutexes:
                ctypes.windll.kernel32.CloseHandle(h)


if __name__ == "__main__":
    main()
