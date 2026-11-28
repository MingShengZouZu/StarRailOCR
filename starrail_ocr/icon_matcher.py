"""Rarity-aware dense Masked-NCC icon matcher (zero click, whole page in one batch).

Pipeline per cell:
  1. Detect rarity from the card background hue (2/3/4/5 star cards have very
     distinct hues), and only compare against templates of the same rarity.
  2. Dense search over 4 scales x (step-2 px) positions with grayscale masked NCC,
     vectorised as BLAS matrix products.
  3. Re-rank top candidates with colour masked NCC at their best location and
     report Top-1 / Top-2 gap as a confidence margin.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from .catalog import CatalogItem, MaterialCatalog

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOCAL_ICONS_DIR = PROJECT_ROOT / "data" / "icons"

CELL_SIZE = 64
# In-game icons are always centred at a fixed point of the card; only their apparent
# scale differs per item (different PNG padding). Search all scales, +-RADIUS px.
SCALES = tuple(range(32, 60, 2))  # per-item padding differs: 0.5x..0.9x of the box
CENTER = (0.508, 0.528)  # (x, y) as fraction of CELL_SIZE
RADIUS = 5


@dataclass(frozen=True)
class IconMatchResult:
    item: CatalogItem
    score: float
    ccoeff: float
    color_sim: float
    gap: float = 0.0
    rarity: Optional[int] = None
    alts: Tuple[Tuple[CatalogItem, float], ...] = ()  # ranked candidates incl. top-1


def detect_rarity(crop: np.ndarray) -> Optional[int]:
    """Detect card rarity from the left/right background strips of the icon box."""
    if crop is None or crop.size == 0:
        return None
    h, w = crop.shape[:2]
    bw = max(2, w // 10)
    y1, y2 = int(h * 0.55), int(h * 0.80)
    if y2 <= y1:
        return None
    strip = np.concatenate([crop[y1:y2, :bw].reshape(-1, 3), crop[y1:y2, -bw:].reshape(-1, 3)])
    med = np.median(strip, axis=0).astype(np.uint8)
    hh, ss, vv = cv2.cvtColor(med.reshape(1, 1, 3), cv2.COLOR_BGR2HSV)[0, 0]
    if ss < 50 or vv < 50:
        return None
    if 120 <= hh <= 150:
        return 4
    if 103 <= hh < 120:
        return 3
    if 82 <= hh < 103:
        return 2
    if 5 <= hh <= 35:
        return 5
    return None


def _has_icons(d: Path) -> bool:
    try:
        return d.is_dir() and (any(d.glob("213.*")) or len(list(d.glob("*.png"))) >= 10)
    except OSError:
        return False


def discover_icons_dir(explicit_dir: str | Path | None = None) -> Optional[Path]:
    """Find the local icon folder: explicit > env > data/icons > sibling StarRail-MagicData."""
    candidates: List[Path] = []
    for raw in (explicit_dir, os.environ.get("STARRAIL_ICONS_DIR")):
        if raw:
            p = Path(raw)
            candidates += [p, p / "web" / "assets" / "icon" / "item", p / "assets" / "icon" / "item", p / "icon" / "item"]
    candidates.append(LOCAL_ICONS_DIR)
    for base in (PROJECT_ROOT.parent, PROJECT_ROOT.parent.parent):
        try:
            children = list(base.iterdir())
        except OSError:
            continue
        for child in children:
            try:
                if child.is_dir():
                    candidates += [child / "web" / "assets" / "icon" / "item", child / "assets" / "icon" / "item"]
            except OSError:
                continue
    for cand in candidates:
        if _has_icons(cand):
            return cand
    return None


def ensure_local_icons(src: Path) -> None:
    """Cache icons into data/icons so later runs (incl. elevated) never depend on sibling paths."""
    try:
        if src.resolve() == LOCAL_ICONS_DIR.resolve():
            return
        files = list(src.glob("*.png"))
        if len(files) < 100:  # only cache a real full icon folder (never test fixtures)
            return
        LOCAL_ICONS_DIR.mkdir(parents=True, exist_ok=True)
        for f in files:
            dst = LOCAL_ICONS_DIR / f.name
            if not dst.exists():
                shutil.copyfile(f, dst)
    except OSError:
        pass


@dataclass
class _Bank:
    gray_hat: np.ndarray  # (K, s*s)
    mask: np.ndarray  # (K, s*s)
    cnt: np.ndarray  # (K,)
    color_hat: np.ndarray  # (K, s*s*3)
    mask3: np.ndarray  # (K, s*s*3)


def _prep(vec: np.ndarray, m: np.ndarray) -> Optional[np.ndarray]:
    cnt = m.sum()
    mean = (vec * m).sum() / cnt
    c = (vec - mean) * m
    n = float(np.linalg.norm(c))
    return None if n < 1e-5 else c / n


class IconMatcher:
    def __init__(self, items: Sequence[CatalogItem], banks: Dict[int, _Bank]) -> None:
        self.items: List[CatalogItem] = list(items)
        self.templates = self.items
        self.banks = banks
        self.rarities = np.array([int(getattr(it, "rarity", 0) or 0) for it in self.items])

    @classmethod
    def from_directory(cls, catalog: MaterialCatalog, icons_dir: str | Path | None = None, **_: object) -> "IconMatcher":
        resolved = discover_icons_dir(icons_dir)
        if resolved is None:
            raise FileNotFoundError(
                "Icon folder not found. Pass --icons-dir <StarRail-MagicData>/web/assets/icon/item "
                "or copy the PNGs into data/icons."
            )
        ensure_local_icons(resolved)

        items: List[CatalogItem] = []
        per_scale: Dict[int, List[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]] = {s: [] for s in SCALES}
        for item_id, item in catalog.items.items():
            if item_id == "2":
                continue
            f = resolved / f"{item_id}.png"
            if not f.is_file():
                continue
            rgba = cv2.imdecode(np.fromfile(str(f), dtype=np.uint8), cv2.IMREAD_UNCHANGED)
            if rgba is None or rgba.ndim != 3 or rgba.shape[2] != 4:
                continue
            entries = []
            for s in SCALES:
                r = cv2.resize(rgba, (s, s), interpolation=cv2.INTER_AREA)
                m = (r[:, :, 3] > 110).astype(np.float32)
                if m.sum() < 30:
                    break
                bgr = r[:, :, :3].astype(np.float32)
                gray = cv2.cvtColor(r[:, :, :3], cv2.COLOR_BGR2GRAY).astype(np.float32)
                g_hat = _prep(gray.reshape(-1), m.reshape(-1))
                m3 = np.repeat(m[:, :, None], 3, axis=2).reshape(-1)
                c_hat = _prep(bgr.reshape(-1), m3)
                if g_hat is None or c_hat is None:
                    break
                entries.append((g_hat, m.reshape(-1), c_hat, m3))
            if len(entries) != len(SCALES):
                continue
            items.append(item)
            for s, e in zip(SCALES, entries):
                per_scale[s].append(e)

        if not items:
            raise RuntimeError(f"No usable icons loaded from {resolved}")
        banks = {}
        for s, lst in per_scale.items():
            g, m, c, m3 = (np.ascontiguousarray(np.stack(x), dtype=np.float32) for x in zip(*lst))
            banks[s] = _Bank(gray_hat=g, mask=m, cnt=m.sum(axis=1), color_hat=c, mask3=m3)
        obj = cls(items, banks)
        obj.icons_dir = resolved
        return obj

    # ------------------------------------------------------------------
    def _match_group(self, grays: np.ndarray, colors: np.ndarray, tids: np.ndarray) -> list:
        """grays (n,S,S) colors (n,S,S,3) -> per cell (tid, score, gray_ncc, color_ncc, gap)."""
        n = grays.shape[0]
        k = len(tids)
        best = np.full((n, k), -2.0, dtype=np.float32)
        best_loc = np.zeros((n, k, 3), dtype=np.int32)  # scale, y, x
        for s in SCALES:
            bank = self.banks[s]
            T = bank.gray_hat[tids]
            M = bank.mask[tids]
            cnt = bank.cnt[tids]
            x0 = int(round(CENTER[0] * CELL_SIZE - s / 2))
            y0 = int(round(CENTER[1] * CELL_SIZE - s / 2))
            xl, xh = max(0, x0 - RADIUS), min(CELL_SIZE - s, x0 + RADIUS)
            yl, yh = max(0, y0 - RADIUS), min(CELL_SIZE - s, y0 + RADIUS)
            win = sliding_window_view(grays, (s, s), axis=(1, 2))[:, yl : yh + 1, xl : xh + 1]
            py, px = win.shape[1], win.shape[2]
            X = np.ascontiguousarray(win.reshape(n * py * px, s * s))
            dot = X @ T.T
            sx = X @ M.T
            sx2 = (X * X) @ M.T
            var = np.maximum(sx2 - sx * sx / cnt[None, :], 1e-3 * cnt[None, :])
            ncc = (dot / np.sqrt(var)).reshape(n, py * px, k)
            pos = ncc.argmax(axis=1)  # (n,k)
            val = np.take_along_axis(ncc, pos[:, None, :], axis=1)[:, 0, :]
            upd = val > best
            best = np.where(upd, val, best)
            best_loc[..., 0] = np.where(upd, s, best_loc[..., 0])
            best_loc[..., 1] = np.where(upd, yl + pos // px, best_loc[..., 1])
            best_loc[..., 2] = np.where(upd, xl + pos % px, best_loc[..., 2])

        out = []
        top_k = min(6, k)
        for i in range(n):
            cand = np.argpartition(best[i], -top_k)[-top_k:]
            scored = []
            for j in cand:
                s, y, x = (int(v) for v in best_loc[i, j])
                bank = self.banks[s]
                tid = int(tids[j])
                patch = colors[i, y : y + s, x : x + s].reshape(-1)
                m3 = bank.mask3[tid]
                mean = (patch * m3).sum() / m3.sum()
                pc = (patch - mean) * m3
                nrm = float(np.linalg.norm(pc))
                cn = float(pc @ bank.color_hat[tid]) / nrm if nrm > 1e-5 else 0.0
                g = float(best[i, j])
                scored.append((0.55 * g + 0.45 * cn, g, cn, tid))
            scored.sort(reverse=True)
            t1 = scored[0]
            gap = t1[0] - (scored[1][0] if len(scored) > 1 else 0.0)
            out.append((t1[3], t1[0], t1[1], t1[2], gap, tuple((self.items[x[3]], x[0]) for x in scored)))
        return out

    def match_cells_batch(self, cell_images: Sequence[np.ndarray]) -> List[Optional[IconMatchResult]]:
        results: List[Optional[IconMatchResult]] = [None] * len(cell_images)
        groups: Dict[Optional[int], List[int]] = {}
        grays: Dict[int, np.ndarray] = {}
        colors: Dict[int, np.ndarray] = {}
        rar: Dict[int, Optional[int]] = {}
        for idx, img in enumerate(cell_images):
            if img is None or img.size == 0 or float(img.std()) < 10.0:
                continue
            r = detect_rarity(img)
            if r is None:
                continue  # not a material card (empty slot / non-card area)
            c = cv2.resize(img, (CELL_SIZE, CELL_SIZE), interpolation=cv2.INTER_AREA)
            colors[idx] = c.astype(np.float32)
            grays[idx] = cv2.cvtColor(c, cv2.COLOR_BGR2GRAY).astype(np.float32)
            rar[idx] = r
            groups.setdefault(r, []).append(idx)

        all_tids = np.arange(len(self.items))
        for r, idxs in groups.items():
            tids = all_tids[self.rarities == r] if r is not None else all_tids
            if len(tids) == 0:
                continue
            g = np.stack([grays[i] for i in idxs])
            c = np.stack([colors[i] for i in idxs])
            for i, (tid, score, gn, cn, gap, alts) in zip(idxs, self._match_group(g, c, tids)):
                results[i] = IconMatchResult(self.items[tid], score, gn, cn, gap, rar[i], alts)
        return results

    def match_cell(self, cell_bgr: np.ndarray) -> Optional[IconMatchResult]:
        return self.match_cells_batch([cell_bgr])[0]
