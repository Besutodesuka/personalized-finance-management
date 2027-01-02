"""R18: charges that come back every month or year. Requirement IDs are in PRODUCT.md."""
import pytest

import db
from db import get_db, insert, new_id
from pdf_helper import bank_pdf, card_pdf
from test_statement_upload import accept, ai, draft, line  # noqa: F401  (ai is a fixture)


@pytest.fixture
def pay(client):
    cat = next(c for c in client.get("/api/categories").json() if c["name"] == "Subscriptions")

    def add(desc, *charges, statement=None, **fields):
        ids = [new_id() for _ in charges]
        with get_db() as conn:
            for eid, (day, amount) in zip(ids, charges):
                insert(conn, "expenses", {
                    "id": eid, "date": day, "amount": amount, "description": desc, "category_id": cat["id"],
                    "wallet_id": cat["wallet_id"], "statement_id": statement, **fields})
        return ids
    return add


@pytest.fixture
def statement(client):
    def add(start, end, doc_type="credit_card", bank="bbl", last4="1234", total=1500):
        sid = new_id()
        with get_db() as conn:
            insert(conn, "statements", {
                "id": sid, "created_at": end, "status": "imported", "provider": "local", "filename": "x.pdf",
                "file_hash": sid, "doc_type": doc_type, "bank": bank, "account_last4": last4,
                "period_start": start, "period_end": end, "total_due": total if doc_type == "credit_card" else None})
        return sid
    return add


def candidates(client, today=None):
    resp = client.get("/api/subscriptions/candidates", params={"today": today} if today else {})
    assert resp.status_code == 200, resp.text
    return resp.json()


def confirm(client, *found, today=None, **fields):
    return client.post("/api/subscriptions/candidates/apply", params={"today": today} if today else {}, json={"choices": [
        {"expense_ids": [c["id"] for c in f["charges"]], "name": f["name"]} | fields for f in found]})


def only(client, today="2026-12-31"):
    (sub,) = client.get(f"/api/subscriptions?today={today}").json()
    return sub


def tags(client):
    return {e["id"]: e["subscription_id"] for e in client.get("/api/expenses").json()}


def dump():
    with get_db() as conn:
        return list(conn.iterdump())


# --- Finding ---

def test_r18_monthly_charges_on_the_31st_and_in_february(client, pay):
    ids = pay("FLIXBOX", ("2026-01-31", 199), ("2026-02-28", 199), ("2026-03-31", 199), ("2026-04-30", 199))
    before = dump()
    (found,) = candidates(client)
    assert (found["billing_cycle"], found["amount"], [c["id"] for c in found["charges"]]) == ("monthly", 199, ids)
    assert dump() == before, "finding must not write"


def test_r18_a_month_without_a_charge_does_not_hide_a_subscription(client, pay):
    pay("FLIXBOX", ("2026-01-05", 199), ("2026-02-05", 199), ("2026-05-04", 199))
    assert len(candidates(client)) == 1


def test_r18_two_charges_a_year_apart(client, pay):
    pay("DOMAIN NAME CO", ("2025-06-10", 500), ("2026-06-14", 500))
    (found,) = candidates(client)
    assert found["billing_cycle"] == "yearly"


def test_r18_channel_codes_do_not_split_a_payee(client, pay):
    pay("FLIXBOX (ENET)", ("2026-01-05", 199))
    pay("FLIXBOX (MOB)", ("2026-02-05", 199))
    assert len(candidates(client)) == 1


@pytest.mark.parametrize("charges, fields", [
    ([(f"2026-01-{d:02d}", 60) for d in (1, 8, 15, 22, 29)] + [("2026-02-05", 60)], {}),
    ([("2026-01-10", 1000), ("2026-02-10", 1000), ("2026-03-10", 1000)], {"line_type": "installment"}),
    ([("2026-01-10", 150), ("2026-02-10", 150)], {"line_type": "interest"}),
    ([("2026-01-10", -199), ("2026-02-10", -199)], {"line_type": "refund"}),
    ([("2026-01-10", 800), ("2026-02-10", 1500), ("2026-03-10", 1100), ("2026-04-10", 2000)], {}),
    ([("2026-01-10", 199)], {}),
    ([("2026-01-10", 0), ("2026-02-10", 0)], {}),
    ([("not a date", 199), ("2026-02-10", 199)], {}),
    # A cafe: two equal prices a month apart, among many visits.
    ([("2026-01-03", 65), ("2026-01-09", 80), ("2026-01-17", 95), ("2026-01-26", 70), ("2026-02-03", 65)], {}),
], ids=["weekly coffee", "installments", "interest", "refund", "power bill", "one charge", "free", "bad date", "coincidence"])
def test_r18_not_a_subscription(client, pay, charges, fields):
    pay("SOMETHING", *charges, **fields)
    assert candidates(client) == []


def test_r18_one_payee_with_two_prices_is_two_candidates(client, pay):
    pay("APP STORE", ("2026-01-05", 99), ("2026-01-20", 349), ("2026-02-05", 99), ("2026-02-20", 349), ("2026-02-25", 35))
    assert sorted(c["amount"] for c in candidates(client)) == [99, 349]


def test_r18_a_price_change_beside_another_subscription_of_the_same_payee(client, pay):
    pay("APP STORE", ("2026-01-05", 99), ("2026-01-20", 349), ("2026-02-05", 99), ("2026-02-20", 349),
        ("2026-03-05", 99), ("2026-03-20", 379))
    assert sorted([c["amount"] for c in f["charges"]] for f in candidates(client)) == [[99, 99, 99], [349, 349, 379]]


# --- Confirming ---

def test_r18_confirming_creates_the_subscription_and_tags_its_expenses(client, pay):
    ids = pay("FLIXBOX", ("2026-10-05", 199), ("2026-11-05", 199), ("2026-12-06", 219))
    other = pay("LUNCH", ("2026-12-06", 80))
    (found,) = candidates(client, today="2027-02-01")
    assert confirm(client, found, name="Flixbox family").json() == {"ok": True, "subscriptions": 1, "expenses": 3}
    sub = only(client)
    assert (sub["name"], sub["amount"], sub["billing_cycle"], sub["billing_day"]) == ("Flixbox family", 219, "monthly", 5)
    assert tags(client) == {i: sub["id"] for i in ids} | {other[0]: None}
    assert candidates(client, today="2027-02-01") == [], "it is not proposed again"


def test_r18_a_yearly_subscription_gets_its_next_renewal(client, pay):
    pay("DOMAIN NAME CO", ("2025-06-10", 500), ("2026-06-14", 500))
    confirm(client, *candidates(client))
    assert only(client)["renewal_date"] == "2027-06-14"


def test_r18_linking_to_a_subscription_the_owner_already_has(client, pay, category_id):
    mine = client.post("/api/subscriptions", json={"name": "My insurance", "amount": 1200, "category_id": category_id}).json()
    ids = pay("SAFE LIFE PCL", ("2026-10-05", 1200), ("2026-11-05", 1200))
    confirm(client, *candidates(client), subscription_id=mine["id"])
    assert only(client)["name"] == "My insurance"
    assert tags(client) == {i: mine["id"] for i in ids}


@pytest.mark.parametrize("problem, status", [("books changed", 409), ("no such subscription", 400)])
def test_r18_confirming_is_all_or_nothing(client, pay, problem, status):
    pay("FLIXBOX", ("2026-10-05", 199), ("2026-11-05", 199))
    pay("TUNEBOX", ("2026-10-09", 129), ("2026-11-09", 129))
    first, second = candidates(client)
    choices = [{"expense_ids": [c["id"] for c in f["charges"]], "name": f["name"]} for f in (first, second)]
    if problem == "books changed":
        client.delete(f"/api/expenses/{second['charges'][0]['id']}")
    else:
        choices[1]["subscription_id"] = "gone"
    before = dump()
    resp = client.post("/api/subscriptions/candidates/apply", json={"choices": choices})
    assert resp.status_code == status
    assert dump() == before


# --- History ---

def test_r18_total_paid_and_one_price_change(client, pay):
    pay("FLIXBOX", ("2026-09-05", 199), ("2026-10-05", 199), ("2026-11-05", 219), ("2026-12-05", 219))
    confirm(client, *candidates(client))
    history = only(client)["history"]
    assert (history["total_paid"], history["count"], history["last_date"]) == (836, 4, "2026-12-05")
    assert history["price_changes"] == [{"date": "2026-11-05", "from": 199, "to": 219}]


def test_r18_a_missed_charge_needs_a_statement_that_covers_it(client, pay, statement):
    sep = statement("2026-08-19", "2026-09-18")
    statement("2026-09-19", "2026-10-18")  # October: read, and no charge on it. November: no statement.
    dec = statement("2026-11-19", "2026-12-18")
    pay("FLIXBOX", ("2026-09-05", 199), statement=sep)
    pay("FLIXBOX", ("2026-12-05", 199), statement=dec)
    confirm(client, *candidates(client))
    history = only(client)["history"]
    assert history["missed"] == ["2026-10-05"]
    assert history["no_statement"] == ["2026-11-05"]


def test_r18_a_bank_statement_does_not_prove_that_a_card_charge_was_missed(client, pay, statement):
    card = statement("2026-08-19", "2026-10-18")
    statement("2026-10-01", "2026-12-31", doc_type="bank", bank="ktb", last4=None)
    pay("FLIXBOX", ("2026-09-05", 199), ("2026-10-05", 199), statement=card)
    confirm(client, *candidates(client))
    history = only(client, today="2026-11-20")["history"]
    assert (history["missed"], history["no_statement"]) == ([], ["2026-11-05"])


def test_r18_a_list_of_card_payments_does_not_prove_that_a_charge_was_missed(client, pay, statement):
    card = statement("2026-08-19", "2026-10-18")
    statement("2026-07-01", "2026-12-26", total=None)  # a payment history: no total, no purchases on it
    pay("FLIXBOX", ("2026-09-05", 199), ("2026-10-05", 199), statement=card)
    confirm(client, *candidates(client))
    assert only(client, today="2026-11-20")["history"]["missed"] == []


def test_r18_a_charge_close_to_the_edge_of_the_statement_is_not_called_missed(client, pay, statement):
    card = statement("2026-08-19", "2026-11-18")
    pay("FLIXBOX", ("2026-09-17", 199), ("2026-10-17", 199), statement=card)
    confirm(client, *candidates(client))
    assert only(client)["history"]["missed"] == [], "it may have been billed a day after the cut-off"


def test_r18_a_charge_that_is_not_due_yet_and_a_paused_subscription_are_not_missed(client, pay, statement):
    card = statement("2026-08-19", "2026-12-18")
    pay("FLIXBOX", ("2026-09-05", 199), ("2026-10-05", 199), statement=card)
    confirm(client, *candidates(client), today="2026-11-07")
    sub = only(client, today="2026-11-07")
    assert sub["history"]["missed"] == []
    assert only(client, today="2026-11-20")["history"]["missed"] == ["2026-11-05"]
    client.put(f"/api/subscriptions/{sub['id']}", json=sub | {"active": False})
    assert only(client, today="2026-11-20")["history"]["missed"] == []


def test_r18_a_subscription_without_charges_has_an_empty_history(client, category_id):
    client.post("/api/subscriptions", json={"name": "Typed by hand", "amount": 10, "category_id": category_id})
    assert only(client)["history"] == {"total_paid": 0, "count": 0, "last_date": None, "last_amount": None,
                                       "price_changes": [], "by_month": {}, "missed": [], "no_statement": []}


def test_r45_what_was_charged_in_each_month(client, pay):
    pay("FLIXBOX", ("2026-09-30", 199), ("2026-10-31", 199), ("2026-12-01", 219), ("2026-12-31", 219))
    confirm(client, *candidates(client, today="2027-01-10"), today="2027-01-10")
    assert only(client, today="2027-01-10")["history"]["by_month"] == {"2026-09": 199, "2026-10": 199, "2026-12": 438}


def test_r18_the_31st_is_expected_on_the_last_day_of_a_short_month(client, pay):
    pay("FLIXBOX", ("2026-08-31", 199), ("2026-10-31", 199))
    confirm(client, *candidates(client))
    assert only(client, today="2027-01-10")["history"]["no_statement"] == ["2026-09-30", "2026-11-30", "2026-12-31"]


# --- Later imports ---

def test_r18_the_next_bank_statement_tags_its_charge(client, pay, ai):
    pay("FLIXBOX", ("2026-10-05", 199), ("2026-11-05", 199))
    confirm(client, *candidates(client))
    sub = only(client)
    d = draft(client, bank_pdf([("2026-12-04", "FLIXBOX", -219), ("2026-12-06", "LUNCH", -80),
                                ("2026-12-20", "FLIXBOX", -219), ("2026-12-21", "FLIXBOX", 219)]))
    accept(client, d, r3={"kind": "expense"})
    tagged = [(e["date"], e["amount"]) for e in client.get("/api/expenses").json() if e["subscription_id"] == sub["id"]]
    assert sorted(tagged) == [("2026-10-05", 199), ("2026-11-05", 199), ("2026-12-04", 219)]
    assert only(client)["history"]["price_changes"] == [{"date": "2026-12-04", "from": 199, "to": 219}]


def test_r18_the_next_card_statement_picks_the_subscription_with_the_nearest_price(client, pay, ai):
    pay("APP STORE", ("2026-10-05", 99), ("2026-10-06", 129), ("2026-11-05", 99), ("2026-11-06", 129))
    confirm(client, *candidates(client))
    ai.card["rows"] = [line("2026-12-05", "APP STORE", 1200), line("2026-12-05", "APP STORE", 135),
                       line("2026-12-05", "APP STORE", 99), line("2026-08-05", "APP STORE 4/10", 99, "installment", None, 4, 10)]
    accept(client, draft(client, card_pdf()))
    by_id = {s["id"]: s["amount"] for s in client.get("/api/subscriptions").json()}
    december = {e["amount"]: by_id.get(e["subscription_id"]) for e in client.get("/api/expenses").json()
                if e["date"] == "2026-12-05"}
    assert december == {135: 129, 99: 99, 1200: None}
    assert [e["subscription_id"] for e in client.get("/api/expenses").json() if e["line_type"] == "installment"] == [None]


# --- Around it ---

def test_r18_deleting_a_subscription_keeps_its_expenses(client, pay):
    ids = pay("FLIXBOX", ("2026-10-05", 199), ("2026-11-05", 199))
    confirm(client, *candidates(client))
    client.delete(f"/api/subscriptions/{only(client)['id']}")
    assert tags(client) == dict.fromkeys(ids)


def test_r18_deleting_a_statement_lowers_the_total(client, pay, ai):
    pay("FLIXBOX", ("2026-10-05", 199), ("2026-11-05", 199))
    confirm(client, *candidates(client))
    d = draft(client, bank_pdf([("2026-12-05", "FLIXBOX", -199)]))
    accept(client, d)
    assert only(client)["history"]["total_paid"] == 597
    client.delete(f"/api/statements/{d['id']}")
    assert only(client)["history"]["total_paid"] == 398


def test_r18_editing_an_expense_or_its_subscription_keeps_the_tag(client, pay):
    ids = pay("FLIXBOX", ("2026-10-05", 199), ("2026-11-05", 199))
    confirm(client, *candidates(client))
    sub, expense = only(client), client.get("/api/expenses").json()[0]
    client.put(f"/api/expenses/{expense['id']}", json=expense | {"description": "Films"})
    client.put(f"/api/subscriptions/{sub['id']}", json=sub | {"name": "Films"})
    assert tags(client) == {i: sub["id"] for i in ids}
    assert only(client)["payee_key"] == "debit:flixbox"


def test_r18_the_budget_page_counts_a_twelfth_of_a_yearly_price(client, category_id):
    for cycle, amount in (("monthly", 100), ("yearly", 1200)):
        client.post("/api/subscriptions", json={"name": cycle, "amount": amount, "billing_cycle": cycle, "category_id": category_id})
    assert client.get("/api/dashboard").json()["subscription_total"] == 200


def test_r18_an_older_database_gains_the_columns_and_keeps_every_row(client, pay, category_id):
    pay("FLIXBOX", ("2026-10-05", 199), ("2026-11-05", 199))
    client.post("/api/subscriptions", json={"name": "Old", "amount": 10, "category_id": category_id})
    with get_db() as conn:
        conn.execute("ALTER TABLE expenses DROP COLUMN subscription_id")
        conn.execute("ALTER TABLE subscriptions DROP COLUMN payee_key")

    def rows():
        with get_db() as conn:
            return {t: [dict(r) for r in conn.execute(db.sql("SELECT * FROM {t} ORDER BY id", t=t))] for t in ("expenses", "subscriptions")}
    old = rows()
    for _ in range(2):
        db.init_db()
        db.migrate_schema()
    assert rows() == {"expenses": [r | {"subscription_id": None} for r in old["expenses"]],
                      "subscriptions": [r | {"payee_key": None} for r in old["subscriptions"]]}
