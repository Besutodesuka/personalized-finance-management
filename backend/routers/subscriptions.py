from collections import defaultdict
from datetime import date
from statistics import mode
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import card_messages
import recurring
from db import get_db, insert, new_id, row_to_dict, update, usual_category
from models import Subscription
from payees import expense_key
from rounds import bounds

router = APIRouter(prefix="/api/subscriptions", tags=["subscriptions"])

# date(...) skips dates that are not YYYY-MM-DD; the manual form and the AI chat do not check them.
CHARGES = ("SELECT e.*, s.doc_type, s.bank, s.account_last4 FROM expenses e LEFT JOIN statements s ON s.id = e.statement_id "
           "WHERE date(e.date) = e.date ORDER BY e.date, e.id")


class Confirmed(BaseModel):
    expense_ids: list[str]
    name: str
    subscription_id: Optional[str] = None  # an existing one to link to, instead of a new one
    category_id: Optional[str] = None  # of a new one; without it, the one that was suggested


class Confirmation(BaseModel):
    choices: list[Confirmed]


def _charges(conn) -> list[dict]:
    """Every saved expense, and the card purchases from before the first statement, in date order."""
    return sorted([*map(dict, conn.execute(CHARGES)), *card_messages.older(conn)], key=lambda e: (e["date"], e["id"]))


def _on_card(charge: dict) -> bool:
    return bool(charge["card_last4"]) or charge["doc_type"] == "credit_card"


def _check_category(conn, category_id: Optional[str]) -> None:
    if category_id and not conn.execute("SELECT 1 FROM categories WHERE id=?", (category_id,)).fetchone():
        raise HTTPException(400, "That category no longer exists. Nothing was saved.")


def _take_charges_along(conn, sub_id: str, old: Optional[str], new: Optional[str]) -> None:
    """A charge that the owner put in another category than the subscription's stays there."""
    conn.execute("UPDATE expenses SET category_id=c.id, wallet_id=c.wallet_id FROM categories c WHERE c.id=? "
                 "AND subscription_id=? AND (category_id=? OR category_id NOT IN "
                 "(SELECT id FROM categories WHERE lower(name) <> 'uncategorized'))", (new, sub_id, old))


def _source(row) -> Optional[tuple]:
    """The account a charge or a statement belongs to. The bank name on a card is the AI's wording, so it is not used."""
    if row.get("card_last4"):
        return "credit_card", row["card_last4"]
    return row["doc_type"] and (row["doc_type"], row["account_last4"] if row["doc_type"] == "credit_card" else row["bank"])


def _coverage(conn):
    """A function that says whether a charge on that day would be known, from a statement of that account or from its SMS."""
    periods = defaultdict(list)
    # A card file without a total is a list of payments; it says nothing about purchases.
    for s in conn.execute("SELECT * FROM statements WHERE status='imported' AND period_end IS NOT NULL "
                          "AND (doc_type <> 'credit_card' OR total_due IS NOT NULL)"):
        periods[_source(dict(s))].append((s["period_start"] or bounds(s["period_end"][:7])[0], s["period_end"]))
    for m in conn.execute("SELECT card_last4, min(date) AS first, substr(read_at, 1, 10) AS last FROM card_reader, "
                          "(SELECT card_last4, date FROM expenses UNION ALL SELECT card_last4, date FROM older_card_purchases) "
                          "WHERE card_last4 IS NOT NULL AND read_at IS NOT NULL GROUP BY card_last4"):
        periods[_source(dict(m))].append((m["first"], m["last"]))
    return lambda source, day: any(start <= day <= end for start, end in periods.get(source, ()))


def matching_subscription(conn, key: str, day: str, amount: float) -> Optional[str]:
    """The subscription a new charge belongs to: same payee, about the same price, on its rhythm."""
    fits = []
    for s in conn.execute("SELECT * FROM subscriptions WHERE payee_key=?", (key,)).fetchall():
        nearest = conn.execute("SELECT date, amount FROM (SELECT date, amount, subscription_id FROM expenses UNION ALL "
                               "SELECT date, amount, subscription_id FROM older_card_purchases) WHERE subscription_id=? "
                               "ORDER BY ABS(julianday(date) - julianday(?)) LIMIT 1", (s["id"], day)).fetchone()
        price = nearest["amount"] if nearest else s["amount"]
        if recurring.similar_price(price, amount) and (
                not nearest or recurring.cycles_between(nearest["date"], day, s["billing_cycle"])):
            fits.append((abs(price - amount), s["id"]))
    return min(fits)[1] if fits else None


def category_of(conn, sub_id: Optional[str]) -> Optional[str]:
    found = conn.execute("SELECT category_id FROM subscriptions WHERE id=?", (sub_id,)).fetchone()
    return found and found["category_id"]


def _history(cycle: str, charges: list[dict], covered, today: str, active: bool) -> dict:
    return recurring.history(cycle, [{"date": c["date"], "amount": c["amount"], "source": _source(c)} for c in charges],
                             covered, today, active)


def _candidates(conn, today: str) -> list[dict]:
    covered = _coverage(conn)
    usual = usual_category(conn)
    sorted_ones = {c["id"] for c in conn.execute("SELECT id FROM categories WHERE lower(name) <> 'uncategorized'")}
    payees = defaultdict(list)
    for e in _charges(conn):
        if e["subscription_id"] is None and e["amount"] > 0 and e["line_type"] in (None, "purchase"):
            payees[expense_key(e)].append(e)
    found = []
    for key, expenses in payees.items():
        repeated = recurring.find(expenses)
        known = {c["id"] for _, charges in repeated for c in charges}
        first: dict[float, list] = defaultdict(list)  # an app store bills several under one name
        for e in expenses:
            if e["id"] not in known and usual and e["category_id"] == usual and recurring.still_due(e, today):
                first[e["amount"]].append(e)
        for cycle, charges, new in [*((*r, False) for r in repeated), *(("monthly", c, True) for c in first.values())]:
            last = charges[-1]
            found.append({
                "payee_key": key, "name": last["description"], "billing_cycle": cycle, "amount": last["amount"],
                "billing_day": mode(int(c["date"][8:]) for c in reversed(charges)),
                "category_id": last["category_id"] if last["category_id"] in sorted_ones else usual,
                "on_card": any(map(_on_card, charges)),
                "new": new,
                "ended": any(day > last["date"] for day in _history(cycle, charges, covered, today, True)["missed"]),
                "renewal_date": recurring.step(last["date"], cycle, 1).isoformat() if cycle == "yearly" else None,
                "subscription_id": matching_subscription(conn, key, last["date"], last["amount"]),
                "charges": [{k: c[k] for k in ("id", "date", "amount")} for c in charges]})
    return sorted(found, key=lambda c: -sum(e["amount"] for e in c["charges"]))


@router.get("")
def get_subscriptions(today: Optional[date] = None):
    """Every subscription with what it cost so far."""
    now = (today or date.today()).isoformat()
    with get_db() as conn:
        covered = _coverage(conn)
        charges = defaultdict(list)
        for e in _charges(conn):
            if e["subscription_id"]:
                charges[e["subscription_id"]].append(e)
        subs = [row_to_dict(r) for r in conn.execute("SELECT * FROM subscriptions")]
    return [s | {"on_card": bool(charges[s["id"]]) and _on_card(charges[s["id"]][-1]),  # how it is paid now
                 "history": _history(s["billing_cycle"], charges[s["id"]], covered, now, s["active"])}
            for s in subs]


@router.get("/candidates")
def find_subscriptions(today: Optional[date] = None):
    """Saved expenses that look like a subscription. Writes nothing; the owner confirms them first."""
    with get_db() as conn:
        return _candidates(conn, (today or date.today()).isoformat())


@router.post("/candidates/apply")
def confirm_subscriptions(body: Confirmation, today: Optional[date] = None):
    """Create or link the confirmed subscriptions and tag their expenses. All or nothing."""
    tagged = 0
    with get_db() as conn:
        found = {frozenset(e["id"] for e in c["charges"]): c for c in _candidates(conn, (today or date.today()).isoformat())}
        for choice in body.choices:
            candidate = found.pop(frozenset(choice.expense_ids), None)
            if not candidate:
                raise HTTPException(409, "Your expenses changed since this list was made. Nothing was saved. Search again.")
            sub_id = choice.subscription_id or new_id()
            if choice.subscription_id:
                old = None
                linked = update(conn, "subscriptions", sub_id, {"payee_key": candidate["payee_key"]})
                if not linked:
                    raise HTTPException(400, "The subscription to link to no longer exists. Nothing was saved.")
                category_id = linked["category_id"]
            else:
                old, category_id = candidate["category_id"], choice.category_id or candidate["category_id"]
                _check_category(conn, category_id)
                insert(conn, "subscriptions", {"id": sub_id, "name": choice.name.strip() or candidate["name"],
                                                "category_id": category_id, "active": int(not candidate["ended"])} | {
                    k: candidate[k] for k in ("amount", "billing_day", "billing_cycle", "renewal_date", "payee_key")})
            for e in candidate["charges"]:
                for table in ("expenses", "older_card_purchases"):  # an id is in one of them
                    update(conn, table, e["id"], {"subscription_id": sub_id})
            _take_charges_along(conn, sub_id, old, category_id)
            tagged += len(candidate["charges"])
    return {"ok": True, "subscriptions": len(body.choices), "expenses": tagged}


@router.post("")
def create_subscription(sub: Subscription):
    item = {"id": new_id(), **sub.model_dump()}
    with get_db() as conn:
        _check_category(conn, sub.category_id)
        insert(conn, "subscriptions", item)
    return item


@router.put("/{sub_id}")
def update_subscription(sub_id: str, sub: Subscription):
    with get_db() as conn:
        old = conn.execute("SELECT * FROM subscriptions WHERE id=?", (sub_id,)).fetchone()
        if not old:
            raise HTTPException(404, "Subscription not found")
        # Only what was sent: a page that was open during an update does not know every field.
        r = update(conn, "subscriptions", sub_id, sub.model_dump(exclude_unset=True))
        if r["category_id"] != old["category_id"]:
            _check_category(conn, r["category_id"])
            _take_charges_along(conn, sub_id, old["category_id"], r["category_id"])
    return row_to_dict(r)


@router.delete("/{sub_id}")
def delete_subscription(sub_id: str):
    """Its expenses stay; they only lose the tag."""
    with get_db() as conn:
        conn.execute("UPDATE expenses SET subscription_id=NULL WHERE subscription_id=?", (sub_id,))
        conn.execute("UPDATE older_card_purchases SET subscription_id=NULL WHERE subscription_id=?", (sub_id,))
        conn.execute("DELETE FROM subscriptions WHERE id=?", (sub_id,))
    return {"ok": True}
