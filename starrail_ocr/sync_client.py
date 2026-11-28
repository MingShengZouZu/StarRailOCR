"""库存数据导出与 StarRail-MagicData 自动回填客户端。"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

SCHEMA_VERSION = "starrail-magicdata-inventory-v1"


def build_inventory_payload(
    items: Dict[str, int],
    source: str = "StarRailOCR",
    stamina: Optional[Dict[str, Any]] = None,
) -> dict:
    """构建符合 StarRail-MagicData 协议的标准库存 JSON（可选附带体力信息）。"""
    clean_items = {str(k): int(v) for k, v in sorted(items.items(), key=lambda kv: (len(str(kv[0])), str(kv[0])))}
    payload: Dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "source": source,
        "updatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "count": len(clean_items),
        "items": clean_items,
    }
    if stamina:
        payload["stamina"] = stamina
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
    base_url: str = "http://127.0.0.1:8731",
    timeout: float = 5.0,
    stamina: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, str]:
    """将库存 JSON（及可选体力 JSON）推送至运行中的 StarRail-MagicData 本地服务 (/api/inventory)。"""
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
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            if 200 <= resp.status < 300:
                return True, f"已自动回填至 StarRail-MagicData ({url})，状态 {resp.status}: {body[:160]}"
            return False, f"回填响应异常 ({resp.status}): {body[:160]}"
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace") if e.fp else ""
        if e.code == 404:
            return (
                False,
                f"StarRail-MagicData 服务已运行但尚未启用 /api/inventory 接口 (404)。"
                f"请先按 integration/magicdata_patch_guide.md 为 StarRail-MagicData 添加接收接口。",
            )
        return False, f"回填失败 HTTP {e.code}: {err_body[:160]}"
    except urllib.error.URLError as e:
        return False, f"未连接到 StarRail-MagicData ({url}): {e.reason}（已保存本地 JSON，可稍后导入）"
