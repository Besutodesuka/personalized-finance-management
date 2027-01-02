"""Statement upload: read a PDF, let the owner review the rows, then count them.

The PDF and its password are never saved: the file stays in memory until its rows are checked. Reading runs after the response is sent, because the AI
can take a minute and a phone may lock its screen; the page polls the statement until it is ready.
"""
import hashlib
import json
import logging
import sqlite3
import time
from collections import Counter
from datetime import datetime
from typing import Callable, Optional

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel

import ai_provider
import card_messages
import statement_ai
import statement_parser
from ai_provider import AIError
from config import AI_PROVIDER
from db import get_db, insert, new_id, row_to_dict, sql, update
from payees import apply_remembered, norm, payee_key, remember
from rounds import round_of
from routers.income import SOURCES
from routers.subscriptions import category_of, matching_subscription
from statement_parser import StatementError

router = APIRouter(prefix="/api/statements", tags=["statements"])
log = logging.getLogger(__name__)

MAX_PDF_BYTES = 20 * 1024 * 1024
FALLBACK_WALLET, FALLBACK_CATEGORY = "Basic Survival", "Uncategorized"

# How far each running read is, by statement id. In memory, because a restart ends the read too.
_progress: dict[str, dict] = {}
# The file behind each statement that is waiting to be checked: {"pdf": bytes, "pages": int}.
_originals: dict[str, dict] = {}
Report = Callable[[int, Optional[int], Optional[dict]], None]


class ReviewedRow(BaseModel):
    """What the owner may change. Dates and amounts come from the bank and stay as read."""
    index: int
    include: bool
    kind: str  # expense|income|transfer
    category_id: Optional[str] = None
    purpose: Optional[str] = None
    source: Optional[str] = None
    edited: bool = False


class Review(BaseModel):
    rows: list[ReviewedRow]


# --- Helpers ---

def _mark_duplicates(conn, rows: list[dict]) -> None:
    """Flag rows that are already in the books.

    Counted, not just matched: two real 40-baht train rides on one day are two rows, so the second
    is a duplicate only when the books already hold two.
    """
    if not rows:
        return
    span = (min(r["date"] for r in rows), max(r["date"] for r in rows))
    booked = Counter()
    typed = Counter((r["date"], round(abs(r["amount"]), 2)) for r in conn.execute(
        "SELECT date, amount FROM expenses WHERE statement_id IS NULL AND card_last4 IS NULL AND date BETWEEN ? AND ?",
        span))
    for table in ("expenses", "income", "transfers"):
        for r in conn.execute(sql("SELECT * FROM {table} WHERE date BETWEEN ? AND ?", table=table), span):
            if row_to_dict(r).get("card_last4"):
                continue  # the line of the bill takes its place
            booked[(r["date"], round(abs(r["amount"]), 2), norm(r["description"]))] += 1
    for row in rows:
        if row["line_type"] == "installment":
            # Every month prints the same purchase date and amount; a repeated statement is refused earlier.
            row["duplicate"] = False
            continue
        key = (row["date"], round(row["amount"], 2), norm(row["description"]))
        # An expense typed by hand has the owner's words, not the bank's, so only its day and amount can match.
        by_hand = booked[key] <= 0 and row["direction"] == "debit" and typed[key[:2]] > 0
        row["duplicate"] = booked[key] > 0 or by_hand
        booked[key] -= 1
        typed[key[:2]] -= by_hand


def _public(row) -> dict:
    d = row_to_dict(row)
    d["rows"] = json.loads(d.pop("rows_json") or "[]")
    d["check"] = json.loads(d.pop("check_json") or "null")
    d.pop("file_hash")
    d["pages"] = _originals.get(d["id"], {"pages": 0})["pages"]
    d["progress"] = None
    if running := _progress.get(d["id"]):
        d["progress"] = {k: running[k] for k in ("done", "total", "latest")} | {
            "seconds": int(time.monotonic() - running["started"])}
    return d


def _find(conn, statement_id: str):
    row = conn.execute("SELECT * FROM statements WHERE id=?", (statement_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Statement not found")
    return row


# --- Reading ---

def _start_progress(statement_id: str) -> Report:
    state = _progress[statement_id] = {"started": time.monotonic(), "done": 0, "total": None, "latest": None}

    def report(done: int, total: Optional[int], row: Optional[dict] = None) -> None:
        state.update(done=done, total=total if total and done <= total else None,
                     latest=row and {"description": str(row["description"]), "amount": row["amount"]})
    return report


def _draft_row(row: dict) -> dict:
    return {"kind": None, "category_id": None, "purpose": None, "source": None, "line_type": None,
            "installment_no": None, "installment_total": None, "balance": None, "matched_by": None} | row


def fees_category(categories: list[dict]) -> str | None:
    return next((c["id"] for c in categories if c["name"].lower().startswith("fees")), None)


def _read_card(text: str, categories: list[dict], provider: str, report: Report) -> tuple[dict, list[dict]]:
    by_name = {c["name"]: c["id"] for c in categories}
    expected = statement_parser.count_dated_lines(text)
    report(0, expected)
    doc, lines = statement_ai.read_card(text, sorted(by_name), provider,
                                        lambda done, row: report(done, expected, row))
    doc["check_json"] = json.dumps(statement_ai.check_card(doc, lines))
    rows = []
    for r in lines:
        kind = "transfer" if r["line_type"] == "payment" else "expense"
        category_id = by_name.get(r.pop("category", None))
        if r["line_type"] in ("interest", "fee"):
            category_id = fees_category(categories)
        rows.append(_draft_row(r) | {
            "direction": "credit" if r["line_type"] in ("payment", "refund") else "debit", "kind": kind,
            "purpose": "card_payment" if kind == "transfer" else None,
            "category_id": category_id if kind == "expense" else None,
            "matched_by": "ai" if kind == "transfer" or category_id else None})
    return doc, rows


def _read_bank(pdf: bytes, bank: str, categories: list[dict], provider: str,
               report: Report) -> tuple[dict, list[dict]]:
    rows = [_draft_row({k: r[k] for k in ("date", "description", "amount", "direction", "balance")} | {"index": i})
            for i, r in enumerate(statement_parser.extract_rows(pdf, bank))]
    if not rows:
        return {}, []
    doc = {"bank": bank, "period_start": min(r["date"] for r in rows), "period_end": max(r["date"] for r in rows),
           "check_json": json.dumps(statement_ai.check_bank(rows))}
    ids = {c["id"] for c in categories}
    with get_db() as conn:
        apply_remembered(conn, rows, ids)
    statement_parser.apply_rules([r for r in rows if not r["kind"] and r["direction"] == "debit"], categories)
    by_name = {c["name"]: c["id"] for c in categories}
    open_rows = [r for r in rows if not r["matched_by"]]
    known = len(rows) - len(open_rows)
    report(known, len(rows))
    decisions = statement_ai.classify_bank(open_rows, sorted(by_name), provider,
                                           lambda done, row: report(known + done, len(rows), row))
    for row in open_rows:
        d = decisions.get(row["index"])
        if d:
            row.update(kind=d["kind"], matched_by="ai",
                       category_id=by_name.get(d.get("category")) if d["kind"] == "expense" else None,
                       purpose=d.get("purpose") if d["kind"] == "transfer" else None,
                       source=(d.get("source") or "other") if d["kind"] == "income" else None)
    for row in rows:
        if not row["kind"]:
            row["kind"] = "expense" if row["direction"] == "debit" else "income"
        if row["kind"] == "income" and not row["source"]:
            row["source"] = statement_parser.guess_income_source(row["description"])
    return doc, rows


def _subscription(conn, row: dict) -> Optional[str]:
    """The subscription a spending row is a charge of."""
    if row["direction"] == "debit" and row["line_type"] in (None, "purchase"):
        return matching_subscription(conn, payee_key(row), row["date"], row["amount"])
    return None


def _process(statement_id: str, doc_type: str, pdf: bytes, text: str, bank: str, provider: str) -> None:
    report = _start_progress(statement_id)
    try:
        with get_db() as conn:
            categories = [row_to_dict(r) for r in conn.execute("SELECT * FROM categories")]
        if doc_type == "credit_card":
            doc, rows = _read_card(text, categories, provider, report)
        else:
            doc, rows = _read_bank(pdf, bank, categories, provider, report)
        if not rows:
            raise AIError("No transactions were found in this PDF.")
        with get_db() as conn:
            if doc_type == "credit_card" and conn.execute(
                    "SELECT 1 FROM statements WHERE id<>? AND doc_type='credit_card' AND account_last4 IS ? "
                    "AND period_end=? AND status IN ('review', 'imported')",
                    (statement_id, doc["account_last4"], doc["period_end"])).fetchone():
                raise AIError(f"The card statement closing {doc['period_end']} is already in the list. "
                              "Delete it first to read this file instead.")
            for i, row in enumerate(rows):
                row["index"] = i
                row.pop("wallet_id", None)
            if doc_type == "credit_card":
                spending = [r for r in rows if r["kind"] == "expense" and r["line_type"] in ("purchase", "installment")]
                apply_remembered(conn, spending, {c["id"] for c in categories})
            for row in rows:
                category_id = category_of(conn, _subscription(conn, row)) if row["kind"] == "expense" else None
                if category_id in {c["id"] for c in categories}:
                    row.update(category_id=category_id, matched_by="remembered")
            if doc_type == "credit_card":
                unsorted = {c["id"] for c in categories if c["name"] == FALLBACK_CATEGORY}
                for index, message in card_messages.on_bill(conn, rows).items():
                    if message["category_id"] not in unsorted:
                        rows[index].update(category_id=message["category_id"], matched_by="remembered")
            _mark_duplicates(conn, rows)
            for row in rows:
                row["include"] = not row["duplicate"]
                row["payee"] = payee_key(row)
            update(conn, "statements", statement_id, {
                **doc, "status": "review", "rows_json": json.dumps(rows, ensure_ascii=False)})
        return
    except (AIError, StatementError) as e:
        error = str(e)
    except Exception as e:  # noqa: BLE001 - a background job must never leave the page waiting
        log.exception("Reading statement %s failed", statement_id)
        error = f"Unexpected error while reading this file ({type(e).__name__}). See the backend log."
    finally:
        _progress.pop(statement_id, None)
    _originals.pop(statement_id, None)
    with get_db() as conn:
        update(conn, "statements", statement_id, {"status": "failed", "error": error})


# --- Routes ---

@router.get("/providers")
def list_providers():
    return {"default": AI_PROVIDER, "providers": ai_provider.available()}


@router.post("", status_code=202)
def upload_statement(jobs: BackgroundTasks, file: UploadFile = File(...), password: str = Form(""),
                     provider: str = Form(AI_PROVIDER), doc_type: str = Form("auto")):
    if provider not in ai_provider.PROVIDERS:
        raise HTTPException(400, f"Unknown provider '{provider}'")
    if doc_type not in ("auto", "bank", "credit_card"):
        raise HTTPException(400, f"Unknown document type '{doc_type}'")
    raw = file.file.read(MAX_PDF_BYTES + 1)
    if len(raw) > MAX_PDF_BYTES:
        raise HTTPException(400, "PDF too large (max 20 MB)")
    try:
        pdf = statement_parser.decrypt(raw, password)
        text = statement_parser.extract_text(pdf)
    except StatementError as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:  # noqa: BLE001 - a malformed PDF is the file's fault, not a server error
        raise HTTPException(400, f"Could not read this PDF: {e}") from e
    if not text.strip() or text.count("(cid:") > 50:
        raise HTTPException(400, "This PDF has no readable text (it may be a scan). Export it from the bank app instead.")

    if doc_type == "auto":
        doc_type = "credit_card" if statement_parser.is_credit_card(text) else "bank"
    bank = statement_parser.detect_bank(pdf)
    if doc_type == "credit_card":
        # The account that pays the card names it on every line, but only an account has a running balance.
        rows = statement_parser.extract_rows(pdf, bank)
        if len(rows) > 1 and statement_ai.check_bank(rows)["ok"]:
            doc_type = "bank"
    statement_id, digest = new_id(), hashlib.sha256(raw).hexdigest()
    try:
        with get_db() as conn:
            conn.execute("DELETE FROM statements WHERE file_hash=? AND status='failed'", (digest,))
            insert(conn, "statements", {
                "id": statement_id, "created_at": datetime.now().isoformat(timespec="seconds"),
                "status": "processing", "provider": provider, "filename": file.filename or "statement.pdf",
                "file_hash": digest, "doc_type": doc_type, "bank": bank})
    except sqlite3.IntegrityError as e:
        raise HTTPException(409, "This PDF was already uploaded. Delete it from the list first to read it again.") from e
    _originals[statement_id] = {"pdf": pdf, "pages": statement_parser.page_count(pdf)}
    jobs.add_task(_process, statement_id, doc_type, pdf, text, bank, provider)
    return {"id": statement_id, "status": "processing"}


@router.get("")
def list_statements():
    with get_db() as conn:
        found = [_public(r) for r in conn.execute("SELECT * FROM statements ORDER BY created_at DESC, id")]
    for s in found:
        s["row_count"] = len(s.pop("rows"))
    return found


@router.get("/{statement_id}")
def get_statement(statement_id: str):
    with get_db() as conn:
        return _public(_find(conn, statement_id))


@router.get("/{statement_id}/pages/{number}")
def get_page(statement_id: str, number: int):
    original = _originals.get(statement_id)
    if not original or not 1 <= number <= original["pages"]:
        raise HTTPException(404, "This page is not available")
    return Response(statement_parser.page_image(original["pdf"], number), media_type="image/png",
                    headers={"Cache-Control": "no-store"})


def fallback_category(conn) -> dict:
    """The catch-all for an expense with no category, created on first use."""
    found = conn.execute("SELECT * FROM categories WHERE lower(name)=lower(?)", (FALLBACK_CATEGORY,)).fetchone()
    if found:
        return row_to_dict(found)
    wallet = conn.execute("SELECT id FROM wallets ORDER BY lower(name)=lower(?) DESC LIMIT 1",
                          (FALLBACK_WALLET,)).fetchone()
    if not wallet:
        raise HTTPException(400, "Create a wallet first")
    return insert(conn, "categories", {"id": new_id(), "name": FALLBACK_CATEGORY, "wallet_id": wallet["id"],
                                       "spend_type": FALLBACK_CATEGORY})


@router.post("/{statement_id}/import")
def import_statement(statement_id: str, review: Review):
    """Count the ticked rows. All or nothing: one bad row stops the whole import."""
    with get_db() as conn:
        # Claiming the statement first makes a double click import once.
        claimed = conn.execute("UPDATE statements SET status='imported' WHERE id=? AND status='review' RETURNING *",
                               (statement_id,)).fetchone()
        if not claimed:
            _find(conn, statement_id)
            raise HTTPException(409, "This statement is not waiting for review")
        rows = json.loads(claimed["rows_json"])
        shown_as_new = {r["index"] for r in rows if not r["duplicate"]}
        _mark_duplicates(conn, rows)
        by_index = {r["index"]: r for r in rows}
        categories = {r["id"]: row_to_dict(r) for r in conn.execute("SELECT * FROM categories")}
        counts, skipped, left = Counter(), 0, 0
        messages = card_messages.on_bill(conn, rows) if claimed["doc_type"] == "credit_card" else {}

        for choice in review.rows:
            row = by_index.get(choice.index)
            if row is None:
                raise HTTPException(400, f"Unknown row {choice.index}")
            if choice.kind not in ("expense", "income", "transfer"):
                raise HTTPException(400, f"Row {choice.index + 1}: unknown kind '{choice.kind}'")
            if choice.kind == "expense" and choice.category_id and choice.category_id not in categories:
                raise HTTPException(400, f"Row {choice.index + 1}: that category no longer exists")
            if choice.kind == "transfer" and choice.purpose not in statement_ai.PURPOSES:
                raise HTTPException(400, f"Row {choice.index + 1}: say where the transfer went")
            if choice.kind == "income" and (choice.source or "other") not in SOURCES:
                raise HTTPException(400, f"Row {choice.index + 1}: unknown income source")
            row.update(include=choice.include, kind=choice.kind,
                       category_id=choice.category_id if choice.kind == "expense" else None,
                       purpose=choice.purpose if choice.kind == "transfer" else None,
                       source=(choice.source or "other") if choice.kind == "income" else None)
            if choice.edited:
                remember(conn, payee_key(row), row["kind"], row["category_id"], row["purpose"], row["source"])
            if not row["include"]:
                continue
            if row["duplicate"] and row["index"] in shown_as_new:
                row["include"] = False  # another statement brought this row in since the review was opened
                skipped += 1
                continue
            counts[row["kind"]] += 1
            if message := messages.get(row["index"]):
                conn.execute("DELETE FROM expenses WHERE id=?", (message["id"],))
                conn.execute("UPDATE card_messages SET statement_id=? WHERE expense_id=?", (statement_id, message["id"]))
            base = {"id": new_id(), "date": row["date"], "amount": row["amount"],
                    "description": row["description"] or "Statement entry", "statement_id": statement_id}
            if row["kind"] == "transfer":
                insert(conn, "transfers", base | {"direction": row["direction"], "purpose": row["purpose"]})
            elif row["kind"] == "income":
                insert(conn, "income", base | {"source": row["source"]})
            else:
                category = categories.get(row["category_id"]) or fallback_category(conn)
                insert(conn, "expenses", base | {
                    # Money that comes back lowers the spending it belongs to.
                    "amount": row["amount"] if row["direction"] == "debit" else -row["amount"],
                    "category_id": category["id"], "wallet_id": category["wallet_id"], "type": None,
                    "line_type": row["line_type"], "installment_no": row["installment_no"],
                    "installment_total": row["installment_total"],
                    "subscription_id": _subscription(conn, row)})
        update(conn, "statements", statement_id, {"rows_json": json.dumps(rows, ensure_ascii=False)})
        if claimed["doc_type"] == "credit_card":
            left = sum(round_of(r["date"]) == claimed["period_end"][:7] for r in conn.execute(
                "SELECT date FROM expenses WHERE card_last4 IS NOT NULL"))
    _originals.pop(statement_id, None)
    return {"ok": True, "expenses": counts["expense"], "income": counts["income"], "transfers": counts["transfer"],
            "skipped_duplicates": skipped, "messages_left": left, "round": claimed["period_end"]}


@router.delete("/{statement_id}")
def delete_statement(statement_id: str):
    """Remove a statement and every row it brought in."""
    with get_db() as conn:
        if _find(conn, statement_id)["status"] == "processing":
            raise HTTPException(409, "This file is still being read")
        for table in ("expenses", "income", "transfers"):
            conn.execute(sql("DELETE FROM {table} WHERE statement_id=?", table=table), (statement_id,))
        conn.execute("DELETE FROM card_messages WHERE statement_id=?", (statement_id,))  # so that they can come back
        conn.execute("DELETE FROM statements WHERE id=?", (statement_id,))
    _originals.pop(statement_id, None)
    return {"ok": True}
