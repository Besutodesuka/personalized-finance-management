"""R20: one list of tools for the chat and for MCP clients. Undo of each one is in test_changes.py."""
import asyncio

import pytest

import tools
from test_changes import CHANGING, samples
from tool_helper import add, books, category, expense, row, use

READING = ["find_expenses", "round_summary", "card_round", "budget_status", "list_statements", "list_income_and_transfers",
           "list_subscriptions", "list_insurance"]


def listed():
    return {t.name: t for t in asyncio.run(tools.mcp.list_tools())}


def test_the_list_holds_what_was_agreed_and_nothing_that_deletes_or_imports():
    assert set(listed()) == {*READING, *CHANGING, "undo_change"}
    assert not [n for n in listed() if any(word in n for word in ("delete", "remove", "import", "upload", "page"))]


def test_every_tool_explains_itself_and_says_whether_it_changes_something():
    for name, tool in listed().items():
        assert tool.description, name
        assert tool.annotations.read_only_hint is (name in READING), name


@pytest.mark.parametrize("tool", READING)
def test_a_reading_tool_changes_nothing(client, tool):
    samples()
    before = books()
    answer = use(tool)
    assert answer["ok"] and answer["summary"], answer
    assert "change_id" not in answer
    assert books() == before


@pytest.mark.parametrize("tool, args", [
    ("edit_expense", {"expense_id": "nope", "amount": 1}),
    ("set_category", {"expense_ids": ["nope"], "category_name": "Cafe"}),
    ("set_payee_category", {"payee": "nobody", "category_name": "Cafe"}),
    ("mark_as_transfer", {"expense_ids": ["nope"], "purpose": "savings"}),
    ("mark_as_expense", {"transfer_id": "nope", "category_name": "Cafe"}),
    ("edit_income", {"income_id": "nope", "amount": 1}),
    ("edit_subscription", {"subscription_id": "nope", "active": False}),
    ("tag_subscription_charge", {"expense_id": "nope"}),
    ("log_insurance_claim", {"policy_id": "nope", "date": "2026-12-01"}),
    ("undo_change", {"change_id": "nope"}),
    ("add_expense", {"amount": 1, "description": "x", "category_name": "Spaceships"}),
    ("add_category", {"name": "Pets", "wallet_name": "Nowhere"}),
    ("rename_category", {"category_name": "Spaceships", "new_name": "x"}),
    ("set_limit", {"name": "Spaceships", "monthly_limit": 1}),
    ("add_subscription", {"name": "x", "amount": 1, "category_name": "Nowhere"}),
    ("edit_subscription", {"subscription_id": "nope", "category_name": "Cafe"}),
    ("add_insurance_policy", {"type": "travel", "insurer": "x", "premium": 1, "tax_deductible": True}),
])
def test_a_wrong_id_or_name_is_explained_and_changes_nothing(client, tool, args):
    before = books()
    answer = use(tool, **args)
    assert not answer["ok"] and answer["error"], answer
    assert books() == before


@pytest.mark.parametrize("tool, args, says", [
    ("add_expense", {"amount": -5, "description": "x"}, "amount"),
    ("add_expense", {"amount": 5, "description": "x", "date": "yesterday"}, "date"),
    ("add_expense", {"amount": 5}, "description"),
    ("add_income", {"amount": 5, "description": "x", "source": "lottery"}, "source"),
    ("add_expense", {"amount": 5, "description": "x", "colour": "red"}, "colour"),
    ("fly_to_the_moon", {}, "fly_to_the_moon"),
])
def test_a_wrong_argument_is_explained_in_one_line(client, tool, args, says):
    answer = use(tool, **args)
    assert not answer["ok"]
    assert says in answer["error"] and "\n" not in answer["error"] and "http" not in answer["error"]


# --- Expenses ---

def saved():
    from db import get_db
    with get_db() as conn:
        return dict(conn.execute("SELECT * FROM expenses").fetchone())


def test_an_expense_takes_the_wallet_of_its_category_and_no_tag(client):
    use("add_expense", amount=85, description="Coffee", category_name="cafe", wallet_name="Basic Survival")
    assert (saved()["category_id"], saved()["wallet_id"], saved()["type"]) == (
        category("Cafe")["id"], category("Cafe")["wallet_id"], None)


def test_an_expense_without_a_category_uses_what_the_owner_chose_for_that_payee(client):
    old = expense("Somchai Noodles", 60)
    use("set_payee_category", payee="somchai", category_name="Dining Out")
    client.delete(f"/api/expenses/{old}")
    use("add_expense", amount=70, description="Somchai Noodles")
    assert saved()["category_id"] == category("Dining Out")["id"]


def test_an_expense_nobody_can_place_is_left_uncategorized(client):
    use("add_expense", amount=70, description="Zzyzx", wallet_name="Relax")
    assert saved()["category_id"] == category("Uncategorized")["id"]
    assert saved()["wallet_id"] == category("Cafe")["wallet_id"]


def test_a_name_that_fits_two_categories_is_not_guessed(client):
    answer = use("add_expense", amount=5, description="x", category_name="ing")
    assert not answer["ok"]
    assert "Dining Out" in answer["error"]


def test_a_short_id_is_enough_when_it_fits_one_row(client):
    e = expense()
    assert use("edit_expense", expense_id=e[:8], amount=90)["ok"]
    assert row("expenses", e)["amount"] == 90
    assert not use("edit_expense", expense_id=e[:3], amount=91)["ok"]


def test_editing_a_refund_keeps_it_a_refund(client):
    e = expense(amount=-100)
    use("edit_expense", expense_id=e, amount=120)
    assert row("expenses", e)["amount"] == -120


def test_a_tag_can_be_taken_off(client):
    e = expense(type="planned")
    use("edit_expense", expense_id=e, tag="none")
    assert row("expenses", e)["type"] is None


def test_a_payee_is_moved_in_every_month_and_remembered(client):
    a, b, other = expense(date="2026-10-01"), expense("GRAB  Bangkok", date="2026-12-01"), expense("Shell")
    use("set_payee_category", payee="grab", category_name="Transport")
    assert [row("expenses", e)["category_id"] == category("Transport")["id"] for e in (a, b, other)] == [True, True, False]


def test_a_transfer_leaves_spending_and_can_come_back(client):
    e = expense(statement_id="s1")
    use("mark_as_transfer", expense_ids=[e], purpose="own_account")
    assert row("expenses", e) is None
    assert (row("transfers", e)["purpose"], row("transfers", e)["direction"], row("transfers", e)["statement_id"]) == (
        "own_account", "debit", "s1")
    use("mark_as_expense", transfer_id=e, category_name="Parents")
    assert row("transfers", e) is None
    assert (row("expenses", e)["amount"], row("expenses", e)["category_id"], row("expenses", e)["statement_id"]) == (
        100, category("Parents")["id"], "s1")


def test_find_expenses_counts_all_and_shows_sixty(client):
    for _ in range(61):
        expense()
    found = use("find_expenses", month="2026-12")
    assert (found["count"], found["total"], len(found["expenses"])) == (61, 6100, 60)
    assert use("find_expenses", text="GRAB")["count"] == 61
    expense(amount=999, date="2026-12-01")  # the oldest, so not among the sixty
    found = use("find_expenses", month="2026-12")
    assert found["largest_rows"][0]["amount"] == 999 and found["by_date"][0]["count"] == 61
    assert use("find_expenses", category_name="Transport")["count"] == 0


# --- Limits ---

def test_a_limit_goes_to_the_wallet_or_the_category_of_that_name(client):
    use("set_limit", name="Relax", monthly_limit=4000)
    use("set_limit", name="Cafe", monthly_limit=1500)
    assert next(w for w in client.get("/api/wallets").json() if w["name"] == "Relax")["budget"] == 4000
    assert category("Cafe")["budget"] == 1500
    use("set_limit", name="Cafe", monthly_limit=0)
    assert category("Cafe")["budget"] is None


def test_the_total_is_shared_out_exactly(client):
    use("set_total_budget", total=36001)
    assert sum(w["budget"] for w in client.get("/api/wallets").json()) == 36001


def test_r42_the_tools_know_a_limit_in_percent(client):
    add("income", date="2026-11-30", amount=50000, description="Salary", source="salary")
    relax = next(w for w in client.get("/api/wallets").json() if w["name"] == "Relax")
    client.put(f"/api/wallets/{relax['id']}", json=relax | {"budget": 0, "budget_percent": 20})
    status = use("budget_status", month="2026-12")
    assert status["monthly_limit"] == 50000
    assert next(w for w in status["wallets"] if w["name"] == "Relax")["limit"] == 10000
    use("set_total_budget", total=40000)
    after = client.get("/api/wallets").json()
    assert (sum(w["budget"] for w in after), {w["budget_percent"] for w in after}) == (40000, {None})
    client.put(f"/api/wallets/{relax['id']}", json=relax | {"budget": 0, "budget_percent": 20})
    use("set_limit", name="Relax", monthly_limit=4000)
    assert [(w["budget"], w["budget_percent"]) for w in client.get("/api/wallets").json() if w["name"] == "Relax"] == [(4000, None)]


def test_a_category_is_not_added_twice(client):
    assert not use("add_category", name="cafe", wallet_name="Relax")["ok"]
    assert not use("rename_category", category_name="Cafe", new_name="transport")["ok"]


# --- Subscriptions ---

def test_a_charge_is_tagged_and_untagged(client):
    e = expense("Netflix", 419, "Subscriptions")
    s = add("subscriptions", name="Netflix", amount=419, category_id=category("Subscriptions")["id"])
    use("tag_subscription_charge", expense_id=e, subscription_id=s)
    assert row("expenses", e)["subscription_id"] == s
    assert use("list_subscriptions")["subscriptions"][0]["total_paid"] == 419
    use("tag_subscription_charge", expense_id=e)
    assert row("expenses", e)["subscription_id"] is None


def test_r39_a_subscription_moves_to_another_category(client):
    s = add("subscriptions", name="Netflix", amount=419, category_id=category("Subscriptions")["id"])
    use("edit_subscription", subscription_id=s, category_name="Entertainment")
    assert row("subscriptions", s)["category_id"] == category("Entertainment")["id"]
    assert use("list_subscriptions")["subscriptions"][0]["category"] == "Entertainment"
    use("add_subscription", name="Gym", amount=900, category_name="Fitness & Sport")
    use("add_subscription", name="Spotify", amount=149)
    assert {x["name"]: x["category"] for x in use("list_subscriptions")["subscriptions"]} == {
        "Netflix": "Entertainment", "Gym": "Fitness & Sport", "Spotify": "Subscriptions"}


# --- MCP clients ---

@pytest.fixture
def mcp_client(client):
    import main
    from fastapi.testclient import TestClient
    with TestClient(main.app, base_url="http://127.0.0.1:8010") as started:
        yield started


def ask(mcp_client, method, **headers):
    return mcp_client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": {}}, headers={
        "Accept": "application/json, text/event-stream"} | headers)


def test_an_mcp_client_sees_the_same_list(mcp_client):
    answer = ask(mcp_client, "tools/list")
    assert answer.status_code == 200
    assert all(f'"name":"{name}"' in answer.text for name in listed())


def test_another_website_cannot_use_the_tools(mcp_client):
    assert ask(mcp_client, "tools/list", Origin="http://evil.example").status_code == 403
    assert ask(mcp_client, "tools/list", Host="evil.example").status_code == 421


def test_a_crash_does_not_show_its_details_to_an_mcp_client(client, monkeypatch):
    monkeypatch.setattr(tools.dashboard, "get_dashboard", lambda month: 1 / 0)
    answer = use("budget_status")
    assert not answer["ok"] and "division" not in answer["error"]
