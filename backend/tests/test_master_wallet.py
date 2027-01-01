"""The master wallet: its balance follows from the items only (PRODUCT.md, R31)."""
import pytest

from db import get_db, insert, new_id


def balance(client):
    return client.get("/api/master-wallet").json()["balance"]


def sent(resp):
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_r31_empty_books_balance_is_zero(client):
    assert balance(client) == 0


def test_r31_adding_changing_and_deleting_an_expense_moves_the_balance(client, category_id, wallet_id):
    body = {"date": "2026-12-05", "amount": 300, "description": "lunch", "category_id": category_id, "wallet_id": wallet_id}
    expense = sent(client.post("/api/expenses", json=body))
    assert balance(client) == -300
    sent(client.put(f"/api/expenses/{expense['id']}", json=body | {"amount": 100}))
    assert balance(client) == -100
    sent(client.delete(f"/api/expenses/{expense['id']}"))
    assert balance(client) == 0


def test_r31_adding_and_deleting_income_moves_the_balance(client):
    income = sent(client.post("/api/income", json={"date": "2026-12-31", "amount": 5000, "description": "pay",
                                                   "source": "salary"}))
    assert balance(client) == 5000
    sent(client.delete(f"/api/income/{income['id']}"))
    assert balance(client) == 0


def test_r31_counts_every_month_and_the_card_bill_once(client, category_id, wallet_id):
    with get_db() as conn:
        insert(conn, "statements", {
            "id": "card", "created_at": "2026-12-18", "status": "imported", "provider": "claude", "filename": "x.pdf",
            "file_hash": "x", "doc_type": "credit_card", "period_end": "2026-12-18"})
        for month in range(1, 9):  # more months than the cash flow plot shows
            insert(conn, "income", {"id": new_id(), "date": f"2026-{month:02d}-01", "amount": 1000,
                                    "description": "in", "source": "other"})
        insert(conn, "expenses", {"id": new_id(), "date": "2026-12-01", "amount": 700, "description": "on the card",
                                  "category_id": category_id, "wallet_id": wallet_id, "statement_id": "card"})
        for purpose, direction, amount in (("card_payment", "debit", 700), ("savings", "debit", 50),
                                           ("own_account", "credit", 20)):
            insert(conn, "transfers", {"id": new_id(), "date": "2026-12-20", "amount": amount, "direction": direction,
                                       "description": "move", "purpose": purpose})
    assert client.get("/api/master-wallet").json() == {
        "salary": 0, "other_in": 8020, "spent": 0, "card": 700, "saved": 50, "balance": 7270}


@pytest.mark.parametrize("path", ["adjust", "refill"])
def test_r31_nothing_changes_the_balance_by_hand(client, path):
    assert client.post(f"/api/master-wallet/{path}", json={"amount": 100}).status_code == 404
    assert balance(client) == 0
