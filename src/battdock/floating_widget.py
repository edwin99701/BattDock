"""原生 WinForms 桌面悬浮窗与提示音播放（零 WebView2 额外开销，Windows 10/11 通用）。"""

from __future__ import annotations

from collections import OrderedDict
import ctypes
from dataclasses import dataclass
from datetime import datetime
import io
import logging
import math
import os
import sys
import threading
import time
from ctypes import wintypes
from typing import Callable, Optional

from PIL import Image, ImageChops, ImageDraw, ImageFont

from .app_config import FloatingWidgetConfig, normalize_tray_icon_style
from .brand import APP_FLOATING_TITLE
from .device_icons import canonical_device_icon_kind, render_custom_or_device_icon_pil
from .providers import DeviceBattery, KIND_EARBUDS, KIND_HEADSET, KIND_KEYBOARD, KIND_MOUSE, KIND_OTHER
from .providers.base import has_effective_charging, has_effective_full, has_retained_battery, is_charging_held
from .providers.device_naming import format_device_subtitle

EDGE_MARGIN = 16
SNAP_THRESHOLD = 14
FLOATING_RADIUS_DIP = 10
FLOATING_MAX_DEVICES = 6
MAX_ICON_CACHE_ENTRIES = 24
MAX_FONT_CACHE_ENTRIES = 16

AUTO_HIDE_EDGE_THRESHOLD_DIP = 12
AUTO_HIDE_PEEK_DIP = 6
AUTO_HIDE_CAPSULE_THICK_DIP = 4
AUTO_HIDE_CAPSULE_LEN_DIP = 30
AUTO_HIDE_COLLAPSE_DELAY_MS = 350
AUTO_HIDE_EXPAND_DELAY_MS = 110
AUTO_HIDE_SLIDE_DURATION_MS = 160

_EDGE_PRIORITY = {"left": 0, "right": 1}

_FONT_FAMILY_CACHE: dict[bool, str] = {}


def resolve_winforms_font_family(*, numeric: bool = False) -> str:
    """选择本机已安装的最佳现代桌面字体（零外部下载，保证 Win10/11 中文清晰无宋体回退）。"""
    cached = _FONT_FAMILY_CACHE.get(numeric)
    if cached:
        return cached
    candidates = (
        ("Segoe UI Variable Text", "Segoe UI", "Microsoft YaHei UI")
        if numeric
        else ("Microsoft YaHei UI", "Segoe UI Variable Text", "Segoe UI")
    )
    chosen = "Microsoft YaHei UI"
    try:
        from System.Drawing.Text import InstalledFontCollection

        installed = {f.Name for f in InstalledFontCollection().Families}
        for name in candidates:
            if name in installed:
                chosen = name
                break
    except Exception:
        chosen = "Microsoft YaHei UI"
    _FONT_FAMILY_CACHE[numeric] = chosen
    return chosen


QUNS_NOT_PRESENT = 1
QUNS_BUSY = 2
QUNS_RUNNING_D3D_FULL_SCREEN = 3
QUNS_PRESENTATION_MODE = 4
QUNS_ACCEPTS_NOTIFICATIONS = 5
QUNS_QUIET_TIME = 6
QUNS_APP = 7

WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
LWA_ALPHA = 0x00000002
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
SWP_NOOWNERZORDER = 0x0200

WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016
WM_NCDESTROY = 0x0082
_SHUTDOWN_SUBCLASS_ID = 0x42445348

_OS_SHUTTING_DOWN = threading.Event()
_SHUTDOWN_TRIGGERED = threading.Event()
_SHUTDOWN_CB_LOCK = threading.Lock()
_SHUTDOWN_CALLBACK: Optional[Callable[[], object]] = None
_SHUTDOWN_SUBCLASS_REFS: dict[int, object] = {}
_HARD_EXIT_HOOK: Optional[Callable[[int], None]] = None


def mark_os_shutting_down(active: bool = True) -> None:
    """标记或重置全局 Windows 关机/重启/注销会话结束状态。"""
    if active:
        _OS_SHUTTING_DOWN.set()
    else:
        _OS_SHUTTING_DOWN.clear()
        _SHUTDOWN_TRIGGERED.clear()


def is_os_shutting_down() -> bool:
    """返回当前是否已收到 Windows 关机/重启/注销通知。"""
    return _OS_SHUTTING_DOWN.is_set()


def register_shutdown_callback(cb: Optional[Callable[[], object]]) -> None:
    """注册系统会话结束（WM_ENDSESSION / SessionEnding）时的全局快速退出回调。"""
    global _SHUTDOWN_CALLBACK
    with _SHUTDOWN_CB_LOCK:
        _SHUTDOWN_CALLBACK = cb


def set_hard_exit_hook(hook: Optional[Callable[[int], None]]) -> None:
    """仅供自动化测试注入，拦截关机秒退的 os._exit(0) 调用而不终止测试进程。"""
    global _HARD_EXIT_HOOK
    with _SHUTDOWN_CB_LOCK:
        _HARD_EXIT_HOOK = hook


def terminate_process_fast(exit_code: int = 0) -> None:
    """关机/重启终极秒退：已极速落盘后直接终止当前进程，彻底绕开 ExitProcess 中 CLR/WebView2 DLL 析构 2s+ 挂起。"""
    code = int(exit_code)
    with _SHUTDOWN_CB_LOCK:
        hook = _HARD_EXIT_HOOK
    if hook is not None:
        hook(code)
        return
    if sys.platform == "win32":
        try:
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.GetCurrentProcess.argtypes = []
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
            k32.TerminateProcess.restype = wintypes.BOOL
            k32.TerminateProcess(k32.GetCurrentProcess(), wintypes.UINT(code))
        except Exception:
            pass
    try:
        os._exit(code)
    except Exception:
        pass
    try:
        from System import Environment

        Environment.Exit(code)
    except Exception:
        pass


def trigger_os_shutdown_exit(on_end_session: Optional[Callable[[], object]] = None) -> None:
    """标记全局关机状态并异步触发快速退出回调（幂等防重入，绝不阻塞 Win32 WndProc 消息循环）。"""
    _OS_SHUTTING_DOWN.set()
    cb = on_end_session
    if cb is None:
        with _SHUTDOWN_CB_LOCK:
            cb = _SHUTDOWN_CALLBACK
    if cb is None:
        return
    if _SHUTDOWN_TRIGGERED.is_set():
        return
    _SHUTDOWN_TRIGGERED.set()

    def _run() -> None:
        try:
            cb()
        except Exception:
            pass

    threading.Thread(target=_run, name="BattDock-ShutdownExit", daemon=True).start()


def is_task_manager_close_reason(close_reason: object) -> bool:
    """判断 WinForms FormClosingEventArgs.CloseReason 是否为任务管理器关闭（TaskManagerClosing = 4）。"""
    if close_reason is None:
        return False
    try:
        if str(close_reason).strip().lower() == "taskmanagerclosing":
            return True
    except Exception:
        pass
    try:
        return int(close_reason) == 4
    except Exception:
        return False


def is_windows_shutdown_close_reason(close_reason: object) -> bool:
    """判断 WinForms FormClosingEventArgs.CloseReason 是否为系统关机/注销或任务管理器强制关闭。"""
    if close_reason is None:
        return False
    try:
        low = str(close_reason).strip().lower()
        if low in ("windowsshutdown", "taskmanagerclosing"):
            return True
    except Exception:
        pass
    try:
        return int(close_reason) in (1, 4)
    except Exception:
        return False


def should_allow_form_closing(close_reason: object = None) -> bool:
    """所有 WinForms FormClosing 拦截逻辑的统一放行判定：关机/注销/任务管理器/全局 shutting_down 无条件放行。"""
    return is_os_shutting_down() or is_windows_shutdown_close_reason(close_reason)


def handle_shutdown_win32_message(
    msg: int,
    wparam: int,
    on_end_session: Optional[Callable[[], object]] = None,
) -> Optional[int]:
    """原生 Win32 关机消息统一处理器。

    - WM_QUERYENDSESSION (0x0011): 立即返回 1（零锁/零 IO/零 UI），允许 Windows 关机/重启/注销。
    - WM_ENDSESSION (0x0016): wParam != 0 时立即置全局关机并触发 <100ms 秒退，返回 0。
    """
    m = int(msg)
    if m == WM_QUERYENDSESSION:
        return 1
    if m == WM_ENDSESSION:
        if int(wparam) != 0:
            trigger_os_shutdown_exit(on_end_session=on_end_session)
        return 0
    return None


def remove_shutdown_wndproc_hook(hwnd: int) -> bool:
    """安全卸载附加在 Win32 HWND 上的关机消息子类化钩子。"""
    h = int(hwnd or 0)
    if not h:
        return False
    with _SHUTDOWN_CB_LOCK:
        cb = _SHUTDOWN_SUBCLASS_REFS.pop(h, None)
    if cb is None or sys.platform != "win32":
        return cb is not None
    try:
        comctl32 = ctypes.WinDLL("comctl32", use_last_error=True)
        SUBCLASSPROC = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t,
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
            ctypes.c_size_t,
            ctypes.c_size_t,
        )
        comctl32.RemoveWindowSubclass.argtypes = [wintypes.HWND, SUBCLASSPROC, ctypes.c_size_t]
        comctl32.RemoveWindowSubclass.restype = wintypes.BOOL
        return bool(comctl32.RemoveWindowSubclass(wintypes.HWND(h), cb, ctypes.c_size_t(_SHUTDOWN_SUBCLASS_ID)))
    except Exception:
        return False


def install_shutdown_wndproc_hook(
    hwnd: int,
    on_end_session: Optional[Callable[[], object]] = None,
) -> bool:
    """使用 comctl32.SetWindowSubclass 监听 HWND 的 WM_QUERYENDSESSION / WM_ENDSESSION。"""
    h = int(hwnd or 0)
    if sys.platform != "win32" or not h:
        return False
    try:
        comctl32 = ctypes.WinDLL("comctl32", use_last_error=True)
        SUBCLASSPROC = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t,
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
            ctypes.c_size_t,
            ctypes.c_size_t,
        )
        comctl32.SetWindowSubclass.argtypes = [wintypes.HWND, SUBCLASSPROC, ctypes.c_size_t, ctypes.c_size_t]
        comctl32.SetWindowSubclass.restype = wintypes.BOOL
        comctl32.DefSubclassProc.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        comctl32.DefSubclassProc.restype = ctypes.c_ssize_t
        comctl32.RemoveWindowSubclass.argtypes = [wintypes.HWND, SUBCLASSPROC, ctypes.c_size_t]
        comctl32.RemoveWindowSubclass.restype = wintypes.BOOL

        remove_shutdown_wndproc_hook(h)

        def _proc(hw, msg, wp, lp, uid, _ref):
            # 最高优先级热路径：WM_QUERYENDSESSION 零锁/零 IO/零 UI 立刻返回 1
            if msg == WM_QUERYENDSESSION:
                return 1
            try:
                if msg == WM_ENDSESSION:
                    if int(wp) != 0:
                        trigger_os_shutdown_exit(on_end_session=on_end_session)
                    return 0
                if int(msg) == WM_NCDESTROY:
                    with _SHUTDOWN_CB_LOCK:
                        ref_cb = _SHUTDOWN_SUBCLASS_REFS.pop(int(hw or 0), None)
                    if ref_cb is not None:
                        try:
                            comctl32.RemoveWindowSubclass(wintypes.HWND(int(hw)), ref_cb, ctypes.c_size_t(int(uid)))
                        except Exception:
                            pass
            except Exception:
                pass
            return comctl32.DefSubclassProc(hw, msg, wp, lp)

        cb = SUBCLASSPROC(_proc)
        ok = bool(
            comctl32.SetWindowSubclass(
                wintypes.HWND(h),
                cb,
                ctypes.c_size_t(_SHUTDOWN_SUBCLASS_ID),
                ctypes.c_size_t(0),
            )
        )
        if ok:
            with _SHUTDOWN_CB_LOCK:
                _SHUTDOWN_SUBCLASS_REFS[h] = cb
        return ok
    except Exception:
        return False


def attach_winforms_shutdown_guard(
    form: object,
    on_end_session: Optional[Callable[[], object]] = None,
) -> bool:
    """为 WinForms Form 同时挂接原生 WndProc 关机消息钩子（含 HandleCreated 重挂）与 FormClosing 无条件放行保护。"""
    if form is None:
        return False
    attached = False
    try:
        def _on_form_closing(_sender, args) -> None:
            reason = getattr(args, "CloseReason", None)
            if should_allow_form_closing(reason):
                try:
                    args.Cancel = False
                except Exception:
                    pass
                # 系统关机/注销或全局关机态下立刻触发 <100ms 秒退；任务管理器关闭直接无条件放行
                if is_os_shutting_down() or not is_task_manager_close_reason(reason):
                    trigger_os_shutdown_exit(on_end_session=on_end_session)

        form.FormClosing += _on_form_closing
        attached = True
    except Exception:
        pass
    try:
        def _on_handle_created(_sender, _args) -> None:
            try:
                h_new = int(form.Handle.ToInt64())
                if h_new:
                    install_shutdown_wndproc_hook(h_new, on_end_session=on_end_session)
            except Exception:
                pass

        form.HandleCreated += _on_handle_created
        attached = True
    except Exception:
        pass
    try:
        hwnd = int(form.Handle.ToInt64())
        if hwnd and install_shutdown_wndproc_hook(hwnd, on_end_session=on_end_session):
            attached = True
    except Exception:
        pass
    return attached


def query_user_notification_state() -> int:
    """查询 Windows 当前前台通知/全屏状态（SHQueryUserNotificationState），零权限、微秒级。"""
    if sys.platform != "win32":
        return 0
    try:
        shell32 = ctypes.windll.shell32
        state = ctypes.c_int(0)
        hr = int(shell32.SHQueryUserNotificationState(ctypes.byref(state)))
        if hr == 0:
            return int(state.value)
    except Exception:
        pass
    return 0


def is_exclusive_fullscreen_active() -> bool:
    """仅当检测到 Direct3D 独占全屏游戏（QUNS_RUNNING_D3D_FULL_SCREEN=3）时返回 True。

    说明：不把 QUNS_BUSY(2) 一刀切判为全屏游戏，避免误伤普通最大化窗口或无边框窗口游戏。
    """
    return query_user_notification_state() == QUNS_RUNNING_D3D_FULL_SCREEN


EXCLUDED_EXTERNAL_WINDOW_CLASSES = frozenset({
    "CabinetWClass",
    "ExploreWClass",
    "Progman",
    "WorkerW",
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
})


def get_window_class_name(hwnd: int) -> str:
    """获取指定 HWND 的 Win32 窗口类名。"""
    if sys.platform != "win32" or not hwnd:
        return ""
    try:
        user32 = ctypes.windll.user32
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.restype = ctypes.c_int
        buf = ctypes.create_unicode_buffer(256)
        length = int(user32.GetClassNameW(wintypes.HWND(hwnd), buf, 256) or 0)
        return str(buf.value[:length]) if length > 0 else ""
    except Exception:
        return ""


def get_window_process_id(hwnd: int) -> int:
    """获取指定 HWND 所属进程 PID；失败返回 0。"""
    if sys.platform != "win32" or not hwnd:
        return 0
    try:
        user32 = ctypes.windll.user32
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        return int(pid.value)
    except Exception:
        return 0


def is_own_process_window(
    hwnd: int,
    *,
    expected_pid: Optional[int] = None,
    exclude_classes: frozenset[str] = EXCLUDED_EXTERNAL_WINDOW_CLASSES,
) -> bool:
    """校验窗口句柄属于当前进程且不是资源管理器/桌面外壳等外部窗口。"""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        user32.IsWindow.argtypes = [wintypes.HWND]
        user32.IsWindow.restype = wintypes.BOOL
        if not user32.IsWindow(wintypes.HWND(hwnd)):
            return False
        target_pid = os.getpid() if expected_pid is None else int(expected_pid)
        if get_window_process_id(hwnd) != target_pid:
            return False
        cls_name = get_window_class_name(hwnd)
        if cls_name and cls_name in exclude_classes:
            return False
        return True
    except Exception:
        return False


def apply_non_activating_tool_style(hwnd: int, layered: bool = True) -> int:
    """以原生 Win32 方式锁死不抢焦点工具窗扩展样式（WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW）。

    规避 WinForms Form.Opacity / Form.TopMost 触发 UpdateStyles() 抹除手动写入扩展样式的缺陷，
    保证悬浮窗与低电量弹窗永远不抢占前台焦点、永远不进入 Alt+Tab 窗口切换列表。
    """
    if not is_own_process_window(hwnd):
        return 0
    try:
        user32 = ctypes.windll.user32
        hw = wintypes.HWND(hwnd)
        GWL_EXSTYLE = -20
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = wintypes.LONG
        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
        user32.SetWindowLongW.restype = wintypes.LONG

        cur = int(user32.GetWindowLongW(hw, GWL_EXSTYLE)) & 0xFFFFFFFF
        desired = (cur | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE) & (~WS_EX_APPWINDOW & 0xFFFFFFFF)
        if layered:
            desired |= WS_EX_LAYERED
        if desired != cur:
            user32.SetWindowLongW(hw, GWL_EXSTYLE, ctypes.c_long(desired).value)
        return int(user32.GetWindowLongW(hw, GWL_EXSTYLE)) & 0xFFFFFFFF
    except Exception:
        return 0


def set_layered_window_alpha(hwnd: int, opacity: float) -> bool:
    """通过原生 SetLayeredWindowAttributes 设置窗体透明度（0.0–1.0），不触发 WinForms 样式覆盖。"""
    if not is_own_process_window(hwnd):
        return False
    try:
        user32 = ctypes.windll.user32
        hw = wintypes.HWND(hwnd)
        apply_non_activating_tool_style(hwnd, layered=True)
        alpha = max(0, min(255, int(round(max(0.0, min(1.0, float(opacity))) * 255.0))))
        user32.SetLayeredWindowAttributes.argtypes = [
            wintypes.HWND,
            wintypes.COLORREF,
            ctypes.c_ubyte,
            wintypes.DWORD,
        ]
        user32.SetLayeredWindowAttributes.restype = wintypes.BOOL
        return bool(user32.SetLayeredWindowAttributes(hw, 0, alpha, LWA_ALPHA))
    except Exception:
        return False


def set_window_topmost_noactivate(
    hwnd: int,
    topmost: bool,
    x: Optional[int] = None,
    y: Optional[int] = None,
    w: Optional[int] = None,
    h: Optional[int] = None,
    show: bool = False,
) -> bool:
    """通过原生 SetWindowPos 独立置顶/降级且严格携带 SWP_NOACTIVATE | SWP_NOOWNERZORDER。

    确保仅目标窗口自身改变 Z-order，绝不连带主窗口/设置窗口/悬浮窗提升层级，也绝不抢占前台焦点。
    """
    if not is_own_process_window(hwnd):
        return False
    try:
        user32 = ctypes.windll.user32
        user32.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        hw = wintypes.HWND(hwnd)
        flags = SWP_NOACTIVATE | SWP_NOOWNERZORDER
        if x is None or y is None:
            flags |= SWP_NOMOVE
            px, py = 0, 0
        else:
            px, py = int(x), int(y)
        if w is None or h is None:
            flags |= SWP_NOSIZE
            pw, ph = 0, 0
        else:
            pw, ph = int(w), int(h)
        if show:
            flags |= SWP_SHOWWINDOW
        z_after = wintypes.HWND(-1 if topmost else -2)
        return bool(user32.SetWindowPos(hw, z_after, px, py, pw, ph, flags))
    except Exception:
        return False


def is_windows_11() -> bool:
    """准确区分 Windows 11 (Build >= 22000) 与 Windows 10。"""
    if sys.platform != "win32":
        return False
    if os.environ.get("BATTDOCK_FORCE_WIN10_ROUND") == "1":
        return False
    try:
        return int(sys.getwindowsversion().build) >= 22000
    except Exception:
        return False


def _query_hwnd_dpi_scale(hwnd: int, fallback: float = 1.0) -> float:
    if sys.platform != "win32" or not hwnd:
        return float(fallback or 1.0)
    try:
        dpi = ctypes.windll.user32.GetDpiForWindow(wintypes.HWND(hwnd))
        if dpi and dpi > 0:
            return float(dpi) / 96.0
    except Exception:
        pass
    return float(fallback or 1.0)


def apply_window_rounded_corners(
    hwnd: int,
    radius_dip: int = 10,
    scale: float = 0.0,
    force_region: bool = False,
) -> str:
    """跨 Windows 10 / 11 统一窗口外轮廓圆角实现。

    - Windows 11 (>= 22000)：优先使用原生 DWM 圆角（自带系统抗锯齿阴影，零性能开销）。
    - Windows 10 (< 22000)：使用 Win32 64 位显式 HRGN 签名的 CreateRoundRectRgn + SetWindowRgn
      按当前显示器真实 DPI 缩放精确裁剪外轮廓，四角对称且零黑/白角边残留；
      最大化时自动调用 SetWindowRgn(hwnd, 0, True) 恢复满屏直角边缘。
    """
    if not is_own_process_window(hwnd):
        return "noop"

    user32 = ctypes.windll.user32
    if is_windows_11() and not force_region:
        try:
            dwmapi = ctypes.windll.dwmapi
            ncrp_default = ctypes.c_int(0)  # DWMNCRP_USEWINDOWSTYLE
            dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 2, ctypes.byref(ncrp_default), ctypes.sizeof(ncrp_default))
            corner = ctypes.c_int(2)  # DWMWCP_ROUND
            dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(corner), ctypes.sizeof(corner))
            no_border = ctypes.c_uint(0xFFFFFFFE)
            dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 34, ctypes.byref(no_border), ctypes.sizeof(no_border))
            return "win11_dwm"
        except Exception:
            pass

    try:
        # Windows 10 根治圆角外出现 1px 白色直角框（pywebview 默认 ExtendFrameIntoClientArea + DWMNCRP_ENABLED 所致）：
        # 显式关闭 DWM 非客户区矩形外框渲染并归零扩展边距，再应用对称 SetWindowRgn 裁切
        try:
            dwmapi = ctypes.windll.dwmapi
            ncrp_disabled = ctypes.c_int(1)  # DWMNCRP_DISABLED
            dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(hwnd), 2, ctypes.byref(ncrp_disabled), ctypes.sizeof(ncrp_disabled)
            )

            class _DwmMargins(ctypes.Structure):
                _fields_ = [
                    ("cxLeftWidth", ctypes.c_int),
                    ("cxRightWidth", ctypes.c_int),
                    ("cyTopHeight", ctypes.c_int),
                    ("cyBottomHeight", ctypes.c_int),
                ]

            zero_margins = _DwmMargins(0, 0, 0, 0)
            dwmapi.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(zero_margins))
        except Exception:
            pass

        user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN, wintypes.BOOL]
        user32.SetWindowRgn.restype = ctypes.c_int

        if user32.IsIconic(wintypes.HWND(hwnd)):
            return "minimized_skip"

        if user32.IsZoomed(wintypes.HWND(hwnd)):
            user32.SetWindowRgn(wintypes.HWND(hwnd), wintypes.HRGN(0), True)
            return "win10_rgn_cleared"

        rect = wintypes.RECT()
        if not user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
            return "error"
        w = max(1, rect.right - rect.left)
        h = max(1, rect.bottom - rect.top)
        eff_scale = float(scale) if (scale and float(scale) > 0) else _query_hwnd_dpi_scale(hwnd, 1.0)
        diam = max(8, int(round(radius_dip * 2 * eff_scale)))

        gdi32 = ctypes.windll.gdi32
        gdi32.CreateRoundRectRgn.argtypes = [
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int
        ]
        gdi32.CreateRoundRectRgn.restype = wintypes.HRGN
        gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        gdi32.DeleteObject.restype = wintypes.BOOL

        # Win32 CreateRoundRectRgn 右/下坐标为开区间，传入 (0, 0, w + 1, h + 1) 可保证四边与四角像素完全对称
        hrgn = gdi32.CreateRoundRectRgn(0, 0, w + 1, h + 1, diam, diam)
        if hrgn:
            # SetWindowRgn 接管区域句柄所有权，成功时不可再 DeleteObject
            if not user32.SetWindowRgn(wintypes.HWND(hwnd), hrgn, True):
                gdi32.DeleteObject(hrgn)
                return "error"
            return "win10_rgn"
    except Exception:
        return "error"
    return "noop"


def paint_winforms_rounded_border(graphics, width: int, height: int, radius_px: float, border_color) -> None:
    """在 WinForms 原生无边框窗口（悬浮窗 / 低电量弹窗）内绘制 1px 抗锯齿圆角细边，消除 Win10 锯齿感。"""
    try:
        from System.Drawing import Pen
        from System.Drawing.Drawing2D import GraphicsPath, SmoothingMode

        if width <= 4 or height <= 4:
            return
        d = max(4.0, min(float(radius_px) * 2.0, float(min(width, height) - 2)))
        x, y = 0.5, 0.5
        w, h = float(width) - 1.5, float(height) - 1.5
        path = GraphicsPath()
        path.AddArc(x, y, d, d, 180.0, 90.0)
        path.AddArc(x + w - d, y, d, d, 270.0, 90.0)
        path.AddArc(x + w - d, y + h - d, d, d, 0.0, 90.0)
        path.AddArc(x, y + h - d, d, d, 90.0, 90.0)
        path.CloseFigure()
        graphics.SmoothingMode = SmoothingMode.AntiAlias
        pen = Pen(border_color, 1.0)
        try:
            graphics.DrawPath(pen, path)
        finally:
            pen.Dispose()
            path.Dispose()
    except Exception:
        pass


def play_alert_sound(sound_name: str = "asterisk") -> None:
    """播放轻量 Windows 原生系统提示音（两档听感明显区分，并向后兼容旧值 'default'）。"""
    if sys.platform != "win32":
        return
    try:
        import winsound

        norm = "exclamation" if str(sound_name or "").strip().lower() == "exclamation" else "asterisk"
        sound_map = {
            "asterisk": winsound.MB_ICONASTERISK,
            "exclamation": winsound.MB_ICONHAND,
        }
        winsound.MessageBeep(sound_map[norm])
    except Exception:
        pass


def _battery_status_color(
    online: bool,
    pct: int,
    charging: bool,
    full: bool,
    low_t1: int,
    low_t2: int,
    low_t3: int,
    light_bg: bool,
) -> tuple[int, int, int]:
    if not online:
        return (112, 112, 112)
    if charging or full or pct > low_t1:
        return (43, 199, 45) if light_bg else (51, 211, 48)
    if pct <= low_t3:
        return (240, 32, 35)
    if pct <= low_t2:
        return (255, 137, 6)
    return (255, 213, 0)


def _draw_vertical_battery_icon(
    size: int,
    percent: Optional[int],
    charging: bool,
    connected: bool,
    low_t1: int,
    low_t2: int,
    low_t3: int,
    light_bg: bool,
    full: bool,
) -> Image.Image:
    """绘制纯净居中的竖向细描边电池图标（顶部圆润正极、贴底向上填充、充电中央闪电）。"""
    online = connected and percent is not None
    pct = max(0, min(100, int(percent))) if online else 0
    color = _battery_status_color(online, pct, charging, full, low_t1, low_t2, low_t3, light_bg)

    ss = 8
    grid = size * ss
    cap_h = max(2, round(size * 0.10)) * ss
    body_top = cap_h
    body_w = round(size * 0.56) * ss
    left = (grid - body_w) // 2
    right = left + body_w
    cap_w = round(body_w * 0.44)
    cap_left = (grid - cap_w) // 2
    stroke = max(ss, round(grid * 0.040))
    radius = round(body_w * 0.28)
    contrast_edge = round(ss * 0.62) if light_bg else 0
    outline = (246, 246, 246, 255)
    edge = (83, 83, 83, 255)
    transparent = (0, 0, 0, 0)

    image = Image.new("RGBA", (grid, grid), transparent)
    draw = ImageDraw.Draw(image)

    # 顶部圆润正极
    cap = (cap_left, 0, cap_left + cap_w - 1, body_top - ss // 4 - 1)
    draw.rounded_rectangle(cap, radius=cap_h // 2, fill=edge if light_bg else outline)
    if light_bg:
        e = contrast_edge
        draw.rounded_rectangle(
            (cap[0] + e, cap[1] + e, cap[2] - e, cap[3] - e),
            radius=max(0, cap_h // 2 - e),
            fill=outline,
        )

    # 竖向电池主体外框
    draw.rounded_rectangle((left, body_top, right - 1, grid - 1), radius=radius, fill=edge if light_bg else outline)
    if light_bg:
        e = contrast_edge
        draw.rounded_rectangle(
            (left + e, body_top + e, right - 1 - e, grid - 1 - e),
            radius=max(0, radius - e),
            fill=outline,
        )
    inset = contrast_edge + stroke
    draw.rounded_rectangle(
        (left + inset, body_top + inset, right - 1 - inset, grid - 1 - inset),
        radius=max(0, radius - inset),
        fill=transparent,
    )

    # 贴底向上填充（离线/未知填充灰色内腔）
    fill_inset = inset + round(grid * 0.018)
    fill_top = body_top + fill_inset
    fill_bottom = grid - fill_inset
    if pct or not online:
        fill = Image.new("RGBA", image.size, transparent)
        fill_draw = ImageDraw.Draw(fill)
        fill_draw.rounded_rectangle(
            (left + fill_inset, fill_top, right - fill_inset - 1, fill_bottom - 1),
            radius=max(0, radius - fill_inset),
            fill=(*color, 255),
        )
        if online and pct < 100:
            clip_y = fill_bottom - round((fill_bottom - fill_top) * pct / 100)
            fill_draw.rectangle((left, body_top, right - 1, clip_y), fill=transparent)
        image.alpha_composite(fill)

    if online and charging and not full:
        cx = grid / 2
        cy = (body_top + grid) / 2
        bolt_w = min(grid * 0.30, body_w - 2 * fill_inset + 2 * ss)
        bolt_h = grid * 0.44
        bolt = [
            (round(cx + x * bolt_w), round(cy + y * bolt_h))
            for x, y in ((0.26, -0.50), (-0.50, 0.06), (-0.08, 0.06), (-0.26, 0.50), (0.50, -0.08), (0.08, -0.08))
        ]
        overlay = Image.new("RGBA", image.size, transparent)
        bolt_draw = ImageDraw.Draw(overlay)
        bolt_draw.line(
            bolt + [bolt[0]],
            fill=(255, 255, 255, 255),
            width=max(ss + 2, round(grid * 0.063)),
            joint="curve",
        )
        bolt_draw.polygon(bolt, fill=(0, 0, 0, 255))
        lx0 = left + contrast_edge + stroke
        rx0 = right - contrast_edge - stroke
        ty0 = body_top + contrast_edge + stroke
        by0 = grid - contrast_edge - stroke
        image.alpha_composite(overlay.crop((lx0, ty0, rx0, by0)), (lx0, ty0))

    return image.resize((size, size), Image.Resampling.BOX)


def _draw_thick_polyline(draw: ImageDraw.ImageDraw, pts: list[tuple[float, float]], width: float, fill: int) -> None:
    r = width / 2.0
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        draw.line([(x0, y0), (x1, y1)], fill=fill, width=max(1, int(round(width))))
    for x, y in pts:
        draw.ellipse([x - r, y - r, x + r, y + r], fill=fill)


def _draw_hollow_rounded_rect(
    draw: ImageDraw.ImageDraw,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    sw: float,
    radius: float,
) -> None:
    draw.rounded_rectangle([x0, y0, x1, y1], radius=radius, fill=255)
    ix0, iy0, ix1, iy1 = x0 + sw, y0 + sw, x1 - sw, y1 - sw
    if ix1 > ix0 + 0.5 and iy1 > iy0 + 0.5:
        draw.rounded_rectangle([ix0, iy0, ix1, iy1], radius=max(0.0, radius - sw * 0.75), fill=0)


def _draw_number_battery_icon(
    size: int,
    percent: Optional[int],
    charging: bool,
    connected: bool,
    low_t1: int,
    low_t2: int,
    low_t3: int,
    light_bg: bool,
    full: bool,
) -> Image.Image:
    """绘制正方形托盘格高对比度纯数字电量图标（不带 %，100 不截断，未知显示 --）。"""
    online = connected and percent is not None
    pct = max(0, min(100, int(percent))) if online else 0
    text = "--" if not online else str(pct)
    show_charge_bar = bool(online and charging and not full)

    if not online:
        text_rgb = (105, 113, 126) if light_bg else (156, 163, 175)
    elif charging or full or pct > low_t1:
        text_rgb = (24, 30, 42) if light_bg else (246, 248, 252)
    elif pct <= low_t3:
        text_rgb = (220, 38, 38) if light_bg else (248, 81, 73)
    elif pct <= low_t2:
        text_rgb = (234, 88, 12) if light_bg else (255, 145, 24)
    else:
        text_rgb = (180, 118, 4) if light_bg else (255, 213, 0)

    ss = 8
    grid = size * ss
    transparent = (0, 0, 0, 0)

    margin_x = max(2, round(grid * 0.030))
    top_margin = max(ss // 2, round(grid * 0.055))
    charge_band = round(grid * 0.26) if show_charge_bar else top_margin
    avail_w = float(grid - 2 * margin_x)
    avail_h = float(grid - top_margin - charge_band)

    glyph_w = {"1": 2.7, "-": 3.8}
    default_w = 4.4 if len(text) >= 3 else 4.8
    gap = 1.35
    total_w = sum(glyph_w.get(ch, default_w) for ch in text) + gap * max(0, len(text) - 1)
    k = min(avail_w / total_w, avail_h / 9.0)
    sw_log = 1.25 if len(text) >= 3 else 1.48
    sw_px = sw_log * k
    half = sw_px / 2.0

    ox = (grid - total_w * k) / 2.0
    oy = top_margin + (avail_h - 9.0 * k) / 2.0

    mask = Image.new("L", (grid, grid), 0)
    md = ImageDraw.Draw(mask)

    def _pt(gx: float, gy: float, lx: float, ly: float) -> tuple[float, float]:
        return (gx + lx * k, gy + ly * k)

    cur_x = ox
    for ch in text:
        w = glyph_w.get(ch, default_w)
        bw = w * k
        bh = 9.0 * k
        if ch == "0":
            _draw_hollow_rounded_rect(md, cur_x, oy, cur_x + bw, oy + bh, sw_px, min(bw, bh) * 0.44)
        elif ch == "1":
            stem_x = cur_x + bw * 0.64
            _draw_thick_polyline(
                md,
                [_pt(cur_x, oy, w * 0.16, 2.0), (stem_x, oy + half), (stem_x, oy + bh - half)],
                sw_px,
                255,
            )
        elif ch == "2":
            _draw_thick_polyline(
                md,
                [
                    (cur_x + half * 1.1, oy + 2.0 * k),
                    (cur_x + bw * 0.34, oy + half),
                    (cur_x + bw * 0.68, oy + half),
                    (cur_x + bw - half, oy + 2.0 * k),
                    (cur_x + bw - half, oy + 3.6 * k),
                    (cur_x + half, oy + bh - half),
                    (cur_x + bw - half, oy + bh - half),
                ],
                sw_px,
                255,
            )
        elif ch == "3":
            _draw_thick_polyline(
                md,
                [
                    (cur_x + half * 1.1, oy + 1.45 * k),
                    (cur_x + bw * 0.36, oy + half),
                    (cur_x + bw * 0.68, oy + half),
                    (cur_x + bw - half, oy + 2.0 * k),
                    (cur_x + bw - half, oy + 3.4 * k),
                    (cur_x + bw * 0.62, oy + 4.45 * k),
                    (cur_x + bw * 0.36, oy + 4.45 * k),
                ],
                sw_px,
                255,
            )
            _draw_thick_polyline(
                md,
                [
                    (cur_x + bw * 0.62, oy + 4.45 * k),
                    (cur_x + bw - half, oy + 5.55 * k),
                    (cur_x + bw - half, oy + 7.0 * k),
                    (cur_x + bw * 0.68, oy + bh - half),
                    (cur_x + bw * 0.36, oy + bh - half),
                    (cur_x + half * 1.1, oy + 7.55 * k),
                ],
                sw_px,
                255,
            )
        elif ch == "4":
            _draw_thick_polyline(
                md,
                [
                    (cur_x + bw - sw_px * 0.72, oy + bh - half),
                    (cur_x + bw - sw_px * 0.72, oy + half),
                    (cur_x + half, oy + 5.75 * k),
                    (cur_x + bw - half * 0.85, oy + 5.75 * k),
                ],
                sw_px,
                255,
            )
        elif ch == "5":
            _draw_thick_polyline(
                md,
                [
                    (cur_x + bw - half, oy + half),
                    (cur_x + sw_px * 0.65, oy + half),
                    (cur_x + sw_px * 0.60, oy + 4.15 * k),
                    (cur_x + bw * 0.68, oy + 4.15 * k),
                    (cur_x + bw - half, oy + 5.35 * k),
                    (cur_x + bw - half, oy + 7.1 * k),
                    (cur_x + bw * 0.68, oy + bh - half),
                    (cur_x + bw * 0.34, oy + bh - half),
                    (cur_x + half * 1.1, oy + 7.6 * k),
                ],
                sw_px,
                255,
            )
        elif ch == "6":
            _draw_hollow_rounded_rect(md, cur_x, oy + 3.85 * k, cur_x + bw, oy + bh, sw_px, bw * 0.42)
            _draw_thick_polyline(
                md,
                [
                    (cur_x + bw - half * 1.25, oy + 1.25 * k),
                    (cur_x + bw * 0.64, oy + half),
                    (cur_x + bw * 0.34, oy + half),
                    (cur_x + half, oy + 2.2 * k),
                    (cur_x + half, oy + 6.4 * k),
                ],
                sw_px,
                255,
            )
        elif ch == "7":
            _draw_thick_polyline(
                md,
                [
                    (cur_x + half, oy + half),
                    (cur_x + bw - half, oy + half),
                    (cur_x + bw * 0.38, oy + bh - half),
                ],
                sw_px,
                255,
            )
        elif ch == "8":
            _draw_hollow_rounded_rect(md, cur_x + 0.14 * k, oy, cur_x + bw - 0.14 * k, oy + 5.0 * k, sw_px, bw * 0.40)
            _draw_hollow_rounded_rect(md, cur_x, oy + 3.9 * k, cur_x + bw, oy + bh, sw_px, bw * 0.42)
        elif ch == "9":
            _draw_hollow_rounded_rect(md, cur_x, oy, cur_x + bw, oy + 5.15 * k, sw_px, bw * 0.42)
            _draw_thick_polyline(
                md,
                [
                    (cur_x + bw - half, oy + 2.6 * k),
                    (cur_x + bw - half, oy + 6.8 * k),
                    (cur_x + bw * 0.66, oy + bh - half),
                    (cur_x + bw * 0.34, oy + bh - half),
                    (cur_x + half * 1.25, oy + 7.75 * k),
                ],
                sw_px,
                255,
            )
        elif ch == "-":
            mid_y = oy + bh / 2.0
            md.rounded_rectangle(
                [cur_x + 0.15 * k, mid_y - half * 1.05, cur_x + bw - 0.15 * k, mid_y + half * 1.05],
                radius=half,
                fill=255,
            )
        cur_x += (w + gap) * k

    image = Image.new("RGBA", (grid, grid), transparent)
    solid = Image.new("RGBA", (grid, grid), (*text_rgb, 255))
    image.paste(solid, (0, 0), mask)

    if show_charge_bar:
        charge_rgb = (22, 163, 74, 255) if light_bg else (52, 211, 153, 255)
        pill_h = max(ss + 2, round(grid * 0.12))
        pill_w = round(grid * 0.68)
        px0 = (grid - pill_w) // 2
        py1 = grid - max(2, round(grid * 0.025))
        py0 = py1 - pill_h
        cdraw = ImageDraw.Draw(image)
        cdraw.rounded_rectangle([px0, py0, px0 + pill_w - 1, py1 - 1], radius=pill_h // 2, fill=charge_rgb)

    return image.resize((size, size), Image.Resampling.BOX)


def draw_battery_icon(
    size: int = 64,
    percent: Optional[int] = 85,
    charging: bool = False,
    connected: bool = True,
    low_t1: int = 30,
    low_t2: int = 20,
    low_t3: int = 10,
    light_bg: bool = False,
    full: bool = False,
    style: str = "horizontal",
) -> Image.Image:
    """按目标物理像素绘制系统托盘电池图标（支持 horizontal / vertical / number 三种样式）。"""
    size = max(16, int(size or 64))
    norm_style = normalize_tray_icon_style(style)
    if norm_style == "vertical":
        return _draw_vertical_battery_icon(size, percent, charging, connected, low_t1, low_t2, low_t3, light_bg, full)
    if norm_style == "number":
        return _draw_number_battery_icon(size, percent, charging, connected, low_t1, low_t2, low_t3, light_bg, full)

    online = connected and percent is not None
    pct = max(0, min(100, int(percent))) if online else 0
    if not online:
        color = (112, 112, 112)
    elif charging or full or pct > low_t1:
        color = (43, 199, 45) if light_bg else (51, 211, 48)
    elif pct <= low_t3:
        color = (240, 32, 35)
    elif pct <= low_t2:
        color = (255, 137, 6)
    else:
        color = (255, 213, 0)

    ss = 8
    grid = size * ss
    cap_w = max(2, round(size * 0.10)) * ss
    right = grid - cap_w
    body_h = round(size * 0.50) * ss
    top = (grid - body_h) // 2
    bottom = top + body_h
    cap_h = round(body_h * 0.43)
    cap_top = (grid - cap_h) // 2
    stroke = max(ss, round(grid * 0.040))
    radius = round(body_h * 0.31)
    contrast_edge = round(ss * 0.62) if light_bg else 0
    outline = (246, 246, 246, 255)
    edge = (83, 83, 83, 255)
    transparent = (0, 0, 0, 0)

    image = Image.new("RGBA", (grid, grid), transparent)
    draw = ImageDraw.Draw(image)
    # 浅色任务栏加细灰色外缘，保留参考图的浅色主线。
    draw.rounded_rectangle((0, top, right - 1, bottom - 1),
                           radius=radius, fill=edge if light_bg else outline)
    if light_bg:
        e = contrast_edge
        draw.rounded_rectangle((e, top + e, right - 1 - e, bottom - 1 - e),
                               radius=radius - e, fill=outline)
    inset = contrast_edge + stroke
    draw.rounded_rectangle((inset, top + inset, right - 1 - inset, bottom - 1 - inset),
                           radius=radius - inset, fill=transparent)

    cap = (right + ss // 4, cap_top, grid - 1, cap_top + cap_h - 1)
    draw.rounded_rectangle(cap, radius=cap_w // 2, fill=edge if light_bg else outline)
    if light_bg:
        e = contrast_edge
        draw.rounded_rectangle((cap[0] + e, cap[1] + e, cap[2] - e, cap[3] - e),
                               radius=max(0, cap_w // 2 - e), fill=outline)

    # 四舍五入仅作用于超采样网格。灰色内腔用于表达读数未知。
    inset += round(grid * 0.018)
    fill_right = right - inset
    if pct or not online:
        fill = Image.new("RGBA", image.size, transparent)
        fill_draw = ImageDraw.Draw(fill)
        fill_draw.rounded_rectangle((inset, top + inset, fill_right - 1, bottom - inset - 1),
                                    radius=max(0, radius - inset), fill=(*color, 255))
        if online and pct < 100:
            clip_x = inset + round((fill_right - inset) * pct / 100)
            fill_draw.rectangle((clip_x, top, fill_right - 1, bottom - 1), fill=transparent)
        image.alpha_composite(fill)

    if online and charging and not full:
        # 白色细边围住黑色闪电，闪电固定在电池内腔中央。
        cx = right / 2
        cy = grid / 2
        bolt_w = grid * 0.30
        bolt_h = min(grid * 0.46, body_h - 2 * inset + 2 * ss)
        bolt = [
            (round(cx + x * bolt_w), round(cy + y * bolt_h))
            for x, y in ((0.26, -0.50), (-0.50, 0.06), (-0.08, 0.06),
                         (-0.26, 0.50), (0.50, -0.08), (0.08, -0.08))
        ]
        overlay = Image.new("RGBA", image.size, transparent)
        bolt_draw = ImageDraw.Draw(overlay)
        bolt_draw.line(bolt + [bolt[0]], fill=(255, 255, 255, 255),
                       width=max(ss + 2, round(grid * 0.063)), joint="curve")
        bolt_draw.polygon(bolt, fill=(0, 0, 0, 255))
        # 充电笔画只能落在内腔区域，外框和正极不随状态改变。
        upper, lower = top + contrast_edge + stroke, bottom - contrast_edge - stroke
        image.alpha_composite(overlay.crop((0, upper, right, lower)), (0, upper))

    return image.resize((size, size), Image.Resampling.BOX)


def _try_win11_round_corners(hwnd: int, radius_dip: int = 10, scale: float = 1.0) -> str:
    """兼容别名：统一调用跨 Windows 10 / 11 圆角窗口实现。"""
    return apply_window_rounded_corners(hwnd, radius_dip=radius_dip, scale=scale)


def _apply_win11_border_color_rgb(hwnd: int, rgb: tuple[int, int, int]) -> None:
    """Windows 11 原生 DWMWA_BORDER_COLOR 细边着色（与悬停浮层统一；Win10 静默跳过）。"""
    if not is_windows_11() or not is_own_process_window(hwnd):
        return
    try:
        r, g, b = map(int, rgb)
        colorref = ctypes.c_uint((b << 16) | (g << 8) | r)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            34,  # DWMWA_BORDER_COLOR
            ctypes.byref(colorref),
            ctypes.sizeof(colorref),
        )
    except Exception:
        pass


@dataclass(frozen=True)
class FloatingDeviceItem:
    """桌面悬浮窗单台设备渲染条目（保留设备图标、名称、百分比、圆角进度条与充电状态）。"""

    device_id: str
    kind: str
    label: str
    percent: Optional[int]
    charging: bool
    full: bool
    connected: bool
    online: bool
    asleep: bool
    stale: bool
    low_t1: int = 30
    low_t2: int = 20
    low_t3: int = 10
    hover_detail: str = ""
    custom_icon: str = ""
    lang: str = "zh-CN"
    charging_held: bool = False

    @property
    def is_retained_sleep(self) -> bool:
        return bool(self.connected and self.asleep and self.percent is not None)

    @property
    def is_retained_battery(self) -> bool:
        return bool(
            self.connected
            and self.percent is not None
            and (self.asleep or self.stale or not self.online)
        )

    @property
    def is_inactive(self) -> bool:
        if self.is_retained_battery:
            return False
        return (not self.connected) or (not self.online) or self.asleep or self.stale or (self.percent is None)

    @property
    def show_bolt(self) -> bool:
        return (
            (not self.is_inactive)
            and ((not self.is_retained_battery) or self.charging_held)
            and self.charging
            and (not self.full)
        )

    @property
    def value_text(self) -> str:
        from .i18n import tr

        if not self.connected:
            return tr("status.offline", self.lang)
        if self.is_retained_battery:
            return f"{max(0, min(100, int(self.percent)))}%"
        if self.asleep:
            return tr("status.asleep_short", self.lang)
        if self.is_inactive:
            return "—"
        return f"{max(0, min(100, int(self.percent)))}%"


def _floating_palette(is_dark: bool) -> dict[str, tuple[int, int, int]]:
    """对齐 Windows Light / Dark 官方中性色表面与高对比电量状态色。"""
    if is_dark:
        return {
            "bg": (43, 43, 43),          # #2B2B2B
            "border": (61, 61, 61),      # #3D3D3D
            "text": (255, 255, 255),     # #FFFFFF
            "muted": (197, 197, 197),    # #C5C5C5
            "icon": (255, 255, 255),
            "icon_muted": (170, 170, 170),
            "track": (61, 61, 61),
            "normal_pct": (255, 255, 255),
            "normal_bar": (87, 196, 128),
            "charging": (111, 222, 151),
            "charging_bar": (61, 210, 119),
            "tier1": (255, 210, 101),
            "tier2": (255, 158, 96),
            "tier3": (255, 137, 137),
            "bar_t1": (244, 191, 68),
            "bar_t2": (249, 137, 71),
            "bar_t3": (255, 114, 124),
        }
    return {
        "bg": (255, 255, 255),           # #FFFFFF
        "border": (214, 216, 222),       # #D6D8DE
        "text": (27, 27, 27),            # #1B1B1B
        "muted": (96, 96, 96),           # #606060
        "icon": (27, 27, 27),
        "icon_muted": (110, 110, 110),
        "track": (229, 229, 229),
        "normal_pct": (27, 27, 27),
        "normal_bar": (23, 136, 75),
        "charging": (10, 110, 57),
        "charging_bar": (19, 154, 79),
        "tier1": (129, 84, 0),
        "tier2": (162, 62, 13),
        "tier3": (179, 36, 43),
        "bar_t1": (176, 116, 0),
        "bar_t2": (209, 90, 27),
        "bar_t3": (203, 44, 59),
    }


def _floating_item_colors(
    item: FloatingDeviceItem,
    pal: dict[str, tuple[int, int, int]],
) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """返回 (百分比颜色, 进度条填充颜色)。"""
    if item.is_inactive:
        return pal["muted"], pal["muted"]
    pct = max(0, min(100, int(item.percent or 0)))
    if item.charging or item.full:
        return pal["charging"], pal["charging_bar"]
    if pct <= item.low_t3:
        return pal["tier3"], pal["bar_t3"]
    if pct <= item.low_t2:
        return pal["tier2"], pal["bar_t2"]
    if pct <= item.low_t1:
        return pal["tier1"], pal["bar_t1"]
    return pal["normal_pct"], pal["normal_bar"]


def compute_floating_logical_size(
    size_key: str,
    items: list[FloatingDeviceItem],
) -> tuple[int, int, dict[str, int]]:
    """计算桌面悬浮窗统一逻辑尺寸 (width_dip, height_dip, metrics)，原生支持单设备与多设备同时显示。"""
    metrics_map = {
        "small": {
            "min_w": 204,
            "max_w": 276,
            "pad_x": 12,
            "pad_y": 10,
            "item_h": 30,
            "item_gap": 9,
            "icon": 16,
            "bar_h": 4,
            "name_px": 12,
            "pct_px": 13,
        },
        "medium": {
            "min_w": 232,
            "max_w": 304,
            "pad_x": 14,
            "pad_y": 12,
            "item_h": 34,
            "item_gap": 10,
            "icon": 18,
            "bar_h": 5,
            "name_px": 13,
            "pct_px": 14,
        },
        "large": {
            "min_w": 262,
            "max_w": 332,
            "pad_x": 15,
            "pad_y": 13,
            "item_h": 38,
            "item_gap": 11,
            "icon": 20,
            "bar_h": 6,
            "name_px": 14,
            "pct_px": 15,
        },
    }
    m = metrics_map.get(size_key, metrics_map["medium"])
    vis = (items or [])[:FLOATING_MAX_DEVICES]
    count = max(1, len(vis))

    longest = max((len(it.label or "") for it in vis), default=8)
    extra = max(0, longest - 14) * 6
    w_dip = max(m["min_w"], min(m["max_w"], m["min_w"] + extra))
    h_dip = m["pad_y"] * 2 + count * m["item_h"] + max(0, count - 1) * m["item_gap"]
    return int(w_dip), int(h_dip), m


def detect_dock_edge(
    x: int,
    y: int,
    w: int,
    h: int,
    work_area: tuple[int, int, int, int],
    scale: float = 1.0,
    threshold_dip: int = AUTO_HIDE_EDGE_THRESHOLD_DIP,
) -> Optional[str]:
    """判定悬浮窗是否靠近所在显示器工作区（避开任务栏）的左、右两侧边缘。

    - 仅支持左/右边缘贴边缩进，拖到屏幕顶边或底边不触发缩进；
    - 距离左或右工作区边缘 <= 12px（逻辑像素，按 DPI 缩放）即命中，等距时优先左边。
    """
    wl, _wt, wr, _wb = map(int, work_area)
    eff_scale = max(1.0, float(scale or 1.0))
    thresh = int(round(max(0, int(threshold_dip)) * eff_scale))
    cx = max(wl, min(int(x), max(wl, wr - int(w))))

    distances = {
        "left": max(0, cx - wl),
        "right": max(0, wr - (cx + int(w))),
    }
    candidates = [
        (dist, _EDGE_PRIORITY[edge], edge)
        for edge, dist in distances.items()
        if dist <= thresh
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda item: (item[0], item[1]))
    return candidates[0][2]


def find_nearest_work_edge(
    x: int,
    y: int,
    w: int,
    h: int,
    work_area: tuple[int, int, int, int],
) -> str:
    """计算距离悬浮窗最近的左或右工作区边缘（等距时优先左边）。"""
    wl, _wt, wr, _wb = map(int, work_area)
    cx = max(wl, min(int(x), max(wl, wr - int(w))))
    distances = {
        "left": max(0, cx - wl),
        "right": max(0, wr - (cx + int(w))),
    }
    return min(distances.keys(), key=lambda edge: (distances[edge], _EDGE_PRIORITY[edge]))


def compute_edge_dock_geometry(
    ex: int,
    ey: int,
    w: int,
    h: int,
    edge: str,
    work_area: tuple[int, int, int, int],
    scale: float = 1.0,
    peek_dip: int = AUTO_HIDE_PEEK_DIP,
) -> dict[str, tuple[int, ...]]:
    """计算左/右贴边方向下的展开坐标、缩回坐标及精准贴合胶囊条的露边感应热区。"""
    wl, wt, wr, wb = map(int, work_area)
    eff_scale = max(1.0, float(scale or 1.0))
    ww = max(1, int(w))
    hh = max(1, int(h))
    peek = max(4, min(min(ww, hh), int(round(max(1, int(peek_dip)) * eff_scale))))
    cap_len = min(max(12, int(round(AUTO_HIDE_CAPSULE_LEN_DIP * eff_scale))), max(12, hh))
    hy_pad = max(2, int(round(2 * eff_scale)))
    ry0 = max(0, int(math.floor((hh - cap_len) / 2.0)) - hy_pad)
    ry1 = min(hh, int(math.ceil((hh + cap_len) / 2.0)) + hy_pad)

    ny = max(wt, min(int(ey), max(wt, wb - hh)))

    if edge == "left":
        nx = wl
        cx, cy = wl - ww + peek, ny
        hot_screen = (wl, ny + ry0, wl + peek, ny + ry1)
        hot_local = (ww - peek, ry0, ww, ry1)
    elif edge == "right":
        nx = max(wl, wr - ww)
        cx, cy = wr - peek, ny
        hot_screen = (wr - peek, ny + ry0, wr, ny + ry1)
        hot_local = (0, ry0, peek, ry1)
    else:
        raise ValueError(f"仅支持左右贴边方向，收到: {edge}")

    return {
        "expanded_pos": (int(nx), int(ny)),
        "collapsed_pos": (int(cx), int(cy)),
        "hot_zone_screen": tuple(map(int, hot_screen)),
        "hot_zone_local": tuple(map(int, hot_local)),
    }


def resolve_capsule_battery_state(
    items: list[FloatingDeviceItem],
    is_dark: bool,
) -> dict[str, object]:
    """根据「方式一」解析缩回竖向胶囊条的代表设备、液面比例与主题/预警色。

    - 指定设备模式（单条目）：直接显示该设备电量比例与状态色；
    - 自动/多设备模式：取当前有效电量最低的在线设备；无有效电量时显示低调中性灰。
    """
    pal = _floating_palette(is_dark)
    track_rgba = (210, 218, 230, 86) if is_dark else (48, 56, 70, 76)

    picked: Optional[FloatingDeviceItem] = None
    if len(items) == 1:
        picked = items[0]
    elif len(items) > 1:
        valid = [it for it in items if not it.is_inactive and it.percent is not None]
        if valid:
            picked = min(
                valid,
                key=lambda it: (
                    max(0, min(100, int(it.percent or 0))),
                    1 if (it.charging or it.full) else 0,
                ),
            )
        else:
            picked = items[0]

    if picked is None or picked.is_inactive or picked.percent is None:
        return {
            "ratio": 1.0,
            "inactive": True,
            "fill_rgb": pal["muted"],
            "fill_alpha": 160,
            "track_rgba": track_rgba,
            "device_id": picked.device_id if picked is not None else "_empty",
            "percent": None,
        }

    pct = max(0, min(100, int(picked.percent)))
    _, bar_rgb = _floating_item_colors(picked, pal)
    return {
        "ratio": max(0.0, min(1.0, float(pct) / 100.0)),
        "inactive": False,
        "fill_rgb": bar_rgb,
        "fill_alpha": 248,
        "track_rgba": track_rgba,
        "device_id": picked.device_id,
        "percent": pct,
    }


def render_edge_capsule_pil(
    w: int,
    h: int,
    edge: str,
    items: list[FloatingDeviceItem],
    is_dark: bool,
    *,
    scale: float = 1.0,
    opacity: float = 0.92,
) -> Image.Image:
    """渲染缩回态 32 位 RGBA 竖向胶囊条：
    - 仅支持 left / right 两侧贴边，整窗其余区域全透明（零大灰框）；
    - 4px × 30px（逻辑像素，按 DPI 缩放）底槽代表 100% 满格容量；
    - 满电 100% 从底到顶整条填满绿色、上下零空隙；电量下降严格贴底向上液面填充，上方清晰露出底槽。
    """
    if edge not in _EDGE_PRIORITY:
        raise ValueError(f"仅支持左右贴边方向，收到: {edge}")
    ww = max(8, int(w))
    hh = max(8, int(h))
    eff_scale = max(1.0, float(scale or 1.0))
    eff_op = max(0.4, min(1.0, float(opacity)))
    peek = max(4, min(min(ww, hh), int(round(AUTO_HIDE_PEEK_DIP * eff_scale))))
    thick = max(3, min(peek, int(round(AUTO_HIDE_CAPSULE_THICK_DIP * eff_scale))))
    cap_len = min(max(12, int(round(AUTO_HIDE_CAPSULE_LEN_DIP * eff_scale))), max(12, hh))
    hy_pad = max(2, int(round(2 * eff_scale)))
    hot_y0 = max(0, int(math.floor((hh - cap_len) / 2.0)) - hy_pad)
    hot_y1 = min(hh, int(math.ceil((hh + cap_len) / 2.0)) + hy_pad)

    if edge == "left":
        lx0, lx1 = ww - peek, ww
    else:
        lx0, lx1 = 0, peek

    base = Image.new("RGBA", (ww, hh), (0, 0, 0, 0))
    hot_draw = ImageDraw.Draw(base)
    # 仅在紧贴胶囊条的 6px 露边热区内使用 alpha=1 隐形感应底，彻底杜绝外层多余大框
    hot_draw.rectangle((lx0, hot_y0, max(lx0, lx1 - 1), max(hot_y0, hot_y1 - 1)), fill=(0, 0, 0, 1))

    state = resolve_capsule_battery_state(items, is_dark)
    track_rgb = state["track_rgba"][:3]
    track_a = max(32, min(255, int(round(state["track_rgba"][3] * eff_op))))
    fill_rgb = state["fill_rgb"]
    fill_a = max(64, min(255, int(round(int(state["fill_alpha"]) * eff_op))))
    ratio = float(state["ratio"])
    inactive = bool(state["inactive"])

    cx0 = lx0 + (peek - thick) / 2.0
    cy0 = (hh - cap_len) / 2.0

    # 在胶囊局部区域使用 8x 超采样，保证圆角边缘丝滑、满电上下零空隙、液面截线精准平直
    ss = 8
    pad_x = 1
    pad_y = 1
    bx0 = max(0, int(math.floor(cx0)) - pad_x)
    by0 = max(0, int(math.floor(cy0)) - pad_y)
    bx1 = min(ww, int(math.ceil(cx0 + thick)) + pad_x)
    by1 = min(hh, int(math.ceil(cy0 + cap_len)) + pad_y)
    bw = max(1, bx1 - bx0)
    bh = max(1, by1 - by0)

    hi_w, hi_h = bw * ss, bh * ss
    rx0 = int(round((cx0 - bx0) * ss))
    ry0 = int(round((cy0 - by0) * ss))
    rx1 = max(rx0 + ss, int(round((cx0 + thick - bx0) * ss)) - 1)
    ry1 = max(ry0 + ss, int(round((cy0 + cap_len - by0) * ss)) - 1)
    rad = max(ss, int(round((rx1 - rx0 + 1) / 2.0)))

    capsule_mask = Image.new("L", (hi_w, hi_h), 0)
    ImageDraw.Draw(capsule_mask).rounded_rectangle((rx0, ry0, rx1, ry1), radius=rad, fill=255)

    hi = Image.new("RGBA", (hi_w, hi_h), (0, 0, 0, 0))
    if inactive or ratio >= 0.999:
        # 100% 满电或中性灰状态直接用整条胶囊遮罩 100% 填满，上下零空隙
        fill_layer = Image.new("RGBA", (hi_w, hi_h), (*fill_rgb, fill_a))
        hi.paste(fill_layer, (0, 0), capsule_mask)
    else:
        track_layer = Image.new("RGBA", (hi_w, hi_h), (*track_rgb, track_a))
        hi.paste(track_layer, (0, 0), capsule_mask)
        if ratio > 0.005:
            total_h = ry1 - ry0 + 1
            fill_h = max(ss, int(round(total_h * ratio)))
            fy0 = max(ry0, ry1 - fill_h + 1)
            level_clip = Image.new("L", (hi_w, hi_h), 0)
            ImageDraw.Draw(level_clip).rectangle((rx0, fy0, rx1, ry1), fill=255)
            liquid_mask = ImageChops.darker(capsule_mask, level_clip)
            fill_layer = Image.new("RGBA", (hi_w, hi_h), (*fill_rgb, fill_a))
            hi.paste(fill_layer, (0, 0), liquid_mask)

    cap_img = hi.resize((bw, bh), Image.Resampling.LANCZOS)
    base.alpha_composite(cap_img, dest=(bx0, by0))
    return base


def _clear_dwm_border_for_capsule_ui(hwnd: int) -> None:
    """缩回胶囊态时关闭 Win11/Win10 DWM 非客户区边框、圆角与阴影，彻底消除外层多余大灰框。"""
    if sys.platform != "win32" or not is_own_process_window(hwnd):
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        ncrp_disabled = ctypes.c_int(1)  # DWMNCRP_DISABLED
        dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 2, ctypes.byref(ncrp_disabled), ctypes.sizeof(ncrp_disabled))
        if is_windows_11():
            no_round = ctypes.c_int(1)  # DWMWCP_DONOTROUND
            dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(no_round), ctypes.sizeof(no_round))
            no_border = ctypes.c_uint(0xFFFFFFFE)  # DWMWA_COLOR_NONE
            dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 34, ctypes.byref(no_border), ctypes.sizeof(no_border))
    except Exception:
        pass


def _set_window_rect_rgn_ui(hwnd: int, lx0: int, ly0: int, lx1: int, ly1: int) -> bool:
    """将自身窗口区域裁剪为指定局部矩形（用于缩回态精准限制 6px 露边热区，绝不遮挡任务栏）。"""
    if not is_own_process_window(hwnd):
        return False
    try:
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        gdi32.CreateRectRgn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        gdi32.CreateRectRgn.restype = wintypes.HRGN
        gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        gdi32.DeleteObject.restype = wintypes.BOOL
        user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN, wintypes.BOOL]
        user32.SetWindowRgn.restype = ctypes.c_int
        hrgn = gdi32.CreateRectRgn(int(lx0), int(ly0), int(lx1), int(ly1))
        if not hrgn:
            return False
        if not user32.SetWindowRgn(wintypes.HWND(hwnd), hrgn, True):
            gdi32.DeleteObject(hrgn)
            return False
        return True
    except Exception:
        return False


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_ubyte),
        ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte),
        ("AlphaFormat", ctypes.c_ubyte),
    ]


def _apply_layered_bitmap_ui(
    hwnd: int,
    pil_img: Image.Image,
    dst_x: int,
    dst_y: int,
    *,
    reset_layered: bool = False,
) -> bool:
    """使用 32 位预乘 Alpha DIB + UpdateLayeredWindow 原子更新缩回态极细胶囊位图。"""
    if not is_own_process_window(hwnd):
        return False
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    hw = wintypes.HWND(hwnd)
    hdc_screen = None
    hdc_mem = None
    hbmp = None
    old_bmp = None
    try:
        if reset_layered:
            GWL_EXSTYLE = -20
            user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.GetWindowLongW.restype = wintypes.LONG
            user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
            user32.SetWindowLongW.restype = wintypes.LONG
            cur = int(user32.GetWindowLongW(hw, GWL_EXSTYLE)) & 0xFFFFFFFF
            user32.SetWindowLongW(hw, GWL_EXSTYLE, ctypes.c_long(cur & ~WS_EX_LAYERED).value)
            apply_non_activating_tool_style(hwnd, layered=True)

        w, h = pil_img.size
        raw = pil_img.convert("RGBa").tobytes("raw", "BGRa")
        bmi = _BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.biWidth = w
        bmi.biHeight = -h  # 自顶向下 DIB
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0  # BI_RGB

        hdc_screen = user32.GetDC(wintypes.HWND(0))
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        bits = ctypes.c_void_p()
        gdi32.CreateDIBSection.argtypes = [
            wintypes.HDC,
            ctypes.c_void_p,
            wintypes.UINT,
            ctypes.POINTER(ctypes.c_void_p),
            wintypes.HANDLE,
            wintypes.DWORD,
        ]
        gdi32.CreateDIBSection.restype = wintypes.HBITMAP
        hbmp = gdi32.CreateDIBSection(hdc_mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        if not hbmp or not bits.value:
            return False
        ctypes.memmove(bits.value, raw, len(raw))

        gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        gdi32.SelectObject.restype = wintypes.HGDIOBJ
        old_bmp = gdi32.SelectObject(hdc_mem, hbmp)

        pt_dst = wintypes.POINT(int(dst_x), int(dst_y))
        sz = wintypes.SIZE(w, h)
        pt_src = wintypes.POINT(0, 0)
        blend = _BLENDFUNCTION(0, 0, 255, 1)  # AC_SRC_OVER / AC_SRC_ALPHA
        user32.UpdateLayeredWindow.argtypes = [
            wintypes.HWND,
            wintypes.HDC,
            ctypes.POINTER(wintypes.POINT),
            ctypes.POINTER(wintypes.SIZE),
            wintypes.HDC,
            ctypes.POINTER(wintypes.POINT),
            wintypes.COLORREF,
            ctypes.POINTER(_BLENDFUNCTION),
            wintypes.DWORD,
        ]
        user32.UpdateLayeredWindow.restype = wintypes.BOOL
        return bool(
            user32.UpdateLayeredWindow(
                hw,
                hdc_screen,
                ctypes.byref(pt_dst),
                ctypes.byref(sz),
                hdc_mem,
                ctypes.byref(pt_src),
                0,
                ctypes.byref(blend),
                2,  # ULW_ALPHA
            )
        )
    except Exception:
        return False
    finally:
        try:
            if hdc_mem and old_bmp:
                gdi32.SelectObject(hdc_mem, old_bmp)
        except Exception:
            pass
        try:
            if hbmp:
                gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
                gdi32.DeleteObject(hbmp)
        except Exception:
            pass
        try:
            if hdc_mem:
                gdi32.DeleteDC(hdc_mem)
        except Exception:
            pass
        try:
            if hdc_screen:
                user32.ReleaseDC(wintypes.HWND(0), hdc_screen)
        except Exception:
            pass


def _reset_lwa_mode_ui(hwnd: int, opacity: float) -> None:
    """从 UpdateLayeredWindow 切回传统 Paint + SetLayeredWindowAttributes 模式。"""
    if not is_own_process_window(hwnd):
        return
    try:
        user32 = ctypes.windll.user32
        hw = wintypes.HWND(hwnd)
        GWL_EXSTYLE = -20
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = wintypes.LONG
        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
        user32.SetWindowLongW.restype = wintypes.LONG
        cur = int(user32.GetWindowLongW(hw, GWL_EXSTYLE)) & 0xFFFFFFFF
        user32.SetWindowLongW(hw, GWL_EXSTYLE, ctypes.c_long(cur & ~WS_EX_LAYERED).value)
        set_layered_window_alpha(hwnd, opacity)
    except Exception:
        pass


def snap_floating_position(
    x: int,
    y: int,
    w: int,
    h: int,
    work_area: tuple[int, int, int, int],
    scale: float = 1.0,
    auto_hide_edge: bool = False,
) -> tuple[int, int]:
    """拖拽松手后执行工作区钳制与边缘磁性吸附（保留用户自由定位与贴边自动隐藏吸附语义）。"""
    wl, wt, wr, wb = map(int, work_area)
    nx = max(wl, min(int(x), max(wl, wr - w)))
    ny = max(wt, min(int(y), max(wt, wb - h)))

    if auto_hide_edge:
        edge = detect_dock_edge(nx, ny, w, h, work_area, scale=scale)
        if edge == "left":
            nx = wl
        elif edge == "right":
            nx = max(wl, wr - w)
        return (nx, ny)

    margin = int(round(EDGE_MARGIN * max(1.0, float(scale or 1.0))))
    snap = int(round(SNAP_THRESHOLD * max(1.0, float(scale or 1.0))))

    if abs(nx - (wl + margin)) <= snap or nx < wl + margin:
        nx = wl + margin
    elif abs((nx + w) - (wr - margin)) <= snap or (nx + w) > wr - margin:
        nx = max(wl, wr - w - margin)

    if abs(ny - (wt + margin)) <= snap or ny < wt + margin:
        ny = wt + margin
    elif abs((ny + h) - (wb - margin)) <= snap or (ny + h) > wb - margin:
        ny = max(wt, wb - h - margin)

    return (nx, ny)


class DesktopFloatingWidget:
    """统一 Windows 原生电池风格的桌面悬浮窗（单/多设备圆角进度条、零焦点抢占、Win10/11 通用）。"""

    SIZE_MAP = {
        "small": (204, 56),
        "medium": (232, 64),
        "large": (262, 70),
    }

    def __init__(
        self,
        get_native_host: Callable[[], object],
        get_work_area: Callable[[], tuple[int, int, int, int]],
        get_dpi_scale: Callable[[], float],
        on_position_saved: Callable[[int, int], None],
        on_double_click: Callable[[], None],
        get_work_area_for_rect: Optional[
            Callable[[int, int, int, int], tuple[tuple[int, int, int, int], float]]
        ] = None,
        on_dock_edge_changed: Optional[Callable[[str], None]] = None,
        get_language: Optional[Callable[[], str]] = None,
        on_session_ending: Optional[Callable[[], object]] = None,
    ) -> None:
        self._get_host = get_native_host
        self._get_work_area = get_work_area
        self._get_dpi_scale = get_dpi_scale
        self._on_position_saved = on_position_saved
        self._on_double_click = on_double_click
        self._get_work_area_for_rect = get_work_area_for_rect
        self._on_dock_edge_changed = on_dock_edge_changed
        self._get_language = get_language or (lambda: "zh-CN")
        self._on_session_ending = on_session_ending
        self._lock = threading.Lock()
        self._form = None
        self._tooltip = None
        self._bar_timer = None
        self._fade_timer = None
        self._edge_timer = None
        self._slide_timer = None
        self._items: list[FloatingDeviceItem] = []
        self._size_key: str = "medium"
        self._metrics: dict[str, int] = {}
        self._is_dark: bool = False
        self._scale: float = 1.0
        self._bar_ratios: dict[str, float] = {}
        self._bar_targets: dict[str, float] = {}
        self._last_tooltip_text = ""
        self._last_layout_sig = None
        self._last_style_sig = None
        self._last_content_sig = None
        self._font_cache: OrderedDict[tuple[str, int], object] = OrderedDict()
        self._icon_cache: OrderedDict[tuple[str, str, int, bool, bool, float], object] = OrderedDict()
        self._suppressed_by_fullscreen = False
        self._locked = True
        self._dragging = False
        self._in_drag_move = False
        self._drag_moved = False
        self._last_press_moved = False
        self._position_revision = 0
        self._drag_origin_cursor = (0, 0)
        self._drag_origin_form = (0, 0)
        self._bound_drag_handlers: list[tuple[object, str, object]] = []
        self._pending_sync_args: Optional[tuple] = None
        self._auto_hide_edge = False
        self._dock_edge: Optional[str] = None
        self._edge_state: str = "expanded"  # expanded | collapsing | collapsed | expanding
        self._normal_pos: tuple[int, int] = (0, 0)
        self._expanded_pos: tuple[int, int] = (0, 0)
        self._collapsed_pos: tuple[int, int] = (0, 0)
        self._hot_zone_screen: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._hot_zone_local: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._work_area_cache: tuple[int, int, int, int] = (0, 0, 1920, 1080)
        self._edge_leave_since: Optional[float] = None
        self._edge_hover_since: Optional[float] = None
        self._layered_bitmap_active = False
        self._user_undocked_by_drag = False
        self._animations_enabled = True
        self._target_opacity = 0.92
        self._current_size: tuple[int, int] = (232, 64)

    def _run_on_ui(self, fn: Callable[[], None]) -> None:
        if is_os_shutting_down():
            return
        host = self._get_host() or self._form
        if host is None:
            return
        try:
            from System import Action

            if host.IsDisposed or not host.IsHandleCreated:
                return
            if getattr(host, "InvokeRequired", False):
                host.BeginInvoke(Action(fn))
            else:
                fn()
        except Exception:
            logging.getLogger(__name__).exception("悬浮窗 UI 调度失败")

    @staticmethod
    def _is_form_usable(form) -> bool:
        if form is None:
            return False
        try:
            if getattr(form, "IsDisposed", False):
                return False
            if hasattr(form, "IsHandleCreated") and not form.IsHandleCreated:
                return False
            return True
        except Exception:
            return False

    @staticmethod
    def _move_hwnd_noactivate(form, nx: int, ny: int) -> bool:
        """真实 Win32 句柄下以原生 SetWindowPos(SWP_NOACTIVATE) 轻量化移动，避免高回报率鼠标在 Win10 引发布局/激活开销。"""
        if sys.platform != "win32":
            return False
        try:
            handle = getattr(form, "Handle", None)
            if handle is None:
                return False
            hwnd = int(handle.ToInt64()) if hasattr(handle, "ToInt64") else int(handle)
            if not is_own_process_window(hwnd):
                return False
            user32 = ctypes.windll.user32
            hw = wintypes.HWND(hwnd)
            user32.SetWindowPos.argtypes = [
                wintypes.HWND,
                wintypes.HWND,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.UINT,
            ]
            user32.SetWindowPos.restype = wintypes.BOOL
            return bool(
                user32.SetWindowPos(
                    hw,
                    wintypes.HWND(0),
                    int(nx),
                    int(ny),
                    0,
                    0,
                    SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER,
                )
            )
        except Exception:
            return False

    def _set_tooltip_active_ui(self, active: bool) -> None:
        tt = self._tooltip
        if tt is None:
            return
        try:
            if hasattr(tt, "Active"):
                tt.Active = bool(active)
        except Exception:
            pass

    def _unbind_drag_events_ui(self) -> None:
        handlers = self._bound_drag_handlers
        self._bound_drag_handlers = []
        for form, ev_name, fn in handlers:
            try:
                if getattr(form, "IsDisposed", False):
                    continue
                ev = getattr(form, ev_name, None)
                if ev is not None:
                    ev -= fn
            except Exception:
                pass

    def _resolve_work_area_and_scale(
        self,
        x: Optional[int] = None,
        y: Optional[int] = None,
        w: Optional[int] = None,
        h: Optional[int] = None,
    ) -> tuple[tuple[int, int, int, int], float]:
        if self._get_work_area_for_rect is not None and x is not None and y is not None:
            try:
                wa, sc = self._get_work_area_for_rect(int(x), int(y), int(w or 200), int(h or 60))
                return tuple(map(int, wa)), max(1.0, float(sc or 1.0))
            except Exception:
                pass
        return tuple(map(int, self._get_work_area())), max(1.0, float(self._get_dpi_scale() or 1.0))

    def _move_form_pos_noactivate(self, form, nx: int, ny: int) -> None:
        if self._move_hwnd_noactivate(form, nx, ny):
            return
        try:
            from System.Drawing import Point

            form.Location = Point(int(nx), int(ny))
        except Exception:
            pass

    def _stop_slide_timer_ui(self) -> None:
        tmr = self._slide_timer
        self._slide_timer = None
        if tmr is not None:
            try:
                tmr.Stop()
                tmr.Dispose()
            except Exception:
                pass

    def _stop_edge_timers_ui(self) -> None:
        self._stop_slide_timer_ui()
        tmr = self._edge_timer
        self._edge_timer = None
        if tmr is not None:
            try:
                tmr.Stop()
                tmr.Dispose()
            except Exception:
                pass
        self._edge_leave_since = None
        self._edge_hover_since = None

    def _refresh_dock_geometry_ui(
        self,
        ex: int,
        ey: int,
        w: int,
        h: int,
        work_area: tuple[int, int, int, int],
        scale: float,
        dock_edge_override: Optional[str] = None,
    ) -> Optional[str]:
        self._work_area_cache = tuple(map(int, work_area))
        self._current_size = (max(1, int(w)), max(1, int(h)))
        self._normal_pos = (int(ex), int(ey))
        if not self._auto_hide_edge:
            self._dock_edge = None
            self._expanded_pos = (int(ex), int(ey))
            self._collapsed_pos = (int(ex), int(ey))
            self._hot_zone_screen = (0, 0, 0, 0)
            self._hot_zone_local = (0, 0, 0, 0)
            return None
        edge = dock_edge_override if dock_edge_override in _EDGE_PRIORITY else detect_dock_edge(ex, ey, w, h, work_area, scale=scale)
        self._dock_edge = edge
        if edge is None:
            self._expanded_pos = (int(ex), int(ey))
            self._collapsed_pos = (int(ex), int(ey))
            self._hot_zone_screen = (0, 0, 0, 0)
            self._hot_zone_local = (0, 0, 0, 0)
            return None
        geom = compute_edge_dock_geometry(ex, ey, w, h, edge, work_area, scale=scale)
        self._expanded_pos = geom["expanded_pos"]  # type: ignore[assignment]
        self._collapsed_pos = geom["collapsed_pos"]  # type: ignore[assignment]
        self._hot_zone_screen = geom["hot_zone_screen"]  # type: ignore[assignment]
        self._hot_zone_local = geom["hot_zone_local"]  # type: ignore[assignment]
        return edge

    def _apply_collapsed_visuals_ui(self) -> None:
        form = self._form
        if not self._is_form_usable(form) or not self._dock_edge:
            return
        w, h = self._current_size
        cx, cy = self._collapsed_pos
        self._move_form_pos_noactivate(form, cx, cy)
        handle = getattr(form, "Handle", None)
        if handle is None:
            return
        hwnd = int(handle.ToInt64()) if hasattr(handle, "ToInt64") else int(handle)
        if not is_own_process_window(hwnd):
            return
        _clear_dwm_border_for_capsule_ui(hwnd)
        lx0, ly0, lx1, ly1 = self._hot_zone_local
        _set_window_rect_rgn_ui(hwnd, lx0, ly0, lx1, ly1)
        pil_img = render_edge_capsule_pil(
            w,
            h,
            self._dock_edge,
            self._items,
            self._is_dark,
            scale=self._scale,
            opacity=self._target_opacity,
        )
        try:
            if _apply_layered_bitmap_ui(hwnd, pil_img, cx, cy, reset_layered=(not self._layered_bitmap_active)):
                self._layered_bitmap_active = True
        finally:
            try:
                pil_img.close()
            except Exception:
                pass

    def _ensure_expanded_visuals_ui(self) -> None:
        form = self._form
        if not self._is_form_usable(form):
            self._layered_bitmap_active = False
            return
        handle = getattr(form, "Handle", None)
        hwnd = 0
        if handle is not None:
            hwnd = int(handle.ToInt64()) if hasattr(handle, "ToInt64") else int(handle)
        was_bitmap = self._layered_bitmap_active
        self._layered_bitmap_active = False
        pal = _floating_palette(self._is_dark)
        if hwnd and is_own_process_window(hwnd):
            try:
                user32 = ctypes.windll.user32
                user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN, wintypes.BOOL]
                user32.SetWindowRgn.restype = ctypes.c_int
                user32.SetWindowRgn(wintypes.HWND(hwnd), wintypes.HRGN(0), True)
            except Exception:
                pass
            if was_bitmap:
                _reset_lwa_mode_ui(hwnd, self._target_opacity)
            else:
                apply_non_activating_tool_style(hwnd, layered=True)
                set_layered_window_alpha(hwnd, self._target_opacity)
            apply_window_rounded_corners(hwnd, radius_dip=FLOATING_RADIUS_DIP, scale=self._scale)
            _apply_win11_border_color_rgb(hwnd, pal["border"])
        try:
            try:
                from System.Drawing import Color

                form.BackColor = Color.FromArgb(*pal["bg"])
            except Exception:
                pass
            try:
                form.Invalidate(True)
            except TypeError:
                form.Invalidate()
            if hasattr(form, "Update"):
                form.Update()
            if hwnd and is_own_process_window(hwnd):
                RDW_INVALIDATE = 0x0001
                RDW_ERASE = 0x0004
                RDW_ALLCHILDREN = 0x0080
                RDW_UPDATENOW = 0x0100
                RDW_FRAME = 0x0400
                ctypes.windll.user32.RedrawWindow(
                    wintypes.HWND(hwnd),
                    None,
                    None,
                    RDW_INVALIDATE | RDW_ERASE | RDW_FRAME | RDW_ALLCHILDREN | RDW_UPDATENOW,
                )
        except Exception:
            pass

    def _enter_collapsed_ui(self) -> None:
        self._stop_slide_timer_ui()
        if not self._auto_hide_edge or not self._dock_edge or self._dragging:
            return
        self._edge_state = "collapsed"
        self._edge_hover_since = None
        self._edge_leave_since = None
        self._set_tooltip_active_ui(False)
        self._apply_collapsed_visuals_ui()

    def _finish_expand_ui(self) -> None:
        self._stop_slide_timer_ui()
        self._edge_state = "expanded"
        self._edge_hover_since = None
        self._edge_leave_since = None
        if self._is_form_usable(self._form):
            ex, ey = self._expanded_pos
            self._move_form_pos_noactivate(self._form, ex, ey)
            self._ensure_expanded_visuals_ui()
        self._set_tooltip_active_ui(not self._dragging)

    def _start_slide_ui(self, target_x: int, target_y: int, on_done: Callable[[], None]) -> None:
        self._stop_slide_timer_ui()
        form = self._form
        if not self._is_form_usable(form):
            return
        if not self._animations_enabled:
            self._move_form_pos_noactivate(form, target_x, target_y)
            on_done()
            return
        try:
            import System.Windows.Forms as WinForms

            start_x = int(form.Location.X)
            start_y = int(form.Location.Y)
            if (start_x, start_y) == (int(target_x), int(target_y)):
                on_done()
                return
            start_t = time.monotonic()
            dur_s = max(0.05, float(AUTO_HIDE_SLIDE_DURATION_MS) / 1000.0)
            tmr = WinForms.Timer()
            tmr.Interval = 16

            def _tick(_s, _e) -> None:
                if self._form is not form or not self._is_form_usable(form) or self._dragging:
                    self._stop_slide_timer_ui()
                    return
                prog = min(1.0, (time.monotonic() - start_t) / dur_s)
                eased = 1.0 - (1.0 - prog) ** 3
                nx = int(round(start_x + (int(target_x) - start_x) * eased))
                ny = int(round(start_y + (int(target_y) - start_y) * eased))
                self._move_form_pos_noactivate(form, nx, ny)
                if prog >= 1.0:
                    on_done()

            tmr.Tick += _tick
            self._slide_timer = tmr
            tmr.Start()
        except Exception:
            self._move_form_pos_noactivate(form, target_x, target_y)
            on_done()

    def _start_collapse_ui(self) -> None:
        if self._dragging or not self._auto_hide_edge or not self._dock_edge:
            return
        self._edge_state = "collapsing"
        self._edge_leave_since = None
        self._set_tooltip_active_ui(False)
        cx, cy = self._collapsed_pos
        self._start_slide_ui(cx, cy, self._enter_collapsed_ui)

    def _start_expand_ui(self) -> None:
        if not self._is_form_usable(self._form):
            return
        self._edge_hover_since = None
        self._edge_leave_since = None
        # 必须在调用 _ensure_expanded_visuals_ui 前切换 _edge_state，确保 _on_paint 立即同步重绘完整卡片
        self._edge_state = "expanding"
        self._layered_bitmap_active = False
        self._ensure_expanded_visuals_ui()
        ex, ey = self._expanded_pos
        self._start_slide_ui(ex, ey, self._finish_expand_ui)

    def _step_edge_hover_state(
        self,
        cursor_pos: tuple[int, int],
        now: Optional[float] = None,
        *,
        fullscreen_active: Optional[bool] = None,
    ) -> str:
        """贴边自动隐藏与移入滑出状态机（供 WinForms 定时器与确定性单测共同调用）。"""
        if not self._auto_hide_edge or not self._dock_edge or self._dragging:
            self._edge_leave_since = None
            self._edge_hover_since = None
            return "noop"
        if fullscreen_active is None:
            fullscreen_active = is_exclusive_fullscreen_active()
        if fullscreen_active:
            self._edge_leave_since = None
            self._edge_hover_since = None
            return "noop"

        t_now = time.monotonic() if now is None else float(now)
        mx, my = int(cursor_pos[0]), int(cursor_pos[1])
        w, h = self._current_size
        ex, ey = self._expanded_pos

        if self._edge_state == "expanded":
            inside_expanded = (ex <= mx < ex + w) and (ey <= my < ey + h)
            if inside_expanded:
                self._edge_leave_since = None
                return "stay_expanded"
            if self._edge_leave_since is None:
                self._edge_leave_since = t_now
                return "wait_collapse"
            if (t_now - self._edge_leave_since) * 1000.0 >= AUTO_HIDE_COLLAPSE_DELAY_MS:
                self._edge_leave_since = None
                self._start_collapse_ui()
                return "start_collapse"
            return "wait_collapse"

        if self._edge_state == "collapsed":
            hx0, hy0, hx1, hy1 = self._hot_zone_screen
            inside_hot = (hx0 <= mx < hx1) and (hy0 <= my < hy1)
            if inside_hot:
                if self._edge_hover_since is None:
                    self._edge_hover_since = t_now
                    return "wait_expand"
                if (t_now - self._edge_hover_since) * 1000.0 >= AUTO_HIDE_EXPAND_DELAY_MS:
                    self._edge_hover_since = None
                    self._start_expand_ui()
                    return "start_expand"
                return "wait_expand"
            self._edge_hover_since = None
            return "stay_collapsed"

        if self._edge_state == "collapsing":
            form = self._form
            if self._is_form_usable(form):
                fx, fy = int(form.Location.X), int(form.Location.Y)
                hx0, hy0, hx1, hy1 = self._hot_zone_screen
                if (fx <= mx < fx + w and fy <= my < fy + h) or (hx0 <= mx < hx1 and hy0 <= my < hy1):
                    self._start_expand_ui()
                    return "reverse_expand"
        return "sliding"

    def _start_edge_timer_ui(self) -> None:
        if not self._auto_hide_edge or not self._dock_edge or self._edge_timer is not None:
            return
        try:
            import System.Windows.Forms as WinForms

            tmr = WinForms.Timer()
            tmr.Interval = 40

            def _tick(_s, _e) -> None:
                try:
                    if not self._is_form_usable(self._form) or not self._auto_hide_edge or not self._dock_edge:
                        self._stop_edge_timers_ui()
                        return
                    pos = WinForms.Cursor.Position
                    self._step_edge_hover_state((int(pos.X), int(pos.Y)))
                except Exception:
                    pass

            tmr.Tick += _tick
            self._edge_timer = tmr
            tmr.Start()
        except Exception:
            pass

    def _finish_drag_ui(self, form, *, persist: bool) -> None:
        if form is not self._form or not self._dragging:
            return
        moved = self._drag_moved
        self._dragging = False
        self._in_drag_move = False
        self._last_press_moved = moved
        self._drag_moved = False
        try:
            # 先清空拖动标志再释放捕获，确保重入的 MouseCaptureChanged 立即安全返回
            if self._is_form_usable(form) and getattr(form, "Capture", False):
                form.Capture = False
        except Exception:
            logging.getLogger(__name__).exception("释放悬浮窗鼠标捕获失败")
        finally:
            self._set_tooltip_active_ui(True)

        if persist and moved and self._is_form_usable(form):
            try:
                from System.Drawing import Point

                work_area, drag_scale = self._resolve_work_area_and_scale(
                    form.Location.X, form.Location.Y, form.Width, form.Height,
                )
                self._scale = drag_scale
                wl, wt, wr, wb = map(int, work_area)
                raw_x = max(wl, min(int(form.Location.X), max(wl, wr - form.Width)))
                raw_y = max(wt, min(int(form.Location.Y), max(wt, wb - form.Height)))
                edge = detect_dock_edge(raw_x, raw_y, form.Width, form.Height, work_area, scale=drag_scale) if self._auto_hide_edge else None
                # 持久化到 config.json 的永远是正常标准边距坐标，绝不写入 0px 死贴边或缩回坐标
                norm_x, norm_y = snap_floating_position(
                    raw_x, raw_y, form.Width, form.Height,
                    work_area, scale=drag_scale, auto_hide_edge=False,
                )
                self._refresh_dock_geometry_ui(norm_x, norm_y, form.Width, form.Height, work_area, drag_scale, dock_edge_override=edge)
                sx, sy = self._expanded_pos if edge is not None else (norm_x, norm_y)
                self._move_form_pos_noactivate(form, sx, sy)
                if getattr(form.Location, "X", sx) != sx or getattr(form.Location, "Y", sy) != sy:
                    form.Location = Point(sx, sy)
                self._edge_state = "expanded"
                self._edge_leave_since = None
                self._edge_hover_since = None
                self._user_undocked_by_drag = bool(self._auto_hide_edge and edge is None)
                if edge is not None:
                    self._start_edge_timer_ui()
                else:
                    self._stop_edge_timers_ui()
                if self._last_layout_sig is not None and len(self._last_layout_sig) >= 4:
                    self._last_layout_sig = (
                        self._last_layout_sig[0],
                        self._last_layout_sig[1],
                        norm_x,
                        norm_y,
                        *self._last_layout_sig[4:],
                    )
                self._position_revision += 1
                self._on_position_saved(norm_x, norm_y)
                if self._on_dock_edge_changed is not None:
                    self._on_dock_edge_changed(edge or "")
            except Exception:
                logging.getLogger(__name__).exception("悬浮窗拖动结束保存位置失败")
        elif self._auto_hide_edge and self._dock_edge:
            self._start_edge_timer_ui()

        pending = self._pending_sync_args
        self._pending_sync_args = None
        if pending is not None and self._form is not None and not getattr(self._form, "IsDisposed", False):
            try:
                self.sync(*pending)
            except Exception:
                logging.getLogger(__name__).exception("悬浮窗拖动后补齐状态同步失败")

    def _set_locked_ui(self, locked: bool) -> None:
        if locked and self._form is not None:
            self._finish_drag_ui(self._form, persist=True)
        self._locked = bool(locked)

    def _bind_drag_events_ui(self, form, forms) -> None:
        self._unbind_drag_events_ui()

        def _get_point_cls():
            from System.Drawing import Point
            return Point

        def _move_form_lightweight(nx: int, ny: int) -> None:
            if self._move_hwnd_noactivate(form, nx, ny):
                return
            Point = _get_point_cls()
            form.Location = Point(nx, ny)

        def _on_down(_sender, e):
            try:
                if e.Button != forms.MouseButtons.Left or form is not self._form or not self._is_form_usable(form):
                    return
                if self._dragging:
                    self._finish_drag_ui(form, persist=True)
                if getattr(e, "Clicks", 1) == 1:
                    self._last_press_moved = False
                self._drag_moved = False
                if self._locked:
                    return
                # 拖动期间立即暂停贴边自动隐藏并保持完整展开，绝不干扰拖动捕获
                self._stop_edge_timers_ui()
                if self._edge_state != "expanded" or self._layered_bitmap_active:
                    self._edge_state = "expanded"
                    self._layered_bitmap_active = False
                    self._move_form_pos_noactivate(form, self._expanded_pos[0], self._expanded_pos[1])
                    self._ensure_expanded_visuals_ui()
                self._set_tooltip_active_ui(False)
                pos = forms.Cursor.Position
                self._drag_origin_cursor = (pos.X, pos.Y)
                self._drag_origin_form = (form.Location.X, form.Location.Y)
                form.Capture = True
                self._dragging = bool(form.Capture)
                if not self._dragging:
                    self._set_tooltip_active_ui(True)
                    if self._auto_hide_edge and self._dock_edge:
                        self._start_edge_timer_ui()
            except Exception:
                self._dragging = False
                self._drag_moved = False
                self._set_tooltip_active_ui(True)
                logging.getLogger(__name__).exception("悬浮窗拖动按下处理异常")

        def _on_move(_sender, _e):
            if self._in_drag_move:
                return
            self._in_drag_move = True
            try:
                if form is not self._form or not self._dragging or self._locked or not self._is_form_usable(form):
                    return
                if not getattr(form, "Capture", False):
                    self._finish_drag_ui(form, persist=True)
                    return
                pos = forms.Cursor.Position
                nx = self._drag_origin_form[0] + pos.X - self._drag_origin_cursor[0]
                ny = self._drag_origin_form[1] + pos.Y - self._drag_origin_cursor[1]
                if (nx, ny) != (form.Location.X, form.Location.Y):
                    _move_form_lightweight(nx, ny)
                    self._drag_moved = True
            except Exception:
                logging.getLogger(__name__).exception("悬浮窗拖动移动处理异常")
                self._finish_drag_ui(form, persist=False)
            finally:
                self._in_drag_move = False

        def _on_up(_sender, e):
            try:
                if e.Button == forms.MouseButtons.Left and form is self._form:
                    self._finish_drag_ui(form, persist=True)
            except Exception:
                self._dragging = False
                self._drag_moved = False
                self._set_tooltip_active_ui(True)
                logging.getLogger(__name__).exception("悬浮窗拖动释放处理异常")

        def _on_capture_changed(_sender, _e):
            try:
                if form is self._form and self._dragging and (not self._is_form_usable(form) or not form.Capture):
                    self._finish_drag_ui(form, persist=True)
            except Exception:
                self._dragging = False
                self._drag_moved = False
                self._set_tooltip_active_ui(True)
                logging.getLogger(__name__).exception("悬浮窗捕获变更处理异常")

        def _on_handle_destroyed(_sender, _e):
            if form is self._form:
                self._dragging = self._in_drag_move = self._drag_moved = self._last_press_moved = False
                self._pending_sync_args = None
                self._set_tooltip_active_ui(True)

        def _on_double_click(_sender, e):
            try:
                if (form is self._form and e.Button == forms.MouseButtons.Left
                        and not self._drag_moved and not self._last_press_moved):
                    threading.Thread(target=self._on_double_click, daemon=True, name="BattDock-FloatingOpen").start()
            except Exception:
                logging.getLogger(__name__).exception("悬浮窗双击处理异常")

        bindings = [
            ("MouseDown", _on_down),
            ("MouseMove", _on_move),
            ("MouseUp", _on_up),
            ("MouseCaptureChanged", _on_capture_changed),
            ("HandleDestroyed", _on_handle_destroyed),
            ("MouseDoubleClick", _on_double_click),
        ]
        for ev_name, handler in bindings:
            ev = getattr(form, ev_name)
            ev += handler
            self._bound_drag_handlers.append((form, ev_name, handler))

    def _stop_timers_ui(self) -> None:
        self._stop_edge_timers_ui()
        for attr in ("_bar_timer", "_fade_timer"):
            t = getattr(self, attr, None)
            setattr(self, attr, None)
            if t is not None:
                try:
                    t.Stop()
                    t.Dispose()
                except Exception:
                    pass

    def close(self) -> None:
        # Windows 关机态严禁跨线程 Invoke/Dispose WinForms 窗体（防 .NET-BroadcastEventWindow 死锁）
        if is_os_shutting_down():
            with self._lock:
                self._form = None
                self._tooltip = None
                self._pending_sync_args = None
            return

        def _do():
            f = self._form
            if f is not None and not f.IsDisposed:
                self._finish_drag_ui(f, persist=False)
            self._unbind_drag_events_ui()
            self._pending_sync_args = None
            self._last_press_moved = False
            with self._lock:
                self._form = None
                tooltip = self._tooltip
                self._tooltip = None
                self._items = []
                self._bar_ratios.clear()
                self._bar_targets.clear()
                self._last_tooltip_text = ""
                self._last_layout_sig = None
                self._last_style_sig = None
                self._last_content_sig = None
                self._suppressed_by_fullscreen = False
                self._dock_edge = None
                self._edge_state = "expanded"
                self._auto_hide_edge = False
                self._layered_bitmap_active = False
                fonts = list(self._font_cache.values())
                self._font_cache.clear()
                icons = list(self._icon_cache.values())
                self._icon_cache.clear()
            self._stop_timers_ui()
            if tooltip is not None:
                try:
                    tooltip.Dispose()
                except Exception:
                    pass
            if f is not None:
                try:
                    if not f.IsDisposed:
                        try:
                            hwnd = int(f.Handle.ToInt64())
                            if hwnd:
                                remove_shutdown_wndproc_hook(hwnd)
                                set_window_topmost_noactivate(hwnd, False, show=False)
                        except Exception:
                            pass
                        f.Close()
                        f.Dispose()
                except Exception:
                    pass
            for fnt in fonts:
                try:
                    fnt.Dispose()
                except Exception:
                    pass
            for ic in icons:
                try:
                    ic.Dispose()
                except Exception:
                    pass

        self._run_on_ui(_do)

    def _hide_for_fullscreen(self) -> None:
        """在 Direct3D 独占全屏游戏期间静默隐藏悬浮窗（不改用户配置、不销毁实例、不抢焦点）。"""
        def _do():
            f = self._form
            if f is None:
                return
            try:
                if f.IsDisposed:
                    return
                self._finish_drag_ui(f, persist=True)
                self._stop_edge_timers_ui()
                if self._edge_state != "expanded" or self._layered_bitmap_active:
                    self._edge_state = "expanded"
                    self._layered_bitmap_active = False
                    self._move_form_pos_noactivate(f, self._expanded_pos[0], self._expanded_pos[1])
                    self._ensure_expanded_visuals_ui()
                hwnd = int(f.Handle.ToInt64())
                if hwnd and ctypes.windll.user32.IsWindowVisible(wintypes.HWND(hwnd)):
                    ctypes.windll.user32.ShowWindow(wintypes.HWND(hwnd), SW_HIDE)
                self._suppressed_by_fullscreen = True
            except Exception:
                pass

        self._run_on_ui(_do)

    def trim_caches(self) -> None:
        """在悬浮窗隐藏态安全释放 GDI 位图缓存，防止长期后台驻留堆积 GDI 句柄。"""
        if self._visible:
            return

        def _do_trim() -> None:
            if self._visible:
                return
            icons = list(self._icon_cache.values())
            self._icon_cache.clear()
            for ic in icons:
                try:
                    ic.Dispose()
                except Exception:
                    pass

        self._run_on_ui(_do_trim)

    def _get_font_ui(self, role: str, px: int):
        from System.Drawing import Font, FontStyle, GraphicsUnit

        key = (role, int(px))
        cached = self._font_cache.get(key)
        if cached is not None:
            self._font_cache.move_to_end(key)
            return cached
        family = resolve_winforms_font_family(numeric=(role == "pct"))
        style = FontStyle.Bold if role == "pct" else FontStyle.Regular
        fnt = Font(family, float(max(10, int(px))), style, GraphicsUnit.Pixel)
        self._font_cache[key] = fnt
        self._font_cache.move_to_end(key)
        while len(self._font_cache) > MAX_FONT_CACHE_ENTRIES:
            _old_k, old_fnt = self._font_cache.popitem(last=False)
            try:
                old_fnt.Dispose()
            except Exception:
                pass
        return fnt

    def _get_icon_ui(
        self,
        kind: str,
        px: int,
        is_dark: bool,
        muted: bool,
        custom_icon: str = "",
        corner_radius: float = 0.0,
    ):
        from System.Drawing import Bitmap, Image as GdiImage
        from System.IO import MemoryStream

        canon = canonical_device_icon_kind(kind)
        r_key = round(max(0.0, float(corner_radius)), 1)
        key = (canon, str(custom_icon or ""), int(px), bool(is_dark), bool(muted), r_key)
        cached = self._icon_cache.get(key)
        if cached is not None:
            self._icon_cache.move_to_end(key)
            return cached
        pal = _floating_palette(is_dark)
        rgb = pal["icon_muted"] if muted else pal["icon"]
        pil_ic = render_custom_or_device_icon_pil(
            canon,
            custom_icon=custom_icon,
            size=max(12, int(px)),
            is_dark=is_dark,
            color=(*rgb, 255),
            corner_radius=float(corner_radius),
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
        tmp_img = None
        try:
            tmp_img = GdiImage.FromStream(ms)
            gdi_img = Bitmap(tmp_img)
        finally:
            if tmp_img is not None:
                try:
                    tmp_img.Dispose()
                except Exception:
                    pass
            try:
                ms.Dispose()
            except Exception:
                pass
        self._icon_cache[key] = gdi_img
        self._icon_cache.move_to_end(key)
        while len(self._icon_cache) > MAX_ICON_CACHE_ENTRIES:
            _old_k, old_img = self._icon_cache.popitem(last=False)
            try:
                old_img.Dispose()
            except Exception:
                pass
        return gdi_img

    @staticmethod
    def _add_rounded_rect_path(path, x: float, y: float, w: float, h: float, r: float) -> None:
        if w <= 0.5 or h <= 0.5:
            return
        d = min(max(0.0, r * 2.0), w, h)
        if d < 1.0:
            from System.Drawing import RectangleF

            path.AddRectangle(RectangleF(x, y, w, h))
            return
        path.AddArc(x, y, d, d, 180.0, 90.0)
        path.AddArc(x + w - d, y, d, d, 270.0, 90.0)
        path.AddArc(x + w - d, y + h - d, d, d, 0.0, 90.0)
        path.AddArc(x, y + h - d, d, d, 90.0, 90.0)
        path.CloseFigure()

    def _paint_surface_ui(self, g, width: int, height: int) -> None:
        """双缓冲单表面绘制统一风格的桌面悬浮窗（保留设备图标、名称、百分比、精致圆角进度条与充电闪电）。"""
        if self._edge_state == "collapsed":
            return
        import System.Windows.Forms as WinForms
        from System.Drawing import (
            Color,
            PointF,
            Rectangle,
            Size,
            SolidBrush,
        )
        from System.Drawing.Drawing2D import GraphicsPath, InterpolationMode, SmoothingMode
        from System.Drawing.Text import TextRenderingHint

        sc = self._scale
        pal = _floating_palette(self._is_dark)
        m = self._metrics
        g.SmoothingMode = SmoothingMode.AntiAlias
        g.InterpolationMode = InterpolationMode.HighQualityBicubic
        g.TextRenderingHint = TextRenderingHint.ClearTypeGridFit

        bg_col = Color.FromArgb(*pal["bg"])
        bg_b = SolidBrush(bg_col)
        try:
            g.FillRectangle(bg_b, 0, 0, width, height)
        finally:
            bg_b.Dispose()

        from .i18n import tr

        lang = self._get_language()
        items = self._items if self._items else [
            FloatingDeviceItem(
                device_id="_empty",
                kind=KIND_MOUSE,
                label=tr("flt.no_devices", lang),
                percent=None,
                charging=False,
                full=False,
                connected=False,
                online=False,
                asleep=False,
                stale=False,
                lang=lang,
            )
        ]

        pad_x = int(round(m["pad_x"] * sc))
        pad_y = int(round(m["pad_y"] * sc))
        item_h = int(round(m["item_h"] * sc))
        icon_px = max(14, int(round(m["icon"] * sc)))
        bar_h = max(4, int(round(m["bar_h"] * sc)))
        icon_gap = int(round(9 * sc))
        bolt_slot = round(12 * sc)

        name_font = self._get_font_ui("name", int(round(m["name_px"] * sc)))
        pct_font = self._get_font_ui("pct", int(round(m["pct_px"] * sc)))

        flags_left = (
            WinForms.TextFormatFlags.SingleLine
            | WinForms.TextFormatFlags.VerticalCenter
            | WinForms.TextFormatFlags.EndEllipsis
            | WinForms.TextFormatFlags.NoPrefix
            | WinForms.TextFormatFlags.NoPadding
        )
        flags_right = (
            WinForms.TextFormatFlags.SingleLine
            | WinForms.TextFormatFlags.VerticalCenter
            | WinForms.TextFormatFlags.Right
            | WinForms.TextFormatFlags.NoPrefix
            | WinForms.TextFormatFlags.NoPadding
        )
        flags_measure = (
            WinForms.TextFormatFlags.SingleLine
            | WinForms.TextFormatFlags.NoPrefix
            | WinForms.TextFormatFlags.NoPadding
        )

        val_col_w = int(round(44 * sc))
        right_edge = width - pad_x
        val_x = right_edge - val_col_w
        name_x = pad_x + icon_px + icon_gap
        name_w = max(1, val_x - bolt_slot - round(6 * sc) - name_x)
        bar_w = right_edge - name_x
        avatar_radius = 5.0 * sc

        for idx, item in enumerate(items[:FLOATING_MAX_DEVICES]):
            iy0 = pad_y + round(idx * (m["item_h"] + m["item_gap"]) * sc)
            top_row_h = item_h - bar_h - round(5 * sc)
            bar_y = iy0 + item_h - bar_h

            # 1. 设备图标 / 圆角自定义头像（相对「设备名 + 进度条」整体区域严格垂直居中）
            gdi_ic = self._get_icon_ui(
                item.kind,
                icon_px,
                self._is_dark,
                item.is_inactive,
                custom_icon=item.custom_icon,
                corner_radius=avatar_radius,
            )
            icon_y = iy0 + (item_h - icon_px) // 2
            g.DrawImage(gdi_ic, pad_x, icon_y, icon_px, icon_px)

            # 2. 设备名称（使用 GDI TextRenderer.DrawText 确保 ClearType 清晰锐利，并与右侧基线对齐）
            name_rgb = pal["muted"] if item.is_inactive else pal["text"]
            name_rect = Rectangle(int(name_x), int(iy0), int(name_w), int(top_row_h))
            WinForms.TextRenderer.DrawText(g, item.label, name_font, name_rect, Color.FromArgb(*name_rgb), bg_col, flags_left)

            # 3. 右侧百分比 / 状态文字（与设备名严格基线对齐）+ 充电闪电
            pct_rgb, bar_rgb = _floating_item_colors(item, pal)
            v_font = pct_font if item.value_text.isascii() else name_font
            val_rect = Rectangle(int(val_x), int(iy0), int(val_col_w), int(top_row_h))
            WinForms.TextRenderer.DrawText(g, item.value_text, v_font, val_rect, Color.FromArgb(*pct_rgb), bg_col, flags_right)
            if item.show_bolt:
                vb = SolidBrush(Color.FromArgb(*pct_rgb))
                try:
                    text_width = float(WinForms.TextRenderer.MeasureText(g, item.value_text, v_font, Size(1000, int(top_row_h)), flags_measure).Width)
                    bcx = right_edge - text_width - bolt_slot * 0.45
                    bcy = float(iy0) + float(top_row_h) * 0.5
                    u = sc
                    pts = [
                        PointF(bcx + 1.1 * u, bcy - 4.8 * u),
                        PointF(bcx - 2.6 * u, bcy + 0.6 * u),
                        PointF(bcx - 0.1 * u, bcy + 0.6 * u),
                        PointF(bcx - 1.1 * u, bcy + 4.8 * u),
                        PointF(bcx + 2.6 * u, bcy - 0.6 * u),
                        PointF(bcx + 0.1 * u, bcy - 0.6 * u),
                    ]
                    g.FillPolygon(vb, pts)
                finally:
                    vb.Dispose()

            # 4. 精致胶囊圆角电量进度条（轨道 + 实心平滑填充）
            radius_bar = float(bar_h) * 0.5
            track_path = GraphicsPath()
            track_b = SolidBrush(Color.FromArgb(*pal["track"]))
            try:
                self._add_rounded_rect_path(track_path, float(name_x), float(bar_y), float(bar_w), float(bar_h), radius_bar)
                g.FillPath(track_b, track_path)
            finally:
                track_b.Dispose()
                track_path.Dispose()

            ratio = self._bar_ratios.get(item.device_id, 0.0 if item.is_inactive else max(0.0, min(1.0, float(item.percent or 0) / 100.0)))
            if ratio > 0.005 and not item.is_inactive:
                fill_w = max(1.0, bar_w * ratio)
                fill_path = GraphicsPath()
                fill_b = SolidBrush(Color.FromArgb(*bar_rgb))
                try:
                    self._add_rounded_rect_path(fill_path, float(name_x), float(bar_y), fill_w, float(bar_h), min(radius_bar, fill_w / 2))
                    g.FillPath(fill_b, fill_path)
                finally:
                    fill_b.Dispose()
                    fill_path.Dispose()

        # 5. Win10 绘制 1px 抗锯齿圆角细边（Win11 由原生 DWMWA_BORDER_COLOR 负责）
        if not is_windows_11():
            bcol = Color.FromArgb(*pal["border"])
            paint_winforms_rounded_border(g, width, height, float(FLOATING_RADIUS_DIP) * sc, bcol)

    def _animate_fade_in_ui(self, hwnd: int, target_opacity: float, duration_ms: int = 140) -> None:
        import System.Windows.Forms as WinForms

        if self._fade_timer is not None:
            try:
                self._fade_timer.Stop()
                self._fade_timer.Dispose()
            except Exception:
                pass
            self._fade_timer = None

        start_t = time.monotonic()
        dur_s = max(0.04, float(duration_ms) / 1000.0)
        tmr = WinForms.Timer()
        tmr.Interval = 15

        def _tick(_s, _e) -> None:
            if self._form is None or self._form.IsDisposed:
                try:
                    tmr.Stop()
                    tmr.Dispose()
                except Exception:
                    pass
                self._fade_timer = None
                return
            prog = min(1.0, (time.monotonic() - start_t) / dur_s)
            eased = 1.0 - (1.0 - prog) ** 3
            set_layered_window_alpha(hwnd, target_opacity * eased)
            if prog >= 1.0:
                tmr.Stop()
                tmr.Dispose()
                self._fade_timer = None
                set_layered_window_alpha(hwnd, target_opacity)

        tmr.Tick += _tick
        self._fade_timer = tmr
        tmr.Start()

    def sync(
        self,
        fcfg: FloatingWidgetConfig,
        device: Optional[DeviceBattery],
        display_name: str,
        theme: str,
        hover_detail: str = "",
        low_t1: int = 30,
        low_t2: int = 20,
        low_t3: int = 10,
        animations_enabled: bool = True,
        items: Optional[list[FloatingDeviceItem]] = None,
    ) -> None:
        """根据配置与设备实时状态创建/更新/隐藏桌面悬浮窗（同时兼容单设备与多设备列表）。"""
        if not fcfg.enabled:
            self.close()
            return
        position_revision = self._position_revision

        # Direct3D 独占全屏游戏期间自动静默避让，避免 Windows 10 DWM 切屏或露出白框；退出全屏后自动无感恢复
        if is_exclusive_fullscreen_active():
            self._hide_for_fullscreen()
            return

        from .i18n import tr

        lang = self._get_language()
        # 构建最终渲染条目列表（传入 items 时原生多设备显示；未传时完全兼容既有单设备调用）
        if items is not None:
            render_items = list(items)[:FLOATING_MAX_DEVICES]
        else:
            retained = has_retained_battery(device) if device is not None else False
            is_stale = bool(device and (getattr(device, "stale", False) or not device.online))
            pct = None if (device is None or (is_stale and not retained)) else device.percent
            chg = has_effective_charging(device) if device is not None else False
            full = has_effective_full(device) if device is not None else False
            chg_held = is_charging_held(device) if device is not None else False
            title = (display_name or (device.name if device else tr("flt.no_devices", lang))).strip()
            render_items = [
                FloatingDeviceItem(
                    device_id=(device.device_id if device else "_empty"),
                    kind=(device.kind if device else KIND_MOUSE),
                    label=title,
                    percent=pct,
                    charging=chg,
                    full=full,
                    connected=bool(device.connected) if device is not None else False,
                    online=bool(device.online) if device is not None else False,
                    asleep=bool(device.asleep) if device is not None else False,
                    stale=is_stale,
                    low_t1=low_t1,
                    low_t2=low_t2,
                    low_t3=low_t3,
                    hover_detail=hover_detail,
                    lang=lang,
                    charging_held=chg_held,
                )
            ]

        if not render_items:
            render_items = [
                FloatingDeviceItem(
                    device_id="_empty",
                    kind=KIND_MOUSE,
                    label=tr("flt.no_devices", lang),
                    percent=None,
                    charging=False,
                    full=False,
                    connected=False,
                    online=False,
                    asleep=False,
                    stale=False,
                    hover_detail=f"BattDock · {tr('hover.no_devices', lang)}",
                    lang=lang,
                )
            ]

        if not hover_detail:
            details = [it.hover_detail for it in render_items if it.hover_detail]
            if details:
                hover_detail = "\n".join(details)
            elif device is not None:
                retained_d = has_retained_battery(device)
                is_stale_d = bool(getattr(device, "stale", False) or not device.online)
                pct_d = None if (is_stale_d and not retained_d) else device.percent
                sub = format_device_subtitle(
                    device.connection_mode, device.connected, device.online,
                    device.asleep, device.charging, device.full, pct_d,
                    lang=lang,
                )
                pct_txt = f"{pct_d}%" if pct_d is not None else "—"
                hover_detail = f"{device.name}\n{sub} · {pct_txt}" if sub else f"{device.name} · {pct_txt}"
            else:
                hover_detail = f"BattDock · {tr('hover.no_devices', lang)}"

        scale = max(1.0, float(self._get_dpi_scale() or 1.0))
        base_w, base_h, metrics = compute_floating_logical_size(fcfg.size, render_items)
        w = int(round(base_w * scale))
        h = int(round(base_h * scale))
        if fcfg.position_preset == "custom" and fcfg.x is not None and fcfg.y is not None:
            work_area, rect_scale = self._resolve_work_area_and_scale(fcfg.x, fcfg.y, w, h)
            if abs(rect_scale - scale) > 0.01:
                scale = rect_scale
                w = int(round(base_w * scale))
                h = int(round(base_h * scale))
        else:
            work_area = tuple(map(int, self._get_work_area()))
        left, top, right, bottom = work_area
        margin = int(round(EDGE_MARGIN * scale))
        auto_hide_edge = bool(getattr(fcfg, "auto_hide_edge", False))
        cfg_dock_edge = str(getattr(fcfg, "dock_edge", "") or "").strip()

        if fcfg.position_preset == "top_left":
            x, y = left + margin, top + margin
        elif fcfg.position_preset == "top_right":
            x, y = right - w - margin, top + margin
        elif fcfg.position_preset == "bottom_left":
            x, y = left + margin, bottom - h - margin
        elif fcfg.position_preset == "custom" and fcfg.x is not None and fcfg.y is not None:
            x = max(left, min(int(fcfg.x), max(left, right - w)))
            y = max(top, min(int(fcfg.y), max(top, bottom - h)))
            if not auto_hide_edge and detect_dock_edge(x, y, w, h, work_area, scale=scale) is not None:
                x, y = snap_floating_position(x, y, w, h, work_area, scale=scale, auto_hide_edge=False)
        else:
            x, y = right - w - margin, bottom - h - margin

        is_dark = theme == "dark"
        sync_args = (fcfg, device, display_name, theme, hover_detail, low_t1, low_t2, low_t3, animations_enabled, items)

        def _do():
            try:
                import System.Windows.Forms as WinForms
                from System.Drawing import Color, Point, Size

                self._set_locked_ui(bool(fcfg.locked))
                if self._dragging and self._form is not None and not getattr(self._form, "IsDisposed", False):
                    self._pending_sync_args = sync_args
                    return

                if self._form is None or self._form.IsDisposed:
                    form = WinForms.Form()
                    form.Text = APP_FLOATING_TITLE
                    form.FormBorderStyle = getattr(WinForms.FormBorderStyle, "None")
                    form.ShowInTaskbar = False
                    form.StartPosition = WinForms.FormStartPosition.Manual
                    try:
                        from System.Reflection import BindingFlags

                        prop = form.GetType().GetProperty(
                            "DoubleBuffered",
                            BindingFlags.Instance | BindingFlags.NonPublic,
                        )
                        if prop is not None:
                            prop.SetValue(form, True, None)
                    except Exception:
                        pass

                    tt = WinForms.ToolTip()
                    tt.AutoPopDelay = 6000
                    tt.InitialDelay = 350
                    tt.ReshowDelay = 150
                    tt.ShowAlways = True

                    def _on_paint(_s, pe):
                        if self._edge_state == "collapsed" or self._layered_bitmap_active:
                            return
                        try:
                            self._paint_surface_ui(pe.Graphics, form.Width, form.Height)
                        except Exception:
                            pass

                    def _on_rgn_sync(_s, _e):
                        try:
                            if form.IsDisposed or not form.Visible:
                                return
                            if self._edge_state == "collapsed":
                                self._apply_collapsed_visuals_ui()
                                return
                            h_cur = int(form.Handle.ToInt64())
                            if h_cur and ctypes.windll.user32.IsWindowVisible(wintypes.HWND(h_cur)):
                                apply_window_rounded_corners(h_cur, radius_dip=FLOATING_RADIUS_DIP, scale=0.0)
                                form.Invalidate()
                        except Exception:
                            pass

                    self._bind_drag_events_ui(form, WinForms)
                    form.Paint += _on_paint
                    form.SizeChanged += _on_rgn_sync
                    try:
                        form.DpiChanged += _on_rgn_sync
                    except Exception:
                        pass

                    self._form = form
                    self._tooltip = tt
                    attach_winforms_shutdown_guard(form, on_end_session=self._on_session_ending)
                    self._last_layout_sig = None
                    self._last_style_sig = None
                    self._last_content_sig = None

                form = self._form
                hwnd = int(form.Handle.ToInt64())
                is_visible_now = bool(hwnd and ctypes.windll.user32.IsWindowVisible(wintypes.HWND(hwnd)))
                position_is_current = position_revision == self._position_revision
                was_suppressed = self._suppressed_by_fullscreen
                self._suppressed_by_fullscreen = False

                target_opacity = max(0.4, min(1.0, int(fcfg.opacity) / 100.0))
                target_topmost = bool(fcfg.topmost)
                layout_sig = (w, h, x, y, round(scale, 3), fcfg.size, len(render_items))
                style_sig = (is_dark, target_topmost, round(target_opacity, 3), fcfg.size, auto_hide_edge)
                content_sig = tuple(
                    (it.device_id, it.kind, it.custom_icon, it.label, it.percent, it.charging, it.full, it.connected, it.online, it.asleep, it.stale, it.low_t1, it.low_t2, it.low_t3)
                    for it in render_items
                )

                # 若已可见且全部状态无变化，后台 25 秒轮询期间零 Win32/DWM/重绘扰动
                if (
                    is_visible_now
                    and not was_suppressed
                    and layout_sig == self._last_layout_sig
                    and style_sig == self._last_style_sig
                    and content_sig == self._last_content_sig
                    and hover_detail == self._last_tooltip_text
                ):
                    return

                prev_edge_state = self._edge_state
                prev_dock_edge = self._dock_edge
                prev_auto_hide = self._auto_hide_edge
                prev_bitmap = self._layered_bitmap_active

                self._items = render_items
                self._size_key = fcfg.size
                self._metrics = metrics
                self._is_dark = is_dark
                self._scale = scale
                self._animations_enabled = bool(animations_enabled)
                self._target_opacity = target_opacity
                self._auto_hide_edge = auto_hide_edge
                setattr(form, "_battdock_dark", is_dark)
                setattr(form, "_battdock_scale", scale)

                pal = _floating_palette(is_dark)
                style_changed = (style_sig != self._last_style_sig) or (not is_visible_now)
                layout_changed = (layout_sig != self._last_layout_sig) or (not is_visible_now)
                size_changed = (form.Size.Width != w or form.Size.Height != h)

                just_enabled_auto_hide = auto_hide_edge and (not prev_auto_hide)
                startup_auto_hide = auto_hide_edge and (not is_visible_now) and (not self._user_undocked_by_drag)
                if just_enabled_auto_hide or not auto_hide_edge:
                    self._user_undocked_by_drag = False

                active_edge: Optional[str] = None
                if auto_hide_edge:
                    if cfg_dock_edge in _EDGE_PRIORITY:
                        active_edge = cfg_dock_edge
                    else:
                        detected = detect_dock_edge(x, y, w, h, work_area, scale=scale)
                        if detected:
                            active_edge = detected
                        elif (
                            prev_dock_edge in _EDGE_PRIORITY
                            and position_is_current
                            and (x, y) == self._normal_pos
                            and not self._user_undocked_by_drag
                        ):
                            active_edge = prev_dock_edge
                        elif (just_enabled_auto_hide or startup_auto_hide) and not self._dragging:
                            # 勾选贴边自动隐藏或开启状态下首次启动加载时，自动吸附到最近工作区边缘并保留原配置位置不覆盖
                            active_edge = find_nearest_work_edge(x, y, w, h, work_area)

                if position_is_current:
                    self._refresh_dock_geometry_ui(x, y, w, h, work_area, scale, dock_edge_override=active_edge)
                else:
                    self._refresh_dock_geometry_ui(
                        self._normal_pos[0], self._normal_pos[1], w, h, work_area, scale, dock_edge_override=active_edge,
                    )

                auto_docked_now = bool(auto_hide_edge and active_edge is not None and prev_dock_edge != active_edge)
                restored_from_auto_hide = False
                if not self._auto_hide_edge or self._dock_edge is None:
                    self._stop_edge_timers_ui()
                    if prev_edge_state != "expanded" or prev_dock_edge is not None or prev_auto_hide or prev_bitmap:
                        self._edge_state = "expanded"
                        self._layered_bitmap_active = False
                        restored_from_auto_hide = True

                if style_changed:
                    form.BackColor = Color.FromArgb(*pal["bg"])
                if size_changed:
                    form.Size = Size(w, h)
                if (layout_changed or restored_from_auto_hide or auto_docked_now) and not self._dragging and position_is_current:
                    if self._edge_state == "collapsed" and self._dock_edge is not None:
                        target_pos = self._collapsed_pos
                    elif self._edge_state == "expanded":
                        target_pos = self._expanded_pos
                    else:
                        target_pos = None
                    if target_pos is not None and (form.Location.X != target_pos[0] or form.Location.Y != target_pos[1]):
                        self._move_form_pos_noactivate(form, target_pos[0], target_pos[1])
                        if getattr(form.Location, "X", target_pos[0]) != target_pos[0] or getattr(form.Location, "Y", target_pos[1]) != target_pos[1]:
                            form.Location = Point(target_pos[0], target_pos[1])

                # 平滑更新各设备进度条填充比例
                new_targets: dict[str, float] = {}
                need_anim = False
                for it in render_items:
                    tr = 0.0 if it.is_inactive else max(0.0, min(1.0, float(it.percent or 0) / 100.0))
                    new_targets[it.device_id] = tr
                    if it.device_id not in self._bar_ratios or not animations_enabled or not is_visible_now:
                        self._bar_ratios[it.device_id] = tr
                    elif abs(self._bar_ratios[it.device_id] - tr) > 0.005:
                        need_anim = True
                # 清理已移除设备的缓存键
                for stale_id in list(self._bar_ratios.keys()):
                    if stale_id not in new_targets:
                        self._bar_ratios.pop(stale_id, None)
                self._bar_targets = new_targets

                if need_anim and self._edge_state != "collapsed":
                    if self._bar_timer is not None:
                        try:
                            self._bar_timer.Stop()
                            self._bar_timer.Dispose()
                        except Exception:
                            pass
                        self._bar_timer = None
                    start_ratios = dict(self._bar_ratios)
                    steps = 10
                    step_idx = [0]
                    tmr = WinForms.Timer()
                    tmr.Interval = 18

                    def _step_bars(_s, _e):
                        step_idx[0] += 1
                        if self._form is None or self._form.IsDisposed:
                            tmr.Stop()
                            tmr.Dispose()
                            self._bar_timer = None
                            return
                        t = min(1.0, step_idx[0] / float(steps))
                        eased = 1.0 - (1.0 - t) ** 3
                        for did, tr in self._bar_targets.items():
                            sr = start_ratios.get(did, tr)
                            self._bar_ratios[did] = sr + (tr - sr) * eased
                        if self._edge_state != "collapsed":
                            self._form.Invalidate()
                        if t >= 1.0:
                            tmr.Stop()
                            tmr.Dispose()
                            self._bar_timer = None

                    tmr.Tick += _step_bars
                    self._bar_timer = tmr
                    tmr.Start()

                if self._tooltip is not None and hover_detail != self._last_tooltip_text:
                    self._last_tooltip_text = hover_detail
                    self._tooltip.SetToolTip(form, hover_detail)

                if self._edge_state == "collapsed" and self._dock_edge is not None and is_visible_now:
                    if style_changed:
                        set_window_topmost_noactivate(hwnd, target_topmost, show=False)
                    self._apply_collapsed_visuals_ui()
                else:
                    if restored_from_auto_hide or prev_bitmap:
                        self._ensure_expanded_visuals_ui()
                        self._set_tooltip_active_ui(not self._dragging)
                    # 纯 Win32 扩展样式 + SetLayeredWindowAttributes + SetWindowPos(SWP_NOACTIVATE)
                    elif style_changed or not is_visible_now:
                        apply_non_activating_tool_style(hwnd, layered=True)
                        _apply_win11_border_color_rgb(hwnd, pal["border"])
                    if size_changed or not is_visible_now:
                        apply_window_rounded_corners(hwnd, radius_dip=FLOATING_RADIUS_DIP, scale=scale)
                    form.Invalidate()

                    if not is_visible_now:
                        if animations_enabled:
                            set_layered_window_alpha(hwnd, 0.0)
                        else:
                            set_layered_window_alpha(hwnd, target_opacity)
                        ctypes.windll.user32.ShowWindow(wintypes.HWND(hwnd), SW_SHOWNOACTIVATE)
                        init_x, init_y = self._expanded_pos if position_is_current else (form.Location.X, form.Location.Y)
                        set_window_topmost_noactivate(
                            hwnd,
                            target_topmost,
                            x=init_x,
                            y=init_y,
                            w=w,
                            h=h,
                            show=True,
                        )
                        if animations_enabled:
                            self._animate_fade_in_ui(hwnd, target_opacity, duration_ms=140)
                    else:
                        if style_changed:
                            set_layered_window_alpha(hwnd, target_opacity)
                            set_window_topmost_noactivate(hwnd, target_topmost, show=False)

                if self._auto_hide_edge and self._dock_edge is not None and not self._dragging:
                    self._start_edge_timer_ui()

                self._last_layout_sig = layout_sig
                self._last_style_sig = style_sig
                self._last_content_sig = content_sig
            except Exception:
                logging.getLogger(__name__).exception("悬浮窗状态同步失败")

        self._run_on_ui(_do)


def render_floating_widget_pil(
    items: list[FloatingDeviceItem],
    *,
    size_key: str = "medium",
    is_dark: bool = False,
    scale: float = 1.0,
    lang: str = "zh-CN",
) -> Image.Image:
    """高保真离屏渲染桌面悬浮窗（与线上 WinForms 布局/颜色/进度条完全同源，用于多 DPI 视觉核验）。"""
    sc = max(1.0, float(scale or 1.0))
    pal = _floating_palette(is_dark)
    w_dip, h_dip, m = compute_floating_logical_size(size_key, items)
    pw = int(round(w_dip * sc))
    ph = int(round(h_dip * sc))

    ss = 2
    bg_img = Image.new("RGBA", (pw * ss, ph * ss), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bg_img)
    bd.rounded_rectangle(
        [0, 0, pw * ss - 1, ph * ss - 1],
        radius=int(round(FLOATING_RADIUS_DIP * sc * ss)),
        fill=(*pal["bg"], 255),
        outline=(*pal["border"], 255),
        width=max(1, ss),
    )
    out = bg_img.resize((pw, ph), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(out)

    def _load_f(numeric: bool, px: int):
        cands = (
            [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\segoeui.ttf"]
            if numeric
            else [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\segoeui.ttf"]
        )
        for p in cands:
            try:
                return ImageFont.truetype(p, px)
            except Exception:
                continue
        return ImageFont.load_default()

    name_font = _load_f(False, max(10, int(round(m["name_px"] * sc))))
    pct_font = _load_f(True, max(10, int(round(m["pct_px"] * sc))))

    eff_items = (items or [])[:FLOATING_MAX_DEVICES] or [
        FloatingDeviceItem("_empty", KIND_MOUSE, tr("flt.no_devices", lang), None, False, False, False, False, False, False, lang=lang)
    ]
    pad_x = int(round(m["pad_x"] * sc))
    pad_y = int(round(m["pad_y"] * sc))
    item_h = int(round(m["item_h"] * sc))
    icon_px = max(14, int(round(m["icon"] * sc)))
    bar_h = max(4, int(round(m["bar_h"] * sc)))
    icon_gap = int(round(9 * sc))
    bolt_slot = round(12 * sc)
    right_edge = pw - pad_x
    name_x = pad_x + icon_px + icon_gap
    bar_w = right_edge - name_x
    max_name_w = right_edge - round(44 * sc) - bolt_slot - round(6 * sc) - name_x

    for idx, item in enumerate(eff_items):
        iy0 = pad_y + round(idx * (m["item_h"] + m["item_gap"]) * sc)
        top_row_h = item_h - bar_h - round(5 * sc)
        bar_y = iy0 + item_h - bar_h

        ic_rgb = pal["icon_muted"] if item.is_inactive else pal["icon"]
        ic = render_custom_or_device_icon_pil(
            item.kind,
            custom_icon=item.custom_icon,
            size=icon_px,
            is_dark=is_dark,
            color=(*ic_rgb, 255),
            corner_radius=5.0 * sc,
        )
        out.alpha_composite(ic, (pad_x, iy0 + (item_h - icon_px) // 2))

        v_font = pct_font if item.value_text.isascii() else name_font
        vb = draw.textbbox((0, 0), item.value_text, font=v_font)
        vw, vh = vb[2] - vb[0], vb[3] - vb[1]
        pct_rgb, bar_rgb = _floating_item_colors(item, pal)
        draw.text((right_edge - vw, iy0 + (top_row_h - vh) // 2 - vb[1]), item.value_text, font=v_font, fill=(*pct_rgb, 255))

        if item.show_bolt:
            bcx = right_edge - vw - bolt_slot * 0.5
            bcy = iy0 + top_row_h * 0.5
            u = sc
            pts = [
                (bcx + 1.1 * u, bcy - 4.8 * u),
                (bcx - 2.6 * u, bcy + 0.6 * u),
                (bcx - 0.1 * u, bcy + 0.6 * u),
                (bcx - 1.1 * u, bcy + 4.8 * u),
                (bcx + 2.6 * u, bcy - 0.6 * u),
                (bcx + 0.1 * u, bcy - 0.6 * u),
            ]
            draw.polygon(pts, fill=(*pct_rgb, 255))

        nm = item.label
        while len(nm) > 2 and draw.textbbox((0, 0), nm, font=name_font)[2] > max_name_w:
            nm = nm[:-2].rstrip() + "…"
        nb = draw.textbbox((0, 0), nm, font=name_font)
        nh = nb[3] - nb[1]
        draw.text((name_x, iy0 + (top_row_h - nh) // 2 - nb[1]), nm, font=name_font, fill=(*(pal["muted"] if item.is_inactive else pal["text"]), 255))

        # 胶囊圆角进度条（2x 超采样抗锯齿）
        bar_img = Image.new("RGBA", (bar_w * 2, bar_h * 2), (0, 0, 0, 0))
        bdr = ImageDraw.Draw(bar_img)
        r2 = bar_h
        bdr.rounded_rectangle([0, 0, bar_w * 2 - 1, bar_h * 2 - 1], radius=r2, fill=(*pal["track"], 255))
        if not item.is_inactive and (item.percent or 0) > 0:
            ratio = max(0.0, min(1.0, float(item.percent or 0) / 100.0))
            fw2 = max(2, round(bar_w * 2 * ratio))
            bdr.rounded_rectangle([0, 0, fw2 - 1, bar_h * 2 - 1], radius=r2, fill=(*bar_rgb, 255))
        bar_rs = bar_img.resize((bar_w, bar_h), Image.Resampling.LANCZOS)
        out.alpha_composite(bar_rs, (name_x, bar_y))

    return out
