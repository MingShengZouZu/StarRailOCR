"""总调度器：按顺序以独立子进程依次运行 5 个互不干扰的脚本。

  [1/5] scripts/step1_enter_bag.py       启动游戏 -> 进背包「养成材料」并归顶
  [2/5] scripts/step2_scan_bag.py        纯背包极速扫描 -> 保存 output/inventory.json
  [3/5] scripts/step2b_scan_stamina.py   独立体力扫描（当前/后备开拓力/燃料）-> output/stamina.json
  [4/5] scripts/step3_sync_magicdata.py  推送 inventory.json + stamina.json 至 StarRailMagicData
  [5/5] scripts/step4_finish.py          可选关闭游戏 + 切回扫描前的原窗口
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = (
    Path(sys.executable).resolve().parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent.parent
)
SCRIPTS = ROOT / "scripts"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from starrail_ocr.window import get_foreground_hwnd


def _run_step(label: str, script_name: str, extra_args: list[str]) -> int:
    print(f"\n--- {label} ---", flush=True)
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--_run-step", script_name, *extra_args]
    else:
        cmd = [sys.executable, "-u", str(SCRIPTS / script_name), *extra_args]
    return int(subprocess.call(cmd, cwd=str(ROOT)))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="StarRailOCR 全自动流水线总调度器")
    ap.add_argument("--mode", choices=("fast", "click"), default="fast", help="扫描模式（默认 fast）")
    ap.add_argument("-c", "--config", default=None, help="自定义 config.json 路径")
    ap.add_argument("-o", "--output", default="output/inventory.json", help="inventory.json 输出路径")
    ap.add_argument("--stamina-output", default="output/stamina.json", help="stamina.json 输出路径")
    ap.add_argument("--icons-dir", default=None, help="本地材料图标目录")
    ap.add_argument("--magicdata-data", default=None, help="可选：StarRail-MagicData/web/data.json")
    ap.add_argument("--magicdata-url", default=None, help="可选：显式指定本地服务地址（不指定则自动发现）")
    ap.add_argument("--game-exe", default=None, help="指定 StarRail.exe 路径")
    ap.add_argument("--post-enter-wait", type=float, default=None, help="点击进入游戏后的等待秒数")
    ap.add_argument("--no-launch", action="store_true", help="游戏未运行时不自动启动")
    ap.add_argument("--skip-enter", action="store_true", help="跳过步骤 1（假设游戏已在背包养成材料页）")
    ap.add_argument("--skip-stamina", action="store_true", help="跳过步骤 2b（不扫描开拓力与燃料）")
    ap.add_argument("--stamina-only", action="store_true", help="仅扫描开拓力与燃料（跳过背包扫描）")
    ap.add_argument("--no-push", action="store_true", help="跳过步骤 3（不推送 HTTP 回填）")
    ap.add_argument("--close-game", action="store_true", help="扫描成功后自动关闭游戏")
    ap.add_argument("--no-restore-window", action="store_true", help="扫完后不切回原窗口")
    ap.add_argument("--debug-dir", default=None, help="保存调试截图的目录")
    args = ap.parse_args(argv)

    prev_hwnd = 0 if args.no_restore_window else (get_foreground_hwnd() or 0)
    scan_ok = False

    try:
        # Step 1: 启动并进入背包（仅扫描体力时跳过）
        if not args.skip_enter and not args.stamina_only:
            s1_args: list[str] = []
            if args.config:
                s1_args += ["-c", args.config]
            if args.game_exe:
                s1_args += ["--game-exe", args.game_exe]
            if args.no_launch:
                s1_args.append("--no-launch")
            if args.post_enter_wait is not None:
                s1_args += ["--post-enter-wait", str(args.post_enter_wait)]
            rc = _run_step("[1/5] 启动游戏并进入背包", "step1_enter_bag.py", s1_args)
            if rc != 0:
                return rc

        # Step 2: 纯背包扫描（仅扫描体力时跳过）
        if not args.stamina_only:
            s2_args: list[str] = ["--mode", args.mode, "-o", args.output]
            if args.config:
                s2_args += ["-c", args.config]
            if args.icons_dir:
                s2_args += ["--icons-dir", args.icons_dir]
            if args.magicdata_data:
                s2_args += ["--magicdata-data", args.magicdata_data]
            if args.debug_dir:
                s2_args += ["--debug-dir", args.debug_dir]
            rc = _run_step("[2/5] 零点击极速扫描背包", "step2_scan_bag.py", s2_args)
            if rc != 0:
                return rc
            scan_ok = True

        # Step 2b: 独立扫描体力（当前开拓力 / 后备开拓力 / 燃料）
        stamina_ok = False
        if not args.skip_stamina or args.stamina_only:
            s2b_args: list[str] = ["-o", args.stamina_output]
            if args.config:
                s2b_args += ["-c", args.config]
            if args.debug_dir:
                s2b_args += ["--debug-dir", args.debug_dir]
            rc_st = _run_step("[3/5] 扫描开拓力与燃料", "step2b_scan_stamina.py", s2b_args)
            if rc_st == 130:
                return 130
            stamina_ok = rc_st == 0
            if args.stamina_only and not stamina_ok:
                return rc_st or 1
            if args.stamina_only and stamina_ok:
                scan_ok = True

        # Step 3: 回填同步
        if not args.no_push:
            s3_args = ["-i", args.output]
            if args.magicdata_url:
                s3_args += ["--magicdata-url", args.magicdata_url]
            if stamina_ok:
                s3_args += ["--stamina", args.stamina_output]
            if args.stamina_only:
                s3_args.append("--stamina-only")
            _run_step("[4/5] 同步至 StarRailHub 与本地服务", "step3_sync_magicdata.py", s3_args)

        return 0
    finally:
        # Step 4: 收尾（始终切回原窗口；仅在扫描成功且勾选 --close-game 时关游戏）
        s4_args: list[str] = []
        if args.close_game and scan_ok:
            s4_args.append("--close-game")
        if prev_hwnd:
            s4_args += ["--restore-hwnd", str(prev_hwnd)]
        if s4_args:
            _run_step("[5/5] 收尾处理", "step4_finish.py", s4_args)


if __name__ == "__main__":
    raise SystemExit(main())
