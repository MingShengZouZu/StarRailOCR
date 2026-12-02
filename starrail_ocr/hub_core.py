"""StarRailHub 生态共享数据目录与轻 Hub 协议（遵循 CONTRACT.md v2.3）。

定位优先级（§2.1）：
1. 环境变量 STARRAIL_DATA_DIR（仅覆盖底库数据目录 <dataDir>，最高优先级）
2. 环境变量 STARRAIL_HUB_HOME（覆盖生态总目录 <dataRoot>，此时 <dataDir> = <STARRAIL_HUB_HOME>/data）
3. C 盘门牌号指针 %LOCALAPPDATA%\\StarRailHub\\bootstrap.json（~100 B）
4. 未配置时返回空字符串，由桌面端引导选择，或由 CLI 模式回退本地输出。
"""

from __future__ import annotations

import ctypes
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

BOOTSTRAP_SCHEMA = "starrail-hub-bootstrap-v1"
INVENTORY_SCHEMA = "starrail-inventory-v1"
CORE_SCHEMA = "starrail-core-v1"


def bootstrap_dir() -> str:
    """返回仅存放门牌号指针 bootstrap.json 的固定本机目录。"""
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "StarRailHub")
    xdg = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(xdg, "StarRailHub")


def bootstrap_path() -> str:
    return os.path.join(bootstrap_dir(), "bootstrap.json")


def get_data_root() -> str:
    """解析当前生效的生态共享总目录 <dataRoot>；若尚未初始化则返回空字符串。"""
    env = (os.environ.get("STARRAIL_HUB_HOME") or "").strip()
    if env:
        return os.path.abspath(os.path.expanduser(env))
    bp = bootstrap_path()
    if os.path.isfile(bp):
        try:
            with open(bp, encoding="utf-8") as f:
                cfg = json.load(f)
            dr = (cfg.get("dataRoot") or "").strip() if isinstance(cfg, dict) else ""
            if dr:
                return os.path.abspath(os.path.expanduser(dr))
        except Exception:
            pass
    return ""


def get_data_dir(root: str = "") -> str:
    """解析底库数据目录 <dataDir>（STARRAIL_DATA_DIR 最高优先级 -> <dataRoot>/data）。"""
    env_data = (os.environ.get("STARRAIL_DATA_DIR") or "").strip()
    if env_data:
        return os.path.abspath(os.path.expanduser(env_data))
    dr = root or get_data_root()
    return os.path.join(dr, "data") if dr else ""


def needs_bootstrap() -> bool:
    return not bool(get_data_root())


def default_suggested_root(app_root: str = "") -> str:
    """为首次引导挑选默认推荐目录（优先当前程序所在非 C 盘，不占系统盘）。"""
    if os.name == "nt":
        if app_root:
            drive, _ = os.path.splitdrive(os.path.abspath(app_root))
            if drive and drive.upper() != "C:":
                return drive + os.sep + "StarRailHubData"
        docs = os.path.join(os.path.expanduser("~"), "Documents", "StarRailHubData")
        return os.path.abspath(docs)
    return os.path.abspath(os.path.join(os.path.expanduser("~"), "StarRailHubData"))


def data_dir(root: str) -> str:
    return os.path.join(root, "data")


def user_dir(root: str) -> str:
    return os.path.join(root, "user")


def cache_dir(app_id: str, root: str) -> str:
    return os.path.join(root, "cache", app_id)


def logs_dir(root: str) -> str:
    return os.path.join(root, "logs")


def log_path(app_id: str, root: str) -> str:
    return os.path.join(logs_dir(root), f"{app_id}.log")


def services_path(root: str) -> str:
    return os.path.join(root, "services.json")


def inventory_path(root: str) -> str:
    return os.path.join(user_dir(root), "inventory.json")


def get_shared_data_json(root: str = "") -> Optional[Path]:
    """返回共享底库 <dataDir>/data.json（存在时）。"""
    dd = get_data_dir(root=root)
    if not dd:
        return None
    p = Path(dd) / "data.json"
    return p if p.is_file() else None


def _dir_non_empty(path: Path) -> bool:
    try:
        return path.is_dir() and any(path.iterdir())
    except OSError:
        return False


def get_core_status(root: str = "") -> Dict[str, Any]:
    """检测 StarRailCore 三层分包就绪状态（校验 manifest.json 与磁盘目录非空，§4.1）。"""
    dd = get_data_dir(root=root)
    if not dd:
        return {"dataDir": "", "manifestPresent": False, "version": "", "packs": {}}
    base = Path(dd)
    mf = base / "manifest.json"
    manifest: Dict[str, Any] = {}
    if mf.is_file():
        try:
            loaded = json.loads(mf.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                manifest = loaded
        except Exception:
            manifest = {}

    packs_meta = manifest.get("packs") if isinstance(manifest.get("packs"), dict) else {}
    disk_checks = {
        "core-meta": (base / "data.json").is_file(),
        "icons-common": _dir_non_empty(base / "assets" / "icon"),
        "art-hd": _dir_non_empty(base / "assets" / "image"),
    }
    packs_status: Dict[str, Dict[str, Any]] = {}
    for pid, on_disk in disk_checks.items():
        entry = packs_meta.get(pid) if isinstance(packs_meta.get(pid), dict) else None
        packs_status[pid] = {
            "installed": bool(on_disk),
            "inManifest": entry is not None,
            "version": str(entry.get("version") or "") if entry else "",
        }
    return {
        "dataDir": dd,
        "manifestPresent": bool(manifest),
        "schema": str(manifest.get("schema") or ""),
        "version": str(manifest.get("version") or ""),
        "packs": packs_status,
    }


def ensure_layout(root: str) -> str:
    """创建 <dataRoot> 下的标准目录树。"""
    norm = os.path.abspath(os.path.expanduser(root))
    for d in (norm, data_dir(norm), user_dir(norm), os.path.join(norm, "cache"), logs_dir(norm)):
        os.makedirs(d, exist_ok=True)
    return norm


def atomic_write_json(path: str | Path, payload: dict) -> None:
    """写临时文件 + 原子 os.replace，避免多模块并发读写损坏文件。"""
    target = os.path.abspath(str(path))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = f"{target}.{os.getpid()}.{int(time.time() * 1000)}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, target)


def save_bootstrap(root: str) -> str:
    """初始化目录树并将 <dataRoot> 原子写入 bootstrap.json。"""
    norm = ensure_layout(root)
    atomic_write_json(
        bootstrap_path(),
        {
            "schema": BOOTSTRAP_SCHEMA,
            "dataRoot": norm,
        },
    )
    return norm


def is_pid_alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        try:
            kernel32 = ctypes.windll.kernel32
            h = kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            try:
                code = ctypes.c_ulong(0)
                if kernel32.GetExitCodeProcess(h, ctypes.byref(code)):
                    return code.value == 259  # STILL_ACTIVE
            finally:
                kernel32.CloseHandle(h)
        except Exception:
            return False
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def get_live_service(app_id: str, root: str = "") -> Optional[Dict[str, Any]]:
    """读取 <dataRoot>/services.json 中指定模块的存活服务信息（校验 PID）。"""
    dr = root or get_data_root()
    if not dr:
        return None
    sp = services_path(dr)
    if not os.path.isfile(sp):
        return None
    try:
        with open(sp, encoding="utf-8") as f:
            data = json.load(f)
        entry = data.get(app_id) if isinstance(data, dict) else None
        if not isinstance(entry, dict):
            return None
        pid = int(entry.get("pid") or 0)
        url = str(entry.get("url") or "").strip().rstrip("/")
        if url and is_pid_alive(pid):
            return {**entry, "url": url}
    except Exception:
        pass
    return None


def discover_services(root: str = "") -> Dict[str, Dict[str, Any]]:
    """返回 <dataRoot>/services.json 中所有存活的生态服务。"""
    dr = root or get_data_root()
    if not dr:
        return {}
    sp = services_path(dr)
    if not os.path.isfile(sp):
        return {}
    live: Dict[str, Dict[str, Any]] = {}
    try:
        with open(sp, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        for app_id, entry in data.items():
            if not isinstance(entry, dict):
                continue
            pid = int(entry.get("pid") or 0)
            url = str(entry.get("url") or "").strip().rstrip("/")
            if url and is_pid_alive(pid):
                live[str(app_id)] = {**entry, "url": url}
    except Exception:
        return {}
    return live


def register_service(
    app_id: str,
    url: str,
    version: str = "",
    root: str = "",
    pid: Optional[int] = None,
) -> bool:
    """将当前运行中的模块服务注册至 <dataRoot>/services.json。"""
    dr = root or get_data_root()
    if not dr:
        return False
    sp = services_path(dr)
    try:
        data: Dict[str, Any] = {}
        if os.path.isfile(sp):
            with open(sp, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
        data[app_id] = {
            "url": url.rstrip("/"),
            "pid": os.getpid() if pid is None else int(pid),
            "version": str(version or ""),
            "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        atomic_write_json(sp, data)
        return True
    except Exception:
        return False


def unregister_service(app_id: str, root: str = "", pid: Optional[int] = None) -> bool:
    """退出时从 <dataRoot>/services.json 注销本进程记录。"""
    dr = root or get_data_root()
    if not dr:
        return False
    sp = services_path(dr)
    if not os.path.isfile(sp):
        return False
    try:
        with open(sp, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or app_id not in data:
            return False
        want_pid = os.getpid() if pid is None else int(pid)
        cur = data.get(app_id)
        if isinstance(cur, dict) and cur.get("pid") not in (None, want_pid):
            return False
        data.pop(app_id, None)
        atomic_write_json(sp, data)
        return True
    except Exception:
        return False


def normalize_stamina(
    stamina: Optional[Dict[str, Any]],
    base: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """统一体力字段并前向无损保留扩展字段（§4.1，powerMax 默认 300）。

    - 实装标准字段：power / powerMax / reservedPower / fuel / fuelPowerValue / totalAvailablePower / stellarJade
    - 同时保留旧别名 current / max / reserve 以兼容旧版本读取方。
    """
    merged: Dict[str, Any] = {}
    if isinstance(base, dict):
        merged.update(base)
    if isinstance(stamina, dict):
        merged.update(stamina)
    if not merged:
        return None

    power = merged.get("power", merged.get("current"))
    power_max = merged.get("powerMax", merged.get("max"))
    reserved = merged.get("reservedPower", merged.get("reserve"))
    fuel = merged.get("fuel")

    if power is not None:
        p = int(power)
        merged["power"] = p
        merged["current"] = p
    if power_max is not None:
        pm = int(power_max)
        merged["powerMax"] = pm
        merged["max"] = pm
    elif power is not None:
        merged["powerMax"] = 300
        merged["max"] = 300
    if reserved is not None:
        rv = int(reserved)
        merged["reservedPower"] = rv
        merged["reserve"] = rv
    if fuel is not None:
        fl = int(fuel)
        merged["fuel"] = fl
        merged["fuelPowerValue"] = fl * 60
    if merged.get("power") is not None and merged.get("reservedPower") is not None:
        merged["totalAvailablePower"] = (
            int(merged["power"])
            + int(merged["reservedPower"])
            + int(merged.get("fuelPowerValue") or 0)
        )
    return merged


def read_shared_inventory(root: str = "") -> Optional[Dict[str, Any]]:
    """读取 <dataRoot>/user/inventory.json（不存在或解析失败返回 None）。"""
    dr = root or get_data_root()
    if not dr:
        return None
    ip = inventory_path(dr)
    if not os.path.isfile(ip):
        return None
    try:
        with open(ip, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def write_shared_inventory(
    items: Optional[Dict[str, int]] = None,
    stamina: Optional[Dict[str, Any]] = None,
    source: str = "ocr",
    root: str = "",
) -> Optional[Dict[str, Any]]:
    """前向无损原子写入 <dataRoot>/user/inventory.json，并递增乐观锁版本号 rev（§4.1）。

    保留旧文件中的未知顶层扩展域（如 characters/lightCones/relics）及 stamina 扩展字段。
    """
    dr = root or get_data_root()
    if not dr:
        return None
    ensure_layout(dr)
    ip = inventory_path(dr)

    existing = read_shared_inventory(dr) or {}
    prev_rev = int(existing.get("rev") or 0)

    if items is not None:
        clean_items = {
            str(k): int(v)
            for k, v in sorted(items.items(), key=lambda kv: (len(str(kv[0])), str(kv[0])))
        }
    else:
        raw_prev = existing.get("items") if isinstance(existing.get("items"), dict) else {}
        clean_items = {str(k): int(v) for k, v in raw_prev.items()}

    prev_stamina = existing.get("stamina") if isinstance(existing.get("stamina"), dict) else None
    norm_stamina = normalize_stamina(stamina, base=prev_stamina)

    # 前向无损合并：保留既有未知顶层字段
    payload: Dict[str, Any] = dict(existing)
    payload.update(
        {
            "schema": INVENTORY_SCHEMA,
            "rev": prev_rev + 1,
            "updatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "source": source,
            "count": len(clean_items),
            "items": clean_items,
        }
    )
    if norm_stamina:
        payload["stamina"] = norm_stamina

    atomic_write_json(ip, payload)
    return payload
