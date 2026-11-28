"""StarRailOCR: 《崩坏：星穹铁道》背包材料识别与 StarRail-MagicData 回填工具。"""

from .api import scan_and_sync, scan_bag

__version__ = "0.2.0"
__all__ = ["__version__", "scan_bag", "scan_and_sync"]
