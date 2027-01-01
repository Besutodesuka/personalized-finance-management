"""Uploading a statement: read, review, import. Requirement IDs are in PRODUCT.md."""
import json

import pytest

import ai_provider
from db import get_db
from pdf_helper import bank_pdf, card_pdf, encrypt
from routers import statements
from routers.card_reader import add_purchases

DOC = {"bank": "bbl", "account_last4": "1234", "period_start": "2026-11-19", "period_end": "2026-12-18",
       "due_date": "2027-01-02", "previous_balance": 5000, "payments": 5000, "interest": 0, "fees": 0,
       "total_due": 1500, "minimum_due": 150}


def line(date, desc, amount, type="purchase", category="Dining Out", no=None, total=None):
    return {"date": date, "description": desc, "amount": amount, "type": type,
            "category": category, "installment_no": no, "installment_total": total}


CARD_ROWS = [line("2026-11-20", "PAYMENT THANK YOU", 5000, "payment", None),
             line("2026-12-01", "SUSHI BAR", 500),
             line("2026-08-10", "IPHONE STORE 4/10", 1000, "installment", "Shopping", 4, 10)]


@pytest.fixture
def ai(monkeypatch):
    """Fake provider. `ai.card` and `ai.bank` hold the replies; `ai.sent` records each call."""
    class Fake:
        def __init__(self):
            self.card = {"statement": dict(DOC), "rows": list(CARD_ROWS)}
            self.bank = {}
            self.sent = []
            self.progress = []  # what the page would show after each row

        def write(self, answer, rows, on_text):
            for n in range(len(answer[rows]) + 1):
                on_text(json.dumps({rows: answer[rows][:n]}))
                self.progress.append(statements.list_statements()[0]["progress"])

    fake = Fake()

    def complete(system, user, schema, provider, on_text):
        fake.sent.append({"user": user, "provider": provider})
        if "statement" in schema["properties"]:
            fake.write(fake.card, "rows", on_text)
            return fake.card
        items = []
        for raw in user.splitlines():
            head, _, text = raw.partition(": ")
            for needle, answer in fake.bank.items():
                if head.isdigit() and needle in text:
                    items.append({"i": int(head), **answer})
        fake.write({"items": items}, "items", on_text)
        return {"items": items}

    monkeypatch.setattr(ai_provider, "complete", complete)
    return fake


def upload(client, pdf, password="", **form):
    return client.post("/api/statements", data={"password": password, **form},
                       files={"file": ("s.pdf", pdf, "application/pdf")})


def draft(client, pdf, **form):
    resp = upload(client, pdf, **form)
    assert resp.status_code == 202, resp.text
    return client.get(f"/api/statements/{resp.json()['id']}").json()


def accept(client, d, **edits):
    """Import a draft as proposed. `edits` maps a row ('r0') to changed fields."""
    rows = [{k: r[k] for k in ("index", "include", "kind", "category_id", "purpose", "source")}
            | edits.get(f"r{r['index']}", {}) for r in d["rows"]]
    return client.post(f"/api/statements/{d['id']}/import", json={"rows": rows})


def categories(client):
    return {c["name"]: c["id"] for c in client.get("/api/categories").json()}


# --- R9: reading ---

def test_r9_card_statement_becomes_a_reviewable_draft(client, ai):
    d = draft(client, card_pdf())
    assert d["status"] == "review"
    assert d["doc_type"] == "credit_card"
    assert d["total_due"] == 1500
    assert [r["kind"] for r in d["rows"]] == ["transfer", "expense", "expense"]
    assert client.get("/api/expenses").json() == []


def test_r9_card_total_that_adds_up_is_verified(client, ai):
    assert draft(client, card_pdf())["check"]["ok"] is True


def test_r9_card_total_that_does_not_add_up_shows_the_difference(client, ai):
    ai.card["rows"] = CARD_ROWS[:2]
    check = draft(client, card_pdf())["check"]
    assert check["ok"] is False
    assert check["difference"] == 1000


def test_r9_a_card_file_that_only_lists_payments_is_explained(client, ai):
    ai.card = {"statement": DOC | {"total_due": None, "due_date": None}, "rows": CARD_ROWS[:1]}
    check = draft(client, card_pdf())["check"]
    assert check["ok"] is False
    assert "monthly" in check["message"]


@pytest.mark.parametrize("chosen", ["auto", "credit_card"])
def test_r9_the_account_that_pays_the_card_is_not_read_as_the_card(client, ai, chosen):
    """Its lines name the card, but only an account has a running balance."""
    pdf = bank_pdf([("2026-12-01", "TRF FR OTH BK", 6000), ("2026-12-02", "BBL CREDIT CARD PAYMENT DUE", -6000)])
    d = draft(client, pdf, doc_type=chosen)
    assert d["doc_type"] == "bank"
    assert [(r["direction"], r["balance"]) for r in d["rows"]] == [("credit", 16000), ("debit", 10000)]


def test_r9_bank_rows_are_checked_against_running_balances(client, ai):
    d = draft(client, bank_pdf([("2026-12-01", "SHOP", -100), ("2026-12-02", "SALARY", 500)]))
    assert d["doc_type"] == "bank"
    assert d["check"]["ok"] is True


def test_r9_wrong_password_is_refused_and_nothing_is_stored(client, ai):
    resp = upload(client, encrypt(card_pdf(), "right"), password="wrong")
    assert resp.status_code == 400
    assert "password" in resp.json()["detail"].lower()
    assert client.get("/api/statements").json() == []


def test_r9_right_password_opens_the_file(client, ai):
    assert draft(client, encrypt(card_pdf(), "right"), password="right")["status"] == "review"


def test_r9_pdf_without_transactions_is_a_clear_failure(client, ai):
    ai.card["rows"] = []
    d = draft(client, card_pdf())
    assert d["status"] == "failed"
    assert "no transactions" in d["error"].lower()


# --- R10: providers and privacy ---

def test_r10_claude_is_the_default_provider(client, ai):
    draft(client, card_pdf())
    assert ai.sent[0]["provider"] == "claude"


def test_r10_local_model_can_be_selected(client, ai):
    draft(client, card_pdf(), provider="local")
    assert ai.sent[0]["provider"] == "local"


def test_r10_unknown_provider_is_refused(client, ai):
    assert upload(client, card_pdf(), provider="nope").status_code == 400


def test_r10_provider_failure_is_reported_without_fallback(client, monkeypatch):
    calls = []

    def broken(system, user, schema, provider, on_text):
        calls.append(provider)
        raise ai_provider.AIError("Claude CLI is not signed in")

    monkeypatch.setattr(ai_provider, "complete", broken)
    d = draft(client, card_pdf())
    assert d["status"] == "failed"
    assert "not signed in" in d["error"]
    assert calls == ["claude"]


def test_r10_failed_file_can_be_uploaded_again(client, ai, monkeypatch):
    good = ai_provider.complete

    def broken(*args):
        raise ai_provider.AIError("busy")

    monkeypatch.setattr(ai_provider, "complete", broken)
    assert draft(client, card_pdf())["status"] == "failed"
    monkeypatch.setattr(ai_provider, "complete", good)
    assert draft(client, card_pdf())["status"] == "review"


def test_r10_long_numbers_are_masked_before_they_are_sent(client, ai):
    draft(client, bank_pdf([("2026-12-01", "TR to 9876543210", -100)]))
    assert "9876543210" not in ai.sent[0]["user"]
    assert "3210" in ai.sent[0]["user"]


def test_r10_invented_category_is_left_for_the_owner(client, ai):
    ai.bank = {"MYSTERY": {"kind": "expense", "category": "Made Up"}}
    row = draft(client, bank_pdf([("2026-12-01", "MYSTERY", -100)]))["rows"][0]
    assert row["category_id"] is None


def test_r5_the_card_reader_is_told_the_allowed_categories(client, ai):
    """A local model never sees the answer format, so without the list it leaves every category empty."""
    draft(client, card_pdf(), provider="local")
    assert "Dining Out" in ai.sent[0]["user"]


# --- R14: progress while a statement is read ---

LINES = ["20/11/26 20/11/26 PAYMENT THANK YOU 5,000.00-", "01/12/26 02/12/26 SUSHI BAR 500.00",
         "10/08/26 10/08/26 IPHONE STORE 4/10 1,000.00"]


def test_r14_card_progress_counts_rows_against_the_pdf(client, ai):
    d = draft(client, card_pdf(lines=LINES))
    assert [(p["done"], p["total"]) for p in ai.progress] == [(0, 3), (1, 3), (2, 3), (3, 3)]
    assert ai.progress[0]["latest"] is None
    assert ai.progress[2]["latest"] == {"description": "SUSHI BAR", "amount": 500}
    assert ai.progress[2]["seconds"] == 0
    assert d["progress"] is None  # the read is over


def test_r14_no_total_is_shown_when_the_pdf_count_was_wrong(client, ai):
    draft(client, card_pdf(lines=LINES[:2]))
    assert [(p["done"], p["total"]) for p in ai.progress] == [(0, 2), (1, 2), (2, 2), (3, None)]


def test_r14_no_total_is_shown_when_the_pdf_lines_cannot_be_counted(client, ai):
    draft(client, card_pdf())
    assert [p["total"] for p in ai.progress] == [None] * 4


def test_r14_bank_progress_starts_after_the_rows_already_known(client, ai):
    ai.bank = {"MYSTERY": {"kind": "expense", "category": None}}
    draft(client, bank_pdf([("2026-12-01", "STARBUCKS", -100), ("2026-12-02", "MYSTERY", -60)]))
    assert [(p["done"], p["total"]) for p in ai.progress] == [(1, 2), (2, 2)]


def test_r14_a_failed_read_leaves_no_progress(client, ai):
    ai.card["rows"] = []
    assert draft(client, card_pdf())["progress"] is None
    assert statements._progress == {}


# --- R2: transfers are not spending ---

def test_r2_own_account_transfer_is_not_an_expense(client, ai):
    ai.bank = {"BANGKOK": {"kind": "transfer", "purpose": "own_account"}}
    d = draft(client, bank_pdf([("2026-12-01", "TR to BANGKOK BANK", -9000), ("2026-12-02", "NOODLES", -60)]))
    assert accept(client, d).status_code == 200
    assert [e["amount"] for e in client.get("/api/expenses").json()] == [60]


def test_r2_card_payment_line_is_not_an_expense(client, ai):
    accept(client, draft(client, card_pdf()))
    assert sorted(e["amount"] for e in client.get("/api/expenses").json()) == [500, 1000]


def test_r2_refund_reduces_spending(client, ai):
    ai.card["rows"] = CARD_ROWS + [line("2026-12-05", "SUSHI BAR REFUND", 200, "refund")]
    ai.card["statement"]["total_due"] = 1300
    d = draft(client, card_pdf())
    assert d["check"]["ok"] is True
    accept(client, d)
    assert sum(e["amount"] for e in client.get("/api/expenses").json()) == 1300


# --- R6: each transaction counts once ---

def test_r6_same_pdf_twice_is_refused(client, ai):
    draft(client, card_pdf())
    assert upload(client, card_pdf()).status_code == 409


def test_r6_overlapping_rows_arrive_unticked(client, ai):
    accept(client, draft(client, bank_pdf([("2026-12-01", "SHOP", -100)])))
    d = draft(client, bank_pdf([("2026-12-01", "SHOP", -100), ("2026-12-02", "CAFE", -50)]))
    assert [(r["duplicate"], r["include"]) for r in d["rows"]] == [(True, False), (False, True)]


def test_r6_two_identical_purchases_in_one_day_both_count(client, ai):
    d = draft(client, bank_pdf([("2026-12-01", "BTS", -40), ("2026-12-01", "BTS", -40)]))
    assert [r["duplicate"] for r in d["rows"]] == [False, False]


def test_r6_two_open_drafts_that_overlap_count_once(client, ai):
    a = draft(client, bank_pdf([("2026-12-01", "SHOP", -100)]))
    b = draft(client, bank_pdf([("2026-12-01", "SHOP", -100), ("2026-12-02", "CAFE", -50)]))
    accept(client, a)
    assert accept(client, b).json()["skipped_duplicates"] == 1
    assert sorted(e["amount"] for e in client.get("/api/expenses").json()) == [50, 100]


def test_r6_importing_the_same_draft_twice_is_refused(client, ai):
    d = draft(client, card_pdf())
    assert accept(client, d).status_code == 200
    assert accept(client, d).status_code == 409
    assert len(client.get("/api/expenses").json()) == 2


def test_r6_deleting_a_statement_removes_only_its_own_rows(client, ai):
    first = draft(client, bank_pdf([("2026-12-01", "SHOP", -100), ("2026-12-02", "SALARY", 500)]))
    accept(client, first)
    accept(client, draft(client, card_pdf()))
    assert client.delete(f"/api/statements/{first['id']}").status_code == 200
    assert sorted(e["amount"] for e in client.get("/api/expenses").json()) == [500, 1000]
    assert client.get("/api/income").json() == []
    assert client.get("/api/master-wallet").json()["balance"] == 0


# --- Review ---

def test_review_choice_is_remembered_for_the_same_payee(client, ai):
    d = draft(client, bank_pdf([("2026-12-01", "TR to MAE 111", -3000)]))
    cat = categories(client)["Parents"]
    accept(client, d, r0={"kind": "expense", "category_id": cat, "edited": True})
    again = draft(client, bank_pdf([("2027-01-01", "TR to MAE 111", -3000)]))
    assert again["rows"][0]["category_id"] == cat
    assert again["rows"][0]["matched_by"] == "remembered"


def test_review_cannot_change_an_amount(client, ai):
    d = draft(client, bank_pdf([("2026-12-01", "SHOP", -100)]))
    accept(client, d, r0={"amount": 1})
    assert client.get("/api/expenses").json()[0]["amount"] == 100


def test_review_rejects_an_unknown_category_and_imports_nothing(client, ai):
    d = draft(client, bank_pdf([("2026-12-01", "SHOP", -100), ("2026-12-02", "CAFE", -50)]))
    assert accept(client, d, r1={"category_id": "nope"}).status_code == 400
    assert client.get("/api/expenses").json() == []


def test_review_skips_unticked_rows(client, ai):
    d = draft(client, bank_pdf([("2026-12-01", "SHOP", -100), ("2026-12-02", "CAFE", -50)]))
    accept(client, d, r0={"include": False})
    assert [e["amount"] for e in client.get("/api/expenses").json()] == [50]


# --- Card statements from several months ---

def test_r11_monthly_installment_with_the_same_printed_date_is_not_a_duplicate(client, ai):
    """Banks print the purchase date on every monthly line, so two months can look identical."""
    ai.card["rows"] = [line("2026-08-10", "IPHONE STORE", 1000, "installment", "Shopping")]
    accept(client, draft(client, card_pdf()))
    ai.card["statement"] = DOC | {"period_end": "2027-01-18"}
    d = draft(client, card_pdf() + b"\n%next month")
    assert [r["duplicate"] for r in d["rows"]] == [False]


def test_r6_the_same_card_month_exported_again_is_refused(client, ai):
    """The bank app writes different bytes each time, so the file hash does not catch it."""
    draft(client, card_pdf())
    d = draft(client, card_pdf() + b"\n%exported again")
    assert d["status"] == "failed"
    assert "already" in d["error"]


def test_r6_two_cards_closing_on_one_day_are_both_read(client, ai):
    draft(client, card_pdf())
    ai.card["statement"] = DOC | {"account_last4": "9999"}
    assert draft(client, card_pdf() + b"\n%other card")["status"] == "review"


def test_r6_expense_typed_by_hand_is_not_counted_again(client, ai):
    shop = client.get("/api/categories").json()[0]
    client.post("/api/expenses", json={"date": "2026-12-01", "amount": 500, "description": "dinner with friends",
                                       "category_id": shop["id"], "wallet_id": shop["wallet_id"]})
    rows = {r["description"]: r["duplicate"] for r in draft(client, card_pdf())["rows"]}
    assert rows["SUSHI BAR"] is True
    assert rows["PAYMENT THANK YOU"] is False


# --- R15: the original pages beside the rows that were read ---

def page(client, d, number=1):
    return client.get(f"/api/statements/{d['id']}/pages/{number}")


def test_r15_original_pages_can_be_seen_while_checking(client, ai):
    d = draft(client, encrypt(card_pdf(), "secret"), password="secret")
    assert d["pages"] == 1
    shown = page(client, d)
    assert shown.status_code == 200
    assert shown.content.startswith(b"\x89PNG")
    assert shown.headers["cache-control"] == "no-store"  # a browser must not keep a copy either
    assert page(client, d, 0).status_code == page(client, d, 2).status_code == 404


@pytest.mark.parametrize("finish", [
    lambda client, d: accept(client, d), lambda client, d: client.delete(f"/api/statements/{d['id']}")])
def test_r15_original_is_forgotten_once_the_check_is_over(client, ai, finish):
    d = draft(client, card_pdf())
    assert finish(client, d).status_code == 200
    assert page(client, d).status_code == 404
    assert d["id"] not in statements._originals


def test_r15_original_is_forgotten_when_reading_fails(client, ai):
    ai.card["rows"] = []
    d = draft(client, card_pdf())
    assert d["status"] == "failed"
    assert d["id"] not in statements._originals


def test_r15_rows_can_still_be_checked_after_a_restart(client, ai):
    d = draft(client, card_pdf())
    statements._originals.clear()
    assert client.get(f"/api/statements/{d['id']}").json()["pages"] == 0
    assert page(client, d).status_code == 404
    assert accept(client, d).status_code == 200


@pytest.mark.parametrize("closing, due", [("2569-12-18", "2570-01-02"), ("2069-12-18", "2070-01-02")])
def test_r9_buddhist_years_the_ai_did_not_convert_are_converted(client, ai, closing, due):
    """Qwen4 copied 18/12/2569 as 2569-12-18, which files the round 543 years away."""
    ai.card["statement"] |= {"period_end": closing, "due_date": due}
    ai.card["rows"] = [line("2567-02-29", "SUSHI BAR", 500)]  # a leap day only in the converted year
    d = draft(client, card_pdf())
    assert (d["period_end"], d["due_date"], d["rows"][0]["date"]) == ("2026-12-18", "2027-01-02", "2024-02-29")


def test_r35_a_bill_line_starts_with_the_category_of_its_message(client, ai):
    with get_db() as conn:
        add_purchases(conn, "ท่านใช้บัตร X-1234@SUSHI BAR 500.00บ. 02/12/26 12:19 น.")
    [saved] = client.get("/api/expenses?month=2026-12").json()
    cafe = categories(client)["Cafe"]
    client.put(f"/api/expenses/{saved['id']}", json=saved | {"category_id": cafe})
    d = draft(client, card_pdf())
    sushi = next(r for r in d["rows"] if r["description"] == "SUSHI BAR")
    assert (sushi["category_id"], sushi["duplicate"]) == (cafe, False)
    accept(client, d)
    assert [e["date"] for e in client.get("/api/expenses").json() if e["description"] == "SUSHI BAR"] == ["2026-12-01"]
