"""Schemas for UI screenshot audit endpoint."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ScreenImageIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=260)
    content_base64: str = Field(..., min_length=8)


class ScreensAuditRequest(BaseModel):
    images: list[ScreenImageIn] = Field(default_factory=list, max_length=30)
    do_ocr: bool = True
    enrich_ai: bool = False


class ScreenFindingOut(BaseModel):
    name: str
    status: str
    width: int
    height: int
    bytes: int
    viewport: str
    checks: list[str]
    ocr_lines: int
    ocr_preview: str
    signals: dict[str, float]


class ScreensAuditResponse(BaseModel):
    summary: str
    ocr_backend: str
    report_markdown: str
    findings: list[ScreenFindingOut]
    ai_result: str | None = None
