"""StarRail-OCR 桌面引导服务接口与控制器单元测试（纯内存，无套接字依赖）。"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Tuple

import pytest

import ocr_app


def _dispatch(
    handler_cls,
    method: str,
    path: str,
    body: bytes = b"",
    extra_headers: dict | None = None,
) -> Tuple[int, dict, bytes]:
    """直接驱动 BaseHTTPRequestHandler 处理单次 HTTP 请求，无需绑定本地端口。"""
    hdrs = {"Host": "127.0.0.1:8733", "Content-Length": str(len(body))}
    if method in ("POST", "PUT", "DELETE"):
        hdrs["Content-Type"] = "application/json; charset=utf-8"
    if extra_headers:
        hdrs.update(extra_headers)
    hdr_block = "".join(f"{k}: {v}\r\n" for k, v in hdrs.items())
    raw_req = f"{method} {path} HTTP/1.1\r\n{hdr_block}\r\n".encode("utf-8") + body

    wfile = io.BytesIO()

    class _FakeSocket:
        def makefile(self, mode: str, *_args, **_kwargs):
            if "r" in mode:
                return io.BytesIO(raw_req)
            return wfile

        def sendall(self, data: bytes) -> None:
            wfile.write(data)

    handler_cls(_FakeSocket(), ("127.0.0.1", 0), None)
    resp_bytes = wfile.getvalue()
    head, _, payload = resp_bytes.partition(b"\r\n\r\n")
    lines = head.decode("utf-8", errors="replace").split("\r\n")
    status = int(lines[0].split(" ")[1])
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    return status, headers, payload


def test_ocr_app_http_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    hub_root = tmp_path / "HubUI"
    monkeypatch.setenv("STARRAIL_HUB_HOME", str(hub_root))

    out_dir = tmp_path / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "inventory.json").write_text(
        json.dumps({"updatedAt": "2026-12-01T18:00:00+08:00", "items": {"2": 500000, "110111": 12}}),
        encoding="utf-8",
    )
    (out_dir / "stamina.json").write_text(
        json.dumps({"power": 200, "powerMax": 300, "reservedPower": 400, "fuel": 5, "totalAvailablePower": 900}),
        encoding="utf-8",
    )

    controller = ocr_app.ScanController(root_dir=tmp_path)
    handler_cls = ocr_app.make_handler(controller, web_dir=ocr_app.WEB_DIR)

    # 1. 静态首页
    code, headers, body = _dispatch(handler_cls, "GET", "/")
    html = body.decode("utf-8")
    assert code == 200
    assert "text/html" in headers.get("content-type", "")
    assert "StarRailOCR" in html
    assert "一键开始扫描" in html

    # 2. 静态 CSS / JS / SVG
    for asset, mime_part in [("/style.css", "text/css"), ("/app.js", "javascript"), ("/assets/app.svg", "svg")]:
        c, h, b = _dispatch(handler_cls, "GET", asset)
        assert c == 200
        assert mime_part in h.get("content-type", "")
        assert len(b) > 0

    # 3. 状态接口（§4.4 须含 ok 与 version）
    code, _, body = _dispatch(handler_cls, "GET", "/api/status")
    assert code == 200
    st = json.loads(body.decode("utf-8"))
    assert st["ok"] is True
    assert st["app"] == "ocr"
    assert st["hub"]["configured"] is True
    assert "core" in st["hub"]
    assert st["lastSummary"]["inventory"]["count"] == 2
    assert st["lastSummary"]["inventory"]["credits"] == 500000
    assert st["lastSummary"]["stamina"]["totalAvailablePower"] == 900

    # 4. §4.2 写接口安全基线校验（Host / Origin / Content-Type）
    c_bad_host, _, _ = _dispatch(handler_cls, "POST", "/api/sync", b"{}", {"Host": "evil.example.com"})
    assert c_bad_host == 403
    c_bad_origin, _, _ = _dispatch(handler_cls, "POST", "/api/sync", b"{}", {"Origin": "https://evil.example.com"})
    assert c_bad_origin == 403
    c_bad_ct, _, _ = _dispatch(handler_cls, "POST", "/api/sync", b"{}", {"Content-Type": "text/plain"})
    assert c_bad_ct == 415
    # 允许 Toolbox 宿主 127.0.0.1:8730 发起同机内嵌请求
    monkeypatch.setattr(
        ocr_app,
        "sync_inventory",
        lambda items=None, stamina=None: ocr_app.hub_core.write_shared_inventory(items=items, stamina=stamina)
        and {"sharedWritten": True, "sharedRev": 1, "dataRoot": str(hub_root), "pushes": []},
    )
    code, _, body = _dispatch(handler_cls, "POST", "/api/sync", b"{}", {"Origin": "http://127.0.0.1:8730"})
    assert code == 200
    res = json.loads(body.decode("utf-8"))
    assert res["ok"] is True
    assert res["result"]["sharedWritten"] is True
    assert res["result"]["sharedRev"] == 1


def test_scan_overlay_lifecycle() -> None:
    from starrail_ocr.overlay import ScanOverlay

    ov = ScanOverlay()
    ov.start("测试步骤 1")
    ov.update("测试步骤 2")
    ov.stop()


def test_log_event_writes_to_hub_logs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    hub_root = tmp_path / "HubLog"
    monkeypatch.setenv("STARRAIL_HUB_HOME", str(hub_root))
    ocr_app._log_event("INFO", "测试日志写入")
    log_file = hub_root / "logs" / "ocr.log"
    assert log_file.is_file()
    content = log_file.read_text(encoding="utf-8")
    assert "[INFO] 测试日志写入" in content


