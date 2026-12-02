import json
from unittest.mock import MagicMock, patch

from starrail_ocr.sync_client import push_to_magicdata, save_inventory


def test_save_and_push_inventory(tmp_path):
    items = {"2": 123456, "213": 50, "241": 8}
    out = save_inventory(items, tmp_path / "inventory.json")
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["schema"] == "starrail-magicdata-inventory-v1"
    assert saved["items"] == items
    assert saved["count"] == 3

    captured = {}

    class _FakeResp:
        status = 200

        def read(self):
            return b'{"ok": true, "saved": 3}'

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _fake_open(self_opener, req, timeout=5.0):
        captured["url"] = req.full_url
        captured["method"] = req.get_method()
        captured["headers"] = dict(req.header_items())
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return _FakeResp()

    with patch("urllib.request.OpenerDirector.open", new=_fake_open):
        ok, msg = push_to_magicdata(items, base_url="http://127.0.0.1:8731")

    assert ok is True, msg
    assert captured["url"] == "http://127.0.0.1:8731/api/inventory"
    assert captured["method"] == "POST"
    assert captured["headers"].get("X-sr-request") == "1"
    assert captured["body"]["items"] == items
