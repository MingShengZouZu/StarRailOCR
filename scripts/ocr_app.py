#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""StarRailOCR 独立桌面引导程序入口（遵循 StarRailCore/docs/CONTRACT.md v2.3.3）。

特性：
  - 统一家族视觉与桌面底座：本地轻量 HTTP + pywebview 独立无边框窗口（#080b14 深空主题）；
  - 零侵入冻结核心：扫描任务通过子进程调度既有 run_pipeline.py 五步流水线；
  - StarRailHub 生态互通：读取/配置 bootstrap.json，共享 user/inventory.json，自动发现 MagicData / Calc。
"""

from __future__ import annotations

import argparse
import ctypes
import io
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent.parent
)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from starrail_ocr import hub_core
from starrail_ocr.overlay import ScanOverlay
from starrail_ocr.sync_client import sync_inventory
from starrail_ocr.updater import UpdateManager
from starrail_ocr.window import GameWindow, is_admin as _is_admin

APP_DIR = str(ROOT)


def _read_module_version() -> str:
    """以 module.json.version 为唯一运行态版本号真源（CONTRACT.md §6.1）。"""
    for cand in (ROOT / "module.json", Path(getattr(sys, "_MEIPASS", ROOT)) / "module.json"):
        if cand.is_file():
            try:
                data = json.loads(cand.read_text(encoding="utf-8"))
                ver = str(data.get("version") or "").strip()
                if ver:
                    return ver
            except Exception:
                pass
    return "0.2.1"


def _resolve_web_dir() -> Path:
    candidates = [ROOT / "web"]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "web")
    for c in candidates:
        if c.is_dir():
            return c
    return ROOT / "web"


WEB_DIR = _resolve_web_dir()
APP_ID = "ocr"
APP_VERSION = _read_module_version()
LOG_MAX_BYTES = 2 * 1024 * 1024  # 2 MB 单文件轮转上限（CONTRACT.md §5.3）
WINDOW_TITLE = "背包与体力扫描 - StarRailOCR"
DEFAULT_PORT = 8733
WIN_WIDTH = 720
WIN_HEIGHT = 600
WIN_MIN_SIZE = (660, 540)
BG_COLOR = "#080b14"

MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
}

STEP_RE = re.compile(r"\[(\d)/5\]\s*(.+?)\s*-*$")
STEP_HUMAN_TEXT = {
    1: "正在打开背包…",
    2: "正在扫描背包材料…",
    3: "正在读取开拓力与燃料…",
    4: "正在保存并同步数据…",
    5: "即将完成…",
}


def _safe_stdout() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _log_event(level: str, message: str, root: str = "") -> None:
    """将运行与扫描事件追加写入 <dataRoot>/logs/ocr.log（对齐 CONTRACT.md §2.2 & §5.3 轮转上限 ≤ 2 MB）。"""
    dr = root or hub_core.get_data_root()
    if not dr:
        return
    try:
        lp = hub_core.log_path(APP_ID, dr)
        os.makedirs(os.path.dirname(lp), exist_ok=True)
        if os.path.isfile(lp) and os.path.getsize(lp) >= LOG_MAX_BYTES:
            try:
                os.replace(lp, lp + ".1")
            except OSError:
                pass
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(lp, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] [{level}] {message}\n")
    except Exception:
        pass


def _focus_existing_window(title: str = WINDOW_TITLE) -> bool:
    if os.name != "nt":
        return False
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return False
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def _ensure_dotnet_remote_sources_config() -> None:
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return
    try:
        cfg_path = sys.executable + ".config"
        if os.path.isfile(cfg_path):
            return
        with open(cfg_path, "w", encoding="utf-8") as f:
            f.write(
                '<?xml version="1.0" encoding="utf-8"?>\n'
                "<configuration>\n"
                "  <runtime>\n"
                '    <loadFromRemoteSources enabled="true"/>\n'
                "  </runtime>\n"
                "</configuration>\n"
            )
    except Exception:
        pass


def _ensure_pythonnet_ascii_path() -> None:
    """修复 Windows 下 pythonnet 在中文路径加载 Python.Runtime.dll 失败的问题。"""
    if os.name != "nt":
        return
    try:
        import pythonnet as _pn

        src_rt = os.path.join(os.path.dirname(os.path.abspath(_pn.__file__)), "runtime")
        src_dll = os.path.join(src_rt, "Python.Runtime.dll")
        if not os.path.isfile(src_dll) or src_dll.isascii():
            return
        candidates = [
            os.path.join(os.environ.get("LOCALAPPDATA") or "", "StarRailHub", "pythonnet_rt"),
            os.path.join(os.environ.get("PROGRAMDATA") or r"C:\ProgramData", "StarRailHub", "pythonnet_rt"),
        ]
        ascii_base = ""
        for c in candidates:
            if c and c.isascii():
                try:
                    os.makedirs(os.path.join(c, "runtime"), exist_ok=True)
                    ascii_base = c
                    break
                except OSError:
                    continue
        if not ascii_base:
            return
        dst_rt = os.path.join(ascii_base, "runtime")
        for fn in os.listdir(src_rt):
            sp = os.path.join(src_rt, fn)
            dp = os.path.join(dst_rt, fn)
            if os.path.isfile(sp):
                if (not os.path.isfile(dp)) or os.path.getsize(sp) != os.path.getsize(dp):
                    shutil.copy2(sp, dp)
        _pn.__file__ = os.path.join(ascii_base, "__init__.py")
    except Exception:
        pass


def _detect_game_window() -> Dict[str, Any]:
    try:
        gw = GameWindow()
        found = gw.try_find()
        if not found:
            return {"found": False}
        hwnd, title = found
        w = h = 0
        if sys.platform == "win32":
            import win32gui

            _, _, w, h = win32gui.GetClientRect(hwnd)
        return {
            "found": True,
            "title": title,
            "width": int(w),
            "height": int(h),
            "aspect": round(w / h, 3) if h else 0.0,
        }
    except Exception:
        return {"found": False}


def load_last_summary(root_dir: Path = ROOT) -> Dict[str, Any]:
    """读取最近一次扫描结果（优先本地 output/，辅以共享存档 rev）。"""
    inv_summary = None
    st_summary = None

    inv_path = root_dir / "output" / "inventory.json"
    if inv_path.is_file():
        try:
            raw = json.loads(inv_path.read_text(encoding="utf-8"))
            items = raw.get("items", {}) if isinstance(raw, dict) else {}
            inv_summary = {
                "count": len(items),
                "credits": items.get("2"),
                "updatedAt": raw.get("updatedAt"),
            }
        except Exception:
            pass

    st_path = root_dir / "output" / "stamina.json"
    if st_path.is_file():
        try:
            raw = json.loads(st_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                st_summary = hub_core.normalize_stamina(raw)
        except Exception:
            pass

    shared = hub_core.read_shared_inventory()
    shared_rev = shared.get("rev") if isinstance(shared, dict) else None
    if inv_summary is None and isinstance(shared, dict) and isinstance(shared.get("items"), dict):
        items = shared["items"]
        inv_summary = {
            "count": len(items),
            "credits": items.get("2"),
            "updatedAt": shared.get("updatedAt"),
        }
    if st_summary is None and isinstance(shared, dict) and isinstance(shared.get("stamina"), dict):
        st_summary = hub_core.normalize_stamina(shared["stamina"])

    return {
        "inventory": inv_summary,
        "stamina": st_summary,
        "sharedRev": shared_rev,
    }


class ScanController:
    """后台调度 run_pipeline.py 子进程，提供实时步骤状态、日志流与中止控制。"""

    def __init__(self, root_dir: Path = ROOT) -> None:
        self.root_dir = root_dir
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen[str]] = None
        self.running = False
        self.mode = "full"
        self.status_text = "等待开始"
        self.step_states: Dict[str, str] = {str(i): "pending" for i in range(1, 6)}
        self.logs: List[str] = []
        self.exit_code: Optional[int] = None
        self.finished_at: Optional[str] = None

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "running": self.running,
                "mode": self.mode,
                "statusText": self.status_text,
                "stepStates": dict(self.step_states),
                "logs": list(self.logs[-160:]),
                "exitCode": self.exit_code,
                "finishedAt": self.finished_at,
                "summary": load_last_summary(self.root_dir),
            }

    def start(self, mode: str = "full") -> Tuple[bool, str]:
        if mode not in ("full", "bag", "stamina"):
            return False, f"不支持的扫描模式: {mode}"
        with self._lock:
            if self.running:
                return False, "已有扫描任务正在运行"
            self.running = True
            self.mode = mode
            self.exit_code = None
            self.finished_at = None
            self.logs = []
            self.step_states = {str(i): "pending" for i in range(1, 6)}
            if mode == "bag":
                self.step_states["3"] = "skipped"
            elif mode == "stamina":
                self.step_states["1"] = "skipped"
                self.step_states["2"] = "skipped"
            self.status_text = "正在切换到游戏…"

        t = threading.Thread(target=self._worker, args=(mode,), daemon=True)
        t.start()
        return True, "ok"

    def stop(self) -> bool:
        with self._lock:
            proc = self._proc
        if proc is None or proc.poll() is not None:
            return False
        try:
            if os.name == "nt":
                subprocess.call(
                    ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                proc.terminate()
            return True
        except Exception:
            return False

    def _worker(self, mode: str) -> None:
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--_run-pipeline"]
        else:
            cmd = [sys.executable, "-u", str(self.root_dir / "scripts" / "run_pipeline.py")]
        if mode == "bag":
            cmd.append("--skip-stamina")
        elif mode == "stamina":
            cmd.append("--stamina-only")

        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"

        current_step = 0
        _log_event("INFO", f"开始扫描任务 mode={mode}")
        overlay = ScanOverlay()
        overlay.start("正在切换到游戏 · 按 F8 / F12 停止")
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(self.root_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                bufsize=1,
            )
            with self._lock:
                self._proc = proc

            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.rstrip("\r\n")
                if not line:
                    continue
                step_msg = None
                with self._lock:
                    self.logs.append(line)
                    if len(self.logs) > 300:
                        self.logs = self.logs[-240:]
                    m = STEP_RE.search(line)
                    if m:
                        idx = int(m.group(1))
                        human = STEP_HUMAN_TEXT.get(idx, m.group(2).strip(" -"))
                        for prev in range(1, idx):
                            if self.step_states.get(str(prev)) == "active":
                                self.step_states[str(prev)] = "done"
                        self.step_states[str(idx)] = "active"
                        current_step = idx
                        self.status_text = human
                        step_msg = human.rstrip("…")
                if step_msg:
                    _log_event("INFO", f"步骤 {current_step}/5: {step_msg}")
                    overlay.update(f"{step_msg} · 按 F8 / F12 停止")

            rc = int(proc.wait())
        except Exception as e:
            rc = 1
            _log_event("ERROR", f"扫描进程异常: {e}")
            with self._lock:
                self.logs.append(f"[ERROR] 启动失败: {e}")
        finally:
            overlay.stop()
            _log_event("INFO" if rc == 0 else "WARN", f"扫描结束 mode={mode} exitCode={rc}")
            with self._lock:
                self._proc = None
                self.running = False
                self.exit_code = rc
                self.finished_at = time.strftime("%Y-%m-%dT%H:%M:%S")
                if rc == 0:
                    for k, v in list(self.step_states.items()):
                        if v in ("active", "pending"):
                            self.step_states[k] = "done"
                    self.status_text = "扫描完成"
                else:
                    if current_step:
                        self.step_states[str(current_step)] = "failed"
                    self.status_text = "已停止" if rc == 130 else "扫描未完成"


def build_status_payload(controller: ScanController, *, embedded: bool = False) -> Dict[str, Any]:
    dr = hub_core.get_data_root()
    return {
        "ok": True,
        "id": APP_ID,
        "app": APP_ID,
        "version": APP_VERSION,
        "pid": os.getpid(),
        "embedded": bool(embedded),
        "isAdmin": _is_admin(),
        "gameWindow": _detect_game_window(),
        "hub": {
            "configured": bool(dr),
            "dataRoot": dr,
            "dataDir": hub_core.get_data_dir(root=dr),
            "suggestedRoot": hub_core.default_suggested_root(APP_DIR),
            "services": hub_core.discover_services(root=dr) if dr else {},
            "core": hub_core.get_core_status(root=dr),
        },
        "running": controller.running,
        "lastSummary": load_last_summary(controller.root_dir),
    }


def _native_pick_folder(initial_dir: str = "") -> str:
    """跨独立窗口与 Toolbox 内嵌态可用的原生目录选择器（不依赖 window.pywebview，§5.1）。"""
    if os.name != "nt":
        return ""
    init = initial_dir if initial_dir and os.path.isdir(initial_dir) else ""
    init_escaped = init.replace("'", "''")
    ps_script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
        "$d.Description = '选择 StarRailHub 共享数据目录'; "
        "$d.ShowNewFolderButton = $true; "
        + (f"$d.SelectedPath = '{init_escaped}'; " if init_escaped else "")
        + "if ($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $d.SelectedPath }"
    )
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=flags,
            timeout=120,
        )
        return (res.stdout or "").strip()
    except Exception:
        return ""


def _is_loopback_host(host_header: str) -> bool:
    raw = (host_header or "").strip().lower()
    if not raw:
        return False
    host = raw.split(":", 1)[0]
    return host in ("127.0.0.1", "localhost")


def _is_allowed_origin(origin_or_referer: str) -> bool:
    raw = (origin_or_referer or "").strip()
    if not raw:
        return True
    try:
        u = urllib.parse.urlparse(raw)
        return u.scheme in ("http", "https") and (u.hostname or "").lower() in ("127.0.0.1", "localhost")
    except Exception:
        return False


def _is_allowed_external_url(url: str) -> bool:
    """§8.6：经后端 webbrowser.open() 打开外链时的安全白名单（防任意 URL 注入）。"""
    try:
        u = urllib.parse.urlparse(url)
        return (
            u.scheme == "https"
            and (u.hostname or "").lower() == "github.com"
            and u.path.startswith("/MingShengZouZu/")
        )
    except Exception:
        return False


def make_handler(
    controller: ScanController,
    web_dir: Path = WEB_DIR,
    updater: Optional[UpdateManager] = None,
    embedded_mode: bool = False,
):
    upd = updater or UpdateManager(controller.root_dir, APP_VERSION, embedded_only=embedded_mode)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send_json(self, code: int, obj: Any) -> None:
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _check_write_security(self) -> bool:
            """遵循 CONTRACT.md §4.2：校验 Host / Origin / Content-Type，防止跨站 CSRF 与 DNS Rebinding。"""
            if not _is_loopback_host(self.headers.get("Host", "")):
                self._send_json(403, {"error": "forbidden host"})
                return False
            origin = self.headers.get("Origin", "")
            referer = self.headers.get("Referer", "")
            if origin and not _is_allowed_origin(origin):
                self._send_json(403, {"error": "forbidden origin"})
                return False
            if not origin and referer and not _is_allowed_origin(referer):
                self._send_json(403, {"error": "forbidden referer"})
                return False
            ctype = (self.headers.get("Content-Type") or "").lower()
            if "application/json" not in ctype:
                self._send_json(415, {"error": "Content-Type must be application/json"})
                return False
            return True

        def _read_json(self) -> Dict[str, Any]:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0:
                return {}
            body = self.rfile.read(n).decode("utf-8", errors="replace")
            try:
                data = json.loads(body)
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            if path == "/api/status":
                self._send_json(200, build_status_payload(controller, embedded=embedded_mode))
                return
            if path == "/api/scan/state":
                self._send_json(200, controller.snapshot())
                return
            if path == "/api/app/check-update":
                self._send_json(200, upd.check_update())
                return
            if path == "/api/app/update-progress":
                self._send_json(200, upd.snapshot())
                return
            if path.startswith("/api/core-icon/") and path.endswith(".png"):
                icon_name = path.rsplit("/", 1)[-1]
                stem = icon_name[:-4]
                if stem.isdigit():
                    data_dir = hub_core.get_data_dir()
                    if data_dir:
                        icon_file = (Path(data_dir) / "assets" / "icon" / "item" / icon_name).resolve()
                        if icon_file.is_file():
                            raw_img = icon_file.read_bytes()
                            self.send_response(200)
                            self.send_header("Content-Type", "image/png")
                            self.send_header("Content-Length", str(len(raw_img)))
                            self.send_header("Cache-Control", "public, max-age=3600")
                            self.end_headers()
                            self.wfile.write(raw_img)
                            return
                self._send_json(404, {"error": "icon not found"})
                return

            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            target = (web_dir / rel).resolve()
            try:
                target.relative_to(web_dir.resolve())
            except ValueError:
                self._send_json(403, {"error": "forbidden"})
                return
            if not target.is_file():
                self._send_json(404, {"error": "not found"})
                return
            data = target.read_bytes()
            ctype = MIME.get(target.suffix.lower(), "application/octet-stream")
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:
            if not self._check_write_security():
                return

            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            if path == "/api/dialog/pick-folder":
                body = self._read_json()
                picked = _native_pick_folder(str(body.get("initialDir") or ""))
                self._send_json(200, {"ok": True, "path": picked})
                return

            if path == "/api/hub/root":
                body = self._read_json()
                dr = str(body.get("dataRoot") or "").strip()
                if not dr:
                    self._send_json(400, {"error": "dataRoot 不能为空"})
                    return
                saved = hub_core.save_bootstrap(dr)
                self._send_json(200, {"ok": True, "dataRoot": saved})
                return

            if path == "/api/scan/start":
                body = self._read_json()
                mode = str(body.get("mode") or "full")
                ok, msg = controller.start(mode=mode)
                self._send_json(200 if ok else 409, {"ok": ok, "message": msg})
                return

            if path == "/api/scan/stop":
                stopped = controller.stop()
                self._send_json(200, {"ok": stopped})
                return

            if path == "/api/sync":
                inv_path = controller.root_dir / "output" / "inventory.json"
                st_path = controller.root_dir / "output" / "stamina.json"
                items = None
                stamina = None
                if inv_path.is_file():
                    raw = json.loads(inv_path.read_text(encoding="utf-8"))
                    items = raw.get("items", raw) if isinstance(raw, dict) else None
                if st_path.is_file():
                    stamina = json.loads(st_path.read_text(encoding="utf-8"))
                if not items and not stamina:
                    self._send_json(400, {"error": "尚无本地扫描结果可同步"})
                    return
                res = sync_inventory(items=items, stamina=stamina)
                ok_pushes = [p["target"] for p in res["pushes"] if p["ok"]]
                parts = []
                if res["sharedWritten"]:
                    parts.append(f"已写入共享存档 (rev #{res['sharedRev']})")
                if ok_pushes:
                    parts.append("已推送至 " + " / ".join(ok_pushes))
                msg = "；".join(parts) if parts else "本地结果已就绪（未检测到在线服务）"
                self._send_json(200, {"ok": True, "message": msg, "result": res})
                return

            if path == "/api/app/update":
                body = self._read_json()
                req_embedded = bool(body.get("embedded")) or embedded_mode
                rotate_mirror = bool(body.get("rotateMirror"))
                ok, msg = upd.start_patch_update(rotate_mirror=rotate_mirror, embedded=req_embedded)
                self._send_json(200 if ok else 409, {"ok": ok, "message": msg, "error": None if ok else msg})
                return

            if path == "/api/app/update-cancel":
                upd.cancel()
                self._send_json(200, {"ok": True})
                return

            if path == "/api/open-url":
                body = self._read_json()
                raw_url = str(body.get("url") or "").strip()
                if not _is_allowed_external_url(raw_url):
                    self._send_json(400, {"ok": False, "error": "仅允许打开 StarRailHub 官方 GitHub 链接"})
                    return
                try:
                    webbrowser.open(raw_url)
                    self._send_json(200, {"ok": True})
                except Exception as e:
                    self._send_json(500, {"ok": False, "error": f"打开浏览器失败：{e}"})
                return

            self._send_json(404, {"error": "not found"})

    return Handler


def _probe_local_status(port: int, timeout: float = 0.6) -> Optional[Dict[str, Any]]:
    """绕过系统代理探活本机端口的 /api/status（CONTRACT.md §4.3 & §5.3）。"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/api/status", timeout=timeout) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                return data if isinstance(data, dict) else None
    except Exception:
        return None
    return None


def start_server(
    controller: ScanController,
    port: int = DEFAULT_PORT,
    web_dir: Path = WEB_DIR,
    updater: Optional[UpdateManager] = None,
    embedded_mode: bool = False,
) -> tuple[ThreadingHTTPServer, int]:
    handler_cls = make_handler(
        controller,
        web_dir=web_dir,
        updater=updater,
        embedded_mode=embedded_mode,
    )
    for p in range(port, port + 20):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), handler_cls)
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            return srv, p
        except OSError:
            continue
    raise OSError(f"无法绑定本地端口 {port}..{port + 19}")


class WindowApi:
    """暴露给 pywebview 前端的轻量窗口控制与目录选择器。"""

    def __init__(self) -> None:
        self._window = None
        self._maximized = False

    def bind(self, window: Any) -> None:
        self._window = window

    def minimize(self) -> None:
        if self._window:
            self._window.minimize()

    def toggle_maximize(self) -> None:
        if not self._window:
            return
        if self._maximized:
            self._window.restore()
            self._maximized = False
        else:
            self._window.maximize()
            self._maximized = True

    def close(self) -> None:
        if self._window:
            self._window.destroy()

    def pick_folder(self, initial_dir: str = "") -> str:
        if not self._window:
            return ""
        import webview

        directory = initial_dir if initial_dir and os.path.isdir(initial_dir) else ""
        res = self._window.create_file_dialog(webview.FOLDER_DIALOG, directory=directory)
        if res and len(res) > 0:
            return str(res[0])
        return ""


def _dispatch_internal_cli(argv: List[str]) -> Optional[int]:
    """PyInstaller 打包态下的内部子进程分发，保持 5 步进程隔离且不改动冻结扫描核心。"""
    if not argv:
        return None
    if argv[0] == "--_run-pipeline":
        from scripts import run_pipeline

        return int(run_pipeline.main(argv[1:]))
    if argv[0] == "--_run-step" and len(argv) >= 2:
        step_name = Path(argv[1]).stem
        rest = argv[2:]
        import importlib

        mod = importlib.import_module(f"scripts.{step_name}")
        return int(mod.main(rest))
    return None


def _smoke_dispatch_in_memory(handler_cls: Any, path: str) -> Tuple[int, bytes]:
    """受限沙箱无法绑定回环端口时的内存级路由自检兜底。"""
    raw_req = f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{DEFAULT_PORT}\r\nConnection: close\r\n\r\n".encode("utf-8")
    rbuf = io.BytesIO(raw_req)
    wbuf = io.BytesIO()

    class _FakeSock:
        def makefile(self, mode: str, *_args: Any, **_kwargs: Any):
            return rbuf if "r" in mode else wbuf

        def sendall(self, data: bytes) -> None:
            wbuf.write(data)

        def close(self) -> None:
            pass

    class _FakeSrv:
        server_name = "127.0.0.1"
        server_port = DEFAULT_PORT

    handler_cls(_FakeSock(), ("127.0.0.1", 0), _FakeSrv())
    raw = wbuf.getvalue()
    head, _, body = raw.partition(b"\r\n\r\n")
    status = int(head.splitlines()[0].decode("latin-1").split(" ", 2)[1])
    return status, body


def run_smoke_test(root_dir: Path = ROOT, web_dir: Path = WEB_DIR) -> int:
    """无头启动自检（CONTRACT.md §5.3）：校验路由、静态资源、内置词典与基础依赖，通过后返回 0。"""
    required_web = ("index.html", "style.css", "app.js", "assets/app.svg")
    for rel in required_web:
        p = web_dir / rel
        if not p.is_file():
            print(f"[StarRailOCR] smoke-test FAIL: 缺少静态资源 {p}", file=sys.stderr)
            return 1

    catalog_file = root_dir / "data" / "items_catalog.json"
    if not catalog_file.is_file():
        print(f"[StarRailOCR] smoke-test FAIL: 缺少内置材料词典 {catalog_file}", file=sys.stderr)
        return 1

    # 校验核心模块可正常导入
    from starrail_ocr import catalog as _catalog  # noqa: F401
    from starrail_ocr import hub_core as _hc  # noqa: F401
    from starrail_ocr import updater as _upd  # noqa: F401

    controller = ScanController(root_dir)
    updater = UpdateManager(root_dir, APP_VERSION, embedded_only=True)
    handler_cls = make_handler(controller, web_dir=web_dir, updater=updater, embedded_mode=True)

    status_obj: Dict[str, Any] = {}
    html_bytes = b""
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(f"http://127.0.0.1:{port}/api/status", timeout=3.0) as resp:
                assert resp.status == 200
                status_obj = json.loads(resp.read().decode("utf-8"))
            with opener.open(f"http://127.0.0.1:{port}/index.html", timeout=3.0) as resp:
                assert resp.status == 200
                html_bytes = resp.read()
        finally:
            srv.shutdown()
            srv.server_close()
    except OSError:
        # 沙箱环境禁用回环 socket 时，平滑降级为同进程 Handler 分发校验
        code_s, body_s = _smoke_dispatch_in_memory(handler_cls, "/api/status")
        if code_s != 200:
            print(f"[StarRailOCR] smoke-test FAIL: /api/status HTTP {code_s}", file=sys.stderr)
            return 1
        status_obj = json.loads(body_s.decode("utf-8"))
        code_h, html_bytes = _smoke_dispatch_in_memory(handler_cls, "/index.html")
        if code_h != 200:
            print(f"[StarRailOCR] smoke-test FAIL: /index.html HTTP {code_h}", file=sys.stderr)
            return 1

    if not status_obj.get("ok") or status_obj.get("id") != APP_ID or not status_obj.get("version"):
        print(f"[StarRailOCR] smoke-test FAIL: /api/status 字段异常: {status_obj}", file=sys.stderr)
        return 1
    if b"StarRailOCR" not in html_bytes:
        print("[StarRailOCR] smoke-test FAIL: index.html 内容异常", file=sys.stderr)
        return 1

    print(f"[StarRailOCR] smoke-test PASS (v{APP_VERSION}, id={APP_ID})", flush=True)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    _safe_stdout()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    internal_rc = _dispatch_internal_cli(raw_argv)
    if internal_rc is not None:
        return internal_rc

    ap = argparse.ArgumentParser(description="StarRailOCR 独立桌面引导程序")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="本地 HTTP 端口（默认 8733）")
    ap.add_argument("--no-gui", action="store_true", help="仅启动本地 HTTP 服务，不打开桌面窗口")
    ap.add_argument("--smoke-test", action="store_true", help="无头启动自检（校验路由、静态资源与依赖，通过退出 0）")
    args = ap.parse_args(raw_argv)

    if args.smoke_test:
        return run_smoke_test(ROOT, WEB_DIR)

    if not args.no_gui:
        if _focus_existing_window():
            return 0
        # §5.3：默认端口已存在同模块实例时复用并尝试前置，防双开闪退
        existing = _probe_local_status(args.port)
        if existing and existing.get("id") == APP_ID and not existing.get("embedded"):
            _focus_existing_window()
            return 0

    controller = ScanController(ROOT)
    updater = UpdateManager(ROOT, APP_VERSION, embedded_only=bool(args.no_gui))
    srv, actual_port = start_server(
        controller,
        port=args.port,
        updater=updater,
        embedded_mode=bool(args.no_gui),
    )
    base_url = f"http://127.0.0.1:{actual_port}"

    hub_root = hub_core.get_data_root()
    if hub_root:
        hub_core.register_service(APP_ID, base_url, version=APP_VERSION, root=hub_root)
        _log_event("INFO", f"StarRailOCR v{APP_VERSION} 启动 ({base_url})", root=hub_root)

    try:
        if args.no_gui:
            stop_ev = threading.Event()

            def _on_sig(_signum, _frame):
                stop_ev.set()

            for sig_name in ("SIGTERM", "SIGINT"):
                sig = getattr(signal, sig_name, None)
                if sig is not None:
                    try:
                        signal.signal(sig, _on_sig)
                    except Exception:
                        pass

            print(f"[StarRailOCR] 服务已启动: {base_url}", flush=True)
            try:
                while not stop_ev.is_set():
                    stop_ev.wait(0.5)
            except KeyboardInterrupt:
                pass
            return 0

        _ensure_dotnet_remote_sources_config()
        _ensure_pythonnet_ascii_path()
        import webview

        api = WindowApi()
        win = webview.create_window(
            WINDOW_TITLE,
            url=base_url,
            width=WIN_WIDTH,
            height=WIN_HEIGHT,
            min_size=WIN_MIN_SIZE,
            frameless=True,
            easy_drag=False,
            background_color=BG_COLOR,
            js_api=api,
        )
        api.bind(win)

        storage_path = None
        if hub_root:
            storage_path = hub_core.cache_dir(APP_ID, hub_root)
            os.makedirs(storage_path, exist_ok=True)
        webview.start(storage_path=storage_path, private_mode=False)
        return 0
    finally:
        controller.stop()
        srv.shutdown()
        if hub_root:
            _log_event("INFO", "StarRailOCR 退出", root=hub_root)
            hub_core.unregister_service(APP_ID, root=hub_root)


if __name__ == "__main__":
    raise SystemExit(main())
