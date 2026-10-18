import base64
import io
from dataclasses import dataclass
from typing import IO

import pdfplumber

# A page with less text than this is treated as a scan (image only) and sent to OCR.
MIN_PAGE_CHARS = 20


@dataclass
class DocText:
    """Text of a document, split into pages (PDF pages, Excel sheets or Word sections)."""

    pages: list[str]  # text per page that was read (index 0 = page 1)
    page_count: int

    @property
    def pages_read(self) -> int:  # < page_count when the document was longer than max_chars
        return len(self.pages)

    @property
    def scanned_pages(self) -> list[int]:
        """Page numbers without a usable text layer – candidates for OCR."""
        return [i for i, t in enumerate(self.pages, start=1) if len(t.strip()) < MIN_PAGE_CHARS]

    @property
    def text(self) -> str:
        """Every page prefixed with "[Seite N]", so the LLM can say where it found a value."""
        if not any(t.strip() for t in self.pages):
            return ""
        return "\n\n".join(f"[Seite {i}]\n{t}".strip() for i, t in enumerate(self.pages, start=1))


def extract_text(path: str | IO[bytes], max_chars: int) -> DocText:
    """Read the text of all pages. Long documents are cut at a page boundary, never
    silently: the caller sees pages_read < page_count and flags the document.
    Scanned pages (images only) come back (nearly) empty – the pipeline sends those to OCR."""
    pages: list[str] = []
    total = 0
    with pdfplumber.open(path) as pdf:
        page_count = len(pdf.pages)
        for page in pdf.pages:
            text = page.extract_text() or ""
            if pages and total + len(text) > max_chars:
                break
            pages.append(text)
            total += len(text) + 12  # + the "[Seite N]" marker
    return DocText(pages=pages, page_count=page_count)


def render_pages(path: str, page_numbers: list[int], dpi: int = 150) -> list[tuple[int, str]]:
    """Render pages as PNG (base64) for OCR by a vision model. pdfplumber renders with
    pypdfium2, which it already depends on – no extra system packages like poppler needed."""
    out = []
    with pdfplumber.open(path) as pdf:
        for n in page_numbers:
            buf = io.BytesIO()
            pdf.pages[n - 1].to_image(resolution=dpi).original.save(buf, format="PNG")
            out.append((n, base64.b64encode(buf.getvalue()).decode()))
    return out
