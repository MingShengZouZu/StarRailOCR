import numpy as np

from starrail_ocr.config import ScanConfig, cell_center_px, cell_count_px, norm_to_px
from starrail_ocr.ocr_engine import parse_credits, parse_quantity
from starrail_ocr.scanner import image_mean_abs_diff


def test_parse_quantity_variants():
    assert parse_quantity("420") == 420
    assert parse_quantity("× 29") == 29
    assert parse_quantity("× 1") == 1
    assert parse_quantity("15 5") == 15  # 不应将空格分隔的噪声粘连为 155
    assert parse_quantity("持有 1,234") == 1234
    assert parse_quantity("拥有：5,842,100") == 5842100
    assert parse_quantity("1.5万") == 15000
    assert parse_quantity("x9O") == 90  # O -> 0 容错
    assert parse_quantity("无数字") is None


def test_parse_credits():
    assert parse_credits("5,842,100") == 5842100
    assert parse_credits("12 5,842,100") == 5842100
    assert parse_credits("") is None


def test_4k_roi_projection():
    cfg = ScanConfig()
    w, h = 3840, 2160
    x1, y1, x2, y2 = norm_to_px(cfg.rois.credits_roi, w, h)
    assert 0 <= x1 < x2 <= w
    assert 0 <= y1 < y2 <= h

    cx, cy = cell_center_px(cfg.rois.grid, 0, 0, w, h)
    assert 0 < cx < w and 0 < cy < h

    bx1, by1, bx2, by2 = cell_count_px(cfg.rois.grid, 0, 0, w, h)
    assert bx1 < cx < bx2
    assert cy < by1 < by2 <= h


def test_image_diff_scroll_detection():
    a = np.zeros((100, 100, 3), dtype=np.uint8)
    b = np.zeros((100, 100, 3), dtype=np.uint8)
    assert image_mean_abs_diff(a, b) == 0.0
    b[:] = 20
    assert image_mean_abs_diff(a, b) == 20.0
