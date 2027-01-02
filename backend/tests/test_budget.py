"""R21 starting categories, R22 one page for wallets and categories, R23 optional tag, R24 a limit only informs."""
from datetime import date

import pytest

import statement_parser
from db import get_db, insert, new_id, update

MONTH = "2026-12"


@pytest.fixture
def cats(client):
    return {c["name"]: c for c in client.get("/api/categories").json()}


def spend(client, category, amount, **more):
    return client.post("/api/expenses", json={
        "date": f"{MONTH}-05", "amount": amount, "description": "made up", "category_id": category["id"],
        "wallet_id": category["wallet_id"]} | more).json()


def board(client):
    return client.get(f"/api/dashboard?month={MONTH}").json()


def body(category, **change):
    return {k: category[k] for k in ("name", "wallet_id", "type", "budget")} | change


# --- R21 ---

APPROVED = {
    "Groceries & Convenience", "Dining Out", "Cafe", "Food Delivery", "Home & Rent", "Utilities", "Phone & Internet",
    "Transport", "Car & Fuel", "Health", "Insurance", "Fees Interest & Tax", "Parents", "Family", "Gifts & Events",
    "Donations", "Friends & Social", "Shopping", "Self-care", "Fitness & Sport", "Entertainment", "Subscriptions",
    "Software & Dev Tools", "Gadgets", "Learning", "Travel"}


def test_a_new_database_starts_with_the_approved_categories(client, cats):
    assert set(cats) == APPROVED
    wallets = {w["id"] for w in client.get("/api/wallets").json()}
    assert all(c["wallet_id"] in wallets for c in cats.values())
    assert all(c["type"] is None and c["budget"] is None for c in cats.values())


def test_eating_is_one_group_on_the_overview(client, cats):
    for name in ("Groceries & Convenience", "Dining Out", "Cafe", "Food Delivery"):
        spend(client, cats[name], 10)
    spend(client, cats["Travel"], 5)
    types = {t["type"]: t["amount"] for t in client.get("/api/overview?round=2026-12").json()["by_type"]}
    assert types == {"Food": 40, "Travel": 5}


@pytest.mark.parametrize("text, name", [
    ("7-ELEVEN", "Groceries & Convenience"), ("AGODA", "Travel"), ("THAI AIRWAYS", "Travel"), ("AIS 5G", "Phone & Internet"),
    ("MEA", "Utilities"), ("PTT STATION", "Car & Fuel"), ("BTS", "Transport"), ("LINE MAN", "Food Delivery"),
    ("GRABFOOD", "Food Delivery"), ("GRABTAXI", "Transport"), ("NETFLIX", "Subscriptions"), ("STEAMGAMES.COM", "Entertainment"),
])
def test_known_shops_find_the_new_names(cats, text, name):
    row = statement_parser.apply_rules([{"description": text}], list(cats.values()))[0]
    assert row.get("category_id") == cats[name]["id"]


@pytest.mark.parametrize("text, name", [
    ("7-ELEVEN", "Groceries"), ("AGODA", "Hotel"), ("THAI AIRWAYS", "Flight"), ("AIS 5G", "Utilities"),
    ("PTT STATION", "Transport"), ("LINE MAN", "Dining Out"), ("NETFLIX", "Entertainment"),
])
def test_known_shops_still_find_the_old_names(text, name):
    """The live books keep the old names until the owner agrees to new ones."""
    old = [{"id": n, "name": n, "wallet_id": "w"} for n in
           ("Groceries", "Hotel", "Flight", "Utilities", "Transport", "Dining Out", "Entertainment")]
    assert statement_parser.apply_rules([{"description": text}], old)[0].get("category_id") == name


@pytest.mark.parametrize("name", ["Fees Interest & Tax", "Fees & Interest"])
def test_card_interest_goes_to_the_fees_category(name):
    from routers.statements import fees_category
    assert fees_category([{"id": "x", "name": "Cafe"}, {"id": "f", "name": name}]) == "f"
    assert fees_category([{"id": "x", "name": "Cafe"}]) is None


# --- R22 ---

def test_a_category_that_changes_wallet_takes_its_expenses_along(client, cats):
    old, new = cats["Cafe"]["wallet_id"], cats["Travel"]["wallet_id"]
    follows = spend(client, cats["Cafe"], 10)
    elsewhere = spend(client, cats["Cafe"], 20, wallet_id="another wallet")
    client.put(f"/api/categories/{cats['Cafe']['id']}", json=body(cats["Cafe"], wallet_id=new))
    where = {e["id"]: e["wallet_id"] for e in client.get("/api/expenses").json()}
    assert old != new
    assert (where[follows["id"]], where[elsewhere["id"]]) == (new, "another wallet")


def choose(client, wallet_id, *ids):
    return client.put(f"/api/wallets/{wallet_id}/categories", json={"category_ids": ids})


def test_r32_a_wallet_takes_the_chosen_categories_with_their_expenses(client, cats):
    cafe, travel, utilities = cats["Cafe"], cats["Travel"], cats["Utilities"]
    assert travel["wallet_id"] not in (cafe["wallet_id"], utilities["wallet_id"])
    follows = spend(client, cafe, 10)
    elsewhere = spend(client, cafe, 20, wallet_id="another wallet")
    assert choose(client, travel["wallet_id"], travel["id"], cafe["id"], utilities["id"]).status_code == 200
    now = {c["name"]: c["wallet_id"] for c in client.get("/api/categories").json()}
    assert now["Cafe"] == now["Utilities"] == now["Travel"] == travel["wallet_id"]
    assert {n: w for n, w in now.items() if n not in ("Cafe", "Utilities")} == {
        n: c["wallet_id"] for n, c in cats.items() if n not in ("Cafe", "Utilities")}
    where = {e["id"]: e["wallet_id"] for e in client.get("/api/expenses").json()}
    assert (where[follows["id"]], where[elsewhere["id"]]) == (travel["wallet_id"], "another wallet")


def test_r32_a_category_that_is_not_chosen_has_no_wallet_until_another_takes_it(client, cats):
    cafe, travel = cats["Cafe"], cats["Travel"]
    spend(client, cafe, 10)
    here = [c["id"] for c in cats.values() if c["wallet_id"] == cafe["wallet_id"]]
    choose(client, cafe["wallet_id"], *(i for i in here if i != cafe["id"]))
    wallets = {w["id"] for w in client.get("/api/wallets").json()}
    assert {c["name"] for c in client.get("/api/categories").json() if c["wallet_id"] not in wallets} == {"Cafe"}
    assert sum(w["spent"] for w in board(client)["wallet_breakdown"]) == 0
    choose(client, travel["wallet_id"], travel["id"], cafe["id"])
    assert {w["wallet"]["id"]: w["spent"] for w in board(client)["wallet_breakdown"]}[travel["wallet_id"]] == 10


def test_r32_an_unknown_wallet_or_category_changes_nothing(client, cats):
    wallet = cats["Travel"]["wallet_id"]
    assert choose(client, "nowhere", cats["Cafe"]["id"]).status_code == 404
    assert choose(client, wallet, cats["Cafe"]["id"], "nothing").status_code == 400
    assert {c["name"]: c["wallet_id"] for c in client.get("/api/categories").json()} == {
        n: c["wallet_id"] for n, c in cats.items()}


@pytest.mark.parametrize("name, spend_type, shown", [
    ("Gadgets", "Gadgets", "Renamed"),     # it was its own group
    ("Gadgets", None, "Renamed"),
    ("Cafe", "Food", "Food"),              # it stays in the group it belongs to
    ("Parents", "Parents", "Parents"),     # the salary split looks for this name
])
def test_a_renamed_category_shows_its_new_name(client, cats, name, spend_type, shown):
    with get_db() as conn:
        update(conn, "categories", cats[name]["id"], {"spend_type": spend_type})
    spend(client, cats[name], 10)
    client.put(f"/api/categories/{cats[name]['id']}", json=body(cats[name], name="Renamed"))
    assert client.get("/api/overview?round=2026-12").json()["by_type"][0]["type"] == shown


def test_the_expenses_of_a_deleted_category_stay(client, cats):
    kept = spend(client, cats["Cafe"], 10)
    client.delete(f"/api/categories/{cats['Cafe']['id']}")
    assert [e["id"] for e in client.get("/api/expenses").json()] == [kept["id"]]
    assert board(client)["total_spent"] == 10


# --- R23 ---

def test_the_tag_is_empty_unless_the_owner_sets_it(client, cats):
    assert spend(client, cats["Cafe"], 10)["type"] is None
    assert spend(client, cats["Cafe"], 10, type="unexpected")["type"] == "unexpected"
    assert board(client)["unexpected_count"] == 1
    made = client.post("/api/categories", json={"name": "Pets", "wallet_id": cats["Cafe"]["wallet_id"]}).json()
    assert (made["type"], made["budget"]) == (None, None)


def test_an_unknown_tag_is_refused(client, cats):
    resp = client.post("/api/expenses", json={"date": f"{MONTH}-05", "amount": 1, "description": "x", "type": "maybe",
                                              "category_id": cats["Cafe"]["id"], "wallet_id": cats["Cafe"]["wallet_id"]})
    assert resp.status_code == 422


def test_saved_tags_stay_when_the_app_is_updated(client, cats):
    import db
    old = spend(client, cats["Cafe"], 10, type="planned")
    db.migrate_schema()
    assert [e["type"] for e in client.get("/api/expenses").json() if e["id"] == old["id"]] == ["planned"]


# --- R24 ---

def test_a_passed_limit_is_named_and_blocks_nothing(client, cats):
    cafe = cats["Cafe"]
    wallet = next(w for w in client.get("/api/wallets").json() if w["id"] == cafe["wallet_id"])
    client.put(f"/api/wallets/{wallet['id']}", json=wallet | {"budget": 100})
    client.put(f"/api/categories/{cafe['id']}", json=body(cafe, budget=50))
    spend(client, cafe, 50)
    assert board(client)["over_limit"] == []  # reaching the limit is not passing it
    spend(client, cafe, 70.5)
    assert board(client)["over_limit"] == [
        {"kind": "wallet", "id": wallet["id"], "name": wallet["name"], "spent": 120.5, "budget": 100, "over": 20.5},
        {"kind": "category", "id": cafe["id"], "name": "Cafe", "spent": 120.5, "budget": 50, "over": 70.5}]
    assert spend(client, cafe, 1)["id"]


def test_no_limit_is_never_passed(client, cats):
    cafe = cats["Cafe"]
    wallet = next(w for w in client.get("/api/wallets").json() if w["id"] == cafe["wallet_id"])
    client.put(f"/api/wallets/{wallet['id']}", json=wallet | {"budget": 0})
    spend(client, cafe, 9999)
    assert board(client)["over_limit"] == []


def test_the_board_shows_what_each_category_cost(client, cats):
    spend(client, cats["Cafe"], 10.1)
    spend(client, cats["Cafe"], 20.2)
    spend(client, cats["Cafe"], 99, date="2026-11-30")
    rows = {c["name"]: c for c in board(client)["category_breakdown"]}
    assert set(rows) == APPROVED
    assert rows["Cafe"] == {"category_id": cats["Cafe"]["id"], "name": "Cafe", "wallet_id": cats["Cafe"]["wallet_id"],
                            "spent": 30.3, "budget": None}


@pytest.mark.parametrize("budget", [0, -5])
def test_a_category_limit_is_above_zero(client, cats, budget):
    resp = client.put(f"/api/categories/{cats['Cafe']['id']}", json=body(cats["Cafe"], budget=budget))
    assert resp.status_code == 422


def test_an_existing_database_gains_the_limit_and_keeps_its_categories(tmp_path, monkeypatch):
    import sqlite3
    import db
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "old.db")
    db.init_db()
    with sqlite3.connect(tmp_path / "old.db") as c:
        c.executescript("""
            DROP TABLE categories;
            CREATE TABLE categories (id TEXT PRIMARY KEY, name TEXT NOT NULL, wallet_id TEXT NOT NULL,
              type TEXT DEFAULT 'daily', spend_type TEXT);
            INSERT INTO wallets (id, name, budget) VALUES ('w', 'Mine', 1);
            INSERT INTO categories VALUES ('c', 'Groceries', 'w', 'daily', 'Food');""")
    db.migrate_schema()
    db.migrate_schema()
    db.seed_defaults()
    with db.get_db() as conn:
        assert [dict(r) for r in conn.execute("SELECT * FROM categories")] == [
            {"id": "c", "name": "Groceries", "wallet_id": "w", "type": "daily", "spend_type": "Food", "budget": None}]


# --- R33 ---

def test_r33_the_daily_average_of_a_past_month_counts_all_its_days(client, cats):
    spend(client, cats["Cafe"], 280, date="2026-02-03")
    assert client.get("/api/dashboard?month=2026-02").json()["daily_average"] == 10


def test_r33_the_daily_average_of_this_month_counts_the_days_so_far(client, cats):
    today = date.today()
    spend(client, cats["Cafe"], 10 * today.day, date=today.isoformat())
    assert client.get("/api/dashboard").json()["daily_average"] == 10


# --- R41, R42: the salary is the limit of the month, and a wallet can have a percent of it ---

def earn(client, day, amount, **more):
    assert client.post("/api/income", json={
        "date": day, "amount": amount, "description": "Salary", "source": "salary"} | more).status_code == 200


def limits(client, month=MONTH):
    d = client.get(f"/api/dashboard?month={month}").json()
    return d | {"by_name": {w["wallet"]["name"]: (w["budget"], w["share"]) for w in d["wallet_breakdown"]}}


def give(client, name, **change):
    wallet = next(w for w in client.get("/api/wallets").json() if w["name"] == name)
    return client.put(f"/api/wallets/{wallet['id']}", json=wallet | change)


def test_r41_the_limit_of_the_month_is_the_salary(client, cats):
    earn(client, "2026-11-30", 50000)  # late in November, so it counts for December
    earn(client, "2026-12-10", 999, source="refund")
    spend(client, cats["Cafe"], 1000)
    d = limits(client)
    assert (d["total_budget"], d["total_remaining"], d["salary_month"]) == (50000, 49000, "2026-12")
    assert d["wallet_limits"] == sum(w["budget"] for w in client.get("/api/wallets").json())


def test_r41_the_last_salary_stands_in_until_the_new_one_is_in_the_books(client):
    earn(client, "2026-11-30", 50000)
    assert [limits(client, "2027-01")[k] for k in ("total_budget", "salary_month")] == [50000, "2026-12"]
    earn(client, "2026-12-31", 60000)
    assert [limits(client, "2027-01")[k] for k in ("total_budget", "salary_month")] == [60000, "2027-01"]
    assert limits(client)["total_budget"] == 50000


def test_r41_without_a_salary_the_limits_of_the_wallets_count(client):
    earn(client, "2026-12-31", 60000)  # counts for January, so December has none
    d = limits(client)
    assert (d["total_budget"], d["salary_month"]) == (d["wallet_limits"], None)
    assert {share for _, share in d["by_name"].values()} == {None}


def test_r42_a_percent_follows_the_salary_and_an_amount_stays(client):
    earn(client, "2026-11-30", 50000)
    earn(client, "2026-12-31", 60000)
    assert give(client, "Relax", budget=0, budget_percent=20).status_code == 200
    give(client, "Travelling", budget=5000)
    december, january = limits(client)["by_name"], limits(client, "2027-01")["by_name"]
    assert (december["Relax"], january["Relax"]) == ((10000, 20), (12000, 20))
    assert (december["Travelling"], january["Travelling"]) == ((5000, 10), (5000, 8.3))


def test_r42_a_passed_percent_is_named(client, cats):
    earn(client, "2026-11-30", 1000)
    give(client, "Relax", budget=0, budget_percent=10)
    spend(client, cats["Cafe"], 130)
    assert [(o["name"], o["budget"], o["over"]) for o in limits(client)["over_limit"]] == [("Relax", 100, 30)]


@pytest.mark.parametrize("percent", [0, -5, 101])
def test_r42_a_percent_is_above_0_and_at_most_100(client, percent):
    assert give(client, "Relax", budget_percent=percent).status_code == 422
