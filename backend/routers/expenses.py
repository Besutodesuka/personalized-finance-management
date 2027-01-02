from typing import Optional

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel

import slips
import statement_ai
import statement_parser
from ai_provider import AIError
from db import get_db, insert, new_id, row_to_dict, sql, update
from models import Expense, NewExpense
from payees import apply_remembered, expense_key, remember
from routers.statements import FALLBACK_CATEGORY

router = APIRouter(prefix="/api/expenses", tags=["expenses"])

MAX_PHOTO_BYTES = 20 * 1024 * 1024

# Only expenses without a category, which includes those whose category was deleted. The last value is FALLBACK_CATEGORY.
UNSORTED = ("SELECT * FROM expenses WHERE COALESCE(line_type, '') NOT IN ('interest', 'fee') AND category_id NOT IN "
            "(SELECT id FROM categories WHERE lower(name) <> lower(?)) ORDER BY date, id")
SORT = ("UPDATE expenses SET category_id=?, wallet_id=? WHERE id=? AND category_id NOT IN "
        "(SELECT id FROM categories WHERE lower(name) <> lower(?)) RETURNING *")
TAKE_OUT = ("DELETE FROM expenses WHERE id=? AND category_id NOT IN "
            "(SELECT id FROM categories WHERE lower(name) <> lower(?)) RETURNING *")


class Choice(BaseModel):
    """A category, or the purpose of money that moved but was not spent."""
    expense_ids: list[str]
    category_id: Optional[str] = None
    purpose: Optional[str] = None
    edited: bool = False  # the owner picked or changed it, so it is remembered for this payee


class Choices(BaseModel):
    choices: list[Choice]


def to_transfer(conn, expense, purpose: str) -> None:
    """Store an expense that was taken out of the spending as money that only moved."""
    insert(conn, "transfers", {
        "id": expense["id"], "date": expense["date"], "amount": abs(expense["amount"]),
        "direction": "debit" if expense["amount"] >= 0 else "credit", "description": expense["description"],
        "purpose": purpose, "statement_id": expense["statement_id"]})


def _real_categories(conn) -> list[dict]:
    return [row_to_dict(r) for r in conn.execute("SELECT * FROM categories")
            if r["name"].lower() != FALLBACK_CATEGORY.lower()]


@router.get("")
def get_expenses(month: Optional[str] = None, wallet_id: Optional[str] = None):
    query = ("SELECT *, card_last4 IS NOT NULL OR statement_id IN "
             "(SELECT id FROM statements WHERE doc_type='credit_card') AS on_card "
             "FROM expenses WHERE 1=1")
    params: list = []
    if month:
        query += " AND date LIKE ?"
        params.append(f"{month}%")
    if wallet_id:
        query += " AND wallet_id=?"
        params.append(wallet_id)
    with get_db() as conn:
        return [row_to_dict(r) | {"on_card": bool(r["on_card"])} for r in conn.execute(query, params)]


def refuse_known_slip(conn, slip_ref: Optional[str], day: Optional[str]) -> None:
    """The day counts too, because some bills print the customer's number as the reference, every month."""
    saved = conn.execute("SELECT description FROM expenses WHERE slip_ref=? AND date=?", (slip_ref, day)).fetchone()
    if saved:
        raise HTTPException(409, f"This slip is already in your expenses: {saved['description']}")


@router.post("/slip")
def read_slip(file: UploadFile = File(...)):
    """Read a photo of a payment slip. Nothing is saved: the owner checks the result first."""
    raw = file.file.read(MAX_PHOTO_BYTES + 1)
    if len(raw) > MAX_PHOTO_BYTES:
        raise HTTPException(400, "Photo too large (max 20 MB)")
    try:
        slip = slips.parse(slips.recognize(raw))
    except slips.NoReader as e:
        raise HTTPException(503, str(e)) from e
    except slips.SlipError as e:
        raise HTTPException(400, str(e)) from e
    with get_db() as conn:
        refuse_known_slip(conn, slip["slip_ref"], slip["date"])
        already = [r["description"] for table in ("expenses", "transfers") for r in conn.execute(
            sql("SELECT description FROM {table} WHERE date=? AND round(amount, 2)=?", table=table),
            (slip["date"], slip["amount"]))]
    return slip | {"already": already}


@router.post("")
def create_expense(expense: NewExpense):
    item = {"id": new_id(), **expense.model_dump()}
    with get_db() as conn:
        refuse_known_slip(conn, item.get("slip_ref"), item["date"])
        insert(conn, "expenses", item)
    return item


@router.put("/{expense_id}")
def update_expense(expense_id: str, expense: Expense):
    with get_db() as conn:
        r = update(conn, "expenses", expense_id, expense.model_dump())
    if not r:
        raise HTTPException(404, "Expense not found")
    return row_to_dict(r)


@router.delete("/{expense_id}")
def delete_expense(expense_id: str):
    with get_db() as conn:
        conn.execute("DELETE FROM expenses WHERE id=?", (expense_id,))
    return {"ok": True}


@router.post("/suggestions")
def suggest_categories():
    """A category for each payee that has none yet. Writes nothing; the owner reviews it first."""
    groups: dict[str, list] = {}
    with get_db() as conn:
        categories = _real_categories(conn)
        for e in conn.execute(UNSORTED, (FALLBACK_CATEGORY,)):
            groups.setdefault(expense_key(e), []).append(e)
        rows = [{"index": i, "description": found[0]["description"], "amount": abs(found[0]["amount"]),
                 "direction": key.split(":")[0], "category_id": None, "purpose": None, "matched_by": None}
                for i, (key, found) in enumerate(groups.items())]
        apply_remembered(conn, rows, {c["id"] for c in categories})
    statement_parser.apply_rules([r for r in rows if not r["matched_by"]], categories)

    error, by_name = None, {c["name"]: c["id"] for c in categories}
    unknown = [r for r in rows if not r["matched_by"] and r["direction"] == "debit"]
    try:
        # Always the model on this Mac: these are whole months of spending, not one uploaded file.
        decisions = statement_ai.classify_bank(unknown, sorted(by_name), "local")
    except AIError as e:
        decisions, error = {}, str(e)
    for row in unknown:
        answer = decisions.get(row["index"], {})
        if answer.get("kind") == "expense" and answer.get("category") in by_name:
            row.update(category_id=by_name[answer["category"]], matched_by="ai")

    return {"ai_error": error, "suggestions": sorted(({
        "payee": key, "description": row["description"], "total": round(sum(e["amount"] for e in found), 2),
        "category_id": row["category_id"], "purpose": row["purpose"],
        "matched_by": row["matched_by"] if row["category_id"] or row["purpose"] else None,
        "expenses": [{k: e[k] for k in ("id", "date", "amount", "description")} for e in found],
    } for row, (key, found) in zip(rows, groups.items())), key=lambda s: -abs(s["total"]))}


@router.post("/suggestions/apply")
def apply_suggestions(body: Choices):
    """Save the ticked choices. All or nothing, and never over a category set since the scan."""
    updated = skipped = 0
    with get_db() as conn:
        categories = {c["id"]: c for c in _real_categories(conn)}
        for choice in body.choices:
            category = categories.get(choice.category_id)
            if choice.purpose and (choice.category_id or choice.purpose not in statement_ai.PURPOSES):
                raise HTTPException(400, "Choose one category, or one kind of transfer. Nothing was changed.")
            if not choice.purpose and not category:
                raise HTTPException(400, "One of the chosen categories no longer exists. Nothing was changed.")
            for expense_id in choice.expense_ids:
                if choice.purpose:
                    row = conn.execute(TAKE_OUT, (expense_id, FALLBACK_CATEGORY)).fetchone()
                    if row:
                        to_transfer(conn, row, choice.purpose)
                else:
                    row = conn.execute(SORT, (category["id"], category["wallet_id"], expense_id, FALLBACK_CATEGORY)).fetchone()
                updated, skipped = updated + bool(row), skipped + (not row)
                if row and choice.edited:
                    remember(conn, expense_key(row), "transfer" if choice.purpose else "expense",
                             choice.category_id, choice.purpose)
    return {"ok": True, "updated": updated, "skipped": skipped}
