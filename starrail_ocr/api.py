"""高层 Python API 封装，方便外部程序（如 StarRail-MagicData）直接一行调用。"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, Optional, Tuple

from .catalog import MaterialCatalog
from .config import ScanConfig
from .icon_matcher import IconMatcher
from .scanner import BagScanner, ScanResult
from .sync_client import push_to_magicdata, save_inventory


def scan_bag(
    mode: str = "fast",
    icons_dir: str | Path | None = None,
    magicdata_data: str | Path | None = None,
    config_path: str | Path | None = None,
    game_exe: str | Path | None = None,
    auto_launch: Optional[bool] = None,
    auto_navigate: Optional[bool] = None,
    close_game: Optional[bool] = None,
    restore_prev_window: Optional[bool] = None,
    on_log: Optional[Callable[[str], None]] = None,
) -> ScanResult:
    """一键扫描崩铁背包「养成材料」与信用点，返回 ScanResult（含 items 字典）。"""
    if config_path and Path(config_path).is_file():
        cfg = ScanConfig.load(config_path)
    elif Path("config.json").is_file():
        cfg = ScanConfig.load("config.json")
    else:
        cfg = ScanConfig()

    if icons_dir is not None:
        cfg.icons_dir = str(icons_dir)
    if game_exe is not None:
        cfg.game_exe_path = str(game_exe)
    if auto_launch is not None:
        cfg.auto_launch = auto_launch
    if auto_navigate is not None:
        cfg.auto_navigate = auto_navigate
    if close_game is not None:
        cfg.close_game_after_scan = close_game
    if restore_prev_window is not None:
        cfg.restore_prev_window = restore_prev_window

    catalog = MaterialCatalog.load(magicdata_data)
    matcher = IconMatcher.from_directory(catalog, cfg.icons_dir) if mode == "fast" else None
    scanner = BagScanner(cfg, catalog, icon_matcher=matcher, on_log=on_log)
    return scanner.scan(mode=mode)


def scan_and_sync(
    mode: str = "fast",
    icons_dir: str | Path | None = None,
    magicdata_data: str | Path | None = None,
    magicdata_url: str = "http://127.0.0.1:8731",
    output_path: str | Path = "output/inventory.json",
    push: bool = True,
    game_exe: str | Path | None = None,
    auto_launch: Optional[bool] = None,
    auto_navigate: Optional[bool] = None,
    close_game: Optional[bool] = None,
    restore_prev_window: Optional[bool] = None,
    on_log: Optional[Callable[[str], None]] = None,
) -> Tuple[Dict[str, int], Path, Tuple[bool, str]]:
    """扫描背包 -> 保存 inventory.json -> 自动推送回填至 StarRail-MagicData。

    返回: (items_dict, saved_json_path, (push_ok, push_message))
    """
    res = scan_bag(
        mode=mode,
        icons_dir=icons_dir,
        magicdata_data=magicdata_data,
        game_exe=game_exe,
        auto_launch=auto_launch,
        auto_navigate=auto_navigate,
        close_game=close_game,
        restore_prev_window=restore_prev_window,
        on_log=on_log,
    )
    out = save_inventory(res.items, output_path)
    if push and res.items:
        push_status = push_to_magicdata(res.items, base_url=magicdata_url)
    else:
        push_status = (False, "未执行 HTTP 回填（已保存本地 JSON）")
    return res.items, out, push_status
