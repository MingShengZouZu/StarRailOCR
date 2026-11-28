"""可视化校准工具：在 4K/16:9 截图上绘制 ROI 框与网格点击点，并实时测试 OCR 识别结果。"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from .catalog import MaterialCatalog
from .config import ScanConfig, cell_center_px, cell_count_px, norm_to_px
from .ocr_engine import OCREngine
from .window import GameWindow


def _crop(img: np.ndarray, rect: tuple[int, int, int, int]) -> np.ndarray:
    x1, y1, x2, y2 = rect
    return img[y1:y2, x1:x2]


def run_calibration(
    config: ScanConfig,
    catalog: MaterialCatalog,
    image_path: Optional[str | Path] = None,
    preview_out: str | Path = "output/calibration_preview.png",
) -> Path:
    """对本地截图或实时游戏窗口运行一次 ROI 可视化校准和单帧 OCR 试跑。"""
    if image_path:
        p = Path(image_path)
        # 兼容 Windows 中文路径读取
        buf = np.fromfile(str(p), dtype=np.uint8)
        frame = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        if frame is None:
            raise FileNotFoundError(f"无法读取截图文件: {p}")
        print(f"已加载本地截图: {p} ({frame.shape[1]}x{frame.shape[0]})")
    else:
        with GameWindow(config.window_titles) as gw:
            rect = gw.find_and_focus()
            frame = gw.capture_full()
            print(f"已截取游戏窗口: {rect.title} ({rect.width}x{rect.height})")

    h, w = frame.shape[:2]
    vis = frame.copy()
    ocr = OCREngine()
    font_scale = max(0.45, w / 2200.0)
    thickness = max(1, int(round(w / 1200.0)))

    # 1. 绘制并测试信用点 ROI（绿色）
    c_px = norm_to_px(config.rois.credits_roi, w, h)
    cv2.rectangle(vis, (c_px[0], c_px[1]), (c_px[2], c_px[3]), (0, 255, 0), thickness + 1)
    cv2.putText(vis, "CREDITS", (c_px[0], max(18, c_px[1] - 6)), cv2.FONT_HERSHEY_SIMPLEX, font_scale, (0, 255, 0), thickness)
    credits_val, credits_raw = ocr.read_credits(_crop(frame, c_px))
    print(f"[信用点 ROI] 原始 OCR: {credits_raw!r} -> 解析值: {credits_val}")

    # 2. 绘制并测试右侧名称 ROI（青色）
    n_px = norm_to_px(config.rois.detail_name_roi, w, h)
    cv2.rectangle(vis, (n_px[0], n_px[1]), (n_px[2], n_px[3]), (255, 255, 0), thickness + 1)
    cv2.putText(vis, "DETAIL_NAME", (n_px[0], max(18, n_px[1] - 6)), cv2.FONT_HERSHEY_SIMPLEX, font_scale, (255, 255, 0), thickness)
    raw_name = ocr.read_text(_crop(frame, n_px), joiner="")
    hit = catalog.match(raw_name, min_score=config.fuzzy_min_score)
    hit_desc = f"{hit.item.name} [id={hit.item.item_id}] ({hit.score:.1f}%)" if hit else "未匹配"
    print(f"[名称 ROI]   原始 OCR: {raw_name!r} -> 词典匹配: {hit_desc}")

    # 3. 绘制并测试右侧数量 ROI（橙色）
    q_px = norm_to_px(config.rois.detail_count_roi, w, h)
    cv2.rectangle(vis, (q_px[0], q_px[1]), (q_px[2], q_px[3]), (0, 165, 255), thickness + 1)
    cv2.putText(vis, "DETAIL_COUNT", (q_px[0], max(18, q_px[1] - 6)), cv2.FONT_HERSHEY_SIMPLEX, font_scale, (0, 165, 255), thickness)
    qty_val, qty_raw = ocr.read_quantity(_crop(frame, q_px))
    print(f"[数量 ROI]   原始 OCR: {qty_raw!r} -> 解析值: {qty_val}")

    # 4. 绘制网格区域与所有点击点（红色圆点 + 黄色格底数字框）
    grid = config.rois.grid
    g_px = norm_to_px(grid.grid_region, w, h)
    cv2.rectangle(vis, (g_px[0], g_px[1]), (g_px[2], g_px[3]), (255, 128, 0), 2)
    for r in range(grid.rows):
        for c in range(grid.cols):
            cx, cy = cell_center_px(grid, r, c, w, h)
            cv2.circle(vis, (cx, cy), max(6, w // 320), (0, 0, 255), -1)
            box = cell_count_px(grid, r, c, w, h)
            cv2.rectangle(vis, (box[0], box[1]), (box[2], box[3]), (0, 255, 255), 2)

    # 测试第 (0, 0) 格底部数字备用 ROI
    first_cell_box = cell_count_px(grid, 0, 0, w, h)
    c0_val, c0_raw = ocr.read_quantity(_crop(frame, first_cell_box))
    print(f"[首格底数字] 原始 OCR: {c0_raw!r} -> 解析值: {c0_val}")

    out_path = Path(preview_out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ok, encoded = cv2.imencode(".png", vis)
    if ok:
        encoded.tofile(str(out_path))
    print(f"\n校准预览图已保存至: {out_path.resolve()}")
    print("请打开预览图确认红点是否落在每个材料格子中心，各彩色框是否准确框住信用点/名称/数量。")
    return out_path
