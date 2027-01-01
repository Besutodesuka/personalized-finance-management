"""R19: what the AI tools change is listed, can be undone, and asks first when it is a lot."""
import pytest

import db
from tool_helper import add, books, category, expense, message, row, use


def undo(client, change_id):
    return client.post(f"/api/changes/{change_id}/undo")


def samples():
    """One call of every tool that changes something, with the rows it needs."""
    e, other = expense(), expense("Netflix", 419, "Subscriptions")
    t = add("transfers", date="2026-12-20", amount=500, direction="debit", description="Mum", purpose="own_account")
    i = add("income", date="2026-12-25", amount=100, description="Refund", source="refund")
    s = add("subscriptions", name="Netflix", amount=419, wallet_id=category("Subscriptions")["wallet_id"])
    p = add("insurance_policies", type="health", insurer="AIA", premium=9000, subscription_id=s)
    return {
        "add_expense": {"amount": 85, "description": "Coffee", "category_name": "Cafe"},
        "edit_expense": {"expense_id": e, "amount": 90, "category_name": "Transport", "tag": "planned"},
        "set_category": {"expense_ids": [e], "category_name": "Transport"},
        "set_payee_category": {"payee": "grab", "category_name": "Transport"},
        "mark_as_transfer": {"expense_ids": [e], "purpose": "savings"},
        "mark_as_expense": {"transfer_id": t, "category_name": "Parents"},
        "add_income": {"amount": 50000, "description": "December salary", "source": "salary"},
        "edit_income": {"income_id": i, "source": "salary", "for_month": "2027-02"},
        "set_limit": {"name": "Cafe", "monthly_limit": 1500},
        "set_total_budget": {"total": 36000},
        "add_category": {"name": "Pets", "wallet_name": "Relax"},
        "rename_category": {"category_name": "Cafe", "new_name": "Coffee shops"},
        "add_subscription": {"name": "Spotify", "amount": 149},
        "edit_subscription": {"subscription_id": s, "active": False},
        "tag_subscription_charge": {"expense_id": other, "subscription_id": s},
        "add_insurance_policy": {"type": "travel", "insurer": "Allianz", "premium": 900},
        "log_insurance_claim": {"policy_id": p, "date": "2026-12-28", "amount_claimed": 3000},
    }


CHANGING = ["add_expense", "edit_expense", "set_category", "set_payee_category", "mark_as_transfer", "mark_as_expense",
            "add_income", "edit_income", "set_limit", "set_total_budget", "add_category", "rename_category",
            "add_subscription", "edit_subscription", "tag_subscription_charge", "add_insurance_policy",
            "log_insurance_claim"]


@pytest.mark.parametrize("tool", CHANGING)
def test_undo_puts_every_table_back(client, tool):
    args = samples()[tool]
    before = books()
    done = use(tool, **args)
    assert done["ok"], done
    assert books() != before
    assert undo(client, done["change_id"]).json()["ok"]
    assert books() == before


def test_a_change_can_be_undone_once(client):
    done = use("add_expense", amount=85, description="Coffee", category_name="Cafe")
    assert undo(client, done["change_id"]).status_code == 200
    again = undo(client, done["change_id"])
    assert (again.status_code, "already" in again.json()["detail"]) == (409, True)
    assert undo(client, "nope").status_code == 404


def test_undo_refuses_a_row_that_was_changed_since(client):
    e = expense()
    done = use("edit_expense", expense_id=e, amount=90)
    with db.get_db() as conn:
        db.update(conn, "expenses", e, {"description": "Taxi"})
    refused = undo(client, done["change_id"])
    assert refused.status_code == 409 and "Taxi" in refused.json()["detail"]
    assert row("expenses", e)["amount"] == 90
    with db.get_db() as conn:  # refusing must not use the undo up
        db.update(conn, "expenses", e, {"description": "Grab"})
    assert undo(client, done["change_id"]).status_code == 200


def test_undo_does_not_take_away_a_category_that_is_in_use(client):
    done = use("add_category", name="Pets", wallet_name="Relax")
    e = expense(category_name="Pets")
    refused = undo(client, done["change_id"])
    assert refused.status_code == 409 and "Pets" in refused.json()["detail"]
    assert row("expenses", e)["category_id"] == category("Pets")["id"]


def test_a_tool_that_fails_halfway_changes_nothing(client):
    e = expense()
    before = books()
    failed = use("set_category", expense_ids=[e, "no-such-id"], category_name="Transport")
    assert not failed["ok"] and "no-such-id" in failed["error"]
    assert books() == before


def test_a_new_column_does_not_stop_an_older_undo(client):
    e = expense()
    done = use("edit_expense", expense_id=e, amount=90)
    with db.get_db() as conn:
        conn.execute("ALTER TABLE expenses ADD COLUMN colour TEXT DEFAULT 'red'")
    assert undo(client, done["change_id"]).status_code == 200


# --- Many rows at once ---

def test_the_chat_asks_before_it_changes_more_than_ten_rows(client):
    ids = [expense() for _ in range(11)]
    before = books()
    asked = use("set_payee_category", message(), payee="grab", category_name="Transport")
    assert asked["ok"] and "change_id" not in asked
    assert "11" in asked["summary"] and "yes" in asked["summary"].lower()
    assert books() == before

    applied = client.post(f"/api/changes/pending/{asked['pending_id']}/apply").json()
    assert applied["ok"] and applied["change_id"]
    assert all(row("expenses", e)["category_id"] == category("Transport")["id"] for e in ids)
    assert undo(client, applied["change_id"]).status_code == 200
    assert books() == before


def test_ten_rows_are_changed_at_once(client):
    for _ in range(10):
        expense()
    assert use("set_payee_category", message(), payee="grab", category_name="Transport")["change_id"]


def test_the_ten_rows_are_counted_over_the_whole_message(client):
    turn, ids = message(), [expense() for _ in range(12)]
    first = use("set_category", turn, expense_ids=ids[:8], category_name="Transport")
    second = use("set_category", turn, expense_ids=ids[8:], category_name="Transport")
    assert "change_id" in first and "pending_id" in second


def test_an_mcp_client_is_not_asked(client):
    for _ in range(11):
        expense()
    assert use("set_payee_category", payee="grab", category_name="Transport")["change_id"]


def test_a_waiting_change_is_refused_when_the_rows_changed_meanwhile(client):
    ids = [expense() for _ in range(11)]
    asked = use("set_payee_category", message(), payee="grab", category_name="Transport")
    client.delete(f"/api/expenses/{ids[0]}")
    before = books()
    refused = client.post(f"/api/changes/pending/{asked['pending_id']}/apply")
    assert refused.status_code == 409
    assert books() == before


def test_a_waiting_change_is_applied_once(client):
    for _ in range(11):
        expense()
    asked = use("set_payee_category", message(), payee="grab", category_name="Transport")
    assert client.post(f"/api/changes/pending/{asked['pending_id']}/apply").status_code == 200
    assert client.post(f"/api/changes/pending/{asked['pending_id']}/apply").status_code == 409
    assert client.post("/api/changes/pending/nope/apply").status_code == 404


def test_the_undo_tool_takes_back_the_last_change(client):
    before = books()
    use("add_expense", amount=85, description="Coffee", category_name="Cafe")
    use("add_expense", amount=60, description="Tea", category_name="Cafe")
    assert "Tea" in use("undo_change")["summary"]
    assert "Coffee" in use("undo_change")["summary"]
    assert books() == before
    assert not use("undo_change")["ok"]
