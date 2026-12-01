"""步骤 3（独立脚本）：将 inventory.json（及可选 stamina.json）写入 StarRailHub 共享存档并推送至运行中的生态服务。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from starrail_ocr.sync_client import sync_inventory


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="步骤 3：同步 inventory.json 与 stamina.json 至 StarRailHub 及本地服务")
    ap.add_argument("-i", "--input", default="output/inventory.json", help="库存 JSON 路径")
    ap.add_argument("--stamina", default="output/stamina.json", help="可选：体力 JSON 路径")
    ap.add_argument("--stamina-only", action="store_true", help="仅同步体力（保留已有库存材料）")
    ap.add_argument("--magicdata-url", default=None, help="显式指定推送 URL（不指定则优先从 services.json 自动发现）")
    args = ap.parse_args(argv)

    items = None
    if not args.stamina_only:
        p = Path(args.input)
        if not p.is_file():
            print(f"[回填跳过] 找不到库存文件: {p}")
            return 1
        data = json.loads(p.read_text(encoding="utf-8"))
        items = data.get("items", data) if isinstance(data, dict) else {}
        if not items:
            print("[回填跳过] 库存为空。")
            return 0

    stamina = None
    if args.stamina:
        sp = Path(args.stamina)
        if sp.is_file():
            try:
                stamina = json.loads(sp.read_text(encoding="utf-8"))
            except Exception as e:
                print(f"[回填提示] 读取体力文件失败: {e}")

    if args.stamina_only and not stamina:
        print("[回填跳过] 未找到可用的体力数据。")
        return 1

    res = sync_inventory(items=items, stamina=stamina, explicit_url=args.magicdata_url)
    if res["sharedWritten"]:
        print(f"[共享存档] 已原子写入 {res['dataRoot']}\\user\\inventory.json (rev={res['sharedRev']})")
    for p_res in res["pushes"]:
        tag = "[回填成功] " if p_res["ok"] else "[回填提示] "
        print(f"{tag}({p_res['target']}) {p_res['message']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
