"""材料词典加载与模糊匹配（对齐 StarRail-MagicData 的 items.json ID 体系）。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from rapidfuzz import fuzz, process

from .hub_core import get_shared_data_json
from .ocr_engine import clean_item_name

DEFAULT_CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "items_catalog.json"


@dataclass(frozen=True)
class CatalogItem:
    item_id: str
    name: str
    rarity: int = 1
    kind: str = ""
    sub_type: str = ""


@dataclass(frozen=True)
class ItemMatch:
    item: CatalogItem
    score: float
    raw_text: str


class MaterialCatalog:
    """加载崩铁养成材料字典，支持从 StarRail-MagicData/web/data.json 或内置词典加载。"""

    def __init__(self, items: Dict[str, CatalogItem]) -> None:
        self.items: Dict[str, CatalogItem] = items
        self._name_to_id: Dict[str, str] = {}
        self._choices: List[str] = []
        for item_id, item in items.items():
            norm = clean_item_name(item.name)
            if norm and norm not in self._name_to_id:
                self._name_to_id[norm] = item_id
                self._choices.append(norm)

    @classmethod
    def load(
        cls,
        magicdata_data_json: str | Path | None = None,
        fallback_catalog: str | Path = DEFAULT_CATALOG_PATH,
    ) -> "MaterialCatalog":
        """优先加载 StarRail-MagicData 的 web/data.json（保持最新），否则使用内置词典。"""
        merged: Dict[str, CatalogItem] = {}

        # 先加载内置兜底词典（包含信用点 2 及遗器经验 231-235）
        fb = Path(fallback_catalog)
        if fb.is_file():
            raw_fb = json.loads(fb.read_text(encoding="utf-8"))
            for item_id, info in raw_fb.items():
                if isinstance(info, dict) and info.get("name"):
                    merged[str(item_id)] = CatalogItem(
                        item_id=str(item_id),
                        name=str(info["name"]),
                        rarity=int(info.get("rarity", 1)),
                        kind=str(info.get("kind", "")),
                        sub_type=str(info.get("subType", info.get("sub_type", ""))),
                    )

        # 若未显式指定 data.json，优先探测 StarRailHub 共享目录 <dataRoot>/data/data.json
        if not magicdata_data_json:
            shared = get_shared_data_json()
            if shared is not None:
                magicdata_data_json = shared

        # 若指定或探测到 StarRail-MagicData 的 data.json，则覆盖/增量合并
        if magicdata_data_json:
            p = Path(magicdata_data_json)
            if p.is_file():
                data = json.loads(p.read_text(encoding="utf-8"))
                items_dict = data.get("items", data) if isinstance(data, dict) else {}
                for item_id, info in items_dict.items():
                    if isinstance(info, dict) and info.get("name"):
                        merged[str(item_id)] = CatalogItem(
                            item_id=str(item_id),
                            name=str(info["name"]),
                            rarity=int(info.get("rarity", 1)),
                            kind=str(info.get("kind", "")),
                            sub_type=str(info.get("subType", info.get("sub_type", ""))),
                        )

        if not merged:
            raise FileNotFoundError(
                f"未找到可用材料词典（已尝试 {magicdata_data_json} 和 {fallback_catalog}）"
            )
        return cls(merged)

    def match(self, ocr_text: str, min_score: float = 72.0) -> Optional[ItemMatch]:
        """将 OCR 识别到的材料名映射到精确的 CatalogItem。"""
        query = clean_item_name(ocr_text)
        if not query or len(query) < 2:
            return None

        # 1. 精确命中
        if query in self._name_to_id:
            item = self.items[self._name_to_id[query]]
            return ItemMatch(item=item, score=100.0, raw_text=ocr_text)

        # 2. 包含命中（处理 OCR 在名称后误带了多余字符，如「漫游指南角色经验材料」）
        for name, item_id in self._name_to_id.items():
            if len(name) >= 2 and name in query:
                return ItemMatch(item=self.items[item_id], score=95.0, raw_text=ocr_text)

        # 3. rapidfuzz 模糊匹配
        hit = process.extractOne(query, self._choices, scorer=fuzz.WRatio)
        if hit is None:
            return None
        best_name, score, _ = hit
        if score < min_score:
            return None
        item = self.items[self._name_to_id[best_name]]
        return ItemMatch(item=item, score=float(score), raw_text=ocr_text)
