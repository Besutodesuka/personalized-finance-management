from collections import defaultdict
from datetime import date
from statistics import mode
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import card_messages
import recurring
from db import get_db, insert, new_id, row_to_dict, update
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


class Confirmation(BaseModel):
    choices: list[Confirmed]


def _charges(conn) -> list[dict]:
    """Every saved expense, and the card purchases from before the first statement, in date order."""
    return sorted([*map(dict, conn.execute(CHARGES)), *card_messages.older(conn)], key=lambda e: (e["date"], e["id"]))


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


def _history(cycle: str, charges: list[dict], covered, today: str, active: bool) -> dict:
    return recurring.history(cycle, [{"date": c["date"], "amount": c["amount"], "source": _source(c)} for c in charges],
                             covered, today, active)


def _candidates(conn, today: str) -> list[dict]:
    covered = _coverage(conn)
    # An older card purchase is in no wallet yet.
    usual = conn.execute("SELECT w.id FROM wallets w LEFT JOIN categories c ON c.wallet_id = w.id "
                         "ORDER BY lower(c.name)='subscriptions' DESC LIMIT 1").fetchone()
    services = {c["id"] for c in conn.execute("SELECT id FROM categories WHERE lower(name)='subscriptions'")}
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
            if e["id"] not in known and e["category_id"] in services and recurring.still_due(e, today):
                first[e["amount"]].append(e)
        for cycle, charges, new in [*((*r, False) for r in repeated), *(("monthly", c, True) for c in first.values())]:
            last = charges[-1]
            found.append({
                "payee_key": key, "name": last["description"], "billing_cycle": cycle, "amount": last["amount"],
                "billing_day": mode(int(c["date"][8:]) for c in reversed(charges)),
                "wallet_id": last["wallet_id"] or (usual and usual["id"]),
                "on_card": any(c["card_last4"] or c["doc_type"] == "credit_card" for c in charges),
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
    return [s | {"history": _history(s["billing_cycle"], charges[s["id"]], covered, now, s["active"])}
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
                if not update(conn, "subscriptions", sub_id, {"payee_key": candidate["payee_key"]}):
                    raise HTTPException(400, "The subscription to link to no longer exists. Nothing was saved.")
            else:
                insert(conn, "subscriptions", {"id": sub_id, "name": choice.name.strip() or candidate["name"],
                                                "active": int(not candidate["ended"])} | {
                    k: candidate[k] for k in ("amount", "billing_day", "billing_cycle", "renewal_date", "wallet_id", "payee_key")})
            for e in candidate["charges"]:
                for table in ("expenses", "older_card_purchases"):  # an id is in one of them
                    update(conn, table, e["id"], {"subscription_id": sub_id})
            tagged += len(candidate["charges"])
    return {"ok": True, "subscriptions": len(body.choices), "expenses": tagged}


@router.post("")
def create_subscription(sub: Subscription):
    item = {"id": new_id(), **sub.model_dump()}
    with get_db() as conn:
        insert(conn, "subscriptions", item)
    return item


@router.put("/{sub_id}")
def update_subscription(sub_id: str, sub: Subscription):
    with get_db() as conn:
        r = update(conn, "subscriptions", sub_id, sub.model_dump())
    if not r:
        raise HTTPException(404, "Subscription not found")
    return row_to_dict(r)


@router.delete("/{sub_id}")
def delete_subscription(sub_id: str):
    """Its expenses stay; they only lose the tag."""
    with get_db() as conn:
        conn.execute("UPDATE expenses SET subscription_id=NULL WHERE subscription_id=?", (sub_id,))
        conn.execute("UPDATE older_card_purchases SET subscription_id=NULL WHERE subscription_id=?", (sub_id,))
        conn.execute("DELETE FROM subscriptions WHERE id=?", (sub_id,))
    return {"ok": True}
