"""Optional OCR support for scanned / image-only PDF pages.

Uses Tesseract via pytesseract + Pillow when they are installed and the
``tesseract`` binary is on PATH. Otherwise OCR is reported as unavailable and
pages without extractable text are skipped with a processing warning.
"""
from __future__ import annotations

import logging
import shutil

logger = logging.getLogger("autopsy.ocr")


def ocr_available() -> bool:
    try:
        import PIL  # noqa: F401
        import pytesseract  # noqa: F401
    except Exception:
        return False
    return shutil.which("tesseract") is not None


def ocr_pdf_page(page) -> str | None:
    """Render a PyMuPDF page to an image and OCR it. Returns None when unavailable."""
    if not ocr_available():
        return None
    try:
        import io

        import pytesseract
        from PIL import Image

        pix = page.get_pixmap(dpi=220, colorspace="gray")
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        text = pytesseract.image_to_string(img)
        return text or None
    except Exception as exc:  # pragma: no cover - optional dependency
        logger.warning("OCR failed for page: %s", exc)
        return None
