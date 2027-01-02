"""R39: a subscription has a category, not a wallet. R40: it stays on the Credit card page. Every message here is made up."""
import pytest

import db
from db import get_db, insert, new_id
from test_card import FLIX, candidates, card, confirm, sms
from pdf_helper import bank_pdf, card_pdf
from test_card_messages import mac, send, statement  # noqa: F401  (mac is a fixture)
from test_statement_upload import accept, ai, draft, line  # noqa: F401  (ai is a fixture)


@pytest.fixture
def cats(client):
    return {c["name"]: c for c in client.get("/api/categories").json()}


@pytest.fixture
def flix(client):
    """A subscription with four card charges in the books."""
    send(client, *FLIX)
    confirm(client, candidates(client)[0])
    return subs(client)[0]


def subs(client):
    return client.get("/api/subscriptions?today=2026-12-20").json()


def where(client):
    """Day of each expense: its category and wallet."""
    return {e["date"]: (e["category_id"], e["wallet_id"]) for e in client.get("/api/expenses").json()}


def place(category):
    return category["id"], category["wallet_id"]


def apply(client, found, **more):
    return client.post("/api/subscriptions/candidates/apply", params={"today": "2026-12-20"}, json={"choices": [
        {"expense_ids": [c["id"] for c in found["charges"]], "name": "Flixbox"} | more]})


def test_r39_it_has_a_category_and_no_wallet(client, cats, flix):
    assert flix["category_id"] in {c["id"] for c in cats.values()}
    assert "wallet_id" not in flix


def test_r39_its_charges_move_along_but_not_one_the_owner_put_elsewhere(client, cats, flix):
    client.put(f"/api/subscriptions/{flix['id']}", json=flix | {"category_id": cats["Subscriptions"]["id"]})
    mine = next(e for e in client.get("/api/expenses").json() if e["date"] == "2026-10-05")
    client.put(f"/api/expenses/{mine['id']}", json=mine | dict(zip(("category_id", "wallet_id"), place(cats["Groceries & Convenience"]))))
    r = client.put(f"/api/subscriptions/{flix['id']}", json=flix | {"category_id": cats["Utilities"]["id"]})
    assert r.status_code == 200
    now = where(client)
    assert now.pop("2026-10-05") == place(cats["Groceries & Convenience"])
    assert set(now.values()) == {place(cats["Utilities"])}


def test_r39_the_next_charge_gets_its_category(client, cats, flix):
    client.put(f"/api/subscriptions/{flix['id']}", json=flix | {"category_id": cats["Utilities"]["id"]})
    send(client, *FLIX, sms("FLIXBOX", "2027-01-05", 199), sms("NOODLE HOUSE", "2027-01-06", 199))
    now = where(client)
    assert now["2027-01-05"] == place(cats["Utilities"])
    assert now["2027-01-06"] != place(cats["Utilities"])


def test_r39_a_statement_suggests_its_category_and_the_owner_can_still_change_it(client, cats, flix, ai):
    client.put(f"/api/subscriptions/{flix['id']}", json=flix | {"category_id": cats["Utilities"]["id"]})
    d = draft(client, bank_pdf([("2027-01-05", "FLIXBOX", -199), ("2027-01-06", "FLIXBOX", 199)]))
    assert [(r["category_id"], r["matched_by"]) for r in d["rows"]][0] == (cats["Utilities"]["id"], "remembered")
    assert d["rows"][1]["category_id"] is None
    accept(client, d, r0={"category_id": cats["Learning"]["id"]})
    assert where(client)["2027-01-05"] == place(cats["Learning"])


def test_r39_a_card_bill_suggests_it_for_a_purchase_and_not_for_an_installment(client, cats, flix, ai):
    client.put(f"/api/subscriptions/{flix['id']}", json=flix | {"category_id": cats["Utilities"]["id"]})
    ai.card["rows"] = [line("2027-01-05", "FLIXBOX", 199), line("2026-10-05", "FLIXBOX 3/10", 199, "installment", None, 3, 10)]
    rows = draft(client, card_pdf())["rows"]
    assert [r["category_id"] == cats["Utilities"]["id"] for r in rows] == [True, False]


def test_r39_the_owner_picks_the_category_before_saving(client, cats):
    send(client, *FLIX)
    (found,) = candidates(client)
    assert found["category_id"] == cats["Subscriptions"]["id"]  # its charges have none yet
    assert apply(client, found, category_id=cats["Entertainment"]["id"]).status_code == 200
    assert subs(client)[0]["category_id"] == cats["Entertainment"]["id"]
    assert set(where(client).values()) == {place(cats["Entertainment"])}


def test_r39_linked_charges_without_a_category_get_the_one_of_the_subscription(client, cats):
    mine = client.post("/api/subscriptions", json={"name": "Flix", "amount": 199, "category_id": cats["Learning"]["id"]}).json()
    send(client, *FLIX)
    apply(client, candidates(client)[0], subscription_id=mine["id"])
    assert set(where(client).values()) == {place(cats["Learning"])}


@pytest.mark.parametrize("method", ["post", "put", "apply"])
def test_r39_an_unknown_category_is_refused(client, flix, method):
    if method == "apply":
        client.delete(f"/api/subscriptions/{flix['id']}")
    before = (subs(client), where(client))
    r = {"post": lambda: client.post("/api/subscriptions", json={"name": "x", "amount": 1, "category_id": "nope"}),
         "put": lambda: client.put(f"/api/subscriptions/{flix['id']}", json=flix | {"category_id": "nope"}),
         "apply": lambda: apply(client, candidates(client)[0], category_id="nope")}[method]()
    assert r.status_code == 400, r.text
    assert (subs(client), where(client)) == before


def test_r39_it_can_be_paused_after_its_category_was_deleted(client, flix):
    client.delete(f"/api/categories/{flix['category_id']}")
    assert client.put(f"/api/subscriptions/{flix['id']}", json=flix | {"active": False}).json()["active"] is False


def test_r39_a_page_from_before_the_update_does_not_empty_the_category(client, flix):
    old_page = {k: flix[k] for k in ("name", "amount", "billing_day", "billing_cycle", "renewal_date")} | {"wallet_id": "w", "active": False}
    assert client.put(f"/api/subscriptions/{flix['id']}", json=old_page).json()["category_id"] == flix["category_id"]


def test_r39_the_premium_of_an_insurance_is_in_the_category_insurance(client, cats):
    client.post("/api/insurance", json={"type": "travel", "insurer": "Made Up", "premium": 900})
    assert subs(client)[0]["category_id"] == cats["Insurance"]["id"]


def test_r39_an_older_database_gains_the_category_and_no_expense_changes(client, cats, wallet_id):
    with get_db() as conn:
        conn.execute("ALTER TABLE subscriptions DROP COLUMN category_id")
        conn.execute("ALTER TABLE subscriptions ADD COLUMN wallet_id TEXT NOT NULL DEFAULT ''")
        for name in ("Flixbox", "Typed by hand"):
            insert(conn, "subscriptions", {"id": name, "name": name, "amount": 199, "wallet_id": wallet_id})
        for day, name in ((1, "Uncategorized"), (2, "Uncategorized"), (3, "Uncategorized"), (4, "Entertainment"), (5, "Entertainment"), (6, "Cafe")):
            c = cats.get(name, {"id": "gone", "wallet_id": wallet_id})
            insert(conn, "expenses", {"id": new_id(), "date": f"2026-12-0{day}", "amount": 199, "description": "FLIXBOX",
                                      "category_id": c["id"], "wallet_id": c["wallet_id"], "subscription_id": "Flixbox"})
    before = where(client)
    for _ in range(2):
        db.init_db()
        db.migrate_schema()
    assert where(client) == before
    assert {s["name"]: s["category_id"] for s in subs(client)} == {
        "Flixbox": cats["Entertainment"]["id"], "Typed by hand": cats["Subscriptions"]["id"]}
    assert client.post("/api/subscriptions", json={"name": "New", "amount": 1, "category_id": cats["Cafe"]["id"]}).status_code == 200


def test_r39_an_update_that_stopped_halfway_is_finished_at_the_next_start(client, cats, wallet_id):
    with get_db() as conn:  # the new column is there, and the old one still is
        conn.execute("ALTER TABLE subscriptions ADD COLUMN wallet_id TEXT NOT NULL DEFAULT ''")
        insert(conn, "subscriptions", {"id": "s", "name": "Flixbox", "amount": 199, "wallet_id": wallet_id})
    db.migrate_schema()
    assert subs(client)[0]["category_id"] == cats["Subscriptions"]["id"]
    assert "wallet_id" not in subs(client)[0]


def test_r39_without_a_category_subscriptions_one_old_purchase_is_not_a_subscription(client, cats):
    statement("bank", "bank", "2026-12-01", "2026-12-31")
    client.delete(f"/api/categories/{cats['Subscriptions']['id']}")
    send(client, sms("NOODLE HOUSE", "2026-11-20", 120))  # dated before the books start, so it has no category
    assert candidates(client) == []


def test_r40_it_stays_on_the_credit_card_page_with_its_tag(client, flix):
    december = card(client, month="2026-12")
    assert [(line["date"], line["subscription"]) for line in december["lines"]] == [("2026-12-05", "Flixbox")]
    assert next(r for r in december["rounds"] if r["round"] == "2026-12")["purchases"] == 199


def test_r40_the_subscriptions_page_says_what_the_card_pays(client, cats, flix):
    statement("bank", "bank", "2026-12-01", "2026-12-31")
    by_hand = client.post("/api/subscriptions", json={"name": "No charge", "amount": 1, "category_id": cats["Cafe"]["id"]}).json()
    with get_db() as conn:
        rent = client.post("/api/subscriptions", json={"name": "Rent", "amount": 1, "category_id": cats["Cafe"]["id"]}).json()
        insert(conn, "expenses", {"id": new_id(), "date": "2026-12-03", "amount": 1, "description": "RENT", "statement_id": "bank",
                                  "category_id": "c", "wallet_id": "w", "subscription_id": rent["id"]})
    assert {s["id"]: s["on_card"] for s in subs(client)} == {flix["id"]: True, rent["id"]: False, by_hand["id"]: False}
