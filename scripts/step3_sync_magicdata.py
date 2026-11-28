"""步骤 3（独立脚本）：读取 output/inventory.json 并推送回填至 StarRail-MagicData。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from starrail_ocr.sync_client import push_to_magicdata


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="步骤 3：将 inventory.json（及可选 stamina.json）推送至 StarRail-MagicData")
    ap.add_argument("-i", "--input", default="output/inventory.json", help="库存 JSON 路径")
    ap.add_argument("--stamina", default="output/stamina.json", help="可选：体力 JSON 路径")
    ap.add_argument("--magicdata-url", default="http://127.0.0.1:8731", help="StarRail-MagicData 本地地址")
    args = ap.parse_args(argv)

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
                print(f"[回填提示] 读取体力文件失败，仅同步背包: {e}")

    ok, msg = push_to_magicdata(items, base_url=args.magicdata_url, stamina=stamina)
    print(("[回填成功] " if ok else "[回填提示] ") + msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
