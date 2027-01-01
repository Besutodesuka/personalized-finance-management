import json

from fastapi import APIRouter

from db import get_db
from routers.overview import cash_flow, load

router = APIRouter(prefix="/api/master-wallet", tags=["master-wallet"])


def _start(statements: list[dict]) -> tuple[float, str]:
    """What the account held before its first imported statement, and the first day of that statement."""
    # shortcut: one bank account; keep a start for each account once bank statements store their account number.
    firsts = [rows[0] for s in statements if s["doc_type"] == "bank" and (rows := json.loads(s["rows_json"] or "[]"))]
    row = min((r for r in firsts if r.get("balance") is not None), key=lambda r: r["date"], default=None)
    if not row:
        return 0.0, ""
    return row["balance"] - (row["amount"] if row["direction"] == "credit" else -row["amount"]), row["date"]


@router.get("")
def get_master_wallet():
    """What the account held at the start, plus money in, minus money out of every month.

    Nothing is stored, so only the items and the statements can change it (PRODUCT.md, R31 and R34).
    """
    with get_db() as conn:
        *items, statements = load(conn)
    opening, first_day = _start(statements)
    # The bank had already counted what happened before the first statement.
    months = cash_flow(*([r for r in rows if r["statement_id"] or r["date"] >= first_day] for rows in items))
    total = {k: round(sum(m[k] for m in months), 2) for k in ("salary", "other_in", "spent", "card", "saved")}
    return {"opening": round(opening, 2)} | total | {"balance": round(opening + sum(m["left"] for m in months), 2)}
