import cv2
import numpy as np

from starrail_ocr.catalog import CatalogItem, MaterialCatalog
from starrail_ocr.icon_matcher import IconMatcher


def _make_icon_rgba(color_bgr, shape="circle", size=64):
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    if shape == "circle":
        cv2.circle(rgba, (size // 2, size // 2), size // 3, (*color_bgr, 255), -1)
    else:
        cv2.rectangle(rgba, (14, 14), (size - 14, size - 14), (*color_bgr, 255), -1)
    cv2.circle(rgba, (size // 2, size // 3), max(2, size // 10), (255, 255, 255, 255), -1)  # texture
    return rgba


def test_icon_matcher_distinguishes_same_shape_different_color(tmp_path):
    # 模拟同系列绿/蓝/紫 3 个同形状但不同颜色的材料图标
    items = {
        "110111": CatalogItem("110111", "破碎残刃", rarity=2),
        "110112": CatalogItem("110112", "无生残刃", rarity=3),
        "110113": CatalogItem("110113", "净世残刃", rarity=4),
        "213": CatalogItem("213", "漫游指南", rarity=4),
    }
    cv2.imwrite(str(tmp_path / "110111.png"), _make_icon_rgba((60, 200, 60), "circle"))
    cv2.imwrite(str(tmp_path / "110112.png"), _make_icon_rgba((220, 140, 50), "circle"))
    cv2.imwrite(str(tmp_path / "110113.png"), _make_icon_rgba((210, 70, 200), "circle"))
    cv2.imwrite(str(tmp_path / "213.png"), _make_icon_rgba((220, 180, 90), "rect"))

    catalog = MaterialCatalog(items)
    matcher = IconMatcher.from_directory(catalog, icons_dir=tmp_path)
    assert len(matcher.templates) == 4

    # 合成带 4 星紫色背景 + 2px 平移偏移的游戏内格子图（紫色圆形 110113）
    bg = np.full((64, 64, 3), (170, 87, 118), dtype=np.uint8)  # 4-star purple card
    fg = _make_icon_rgba((210, 70, 200), "circle", size=48)
    alpha = (fg[:, :, 3:4].astype(np.float32)) / 255.0
    patch = bg.copy()
    patch[10:58, 9:57] = (
        fg[:, :, :3].astype(np.float32) * alpha + patch[10:58, 9:57].astype(np.float32) * (1.0 - alpha)
    ).astype(np.uint8)

    hit = matcher.match_cell(patch)
    assert hit is not None
    assert hit.item.item_id == "110113"
    assert hit.score > 0.85

    # 空白低对比度格子应返回 None
    empty = np.full((64, 64, 3), (30, 30, 35), dtype=np.uint8)
    assert matcher.match_cell(empty) is None
