from fastapi import APIRouter

from db import get_db
from routers.overview import cash_flow, load

router = APIRouter(prefix="/api/master-wallet", tags=["master-wallet"])


@router.get("")
def get_master_wallet():
    """Money in minus money out of every month. Nothing is stored, so only the items can change it (PRODUCT.md, R31)."""
    with get_db() as conn:
        expenses, income, transfers, _ = load(conn)
    months = cash_flow(expenses, income, transfers)
    total = {k: round(sum(m[k] for m in months), 2) for k in ("salary", "other_in", "spent", "card", "saved")}
    return total | {"balance": round(sum(m["left"] for m in months), 2)}
