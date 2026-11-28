"""步骤 4（独立脚本）：扫后收尾——可选关闭游戏 + 切回原前台窗口。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from starrail_ocr.config import ScanConfig
from starrail_ocr.window import GameWindow, focus_hwnd


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="步骤 4：扫描后收尾（可选关闭游戏 / 切回原窗口）")
    ap.add_argument("--close-game", action="store_true", help="关闭崩铁游戏窗口")
    ap.add_argument("--restore-hwnd", type=int, default=0, help="要切回的原前台窗口句柄")
    args = ap.parse_args(argv)

    game_hwnd = None
    if args.close_game:
        cfg = ScanConfig()
        with GameWindow(cfg.window_titles) as gw:
            found = gw.try_find()
            if found is not None:
                game_hwnd = found[0]
                gw.find_and_focus()
                if gw.close_game():
                    print("[收尾] 已发送关闭游戏指令。")

    if args.restore_hwnd and args.restore_hwnd != game_hwnd:
        focus_hwnd(args.restore_hwnd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
