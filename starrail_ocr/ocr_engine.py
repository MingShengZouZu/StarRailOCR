"""RapidOCR 封装与文本/数量解析工具。"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

import cv2
import numpy as np


def parse_quantity(text: str) -> Optional[int]:
    """从 OCR 文本中提取材料/信用点数量。

    支持：
    - 带乘号/前缀：'× 29', 'x15', '持有 420', '拥有：1,234'
    - 纯数字：'420', '5,842,100'
    - 带单位：'1.2万' -> 12000
    注意：不直接拼接空格分隔的多个独立数字，避免把噪声（如 '15 5'）粘成 155。
    """
    if not text:
        return None
    cleaned = text.strip()
    # 常见 OCR 易混淆字符修正（保留空格以区分独立数字）
    cleaned = cleaned.replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1")
    cleaned = cleaned.replace("，", ",")

    # 1. 优先匹配「数字 + 万」
    m_wan = re.search(r"(\d+(?:\.\d+)?)\s*万", cleaned)
    if m_wan:
        try:
            return int(round(float(m_wan.group(1)) * 10000))
        except ValueError:
            pass

    # 2. 优先匹配「× / x / 持有 / 拥有」后紧跟的数字
    m_pref = re.search(r"(?:[×xX]|持有|拥有)[：:\s]*(\d[\d,]*)", cleaned)
    if m_pref:
        digits = m_pref.group(1).replace(",", "")
        if digits.isdigit():
            return int(digits)

    # 3. 退回提取独立数字 token，取第一个有效数字（避免尾随噪声）
    nums = re.findall(r"\d[\d,]*", cleaned)
    if not nums:
        return None
    candidates: List[int] = []
    for token in nums:
        digits = token.replace(",", "")
        if digits.isdigit():
            candidates.append(int(digits))
    if not candidates:
        return None
    return candidates[0]


def parse_credits(text: str) -> Optional[int]:
    """解析右上角信用点数字（若有多个独立数字噪声，优先取最大值）。"""
    if not text:
        return None
    cleaned = text.strip().replace("O", "0").replace("o", "0").replace("，", ",")
    nums = [int(t.replace(",", "")) for t in re.findall(r"\d[\d,]*", cleaned) if t.replace(",", "").isdigit()]
    if not nums:
        return None
    return max(nums)


def clean_item_name(text: str) -> str:
    """清洗 OCR 识别出的材料名称。"""
    if not text:
        return ""
    s = text.strip()
    # 去掉前后常见标点与噪声符号，保留中文、英文、数字、间隔号与书名号
    s = re.sub(r"[\r\n\t]+", " ", s)
    s = re.sub(r"\s+", "", s)
    return s


class OCREngine:
    """基于 rapidocr-onnxruntime 的离线 OCR 引擎（懒加载单例）。"""

    def __init__(self, max_roi_height: int = 180) -> None:
        self._engine = None
        self.max_roi_height = max_roi_height

    def _ensure_loaded(self) -> None:
        if self._engine is None:
            from rapidocr_onnxruntime import RapidOCR

            self._engine = RapidOCR()

    def _preprocess(self, bgr: np.ndarray) -> np.ndarray:
        """自适应缩放并添加边缘 padding：4K 大图缩小提速，小图放大防单字符 '1' 漏检。"""
        h, w = bgr.shape[:2]
        if h > self.max_roi_height and self.max_roi_height > 0:
            scale = self.max_roi_height / float(h)
            bgr = cv2.resize(bgr, (max(1, int(w * scale)), self.max_roi_height), interpolation=cv2.INTER_AREA)
        elif 0 < h < 48:
            scale = 64.0 / float(h)
            bgr = cv2.resize(bgr, (max(1, int(w * scale)), 64), interpolation=cv2.INTER_CUBIC)
        # 四周增加少量边缘延拓，防止贴边单字符（如 '1'）被检测框切掉
        bgr = cv2.copyMakeBorder(bgr, 10, 10, 12, 12, cv2.BORDER_REPLICATE)
        return bgr

    def read_lines(self, bgr: np.ndarray) -> List[Tuple[str, float]]:
        """返回 [(文本, 置信度), ...]，按从上到下、从左到右顺序。"""
        if bgr is None or bgr.size == 0:
            return []
        self._ensure_loaded()
        img = self._preprocess(bgr)
        result, _ = self._engine(img)
        if not result:
            return []
        out: List[Tuple[str, float]] = []
        for item in result:
            # rapidocr 返回 [box, text, score]
            if len(item) >= 3:
                txt = str(item[1]).strip()
                try:
                    score = float(item[2])
                except (TypeError, ValueError):
                    score = 0.0
                if txt:
                    out.append((txt, score))
        return out

    def read_text(self, bgr: np.ndarray, joiner: str = " ") -> str:
        """将 ROI 内识别到的所有文本行拼接为字符串。"""
        lines = self.read_lines(bgr)
        return joiner.join(t for t, _ in lines)

    def read_quantity(self, bgr: np.ndarray) -> Tuple[Optional[int], str]:
        """识别 ROI 内的数量，返回 (解析后的整数或 None, 原始文本)。"""
        raw = self.read_text(bgr, joiner=" ")
        return parse_quantity(raw), raw

    def read_quantities_fast(self, images: List[np.ndarray]) -> List[Tuple[Optional[int], str]]:
        """跳过检测模型（det/cls），直接使用纯 rec 批量识别格底数字，速度提升 10x+。"""
        if not images:
            return []
        self._ensure_loaded()
        out: List[Tuple[Optional[int], str]] = []
        # 优先使用 RapidOCR 内部批量 text_rec 接口（单次 batch ONNX 推理）
        text_rec = getattr(self._engine, "text_rec", None)
        if callable(text_rec):
            prepped = [self._prep_rec_strip(img) for img in images]
            rec_res, _ = text_rec(prepped)
            for idx, item in enumerate(rec_res):
                raw = str(item[0]).strip() if item and len(item) >= 1 else ""
                try:
                    rec_score = float(item[1]) if item and len(item) >= 2 else 0.0
                except (TypeError, ValueError):
                    rec_score = 0.0
                qty = parse_quantity(raw)
                # 背包中展示的材料数量必然 >= 1；若为 <=0 或 rec 置信度过低则用 det+rec 复检该格
                if qty is None or qty <= 0 or rec_score < 0.65:
                    qty2, raw2 = self.read_quantity(images[idx])
                    if qty2 is not None and qty2 > 0:
                        qty, raw = qty2, raw2
                    elif qty is not None and qty <= 0:
                        qty = None
                out.append((qty, raw))
            return out

        # 兼容兜底：逐张关闭 det/cls
        for img in images:
            res, _ = self._engine(self._prep_rec_strip(img), use_det=False, use_cls=False, use_rec=True)
            raw = " ".join(str(x[0]).strip() for x in (res or []) if x)
            qty = parse_quantity(raw)
            if qty is None:
                qty, raw = self.read_quantity(img)
            out.append((qty, raw))
        return out

    @staticmethod
    def _prep_rec_strip(bgr: np.ndarray) -> np.ndarray:
        """格底数字条预处理：放大到适合 CRNN/SVTR 的高度（48px）以兼顾速度和单字精度。"""
        h, w = bgr.shape[:2]
        if h <= 0 or w <= 0:
            return bgr
        target_h = 48
        if h != target_h:
            scale = target_h / float(h)
            interp = cv2.INTER_AREA if h > target_h else cv2.INTER_CUBIC
            bgr = cv2.resize(bgr, (max(1, int(round(w * scale))), target_h), interpolation=interp)
        return bgr

    def read_credits(self, bgr: np.ndarray) -> Tuple[Optional[int], str]:
        """识别右上角信用点数量，返回 (解析后的整数或 None, 原始文本)。"""
        raw = self.read_text(bgr, joiner=" ")
        return parse_credits(raw), raw
