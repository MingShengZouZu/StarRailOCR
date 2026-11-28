"""步骤 2b（独立脚本）：打开地图与开拓力补充界面，识别当前开拓力、后备开拓力与燃料。

与背包扫描脚本 (step2_scan_bag.py) 完全解耦，独立进程运行，互不干扰。
仅读取数值并通过 Esc 安全关闭弹窗，绝不点击「确认」按钮。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from starrail_ocr.config import ScanConfig
from starrail_ocr.ocr_engine import OCREngine
from starrail_ocr.window import AbortWatcher, GameWindow, SC_ESC, SC_M

SCHEMA_VERSION = "starrail-magicdata-stamina-v1"
FUEL_POWER_VALUE = 60  # 每个燃料恢复 60 点开拓力

# 16:9 归一化 ROI（已基于 16:9 / 4K 实机截图精确标定）
MAP_HEADER_ROI = (0.040, 0.020, 0.130, 0.095)       # 左上角「导航」
MAP_RESERVED_ROI = (0.765, 0.036, 0.828, 0.084)     # 地图右上角后备开拓力胶囊
MAP_POWER_ROI = (0.842, 0.036, 0.916, 0.084)        # 地图右上角当前开拓力胶囊 (xxx/300)
MAP_PLUS_CLICK_POS = (0.916, 0.059)                 # 地图右上角开拓力「+」按钮
MAP_PILL_FALLBACK_POS = (0.888, 0.059)              # 备选：开拓力胶囊中部偏右

POPUP_TITLE_ROI = (0.420, 0.295, 0.580, 0.365)      # 弹窗标题「开拓力补充」
POPUP_RESERVED_ROI = (0.775, 0.036, 0.838, 0.084)   # 弹窗右上角后备开拓力胶囊
POPUP_POWER_ROI = (0.852, 0.036, 0.935, 0.084)      # 弹窗右上角当前开拓力胶囊
POPUP_CARDS_BAND = (0.350, 0.400, 0.650, 0.540)     # 弹窗中部卡片行区域
POPUP_CARD_QTY_Y = (0.504, 0.537)                   # 卡片底部黑条数字 Y 区间
POPUP_CARD_ICON_Y = (0.415, 0.495)                  # 卡片图标区域 Y 区间（区分后备开拓力/燃料）


def _crop_norm(bgr: np.ndarray, roi: Tuple[float, float, float, float]) -> np.ndarray:
    h, w = bgr.shape[:2]
    x1 = max(0, min(w - 1, int(round(roi[0] * w))))
    y1 = max(0, min(h - 1, int(round(roi[1] * h))))
    x2 = max(x1 + 1, min(w, int(round(roi[2] * w))))
    y2 = max(y1 + 1, min(h, int(round(roi[3] * h))))
    return bgr[y1:y2, x1:x2]


def parse_power_fraction(text: str) -> Tuple[Optional[int], Optional[int]]:
    """解析 '300/300' 或 '125 / 300' 形式的当前开拓力与上限。"""
    if not text:
        return None, None
    cleaned = text.replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1")
    m = re.search(r"(\d{1,4})\s*[/\\|]\s*(\d{2,4})", cleaned)
    if not m:
        return None, None
    cur = int(m.group(1))
    cap = int(m.group(2))
    if cap < 100 or cap > 1000 or cur > 9999:
        return None, None
    return cur, cap


def _parse_int(text: str) -> Optional[int]:
    if not text:
        return None
    cleaned = text.replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1").replace(",", "")
    nums = re.findall(r"\d+", cleaned)
    if not nums:
        return None
    return int(nums[0])


def _read_card_number(ocr: OCREngine, crop: np.ndarray) -> Tuple[Optional[int], str]:
    qty, raw = ocr.read_quantity(crop)
    if qty is not None:
        return qty, raw
    fast = ocr.read_quantities_fast([crop])
    if fast and fast[0][0] is not None:
        return fast[0][0], fast[0][1]
    return None, raw


def _is_reserved_power_card(card_icon_bgr: np.ndarray) -> bool:
    """通过图标中心青绿色球体特征判断卡片是否为「后备开拓力」（区别于燃料/星琼）。"""
    if card_icon_bgr is None or card_icon_bgr.size == 0:
        return False
    hsv = cv2.cvtColor(card_icon_bgr, cv2.COLOR_BGR2HSV)
    # 后备开拓力球体为高亮度青绿色 (OpenCV Hue 72~108)
    cyan_mask = (hsv[:, :, 0] >= 72) & (hsv[:, :, 0] <= 108) & (hsv[:, :, 1] >= 45) & (hsv[:, :, 2] >= 120)
    return float(cyan_mask.mean()) >= 0.08


def detect_popup_cards(popup_bgr: np.ndarray) -> List[Tuple[int, int]]:
    """在「开拓力补充」弹窗的亮灰底色上自动检测所有卡片的 X 像素区间 [(x1, x2), ...]。"""
    hp, wp = popup_bgr.shape[:2]
    rx1 = int(round(POPUP_CARDS_BAND[0] * wp))
    ry1 = int(round(POPUP_CARDS_BAND[1] * hp))
    rx2 = int(round(POPUP_CARDS_BAND[2] * wp))
    ry2 = int(round(POPUP_CARDS_BAND[3] * hp))
    band = popup_bgr[ry1:ry2, rx1:rx2]
    gray = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)
    dark = (gray < 185).astype(np.uint8)
    col_ratio = dark.mean(axis=0)

    segs: List[Tuple[int, int]] = []
    in_seg = False
    start = 0
    min_w = max(12, int(round(0.040 * wp)))
    for i, v in enumerate(col_ratio):
        if v > 0.35 and not in_seg:
            in_seg = True
            start = i
        elif v <= 0.35 and in_seg:
            in_seg = False
            if i - start >= min_w:
                segs.append((rx1 + start, rx1 + i))
    if in_seg and (len(col_ratio) - start) >= min_w:
        segs.append((rx1 + start, rx1 + len(col_ratio)))
    return segs


def parse_map_frame(ocr: OCREngine, bgr: np.ndarray) -> Dict[str, Any]:
    """从地图界面截图中提取导航标记、当前开拓力、后备开拓力。"""
    header_txt = ocr.read_text(_crop_norm(bgr, MAP_HEADER_ROI))
    power_txt = ocr.read_text(_crop_norm(bgr, MAP_POWER_ROI))
    reserved_txt = ocr.read_text(_crop_norm(bgr, MAP_RESERVED_ROI))
    power, power_max = parse_power_fraction(power_txt)
    reserved = _parse_int(reserved_txt)
    is_map = ("导航" in header_txt) or (power is not None and power_max is not None)
    return {
        "isMap": is_map,
        "headerText": header_txt,
        "power": power,
        "powerMax": power_max,
        "powerRaw": power_txt,
        "reservedPower": reserved,
        "reservedRaw": reserved_txt,
    }


def parse_popup_frame(
    ocr: OCREngine,
    bgr: np.ndarray,
    map_reserved_hint: Optional[int] = None,
) -> Dict[str, Any]:
    """从「开拓力补充」弹窗截图中识别后备开拓力、燃料、星琼及右上角当前开拓力。"""
    hp, wp = bgr.shape[:2]
    title_txt = ocr.read_text(_crop_norm(bgr, POPUP_TITLE_ROI))
    is_popup = ("开拓力" in title_txt) or ("补充" in title_txt)

    top_power_txt = ocr.read_text(_crop_norm(bgr, POPUP_POWER_ROI))
    top_reserved_txt = ocr.read_text(_crop_norm(bgr, POPUP_RESERVED_ROI))
    power, power_max = parse_power_fraction(top_power_txt)
    top_reserved = _parse_int(top_reserved_txt)

    cards = detect_popup_cards(bgr)
    qty_y1 = int(round(POPUP_CARD_QTY_Y[0] * hp))
    qty_y2 = int(round(POPUP_CARD_QTY_Y[1] * hp))
    icon_y1 = int(round(POPUP_CARD_ICON_Y[0] * hp))
    icon_y2 = int(round(POPUP_CARD_ICON_Y[1] * hp))
    pad_x = max(2, int(round(0.004 * wp)))

    card_values: List[Tuple[Optional[int], str, bool]] = []
    for x1, x2 in cards:
        qty_crop = bgr[qty_y1:qty_y2, x1 + pad_x : max(x1 + pad_x + 1, x2 - pad_x)]
        icon_crop = bgr[icon_y1:icon_y2, x1 + pad_x : max(x1 + pad_x + 1, x2 - pad_x)]
        val, raw = _read_card_number(ocr, qty_crop)
        is_res = _is_reserved_power_card(icon_crop)
        card_values.append((val, raw, is_res))

    reserved_card: Optional[int] = None
    fuel: Optional[int] = None
    stellar_jade: Optional[int] = None

    if len(card_values) >= 3:
        # 标准 3 卡布局：[后备开拓力, 燃料, 星琼]
        reserved_card = card_values[0][0]
        fuel = card_values[1][0]
        stellar_jade = card_values[2][0]
    elif len(card_values) == 2:
        # 2 卡布局：通常是 [燃料, 星琼]（后备为 0）；若第 1 张为青绿球则是 [后备开拓力, 星琼]
        first_is_reserved = card_values[0][2] or (
            (top_reserved or map_reserved_hint or 0) > 0 and card_values[0][0] == (top_reserved or map_reserved_hint)
        )
        if first_is_reserved:
            reserved_card = card_values[0][0]
            fuel = 0
        else:
            reserved_card = 0
            fuel = card_values[0][0]
        stellar_jade = card_values[1][0]
    elif len(card_values) == 1:
        reserved_card = 0
        fuel = 0
        stellar_jade = card_values[0][0]

    reserved_final = (
        reserved_card
        if reserved_card is not None
        else (top_reserved if top_reserved is not None else map_reserved_hint)
    )

    return {
        "isPopup": is_popup,
        "titleText": title_txt,
        "cardCount": len(card_values),
        "power": power,
        "powerMax": power_max,
        "reservedPower": reserved_final,
        "fuel": fuel,
        "stellarJade": stellar_jade,
        "cardsDebug": [{"val": v, "raw": r, "isReservedIcon": b} for v, r, b in card_values],
    }


def build_stamina_payload(
    power: Optional[int],
    power_max: Optional[int],
    reserved_power: Optional[int],
    fuel: Optional[int],
    stellar_jade: Optional[int] = None,
) -> Dict[str, Any]:
    p = int(power) if power is not None else 0
    pm = int(power_max) if power_max is not None else 300
    rp = int(reserved_power) if reserved_power is not None else 0
    fl = int(fuel) if fuel is not None else 0
    total = p + rp + fl * FUEL_POWER_VALUE
    payload: Dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "source": "StarRailOCR",
        "updatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "power": p,
        "powerMax": pm,
        "reservedPower": rp,
        "fuel": fl,
        "fuelPowerValue": FUEL_POWER_VALUE,
        "totalAvailablePower": total,
    }
    if stellar_jade is not None:
        payload["stellarJade"] = int(stellar_jade)
    return payload


def _save_debug(debug_dir: Optional[Path], name: str, bgr: np.ndarray) -> None:
    if debug_dir is None:
        return
    debug_dir.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".png", bgr)
    if ok:
        (debug_dir / name).write_bytes(buf.tobytes())


def _check_abort(abort: AbortWatcher) -> None:
    if abort.aborted:
        raise KeyboardInterrupt("检测到 F8/F12 急停热键，已中止体力扫描。")


def _sleep_abortable(seconds: float, abort: AbortWatcher) -> None:
    if abort.sleep(seconds) or abort.aborted:
        raise KeyboardInterrupt("检测到 F8/F12 急停热键，已中止体力扫描。")


def _press_and_wait(win: GameWindow, scan_code: int, wait: float, abort: AbortWatcher) -> None:
    _check_abort(abort)
    win.press_key(scan_code)
    _sleep_abortable(wait, abort)


def _click_norm_and_wait(win: GameWindow, nx: float, ny: float, wait: float, abort: AbortWatcher) -> None:
    _check_abort(abort)
    assert win.rect is not None
    cx = int(round(nx * win.rect.width))
    cy = int(round(ny * win.rect.height))
    win.click(cx, cy)
    _sleep_abortable(wait, abort)


def scan_stamina_live(
    cfg: ScanConfig,
    ocr: OCREngine,
    debug_dir: Optional[Path] = None,
    win: Optional[GameWindow] = None,
) -> Dict[str, Any]:
    """实时驱动游戏窗口：退出背包 -> 按 M 开地图 -> 点 + 打开补充弹窗 -> 识别 -> Esc 安全退出。"""
    abort = AbortWatcher()
    abort.start()
    owns_win = win is None
    if win is None:
        win = GameWindow(cfg.window_titles)
    try:
        win.find_and_focus()
        _sleep_abortable(0.35, abort)

        # 1. 如果当前尚未在地图页，先按 Esc 退出背包，再按 M 打开地图
        frame = win.capture_full()
        map_info = parse_map_frame(ocr, frame)
        if not map_info["isMap"]:
            print("[体力扫描] 正在退出背包并按 M 打开地图...")
            for attempt in range(4):
                _check_abort(abort)
                if attempt == 0:
                    # 背包界面按一次 Esc 回到大世界
                    _press_and_wait(win, SC_ESC, 0.75, abort)
                elif attempt >= 2:
                    # 重试时再按一次 Esc 清除可能的多层弹窗
                    _press_and_wait(win, SC_ESC, 0.65, abort)
                _press_and_wait(win, SC_M, 1.10, abort)
                # 轮询等待地图加载完成
                deadline = time.time() + 2.5
                while time.time() < deadline:
                    frame = win.capture_full()
                    map_info = parse_map_frame(ocr, frame)
                    if map_info["isMap"]:
                        break
                    _sleep_abortable(0.35, abort)
                if map_info["isMap"]:
                    break

        if not map_info["isMap"]:
            _save_debug(debug_dir, "stamina_map_failed.png", frame)
            raise RuntimeError("未能打开地图界面，跳过体力识别。")

        _save_debug(debug_dir, "stamina_map.png", frame)
        print(
            f"[体力扫描] 地图已就绪：开拓力 {map_info['power']}/{map_info['powerMax']}，"
            f"后备开拓力 {map_info['reservedPower']}"
        )

        # 2. 点击右上角开拓力「+」打开「开拓力补充」弹窗以读取燃料数量
        popup_info: Dict[str, Any] = {"isPopup": False}
        click_targets = (MAP_PLUS_CLICK_POS, MAP_PILL_FALLBACK_POS)
        popup_frame = frame
        for idx, (nx, ny) in enumerate(click_targets):
            _click_norm_and_wait(win, nx, ny, 0.70, abort)
            deadline = time.time() + 2.5
            while time.time() < deadline:
                popup_frame = win.capture_full()
                popup_info = parse_popup_frame(ocr, popup_frame, map_reserved_hint=map_info["reservedPower"])
                if popup_info["isPopup"]:
                    break
                _sleep_abortable(0.35, abort)
            if popup_info["isPopup"]:
                break
            if idx == 0:
                print("[体力扫描] 未检测到补充弹窗，尝试点击开拓力胶囊重试...")

        if popup_info["isPopup"]:
            _save_debug(debug_dir, "stamina_popup.png", popup_frame)
            print(
                f"[体力扫描] 补充弹窗已识别（{popup_info['cardCount']} 张卡）："
                f"后备={popup_info['reservedPower']}，燃料={popup_info['fuel']}，"
                f"星琼={popup_info['stellarJade']}"
            )
            # 安全按 Esc 关闭弹窗，绝不点确认
            _press_and_wait(win, SC_ESC, 0.45, abort)
        else:
            _save_debug(debug_dir, "stamina_popup_failed.png", popup_frame)
            print("[体力扫描] 提示：未能打开开拓力补充弹窗，燃料将记为 0。")

        # 再按 Esc 关闭地图回到大世界
        _press_and_wait(win, SC_ESC, 0.40, abort)

        power = popup_info.get("power") if popup_info.get("power") is not None else map_info.get("power")
        power_max = popup_info.get("powerMax") if popup_info.get("powerMax") is not None else map_info.get("powerMax")
        reserved = (
            popup_info.get("reservedPower")
            if popup_info.get("reservedPower") is not None
            else map_info.get("reservedPower")
        )
        fuel = popup_info.get("fuel") if popup_info.get("isPopup") else 0
        stellar_jade = popup_info.get("stellarJade") if popup_info.get("isPopup") else None

        return build_stamina_payload(
            power=power,
            power_max=power_max,
            reserved_power=reserved,
            fuel=fuel,
            stellar_jade=stellar_jade,
        )
    finally:
        abort.stop()
        if owns_win:
            win.close()


def scan_stamina_offline(
    ocr: OCREngine,
    image_map: Optional[str],
    image_popup: Optional[str],
) -> Dict[str, Any]:
    """离线截图验证模式：直接读取本地地图/弹窗图片并输出识别结果。"""
    map_info: Dict[str, Any] = {}
    popup_info: Dict[str, Any] = {}

    if image_map:
        bgr = cv2.imdecode(np.fromfile(image_map, dtype=np.uint8), cv2.IMREAD_COLOR)
        if bgr is None:
            raise FileNotFoundError(f"无法读取地图截图: {image_map}")
        map_info = parse_map_frame(ocr, bgr)
        print(
            f"[离线地图] isMap={map_info['isMap']} 开拓力={map_info['power']}/{map_info['powerMax']} "
            f"后备={map_info['reservedPower']}"
        )

    if image_popup:
        bgr = cv2.imdecode(np.fromfile(image_popup, dtype=np.uint8), cv2.IMREAD_COLOR)
        if bgr is None:
            raise FileNotFoundError(f"无法读取弹窗截图: {image_popup}")
        popup_info = parse_popup_frame(ocr, bgr, map_reserved_hint=map_info.get("reservedPower"))
        print(
            f"[离线弹窗] isPopup={popup_info['isPopup']} 卡片数={popup_info['cardCount']} "
            f"开拓力={popup_info['power']}/{popup_info['powerMax']} "
            f"后备={popup_info['reservedPower']} 燃料={popup_info['fuel']} 星琼={popup_info['stellarJade']}"
        )

    power = popup_info.get("power") if popup_info.get("power") is not None else map_info.get("power")
    power_max = popup_info.get("powerMax") if popup_info.get("powerMax") is not None else map_info.get("powerMax")
    reserved = (
        popup_info.get("reservedPower")
        if popup_info.get("reservedPower") is not None
        else map_info.get("reservedPower")
    )
    fuel = popup_info.get("fuel") if popup_info else 0
    stellar_jade = popup_info.get("stellarJade") if popup_info else None

    return build_stamina_payload(
        power=power,
        power_max=power_max,
        reserved_power=reserved,
        fuel=fuel,
        stellar_jade=stellar_jade,
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="步骤 2b：独立识别开拓力、后备开拓力与燃料")
    ap.add_argument("-c", "--config", default=None, help="自定义 config.json 路径")
    ap.add_argument("-o", "--output", default="output/stamina.json", help="体力 JSON 输出路径")
    ap.add_argument("--debug-dir", default=None, help="保存调试截图的目录")
    ap.add_argument("--image-map", default=None, help="离线测试：地图界面截图路径")
    ap.add_argument("--image-popup", default=None, help="离线测试：开拓力补充弹窗截图路径")
    args = ap.parse_args(argv)

    cfg = ScanConfig.load(args.config) if args.config else ScanConfig()
    ocr = OCREngine()
    debug_dir = Path(args.debug_dir) if args.debug_dir else None

    try:
        if args.image_map or args.image_popup:
            payload = scan_stamina_offline(ocr, args.image_map, args.image_popup)
        else:
            payload = scan_stamina_live(cfg, ocr, debug_dir=debug_dir)

        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        print(
            f"[体力完成] 当前开拓力 {payload['power']}/{payload['powerMax']} | "
            f"后备开拓力 {payload['reservedPower']} | 燃料 {payload['fuel']} 个 "
            f"(= {payload['fuel'] * FUEL_POWER_VALUE} 体力) | "
            f"合计可用体力: {payload['totalAvailablePower']}"
        )
        print(f"体力 JSON 已保存至: {out.resolve()}")
        return 0
    except KeyboardInterrupt as e:
        print(f"\n[已中断] {e}")
        return 130
    except Exception as e:
        print(f"[体力扫描失败] {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
