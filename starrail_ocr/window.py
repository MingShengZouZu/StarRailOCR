"""Windows 窗口管理、4K DPI 适配、高速截屏与输入控制。"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence, Tuple

import numpy as np

from .config import RectPx

# Windows 虚拟键码（仅保留 F8 / F12 作为急停热键，不再占用 Esc）
VK_F8 = 0x77
VK_F12 = 0x7B
# 硬件扫描码（DirectInput / Unity 游戏按键必需）
SC_ESC = 0x01
SC_B = 0x30
SC_M = 0x32
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_uint32),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_uint16),
        ("wScan", ctypes.c_uint16),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("u", _INPUT_UNION)]


def _send_mouse_input(flags: int, mouse_data: int = 0) -> None:
    inp = _INPUT(type=INPUT_MOUSE, u=_INPUT_UNION(mi=_MOUSEINPUT(0, 0, mouse_data & 0xFFFFFFFF, flags, 0, 0)))
    ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))


def _send_key_scancode(scan_code: int, key_up: bool = False) -> None:
    flags = KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if key_up else 0)
    inp = _INPUT(type=INPUT_KEYBOARD, u=_INPUT_UNION(ki=_KEYBDINPUT(0, scan_code, flags, 0, 0)))
    ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))


def get_foreground_hwnd() -> Optional[int]:
    """获取当前前台窗口句柄，用于扫描结束后切回原窗口。"""
    if sys.platform != "win32":
        return None
    try:
        hwnd = int(ctypes.windll.user32.GetForegroundWindow())
        return hwnd if hwnd else None
    except Exception:
        return None


def focus_hwnd(hwnd: Optional[int]) -> None:
    """将指定窗口句柄可靠切回前台（绕过 Windows 后台子进程 SetForegroundWindow 拦截）。"""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        import win32con
        import win32gui
        import win32process

        if not win32gui.IsWindow(hwnd):
            return
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        else:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)

        user32 = ctypes.windll.user32
        fg_hwnd = win32gui.GetForegroundWindow()
        cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        fg_tid = win32process.GetWindowThreadProcessId(fg_hwnd)[0] if fg_hwnd else 0
        tgt_tid = win32process.GetWindowThreadProcessId(hwnd)[0]

        attached_fg = False
        attached_tgt = False
        try:
            if fg_tid and fg_tid != cur_tid:
                attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
            if tgt_tid and tgt_tid != cur_tid:
                attached_tgt = bool(user32.AttachThreadInput(cur_tid, tgt_tid, True))
            win32gui.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
        finally:
            if attached_tgt:
                user32.AttachThreadInput(cur_tid, tgt_tid, False)
            if attached_fg:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
    except Exception:
        pass


def discover_game_exe(explicit_path: str | Path | None = None) -> Optional[Path]:
    """自动探测本地 StarRail.exe 路径（显式配置 > 环境变量 > 注册表 > 常见安装目录）。"""
    candidates: list[Path] = []
    for raw in (explicit_path, os.environ.get("STARRAIL_EXE")):
        if raw:
            p = Path(raw)
            candidates.extend([p, p / "StarRail.exe", p / "Games" / "StarRail.exe"])

    if sys.platform == "win32":
        try:
            import winreg

            def _scan_hyp(root, base_sub: str, depth: int = 0) -> None:
                if depth > 4:
                    return
                try:
                    with winreg.OpenKey(root, base_sub) as k:
                        try:
                            val, _ = winreg.QueryValueEx(k, "GameInstallPath")
                            if isinstance(val, str) and val:
                                candidates.append(Path(val) / "StarRail.exe")
                        except OSError:
                            pass
                        idx = 0
                        while True:
                            try:
                                child = winreg.EnumKey(k, idx)
                                idx += 1
                                if depth == 0 or "hkrpg" in child.lower() or "star" in child.lower() or "standalone" in child.lower() or "_" in child:
                                    _scan_hyp(root, f"{base_sub}\\{child}", depth + 1)
                            except OSError:
                                break
                except OSError:
                    pass

            for sub in (r"Software\miHoYo\HYP", r"Software\Cognosphere\HYP"):
                _scan_hyp(winreg.HKEY_CURRENT_USER, sub)

            for sub in (
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\崩坏：星穹铁道",
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Star Rail",
            ):
                try:
                    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, sub) as k:
                        val, _ = winreg.QueryValueEx(k, "InstallPath")
                        if isinstance(val, str) and val:
                            candidates.extend([Path(val) / "Games" / "StarRail.exe", Path(val) / "StarRail.exe"])
                except OSError:
                    pass
        except Exception:
            pass

    for drive in ("C:", "D:", "E:", "F:", "G:"):
        candidates.extend(
            [
                Path(f"{drive}\\Star Rail\\Games\\StarRail.exe"),
                Path(f"{drive}\\HoYoPlay\\games\\Star Rail Games\\StarRail.exe"),
                Path(f"{drive}\\Program Files\\Star Rail\\Games\\StarRail.exe"),
                Path(f"{drive}\\Program Files\\HoYoPlay\\games\\Star Rail Games\\StarRail.exe"),
            ]
        )

    for cand in candidates:
        try:
            if cand.is_file() and cand.name.lower() == "starrail.exe":
                return cand
        except OSError:
            continue
    return None


def launch_game(exe_path: str | Path) -> None:
    """启动 StarRail.exe（脱离当前控制台进程组）。"""
    exe = Path(exe_path)
    if not exe.is_file():
        raise FileNotFoundError(f"找不到游戏可执行文件: {exe}")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([str(exe)], cwd=str(exe.parent), creationflags=flags)


def is_admin() -> bool:
    """检测当前进程是否具有 Windows 管理员权限（控制提权游戏窗口所必需）。"""
    if sys.platform != "win32":
        return True
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def enable_dpi_awareness() -> None:
    """强制启用 Per-Monitor DPI Awareness V2，避免 4K 150%/200% 缩放下坐标错位。"""
    if sys.platform != "win32":
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass


def is_abort_key_pressed() -> bool:
    """检测用户是否按下了 F8 / F12（急停热键，不再监听 Esc 以避免与游戏操作冲突）。"""
    if sys.platform != "win32":
        return False
    user32 = ctypes.windll.user32
    return bool(
        (user32.GetAsyncKeyState(VK_F8) & 0x8000)
        or (user32.GetAsyncKeyState(VK_F12) & 0x8000)
    )


class AbortWatcher:
    """独立后台急停监听器：20ms 高频轮询 F8 / F12，点按一次即永久锁存，绝不漏键。"""

    def __init__(self, on_abort=None) -> None:
        self.event = threading.Event()
        self._stop = threading.Event()
        self._on_abort = on_abort
        self._thread: threading.Thread | None = None

    @property
    def aborted(self) -> bool:
        return self.event.is_set()

    def trigger(self) -> None:
        if not self.event.is_set():
            self.event.set()
            if callable(self._on_abort):
                try:
                    self._on_abort()
                except Exception:
                    pass

    def sleep(self, seconds: float) -> bool:
        """可中断等待；若期间触发急停则返回 True（表示已中止）。"""
        return self.event.wait(timeout=max(0.0, seconds))

    def _loop(self) -> None:
        while not self._stop.is_set() and not self.event.is_set():
            if is_abort_key_pressed():
                self.trigger()
                break
            self._stop.wait(0.02)

    def start(self) -> "AbortWatcher":
        # 启动前清空上次按键残留状态
        if sys.platform == "win32":
            user32 = ctypes.windll.user32
            for vk in (VK_F8, VK_F12):
                user32.GetAsyncKeyState(vk)
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=0.2)
            self._thread = None

    def __enter__(self) -> "AbortWatcher":
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()


@dataclass(frozen=True)
class WindowRect:
    """游戏窗口客户区在屏幕上的物理像素坐标。"""

    hwnd: int
    title: str
    left: int
    top: int
    width: int
    height: int

    @property
    def aspect_ratio(self) -> float:
        return self.width / self.height if self.height else 0.0


class GameWindow:
    """封装崩铁游戏窗口的查找、截图与鼠标/滚轮操作。"""

    def __init__(self, titles: Sequence[str] = ("崩坏：星穹铁道", "Honkai: Star Rail")) -> None:
        enable_dpi_awareness()
        self.titles = tuple(titles)
        self._mss = None
        self.rect: WindowRect | None = None

    def _get_mss(self):
        if self._mss is None:
            import mss

            self._mss = mss.mss()
        return self._mss

    def close(self) -> None:
        if self._mss is not None:
            try:
                self._mss.close()
            except Exception:
                pass
            self._mss = None

    def __enter__(self) -> "GameWindow":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def try_find(self) -> Optional[Tuple[int, str]]:
        """非阻塞查找崩铁游戏窗口，找到返回 (hwnd, title)，未找到返回 None。"""
        if sys.platform != "win32":
            return None
        import win32gui

        matched: list[Tuple[int, str]] = []

        def _enum_cb(hwnd: int, _extra) -> None:
            if not win32gui.IsWindowVisible(hwnd):
                return
            title = win32gui.GetWindowText(hwnd).strip()
            if not title:
                return
            for kw in self.titles:
                if title == kw or kw in title:
                    matched.append((hwnd, title))
                    break

        win32gui.EnumWindows(_enum_cb, None)
        if not matched:
            return None
        matched.sort(key=lambda pair: (pair[1] not in self.titles, len(pair[1])))
        return matched[0]

    def find_and_focus(self) -> WindowRect:
        """查找崩铁窗口、恢复最小化状态并置于前台，返回客户区物理像素框。"""
        if sys.platform != "win32":
            raise RuntimeError("GameWindow 仅支持 Windows 平台")

        import win32con
        import win32gui

        found = self.try_find()
        if found is None:
            raise RuntimeError(
                f"未找到《崩坏：星穹铁道》游戏窗口（尝试匹配标题: {', '.join(self.titles)}）。"
                "请先启动游戏或配置 StarRail.exe 路径。"
            )
        hwnd, title = found

        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            time.sleep(0.2)

        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            # 某些权限场景下 SetForegroundWindow 可能失败，先最小化/前置或提示管理员运行
            pass
        time.sleep(0.15)

        left_top = win32gui.ClientToScreen(hwnd, (0, 0))
        _, _, w, h = win32gui.GetClientRect(hwnd)
        if w <= 0 or h <= 0:
            raise RuntimeError(f"游戏窗口客户区尺寸异常: {w}x{h}")

        self.rect = WindowRect(
            hwnd=hwnd,
            title=title,
            left=left_top[0],
            top=left_top[1],
            width=w,
            height=h,
        )
        return self.rect

    def capture_full(self) -> np.ndarray:
        """截取游戏客户区全图，返回 OpenCV BGR 格式 ndarray。"""
        if self.rect is None:
            self.find_and_focus()
        assert self.rect is not None
        sct = self._get_mss()
        monitor = {
            "left": self.rect.left,
            "top": self.rect.top,
            "width": self.rect.width,
            "height": self.rect.height,
        }
        raw = np.asarray(sct.grab(monitor))
        return raw[:, :, :3].copy()  # BGRA -> BGR

    def capture_region(self, roi_px: RectPx) -> np.ndarray:
        """直接截取客户区内指定像素框，返回 BGR ndarray。"""
        if self.rect is None:
            self.find_and_focus()
        assert self.rect is not None
        x1, y1, x2, y2 = roi_px
        sct = self._get_mss()
        monitor = {
            "left": self.rect.left + x1,
            "top": self.rect.top + y1,
            "width": max(1, x2 - x1),
            "height": max(1, y2 - y1),
        }
        raw = np.asarray(sct.grab(monitor))
        return raw[:, :, :3].copy()

    def move_to(self, client_x: int, client_y: int) -> None:
        """将鼠标移动到客户区像素坐标 (client_x, client_y)。"""
        assert self.rect is not None
        sx = self.rect.left + client_x
        sy = self.rect.top + client_y
        ctypes.windll.user32.SetCursorPos(int(sx), int(sy))

    def click(self, client_x: int, client_y: int, hold: float = 0.02) -> None:
        """在客户区像素坐标执行左键点击（使用 SendInput 提升游戏响应稳定性）。"""
        self.move_to(client_x, client_y)
        time.sleep(0.015)
        _send_mouse_input(MOUSEEVENTF_LEFTDOWN)
        time.sleep(hold)
        _send_mouse_input(MOUSEEVENTF_LEFTUP)

    def press_key(self, scan_code: int, hold: float = 0.04) -> None:
        """通过硬件扫描码向游戏发送一次键盘按键（适配 Unity/DirectInput）。"""
        _send_key_scancode(scan_code, key_up=False)
        time.sleep(hold)
        _send_key_scancode(scan_code, key_up=True)

    def close_game(self) -> bool:
        """向游戏窗口发送 WM_CLOSE 优雅关闭游戏。"""
        if sys.platform != "win32" or self.rect is None:
            return False
        try:
            import win32con
            import win32gui

            if win32gui.IsWindow(self.rect.hwnd):
                win32gui.PostMessage(self.rect.hwnd, win32con.WM_CLOSE, 0, 0)
                return True
        except Exception:
            pass
        return False

    def scroll(
        self,
        client_x: int,
        client_y: int,
        notches: int,
        step_delay: float = 0.018,
        abort_event: threading.Event | None = None,
    ) -> None:
        """在指定客户区坐标处分步滚动滚轮（负值向下，正值向上），支持急停随时打断。"""
        if abort_event is not None and abort_event.is_set():
            return
        self.move_to(client_x, client_y)
        if abort_event is not None and abort_event.wait(0.04):
            return
        elif abort_event is None:
            time.sleep(0.04)
        direction = -1 if notches < 0 else 1
        delta = direction * WHEEL_DELTA
        for _ in range(abs(notches)):
            if abort_event is not None and abort_event.is_set():
                return
            _send_mouse_input(MOUSEEVENTF_WHEEL, delta)
            if abort_event is not None:
                if abort_event.wait(step_delay):
                    return
            else:
                time.sleep(step_delay)
