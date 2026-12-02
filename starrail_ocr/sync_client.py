"""库存数据导出、StarRailHub 共享存档写入与本地服务自动回填客户端。"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .hub_core import (
    discover_services,
    get_data_root,
    normalize_stamina,
    write_shared_inventory,
)

SCHEMA_VERSION = "starrail-magicdata-inventory-v1"
DEFAULT_MAGICDATA_URL = "http://127.0.0.1:8731"


def build_inventory_payload(
    items: Dict[str, int],
    source: str = "StarRailOCR",
    stamina: Optional[Dict[str, Any]] = None,
) -> dict:
    """构建符合 StarRail-MagicData / StarRailHub 协议的标准库存 JSON（可选附带体力信息）。"""
    clean_items = {
        str(k): int(v)
        for k, v in sorted(items.items(), key=lambda kv: (len(str(kv[0])), str(kv[0])))
    }
    payload: Dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "source": source,
        "updatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "count": len(clean_items),
        "items": clean_items,
    }
    norm_stamina = normalize_stamina(stamina)
    if norm_stamina:
        payload["stamina"] = norm_stamina
    return payload


def save_inventory(items: Dict[str, int], path: str | Path) -> Path:
    """保存库存 JSON 到本地文件。"""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = build_inventory_payload(items)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def push_to_magicdata(
    items: Dict[str, int],
    base_url: str = DEFAULT_MAGICDATA_URL,
    timeout: float = 5.0,
    stamina: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, str]:
    """将库存 JSON（及可选体力 JSON）推送至运行中的本地服务 (/api/inventory)。"""
    url = base_url.rstrip("/") + "/api/inventory"
    payload = build_inventory_payload(items, stamina=stamina)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Origin": base_url.rstrip("/"),
            "X-SR-Request": "1",
        },
    )
    # 遵循 CONTRACT.md §4.3：本地回环请求强制绕过系统代理，防止 Clash/v2ray 劫持
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            if 200 <= resp.status < 300:
                return True, f"已自动回填至 {url}，状态 {resp.status}: {body[:160]}"
            return False, f"回填响应异常 ({resp.status}): {body[:160]}"
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace") if e.fp else ""
        if e.code == 404:
            return (
                False,
                f"本地服务已运行但尚未启用 /api/inventory 接口 (404)。"
                f"请先按 integration/magicdata_patch_guide.md 升级接收接口。",
            )
        return False, f"回填失败 HTTP {e.code}: {err_body[:160]}"
    except urllib.error.URLError as e:
        return False, f"未连接到 {url}: {e.reason}（已保存本地 JSON）"


def resolve_push_targets(explicit_url: Optional[str] = None, root: str = "") -> List[Tuple[str, str]]:
    """解析待推送的生态本地服务列表（优先 services.json 自动发现，否则回退默认端口）。"""
    if explicit_url and explicit_url.strip():
        return [("custom", explicit_url.strip().rstrip("/"))]

    targets: List[Tuple[str, str]] = []
    seen_urls: set[str] = set()
    live = discover_services(root=root)
    for app_id in ("magicdata", "calc"):
        entry = live.get(app_id)
        if entry and entry.get("url"):
            u = str(entry["url"]).rstrip("/")
            if u not in seen_urls:
                targets.append((app_id, u))
                seen_urls.add(u)

    if not targets:
        targets.append(("magicdata", DEFAULT_MAGICDATA_URL))
    return targets


def sync_inventory(
    items: Optional[Dict[str, int]] = None,
    stamina: Optional[Dict[str, Any]] = None,
    explicit_url: Optional[str] = None,
    timeout: float = 5.0,
    root: str = "",
) -> Dict[str, Any]:
    """统一同步入口：
    1. 若已配置 StarRailHub 共享目录，先原子写入 <dataRoot>/user/inventory.json（递增 rev）。
    2. 再向运行中的 MagicData / Calc（或指定 URL）执行实时 HTTP POST /api/inventory 推送。
    """
    dr = root or get_data_root()
    shared_result = None
    if dr:
        shared_result = write_shared_inventory(items=items, stamina=stamina, source="StarRailOCR", root=dr)

    push_items: Dict[str, int] = items if items is not None else (
        dict(shared_result.get("items", {})) if isinstance(shared_result, dict) else {}
    )
    push_stamina = stamina if stamina is not None else (
        shared_result.get("stamina") if isinstance(shared_result, dict) else None
    )

    pushes: List[Dict[str, Any]] = []
    for name, url in resolve_push_targets(explicit_url=explicit_url, root=dr):
        ok, msg = push_to_magicdata(push_items, base_url=url, timeout=timeout, stamina=push_stamina)
        pushes.append({"target": name, "url": url, "ok": ok, "message": msg})

    return {
        "sharedWritten": bool(shared_result),
        "sharedRev": shared_result.get("rev") if isinstance(shared_result, dict) else None,
        "dataRoot": dr,
        "pushes": pushes,
    }
