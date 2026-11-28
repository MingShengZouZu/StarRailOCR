"""背包「养成材料」页签自动扫描器（支持 --mode fast 整页极速模式 与 --mode click 逐格点击模式）。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

from .catalog import MaterialCatalog
from .config import GridLayout, RectNorm, RectPx, ScanConfig, cell_center_px, cell_count_px, cell_icon_px, norm_to_px
from .icon_matcher import IconMatcher
from .ocr_engine import OCREngine
from .window import AbortWatcher, GameWindow, is_admin


@dataclass
class ScanRecord:
    item_id: str
    name: str
    count: int
    match_score: float
    raw_name: str
    raw_count: str


@dataclass
class ScanResult:
    items: Dict[str, int] = field(default_factory=dict)
    records: List[ScanRecord] = field(default_factory=list)
    unmatched: List[str] = field(default_factory=list)
    pages_scanned: int = 0
    fallback_clicks: int = 0
    aborted: bool = False
    elapsed_seconds: float = 0.0


def image_mean_abs_diff(img_a: np.ndarray, img_b: np.ndarray) -> float:
    """计算两张同尺寸图像的灰度平均绝对差，用于检测滚动是否已到底部。"""
    if img_a.shape != img_b.shape:
        img_b = cv2.resize(img_b, (img_a.shape[1], img_a.shape[0]))
    ga = cv2.cvtColor(img_a, cv2.COLOR_BGR2GRAY) if img_a.ndim == 3 else img_a
    gb = cv2.cvtColor(img_b, cv2.COLOR_BGR2GRAY) if img_b.ndim == 3 else img_b
    return float(np.mean(np.abs(ga.astype(np.float32) - gb.astype(np.float32))))


def _crop(img: np.ndarray, rect: Tuple[int, int, int, int]) -> np.ndarray:
    x1, y1, x2, y2 = rect
    return img[y1:y2, x1:x2]



def _box_px(box: RectNorm, nx: float, ny: float, w: int, h: int) -> RectPx:
    dx1, dy1, dx2, dy2 = box
    return norm_to_px((nx + dx1, ny + dy1, nx + dx2, ny + dy2), w, h)


def detect_row_centers(frame: np.ndarray, grid: GridLayout) -> List[float]:
    """Detect the vertical phase of the card rows (handles non row-aligned scrolling).

    Returns normalized y centers of every row whose icon + count bar is fully visible.
    """
    h, w = frame.shape[:2]
    gx1, gy1, gx2, gy2 = norm_to_px(grid.grid_region, w, h)
    region = frame[gy1:gy2]
    bands = []
    for c in range(grid.cols):
        cx = (grid.first_col_x + c * grid.col_step) * w
        for off in (-0.024, 0.020):  # inner strips near both card edges (pure background)
            a = int(cx + off * w)
            bands.append(region[:, a : a + max(2, int(0.004 * w))])
    hsv = cv2.cvtColor(np.concatenate(bands, axis=1), cv2.COLOR_BGR2HSV)
    hh, ss, vv = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    card = (ss > 50) & (vv > 50) & (((hh >= 82) & (hh <= 150)) | ((hh >= 5) & (hh <= 35)))
    prof = card.mean(axis=1).astype(np.float32)

    # 用精确方波模板（彩色卡片区 +1，暗色数量条与行间距 -1）做相关，消除半行滚动平顶漂移
    step = grid.row_step * h
    base = grid.first_row_y * h
    dy1 = grid.cell_icon_box[1] * h
    dy2 = grid.cell_icon_box[3] * h
    ys_idx = np.arange(len(prof), dtype=np.float32) + gy1
    best_phi, best_sc = 0.0, -1e9
    for phi in np.arange(-step / 2, step / 2, max(1.0, h / 1080.0)):
        phase = (ys_idx - (base + phi)) % step
        phase = np.where(phase >= step / 2, phase - step, phase)
        tmpl = np.where((phase >= dy1) & (phase <= dy2), 1.0, -1.0)
        sc = float(np.dot(prof - 0.5, tmpl))
        if sc > best_sc:
            best_sc, best_phi = sc, float(phi)
    if float(prof.max()) < 0.3:  # 非可识别网格 -> 退回默认标定坐标
        return [grid.first_row_y + r * grid.row_step for r in range(grid.rows)]
    centers = []
    for k in range(-1, grid.rows + 2):
        cy = base + best_phi + k * step
        top = cy + grid.cell_icon_box[1] * h
        bottom = cy + grid.cell_count_box[3] * h
        if top >= gy1 - 2 and bottom <= min(h, gy2 + 2):
            centers.append(cy / h)
    return centers


class BagScanner:
    """自动扫描崩铁背包「养成材料」页签与右上角信用点。"""

    def __init__(
        self,
        config: ScanConfig,
        catalog: MaterialCatalog,
        ocr: Optional[OCREngine] = None,
        icon_matcher: Optional[IconMatcher] = None,
        on_log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.config = config
        self.catalog = catalog
        self.ocr = ocr or OCREngine()
        self.icon_matcher = icon_matcher
        self.on_log = on_log or print

    def _log(self, msg: str) -> None:
        self.on_log(msg)

    def _save_debug(self, name: str, img: np.ndarray) -> None:
        if not self.config.debug_dir:
            return
        d = Path(self.config.debug_dir)
        d.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(d / name), img)

    def _read_credits_from_frame(self, frame: np.ndarray, result: ScanResult) -> None:
        h, w = frame.shape[:2]
        credits_px = norm_to_px(self.config.rois.credits_roi, w, h)
        credits_img = _crop(frame, credits_px)
        self._save_debug("credits.png", credits_img)
        credits_val, credits_raw = self.ocr.read_credits(credits_img)
        if credits_val is not None:
            result.items["2"] = credits_val
            result.records.append(
                ScanRecord(
                    item_id="2",
                    name="信用点",
                    count=credits_val,
                    match_score=100.0,
                    raw_name="信用点",
                    raw_count=credits_raw,
                )
            )
            self._log(f"信用点: {credits_val:,} (OCR: {credits_raw!r})")
        else:
            self._log(f"[提示] 未能识别右上角信用点 (OCR: {credits_raw!r})")

    def scan_page_image_fast(
        self,
        frame: np.ndarray,
        include_credits: bool = True,
        known_ids: Optional[set[str]] = None,
    ) -> Tuple[ScanResult, List[Tuple[int, int, float]]]:
        """Zero-click whole-page recognition. Returns (ScanResult, rejected cells)."""
        if self.icon_matcher is None:
            raise RuntimeError("fast mode requires an IconMatcher")

        t0 = time.perf_counter()
        result = ScanResult(pages_scanned=1)
        h, w = frame.shape[:2]
        if include_credits:
            self._read_credits_from_frame(frame, result)

        grid = self.config.rois.grid
        row_ys = detect_row_centers(frame, grid)
        cells: List[Tuple[int, int, RectPx, RectPx]] = []
        for ri, ny in enumerate(row_ys):
            for c in range(grid.cols):
                nx = grid.first_col_x + c * grid.col_step
                cells.append((ri, c, _box_px(grid.cell_icon_box, nx, ny, w, h), _box_px(grid.cell_count_box, nx, ny, w, h)))

        hits = self.icon_matcher.match_cells_batch([_crop(frame, ib) for _, _, ib, _ in cells])

        # Greedy unique assignment: every item appears at most once per page, so a cell
        # that loses a duplicate conflict falls back to its next-best candidate.
        thr = self.config.icon_match_threshold
        rejected: List[Tuple[int, int, float]] = []
        order = sorted(
            [(hit, r, c, ib, cb) for (r, c, ib, cb), hit in zip(cells, hits) if hit is not None],
            key=lambda x: x[0].score,
            reverse=True,
        )
        used: set[str] = set()
        matched: List[Tuple[object, RectPx]] = []
        for hit, r, c, ib, cb in order:
            alts = hit.alts or ((hit.item, hit.score),)
            pick = None
            for idx, (item, sc) in enumerate(alts):
                next_sc = alts[idx + 1][1] if idx + 1 < len(alts) else 0.0
                gap = sc - next_sc
                if sc < thr and not (sc >= 0.50 and gap >= 0.08):
                    break
                if item.item_id not in used:
                    pick = (item, sc)
                    break
            if pick is None:
                rejected.append((r, c, hit.score))
                self._save_debug(f"reject_{r}_{c}_{hit.item.item_id}.png", _crop(frame, ib))
                continue
            used.add(pick[0].item_id)
            if pick[0].item_id != hit.item.item_id:
                hit = replace(hit, item=pick[0], score=pick[1])
            matched.append((hit, cb))

        to_ocr: List[Tuple[object, RectPx]] = []
        for hit, cb in matched:
            if known_ids and hit.item.item_id in known_ids:
                result.records.append(
                    ScanRecord(
                        item_id=hit.item.item_id,
                        name=hit.item.name,
                        count=0,
                        match_score=hit.score * 100.0,
                        raw_name="cached",
                        raw_count="cached",
                    )
                )
                continue
            to_ocr.append((hit, cb))

        qty_results = self.ocr.read_quantities_fast([_crop(frame, cb) for _, cb in to_ocr])
        for (hit, cb), (qty, raw_qty) in zip(to_ocr, qty_results):
            if qty is None:
                qty, raw_qty = self.ocr.read_quantity(_crop(frame, cb))
            if qty is None:
                continue
            item = hit.item
            if item.item_id in result.items:
                continue
            result.items[item.item_id] = qty
            result.records.append(
                ScanRecord(
                    item_id=item.item_id,
                    name=item.name,
                    count=qty,
                    match_score=hit.score * 100.0,
                    raw_name=f"icon({hit.ccoeff:.2f}/{hit.color_sim:.2f}/gap{hit.gap:.2f})",
                    raw_count=raw_qty,
                )
            )

        result.elapsed_seconds = time.perf_counter() - t0
        return result, rejected

    def scan(self, mode: str = "fast") -> ScanResult:
        """mode='fast' (default, zero click) or mode='click' (cell by cell)."""
        if mode == "click":
            return self.scan_click()
        return self.scan_fast()

    def scan_fast(self) -> ScanResult:
        """Zero-click scan: one frame per page -> icon match + batch number OCR -> scroll."""
        if self.icon_matcher is None:
            self.icon_matcher = IconMatcher.from_directory(self.catalog, self.config.icons_dir)

        t0 = time.perf_counter()
        result = ScanResult()

        with AbortWatcher(on_abort=lambda: self._log("[急停] 检测到退出键（F8/F12），正在立即中止...")) as watcher, GameWindow(
            self.config.window_titles
        ) as gw:
            rect = gw.find_and_focus()
            w, h = rect.width, rect.height
            self._log(
                f"[极速模式·零点击] 已锁定窗口: {rect.title} ({w}x{h})，"
                f"已加载 {len(self.icon_matcher.templates)} 个图标模板；按 F8 / F12 立即退出。"
            )
            if not is_admin():
                self._log("[警告] 当前非管理员权限，崩铁可能拦截自动滚轮！请以管理员身份运行 scan.bat。")

            grid = self.config.rois.grid
            grid_region_px = norm_to_px(grid.grid_region, w, h)
            scroll_anchor_x = (grid_region_px[0] + grid_region_px[2]) // 2
            scroll_anchor_y = (grid_region_px[1] + grid_region_px[3]) // 2
            # 空白停靠点（网格右下角之外），防止鼠标悬停高亮/遮挡格子图标或数量
            safe_mouse_x = int(w * 0.68)
            safe_mouse_y = int(h * 0.92)
            gw.move_to(safe_mouse_x, safe_mouse_y)
            if watcher.sleep(0.05):
                result.aborted = True
                return result

            for page in range(1, self.config.max_pages + 1):
                if watcher.aborted:
                    result.aborted = True
                    break

                result.pages_scanned = page
                frame = gw.capture_full()
                before_grid = _crop(frame, grid_region_px)

                page_res, rejected = self.scan_page_image_fast(
                    frame, include_credits=(page == 1), known_ids=set(result.items.keys())
                )
                page_new = 0
                overlap = 0
                for rec in page_res.records:
                    if rec.item_id in result.items:
                        overlap += 1
                        continue
                    result.items[rec.item_id] = rec.count
                    result.records.append(rec)
                    if rec.item_id != "2":
                        page_new += 1

                msg = (
                    f"第 {page} 页完成（{page_res.elapsed_seconds:.2f}s），新增 {page_new} 种，"
                    f"累计 {len(result.items)} 种"
                )
                if rejected:
                    msg += f"；低分跳过 {len(rejected)} 格 {[(r, c, round(s, 2)) for r, c, s in rejected]}"
                self._log(msg + "。")
                if page > 1 and page_new > 0 and overlap == 0:
                    self._log("[提示] 本页与上一页无重叠，可能滚动过多漏行，可调小 config 中 scroll_notches。")

                if watcher.aborted:
                    result.aborted = True
                    break

                gw.scroll(scroll_anchor_x, scroll_anchor_y, self.config.scroll_notches, abort_event=watcher.event)
                gw.move_to(safe_mouse_x, safe_mouse_y)
                if watcher.sleep(self.config.scroll_delay):
                    result.aborted = True
                    break
                after_grid = gw.capture_region(grid_region_px)
                diff = image_mean_abs_diff(before_grid, after_grid)
                if diff < self.config.scroll_end_diff_threshold:
                    if page == 1 and not is_admin():
                        self._log("[提示] 第 1 页滚轮未生效（被系统权限拦截），请右键以管理员身份运行 scan.bat！")
                    else:
                        self._log(f"网格画面变化 {diff:.2f} < {self.config.scroll_end_diff_threshold}，已到达背包底部。")
                    break

        result.elapsed_seconds = time.perf_counter() - t0
        return result

    def scan_click(self) -> ScanResult:
        """传统逐格点击模式：不依赖图标库，逐格点击读取右侧名称与数量。"""
        t0 = time.perf_counter()
        result = ScanResult()

        with AbortWatcher(on_abort=lambda: self._log("[急停] 检测到退出键（F8/F12），正在立即中止...")) as watcher, GameWindow(
            self.config.window_titles
        ) as gw:
            rect = gw.find_and_focus()
            w, h = rect.width, rect.height
            self._log(
                f"[逐格模式] 已锁定窗口: {rect.title} ({w}x{h}, 比例 {rect.aspect_ratio:.3f})；"
                "点按 F8 / F12 立即退出。"
            )
            if not is_admin():
                self._log("[警告] 当前非管理员权限，崩铁可能拦截自动点击/滚轮！请以管理员身份运行 scan_click.bat。")
            if abs(rect.aspect_ratio - (16 / 9)) > 0.03:
                self._log(
                    f"[警告] 当前窗口宽高比 {rect.aspect_ratio:.3f} 非标准 16:9，建议调整为 16:9 分辨率。"
                )

            # 1. 读取右上角信用点（id = "2"）
            credits_px = norm_to_px(self.config.rois.credits_roi, w, h)
            credits_img = gw.capture_region(credits_px)
            self._save_debug("credits.png", credits_img)
            credits_val, credits_raw = self.ocr.read_credits(credits_img)
            if credits_val is not None:
                result.items["2"] = credits_val
                result.records.append(
                    ScanRecord(
                        item_id="2",
                        name="信用点",
                        count=credits_val,
                        match_score=100.0,
                        raw_name="信用点",
                        raw_count=credits_raw,
                    )
                )
                self._log(f"信用点: {credits_val:,} (OCR: {credits_raw!r})")
            else:
                self._log(f"[提示] 未能识别右上角信用点 (OCR: {credits_raw!r})")

            # 2. 逐页逐格扫描左侧网格 + 右侧详情栏
            grid = self.config.rois.grid
            grid_region_px = norm_to_px(grid.grid_region, w, h)
            name_roi_px = norm_to_px(self.config.rois.detail_name_roi, w, h)
            count_roi_px = norm_to_px(self.config.rois.detail_count_roi, w, h)
            scroll_anchor_x = (grid_region_px[0] + grid_region_px[2]) // 2
            scroll_anchor_y = (grid_region_px[1] + grid_region_px[3]) // 2

            consecutive_empty = 0

            for page in range(1, self.config.max_pages + 1):
                if watcher.aborted:
                    result.aborted = True
                    break

                result.pages_scanned = page
                before_grid = gw.capture_region(grid_region_px)
                page_new_count = 0

                for r in range(grid.rows):
                    for c in range(grid.cols):
                        if watcher.aborted:
                            result.aborted = True
                            break

                        cx, cy = cell_center_px(grid, r, c, w, h)
                        gw.click(cx, cy)
                        if watcher.sleep(self.config.click_delay):
                            result.aborted = True
                            break

                        name_img = gw.capture_region(name_roi_px)
                        raw_name = self.ocr.read_text(name_img, joiner="")
                        match = self.catalog.match(raw_name, min_score=self.config.fuzzy_min_score)

                        if match is None:
                            consecutive_empty += 1
                            if raw_name.strip():
                                result.unmatched.append(raw_name.strip())
                                self._save_debug(f"unmatched_p{page}_r{r}_c{c}.png", name_img)
                            if consecutive_empty >= self.config.consecutive_empty_limit:
                                self._log(f"连续 {consecutive_empty} 格无匹配养成材料，提前结束本页后续扫描。")
                                break
                            continue

                        consecutive_empty = 0

                        count_img = gw.capture_region(count_roi_px)
                        qty, raw_qty = self.ocr.read_quantity(count_img)
                        if qty is None:
                            cell_box = cell_count_px(grid, r, c, w, h)
                            cell_img = gw.capture_region(cell_box)
                            qty, raw_qty = self.ocr.read_quantity(cell_img)

                        if qty is None:
                            self._log(
                                f"  [跳过] {match.item.name}({match.item.item_id}) 数量解析失败 (OCR: {raw_qty!r})"
                            )
                            continue

                        is_new = match.item.item_id not in result.items
                        result.items[match.item.item_id] = qty
                        if is_new:
                            page_new_count += 1
                            result.records.append(
                                ScanRecord(
                                    item_id=match.item.item_id,
                                    name=match.item.name,
                                    count=qty,
                                    match_score=match.score,
                                    raw_name=raw_name,
                                    raw_count=raw_qty,
                                )
                            )
                            self._log(
                                f"  + {match.item.name} [{match.item.item_id}] = {qty} "
                                f"(匹配 {match.score:.0f}%)"
                            )

                    if result.aborted or watcher.aborted or consecutive_empty >= self.config.consecutive_empty_limit:
                        break

                if result.aborted or watcher.aborted:
                    result.aborted = True
                    break

                self._log(f"第 {page} 页扫描完成，新增 {page_new_count} 种材料（累计 {len(result.items)} 种）。")

                if consecutive_empty >= self.config.consecutive_empty_limit:
                    break

                gw.scroll(scroll_anchor_x, scroll_anchor_y, self.config.scroll_notches, abort_event=watcher.event)
                if watcher.sleep(self.config.scroll_delay):
                    result.aborted = True
                    break
                after_grid = gw.capture_region(grid_region_px)
                diff = image_mean_abs_diff(before_grid, after_grid)
                if diff < self.config.scroll_end_diff_threshold:
                    if page == 1 and not is_admin():
                        self._log("[提示] 第 1 页滚轮未生效（被系统权限拦截），请右键以管理员身份运行 scan_click.bat！")
                    else:
                        self._log(f"网格画面变化 {diff:.2f} < {self.config.scroll_end_diff_threshold}，已到达背包底部。")
                    break

        result.elapsed_seconds = time.perf_counter() - t0
        return result
