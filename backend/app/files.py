"""Supported upload formats: PDF, Word (.docx) and Excel (.xlsx).

Everything after text extraction (type detection, schemas, checks, questions, costs) works
on plain text, so a new format only needs two things here: text with page markers for the
LLM, and a preview for the review page (browsers can show PDFs, but not Word or Excel).

"Pages" per format:
- PDF:   real pages (scanned pages go to OCR in the pipeline)
- Excel: one page per worksheet – "Seite 2" = second sheet, so source references keep working
- Word:  has no fixed pages; the text is split into sections of ~20,000 characters only so
         that very long files can be cut and flagged like long PDFs. The UI hides page
         references for Word.
"""

import os
from datetime import date, datetime
from typing import IO

from .pdf import DocText, extract_text as extract_pdf_text

KINDS = {
    ".pdf": ("pdf", "application/pdf"),
    ".docx": ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ".xlsx": ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
}
# Old binary Office formats would need extra converters – we ask for the modern format instead.
LEGACY = {".doc": ".docx", ".xls": ".xlsx"}

WORD_SECTION_CHARS = 20_000
MAX_SHEET_ROWS = 5_000  # per sheet, for the LLM text
PREVIEW_ROWS, PREVIEW_COLS = 500, 40  # per sheet, for the review page


def kind_of(filename: str) -> str | None:
    return KINDS.get(os.path.splitext(filename or "")[1].lower(), (None, None))[0]


def media_type(kind: str) -> str:
    return next(m for k, m in KINDS.values() if k == kind)


def unsupported_message(filename: str) -> str:
    ext = os.path.splitext(filename or "")[1].lower()
    if ext in LEGACY:
        return f"{ext}-Dateien werden nicht unterstützt – bitte als {LEGACY[ext]} speichern."
    return "Unterstützt werden PDF, Word (.docx) und Excel (.xlsx)."


def extract(source: str | IO[bytes], kind: str, max_chars: int) -> DocText:
    if kind == "docx":
        return _cut(_docx_sections(source), max_chars)
    if kind == "xlsx":
        return _cut(_xlsx_sheets(source), max_chars)
    return extract_pdf_text(source, max_chars)


def preview(path: str, kind: str) -> dict:
    """Structured content for the review page's left panel (PDFs are shown by the browser)."""
    if kind == "docx":
        return {"kind": "docx", "blocks": list(_docx_blocks(path))}
    if kind == "xlsx":
        return {"kind": "xlsx", "sheets": [
            {"name": name, "rows": [r[:PREVIEW_COLS] for r in rows[:PREVIEW_ROWS]], "total_rows": len(rows)}
            for name, rows in _xlsx_rows(path)]}
    return {"kind": "pdf"}


def _cut(pages: list[str], max_chars: int) -> DocText:
    """Keep whole pages until max_chars – the pipeline flags pages_read < page_count."""
    kept, total = [], 0
    for p in pages:
        if kept and total + len(p) > max_chars:
            break
        kept.append(p)
        total += len(p) + 12
    return DocText(pages=kept, page_count=len(pages))


# --- Word ---------------------------------------------------------------------------------

def _docx_blocks(source):
    """Paragraphs and tables in document order. Tables matter: offers and price lists
    usually keep their line items in a Word table."""
    from docx import Document as WordDocument
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = WordDocument(source)
    for el in doc.element.body.iterchildren():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(el, doc)
            if p.text.strip():
                yield {"type": "heading" if p.style.name.lower().startswith(("heading", "title", "überschrift", "titel"))
                       else "p", "text": p.text}
        elif tag == "tbl":
            rows = [[c.text.strip() for c in row.cells] for row in Table(el, doc).rows]
            yield {"type": "table", "rows": rows}


def _docx_sections(source) -> list[str]:
    lines = []
    for b in _docx_blocks(source):
        if b["type"] == "table":
            lines += [" | ".join(r) for r in b["rows"]]
        else:
            lines.append(b["text"])
    sections, current = [], ""
    for line in lines:
        if current and len(current) + len(line) > WORD_SECTION_CHARS:
            sections.append(current)
            current = ""
        current += line + "\n"
    return sections + [current] if current.strip() else sections


# --- Excel --------------------------------------------------------------------------------

def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")  # ISO, like the dates we ask the LLM for
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _xlsx_rows(source) -> list[tuple[str, list[list[str]]]]:
    """(sheet name, non-empty rows as strings). data_only=True: computed values, not formulas."""
    from openpyxl import load_workbook

    wb = load_workbook(source, read_only=True, data_only=True)
    try:
        sheets = []
        for ws in wb.worksheets:
            rows = []
            for row in ws.iter_rows(values_only=True):
                cells = [_cell(v) for v in row]
                while cells and not cells[-1]:
                    cells.pop()
                if cells:
                    rows.append(cells)
                if len(rows) >= MAX_SHEET_ROWS:
                    break
            sheets.append((ws.title, rows))
        return sheets
    finally:
        wb.close()


def _xlsx_sheets(source) -> list[str]:
    return [f"Tabellenblatt „{name}“\n" + "\n".join(" | ".join(r) for r in rows) for name, rows in _xlsx_rows(source)]
