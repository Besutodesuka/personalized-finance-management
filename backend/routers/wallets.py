from fastapi import APIRouter, HTTPException

from db import get_db, insert, new_id, row_to_dict, update
from models import Wallet, WalletCategories
from routers.categories import take_expenses_along

router = APIRouter(prefix="/api/wallets", tags=["wallets"])


@router.get("")
def get_wallets():
    with get_db() as conn:
        return [row_to_dict(r) for r in conn.execute("SELECT * FROM wallets")]


@router.post("")
def create_wallet(wallet: Wallet):
    item = {"id": new_id(), **wallet.model_dump()}
    with get_db() as conn:
        insert(conn, "wallets", item)
    return item


@router.put("/{wallet_id}")
def update_wallet(wallet_id: str, wallet: Wallet):
    with get_db() as conn:
        r = update(conn, "wallets", wallet_id, wallet.model_dump())
    if not r:
        raise HTTPException(404, "Wallet not found")
    return row_to_dict(r)


@router.put("/{wallet_id}/categories")
def choose_categories(wallet_id: str, body: WalletCategories):
    """Put exactly these categories in the wallet. One that was in it and is left out has no wallet any more."""
    chosen = set(body.category_ids)
    with get_db() as conn:
        if not conn.execute("SELECT 1 FROM wallets WHERE id=?", (wallet_id,)).fetchone():
            raise HTTPException(404, "Wallet not found")
        now_in = {r["id"]: r["wallet_id"] for r in conn.execute("SELECT id, wallet_id FROM categories")}
        if chosen - set(now_in):
            raise HTTPException(400, "One of those categories no longer exists")
        for cat_id, old in now_in.items():
            if (cat_id in chosen) == (old == wallet_id):
                continue
            new = wallet_id if cat_id in chosen else ""
            update(conn, "categories", cat_id, {"wallet_id": new})
            take_expenses_along(conn, cat_id, old, new)
    return {"ok": True}


@router.delete("/{wallet_id}")
def delete_wallet(wallet_id: str):
    with get_db() as conn:
        conn.execute("DELETE FROM wallets WHERE id=?", (wallet_id,))
    return {"ok": True}
