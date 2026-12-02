#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""StarRailOCR 轻量本体自更新器（严格对齐 CONTRACT.md v2.5 §4.5 & §5.4）。

特性：
  - 纯 Python 标准库（urllib + zipfile + hashlib），零额外依赖；
  - 公共 GitHub 镜像回退链 + 直连兜底（支持 <dataRoot>/user/settings.json 自定义覆盖）；
  - 增量补丁优先（StarRailOCR-<ver>-app-patch.zip + .sha256），备份后原子覆盖，失败自动回滚；
  - 统一可视化进度 JSON 契约（stage / stageLabel / percent / downloadedBytes / totalBytes / speedBps / mirror / done / error）；
  - 支持取消下载与切换镜像重试。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import hub_core

REPO = "MingShengZouZu/StarRailOCR"
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_WEB = f"https://github.com/{REPO}/releases/latest"

DEFAULT_MIRRORS: Tuple[str, ...] = (
    "https://ghfast.top/",
    "https://ghproxy.net/",
    "",
)

# 仅允许补丁包覆盖的安全业务路径，严禁触碰用户数据或 _internal 运行时
ALLOWED_PATCH_PREFIXES = ("web/", "data/", "starrail_ocr/", "scripts/", "docs/")
ALLOWED_PATCH_ROOT_FILES = ("module.json", "README.md", "requirements.txt", "LICENSE")


def parse_version(ver: str) -> Tuple[int, ...]:
    raw = (ver or "").strip().lstrip("vV").split("-", 1)[0]
    parts: List[int] = []
    for p in raw.split("."):
        try:
            parts.append(int(p))
        except ValueError:
            parts.append(0)
    return tuple(parts) if parts else (0,)


def is_newer_version(latest: str, current: str) -> bool:
    return parse_version(latest) > parse_version(current)


def get_mirrors(root: str = "") -> List[str]:
    """按 §4.5 读取公共镜像回退链，支持 <dataRoot>/user/settings.json 覆盖，始终保留直连兜底。"""
    mirrors: List[str] = []
    dr = root or hub_core.get_data_root()
    if dr:
        sp = os.path.join(dr, "user", "settings.json")
        if os.path.isfile(sp):
            try:
                data = json.loads(Path(sp).read_text(encoding="utf-8"))
                custom = data.get("githubMirrors") or data.get("mirrors")
                if isinstance(custom, list):
                    for m in custom:
                        if isinstance(m, str):
                            mirrors.append(m.strip())
            except Exception:
                pass
    if not mirrors:
        mirrors = list(DEFAULT_MIRRORS)
    if "" not in mirrors:
        mirrors.append("")
    return mirrors


def mirror_display_name(prefix: str) -> str:
    if not prefix:
        return "GitHub 直连"
    try:
        u = urllib.parse.urlparse(prefix)
        return u.netloc or prefix.rstrip("/")
    except Exception:
        return prefix.rstrip("/")


def _apply_mirror(url: str, prefix: str) -> str:
    if not prefix:
        return url
    return prefix.rstrip("/") + "/" + url.lstrip("/")


def _user_agent(version: str) -> str:
    return f"StarRailHub/ocr/{version}"


def _parse_sha256_text(text: str) -> str:
    for line in (text or "").splitlines():
        token = line.strip().split()
        if token and len(token[0]) == 64:
            cand = token[0].lower()
            if all(c in "0123456789abcdef" for c in cand):
                return cand
    return ""


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def _is_safe_patch_member(name: str) -> bool:
    norm = name.replace("\\", "/").lstrip("/")
    if not norm or norm.endswith("/") or ".." in norm.split("/"):
        return False
    if norm in ALLOWED_PATCH_ROOT_FILES:
        return True
    return any(norm.startswith(p) for p in ALLOWED_PATCH_PREFIXES)


def apply_patch_zip_atomic(zip_path: Path, target_root: Path) -> int:
    """将校验通过的增量补丁包原子覆盖至 target_root，失败自动回滚。"""
    with zipfile.ZipFile(zip_path, "r") as zf:
        members = [m for m in zf.namelist() if _is_safe_patch_member(m)]
        if not members:
            raise ValueError("补丁包中未找到可安全应用的业务文件")

        backup_dir = Path(tempfile.mkdtemp(prefix="starrail_ocr_bak_"))
        touched: List[Tuple[Path, Optional[Path]]] = []
        try:
            for member in members:
                rel = member.replace("\\", "/").lstrip("/")
                dst = (target_root / rel).resolve()
                dst.relative_to(target_root.resolve())
                bak: Optional[Path] = None
                if dst.is_file():
                    bak = backup_dir / rel
                    bak.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(dst, bak)
                dst.parent.mkdir(parents=True, exist_ok=True)
                tmp = dst.with_name(dst.name + ".upd.tmp")
                with zf.open(member, "r") as src_f, tmp.open("wb") as out_f:
                    shutil.copyfileobj(src_f, out_f)
                os.replace(tmp, dst)
                touched.append((dst, bak))
            return len(touched)
        except Exception:
            # 失败自动回滚已覆盖文件
            for dst, bak in reversed(touched):
                try:
                    if bak and bak.is_file():
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(bak, dst)
                    elif dst.is_file():
                        dst.unlink()
                except Exception:
                    pass
            raise
        finally:
            shutil.rmtree(backup_dir, ignore_errors=True)


class UpdateManager:
    """管理非阻塞版本检查与符合 §5.4 契约的增量补丁下载/应用状态机。"""

    def __init__(self, root_dir: Path, current_version: str, embedded_only: bool = False) -> None:
        self.root_dir = Path(root_dir)
        self.current_version = current_version
        self.embedded_only = embedded_only
        self._lock = threading.Lock()
        self._cancel_ev = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_check: Optional[Dict[str, Any]] = None
        self._mirror_offset = 0
        self._state: Dict[str, Any] = self._idle_state()

    def _idle_state(self) -> Dict[str, Any]:
        return {
            "stage": "idle",
            "stageLabel": "等待检查更新",
            "percent": 0.0,
            "downloadedBytes": 0,
            "totalBytes": 0,
            "speedBps": 0,
            "mirror": "",
            "done": False,
            "error": None,
            "releaseUrl": RELEASES_WEB,
            "appliedFiles": 0,
        }

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def _update_state(self, **kwargs: Any) -> None:
        with self._lock:
            self._state.update(kwargs)

    def check_update(self, timeout: float = 8.0) -> Dict[str, Any]:
        """查询 GitHub 最新 Release（连接/读取超时遵循 §4.5 基线）。"""
        req = urllib.request.Request(
            RELEASES_API,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": _user_agent(self.current_version),
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except Exception as e:
            return {
                "ok": False,
                "currentVersion": self.current_version,
                "hasUpdate": False,
                "releaseUrl": RELEASES_WEB,
                "error": f"检查更新失败：{e}",
            }

        tag = str(data.get("tag_name") or "").strip()
        latest = tag.lstrip("vV")
        html_url = str(data.get("html_url") or RELEASES_WEB)
        assets = data.get("assets") or []

        patch_asset = None
        patch_sha_asset = None
        release_asset = None
        for a in assets:
            name = str(a.get("name") or "")
            dl = str(a.get("browser_download_url") or "")
            size = int(a.get("size") or 0)
            if name.endswith("-app-patch.zip"):
                patch_asset = {"name": name, "url": dl, "size": size}
            elif name.endswith("-app-patch.zip.sha256"):
                patch_sha_asset = {"name": name, "url": dl, "size": size}
            elif name.endswith("-release.zip"):
                release_asset = {"name": name, "url": dl, "size": size}

        result = {
            "ok": True,
            "currentVersion": self.current_version,
            "latestVersion": latest or self.current_version,
            "tag": tag,
            "hasUpdate": bool(latest) and is_newer_version(latest, self.current_version),
            "hasPatch": patch_asset is not None,
            "patchAsset": patch_asset,
            "patchShaAsset": patch_sha_asset,
            "releaseAsset": release_asset,
            "releaseUrl": html_url,
            "notes": str(data.get("body") or "")[:600],
        }
        with self._lock:
            self._last_check = result
        return result

    def cancel(self) -> bool:
        self._cancel_ev.set()
        return True

    def start_patch_update(
        self,
        *,
        rotate_mirror: bool = False,
        embedded: bool = False,
        check_info: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, str]:
        """启动后台增量补丁更新；内嵌态（§5.4）直接避让拒绝，防止 iframe 断连。"""
        if embedded or self.embedded_only:
            return False, "当前由 StarRailToolbox 内嵌托管，请通过 StarRailToolbox 统一更新应用本体。"

        with self._lock:
            if self._thread and self._thread.is_alive():
                return False, "更新任务正在进行中"
            if rotate_mirror:
                self._mirror_offset += 1
            info = check_info or self._last_check
            self._cancel_ev.clear()
            self._state = {
                "stage": "connecting",
                "stageLabel": "正在连接镜像源…",
                "percent": 0.0,
                "downloadedBytes": 0,
                "totalBytes": 0,
                "speedBps": 0,
                "mirror": "",
                "done": False,
                "error": None,
                "releaseUrl": (info or {}).get("releaseUrl") or RELEASES_WEB,
                "appliedFiles": 0,
            }
            t = threading.Thread(target=self._worker, args=(info,), daemon=True)
            self._thread = t
            t.start()
            return True, "已启动更新"

    def _download_with_progress(
        self,
        url: str,
        dest: Path,
        mirror_prefix: str,
        label: str,
        expected_size: int = 0,
        timeout: float = 30.0,
    ) -> None:
        final_url = _apply_mirror(url, mirror_prefix)
        m_name = mirror_display_name(mirror_prefix)
        self._update_state(stage="connecting", stageLabel=f"正在连接 {m_name}…", mirror=m_name)
        req = urllib.request.Request(
            final_url,
            headers={"User-Agent": _user_agent(self.current_version)},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            cl = resp.headers.get("Content-Length")
            total = int(cl) if (cl and cl.isdigit()) else expected_size
            downloaded = 0
            t0 = time.monotonic()
            last_emit = t0
            self._update_state(
                stage="downloading",
                stageLabel=label,
                downloadedBytes=0,
                totalBytes=total,
                percent=0.0,
                speedBps=0,
                mirror=m_name,
            )
            with dest.open("wb") as out:
                while True:
                    if self._cancel_ev.is_set():
                        raise InterruptedError("用户已取消更新")
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    out.write(chunk)
                    downloaded += len(chunk)
                    now = time.monotonic()
                    if now - last_emit >= 0.12 or (total and downloaded >= total):
                        elapsed = max(now - t0, 0.001)
                        speed = int(downloaded / elapsed)
                        pct = round(min(100.0, downloaded * 100.0 / total), 1) if total > 0 else 0.0
                        self._update_state(
                            stage="downloading",
                            stageLabel=label,
                            downloadedBytes=downloaded,
                            totalBytes=total,
                            percent=pct,
                            speedBps=speed,
                            mirror=m_name,
                        )
                        last_emit = now

    def _worker(self, info: Optional[Dict[str, Any]]) -> None:
        tmp_dir = Path(tempfile.mkdtemp(prefix="starrail_ocr_upd_"))
        try:
            if not info or not info.get("ok"):
                info = self.check_update()
            if not info.get("ok"):
                self._update_state(stage="error", stageLabel="检查更新失败", error=info.get("error") or "无法连接 GitHub", done=False)
                return
            if not info.get("hasUpdate"):
                self._update_state(stage="done", stageLabel="当前已是最新版本", percent=100.0, done=True, error=None)
                return

            patch_asset = info.get("patchAsset")
            if not patch_asset:
                self._update_state(
                    stage="error",
                    stageLabel="本版本需下载完整包更新",
                    error="该版本包含运行时改动，无增量补丁包，请点击下方按钮前往下载完整版压缩包。",
                    releaseUrl=info.get("releaseUrl") or RELEASES_WEB,
                    done=False,
                )
                return

            mirrors = get_mirrors()
            offset = self._mirror_offset % len(mirrors)
            ordered_mirrors = mirrors[offset:] + mirrors[:offset]

            zip_path = tmp_dir / str(patch_asset["name"])
            sha_path = tmp_dir / (str(patch_asset["name"]) + ".sha256")
            patch_sha_asset = info.get("patchShaAsset")

            last_err: Optional[Exception] = None
            hit_mirror = ""
            for m in ordered_mirrors:
                if self._cancel_ev.is_set():
                    raise InterruptedError("用户已取消更新")
                try:
                    self._download_with_progress(
                        patch_asset["url"],
                        zip_path,
                        m,
                        label=f"正在下载 {patch_asset['name']}",
                        expected_size=int(patch_asset.get("size") or 0),
                    )
                    if patch_sha_asset and patch_sha_asset.get("url"):
                        self._download_with_progress(
                            patch_sha_asset["url"],
                            sha_path,
                            m,
                            label="正在下载校验文件 (.sha256)",
                            expected_size=int(patch_sha_asset.get("size") or 0),
                            timeout=15.0,
                        )
                    hit_mirror = mirror_display_name(m)
                    last_err = None
                    break
                except InterruptedError:
                    raise
                except Exception as e:
                    last_err = e
                    continue

            if last_err is not None:
                raise RuntimeError(f"所有镜像源下载失败：{last_err}")

            # 阶段：verifying
            self._update_state(stage="verifying", stageLabel="正在校验 SHA256 完整性…", percent=100.0, mirror=hit_mirror)
            if sha_path.is_file():
                expected_sha = _parse_sha256_text(sha_path.read_text(encoding="utf-8", errors="replace"))
                if expected_sha:
                    actual_sha = _file_sha256(zip_path)
                    if actual_sha != expected_sha:
                        raise ValueError("SHA256 校验失败，补丁文件可能已损坏，已自动丢弃。")

            # 阶段：extracting
            self._update_state(stage="extracting", stageLabel="正在原子替换并应用更新…", percent=100.0, mirror=hit_mirror)
            applied = apply_patch_zip_atomic(zip_path, self.root_dir)

            self._update_state(
                stage="done",
                stageLabel=f"更新完成（已更新 {applied} 个文件），请重启 StarRailOCR 生效",
                percent=100.0,
                done=True,
                error=None,
                appliedFiles=applied,
                mirror=hit_mirror,
            )
        except InterruptedError as e:
            self._update_state(stage="error", stageLabel="已取消更新", error=str(e), done=False)
        except Exception as e:
            self._update_state(stage="error", stageLabel="更新失败", error=str(e), done=False)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
