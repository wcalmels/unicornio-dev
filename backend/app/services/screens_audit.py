"""Local UI / screenshot audit for Unicornio Dev.

Quality + optional OCR (RapidOCR). Does not call Claude by itself.
Not a substitute for E2E tests — flags capture/UX issues for review.
"""

from __future__ import annotations

import base64
import io
import re
import statistics
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


@dataclass
class ScreenFinding:
    name: str
    status: str  # ok | warn | fail
    width: int
    height: int
    bytes: int
    viewport: str
    checks: list[str] = field(default_factory=list)
    ocr_lines: int = 0
    ocr_preview: str = ""
    signals: dict[str, float] = field(default_factory=dict)


@dataclass
class ScreenAuditReport:
    source: str
    findings: list[ScreenFinding]
    ocr_backend: str
    summary: str

    def to_markdown(self) -> str:
        fails = sum(1 for f in self.findings if f.status == "fail")
        warns = sum(1 for f in self.findings if f.status == "warn")
        lines = [
            "# UI / Screenshot Audit (Unicornio)",
            "",
            f"Source: `{self.source}`",
            f"OCR backend: {self.ocr_backend}",
            "",
            f"**Summary:** {self.summary}",
            "",
            f"- Screens: **{len(self.findings)}**",
            f"- FAIL: **{fails}** · WARN: **{warns}** · "
            f"OK: **{len(self.findings) - fails - warns}**",
            "",
            "| Screen | Status | Viewport | Size | OCR lines | Notes |",
            "|--------|--------|----------|------|----------:|-------|",
        ]
        for f in self.findings:
            note = "; ".join(f.checks[:2]).replace("|", "/")
            lines.append(
                f"| {f.name} | {f.status} | {f.viewport} | "
                f"{f.width}×{f.height} | {f.ocr_lines} | {note} |"
            )
        lines += ["", "## Detail", ""]
        for f in self.findings:
            lines.append(f"### `{f.name}` — `{f.status}`")
            for c in f.checks:
                lines.append(f"- {c}")
            if f.ocr_preview:
                lines.append(f"- OCR: {f.ocr_preview}")
            lines.append("")
        lines += [
            "## Next",
            "",
            "- FAIL → recapture before AI UX review.",
            "- WARN → check overflow, contrast, wrong screen, error toasts.",
            "- Optional: send this report to Unicornio `module=ui` for Claude recommendations.",
            "",
        ]
        return "\n".join(lines)


def _clamp01(x: float) -> float:
    return float(max(0.0, min(1.0, x)))


def _viewport(aspect: float, w: int) -> str:
    if aspect < 0.7:
        return "mobile-portrait"
    if aspect < 0.95:
        return "tablet-portrait"
    if aspect <= 1.1:
        return "square"
    if aspect < 1.6:
        return "laptop-landscape"
    if w >= 1600:
        return "desktop-wide"
    return "landscape"


def _ocr_available() -> str:
    try:
        import rapidocr_onnxruntime  # noqa: F401

        return "rapidocr"
    except Exception:
        return "none"


def _run_ocr(path: Path) -> tuple[list[str], str]:
    backend = _ocr_available()
    if backend != "rapidocr":
        return [], "none"
    try:
        from rapidocr_onnxruntime import RapidOCR

        engine = RapidOCR()
        result, _ = engine(str(path))
        lines = [str(item[1]).strip() for item in (result or []) if item and item[1]]
        return lines, "rapidocr"
    except Exception as exc:  # noqa: BLE001
        return [], f"error:{exc}"


def _image_stats_from_bytes(data: bytes) -> tuple[int, int, int, float, float]:
    from PIL import Image

    with Image.open(io.BytesIO(data)) as im:
        w, h = im.size
        gray = im.convert("L")
        gray = gray.resize((min(w, 320), max(1, int(min(w, 320) * h / max(w, 1)))))
        pixels = list(gray.getdata())
        mean = float(statistics.fmean(pixels)) if pixels else 0.0
        std = float(statistics.pstdev(pixels)) if len(pixels) > 1 else 0.0
    return w, h, len(data), mean, std


def _filename_tokens(name: str) -> list[str]:
    stop = {
        "screen", "screenshot", "ui", "mock", "shot", "img", "image", "png", "jpg",
        "capture", "window", "app", "page", "view", "final", "new", "old", "v1", "v2",
        "samples",
    }
    tokens = [t for t in re.findall(r"[A-Za-z]{3,}", name) if t.lower() not in stop]
    out: list[str] = []
    seen: set[str] = set()
    for t in tokens:
        k = t.lower()
        if k not in seen:
            seen.add(k)
            out.append(t)
        if len(out) >= 8:
            break
    return out


def audit_image_bytes(name: str, data: bytes, *, do_ocr: bool = True) -> ScreenFinding:
    w, h, nbytes, _mean, luma_std = _image_stats_from_bytes(data)
    checks: list[str] = []
    status = "ok"
    aspect = (w / h) if h else 1.0
    viewport = _viewport(aspect, w)
    checks.append(f"viewport guess: {viewport} ({w}×{h})")

    if nbytes < 3_000:
        checks.append("FAIL: file very small (<3KB)")
        status = "fail"
    if w < 200 or h < 200:
        checks.append("WARN: low resolution (<200px)")
        status = "warn" if status == "ok" else status
    if luma_std < 4.0:
        checks.append("FAIL: near-blank / flat capture")
        status = "fail"
    elif luma_std < 10.0:
        checks.append("WARN: low contrast")
        status = "warn" if status == "ok" else status

    ocr_lines: list[str] = []
    ocr_backend = "skipped"
    if do_ocr:
        with tempfile.NamedTemporaryFile(suffix=Path(name).suffix or ".png", delete=False) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)
        try:
            ocr_lines, ocr_backend = _run_ocr(tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)

        if ocr_backend == "none":
            checks.append("WARN: OCR unavailable (pip install rapidocr-onnxruntime)")
            status = "warn" if status == "ok" else status
        elif ocr_backend.startswith("error:"):
            checks.append(f"WARN: OCR failed ({ocr_backend})")
            status = "warn" if status == "ok" else status
        elif not ocr_lines:
            checks.append("WARN: no OCR text — empty UI or image-heavy screen")
            status = "warn" if status == "ok" else status
        else:
            checks.append(f"OCR: {len(ocr_lines)} lines")
            long_lines = [ln for ln in ocr_lines if len(ln) >= 48]
            if long_lines:
                checks.append(f"WARN: {len(long_lines)} very long line(s) — possible overflow")
                status = "warn" if status != "fail" else status
            counts = Counter(re.sub(r"\s+", " ", ln.strip().lower())[:80] for ln in ocr_lines if len(ln.strip()) >= 4)
            dups = [(lab, c) for lab, c in counts.items() if c >= 3 and lab]
            if dups:
                top = ", ".join(f"'{a}'×{c}" for a, c in sorted(dups, key=lambda x: -x[1])[:3])
                checks.append(f"WARN: repeated strings ({top})")
                status = "warn" if status != "fail" else status
            blob = " ".join(ocr_lines).lower()
            for needle in ("exception", "traceback", "fatal error", "not responding", "404", "500", "access denied"):
                if needle in blob:
                    checks.append(f"WARN: OCR mentions '{needle}'")
                    status = "warn" if status != "fail" else status
                    break
            expected = _filename_tokens(name)
            if expected:
                hits = sum(1 for t in expected if t.lower() in blob)
                checks.append(f"filename token hits: {hits}/{len(expected)}")
                if hits == 0:
                    checks.append("WARN: filename theme not found in OCR")
                    status = "warn" if status != "fail" else status

    if not checks:
        checks.append("OK")

    text_density = _clamp01(len(ocr_lines) / 40.0)
    quality = _clamp01((luma_std / 45.0) * 0.55 + (min(w, 1920) / 1920) * 0.45)
    return ScreenFinding(
        name=name,
        status=status,
        width=w,
        height=h,
        bytes=nbytes,
        viewport=viewport,
        checks=checks,
        ocr_lines=len(ocr_lines),
        ocr_preview=" · ".join(ocr_lines[:8]),
        signals={
            "quality": quality,
            "text_density": text_density,
            "ocr_ok": _clamp01(0.3 + 0.02 * len(ocr_lines)) if ocr_lines else 0.4,
        },
    )


def iter_image_paths(folder: Path, *, recursive: bool = False) -> list[Path]:
    folder = Path(folder)
    if recursive:
        paths = [p for p in sorted(folder.rglob("*")) if p.is_file() and p.suffix.lower() in _EXTS]
    else:
        paths = [p for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.lower() in _EXTS]
    return paths


def audit_folder(folder: Path, *, recursive: bool = False, do_ocr: bool = True) -> ScreenAuditReport:
    folder = Path(folder)
    paths = iter_image_paths(folder, recursive=recursive)
    findings = [audit_image_bytes(p.name, p.read_bytes(), do_ocr=do_ocr) for p in paths]
    return _finalize(str(folder), findings)


def audit_named_images(images: Iterable[tuple[str, bytes]], *, do_ocr: bool = True) -> ScreenAuditReport:
    findings = [audit_image_bytes(name, data, do_ocr=do_ocr) for name, data in images]
    return _finalize("upload", findings)


def audit_base64_images(items: list[dict], *, do_ocr: bool = True) -> ScreenAuditReport:
    pairs: list[tuple[str, bytes]] = []
    for item in items:
        name = str(item.get("name") or "screen.png")
        b64 = str(item.get("content_base64") or "")
        if not b64:
            continue
        pairs.append((name, base64.b64decode(b64)))
    return audit_named_images(pairs, do_ocr=do_ocr)


def _finalize(source: str, findings: list[ScreenFinding]) -> ScreenAuditReport:
    fails = sum(1 for f in findings if f.status == "fail")
    warns = sum(1 for f in findings if f.status == "warn")
    n = len(findings)
    if n == 0:
        summary = "No screenshots found."
    elif fails:
        summary = f"{fails} FAIL, {warns} WARN across {n} screens — fix captures before UX review."
    elif warns:
        summary = f"{warns} WARN across {n} screens — review overflow/contrast/OCR mismatches."
    else:
        summary = f"All {n} screens passed UI gates."
    return ScreenAuditReport(
        source=source,
        findings=findings,
        ocr_backend=_ocr_available(),
        summary=summary,
    )
