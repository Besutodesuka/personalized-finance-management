"""The credit card page (R36) and the subscriptions in card purchases (R37). Every message here is made up."""
import pytest

from db import get_db
from test_card_messages import mac, send, statement  # noqa: F401  (mac is a fixture)
from test_overview import book  # noqa: F401  (a fixture)


def sms(shop, day, price):
    y, m, d = day.split("-")
    return f"ท่านใช้บัตร X-1234@{shop} {price:,.2f}บ. {d}/{m}/{y[2:]} 12:19 น."


def card(client, today="2027-01-01", month=None):
    r = client.get("/api/card", params={"today": today} | ({"round": month} if month else {}))
    assert r.status_code == 200, r.text
    return r.json()


def shown(view):
    return next(r for r in view["rounds"] if r["round"] == view["round"])


# --- R36: what to pay, and when ---

def test_r36_the_open_round_from_messages(client):
    send(client, sms("NOODLE HOUSE", "2026-12-20", 1000), sms("BOOKS", "2027-01-18", 50), sms("LATER", "2027-01-19", 7))
    view = card(client)
    now = shown(view)
    assert (view["round"], now["start"], now["end"], now["pay_on"]) == ("2027-01", "2026-12-19", "2027-01-18", "2027-01-19")
    assert (now["total"], now["source"], now["status"], now["days_to_pay"]) == (1050, "messages", "open", 18)
    assert [line["description"] for line in view["lines"]] == ["BOOKS", "NOODLE HOUSE"]


@pytest.mark.parametrize("today, month, days", [
    ("2027-01-18", "2027-01", 1), ("2027-01-19", "2027-01", 0), ("2027-01-20", "2027-02", 30)])
def test_r36_opens_on_the_round_to_pay_next(client, today, month, days):
    view = card(client, today)
    assert (view["round"], shown(view)["days_to_pay"]) == (month, days)


@pytest.mark.parametrize("paid, status", [(1000, "covered"), (999.5, "covered"), (400, "short"), (None, "unknown")])
def test_r36_a_closed_round_from_messages_was_paid_or_not(client, book, paid, status):
    statement("bank", "bank", "2026-11-01", "2026-12-31")
    send(client, sms("NOODLE HOUSE", "2026-12-01", 1000))
    if paid:
        book.move("2026-12-19", paid, "card_payment")
    december = shown(card(client, month="2026-12"))
    assert (december["status"], december["paid"], december["paid_on"]) == (status, paid, paid and "2026-12-19")
    assert december["bank_reaches_pay_day"]


def test_r36_says_what_may_be_left_from_the_rounds_before(client, book):
    """Without this line the amount to pay looks complete, although the bill will hold more."""
    send(client, sms("BOOKS", "2026-10-10", 90), sms("NOODLE HOUSE", "2026-11-10", 300), sms("NOODLE HOUSE", "2026-12-10", 1000),
         sms("NOODLE HOUSE", "2026-12-20", 50))
    book.move("2026-11-19", 200, "card_payment")
    book.move("2026-12-19", 400, "card_payment")
    view = card(client)
    assert (view["maybe_left"], shown(view)["total"]) == (700, 50)
    assert card(client, month="2026-12")["maybe_left"] == 100
    assert card(client, month="2026-11")["maybe_left"] == 0  # nobody knows about October


def test_r36_nothing_is_left_after_a_round_that_was_paid(client, book):
    send(client, sms("NOODLE HOUSE", "2026-11-10", 300), sms("NOODLE HOUSE", "2026-12-10", 1000))
    book.move("2026-11-19", 200, "card_payment")
    book.move("2026-12-19", 1000, "card_payment")
    assert card(client)["maybe_left"] == 0


def test_r36_says_when_no_bank_statement_reaches_the_pay_day(client):
    statement("bank", "bank", "2026-11-01", "2026-11-30")
    send(client, sms("NOODLE HOUSE", "2026-12-01", 1000))
    december = shown(card(client, month="2026-12"))
    assert (december["status"], december["bank_reaches_pay_day"]) == ("unknown", False)


def test_r36_a_payment_belongs_to_the_round_that_closed_before_it(client, book):
    send(client, sms("NOODLE HOUSE", "2026-11-10", 300), sms("NOODLE HOUSE", "2026-12-10", 500))
    book.move("2026-11-19", 300, "card_payment")
    book.move("2026-12-22", 500, "card_payment")
    paid = {r["round"]: (r["paid"], r["paid_on"]) for r in card(client)["rounds"]}
    assert paid == {"2026-11": (300, "2026-11-19"), "2026-12": (500, "2026-12-22"), "2027-01": (None, None)}


def test_r36_expects_the_installments_that_are_still_running(client, book):
    bill = book.card("2026-12-18", due=700)
    book.spend("2026-08-01", 500, sid=bill, line_type="installment", no=3, total=10, desc="PHONE 3/10")
    book.spend("2026-08-01", 200, sid=bill, line_type="installment", no=10, total=10, desc="CHAIR 10/10")
    send(client, sms("NOODLE HOUSE", "2026-12-20", 1000))
    now = shown(card(client))
    assert (now["purchases"], now["installments"], now["total"]) == (1000, 500, 1500)
    assert shown(card(client, month="2027-07"))["installments"] == 500  # part 10
    assert shown(card(client, month="2027-08"))["installments"] == 0


def test_r36_what_was_left_unpaid_of_the_last_bill_comes_back(client, book):
    book.card("2026-12-18", due=1000)
    book.move("2026-12-19", 400, "card_payment")
    send(client, sms("NOODLE HOUSE", "2026-12-20", 50))
    now = shown(card(client))
    assert (now["carried_over"], now["total"]) == (600, 650)


def test_r36_a_bill_takes_the_place_of_the_worked_out_amount(client, book):
    send(client, sms("NOODLE HOUSE", "2026-12-01", 1000))
    bill = book.card("2026-12-18", due=1234, interest=34, due_date="2027-01-05")
    book.spend("2026-12-01", 1200, sid=bill)
    december = shown(card(client, month="2026-12"))
    assert (december["source"], december["total"], december["charges"], december["due_date"]) == ("bill", 1234, 34, "2027-01-05")


def test_r36_compares_with_the_same_day_of_the_round_before(client):
    send(client, sms("A", "2026-11-20", 100), sms("B", "2026-12-10", 900), sms("C", "2026-12-20", 130))
    assert card(client, "2026-12-25")["previous_same_day"] == 100
    assert card(client, "2027-01-18")["previous_same_day"] == 1000
    assert card(client, month="2026-12")["previous_same_day"] is None  # nothing is known about November


def test_r36_older_purchases_are_on_this_page_only(client):
    statement("bank", "bank", "2026-12-01", "2026-12-31")
    assert send(client, sms("OLD SHOP", "2026-10-10", 80), sms("NOODLE HOUSE", "2026-12-20", 120)) == {"added": 1}
    october = card(client, month="2026-10")
    assert (shown(october)["total"], [line["in_books"] for line in october["lines"]]) == (80, [False])
    assert len(client.get("/api/expenses").json()) == 1
    assert client.get("/api/overview?round=2026-10").json()["spent"] == 0


def test_r36_an_older_statement_moves_them_into_the_books_once(client):
    texts = sms("OLD SHOP", "2026-10-10", 80), sms("NOODLE HOUSE", "2026-12-20", 120)
    statement("bank", "bank", "2026-12-01", "2026-12-31")
    send(client, *texts)
    statement("older", "bank", "2026-10-01", "2026-10-31")
    assert send(client, *texts) == {"added": 1}
    october = card(client, month="2026-10")
    assert (shown(october)["total"], [line["in_books"] for line in october["lines"]]) == (80, [True])


def test_r36_an_expense_stays_single_when_the_oldest_statement_goes(client):
    texts = sms("OLD SHOP", "2026-10-10", 80), sms("NOODLE HOUSE", "2026-12-20", 120)
    statement("older", "bank", "2026-10-01", "2026-10-31")
    statement("bank", "bank", "2026-12-01", "2026-12-31")
    send(client, *texts)
    with get_db() as conn:
        conn.execute("DELETE FROM statements WHERE id='older'")
    send(client, *texts)
    assert shown(card(client, month="2026-10"))["total"] == 80


def test_r36_a_bill_of_an_older_round_is_not_counted_on_top_of_its_messages(client, book):
    statement("bank", "bank", "2026-12-01", "2026-12-31")
    send(client, sms("OLD SHOP", "2026-10-10", 80))
    bill = book.card("2026-10-18", due=80)
    book.spend("2026-10-10", 80, sid=bill)
    assert len(card(client, month="2026-10")["lines"]) == 1


def test_r36_an_empty_app_still_answers(client):
    view = card(client)
    assert (shown(view)["total"], view["lines"], view["installments"]) == (0, [], [])


# --- R37: subscriptions in card purchases ---

FLIX = [sms("FLIXBOX", d, 199) for d in ("2026-09-05", "2026-10-05", "2026-11-05", "2026-12-05")]


def candidates(client, today="2026-12-20"):
    return client.get("/api/subscriptions/candidates", params={"today": today}).json()


def confirm(client, found, today="2026-12-20"):
    r = client.post("/api/subscriptions/candidates/apply", params={"today": today}, json={"choices": [
        {"expense_ids": [c["id"] for c in found["charges"]], "name": "Flixbox"}]})
    assert r.status_code == 200, r.text


@pytest.fixture
def read_at(client):
    def set_day(day):
        with get_db() as conn:
            conn.execute("UPDATE card_reader SET read_at=?", (f"{day}T12:00:00",))
    return set_day


def test_r37_older_messages_complete_the_rhythm(client):
    statement("bank", "bank", "2026-11-01", "2026-12-31")
    send(client, *FLIX[:3], sms("NOODLE HOUSE", "2026-11-06", 120))
    (found,) = candidates(client, "2026-11-20")
    assert (found["amount"], found["billing_cycle"], found["on_card"], len(found["charges"])) == (199, "monthly", True, 3)


def test_r37_confirming_counts_the_older_charges_and_tags_the_next_one(client):
    statement("bank", "bank", "2026-11-01", "2026-12-31")
    send(client, *FLIX[:3])
    confirm(client, candidates(client, "2026-11-20")[0], "2026-11-20")
    assert candidates(client, "2026-11-20") == []
    send(client, *FLIX)
    (sub,) = client.get("/api/subscriptions?today=2026-12-20").json()
    assert (sub["history"]["total_paid"], sub["history"]["count"], sub["active"]) == (796, 4, True)
    assert {line["subscription"] for line in card(client, month="2026-10")["lines"]} == {"Flixbox"}


def test_r37_a_subscription_with_older_charges_only_still_gets_a_category(client):
    statement("bank", "bank", "2026-12-20", "2026-12-31")
    send(client, *FLIX)
    confirm(client, candidates(client)[0])
    (sub,) = client.get("/api/subscriptions?today=2026-12-20").json()
    assert sub["category_id"] in {c["id"] for c in client.get("/api/categories").json() if c["name"] == "Subscriptions"}


def test_r37_the_tag_moves_into_the_books_with_its_charge(client):
    statement("bank", "bank", "2026-11-01", "2026-12-31")
    send(client, *FLIX)
    confirm(client, candidates(client)[0])
    statement("older", "bank", "2026-09-01", "2026-10-31")
    send(client, *FLIX)
    (sub,) = client.get("/api/subscriptions?today=2026-12-20").json()
    assert (sub["history"]["count"], sub["history"]["total_paid"]) == (4, 796)
    assert all(e["subscription_id"] for e in client.get("/api/expenses").json())


def test_r37_says_when_a_subscription_may_have_ended(client, read_at):
    send(client, *FLIX[:3])
    read_at("2026-12-20")
    (found,) = candidates(client)
    assert found["ended"]
    confirm(client, found)
    (sub,) = client.get("/api/subscriptions?today=2026-12-20").json()
    assert not sub["active"]


def test_r37_a_charge_that_is_not_due_yet_has_not_ended(client, read_at):
    send(client, *FLIX)
    read_at("2026-12-20")
    assert not candidates(client)[0]["ended"]


def test_r37_without_messages_nobody_knows_whether_it_ended(client):
    send(client, *FLIX[:3])
    client.delete("/api/card-reader")
    assert not candidates(client)[0]["ended"]


def test_r37_a_month_without_an_sms_is_a_missed_charge(client, read_at):
    send(client, FLIX[0], FLIX[1], FLIX[3])
    read_at("2026-12-20")
    confirm(client, candidates(client)[0])
    (sub,) = client.get("/api/subscriptions?today=2026-12-20").json()
    assert (sub["history"]["missed"], sub["history"]["no_statement"]) == (["2026-11-05"], [])


def test_r37_deleting_a_subscription_frees_the_older_charges(client):
    statement("bank", "bank", "2026-11-01", "2026-12-31")
    send(client, *FLIX)
    confirm(client, candidates(client)[0])
    client.delete(f"/api/subscriptions/{client.get('/api/subscriptions').json()[0]['id']}")
    assert len(candidates(client)[0]["charges"]) == 4


APPS = [sms("APPLE.COM/BILL", "2026-12-10", 35), sms("APPLE.COM/BILL", "2026-12-12", 700)]


def test_r37_a_new_service_is_offered_for_each_price(client):
    send(client, *APPS, sms("NOODLE HOUSE", "2026-12-11", 120))
    found = candidates(client)
    assert [(c["amount"], c["billing_cycle"], c["new"], c["ended"]) for c in found] == [
        (700, "monthly", True, False), (35, "monthly", True, False)]
    confirm(client, found[0])
    assert [c["amount"] for c in candidates(client)] == [35]
    send(client, *APPS, sms("APPLE.COM/BILL", "2027-01-12", 700))
    assert client.get("/api/subscriptions?today=2027-01-13").json()[0]["history"]["count"] == 2


def test_r37_a_service_that_did_not_come_back_is_not_offered(client):
    send(client, *APPS)
    assert len(candidates(client, "2027-01-17")) == 1  # the one of 12 December is due until today
    assert candidates(client, "2027-02-12") == []


def test_r37_a_rhythm_is_not_called_new(client):
    send(client, sms("NETFLIX.COM", "2026-11-10", 419), sms("NETFLIX.COM", "2026-12-10", 419))
    (found,) = candidates(client)
    assert (found["new"], len(found["charges"])) == (False, 2)


def test_r20_the_ai_can_read_the_card_round(client):
    import tools
    send(client, sms("NOODLE HOUSE", "2026-12-01", 1000))
    seen = tools.card_round(month="2026-12")
    assert (seen["chosen"]["total"], seen["chosen"]["pay_on"], seen["purchase_count"]) == (1000, "2026-12-19", 1)
