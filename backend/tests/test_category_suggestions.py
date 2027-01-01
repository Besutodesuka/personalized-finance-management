"""R17: categories for expenses that are already saved. Nothing changes before the owner has reviewed it."""
from types import SimpleNamespace

import pytest

import ai_provider
from db import get_db, insert, new_id
from pdf_helper import bank_pdf
from test_statement_upload import draft


@pytest.fixture
def cats(client):
    wallet = client.get("/api/wallets").json()[0]["id"]
    client.post("/api/categories", json={"name": "Uncategorized", "wallet_id": wallet})
    return {c["name"]: c for c in client.get("/api/categories").json()}


@pytest.fixture
def spend(cats):
    def add(desc, amount=100, category="Uncategorized", date="2026-12-01", line_type=None):
        eid = new_id()
        with get_db() as conn:
            insert(conn, "expenses", {
                "id": eid, "date": date, "amount": amount, "description": desc, "line_type": line_type,
                "category_id": cats[category]["id"] if category in cats else category,
                "wallet_id": cats["Uncategorized"]["wallet_id"]})
        return eid
    return add


@pytest.fixture
def ai(monkeypatch):
    """`ai.answers` maps part of a description to the AI's decision; `ai.asked` holds each call."""
    fake = SimpleNamespace(answers={}, asked=[])

    def complete(system, user, schema, provider, on_text=None):
        rows = [r.split(": ", 1) for r in user.splitlines() if r.split(": ")[0].isdigit()]
        fake.asked.append({"provider": provider, "rows": [text for _, text in rows], "prompt": user})
        return {"items": [{"i": int(n), **answer} for n, text in rows
                          for needle, answer in fake.answers.items() if needle in text]}

    monkeypatch.setattr(ai_provider, "complete", complete)
    return fake


def scan(client):
    resp = client.post("/api/expenses/suggestions")
    assert resp.status_code == 200, resp.text
    return resp.json()


def by_name(result):
    return {s["description"]: s for s in result["suggestions"]}


def apply(client, *choices):
    return client.post("/api/expenses/suggestions/apply", json={"choices": list(choices)})


def saved(client):
    return {e["id"]: e for e in client.get("/api/expenses").json()}


def dump():
    with get_db() as conn:
        return list(conn.iterdump())


def expense(category):
    return {"kind": "expense", "category": category}


# --- Suggesting ---

def test_r17_suggesting_writes_nothing(client, spend, ai, cats):
    ai.answers["SOME CLINIC"] = expense("Health")
    spend("SOME CLINIC")
    before = dump()
    found = by_name(scan(client))
    assert found["SOME CLINIC"]["category_id"] == cats["Health"]["id"]
    assert found["SOME CLINIC"]["matched_by"] == "ai"
    assert dump() == before


def test_r17_only_a_payee_nothing_else_knows_reaches_the_local_ai(client, spend, ai, cats):
    with get_db() as conn:
        insert(conn, "payee_rules", {"key": "debit:mrs green", "kind": "expense", "category_id": cats["Gifts & Events"]["id"]})
    spend("MRS GREEN")
    spend("STARBUCKS SIAM")
    spend("SOME CLINIC")
    found = by_name(scan(client))
    assert (found["MRS GREEN"]["matched_by"], found["MRS GREEN"]["category_id"]) == ("remembered", cats["Gifts & Events"]["id"])
    assert (found["STARBUCKS SIAM"]["matched_by"], found["STARBUCKS SIAM"]["category_id"]) == ("rule", cats["Cafe"]["id"])
    assert [a["provider"] for a in ai.asked] == ["local"]
    assert ai.asked[0]["rows"] == ["OUT 100.00 SOME CLINIC"]


def test_r17_a_payee_is_asked_about_once(client, spend, ai):
    ids = [spend("SOME CLINIC (ENET)" if n % 2 else "SOME CLINIC (MOB)", amount=10) for n in range(20)]
    result = scan(client)
    assert len(ai.asked[0]["rows"]) == 1
    (group,) = result["suggestions"]
    assert {e["id"] for e in group["expenses"]} == set(ids)
    assert group["total"] == 200


@pytest.mark.parametrize("answer", [
    expense("Yachts"), expense("Uncategorized"), {"kind": "transfer", "purpose": "own_account", "category": "Health"}])
def test_r17_an_unusable_answer_is_no_suggestion(client, spend, ai, answer):
    ai.answers["SOMCHAI"] = answer
    spend("SOMCHAI")
    found = by_name(scan(client))["SOMCHAI"]
    assert (found["category_id"], found["purpose"], found["matched_by"]) == (None, None, None)


def test_r17_uncategorized_is_not_offered_to_the_ai(client, spend, ai):
    spend("SOME CLINIC")
    scan(client)
    assert "Uncategorized" not in ai.asked[0]["prompt"]


def test_r2_a_payee_the_owner_called_a_transfer_is_suggested_as_one(client, spend, ai):
    with get_db() as conn:
        insert(conn, "payee_rules", {"key": "debit:my savings", "kind": "transfer", "purpose": "savings"})
    spend("MY SAVINGS")
    found = by_name(scan(client))["MY SAVINGS"]
    assert (found["category_id"], found["purpose"], found["matched_by"]) == (None, "savings", "remembered")
    assert ai.asked == []


def test_r17_sorted_expenses_interest_and_fees_are_left_alone(client, spend, ai):
    spend("LUNCH", category="Dining Out")
    spend("INTEREST", line_type="interest")
    spend("LATE FEE", line_type="fee")
    assert scan(client)["suggestions"] == []
    assert ai.asked == []


def test_r17_an_expense_whose_category_was_deleted_is_scanned(client, spend, ai):
    spend("SOME CLINIC", category="deleted-long-ago")
    assert "SOME CLINIC" in by_name(scan(client))


def test_r17_a_refund_gets_keyword_help_but_is_not_sent_to_the_ai(client, spend, ai, cats):
    spend("STARBUCKS SIAM", amount=-50)
    spend("SOME CLINIC", amount=-50)
    found = by_name(scan(client))
    assert found["STARBUCKS SIAM"]["category_id"] == cats["Cafe"]["id"]
    assert found["SOME CLINIC"]["category_id"] is None
    assert ai.asked == []


def test_r17_when_the_local_model_is_off_the_page_says_so_and_claude_is_not_asked(client, spend, monkeypatch):
    monkeypatch.setattr(ai_provider, "VLLM_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(ai_provider, "_claude", lambda *a: pytest.fail("statement text went to Claude"))
    spend("STARBUCKS SIAM")
    spend("SOME CLINIC")
    result = scan(client)
    assert "not running" in result["ai_error"]
    assert by_name(result)["STARBUCKS SIAM"]["matched_by"] == "rule"
    assert by_name(result)["SOME CLINIC"]["category_id"] is None


# --- Applying ---

def test_r17_only_the_ticked_rows_change_category_and_wallet(client, spend, cats):
    a, b, c = spend("A"), spend("B"), spend("C")
    resp = apply(client, {"expense_ids": [a, b], "category_id": cats["Cafe"]["id"]})
    assert resp.json() == {"ok": True, "updated": 2, "skipped": 0}
    rows = saved(client)
    assert {rows[i]["category_id"] for i in (a, b)} == {cats["Cafe"]["id"]}
    assert {rows[i]["wallet_id"] for i in (a, b)} == {cats["Cafe"]["wallet_id"]}
    assert rows[c]["category_id"] == cats["Uncategorized"]["id"]


def test_r17_a_row_sorted_by_hand_since_the_scan_is_kept(client, spend, cats):
    a = spend("A", category="Health")
    resp = apply(client, {"expense_ids": [a, "deleted-since"], "category_id": cats["Cafe"]["id"]})
    assert resp.json() == {"ok": True, "updated": 0, "skipped": 2}
    assert saved(client)[a]["category_id"] == cats["Health"]["id"]


@pytest.mark.parametrize("bad", ["no-such-category", "Uncategorized"])
def test_r17_one_bad_category_changes_nothing(client, spend, cats, bad):
    a, b = spend("A"), spend("B")
    before = dump()
    resp = apply(client, {"expense_ids": [a], "category_id": cats["Cafe"]["id"], "edited": True},
                 {"expense_ids": [b], "category_id": cats[bad]["id"] if bad in cats else bad})
    assert resp.status_code == 400
    assert dump() == before


def test_r17_a_changed_suggestion_is_used_by_the_next_import(client, spend, cats, ai):
    apply(client, {"expense_ids": [spend("SOME CLINIC (ENET)")], "category_id": cats["Self-care"]["id"], "edited": True},
          {"expense_ids": [spend("OTHER SHOP")], "category_id": cats["Cafe"]["id"]})
    d = draft(client, bank_pdf([("2026-12-20", "SOME CLINIC", -300), ("2026-12-21", "OTHER SHOP", -40)]))
    clinic, other = d["rows"]
    assert (clinic["matched_by"], clinic["category_id"]) == ("remembered", cats["Self-care"]["id"])
    assert other["matched_by"] is None, "a suggestion that was only accepted is not a decision about the payee"


# --- R2: money moved to the owner's own account is not spending ---

def moved():
    with get_db() as conn:
        return [(r["date"], r["amount"], r["direction"], r["purpose"], r["statement_id"])
                for r in conn.execute("SELECT * FROM transfers ORDER BY date")]


def test_r2_a_saved_expense_to_my_own_account_becomes_a_transfer(client, spend, cats):
    out, back = spend("TO 002-1112223334", 5000, date="2026-12-01"), spend("TO 002-1112223334", -200, date="2026-12-02")
    lunch = spend("LUNCH", 80)
    resp = apply(client, {"expense_ids": [out, back], "purpose": "own_account", "edited": True})
    assert resp.json() == {"ok": True, "updated": 2, "skipped": 0}
    assert moved() == [("2026-12-01", 5000, "debit", "own_account", None), ("2026-12-02", 200, "credit", "own_account", None)]
    assert list(saved(client)) == [lunch]
    assert client.get("/api/overview?round=2026-12").json()["spent"] == 80


def test_r2_the_next_import_knows_my_own_account(client, spend, ai):
    apply(client, {"expense_ids": [spend("TO 002-1112223334 (ENET)")], "purpose": "own_account", "edited": True})
    (row,) = draft(client, bank_pdf([("2026-12-20", "TO 002-1112223334", -700)]))["rows"]
    assert (row["kind"], row["purpose"], row["matched_by"]) == ("transfer", "own_account", "remembered")


def test_r2_a_moved_row_still_leaves_with_its_statement(client, spend, ai):
    d = draft(client, bank_pdf([("2026-12-20", "TO 002-1112223334", -700)]))
    client.post(f"/api/statements/{d['id']}/import", json={"rows": [{"index": 0, "include": True, "kind": "expense"}]})
    apply(client, {"expense_ids": list(saved(client)), "purpose": "own_account"})
    assert moved() == [("2026-12-20", 700, "debit", "own_account", d["id"])]
    client.delete(f"/api/statements/{d['id']}")
    assert moved() == []


def test_r2_a_row_sorted_by_hand_is_not_moved(client, spend):
    a = spend("A", category="Health")
    assert apply(client, {"expense_ids": [a], "purpose": "own_account"}).json()["skipped"] == 1
    assert (list(saved(client)), moved()) == ([a], [])


@pytest.mark.parametrize("bad", [{"purpose": "a gift"}, {}, {"purpose": "savings", "category_id": "Cafe"}])
def test_r2_a_choice_is_one_category_or_one_known_purpose(client, spend, cats, bad):
    a, b = spend("A"), spend("B")
    bad = {k: cats[v]["id"] if k == "category_id" else v for k, v in bad.items()}
    before = dump()
    resp = apply(client, {"expense_ids": [a], "purpose": "own_account", "edited": True}, {"expense_ids": [b]} | bad)
    assert resp.status_code == 400
    assert dump() == before
