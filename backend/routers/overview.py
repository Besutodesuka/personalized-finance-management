"""One month at a glance: spending, cash flow, the card bill, installments and where the salary went.

A month is the calendar month for the bank account and for what is typed by hand, together with the card round that
closes in it (PRODUCT.md, R8). In the answers that month is still called "round".
"""
import re
from collections import defaultdict
from datetime import date
from typing import Optional

from fastapi import APIRouter, Query
from pydantic import BaseModel

from config import CARD_CUTOFF_DAY
from db import get_db, sql
from rounds import bounds, month_days, round_of, shift

router = APIRouter(prefix="/api/overview", tags=["overview"])

HISTORY = 6


class InstallmentLabel(BaseModel):
    key: str
    label: str


def _day(start: str, day: str) -> int:
    return (date.fromisoformat(day) - date.fromisoformat(start)).days + 1


def _total(rows) -> float:
    return round(sum(r["amount"] for r in rows), 2)


def load(conn) -> tuple[list, list, list, list]:
    """All rows, each tagged with its month.

    A card line belongs to the statement that billed it, whatever its own date: an installment
    bought in August is part of December's bill. A salary counts for the month the owner picked; without
    a choice, one that arrives late in a month counts for the next. Everything else goes by date.
    """
    # date(...) skips rows whose date is not YYYY-MM-DD; the manual form and AI chat do not check it.
    expenses = conn.execute(
        "SELECT t.*, s.doc_type, s.period_end, COALESCE(c.spend_type, c.name, 'Uncategorized') AS spend_type, "
        "COALESCE(c.name, 'Uncategorized') AS category "
        "FROM expenses t LEFT JOIN statements s ON s.id = t.statement_id "
        "LEFT JOIN categories c ON c.id = t.category_id WHERE date(t.date) = t.date").fetchall()
    income, transfers = (conn.execute(sql(
        "SELECT t.*, s.doc_type, s.period_end FROM {table} t "
        "LEFT JOIN statements s ON s.id = t.statement_id WHERE date(t.date) = t.date", table=table)).fetchall()
        for table in ("income", "transfers"))
    tagged = []
    for rows in (expenses, income, transfers):
        rows = [dict(r) for r in rows]
        for r in rows:
            message = r.get("card_last4")  # a card purchase that no bill lists yet
            r["on_card"] = bool(message) or r["doc_type"] == "credit_card"
            if message:
                r["round"] = round_of(r["date"])
            elif r["on_card"] and r["period_end"]:
                r["round"] = r["period_end"][:7]
            else:
                r["round"] = r.get("for_month") or (round_of(r["date"]) if r.get("source") == "salary" else r["date"][:7])
        tagged.append(rows)
    statements = [dict(r) for r in conn.execute(
        "SELECT * FROM statements WHERE status='imported' AND period_end IS NOT NULL ORDER BY period_end")]
    return *tagged, statements


def _sources(statements: list, month: str) -> list[dict]:
    """How many days of a month each kind of statement covers. A card bill is complete on its cut-off day."""
    start, end = month_days(month)
    days = _day(start, end)
    out = []
    for doc_type in ("bank", "credit_card") if statements else ():
        covered = set()
        for s in (s for s in statements if s["doc_type"] == doc_type):
            if doc_type == "credit_card":
                covered |= set(range(1, days + 1)) if s["period_end"][:7] == month else set()
            else:
                covered |= set(range(max(1, _day(start, s["period_start"] or s["period_end"])),
                                     min(days, _day(start, s["period_end"])) + 1))
        out.append({"doc_type": doc_type, "covered_days": len(covered), "days": days,
                    "last_day": min(max(covered, default=0), CARD_CUTOFF_DAY if doc_type == "credit_card" else days)})
    return out


def _paid_by(e: dict) -> str:
    if e["on_card"]:
        return "credit_card"
    return "mobile_banking" if e["doc_type"] == "bank" or e["slip_ref"] else "by_hand"


def card_bills(statements: list, expenses: list, transfers: list, upto: str) -> list[dict]:
    """The card bill of each round, and what happened to it."""
    cards = [s for s in statements if s["doc_type"] == "credit_card"]
    lines = defaultdict(lambda: defaultdict(float))
    for e in expenses:
        if e["on_card"]:
            lines[e["statement_id"]][e["line_type"] or "purchase"] += e["amount"]
    by_account = {(s["account_last4"], s["period_end"][:7]): s for s in cards}
    bills: dict[str, dict] = {}
    for s in cards:
        month = s["period_end"][:7]
        if month > upto:
            continue
        due = s["total_due"] or 0
        following = by_account.get((s["account_last4"], shift(month, 1)))
        if following:
            paid = following["payments"] or 0
        else:
            # No next statement yet: a card payment leaving the bank account is the only evidence.
            paid = sum(t["amount"] for t in transfers
                       if t["purpose"] == "card_payment" and t["direction"] == "debit" and not t["on_card"]
                       and t["date"] > s["period_end"] and round_of(t["date"]) == shift(month, 1)) or None
        if due <= 0:
            status = "paid_full"
        elif paid is None:
            status = "unknown"
        elif paid >= due - 1:  # some payment channels drop the satang
            status = "paid_full"
        else:
            status = "partly_paid" if paid > 0 else "unpaid"
        part = lines[s["id"]]
        bill = {
            "round": month, "statement_date": s["period_end"], "due_date": s["due_date"], "status": status,
            "carried_over": max(round((s["previous_balance"] or 0) - (s["payments"] or 0), 2), 0),
            "purchases": round(part["purchase"] + part["refund"], 2), "installments": round(part["installment"], 2),
            "interest": round(max(s["interest"] or 0, part["interest"]), 2),
            "fees": round(max(s["fees"] or 0, part["fee"]), 2),
            "total_due": due, "minimum_due": s["minimum_due"], "paid": paid,
        }
        if month not in bills:
            bills[month] = bill
            continue
        # Two cards closing in one round: add the money, keep the worse status.
        other = bills[month]
        for k in ("carried_over", "purchases", "installments", "interest", "fees", "total_due"):
            other[k] = round(other[k] + bill[k], 2)
        for k in ("minimum_due", "paid"):
            other[k] = None if other[k] is None and bill[k] is None else (other[k] or 0) + (bill[k] or 0)
        other["status"] = min(other["status"], status,
                              key=["unpaid", "partly_paid", "unknown", "paid_full"].index)
    return [bills[m] for m in sorted(bills)]


def installment_plans(expenses: list, statements: list, labels: dict, upto: str) -> list[dict]:
    groups = defaultdict(list)
    for e in expenses:
        if e["line_type"] == "installment" and e["round"] <= upto:
            name = " ".join(re.sub(r"\b\d+\s*/\s*\d+\b", " ", e["description"]).split())
            groups[f"{name.lower()}|{e['installment_total']}|{round(e['amount'])}"].append((name, e))
    latest_bill = max((s["period_end"][:7] for s in statements
                       if s["doc_type"] == "credit_card" and s["period_end"][:7] <= upto), default="")
    plans = []
    for key, found in groups.items():
        last = max(e["round"] for _, e in found)
        current = [e for _, e in found if e["round"] == last]
        no, total = max((e["installment_no"] or 0) for e in current) or None, current[0]["installment_total"]
        monthly = _total(current)  # two identical plans share a key and are billed together
        left = max(total - no, 0) if no and total else None
        plans.append({
            "key": key, "label": labels.get(key) or found[0][0], "named": key in labels, "monthly": monthly,
            "no": no, "total": total, "remaining_months": left,
            "remaining_amount": round(left * monthly, 2) if left is not None else None,
            "ends": shift(last, left) if left is not None else None, "last_billed": last,
            "status": "finished" if left == 0 else "active" if last == latest_bill else "stopped"})
    order = ["active", "stopped", "finished"]
    return sorted(plans, key=lambda p: (order.index(p["status"]), -(p["remaining_amount"] or 0)))


def _salary(expenses: list, income: list, transfers: list, month: str) -> dict:
    """Where the money leaving the bank account went. Card purchases are left out: the card bill pays them."""
    spent = [e for e in expenses if e["round"] == month and not e["on_card"]]
    moved = defaultdict(float)
    for t in transfers:
        if t["round"] == month and not t["on_card"]:
            moved[t["purpose"]] += t["amount"] if t["direction"] == "debit" else -t["amount"]
    by_type = defaultdict(float)
    for e in spent:
        by_type[e["spend_type"]] += e["amount"]
    received = [i for i in income if i["round"] == month and i["source"] == "salary"]
    salary = _total(received)
    items = {
        "parents": by_type["Parents"], "savings": moved["savings"],
        "investment": moved["investment"] + by_type["Investment"],
        "card": moved["card_payment"] + moved["own_account"],
        "other": _total(spent) - by_type["Parents"] - by_type["Investment"],
    }
    if salary:
        items["left"] = salary - sum(items.values())
    return {"income": salary, "items": [{"key": k, "amount": round(v, 2)} for k, v in items.items()],
            "received": [{k: i[k] for k in ("id", "date", "amount", "description", "source", "wallet_id")}
                         | {"for_month": i["round"]} for i in received]}


def cash_flow(expenses: list, income: list, transfers: list) -> list[dict]:
    """What entered and left the bank account in each month. Card purchases are left out: the card payment pays them."""
    months = defaultdict(lambda: dict.fromkeys(("salary", "other_in", "spent", "card", "saved"), 0.0))
    for i in income:
        if not i["on_card"]:
            months[i["round"]]["salary" if i["source"] == "salary" else "other_in"] += i["amount"]
    for t in transfers:
        if not t["on_card"]:
            out = "saved" if t["purpose"] in ("savings", "investment") else "card"
            months[t["round"]][out if t["direction"] == "debit" else "other_in"] += t["amount"]
    for e in expenses:
        if not e["on_card"]:
            months[e["round"]]["saved" if e["spend_type"] == "Investment" else "spent"] += e["amount"]
    return [{"month": m, **{k: round(v, 2) for k, v in f.items()},
             "left": round(f["salary"] + f["other_in"] - f["spent"] - f["card"] - f["saved"], 2)}
            for m, f in sorted(months.items())]


@router.get("")
def get_overview(month: Optional[str] = Query(None, alias="round", pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
                 today: Optional[date] = None):
    with get_db() as conn:
        expenses, income, transfers, statements = load(conn)
        labels = {r["key"]: r["label"] for r in conn.execute("SELECT * FROM installment_labels")}
    now = (today or date.today()).isoformat()[:7]
    billed = {s["period_end"][:7] for s in statements if s["doc_type"] == "credit_card"}
    known = sorted(billed | {r["round"] for rows in (expenses, income, transfers) for r in rows})
    # Open on the newest month with a card bill; the one after it still lacks its card lines.
    month = month or (max(billed) if billed else known[-1] if known else now)
    previous = shift(month, -1)
    start, end = month_days(month)
    days = _day(start, end)
    card_start, card_end = bounds(month)

    sources, previous_sources = _sources(statements, month), _sources(statements, previous)
    mine = [e for e in expenses if e["round"] == month]
    before = [e for e in expenses if e["round"] == previous]
    dated = [_day(start, r["date"]) for rows in (expenses, income, transfers) for r in rows
             if r["date"][:7] == month and not r["on_card"]]
    through = min(days, max([0, *dated, *(s["last_day"] for s in sources)]))

    # Like for like: an unfinished month is compared with the same days of the previous one.
    previous_start, previous_end = month_days(previous)
    previous_days = _day(previous_start, previous_end)

    def day_of(e: dict, first: str, length: int) -> int:
        return min(max(_day(first, e["date"]), 1), length)

    comparable = before if through >= days else [
        e for e in before if day_of(e, previous_start, previous_days) <= through]

    def running(rows: list, first: str, length: int, stop: int) -> list:
        per_day = defaultdict(float)
        for e in rows:
            per_day[day_of(e, first, length)] += e["amount"]
        total, out = 0.0, []
        for d in range(1, stop + 1):
            total += per_day[d]
            out.append(round(total, 2))
        return out

    current_line = running(mine, start, days, through)
    previous_line = running(before, previous_start, previous_days, previous_days) if before else []
    pace = [{"day": d + 1, "current": current_line[d] if d < len(current_line) else None,
             "previous": previous_line[d] if d < len(previous_line) else None}
            for d in range(max(days, previous_days))]

    per_category, paid_by = defaultdict(float), dict.fromkeys(("mobile_banking", "credit_card", "by_hand"), 0.0)
    for e in mine:
        per_category[e["category"]] += e["amount"]
        paid_by[_paid_by(e)] += e["amount"]
    now_by, then_by, shops = defaultdict(float), defaultdict(float), defaultdict(lambda: defaultdict(float))
    for e in mine:
        now_by[e["spend_type"]] += e["amount"]
        shops[e["spend_type"]][e["description"], e["on_card"]] += e["amount"]
    for e in comparable:
        then_by[e["spend_type"]] += e["amount"]
    by_type = [{"type": t, "amount": round(now_by[t], 2), "previous": round(then_by[t], 2),
                "top": [{"description": d, "on_card": card, "amount": round(a, 2)}
                        for (d, card), a in sorted(shops[t].items(), key=lambda x: -x[1])[:5]]}
               for t in {*now_by, *then_by}]

    return {
        "round": month, "start": start, "end": end, "card_start": card_start, "card_end": card_end,
        "days": days, "through_day": through,
        "is_open": month >= now, "rounds": known,
        "spent": _total(mine), "spent_on_card": _total(e for e in mine if e["on_card"]),
        "previous_spent": _total(before), "previous_same_day": _total(comparable),
        "pace": pace, "by_type": sorted(by_type, key=lambda t: -t["amount"]),
        "by_category": [{"category": c, "amount": round(a, 2)} for c, a in sorted(per_category.items(), key=lambda x: -x[1])],
        "by_payment": {k: round(a, 2) for k, a in paid_by.items()},
        "sources": sources, "previous_sources": previous_sources,
        "previous_missing": [s["doc_type"] for s in previous_sources if not s["covered_days"]],
        "cash_flow": [f for f in cash_flow(expenses, income, transfers) if f["month"] <= month][-HISTORY:],
        "bills": card_bills(statements, expenses, transfers, month)[-HISTORY:],
        "installments": installment_plans(expenses, statements, labels, month),
        "salary": _salary(expenses, income, transfers, month),
    }


@router.put("/installments")
def name_installment(body: InstallmentLabel):
    """Say which product an installment is for. An empty name goes back to the printed one."""
    with get_db() as conn:
        if body.label.strip():
            conn.execute("INSERT OR REPLACE INTO installment_labels (key, label) VALUES (?,?)",
                         (body.key, body.label.strip()))
        else:
            conn.execute("DELETE FROM installment_labels WHERE key=?", (body.key,))
    return {"ok": True}
