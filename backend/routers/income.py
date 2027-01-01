"""Income router — the money-in counterpart to expenses.

Kept as its own table rather than negative expenses so every existing budget,
dashboard and wallet calculation keeps its meaning.
"""
from typing import Optional

from fastapi import APIRouter, HTTPException

from db import get_db, insert, new_id, row_to_dict, update
from models import Income

router = APIRouter(prefix="/api/income", tags=["income"])

SOURCES = {"salary", "transfer", "refund", "interest", "investment", "other"}


def validate(data: dict) -> dict:
    """Shared by this router and the statement importer, so both reject the same
    things. Returns the cleaned field dict."""
    source = (data.get("source") or "other").lower()
    if source not in SOURCES:
        raise HTTPException(400, f"Invalid source '{source}'. Must be one of: {', '.join(sorted(SOURCES))}")
    if data.get("amount") is None or data["amount"] <= 0:
        raise HTTPException(400, "amount must be > 0")
    return {
        "date": data["date"],
        "amount": data["amount"],
        "description": (data.get("description") or "").strip() or "Income",
        "source": source,
        "wallet_id": data.get("wallet_id") or None,
        "for_month": data.get("for_month") if source == "salary" else None,
    }


@router.get("")
def get_income(month: Optional[str] = None, source: Optional[str] = None):
    with get_db() as conn:
        return [row_to_dict(r) for r in conn.execute(
            "SELECT * FROM income WHERE date LIKE ? AND (? IS NULL OR source=?) ORDER BY date DESC",
            (f"{month or ''}%", source or None, source))]


@router.post("")
def create_income(body: Income):
    item = {"id": new_id(), **validate(body.model_dump())}
    with get_db() as conn:
        insert(conn, "income", item)
    return item


@router.put("/{income_id}")
def update_income(income_id: str, body: Income):
    with get_db() as conn:
        r = update(conn, "income", income_id, validate(body.model_dump()))
    if not r:
        raise HTTPException(404, "Income not found")
    return row_to_dict(r)


@router.delete("/{income_id}")
def delete_income(income_id: str):
    with get_db() as conn:
        conn.execute("DELETE FROM income WHERE id=?", (income_id,))
    return {"ok": True}
