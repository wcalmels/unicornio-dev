import base64
import io
from unittest.mock import AsyncMock, patch

import pytest
from PIL import Image

from app.services.screens_audit import audit_folder, audit_image_bytes


def _png_bytes(width: int = 800, height: int = 600, noisy: bool = True) -> bytes:
    img = Image.new("RGB", (width, height), color=(40, 40, 40))
    if noisy:
        pixels = img.load()
        for y in range(0, height, 3):
            for x in range(0, width, 5):
                pixels[x, y] = ((x * 7) % 255, (y * 11) % 255, ((x + y) * 3) % 255)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_audit_image_ok_without_ocr():
    finding = audit_image_bytes("dashboard_home.png", _png_bytes(), do_ocr=False)
    assert finding.status in {"ok", "warn"}
    assert finding.width == 800
    assert finding.viewport == "laptop-landscape"


def test_audit_blank_fails():
    finding = audit_image_bytes("blank.png", _png_bytes(noisy=False), do_ocr=False)
    assert finding.status == "fail"
    assert any("blank" in c.lower() or "flat" in c.lower() for c in finding.checks)


def test_audit_folder(tmp_path):
    (tmp_path / "login.png").write_bytes(_png_bytes())
    report = audit_folder(tmp_path, do_ocr=False)
    assert len(report.findings) == 1
    assert "1" in report.summary or "screen" in report.summary.lower() or "passed" in report.summary.lower()
    md = report.to_markdown()
    assert "UI / Screenshot Audit" in md


@pytest.mark.asyncio
async def test_screens_audit_endpoint(client, auth_headers):
    b64 = base64.b64encode(_png_bytes()).decode("ascii")
    response = await client.post(
        "/api/v2/screens/audit",
        headers=auth_headers,
        json={
            "images": [{"name": "home.png", "content_base64": b64}],
            "do_ocr": False,
            "enrich_ai": False,
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["ai_result"] is None
    assert len(data["findings"]) == 1
    assert "report_markdown" in data


@pytest.mark.asyncio
async def test_screens_audit_enrich_ai(client, auth_headers):
    b64 = base64.b64encode(_png_bytes()).decode("ascii")
    with patch(
        "app.services.claude.ClaudeService.complete",
        new_callable=AsyncMock,
        return_value="UX notes",
    ):
        response = await client.post(
            "/api/v2/screens/audit",
            headers=auth_headers,
            json={
                "images": [{"name": "home.png", "content_base64": b64}],
                "do_ocr": False,
                "enrich_ai": True,
            },
        )
    assert response.status_code == 200
    assert response.json()["ai_result"] == "UX notes"


@pytest.mark.asyncio
async def test_analyze_ui_module(client, auth_headers):
    with patch(
        "app.services.claude.ClaudeService.complete",
        new_callable=AsyncMock,
        return_value="Issues P0",
    ):
        response = await client.post(
            "/api/v2/analyze",
            headers=auth_headers,
            json={
                "module": "ui",
                "files": [
                    {
                        "path": "report.md",
                        "content": "# UI Audit\n- FAIL: blank capture\n",
                    }
                ],
                "context": {"description": "SaaS dashboard", "language": "ui"},
            },
        )
    assert response.status_code == 200
    data = response.json()
    assert data["module"] == "ui"
    assert data["result"] == "Issues P0"
    assert data["language"] == "ui"


@pytest.mark.asyncio
async def test_analyze_ui_requires_report(client, auth_headers):
    response = await client.post(
        "/api/v2/analyze",
        headers=auth_headers,
        json={"module": "ui", "files": [], "context": {}},
    )
    assert response.status_code == 422
