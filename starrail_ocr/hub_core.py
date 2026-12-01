"""StarRailHub 生态共享数据目录与轻 Core 定位器（遵循 ECOSYSTEM-SPEC v1.0）。

定位优先级：
1. 环境变量 STARRAIL_HUB_HOME（最高优先级，用于开发/测试隔离）
2. C 盘门牌号指针 %LOCALAPPDATA%\\StarRailHub\\bootstrap.json（~100 B）
3. 未配置时返回空字符串，由桌面端引导选择，或由 CLI 模式回退本地输出。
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
    """解析当前生效的生态共享数据根目录；若尚未初始化则返回空字符串。"""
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
    """返回共享目录 <dataRoot>/data/data.json（存在时）。"""
    dr = root or get_data_root()
    if not dr:
        return None
    p = Path(data_dir(dr)) / "data.json"
    return p if p.is_file() else None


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


def normalize_stamina(stamina: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """统一体力字段，同时兼容 StarRailOCR 详细字段与 ECOSYSTEM-SPEC v1.0 规范字段。"""
    if not isinstance(stamina, dict) or not stamina:
        return None
    out = dict(stamina)

    power = out.get("power", out.get("current"))
    power_max = out.get("powerMax", out.get("max"))
    reserved = out.get("reservedPower", out.get("reserve"))
    fuel = out.get("fuel")

    if power is not None:
        p = int(power)
        out["power"] = p
        out["current"] = p
    if power_max is not None:
        pm = int(power_max)
        out["powerMax"] = pm
        out["max"] = pm
    if reserved is not None:
        rv = int(reserved)
        out["reservedPower"] = rv
        out["reserve"] = rv
    if fuel is not None:
        fl = int(fuel)
        out["fuel"] = fl
        out.setdefault("fuelPowerValue", fl * 60)
    if (
        "totalAvailablePower" not in out
        and out.get("power") is not None
        and out.get("reservedPower") is not None
    ):
        out["totalAvailablePower"] = (
            int(out["power"])
            + int(out["reservedPower"])
            + int(out.get("fuelPowerValue") or 0)
        )
    return out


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
    source: str = "StarRailOCR",
    root: str = "",
) -> Optional[Dict[str, Any]]:
    """原子写入 <dataRoot>/user/inventory.json，并递增乐观锁版本号 rev。

    若 items 为 None（例如仅扫描体力模式），保留已有共享库存中的 items 字段。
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

    norm_stamina = normalize_stamina(stamina) if stamina is not None else normalize_stamina(existing.get("stamina"))

    payload: Dict[str, Any] = {
        "schema": INVENTORY_SCHEMA,
        "rev": prev_rev + 1,
        "updatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "source": source,
        "count": len(clean_items),
        "items": clean_items,
    }
    if norm_stamina:
        payload["stamina"] = norm_stamina

    atomic_write_json(ip, payload)
    return payload
