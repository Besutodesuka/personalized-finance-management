"""The card-round overview. Requirement IDs are in PRODUCT.md."""
import pytest

from db import get_db, insert, new_id
from rounds import bounds, round_of


@pytest.fixture
def book(client):
    """Write rows straight to the tables, so these tests do not depend on parsing."""
    cats = {c["name"]: c for c in client.get("/api/categories").json()}

    class Book:
        def card(self, end, due=0, prev=0, paid=0, interest=0, fees=0, due_date=None):
            sid = new_id()
            with get_db() as conn:
                insert(conn, "statements", {
                    "id": sid, "created_at": end, "status": "imported", "provider": "claude",
                    "filename": "x.pdf", "file_hash": sid, "doc_type": "credit_card", "bank": "bbl",
                    "account_last4": "1234", "period_end": end, "due_date": due_date,
                    "previous_balance": prev, "payments": paid, "interest": interest, "fees": fees,
                    "total_due": due, "minimum_due": due / 10})
            return sid

        def bank(self, end):
            sid = self.card(end)
            with get_db() as conn:
                conn.execute("UPDATE statements SET doc_type='bank', bank='ktb', total_due=NULL WHERE id=?", (sid,))
            return sid

        def spend(self, date, amount, category="Dining Out", sid=None, line_type="purchase", no=None, total=None,
                  desc="shop"):
            with get_db() as conn:
                insert(conn, "expenses", {
                    "id": new_id(), "date": date, "amount": amount, "description": desc,
                    "category_id": cats[category]["id"], "wallet_id": cats[category]["wallet_id"],
                    "type": "planned", "statement_id": sid, "line_type": line_type,
                    "installment_no": no, "installment_total": total})

        def move(self, date, amount, purpose, sid=None, direction="debit"):
            with get_db() as conn:
                insert(conn, "transfers", {"id": new_id(), "date": date, "amount": amount, "direction": direction,
                                           "description": "move", "purpose": purpose, "statement_id": sid})

        def earn(self, date, amount, source="salary", sid=None):
            with get_db() as conn:
                insert(conn, "income", {"id": new_id(), "date": date, "amount": amount, "description": "in",
                                        "source": source, "statement_id": sid})

    return Book()


def view(client, month, today="2027-02-10"):
    resp = client.get(f"/api/overview?round={month}&today={today}")
    assert resp.status_code == 200, resp.text
    return resp.json()


# --- R8: a month is a card round ---

@pytest.mark.parametrize("date, month", [
    ("2026-12-18", "2026-12"), ("2026-12-19", "2027-01"), ("2026-11-19", "2026-12"), ("2026-11-18", "2026-11"),
])
def test_r8_round_follows_the_cut_off(date, month):
    assert round_of(date) == month


def test_r8_round_bounds():
    assert bounds("2027-01") == ("2026-12-19", "2027-01-18")


@pytest.mark.parametrize("date", ["2026-12-01", "2026-12-19", "2026-12-31"])
def test_r8_bank_spending_follows_the_calendar(client, book, date):
    book.spend(date, 70)
    assert view(client, "2026-12")["spent"] == 70
    assert view(client, "2027-01")["spent"] == 0


def test_r8_card_line_belongs_to_the_month_its_bill_closes_in(client, book):
    december, january = book.card("2026-12-18", due=1000), book.card("2027-01-18", due=5)
    book.spend("2026-08-01", 1000, sid=december, line_type="installment", no=5, total=10)
    book.spend("2026-11-19", 20, sid=december)
    book.spend("2026-12-18", 3, sid=december)
    book.spend("2026-12-19", 5, sid=january)
    assert view(client, "2026-12")["spent"] == 1023
    assert view(client, "2027-01")["spent"] == 5


def test_r28_says_which_days_are_counted(client):
    d = view(client, "2026-12")
    assert (d["start"], d["end"], d["days"]) == ("2026-12-01", "2026-12-31", 31)
    assert (d["card_start"], d["card_end"]) == ("2026-11-19", "2026-12-18")
    assert view(client, "2027-02")["end"] == "2027-02-28"


def test_r8_opens_on_the_latest_month_with_data(client, book):
    book.spend("2026-11-30", 10)
    assert client.get("/api/overview?today=2027-02-10").json()["round"] == "2026-11"


def test_r8_opens_on_the_latest_card_bill_not_the_open_month(client, book):
    book.card("2026-12-18", due=100)
    book.spend("2027-01-03", 10)
    d = client.get("/api/overview?today=2027-01-05").json()
    assert (d["round"], d["rounds"], d["is_open"]) == ("2026-12", ["2026-12", "2027-01"], False)


def test_r8_empty_app_still_answers(client):
    d = client.get("/api/overview?today=2026-12-27").json()
    assert (d["round"], d["is_open"]) == ("2026-12", True)
    assert (d["spent"], d["cash_flow"]) == (0, [])


def test_r8_bad_round_is_refused(client):
    assert client.get("/api/overview?round=garbage").status_code == 422


# --- R12: like for like ---

def test_r12_compares_the_same_number_of_days(client, book):
    book.spend("2026-11-02", 100)
    book.spend("2026-11-28", 900)
    book.spend("2026-12-12", 300)   # the last data we have
    d = view(client, "2026-12")
    assert d["through_day"] == 12
    assert d["previous_same_day"] == 100
    assert d["previous_spent"] == 1000


def test_r12_a_closed_card_bill_compares_in_full(client, book):
    book.spend("2026-11-15", 900, sid=book.card("2026-11-18", due=900))
    book.spend("2026-11-30", 300, sid=book.card("2026-12-18", due=300))
    d = view(client, "2026-12")
    assert (d["through_day"], d["previous_same_day"]) == (18, 900)


def test_r12_a_card_bill_does_not_complete_the_bank_month(client, book):
    """The card closes on the 18th. The bank data decides how far the rest of the month is known."""
    book.card("2026-12-18", due=300)
    book.spend("2026-11-25", 400)
    book.spend("2026-12-20", 10)
    d = view(client, "2026-12")
    assert (d["through_day"], d["previous_same_day"]) == (20, 0)


def test_r12_running_total_ends_at_the_amount_spent(client, book):
    book.spend("2026-12-02", 100)
    book.spend("2026-12-04", 50)
    pace = [p["current"] for p in view(client, "2026-12")["pace"] if p["current"] is not None]
    assert pace == [0, 100, 100, 150]


def test_r12_a_card_purchase_before_the_first_stands_on_day_one(client, book):
    book.spend("2026-11-25", 80, sid=book.card("2026-12-18", due=80))
    assert view(client, "2026-12")["pace"][0]["current"] == 80


def test_r12_says_when_the_previous_month_is_incomplete(client, book):
    book.spend("2026-11-10", 5, sid=book.bank("2026-11-18"))
    book.spend("2026-11-30", 300, sid=book.card("2026-12-18", due=300))
    assert view(client, "2026-12")["previous_missing"] == ["credit_card"]


# --- R5: types ---

def test_r5_food_groups_its_categories_and_compares(client, book):
    book.spend("2026-11-05", 50, "Cafe")
    book.spend("2026-11-25", 999, "Cafe")   # later than day 12, so not like for like
    book.spend("2026-12-12", 200, "Dining Out")
    book.spend("2026-12-12", 100, "Groceries & Convenience")
    food = next(t for t in view(client, "2026-12")["by_type"] if t["type"] == "Food")
    assert (food["amount"], food["previous"]) == (300, 50)


def test_r5_types_add_up_to_the_total(client, book):
    for cat, amount in [("Gifts & Events", 10), ("Health", 20), ("Self-care", 30), ("Entertainment", 40), ("Transport", 5)]:
        book.spend("2026-12-10", amount, cat)
    d = view(client, "2026-12")
    assert sum(t["amount"] for t in d["by_type"]) == d["spent"] == 105


# --- R30: what was paid by credit card ---

def test_r30_card_spending_is_told_apart(client, book):
    book.spend("2026-12-02", 300, sid=book.card("2026-12-18", due=300), desc="SUSHI BAR")
    book.spend("2026-12-03", 100, sid=book.bank("2026-12-31"), desc="SUSHI BAR")
    book.spend("2026-12-04", 50, desc="typed by hand")
    d = view(client, "2026-12")
    assert (d["spent"], d["spent_on_card"]) == (450, 300)
    assert d["by_type"][0]["top"] == [
        {"description": "SUSHI BAR", "on_card": True, "amount": 300},
        {"description": "SUSHI BAR", "on_card": False, "amount": 100},
        {"description": "typed by hand", "on_card": False, "amount": 50}]
    assert {e["amount"]: e["on_card"] for e in client.get("/api/expenses?month=2026-12").json()} == {
        300: True, 100: False, 50: False}
    assert client.get("/api/dashboard?month=2026-12").json()["recent_expenses"][-1]["on_card"] is True


# --- R11: the bill ---

def bill(client, month):
    return next(b for b in view(client, month)["bills"] if b["round"] == month)


def test_r11_paid_in_full(client, book):
    book.card("2026-12-18", due=12000)
    book.card("2027-01-18", due=100, prev=12000, paid=12000)
    assert bill(client, "2026-12")["status"] == "paid_full"


def test_r11_partly_paid_carries_over(client, book):
    book.card("2026-12-18", due=12000)
    book.card("2027-01-18", due=7100, prev=12000, paid=5000, interest=100)
    assert bill(client, "2026-12")["status"] == "partly_paid"
    jan = bill(client, "2027-01")
    assert jan["carried_over"] == 7000
    assert jan["interest"] == 100


def test_r11_unpaid(client, book):
    book.card("2026-12-18", due=12000)
    book.card("2027-01-18", due=12200, prev=12000, paid=0, interest=200)
    assert bill(client, "2026-12")["status"] == "unpaid"


def test_r11_latest_bill_uses_the_bank_payment_when_there_is_one(client, book):
    book.card("2026-12-18", due=12000)
    book.move("2026-12-19", 12000, "card_payment")
    assert bill(client, "2026-12")["status"] == "paid_full"


def test_r11_latest_bill_without_evidence_is_unknown_not_unpaid(client, book):
    book.card("2026-12-18", due=12000)
    assert bill(client, "2026-12")["status"] == "unknown"


def test_r11_a_skipped_statement_is_not_read_as_payment_evidence(client, book):
    book.card("2026-10-18", due=12000)
    book.card("2026-12-18", due=500, prev=300, paid=300)
    assert bill(client, "2026-10")["status"] == "unknown"


def test_r11_bill_splits_new_purchases_from_installments(client, book):
    sid = book.card("2026-12-18", due=1700)
    book.spend("2026-12-01", 700, sid=sid)
    book.spend("2026-08-01", 1000, sid=sid, line_type="installment", no=5, total=10)
    b = bill(client, "2026-12")
    assert (b["purchases"], b["installments"]) == (700, 1000)


# --- R4 / R11: installments ---

def test_r4_installment_shows_what_is_left(client, book):
    for month, no in (("2026-11-18", 4), ("2026-12-18", 5)):
        book.spend("2026-08-01", 1000, sid=book.card(month, due=1000), line_type="installment", no=no, total=10,
                   desc=f"IPHONE {no}/10")
    plans = view(client, "2026-12")["installments"]
    assert len(plans) == 1
    p = plans[0]
    assert (p["no"], p["total"], p["remaining_months"], p["remaining_amount"], p["ends"], p["status"]) == \
        (5, 10, 5, 5000, "2027-05", "active")


def test_r11_last_installment_is_finished(client, book):
    book.spend("2026-03-01", 1000, sid=book.card("2026-12-18", due=1000), line_type="installment", no=10, total=10)
    assert view(client, "2026-12")["installments"][0]["status"] == "finished"


def test_r4_owner_can_name_the_product(client, book):
    book.spend("2026-08-01", 1000, sid=book.card("2026-12-18", due=1000), line_type="installment", no=5, total=10,
               desc="KBTG SHOP 5/10")
    key = view(client, "2026-12")["installments"][0]["key"]
    assert client.put("/api/overview/installments", json={"key": key, "label": "iPhone 17"}).status_code == 200
    assert view(client, "2026-12")["installments"][0]["label"] == "iPhone 17"


# --- R7: where the salary went ---

def test_r7_salary_split_counts_the_card_once(client, book):
    bank, card = book.bank("2026-12-31"), book.card("2026-12-18", due=8000)
    book.earn("2026-11-30", 50000, sid=bank)
    book.spend("2026-12-01", 10000, "Parents", sid=bank)
    book.move("2026-12-01", 5000, "savings", sid=bank)
    book.move("2026-12-01", 7000, "investment", sid=bank)
    book.move("2026-12-03", 9000, "own_account", sid=bank)
    book.spend("2026-12-20", 4000, "Dining Out", sid=bank)
    book.spend("2026-12-02", 8000, "Shopping", sid=card)   # paid by the money already moved
    s = view(client, "2026-12")["salary"]
    assert s["income"] == 50000
    assert {i["key"]: i["amount"] for i in s["items"]} == {
        "parents": 10000, "savings": 5000, "investment": 7000, "card": 9000, "other": 4000, "left": 15000}


# --- R29: cash flow ---

def test_r29_cash_flow_counts_what_enters_and_leaves_the_bank(client, book):
    bank, card = book.bank("2026-12-31"), book.card("2026-12-18", due=8000)
    book.earn("2026-11-30", 50000, sid=bank)                      # counts for December
    book.earn("2026-12-05", 200, source="transfer", sid=bank)
    book.move("2026-12-06", 300, "own_account", sid=bank, direction="credit")
    book.spend("2026-12-07", 4000, sid=bank)
    book.spend("2026-12-08", 1000, "Parents", sid=bank)
    book.spend("2026-12-02", 8000, "Shopping", sid=card)          # the payment below pays it
    book.move("2026-12-03", 9000, "card_payment", sid=bank)
    book.move("2026-12-04", 5000, "savings", sid=bank)
    book.move("2026-12-04", 7000, "investment", sid=bank)
    assert view(client, "2026-12")["cash_flow"] == [
        {"month": "2026-12", "salary": 50000, "other_in": 500, "spent": 5000, "card": 9000, "saved": 12000, "left": 24500}]


def test_r29_shows_up_to_six_months_and_no_empty_ones(client, book):
    for month in ("2026-04", "2026-05", "2026-06", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"):
        book.spend(f"{month}-10", 10)
    book.spend("2026-07-10", 10, sid=book.card("2026-07-18", due=10))   # the card alone moves no money
    assert [f["month"] for f in view(client, "2026-11")["cash_flow"]] == [
        "2026-05", "2026-06", "2026-08", "2026-09", "2026-10", "2026-11"]


# --- R27: the month a salary counts for ---

def pay(client, date="2026-12-31", **more):
    return client.post("/api/income", json={
        "date": date, "amount": 50000, "description": "Salary", "source": "salary", **more})


def test_r27_salary_at_the_end_of_a_month_counts_for_the_next_one(client):
    pay(client)
    assert view(client, "2027-01")["salary"]["income"] == 50000
    assert [r["for_month"] for r in view(client, "2027-01")["salary"]["received"]] == ["2027-01"]
    assert view(client, "2026-12")["salary"]["income"] == 0


def test_r27_the_owner_moves_a_salary_to_another_month(client):
    salary = pay(client).json()
    changed = client.put(f"/api/income/{salary['id']}", json=salary | {"for_month": "2026-12"}).json()
    assert (changed["date"], changed["for_month"]) == ("2026-12-31", "2026-12")
    assert view(client, "2026-12")["salary"]["income"] == 50000
    assert view(client, "2027-01")["salary"]["income"] == 0


def test_r27_a_moved_salary_does_not_make_a_month_look_complete(client, book):
    """Its date, 31 December, lies after November, which would read as "data until the last day"."""
    book.spend("2026-11-02", 100)
    pay(client, for_month="2026-11")
    assert view(client, "2026-11")["through_day"] == 2


# --- Old data ---

def test_existing_database_gains_types_once(client):
    """A deleted new category must not come back at the next start."""
    import db
    cats = {c["name"]: c["id"] for c in client.get("/api/categories").json()}
    assert "Gadgets" in cats
    client.delete(f"/api/categories/{cats['Gadgets']}")
    db.migrate_schema()
    db.seed_defaults()
    assert "Gadgets" not in {c["name"] for c in client.get("/api/categories").json()}


def test_legacy_database_is_upgraded(tmp_path, monkeypatch):
    import sqlite3
    import db
    path = tmp_path / "old.db"
    monkeypatch.setattr(db, "DB_PATH", path)
    db.init_db()
    with sqlite3.connect(path) as c:
        c.executescript("""
            DROP TABLE categories; DROP TABLE expenses; DROP TABLE income;
            CREATE TABLE categories (id TEXT PRIMARY KEY, name TEXT NOT NULL, wallet_id TEXT NOT NULL, type TEXT);
            CREATE TABLE expenses (id TEXT PRIMARY KEY, date TEXT NOT NULL, amount REAL NOT NULL,
              description TEXT NOT NULL, category_id TEXT NOT NULL, wallet_id TEXT NOT NULL, type TEXT);
            CREATE TABLE income (id TEXT PRIMARY KEY, date TEXT NOT NULL, amount REAL NOT NULL,
              description TEXT NOT NULL, source TEXT, wallet_id TEXT);
            INSERT INTO wallets (id, name, budget) VALUES ('w', 'Mine', 1);
            INSERT INTO categories VALUES ('c', 'Cafe', 'w', 'daily');
            INSERT INTO expenses VALUES ('e', '2026-08-01', 90, 'latte', 'c', 'w', 'planned');""")
    db.migrate_schema()
    db.migrate_schema()
    with db.get_db() as conn:
        rows = {r["name"]: dict(r).get("spend_type") for r in conn.execute("SELECT * FROM categories")}
        assert rows["Cafe"] == "Food"
        assert rows["Parents"] == "Parents"
        assert conn.execute("SELECT amount FROM expenses").fetchone()[0] == 90


def test_r12_says_when_only_one_kind_of_statement_was_uploaded(client, book):
    sid = book.bank("2026-12-18")
    book.spend("2026-12-10", 100, sid=sid, line_type=None)
    assert {s["doc_type"]: s["covered_days"] for s in view(client, "2026-12")["sources"]}["credit_card"] == 0


# --- R43: spending by category ---

def test_r43_every_category_with_its_spending(client, book):
    bill = book.card("2026-12-18", due=300)
    book.spend("2026-11-25", 300, "Dining Out", bill)
    book.spend("2026-12-05", 50, "Cafe")
    book.spend("2026-12-06", 20, "Cafe")
    book.spend("2026-12-07", -90, "Shopping", line_type="refund")
    with get_db() as conn:
        conn.execute("UPDATE expenses SET category_id='deleted' WHERE amount=20")
    assert view(client, "2026-12")["by_category"] == [
        {"category": "Dining Out", "amount": 300}, {"category": "Cafe", "amount": 50},
        {"category": "Uncategorized", "amount": 20}, {"category": "Shopping", "amount": -90}]


# --- R44: mobile banking or credit card ---

def test_r44_spending_by_how_it_was_paid(client, book):
    book.spend("2026-11-25", 300, sid=book.card("2026-12-18", due=300))
    book.spend("2026-12-05", 50, sid=book.bank("2026-12-31"), line_type=None)
    book.spend("2026-12-06", 20, desc="slip")
    book.spend("2026-12-07", 9, desc="typed by hand")
    book.spend("2026-12-08", 400, desc="sms")
    with get_db() as conn:
        conn.execute("UPDATE expenses SET slip_ref='made-up-code' WHERE description='slip'")
        conn.execute("UPDATE expenses SET card_last4='1234' WHERE description='sms'")
    month = view(client, "2026-12")
    assert month["by_payment"] == {"mobile_banking": 70, "credit_card": 700, "by_hand": 9}
    assert sum(month["by_payment"].values()) == month["spent"]
