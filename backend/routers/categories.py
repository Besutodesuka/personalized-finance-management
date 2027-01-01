from fastapi import APIRouter, HTTPException

from db import get_db, insert, new_id, row_to_dict, update
from models import Category

router = APIRouter(prefix="/api/categories", tags=["categories"])


@router.get("")
def get_categories():
    with get_db() as conn:
        return [row_to_dict(r) for r in conn.execute("SELECT * FROM categories")]


@router.post("")
def create_category(cat: Category):
    item = {"id": new_id(), **cat.model_dump()}
    with get_db() as conn:
        insert(conn, "categories", item)
    return item


def take_expenses_along(conn, cat_id: str, old_wallet: str, new_wallet: str) -> None:
    """An expense that the owner put in another wallet than its category's stays there."""
    conn.execute("UPDATE expenses SET wallet_id=? WHERE category_id=? AND wallet_id=?", (new_wallet, cat_id, old_wallet))


@router.put("/{cat_id}")
def update_category(cat_id: str, cat: Category):
    with get_db() as conn:
        old = conn.execute("SELECT * FROM categories WHERE id=?", (cat_id,)).fetchone()
        if not old:
            raise HTTPException(404, "Category not found")
        data = cat.model_dump()
        if old["spend_type"] in (None, old["name"]):
            # A category that is its own group is renamed there too. The salary split finds two of them by name.
            data["spend_type"] = old["name"] if old["name"] in ("Parents", "Investment") else None
        r = update(conn, "categories", cat_id, data)
        take_expenses_along(conn, cat_id, old["wallet_id"], cat.wallet_id)
    return row_to_dict(r)


@router.delete("/{cat_id}")
def delete_category(cat_id: str):
    with get_db() as conn:
        conn.execute("DELETE FROM categories WHERE id=?", (cat_id,))
    return {"ok": True}
