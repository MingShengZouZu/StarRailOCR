"""步骤 1（独立脚本）：启动崩铁游戏 -> 过进入界面 -> 按 B 打开背包 -> 切「养成材料」并归顶。

与识别脚本完全解耦：修改本脚本的等待时间或弹窗处理，不会影响 step2 识别准确率。
退出码：0=就绪，2=用户按 F8/F12 急停，1=异常失败。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from starrail_ocr.config import ScanConfig
from starrail_ocr.navigator import GameNavigator
from starrail_ocr.ocr_engine import OCREngine
from starrail_ocr.window import AbortWatcher, GameWindow


def _load_config(path: str | None) -> ScanConfig:
    if path and Path(path).is_file():
        return ScanConfig.load(path)
    default_cfg = ROOT / "config.json"
    if default_cfg.is_file():
        return ScanConfig.load(default_cfg)
    return ScanConfig()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="步骤 1：启动游戏并导航至背包「养成材料」页签顶部")
    ap.add_argument("-c", "--config", default=None, help="自定义 config.json 路径")
    ap.add_argument("--game-exe", default=None, help="指定 StarRail.exe 路径（不传时自动探测）")
    ap.add_argument("--no-launch", action="store_true", help="游戏未运行时不自动启动")
    ap.add_argument("--post-enter-wait", type=float, default=None, help="点击进入游戏后的等待秒数")
    args = ap.parse_args(argv)

    cfg = _load_config(args.config)
    if args.game_exe:
        cfg.game_exe_path = args.game_exe
    if args.no_launch:
        cfg.auto_launch = False
    if args.post_enter_wait is not None:
        cfg.post_enter_wait = args.post_enter_wait

    ocr = OCREngine()
    nav = GameNavigator(cfg, ocr, on_log=print)
    with AbortWatcher(on_abort=lambda: print("[急停] 检测到 F8 / F12，正在中止启动导航...")) as watcher, GameWindow(
        cfg.window_titles
    ) as gw:
        ok = nav.ensure_upgrade_bag_ready(gw, watcher)
        if not ok or watcher.aborted:
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
