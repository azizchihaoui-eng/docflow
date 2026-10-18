"""The checking agent: an LLM with tools, plus hard guardrails in code."""

import json

from sqlalchemy.orm import Session

from .crossref import contract_checks
from .events import log_event
from .llm import get_llm
from .models import Document
from .schemas import InvoiceData
from .tools import (
    TOOL_FUNCS,
    TOOL_SPECS,
    ToolContext,
    check_duplicate,
    find_supplier,
    iban_is_valid,
    validate_amounts,
)

MAX_STEPS = 8

AGENT_PROMPT = """You are an accounts-payable assistant for a German company.
You receive data that was extracted from an incoming document.
Use the tools to check it before it goes to accounting:
- look up the supplier (find_supplier), including the IBAN
- check for duplicates (check_duplicate)
- recalculate the amounts (validate_amounts)
- check the IBAN checksum if there is an IBAN (validate_iban)
- if the invoice refers to a contract, compare it with the contract (find_contract):
  amount vs. agreed monthly fee, invoice date within the contract term
Call flag_for_review for every real problem, for example: unknown supplier,
IBAN differs from master data (possible fraud), duplicate, wrong amounts,
missing invoice number, low extraction confidence (< 0.7).
When you are done, reply with a short summary in German (2-3 sentences).
Do not flag things that are fine."""


def run_agent(db: Session, doc: Document, data: InvoiceData) -> tuple[list[str], str]:
    llm = get_llm()
    ctx = ToolContext(db, doc)
    messages: list[dict] = [
        {"role": "system", "content": AGENT_PROMPT},
        {"role": "user", "content": "Extracted data:\n" + data.model_dump_json(indent=2)},
    ]
    summary = ""

    for _ in range(MAX_STEPS):
        msg = llm.chat(messages, TOOL_SPECS)
        tool_calls = getattr(msg, "tool_calls", None) or []
        messages.append(_assistant_message(msg, tool_calls))

        if not tool_calls:
            summary = (msg.content or "").strip()
            break

        for call in tool_calls:
            name = call.function.name
            args: dict = {}
            try:
                args = json.loads(call.function.arguments or "{}")
                result = TOOL_FUNCS[name](ctx, **args)
            except Exception as e:  # bad tool name/args from the model must not crash the run
                result = {"error": str(e)}
            ctx.results[name] = result
            log_event(db, doc, "tool_call", name, {"args": args, "result": result})
            messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})
    else:
        ctx.flags.append("Agent hat das Schrittlimit erreicht.")

    _guardrails(ctx, data)
    return ctx.flags, summary or "Keine Zusammenfassung vom Agenten."


def _assistant_message(msg, tool_calls) -> dict:
    out: dict = {"role": "assistant", "content": msg.content or ""}
    if tool_calls:
        out["tool_calls"] = [_tool_call_dict(c) for c in tool_calls]
    return out


def _tool_call_dict(c) -> dict:
    out = {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
    # Provider-specific extra fields must be sent back unchanged. Gemini 3 puts a
    # "thought signature" here and rejects the next request (400) without it.
    out.update(getattr(c, "model_extra", None) or {})
    return out


def _guardrails(ctx: ToolContext, data: InvoiceData) -> None:
    """The agent is helpful but not trusted blindly. These checks always run in
    code, even if the model forgot a tool call or did not flag a problem."""

    def already_flagged(*keywords: str) -> bool:
        return any(k.lower() in f.lower() for f in ctx.flags for k in keywords)

    def flag(reason: str) -> None:
        ctx.flags.append(reason)
        log_event(ctx.db, ctx.doc, "guardrail", reason)

    amounts = validate_amounts(ctx, data.net_amount, data.vat_amount, data.gross_amount, data.vat_rate,
                               [li.total for li in data.line_items if li.total is not None] or None)
    if not amounts["ok"] and not already_flagged("betrag", "beträge", "summe", "mwst", "ust", "brutto", "netto"):
        flag("Beträge stimmen nicht: " + " ".join(amounts["problems"]))

    if not data.invoice_number:
        if not already_flagged("rechnungsnummer"):
            flag("Rechnungsnummer fehlt.")
    else:
        dup = check_duplicate(ctx, data.invoice_number, data.supplier_name)
        if dup["is_duplicate"] and not already_flagged("duplikat", "doppelt"):
            flag(f"Mögliches Duplikat von Dokument #{dup['duplicates'][0]['document_id']}.")

    if data.supplier_iban and not iban_is_valid(data.supplier_iban) and not already_flagged("iban"):
        flag("IBAN-Prüfsumme ist ungültig.")

    sup = ctx.results.get("find_supplier") or find_supplier(ctx, data.supplier_name or "", data.supplier_vat_id, data.supplier_iban)
    if sup.get("iban_matches_master_data") is False and not already_flagged("iban"):
        flag("IBAN weicht von den Stammdaten ab (mögliche Betrugsmasche).")
    if not sup.get("found") and not already_flagged("lieferant", "unbekannt", "stammdaten"):
        flag("Unbekannter Lieferant (nicht in den Stammdaten).")

    # Cross-document: an invoice that refers to a known contract must match it
    for reason in contract_checks(ctx.db, ctx.doc, data):
        if not already_flagged("vertrag"):
            flag(reason)

    if data.confidence < 0.7 and not already_flagged("sicherheit", "confidence"):
        flag(f"Niedrige Extraktions-Sicherheit ({data.confidence:.2f}).")
