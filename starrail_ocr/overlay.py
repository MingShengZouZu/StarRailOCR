"""扫描期间的屏幕顶部穿透式提醒横幅（纯 Win32 GDI，零额外依赖）。

关键特性：
  - WS_EX_TOPMOST | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
    （始终置顶、鼠标点击完全穿透、绝不抢占游戏焦点、不显示在任务栏）
  - SetWindowDisplayAffinity(..., WDA_EXCLUDEFROMCAPTURE=0x11)
    （Win10 2004+ / Win11 原生截屏隐身：人眼清晰可见，mss 截屏完全透明，100% 不干扰 OCR 识别）
  - 自动按系统 DPI 缩放，大号高对比度星穹暗色金字，醒目易读。
"""

from __future__ import annotations

import ctypes
import sys
import threading
from typing import Optional

if sys.platform == "win32":
    from ctypes import wintypes

    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    WS_POPUP = 0x80000000
    WS_EX_TOPMOST = 0x00000008
    WS_EX_TRANSPARENT = 0x00000020
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_LAYERED = 0x00080000
    WS_EX_NOACTIVATE = 0x08000000

    SW_SHOWNOACTIVATE = 4
    LWA_ALPHA = 0x00000002
    WDA_EXCLUDEFROMCAPTURE = 0x00000011

    WM_DESTROY = 0x0002
    WM_PAINT = 0x000F
    WM_CLOSE = 0x0010
    WM_ERASEBKGND = 0x0014
    WM_USER_UPDATE = 0x0401

    SM_CXSCREEN = 0
    TRANSPARENT_BK = 1
    DT_CENTER = 0x00000001
    DT_VCENTER = 0x00000004
    DT_SINGLELINE = 0x00000020
    DT_NOPREFIX = 0x00000800

    FW_SEMIBOLD = 600
    FW_BOLD = 700
    CLEARTYPE_QUALITY = 5
    DEFAULT_CHARSET = 1
    PS_SOLID = 0

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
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
            ("hIconSm", wintypes.HICON),
        ]

    class PAINTSTRUCT(ctypes.Structure):
        _fields_ = [
            ("hdc", wintypes.HDC),
            ("fErase", wintypes.BOOL),
            ("rcPaint", wintypes.RECT),
            ("fRestore", wintypes.BOOL),
            ("fIncUpdate", wintypes.BOOL),
            ("rgbReserved", ctypes.c_byte * 32),
        ]

    def _rgb(r: int, g: int, b: int) -> int:
        return (r & 0xFF) | ((g & 0xFF) << 8) | ((b & 0xFF) << 16)


class ScanOverlay:
    """扫描期间置顶大号防误触提醒横幅（线程安全，支持动态更新步骤文案）。"""

    def __init__(
        self,
        title: str = "正在扫描，请勿动鼠标和键盘",
        subtitle: str = "按 F8 / F12 可随时停止",
    ) -> None:
        self._lock = threading.Lock()
        self._title = title
        self._subtitle = subtitle
        self._thread: Optional[threading.Thread] = None
        self._hwnd: int = 0
        self._ready = threading.Event()
        self._closing = False
        self._wndproc_ref = None

    def start(self, subtitle: Optional[str] = None) -> "ScanOverlay":
        if sys.platform != "win32":
            return self
        with self._lock:
            if subtitle is not None:
                self._subtitle = subtitle
            if self._thread is not None and self._thread.is_alive():
                return self
            self._closing = False
            self._ready.clear()
            self._thread = threading.Thread(target=self._run_loop, name="ScanOverlay", daemon=True)
            self._thread.start()
        self._ready.wait(timeout=1.5)
        return self

    def update(self, subtitle: str, title: Optional[str] = None) -> None:
        with self._lock:
            if title is not None:
                self._title = title
            self._subtitle = subtitle
            hwnd = self._hwnd
        if sys.platform == "win32" and hwnd:
            try:
                ctypes.windll.user32.PostMessageW(wintypes.HWND(hwnd), WM_USER_UPDATE, 0, 0)
            except Exception:
                pass

    def stop(self) -> None:
        with self._lock:
            self._closing = True
            hwnd = self._hwnd
            t = self._thread
        if sys.platform == "win32" and hwnd:
            try:
                ctypes.windll.user32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, 0, 0)
            except Exception:
                pass
        if t is not None and t.is_alive():
            t.join(timeout=1.5)
        with self._lock:
            self._thread = None
            self._hwnd = 0

    def __enter__(self) -> "ScanOverlay":
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()

    def _run_loop(self) -> None:
        try:
            user32 = ctypes.windll.user32
            gdi32 = ctypes.windll.gdi32
            kernel32 = ctypes.windll.kernel32

            kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
            kernel32.GetModuleHandleW.restype = wintypes.HMODULE
            user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.DefWindowProcW.restype = LRESULT
            user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
            user32.RegisterClassExW.restype = wintypes.ATOM
            user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
            user32.UnregisterClassW.restype = wintypes.BOOL
            user32.CreateWindowExW.argtypes = [
                wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
            ]
            user32.CreateWindowExW.restype = wintypes.HWND
            user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.UpdateWindow.argtypes = [wintypes.HWND]
            user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
            user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
            user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF, ctypes.c_ubyte, wintypes.DWORD]
            user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
            user32.SetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN, wintypes.BOOL]
            user32.BeginPaint.argtypes = [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]
            user32.BeginPaint.restype = wintypes.HDC
            user32.EndPaint.argtypes = [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]
            user32.FillRect.argtypes = [wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.HBRUSH]
            user32.DrawTextW.argtypes = [wintypes.HDC, wintypes.LPCWSTR, ctypes.c_int, ctypes.POINTER(wintypes.RECT), wintypes.UINT]
            user32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT), wintypes.BOOL]
            user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
            user32.DestroyWindow.argtypes = [wintypes.HWND]
            gdi32.CreateRoundRectRgn.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
            gdi32.CreateRoundRectRgn.restype = wintypes.HRGN
            gdi32.CreateSolidBrush.argtypes = [wintypes.COLORREF]
            gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
            gdi32.CreatePen.argtypes = [ctypes.c_int, ctypes.c_int, wintypes.COLORREF]
            gdi32.CreatePen.restype = wintypes.HPEN
            gdi32.CreateFontW.argtypes = [
                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR,
            ]
            gdi32.CreateFontW.restype = wintypes.HFONT
            gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
            gdi32.SelectObject.restype = wintypes.HGDIOBJ
            gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
            gdi32.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
            gdi32.SetTextColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
            gdi32.RoundRect.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]

            # DPI 缩放适配（1080p / 2K / 4K 均保持清晰醒目的大号比例）
            try:
                dpi = int(user32.GetDpiForSystem())
                scale = max(1.0, dpi / 96.0)
            except Exception:
                scale = 1.0

            screen_w = int(user32.GetSystemMetrics(SM_CXSCREEN) or 1920)
            win_w = min(int(680 * scale), max(460, screen_w - int(40 * scale)))
            win_h = int(92 * scale)
            x = max(0, (screen_w - win_w) // 2)
            y = int(22 * scale)
            radius = int(18 * scale)

            font_title = gdi32.CreateFontW(
                -int(23 * scale), 0, 0, 0, FW_BOLD, 0, 0, 0,
                DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, "Microsoft YaHei UI",
            )
            font_sub = gdi32.CreateFontW(
                -int(14 * scale), 0, 0, 0, FW_SEMIBOLD, 0, 0, 0,
                DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, "Microsoft YaHei UI",
            )

            def _wndproc(hwnd, msg, wparam, lparam):
                if msg == WM_ERASEBKGND:
                    return 1
                if msg == WM_USER_UPDATE:
                    user32.InvalidateRect(hwnd, None, False)
                    return 0
                if msg == WM_PAINT:
                    ps = PAINTSTRUCT()
                    hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
                    if hdc:
                        bg_brush = gdi32.CreateSolidBrush(_rgb(12, 16, 29))
                        border_pen = gdi32.CreatePen(PS_SOLID, max(2, int(2.5 * scale)), _rgb(228, 195, 120))
                        old_b = gdi32.SelectObject(hdc, bg_brush)
                        old_p = gdi32.SelectObject(hdc, border_pen)
                        gdi32.RoundRect(hdc, 1, 1, win_w - 1, win_h - 1, radius, radius)

                        # 顶部科技蓝光带装饰（Design System v1 --sr-tech）
                        bar_brush = gdi32.CreateSolidBrush(_rgb(110, 168, 254))
                        bar_rc = wintypes.RECT(int(24 * scale), int(3 * scale), win_w - int(24 * scale), int(7 * scale))
                        user32.FillRect(hdc, ctypes.byref(bar_rc), bar_brush)
                        gdi32.DeleteObject(bar_brush)

                        with self._lock:
                            title_txt = self._title
                            sub_txt = self._subtitle

                        gdi32.SetBkMode(hdc, TRANSPARENT_BK)

                        # 主提醒大字（亮星穹金）
                        old_f = gdi32.SelectObject(hdc, font_title)
                        gdi32.SetTextColor(hdc, _rgb(246, 224, 162))
                        rc1 = wintypes.RECT(int(16 * scale), int(14 * scale), win_w - int(16 * scale), int(52 * scale))
                        user32.DrawTextW(hdc, title_txt, -1, ctypes.byref(rc1), DT_CENTER | DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX)

                        # 次级步骤与快捷键提示（浅银蓝）
                        gdi32.SelectObject(hdc, font_sub)
                        gdi32.SetTextColor(hdc, _rgb(198, 209, 236))
                        rc2 = wintypes.RECT(int(16 * scale), int(52 * scale), win_w - int(16 * scale), win_h - int(10 * scale))
                        user32.DrawTextW(hdc, sub_txt, -1, ctypes.byref(rc2), DT_CENTER | DT_VCENTER | DT_SINGLELINE | DT_NOPREFIX)

                        gdi32.SelectObject(hdc, old_f)
                        gdi32.SelectObject(hdc, old_b)
                        gdi32.SelectObject(hdc, old_p)
                        gdi32.DeleteObject(bg_brush)
                        gdi32.DeleteObject(border_pen)
                        user32.EndPaint(hwnd, ctypes.byref(ps))
                    return 0
                if msg == WM_CLOSE:
                    user32.DestroyWindow(hwnd)
                    return 0
                if msg == WM_DESTROY:
                    user32.PostQuitMessage(0)
                    return 0
                return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

            self._wndproc_ref = WNDPROC(_wndproc)
            hinst = kernel32.GetModuleHandleW(None)
            cls_name = f"StarRailOCROverlay_{id(self)}"

            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = self._wndproc_ref
            wc.hInstance = hinst
            wc.lpszClassName = cls_name
            user32.RegisterClassExW(ctypes.byref(wc))

            ex_style = WS_EX_TOPMOST | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
            hwnd = user32.CreateWindowExW(
                ex_style, cls_name, "StarRail-OCR Scanning", WS_POPUP,
                x, y, win_w, win_h, None, None, hinst, None,
            )
            if not hwnd:
                self._ready.set()
                return

            # 半透明 + 圆角裁剪 + 截屏完全隐身（不干扰 OCR）
            user32.SetLayeredWindowAttributes(hwnd, 0, 238, LWA_ALPHA)
            rgn = gdi32.CreateRoundRectRgn(0, 0, win_w + 1, win_h + 1, radius, radius)
            if rgn:
                user32.SetWindowRgn(hwnd, rgn, True)
            user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)

            with self._lock:
                self._hwnd = int(hwnd)
                already_closing = self._closing

            if already_closing:
                user32.DestroyWindow(hwnd)
                self._ready.set()
                return

            user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
            user32.UpdateWindow(hwnd)
            self._ready.set()

            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))

            gdi32.DeleteObject(font_title)
            gdi32.DeleteObject(font_sub)
            user32.UnregisterClassW(cls_name, hinst)
        except Exception:
            self._ready.set()
        finally:
            with self._lock:
                self._hwnd = 0
