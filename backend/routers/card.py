"""The credit card, round by round: what to pay on the pay day, and whether it was paid (PRODUCT.md, R36)."""
from collections import defaultdict
from datetime import date, timedelta
from itertools import takewhile
from typing import Optional

from fastapi import APIRouter, Query

import card_messages
from db import get_db
from rounds import bounds, pay_day, round_of, shift
from routers.overview import card_bills, installment_plans, load

router = APIRouter(prefix="/api/card", tags=["card"])


def _total(rows) -> float:
    return round(sum(r["amount"] for r in rows), 2)


def _bought(line: dict) -> bool:
    """Not an installment, and not interest or a fee."""
    return line["line_type"] in (None, "purchase", "refund")


@router.get("")
def get_card(month: Optional[str] = Query(None, alias="round", pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
             today: Optional[date] = None):
    now = today or date.today()
    # On the pay day, the round to pay is the one that closed the day before.
    current = round_of((now - timedelta(days=1)).isoformat())
    month = month or current
    with get_db() as conn:
        expenses, _, transfers, statements = load(conn)
        older = card_messages.older(conn)
        labels = {r["key"]: r["label"] for r in conn.execute("SELECT * FROM installment_labels")}
        reader = conn.execute("SELECT unread FROM card_reader").fetchone()
        names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM subscriptions")}
    lines = defaultdict(list)
    for e in [*(e for e in expenses if e["on_card"]), *older]:
        lines[e["round"]].append(e)
    # A card file without a total is a list of payments, not a bill.
    printed = {s["period_end"][:7] for s in statements if s["doc_type"] == "credit_card" and s["total_due"] is not None}
    last = max([current, month, *lines])
    bills = {b["round"]: b for b in card_bills(statements, expenses, transfers, last) if b["round"] in printed}
    plans = installment_plans(expenses, statements, labels, last)
    payments = defaultdict(list)
    for t in transfers:
        if t["purpose"] == "card_payment" and t["direction"] == "debit" and not t["on_card"]:
            payments[shift(round_of(t["date"]), -1)].append(t)

    def entry(m: str) -> dict:
        start, end = bounds(m)
        pay_on = pay_day(m)
        about = {
            "round": m, "start": start, "end": end, "pay_on": pay_on,
            "days_to_pay": (date.fromisoformat(pay_on) - now).days,
            "paid_on": min((t["date"] for t in payments[m]), default=None),
            "bank_reaches_pay_day": any(s["doc_type"] == "bank" and (s["period_start"] or s["period_end"]) <= pay_on <= s["period_end"]
                                        for s in statements)}
        if m in bills:
            b = bills[m]
            return about | {"source": "bill", "charges": round(b["interest"] + b["fees"], 2), "total": b["total_due"]} | {
                k: b[k] for k in ("purchases", "installments", "carried_over", "paid", "status", "due_date", "minimum_due")}
        purchases = _total(e for e in lines[m] if _bought(e))
        # Without a printed number nobody knows when a plan ends, so it is expected again.
        installments = _total({"amount": p["monthly"]} for p in plans
                              if p["status"] == "active" and p["last_billed"] < m <= (p["ends"] or m))
        before = bills.get(shift(m, -1))
        carried_over = round(before["total_due"] - before["paid"], 2) if before and before["status"] in ("partly_paid", "unpaid") else 0
        total = round(purchases + installments + carried_over, 2)
        paid = _total(payments[m]) if payments[m] else None
        if paid is None:
            status = "open" if now.isoformat() < pay_on else "unknown"
        else:
            status = "covered" if paid >= total - 1 else "short"  # some payment channels drop the satang
        return about | {"source": "messages", "purchases": purchases, "installments": installments, "charges": 0,
                        "carried_over": carried_over, "total": total, "paid": paid, "status": status,
                        "due_date": None, "minimum_due": None}

    # Like for like: an open round is compared with the same days of the one before.
    start, end = bounds(month)
    previous_start, previous_end = bounds(shift(month, -1))
    if now.isoformat() < end:
        so_far = date.fromisoformat(previous_start) + (now - date.fromisoformat(start))
        previous_end = min(previous_end, so_far.isoformat())
    before = lines.get(shift(month, -1))

    rounds = [entry(m) for m in sorted({current, month, *bills, *(m for m in lines if lines[m])}, reverse=True)]
    # Only said, not added to the total: messages do not show refunds. A bill says it itself.
    short = takewhile(lambda r: r["status"] == "short", (r for r in rounds if r["round"] < month))

    return {
        "round": month,
        "rounds": rounds,
        "maybe_left": 0 if month in bills else round(sum(r["total"] - r["paid"] for r in short), 2),
        "lines": [{
            "id": e["id"], "date": e["date"], "description": e["description"], "amount": e["amount"],
            "type": e["spend_type"], "line_type": e["line_type"] or "purchase",
            "subscription": names.get(e["subscription_id"]), "in_books": e["spend_type"] is not None,
            "on_bill": bool(e["statement_id"]),
        } for e in sorted(lines[month], key=lambda e: (e["date"], e["id"]), reverse=True)],
        "previous_same_day": before and _total(e for e in before if _bought(e) and e["date"] <= previous_end),
        "installments": plans,
        "unread_messages": (reader and reader["unread"]) or 0,
    }
