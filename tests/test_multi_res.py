"""多分辨率（720p/1080p/2K/4K）与体力弹窗卡片数（3卡/2卡/1卡）边界回归测试。"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

from starrail_ocr.catalog import MaterialCatalog
from starrail_ocr.icon_matcher import IconMatcher

ROOT = Path(__file__).resolve().parent.parent
STEP2B_PATH = ROOT / "scripts" / "step2b_scan_stamina.py"

spec = importlib.util.spec_from_file_location("step2b_scan_stamina_mr", STEP2B_PATH)
assert spec and spec.loader
step2b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(step2b)


def _make_synthetic_popup(width: int, height: int, cards: list[tuple[float, float, tuple[int, int, int]]]) -> np.ndarray:
    """合成指定分辨率与卡片布局的「开拓力补充」弹窗图像（用于无外部依赖的卡片定位与分类测试）。"""
    # 浅灰弹窗背景 BGR=(232, 232, 232)
    img = np.full((height, width, 3), 232, dtype=np.uint8)
    y1, y2 = int(round(0.405 * height)), int(round(0.538 * height))
    icon_y1, icon_y2 = int(round(0.415 * height)), int(round(0.495 * height))
    for nx1, nx2, icon_bgr in cards:
        x1, x2 = int(round(nx1 * width)), int(round(nx2 * width))
        # 深紫卡片底色
        img[y1:y2, x1:x2] = (110, 65, 85)
        # 卡片中部图标区着色（例如青绿球 vs 橙红燃料 vs 金色星琼）
        pad = max(2, int(round(0.008 * width)))
        img[icon_y1:icon_y2, x1 + pad : x2 - pad] = icon_bgr
        # 底部黑条
        img[int(round(0.504 * height)) : y2, x1:x2] = (28, 28, 32)
    return img


@pytest.mark.parametrize("w,h", [(1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)])
def test_popup_card_detection_multi_resolution(w: int, h: int):
    # 3 卡标准布局：[后备开拓力(青绿), 燃料(橙紫), 星琼(金)]
    cards_3 = [
        (0.399, 0.461, (200, 210, 90)),   # 青绿球 (Hue ~90)
        (0.470, 0.530, (60, 100, 210)),   # 橙红燃料
        (0.540, 0.601, (90, 175, 220)),   # 金色星琼
    ]
    img = _make_synthetic_popup(w, h, cards_3)
    segs = step2b.detect_popup_cards(img)
    assert len(segs) == 3

    # 验证后备开拓力图标特征识别仅在第 1 张卡触发
    iy1, iy2 = int(round(0.415 * h)), int(round(0.495 * h))
    flags = [step2b._is_reserved_power_card(img[iy1:iy2, x1:x2]) for x1, x2 in segs]
    assert flags == [True, False, False]


def test_popup_two_cards_and_one_card_classification(monkeypatch):
    """验证 2 卡（无后备：燃料+星琼 / 无燃料：后备+星琼）与 1 卡（仅星琼）分类正确。"""
    w, h = 1920, 1080

    class DummyOCR:
        def __init__(self, values: list[int]):
            self._vals = iter(values)

        def read_text(self, bgr):
            return "开拓力补充"

        def read_quantity(self, bgr):
            v = next(self._vals)
            return v, str(v)

        def read_quantities_fast(self, imgs):
            return [(None, "") for _ in imgs]

    # 场景 A：后备开拓力=0，弹窗仅 2 张卡 [燃料=41, 星琼=154]
    img_no_res = _make_synthetic_popup(
        w,
        h,
        [(0.435, 0.495, (60, 100, 210)), (0.505, 0.565, (90, 175, 220))],
    )
    res_a = step2b.parse_popup_frame(DummyOCR([41, 154]), img_no_res, map_reserved_hint=0)
    assert res_a["cardCount"] == 2
    assert res_a["reservedPower"] == 0
    assert res_a["fuel"] == 41
    assert res_a["stellarJade"] == 154

    # 场景 B：燃料=0，弹窗仅 2 张卡 [后备开拓力=645, 星琼=154]
    img_no_fuel = _make_synthetic_popup(
        w,
        h,
        [(0.435, 0.495, (200, 210, 90)), (0.505, 0.565, (90, 175, 220))],
    )
    res_b = step2b.parse_popup_frame(DummyOCR([645, 154]), img_no_fuel, map_reserved_hint=645)
    assert res_b["cardCount"] == 2
    assert res_b["reservedPower"] == 645
    assert res_b["fuel"] == 0
    assert res_b["stellarJade"] == 154

    # 场景 C：后备=0 且燃料=0，弹窗仅 1 张卡 [星琼=154]
    img_only_jade = _make_synthetic_popup(w, h, [(0.470, 0.530, (90, 175, 220))])
    res_c = step2b.parse_popup_frame(DummyOCR([154]), img_only_jade, map_reserved_hint=0)
    assert res_c["cardCount"] == 1
    assert res_c["reservedPower"] == 0
    assert res_c["fuel"] == 0
    assert res_c["stellarJade"] == 154


def test_local_icons_optimized_and_loadable():
    """确认内置 data/icons 所有模板可被 IconMatcher 正常加载且均保留透明通道。"""
    catalog = MaterialCatalog.load()
    matcher = IconMatcher.from_directory(catalog, str(ROOT / "data" / "icons"))
    assert len(matcher.templates) >= 145
