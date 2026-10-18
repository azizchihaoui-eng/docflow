"""Tools the agent can call. Each tool is plain, deterministic Python:
the LLM decides WHAT to check, the code decides the RESULT."""

from difflib import SequenceMatcher
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from .crossref import contracts_with, referenced_contract, summary
from .models import Document, Supplier


def _norm(s: str | None) -> str:
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def iban_is_valid(iban: str) -> bool:
    """ISO 13616 mod-97 check."""
    s = _norm(iban).upper()
    if len(s) < 15 or len(s) > 34 or not s[:2].isalpha():
        return False
    rearranged = s[4:] + s[:4]
    digits = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(digits) % 97 == 1


class ToolContext:
    """Shared state for one agent run."""

    def __init__(self, db: Session, doc: Document):
        self.db = db
        self.doc = doc
        self.flags: list[str] = []
        self.results: dict[str, Any] = {}  # last result per tool, used by guardrails


# ---------- tool implementations ----------

def find_supplier(ctx: ToolContext, name: str, vat_id: str | None = None, iban: str | None = None) -> dict:
    suppliers = ctx.db.scalars(select(Supplier)).all()
    match, score = None, 0.0
    for s in suppliers:
        if vat_id and s.vat_id and _norm(vat_id) == _norm(s.vat_id):
            match, score = s, 1.0
            break
        sc = SequenceMatcher(None, _norm(name), _norm(s.name)).ratio()
        if sc > score:
            match, score = s, sc
    if not match or score < 0.8:
        return {"found": False, "message": "Supplier not in master data (new supplier)."}

    ctx.doc.supplier_id = match.id
    result = {"found": True, "supplier_id": match.id, "name": match.name, "match_score": round(score, 2)}
    if iban and match.iban:
        result["iban_matches_master_data"] = _norm(iban) == _norm(match.iban)
    return result


def check_duplicate(ctx: ToolContext, invoice_number: str, supplier_name: str | None = None) -> dict:
    # Only compare within the same "world": real documents, or the same evaluation run
    same_world = (Document.eval_run_id == ctx.doc.eval_run_id if ctx.doc.eval_run_id is not None
                  else Document.eval_run_id.is_(None))
    others = ctx.db.scalars(select(Document).where(Document.id != ctx.doc.id, same_world)).all()
    dups = []
    for d in others:
        ex = d.extracted or {}
        if _norm(ex.get("invoice_number")) == _norm(invoice_number) and (
            not supplier_name or SequenceMatcher(None, _norm(ex.get("supplier_name")), _norm(supplier_name)).ratio() > 0.8
        ):
            dups.append({"document_id": d.id, "filename": d.filename, "status": d.status})
    return {"is_duplicate": bool(dups), "duplicates": dups}


def validate_amounts(
    ctx: ToolContext,
    net_amount: float | None,
    vat_amount: float | None,
    gross_amount: float | None,
    vat_rate: float | None = None,
    line_item_totals: list[float] | None = None,
) -> dict:
    problems: list[str] = []
    tol = 0.02
    if None in (net_amount, vat_amount, gross_amount):
        problems.append("Net, VAT or gross amount is missing.")
    else:
        if abs(net_amount + vat_amount - gross_amount) > tol:
            problems.append(f"net + VAT = {net_amount + vat_amount:.2f}, but gross is {gross_amount:.2f}.")
        if vat_rate is not None and abs(net_amount * vat_rate / 100 - vat_amount) > tol:
            problems.append(f"{vat_rate}% of {net_amount:.2f} is {net_amount * vat_rate / 100:.2f}, but VAT is {vat_amount:.2f}.")
        if line_item_totals:
            s = sum(line_item_totals)
            if abs(s - net_amount) > tol:
                problems.append(f"Line items sum to {s:.2f}, but net is {net_amount:.2f}.")
    return {"ok": not problems, "problems": problems}


def validate_iban(ctx: ToolContext, iban: str) -> dict:
    return {"valid": iban_is_valid(iban)}


def find_contract(ctx: ToolContext, supplier_name: str) -> dict:
    """Contracts with this supplier that DocFlow knows, and the one this invoice refers to."""
    contracts = contracts_with(ctx.db, ctx.doc, supplier_name)
    referenced = referenced_contract(ctx.db, ctx.doc, supplier_name)
    return {"found": bool(contracts), "contracts": [summary(c) for c in contracts],
            "referenced_contract_id": referenced.id if referenced else None}


def flag_for_review(ctx: ToolContext, reason: str) -> dict:
    if reason not in ctx.flags:
        ctx.flags.append(reason)
    return {"flagged": True}


TOOL_FUNCS: dict[str, Callable[..., dict]] = {
    "find_supplier": find_supplier,
    "check_duplicate": check_duplicate,
    "validate_amounts": validate_amounts,
    "validate_iban": validate_iban,
    "find_contract": find_contract,
    "flag_for_review": flag_for_review,
}


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


_num = {"type": ["number", "null"]}
_str = {"type": "string"}
_str_null = {"type": ["string", "null"]}

TOOL_SPECS = [
    _fn("find_supplier", "Look up the supplier in the company's master data. Also compares the IBAN.",
        {"name": _str, "vat_id": _str_null, "iban": _str_null}, ["name"]),
    _fn("check_duplicate", "Check whether an invoice with this number was already uploaded.",
        {"invoice_number": _str, "supplier_name": _str_null}, ["invoice_number"]),
    _fn("validate_amounts", "Recalculate net + VAT = gross, the VAT rate and the line item sum.",
        {"net_amount": _num, "vat_amount": _num, "gross_amount": _num, "vat_rate": _num,
         "line_item_totals": {"type": "array", "items": {"type": "number"}}},
        ["net_amount", "vat_amount", "gross_amount"]),
    _fn("validate_iban", "Check that an IBAN has a valid checksum.", {"iban": _str}, ["iban"]),
    _fn("find_contract", "Find contracts with this supplier, incl. agreed monthly fee and term, "
        "and which one the invoice refers to (by contract number).", {"supplier_name": _str}, ["supplier_name"]),
    _fn("flag_for_review", "Send the document to a human with a short reason (in German).",
        {"reason": _str}, ["reason"]),
]
