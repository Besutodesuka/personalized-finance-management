"""Card purchases from the bank's SMS (PRODUCT.md, R35). Every message here is made up."""
import json

import pytest

import card_reader
from db import get_db, insert

LUNCH = "ท่านใช้บัตร X-1234@NOODLE HOUSE 120.00บ. 20/12/26 12:19 น."
TRAIN = "ท่านใช้บัตร X-1234@MRT-BEM 25.00บ. 21/12/26 02:30 น."
CHAIR = "ท่านใช้บัตร X-1234@CHAIR SHOP 12,000.00บ. 22/12/26 18:05 น."


@pytest.fixture(autouse=True)
def mac(monkeypatch):
    """Stands in for the Mac: `found` is what the reader says, `opened` counts how often Settings was opened."""
    class Mac:
        found, opened, built = {"state": "ok", "messages": 0, "purchases": []}, 0, 0

        def read(self):
            if isinstance(self.found, Exception):
                raise self.found
            return self.found

        def build(self):
            self.built += 1

        def ask_for_access(self):
            self.opened += 1

    fake = Mac()
    monkeypatch.setattr(card_reader, "AVAILABLE", True)
    for name in ("read", "build", "ask_for_access"):
        monkeypatch.setattr(card_reader, name, getattr(fake, name))
    return fake


def press(client, button):
    r = client.post(f"/api/card-reader/{button}")
    assert r.status_code == 200, r.text
    return r.json()


def send(client, *texts):
    """The reader finds these messages."""
    card_reader.read.__self__.found = {"state": "ok", "messages": len(texts), "purchases": list(texts)}
    return {"added": press(client, "connect")["added"]}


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


def test_r35_nothing_is_read_before_the_owner_connects(client, mac):
    mac.found = {"state": "ok", "messages": 1, "purchases": [LUNCH]}
    assert client.get("/api/card-reader").json() == {"available": True, "state": "off"}
    assert press(client, "check")["state"] == "off"
    assert expenses(client) == []


def test_r35_the_first_click_opens_settings_and_the_switch_is_noticed(client, mac):
    mac.found = {"state": "no_access", "messages": 0, "purchases": []}
    assert press(client, "connect")["state"] == "no_access"
    assert (mac.built, mac.opened) == (1, 1)
    assert press(client, "check")["state"] == "no_access"
    assert mac.opened == 1  # looking again must not open more windows
    gate = TRAIN.replace("25.00", "0.00")  # not a purchase, so it is not counted as one
    mac.found = {"state": "ok", "messages": 3, "purchases": [LUNCH, CHAIR, gate]}
    now = press(client, "check")
    assert (now["state"], now["messages"], now["purchases"], now["added"]) == ("ok", 3, 2, 2)
    assert client.get("/api/card-reader").json() == now
    assert len(expenses(client)) == 2


def test_r35_no_message_of_the_bank_is_said(client, mac):
    mac.found = {"state": "no_messages", "messages": 0, "purchases": []}
    assert press(client, "connect")["state"] == "no_messages"
    assert mac.opened == 0


def test_r35_a_read_that_fails_keeps_the_last_good_one(client, mac):
    send(client, LUNCH)
    good = client.get("/api/card-reader").json()
    mac.found = ValueError("no answer")
    now = press(client, "check")
    assert now == good | {"state": "failed"}
    assert len(expenses(client)) == 1


def test_r35_disconnect_stops_the_reading_and_keeps_the_expenses(client, mac):
    send(client, LUNCH)
    assert client.delete("/api/card-reader").json()["state"] == "off"
    mac.found = {"state": "ok", "messages": 1, "purchases": [CHAIR]}
    press(client, "check")
    assert [e["description"] for e in expenses(client)] == ["NOODLE HOUSE"]


def test_r35_a_reader_that_cannot_be_built_is_said(client, mac, monkeypatch):
    def broken():
        raise FileNotFoundError("swiftc")
    monkeypatch.setattr(card_reader, "build", broken)
    r = client.post("/api/card-reader/connect")
    assert r.status_code == 503 and "xcode-select --install" in r.json()["detail"]
    assert client.get("/api/card-reader").json()["state"] == "off"


def test_r35_another_computer_than_a_mac_is_refused(client, monkeypatch):
    monkeypatch.setattr(card_reader, "AVAILABLE", False)
    assert client.get("/api/card-reader").json() == {"available": False, "state": "off"}
    assert client.post("/api/card-reader/connect").status_code == 409


@pytest.mark.parametrize("button", ["connect", "check"])
def test_r35_another_website_cannot_press_the_button(client, mac, button):
    for site in ("cross-site", "same-site"):
        assert client.post(f"/api/card-reader/{button}", headers={"Sec-Fetch-Site": site}).status_code == 403
    assert mac.built == 0
    assert client.post(f"/api/card-reader/{button}", headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200


def test_r35_an_ai_cannot_press_the_button():
    import asyncio

    import tools
    names = [t.name for t in asyncio.run(tools.mcp.list_tools())]
    assert names and not [n for n in names if "reader" in n or "message" in n or "connect" in n]


def test_r35_says_how_many_card_messages_it_could_not_read(client):
    """A purchase that is dropped in silence would make the amount to pay too low."""
    send(client, LUNCH, TRAIN.replace("25.00", "0.00"), "ท่านใช้บัตร X-1234@SOME SHOP 20.00USD 20/12/26 12:19 น.")
    reader = client.get("/api/card-reader").json()
    assert (reader["purchases"], reader["unread"]) == (1, 1)


def test_r35_the_log_shows_the_form_of_such_a_message_and_nothing_private():
    from card_messages import form
    assert form("ใช้บัตร X-1234@ร้าน Some Shop 20.00USD 20/12/26 12:19") == "ใช้บัตร X-9@ก A A 9.9USD 9/9/9 9:9"
