"""StarRailHub 轻 Core 与同步客户端单元测试。"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from starrail_ocr import hub_core
from starrail_ocr.catalog import MaterialCatalog
from starrail_ocr.sync_client import build_inventory_payload, resolve_push_targets


def test_hub_env_and_shared_inventory_rev(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    hub_root = tmp_path / "StarRailHubData"
    monkeypatch.setenv("STARRAIL_HUB_HOME", str(hub_root))

    assert hub_core.get_data_root() == str(hub_root.resolve())
    assert not hub_core.needs_bootstrap()

    # 首次写入：rev 应为 1，同时包含双键名体力字段
    p1 = hub_core.write_shared_inventory(
        items={"2": 123456, "110111": 45},
        stamina={"power": 240, "powerMax": 300, "reservedPower": 600, "fuel": 10},
    )
    assert p1 is not None
    assert p1["schema"] == "starrail-inventory-v1"
    assert p1["rev"] == 1
    assert p1["items"] == {"2": 123456, "110111": 45}
    assert p1["stamina"]["power"] == 240
    assert p1["stamina"]["current"] == 240
    assert p1["stamina"]["powerMax"] == 300
    assert p1["stamina"]["max"] == 300
    assert p1["stamina"]["reservedPower"] == 600
    assert p1["stamina"]["reserve"] == 600
    assert p1["stamina"]["fuelPowerValue"] == 600
    assert p1["stamina"]["totalAvailablePower"] == 1440

    # 仅更新体力：保留 items，rev 递增至 2
    p2 = hub_core.write_shared_inventory(
        items=None,
        stamina={"power": 180, "powerMax": 300, "reservedPower": 650, "fuel": 10},
    )
    assert p2 is not None
    assert p2["rev"] == 2
    assert p2["items"] == {"2": 123456, "110111": 45}
    assert p2["stamina"]["current"] == 180

    # 从磁盘读回校验
    loaded = hub_core.read_shared_inventory()
    assert loaded is not None
    assert loaded["rev"] == 2


def test_services_discovery_and_push_targets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    hub_root = tmp_path / "HubRoot"
    monkeypatch.setenv("STARRAIL_HUB_HOME", str(hub_root))
    hub_core.ensure_layout(str(hub_root))

    # 注册当前存活 PID 的 magicdata 与一个死 PID 的 calc
    assert hub_core.register_service("magicdata", "http://127.0.0.1:8731/", version="1.4.0", pid=os.getpid())
    assert hub_core.register_service("calc", "http://127.0.0.1:8732", version="1.3.0", pid=99999999)

    live = hub_core.discover_services()
    assert "magicdata" in live
    assert live["magicdata"]["url"] == "http://127.0.0.1:8731"
    assert "calc" not in live

    targets = resolve_push_targets()
    assert targets == [("magicdata", "http://127.0.0.1:8731")]

    # 注销后回退默认地址
    assert hub_core.unregister_service("magicdata", pid=os.getpid())
    assert hub_core.discover_services() == {}
    assert resolve_push_targets() == [("magicdata", "http://127.0.0.1:8731")]


def test_catalog_auto_reads_shared_data_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    hub_root = tmp_path / "HubCatalog"
    monkeypatch.setenv("STARRAIL_HUB_HOME", str(hub_root))
    data_file = hub_root / "data" / "data.json"
    data_file.parent.mkdir(parents=True, exist_ok=True)
    data_file.write_text(
        json.dumps({"items": {"999999": {"name": "星穹测试材料", "rarity": 5}}}, ensure_ascii=False),
        encoding="utf-8",
    )

    cat = MaterialCatalog.load()
    assert "999999" in cat.items
    assert cat.items["999999"].name == "星穹测试材料"


def test_build_inventory_payload_dual_stamina_keys() -> None:
    payload = build_inventory_payload(
        {"2": 100},
        stamina={"power": 120, "powerMax": 300, "reservedPower": 50},
    )
    assert payload["stamina"]["current"] == 120
    assert payload["stamina"]["max"] == 300
    assert payload["stamina"]["reserve"] == 50
    assert payload["stamina"]["power"] == 120
