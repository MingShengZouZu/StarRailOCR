"""16:9 归一化坐标与扫描配置（适配 3840x2160 4K / 2560x1440 / 1920x1080）。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Tuple

RectNorm = Tuple[float, float, float, float]  # (x1, y1, x2, y2) in [0.0, 1.0]
RectPx = Tuple[int, int, int, int]


@dataclass
class GridLayout:
    """背包「养成材料」左侧物品网格布局（16:9 归一化比例，已按实机截图精确标定）。"""

    cols: int = 9
    rows: int = 5
    first_col_x: float = 0.0972
    first_row_y: float = 0.1857
    col_step: float = 0.06502
    row_step: float = 0.1394
    # 格子图标区域相对格子中心的偏移 (dx1, dy1, dx2, dy2)
    cell_icon_box: RectNorm = (-0.029, -0.062, 0.029, 0.036)
    # 格子底部数量条相对格子中心的偏移 (dx1, dy1, dx2, dy2)（左右避开卡片竖边框，上方避开星级）
    cell_count_box: RectNorm = (-0.024, 0.038, 0.024, 0.068)
    # 整个左侧网格区域，用于滚轮翻页前后的画面变化检测与行相位对齐（上界留足余量防第 0 行被裁）
    grid_region: RectNorm = (0.060, 0.105, 0.655, 0.825)


@dataclass
class ScanROIs:
    """16:9 背包界面关键 ROI 区域（归一化坐标，已按实机截图精确标定）。"""

    # 右上角信用点区域（避开右侧星琼数字）
    credits_roi: RectNorm = (0.793, 0.038, 0.852, 0.080)
    # 右侧详情面板：材料名称（紫色卡片上方横线之上）
    detail_name_roi: RectNorm = (0.720, 0.115, 0.960, 0.160)
    # 右侧详情面板：持有数量（紫色卡片左下角「× 29」）
    detail_count_roi: RectNorm = (0.725, 0.275, 0.840, 0.335)
    # 背包左上角标题区域（「背包 / 养成材料」）
    bag_header_roi: RectNorm = (0.045, 0.025, 0.160, 0.095)
    # 背包顶部「养成材料」页签图标中心归一化坐标 (x, y)
    upgrade_tab_pos: Tuple[float, float] = (0.3060, 0.0655)
    # 左侧网格布局
    grid: GridLayout = field(default_factory=GridLayout)


@dataclass
class ScanConfig:
    """扫描行为与回填配置。"""

    window_titles: Tuple[str, ...] = (
        "崩坏：星穹铁道",
        "Honkai: Star Rail",
    )
    # 点击格子后等待右侧面板刷新的秒数
    click_delay: float = 0.085
    # 滚轮向下滚动一页的格数（Windows WHEEL_DELTA=120 单位，负数为向下）
    scroll_notches: int = -18
    # 滚轮后等待滚动动画静止的秒数
    scroll_delay: float = 0.60
    # 最大翻页次数保护，防止死循环
    max_pages: int = 25
    # 翻页前后网格区域像素平均差异低于此阈值则判定已滑到底部
    scroll_end_diff_threshold: float = 2.5
    # 连续空白/无法识别格子的提前结束阈值
    consecutive_empty_limit: int = 6
    # 模糊匹配最低分数（0-100）
    fuzzy_min_score: float = 72.0
    # 极速模式图标匹配最低得分（0.0-1.0），低于此值视为非词典材料/空格跳过
    icon_match_threshold: float = 0.58
    # 极速模式下低于该阈值且分差不足时触发点击兜底确认
    icon_fallback_threshold: float = 0.72
    # Top-1 与 Top-2 分差达到此值时视为高置信唯一命中（免兜底点击）
    icon_confident_gap: float = 0.08
    # 本地材料图标目录（不填时自动探测相邻 StarRail-MagicData / data/icons）
    icons_dir: str | None = None
    # 游戏可执行文件路径（StarRail.exe，不填时自动从注册表/常见路径探测）
    game_exe_path: str | None = None
    # 扫描前若游戏未运行，是否自动启动 StarRail.exe
    auto_launch: bool = True
    # 是否自动从启动/大世界/其他背包页签导航到「养成材料」并归顶
    auto_navigate: bool = True
    # 启动游戏后等待窗口出现的超时秒数
    launch_timeout: float = 120.0
    # 点击「点击进入/开始游戏」后等待加载大世界的缓冲秒数（兼容较慢设备）
    post_enter_wait: float = 10.0
    # 等待进入大世界并打开背包「养成材料」的超时秒数
    enter_game_timeout: float = 150.0
    # 扫描结束后是否自动切回扫描前的原窗口
    restore_prev_window: bool = True
    # 扫描完成后是否自动关闭游戏（供前端集成按需勾选）
    close_game_after_scan: bool = False
    # StarRail-MagicData 本地服务地址
    magicdata_url: str = "http://127.0.0.1:8731"
    # 输出路径
    output_path: str = "output/inventory.json"
    # 是否保存调试截图
    debug_dir: str | None = None
    rois: ScanROIs = field(default_factory=ScanROIs)

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "ScanConfig":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        rois_raw = raw.pop("rois", {})
        grid_raw = rois_raw.pop("grid", {})
        grid = GridLayout(
            **{
                k: tuple(v) if isinstance(v, list) else v
                for k, v in grid_raw.items()
            }
        )
        rois = ScanROIs(
            credits_roi=tuple(rois_raw.get("credits_roi", ScanROIs.credits_roi)),
            detail_name_roi=tuple(rois_raw.get("detail_name_roi", ScanROIs.detail_name_roi)),
            detail_count_roi=tuple(rois_raw.get("detail_count_roi", ScanROIs.detail_count_roi)),
            bag_header_roi=tuple(rois_raw.get("bag_header_roi", ScanROIs.bag_header_roi)),
            upgrade_tab_pos=tuple(rois_raw.get("upgrade_tab_pos", ScanROIs.upgrade_tab_pos)),
            grid=grid,
        )
        if "window_titles" in raw and isinstance(raw["window_titles"], list):
            raw["window_titles"] = tuple(raw["window_titles"])
        return cls(**raw, rois=rois)


def norm_to_px(rect: RectNorm, width: int, height: int) -> RectPx:
    """将归一化坐标转换为客户区像素坐标，并裁剪到画面边界内。"""
    x1 = max(0, min(width, int(round(rect[0] * width))))
    y1 = max(0, min(height, int(round(rect[1] * height))))
    x2 = max(x1 + 1, min(width, int(round(rect[2] * width))))
    y2 = max(y1 + 1, min(height, int(round(rect[3] * height))))
    return x1, y1, x2, y2


def cell_center_px(grid: GridLayout, row: int, col: int, width: int, height: int) -> Tuple[int, int]:
    """计算第 (row, col) 格中心在客户区内的像素坐标（0-based）。"""
    nx = grid.first_col_x + col * grid.col_step
    ny = grid.first_row_y + row * grid.row_step
    return int(round(nx * width)), int(round(ny * height))


def cell_icon_px(grid: GridLayout, row: int, col: int, width: int, height: int) -> RectPx:
    """计算第 (row, col) 格图标区域的客户区像素框。"""
    nx = grid.first_col_x + col * grid.col_step
    ny = grid.first_row_y + row * grid.row_step
    dx1, dy1, dx2, dy2 = grid.cell_icon_box
    return norm_to_px((nx + dx1, ny + dy1, nx + dx2, ny + dy2), width, height)


def cell_count_px(grid: GridLayout, row: int, col: int, width: int, height: int) -> RectPx:
    """计算第 (row, col) 格底部数量区域的客户区像素框。"""
    nx = grid.first_col_x + col * grid.col_step
    ny = grid.first_row_y + row * grid.row_step
    dx1, dy1, dx2, dy2 = grid.cell_count_box
    return norm_to_px((nx + dx1, ny + dy1, nx + dx2, ny + dy2), width, height)
