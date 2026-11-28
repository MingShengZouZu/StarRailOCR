"""步骤 2（独立脚本）：纯背包极速扫描识别，输出 output/inventory.json。

完全独立于启动/导航/收尾逻辑：假设游戏已停在背包「养成材料」顶部，专注 100% 精准识别。
退出码：0=扫描完成，2=用户按 F8/F12 急停，1=异常失败。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from starrail_ocr.catalog import MaterialCatalog
from starrail_ocr.config import ScanConfig
from starrail_ocr.icon_matcher import IconMatcher
from starrail_ocr.scanner import BagScanner
from starrail_ocr.sync_client import save_inventory


def _load_config(path: str | None) -> ScanConfig:
    if path and Path(path).is_file():
        return ScanConfig.load(path)
    default_cfg = ROOT / "config.json"
    if default_cfg.is_file():
        return ScanConfig.load(default_cfg)
    return ScanConfig()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="步骤 2：纯背包识别并保存 output/inventory.json")
    ap.add_argument("--mode", choices=("fast", "click"), default="fast", help="扫描模式（默认 fast 零点击）")
    ap.add_argument("-c", "--config", default=None, help="自定义 config.json 路径")
    ap.add_argument("-o", "--output", default=None, help="inventory.json 输出路径")
    ap.add_argument("--icons-dir", default=None, help="本地材料图标目录")
    ap.add_argument("--magicdata-data", default=None, help="可选：StarRail-MagicData/web/data.json")
    ap.add_argument("--debug-dir", default=None, help="保存调试截图的目录")
    args = ap.parse_args(argv)

    cfg = _load_config(args.config)
    if args.output:
        cfg.output_path = args.output
    if args.icons_dir:
        cfg.icons_dir = args.icons_dir
    if args.debug_dir:
        cfg.debug_dir = args.debug_dir

    catalog = MaterialCatalog.load(args.magicdata_data)
    print(f"已加载材料词典: {len(catalog.items)} 种养成材料。")

    matcher = IconMatcher.from_directory(catalog, cfg.icons_dir) if args.mode == "fast" else None
    scanner = BagScanner(cfg, catalog, icon_matcher=matcher)
    res = scanner.scan(mode=args.mode)

    out_path = save_inventory(res.items, cfg.output_path)
    print(
        f"\n扫描{'已中断' if res.aborted else '完成'}！模式={args.mode}，耗时 {res.elapsed_seconds:.1f}s，"
        f"共扫描 {res.pages_scanned} 页，识别 {len(res.items)} 种材料。"
    )
    print(f"库存 JSON 已保存至: {out_path.resolve()}")
    return 2 if res.aborted else 0


if __name__ == "__main__":
    raise SystemExit(main())
