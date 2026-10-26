"""Evaluation ("Qualität"): how often is the AI right – and at what cost?

A golden set of sample PDFs with known correct values (samples/eval/cases.json) runs through
the real pipeline in an isolated run. Every answer is scored in code:
- document type recognised correctly?
- each expected field correct? (numbers ±0.01, dates exact, text tolerant to spelling/case)
- final status correct (ready / needs_review)?
- every expected finding raised (e.g. the IBAN fraud warning)?
- for long documents: the cited source page correct?

Runs can use different models, so accuracy and cost per document can be compared side by side.
Eval documents are tagged with eval_run_id: they don't appear in the normal lists and
don't count as duplicates of real documents.
"""

import json
import logging
import os
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from difflib import SequenceMatcher

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .db import SessionLocal
from .models import Document, EvalResult, EvalRun, LlmCall
from .pipeline import process_document
from .llm import current_effort, current_model
from .storage import save_file

log = logging.getLogger("docflow.evals")
_lock = threading.Lock()  # one evaluation at a time – it uses real (paid) LLM calls


def load_cases() -> list[dict]:
    with open(os.path.join(settings.samples_dir, "eval", "cases.json"), encoding="utf-8") as f:
        return json.load(f)["cases"]


def _norm(v) -> str:
    return re.sub(r"[^a-z0-9äöüß@.]+", " ", str(v).casefold()).strip()


def field_ok(expected, actual) -> bool:
    """Type-aware comparison: exact for numbers/dates/booleans, tolerant for free text."""
    if actual is None or actual == "" or actual == []:
        return False
    if isinstance(expected, bool):
        return actual is expected
    if isinstance(expected, (int, float)):
        try:
            return abs(float(actual) - float(expected)) <= 0.01
        except (TypeError, ValueError):
            return False
    if isinstance(expected, list):  # every expected item must appear in some extracted item
        items = [_norm(a) for a in (actual if isinstance(actual, list) else [actual])]
        return all(any(_norm(e) in a for a in items) for e in expected)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(expected)):
        return str(actual) == str(expected)
    e, a = _norm(expected), _norm(actual)
    # "Digitalverbund Bergstraße-Odenwald" vs. "Digitalverbund Bergstraße-Odenwald (Zweckverband)" is fine
    return e == a or e in a or SequenceMatcher(None, e, a).ratio() >= 0.85


def score_case(case: dict, doc: Document) -> dict:
    ex = doc.extracted or {}
    fields = [{"field": k, "expected": v, "actual": ex.get(k), "ok": field_ok(v, ex.get(k))}
              for k, v in case.get("fields", {}).items()]
    reasons = " | ".join(doc.review_reasons or []).casefold()
    findings = [{"expected": alts, "ok": any(a.casefold() in reasons for a in alts)} for alts in case.get("findings", [])]
    sources = ex.get("sources") or {}
    pages = [{"field": k, "expected": p, "actual": sources.get(k), "ok": sources.get(k) == p}
             for k, p in case.get("pages", {}).items()]
    return {
        "type_ok": doc.doc_type == case["doc_type"],
        "status_ok": doc.status == case["status"],
        "fields": fields,
        "findings": findings,
        "pages": pages,
        "actual_type": doc.doc_type,
        "actual_status": doc.status,
        "reasons": doc.review_reasons or [],
        "error": doc.error,
    }


def _share(items: list[bool]) -> float | None:
    return round(sum(items) / len(items), 3) if items else None


def summarize(results: list[EvalResult]) -> dict:
    s = [r.scores for r in results]
    return {
        "fields": _share([f["ok"] for x in s for f in x["fields"]]),
        "doc_type": _share([x["type_ok"] for x in s]),
        "status": _share([x["status_ok"] for x in s]),
        "findings": _share([f["ok"] for x in s for f in x["findings"]]),
        "pages": _share([p["ok"] for x in s for p in x["pages"]]),
        "cases_perfect": sum(1 for x in s if x["type_ok"] and x["status_ok"]
                             and all(f["ok"] for f in x["fields"] + x["findings"] + x["pages"])),
        "cost_usd": round(sum(r.cost_usd for r in results), 6),
        "avg_cost_per_document": round(sum(r.cost_usd for r in results) / len(results), 6) if results else 0.0,
        "avg_seconds": round(sum(r.duration_s for r in results) / len(results), 1) if results else 0.0,
    }


def start_run(db: Session, model: str, reasoning_effort: str | None = None) -> EvalRun:
    if not _lock.acquire(blocking=False):
        raise RuntimeError("Es läuft bereits eine Evaluation.")
    try:
        cases = load_cases()
        run = EvalRun(model=model, reasoning_effort=reasoning_effort, status="running",
                      total_cases=len(cases), done_cases=0)
        db.add(run)
        db.commit()
    except Exception:
        _lock.release()
        raise
    threading.Thread(target=_run, args=(run.id, cases), name=f"eval-{run.id}", daemon=True).start()
    return run


def _run(run_id: int, cases: list[dict]) -> None:
    db = SessionLocal()
    model_token = effort_token = None
    try:
        run = db.get(EvalRun, run_id)
        # all LLM calls of this thread use the run's model and thinking level
        model_token = current_model.set(run.model)
        effort_token = current_effort.set(run.reasoning_effort)
        for case in cases:
            src = os.path.join(settings.samples_dir, case["file"])
            path = os.path.join(settings.upload_dir, f"{uuid.uuid4()}{os.path.splitext(case['file'])[1].lower()}")
            with open(src, "rb") as f:
                save_file(db, path, f.read())  # like an upload: also kept in Postgres online (storage.py)
            doc = Document(filename=case["file"], file_path=path, status="uploaded", eval_run_id=run_id)
            db.add(doc)
            db.commit()

            started = time.monotonic()
            process_document(doc.id)  # the real pipeline, synchronously in this thread
            db.refresh(doc)
            cost = db.scalar(select(func.coalesce(func.sum(LlmCall.cost_usd), 0.0)).where(LlmCall.document_id == doc.id))
            db.add(EvalResult(run_id=run_id, case_id=case["id"], filename=case["file"], document_id=doc.id,
                              scores=score_case(case, doc), cost_usd=cost,
                              duration_s=round(time.monotonic() - started, 1)))
            run.done_cases += 1
            db.commit()
        run.summary = summarize(db.scalars(select(EvalResult).where(EvalResult.run_id == run_id)).all())
        run.status = "done"
    except Exception as e:
        log.exception("Evaluation %s failed", run_id)
        db.rollback()
        run = db.get(EvalRun, run_id)
        run.status, run.error = "failed", str(e)
    finally:
        if model_token is not None:
            current_model.reset(model_token)
        if effort_token is not None:
            current_effort.reset(effort_token)
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.close()
        _lock.release()


def mark_interrupted_runs() -> None:
    """A run's thread dies with the process. After a restart such runs would show
    "running" forever – mark them as interrupted instead."""
    with SessionLocal() as db:
        for run in db.scalars(select(EvalRun).where(EvalRun.status == "running")).all():
            run.status, run.error = "failed", "Durch Neustart des Servers unterbrochen"
            run.finished_at = datetime.now(timezone.utc)
        db.commit()
