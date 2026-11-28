"""命令行入口：scan / test-page / calibrate / sync / init-config。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

from .calibrate import run_calibration
from .catalog import MaterialCatalog
from .config import ScanConfig
from .icon_matcher import IconMatcher
from .scanner import BagScanner
from .sync_client import push_to_magicdata, save_inventory


def _safe_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _load_config(path: str | None) -> ScanConfig:
    if path and Path(path).is_file():
        return ScanConfig.load(path)
    default_cfg = Path("config.json")
    if default_cfg.is_file():
        return ScanConfig.load(default_cfg)
    return ScanConfig()


def cmd_init_config(args: argparse.Namespace) -> int:
    cfg = ScanConfig()
    out = Path(args.output)
    cfg.save(out)
    print(f"已生成默认 16:9 配置文件: {out.resolve()}")
    return 0


def cmd_calibrate(args: argparse.Namespace) -> int:
    cfg = _load_config(args.config)
    catalog = MaterialCatalog.load(args.magicdata_data)
    run_calibration(cfg, catalog, image_path=args.image, preview_out=args.preview)
    return 0


def cmd_test_page(args: argparse.Namespace) -> int:
    cfg = _load_config(args.config)
    if args.icons_dir:
        cfg.icons_dir = args.icons_dir
    catalog = MaterialCatalog.load(args.magicdata_data)
    matcher = IconMatcher.from_directory(catalog, cfg.icons_dir)

    p = Path(args.image)
    frame = cv2.imdecode(np.fromfile(str(p), dtype=np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        print(f"无法读取截图: {p}", file=sys.stderr)
        return 1

    scanner = BagScanner(cfg, catalog, icon_matcher=matcher)
    res, low_conf = scanner.scan_page_image_fast(frame, include_credits=True)
    print(
        f"单页极速识别完成：耗时 {res.elapsed_seconds:.2f}s，"
        f"识别 {len(res.items)} 项，低分跳过 {len(low_conf)} 格。"
    )
    for rec in res.records:
        print(f"  {rec.name:<14} [{rec.item_id:>6}] = {rec.count:<8} ({rec.match_score:5.1f}% | {rec.raw_name})")
    if low_conf:
        print("低分跳过格 (row, col, score):", [(r, c, round(s, 3)) for r, c, s in low_conf])
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    cfg = _load_config(args.config)
    if args.output:
        cfg.output_path = args.output
    if args.magicdata_url:
        cfg.magicdata_url = args.magicdata_url
    if args.debug_dir:
        cfg.debug_dir = args.debug_dir
    if args.icons_dir:
        cfg.icons_dir = args.icons_dir
    if args.game_exe:
        cfg.game_exe_path = args.game_exe
    if args.no_launch:
        cfg.auto_launch = False
    if args.no_navigate:
        cfg.auto_navigate = False
    if args.close_game:
        cfg.close_game_after_scan = True
    if args.no_restore_window:
        cfg.restore_prev_window = False

    catalog = MaterialCatalog.load(args.magicdata_data)
    print(f"已加载材料词典: {len(catalog.items)} 种养成材料。")

    matcher = None
    if args.mode == "fast":
        try:
            matcher = IconMatcher.from_directory(catalog, cfg.icons_dir)
        except FileNotFoundError:
            if sys.stdin.isatty():
                print("未自动探测到本地图标目录。")
                raw_dir = input("请粘贴或拖入 StarRailMagicData 项目目录（或 icon/item 目录）后回车：").strip().strip('"')
                if raw_dir:
                    cfg.icons_dir = raw_dir
                    matcher = IconMatcher.from_directory(catalog, cfg.icons_dir)
                    cfg.save(args.config or "config.json")
                    print("已将图标路径自动保存到 config.json，下次双击 scan.bat 将直接使用。")
                else:
                    raise
            else:
                raise

    scanner = BagScanner(cfg, catalog, icon_matcher=matcher)
    res = scanner.scan(mode=args.mode)

    out_path = save_inventory(res.items, cfg.output_path)
    extra = ""
    print(
        f"\n扫描{'已中断' if res.aborted else '完成'}！模式={args.mode}，耗时 {res.elapsed_seconds:.1f}s，"
        f"共扫描 {res.pages_scanned} 页{extra}，识别 {len(res.items)} 种材料。"
    )
    print(f"库存 JSON 已保存至: {out_path.resolve()}")

    if not args.no_push and res.items:
        ok, msg = push_to_magicdata(res.items, base_url=cfg.magicdata_url)
        print(("[回填成功] " if ok else "[回填提示] ") + msg)
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    p = Path(args.input)
    if not p.is_file():
        print(f"找不到库存文件: {p}", file=sys.stderr)
        return 1
    data = json.loads(p.read_text(encoding="utf-8"))
    items = data.get("items", data) if isinstance(data, dict) else {}
    ok, msg = push_to_magicdata(items, base_url=args.magicdata_url)
    print(("[回填成功] " if ok else "[回填失败] ") + msg)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="starrail-ocr",
        description="《崩坏：星穹铁道》背包养成材料 OCR 扫描与 StarRail-MagicData 回填工具",
    )
    sub = ap.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-config", help="导出默认 config.json 方便按需微调坐标")
    p_init.add_argument("-o", "--output", default="config.json", help="配置文件输出路径")
    p_init.set_defaults(func=cmd_init_config)

    p_cal = sub.add_parser("calibrate", help="在截图或游戏窗口上绘制 ROI 框并测试单帧 OCR")
    p_cal.add_argument("-c", "--config", default=None, help="自定义 config.json 路径")
    p_cal.add_argument("-i", "--image", default=None, help="离线截图路径（不传则直接截取游戏窗口）")
    p_cal.add_argument("-p", "--preview", default="output/calibration_preview.png", help="校准预览图输出路径")
    p_cal.add_argument("--magicdata-data", default=None, help="可选：指向 StarRail-MagicData/web/data.json")
    p_cal.set_defaults(func=cmd_calibrate)

    p_tp = sub.add_parser("test-page", help="对单张本地截图运行整页极速识别（测速与准确率验证）")
    p_tp.add_argument("-i", "--image", required=True, help="本地背包截图路径")
    p_tp.add_argument("-c", "--config", default=None, help="自定义 config.json 路径")
    p_tp.add_argument("--icons-dir", default=None, help="本地材料图标目录（如 StarRail-MagicData/web/assets/icon/item）")
    p_tp.add_argument("--magicdata-data", default=None, help="可选：指向 StarRail-MagicData/web/data.json")
    p_tp.set_defaults(func=cmd_test_page)

    p_scan = sub.add_parser("scan", help="自动扫描背包「养成材料」并回填至 StarRail-MagicData")
    p_scan.add_argument(
        "--mode",
        choices=("fast", "click"),
        default="fast",
        help="扫描模式：fast=整页图标匹配+纯rec极速模式（默认），click=逐格点击右侧OCR模式",
    )
    p_scan.add_argument("--icons-dir", default=None, help="本地材料图标目录（不传时自动探测相邻 StarRail-MagicData）")
    p_scan.add_argument("-c", "--config", default=None, help="自定义 config.json 路径")
    p_scan.add_argument("-o", "--output", default=None, help="inventory.json 输出路径")
    p_scan.add_argument("--magicdata-data", default=None, help="可选：指向 StarRail-MagicData/web/data.json")
    p_scan.add_argument("--magicdata-url", default=None, help="StarRail-MagicData 本地地址（默认 http://127.0.0.1:8731）")
    p_scan.add_argument("--no-push", action="store_true", help="仅保存本地 JSON，不推送 HTTP 接口")
    p_scan.add_argument("--game-exe", default=None, help="指定 StarRail.exe 路径（不传时自动探测）")
    p_scan.add_argument("--no-launch", action="store_true", help="游戏未运行时不自动启动")
    p_scan.add_argument("--no-navigate", action="store_true", help="不自动导航进入背包（假设已停在养成材料页）")
    p_scan.add_argument("--close-game", action="store_true", help="扫描完成后自动关闭游戏窗口")
    p_scan.add_argument("--no-restore-window", action="store_true", help="扫描完成后不切回扫描前的原窗口")
    p_scan.add_argument("--debug-dir", default=None, help="保存调试截图的目录")
    p_scan.set_defaults(func=cmd_scan)

    p_sync = sub.add_parser("sync", help="将已生成的 inventory.json 重新推送至 StarRail-MagicData")
    p_sync.add_argument("-i", "--input", default="output/inventory.json", help="库存 JSON 文件路径")
    p_sync.add_argument("--magicdata-url", default="http://127.0.0.1:8731", help="StarRail-MagicData 本地地址")
    p_sync.set_defaults(func=cmd_sync)

    return ap


def main(argv: list[str] | None = None) -> int:
    _safe_stdout()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        print("\n[急停] 已收到 Ctrl+C，程序安全退出。")
        return 130
