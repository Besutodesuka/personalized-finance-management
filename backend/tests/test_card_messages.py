"""Card purchases from the bank's SMS (PRODUCT.md, R35). Every message here is made up."""
import json

import pytest

from db import get_db, insert

LUNCH = "ท่านใช้บัตร X-1234@NOODLE HOUSE 120.00บ. 20/12/26 12:19 น."
TRAIN = "ท่านใช้บัตร X-1234@MRT-BEM 25.00บ. 21/12/26 02:30 น."
CHAIR = "ท่านใช้บัตร X-1234@CHAIR SHOP 12,000.00บ. 22/12/26 18:05 น."


def send(client, *texts):
    r = client.post("/api/card-messages", json={"text": "\n".join(texts)})
    assert r.status_code == 200, r.text
    return r.json()


def expenses(client, month="2026-12"):
    return sorted(client.get(f"/api/expenses?month={month}").json(), key=lambda e: (e["date"], e["description"]))


def statement(id_, doc_type, start, end, rows=(), status="imported"):
    with get_db() as conn:
        insert(conn, "statements", {
            "id": id_, "created_at": end, "status": status, "provider": "local", "filename": f"{id_}.pdf",
            "file_hash": id_, "doc_type": doc_type, "period_start": start, "period_end": end,
            "rows_json": json.dumps(list(rows))})


def line(index, date, description, amount, **more):
    return {"index": index, "date": date, "description": description, "amount": amount, "direction": "debit",
            "kind": "expense", "category_id": None, "purpose": None, "source": None, "line_type": "purchase",
            "installment_no": None, "installment_total": None, "balance": None, "matched_by": None,
            "duplicate": False, "include": True} | more


def take_in(client, id_, rows):
    r = client.post(f"/api/statements/{id_}/import", json={"rows": [
        {k: row[k] for k in ("index", "include", "kind", "category_id", "purpose", "source")} for row in rows]})
    assert r.status_code == 200, r.text
    return r.json()


def test_r35_a_message_becomes_a_card_expense_in_its_round(client):
    assert send(client, LUNCH, CHAIR) == {"added": 2}
    lunch, chair = expenses(client)
    assert (lunch["date"], lunch["amount"], lunch["description"], lunch["on_card"]) == (
        "2026-12-20", 120, "NOODLE HOUSE", True)
    assert chair["amount"] == 12000
    round_ = client.get("/api/overview?round=2027-01").json()
    assert (round_["spent"], round_["spent_on_card"]) == (12120, 12120)
    assert client.get("/api/master-wallet").json()["balance"] == 0


def test_r35_the_category_comes_from_a_rule_or_from_last_time(client):
    names = {c["id"]: c["name"] for c in client.get("/api/categories").json()}
    send(client, TRAIN, LUNCH)
    lunch, train = expenses(client)
    assert names[train["category_id"]] == "Transport"
    assert lunch["category_id"] not in names  # Uncategorized is made when it is first needed
    dining = next(i for i, n in names.items() if n == "Dining Out")
    client.post("/api/expenses/suggestions/apply", json={"choices": [
        {"expense_ids": [lunch["id"]], "category_id": dining, "edited": True}]})
    send(client, LUNCH.replace("20/12/26", "23/12/26"))
    assert expenses(client)[-1]["category_id"] == dining


def test_r35_the_same_messages_again_add_nothing_even_after_a_delete(client):
    send(client, LUNCH, LUNCH)
    assert len(expenses(client)) == 1
    client.delete(f"/api/expenses/{expenses(client)[0]['id']}")
    assert send(client, LUNCH) == {"added": 0}
    assert expenses(client) == []


def test_r35_two_rides_for_the_same_price_on_one_day_are_two(client):
    assert send(client, TRAIN, TRAIN.replace("02:30", "02:31")) == {"added": 2}


@pytest.mark.parametrize("text", [
    "ท่านใช้บัตร X-1234@MRT-BEM 0.00บ. 27/12/26 14:23 น.",
    "บ/ชX9876 วันที่ 28/12 เวลา 06:00 เงินในบ/ชใช้ได้ 500.00 บ",
    "OTP 123456 for X-1234@SHOP 100.00บ. 20/12/26 12:19",
    "ท่านใช้บัตร X-1234@SHOP 100.00บ. 99/99/26 12:19 น.",
    "",
])
def test_r35_other_messages_are_left_out(client, text):
    assert send(client, text) == {"added": 0}
    with get_db() as conn:
        assert conn.execute("SELECT count(*) FROM card_messages").fetchone()[0] == 0


def test_r35_messages_from_before_the_books_start_wait_for_an_older_statement(client):
    statement("dec", "bank", "2026-12-21", "2026-12-31")
    assert send(client, LUNCH, TRAIN) == {"added": 1}
    statement("nov", "bank", "2026-11-01", "2026-12-20")
    assert send(client, LUNCH, TRAIN) == {"added": 1}


def test_r35_the_bill_takes_the_place_of_its_messages(client):
    send(client, LUNCH, CHAIR, TRAIN)
    dining = next(c for c in client.get("/api/categories").json() if c["name"] == "Dining Out")
    lunch = expenses(client)[0]
    client.put(f"/api/expenses/{lunch['id']}", json={
        k: lunch[k] for k in ("date", "amount", "description", "type")} | {
        "category_id": dining["id"], "wallet_id": dining["wallet_id"]})
    rows = [line(0, "2026-12-21", "NOODLE HOUSE BANGKOK", 120, category_id=dining["id"]),
            line(1, "2026-12-22", "CHAIR SHOP", 1200, line_type="installment", installment_no=1, installment_total=10)]
    statement("bill", "credit_card", None, "2027-01-18", rows, status="review")
    assert take_in(client, "bill", rows)["messages_left"] == 1  # the train ride
    found = expenses(client)
    assert [(e["description"], e["amount"]) for e in found] == [
        ("MRT-BEM", 25), ("NOODLE HOUSE BANGKOK", 120), ("CHAIR SHOP", 1200)]
    assert send(client, LUNCH, CHAIR, TRAIN) == {"added": 0}


def test_r35_without_the_bill_its_messages_can_come_back(client):
    send(client, LUNCH)
    rows = [line(0, "2026-12-20", "NOODLE HOUSE", 120)]
    statement("bill", "credit_card", None, "2027-01-18", rows, status="review")
    take_in(client, "bill", rows)
    assert len(expenses(client)) == 1
    client.delete("/api/statements/bill")
    assert expenses(client) == []
    assert send(client, LUNCH) == {"added": 1}


def test_r35_a_message_that_comes_after_its_bill_is_not_added(client):
    statement("bill", "credit_card", None, "2027-01-18")
    assert send(client, LUNCH) == {"added": 0}
    client.delete("/api/statements/bill")
    assert send(client, LUNCH) == {"added": 1}


def test_r35_a_bank_row_of_the_same_price_is_not_taken_for_the_card_purchase(client):
    from routers.statements import _mark_duplicates
    send(client, LUNCH)
    rows = [line(0, "2026-12-20", "NOODLE HOUSE", 120, line_type=None)]
    with get_db() as conn:
        _mark_duplicates(conn, rows)
    assert rows[0]["duplicate"] is False
