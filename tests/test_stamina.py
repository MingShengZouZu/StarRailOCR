"""体力独立扫描脚本 (step2b_scan_stamina.py) 单元测试。"""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STEP2B_PATH = ROOT / "scripts" / "step2b_scan_stamina.py"

spec = importlib.util.spec_from_file_location("step2b_scan_stamina", STEP2B_PATH)
assert spec and spec.loader
step2b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(step2b)


def test_parse_power_fraction():
    assert step2b.parse_power_fraction("300/300") == (300, 300)
    assert step2b.parse_power_fraction("125 / 300") == (125, 300)
    assert step2b.parse_power_fraction("3OO/3OO") == (300, 300)
    assert step2b.parse_power_fraction("420/300") == (420, 300)
    assert step2b.parse_power_fraction("无数字") == (None, None)


def test_build_stamina_payload():
    p = step2b.build_stamina_payload(power=300, power_max=300, reserved_power=645, fuel=41, stellar_jade=154)
    assert p["power"] == 300
    assert p["powerMax"] == 300
    assert p["reservedPower"] == 645
    assert p["fuel"] == 41
    assert p["stellarJade"] == 154
    assert p["totalAvailablePower"] == 300 + 645 + 41 * 60


def test_scan_stamina_live_window_api(monkeypatch):
    """用严格模拟 GameWindow 接口验证 scan_stamina_live 的全部调用签名。"""
    import numpy as np
    from starrail_ocr.config import ScanConfig
    from starrail_ocr.window import WindowRect

    class DummyWin:
        def __init__(self):
            self.rect = WindowRect(hwnd=1, title="崩坏：星穹铁道", left=0, top=0, width=1920, height=1080)
            self.actions = []
            self.state = "bag"

        def find_and_focus(self):
            self.actions.append(("focus",))
            return self.rect

        def capture_full(self):
            # 返回标记图（颜色编码当前状态）
            val = {"bag": 0, "map": 1, "popup": 2}[self.state]
            return np.full((108, 192, 3), val, dtype=np.uint8)

        def press_key(self, scan_code: int, hold: float = 0.04):
            self.actions.append(("key", scan_code))
            if scan_code == step2b.SC_M:
                self.state = "map"
            elif scan_code == step2b.SC_ESC:
                self.state = "map" if self.state == "popup" else "world"

        def click(self, client_x: int, client_y: int, hold: float = 0.02):
            self.actions.append(("click", client_x, client_y))
            self.state = "popup"

        def close(self):
            pass

    monkeypatch.setattr(step2b, "_sleep_abortable", lambda s, a: None)
    monkeypatch.setattr(
        step2b,
        "parse_map_frame",
        lambda ocr, img: {
            "isMap": int(img[0, 0, 0]) == 1,
            "power": 300,
            "powerMax": 300,
            "reservedPower": 644,
        },
    )
    monkeypatch.setattr(
        step2b,
        "parse_popup_frame",
        lambda ocr, img, map_reserved_hint=None: {
            "isPopup": int(img[0, 0, 0]) == 2,
            "cardCount": 3,
            "power": 300,
            "powerMax": 300,
            "reservedPower": 645,
            "fuel": 41,
            "stellarJade": 154,
        },
    )

    win = DummyWin()
    res = step2b.scan_stamina_live(ScanConfig(), ocr=None, win=win)
    assert res["power"] == 300
    assert res["reservedPower"] == 645
    assert res["fuel"] == 41
    assert res["totalAvailablePower"] == 300 + 645 + 41 * 60
    # 确认按顺序：Esc(退背包) -> M(开地图) -> Click(+) -> Esc(关弹窗) -> Esc(关地图)
    keys_and_clicks = [a[0] for a in win.actions if a[0] in ("key", "click")]
    assert keys_and_clicks == ["key", "key", "click", "key", "key"]
