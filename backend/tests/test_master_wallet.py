"""The master wallet: its balance follows from the items only (PRODUCT.md, R31)."""
import json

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
        "opening": 0, "salary": 0, "other_in": 8020, "spent": 0, "card": 700, "saved": 50, "balance": 7270}


@pytest.mark.parametrize("path", ["adjust", "refill"])
def test_r31_nothing_changes_the_balance_by_hand(client, path):
    assert client.post(f"/api/master-wallet/{path}", json={"amount": 100}).status_code == 404
    assert balance(client) == 0


# --- R34: it starts from what the account held before the first bank statement ---

def bank_statement(conn, id_, rows, status="imported"):
    """Rows are (date, direction, amount, running balance), oldest first as the bank prints them."""
    kept = [dict(zip(("date", "direction", "amount", "balance"), r)) for r in rows]
    insert(conn, "statements", {
        "id": id_, "created_at": "2026-12-31", "status": status, "provider": "claude", "filename": f"{id_}.pdf",
        "file_hash": id_, "doc_type": "bank", "bank": "KTB", "period_start": rows[0][0], "period_end": rows[-1][0],
        "rows_json": json.dumps(kept)})
    for r in kept if status == "imported" else ():
        insert(conn, "transfers", {"id": new_id(), "date": r["date"], "amount": r["amount"], "statement_id": id_,
                                   "direction": r["direction"], "description": "move", "purpose": "own_account"})


NOVEMBER = [("2026-11-02", "debit", 500, 9500), ("2026-11-30", "credit", 2000, 11500)]
DECEMBER = [("2026-12-03", "credit", 100, 11600), ("2026-12-28", "debit", 1600, 10000)]


def test_r34_balance_is_the_one_the_bank_printed_last(client):
    with get_db() as conn:
        bank_statement(conn, "nov", NOVEMBER)
        bank_statement(conn, "dec", DECEMBER)
    found = client.get("/api/master-wallet").json()
    assert (found["opening"], found["balance"]) == (10000, 10000)


def test_r34_an_older_statement_uploaded_later_gives_the_start(client):
    with get_db() as conn:
        bank_statement(conn, "dec", DECEMBER)
    assert client.get("/api/master-wallet").json() | {"saved": 0} == {
        "opening": 11500, "salary": 0, "other_in": 100, "spent": 0, "card": 1600, "saved": 0, "balance": 10000}
    with get_db() as conn:
        bank_statement(conn, "nov", NOVEMBER)
    assert balance(client) == 10000


def test_r34_an_item_added_by_hand_counts_only_from_the_first_statement_on(client, category_id, wallet_id):
    with get_db() as conn:
        bank_statement(conn, "nov", NOVEMBER)
    body = {"amount": 300, "description": "lunch", "category_id": category_id, "wallet_id": wallet_id}
    sent(client.post("/api/expenses", json=body | {"date": "2026-10-31"}))
    assert balance(client) == 11500  # the bank had already taken it out of the starting amount
    sent(client.post("/api/expenses", json=body | {"date": "2026-12-01"}))
    assert balance(client) == 11200


def test_r34_a_card_statement_or_an_unfinished_one_gives_no_start(client):
    with get_db() as conn:
        bank_statement(conn, "nov", NOVEMBER, status="review")
        insert(conn, "statements", {
            "id": "card", "created_at": "2026-12-18", "status": "imported", "provider": "claude", "filename": "x.pdf",
            "file_hash": "x", "doc_type": "credit_card", "period_end": "2026-12-18",
            "rows_json": json.dumps([{"date": "2026-12-01", "direction": "debit", "amount": 5, "balance": None}])})
    assert balance(client) == 0


def test_r34_deleting_the_statement_takes_its_start_along(client):
    with get_db() as conn:
        bank_statement(conn, "nov", NOVEMBER)
    sent(client.delete("/api/statements/nov"))
    assert balance(client) == 0
