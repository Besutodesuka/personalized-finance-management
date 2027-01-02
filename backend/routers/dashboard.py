from collections import defaultdict
from datetime import datetime
from typing import Optional

from fastapi import APIRouter

from db import get_db, row_to_dict
from rounds import month_days
from routers.expenses import get_expenses
from routers.overview import load
from routers.subscriptions import get_subscriptions

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("")
def get_dashboard(month: Optional[str] = None):
    now = datetime.now()
    this_month = now.strftime("%Y-%m")
    month = month or this_month

    expenses = get_expenses(month)
    with get_db() as conn:
        wallets = [row_to_dict(r) for r in conn.execute("SELECT * FROM wallets")]
        categories = conn.execute("SELECT * FROM categories").fetchall()
        income = load(conn)[1]

    salaries: dict = defaultdict(float)
    for i in income:
        if i["source"] == "salary" and i["round"] <= month:
            salaries[i["round"]] += i["amount"]
    # Until the salary of the month is in the books, the newest one before it stands in.
    salary_month = max(salaries, default=None)
    salary = round(salaries[salary_month], 2) if salary_month else 0

    def limit(wallet: dict) -> float:
        percent = wallet["budget_percent"]
        return round(salary * percent / 100, 2) if percent else wallet["budget"]

    active_subs = [s for s in get_subscriptions(None) if s["active"]]
    sub_total = sum(s["amount"] / (12 if s["billing_cycle"] == "yearly" else 1) for s in active_subs)
    total_spent = sum(e["amount"] for e in expenses)
    wallet_limits = sum(limit(w) for w in wallets)
    total_budget = salary or wallet_limits
    days_passed = now.day if month == this_month else int(month_days(month)[1][8:])
    today_str = now.strftime("%Y-%m-%d")
    today_expenses = [e for e in expenses if e["date"] == today_str]

    wallet_breakdown = []
    for w in wallets:
        spent = sum(e["amount"] for e in expenses if e["wallet_id"] == w["id"])
        budget = limit(w)
        wallet_breakdown.append({
            "wallet": w,
            "spent": spent,
            "budget": budget,
            "share": w["budget_percent"] or (round(budget / salary * 100, 1) if salary else None),
            "remaining": budget - spent,
            "pct": round(spent / budget * 100, 1) if budget else 0,
        })

    category_breakdown = [{
        "category_id": c["id"], "name": c["name"], "wallet_id": c["wallet_id"], "budget": c["budget"],
        "spent": round(sum(e["amount"] for e in expenses if e["category_id"] == c["id"]), 2),
    } for c in categories]
    limits = [("wallet", b["wallet"]["id"], b["wallet"]["name"], b["spent"], b["budget"]) for b in wallet_breakdown] + [
        ("category", c["category_id"], c["name"], c["spent"], c["budget"]) for c in category_breakdown]
    over_limit = [{"kind": kind, "id": id_, "name": name, "spent": round(spent, 2), "budget": budget,
                   "over": round(spent - budget, 2)}
                  for kind, id_, name, spent, budget in limits if budget and round(spent, 2) > budget]

    daily: dict = {}
    for e in expenses:
        daily[e["date"]] = daily.get(e["date"], 0) + e["amount"]

    return {
        "month": month,
        "total_budget": total_budget,
        "salary_month": salary_month,
        "wallet_limits": wallet_limits,
        "total_spent": total_spent,
        "total_remaining": total_budget - total_spent,
        "daily_average": round(total_spent / days_passed, 2),
        "wallet_breakdown": wallet_breakdown,
        "category_breakdown": category_breakdown,
        "over_limit": over_limit,
        "subscription_total": sub_total,
        "active_subscriptions": active_subs,
        "unexpected_count": len([e for e in expenses if e["type"] == "unexpected"]),
        "today_spent": sum(e["amount"] for e in today_expenses),
        "today_count": len(today_expenses),
        "recent_expenses": sorted(expenses, key=lambda x: x["date"], reverse=True)[:10],
        "daily_chart": sorted(
            [{"date": k, "amount": v} for k, v in daily.items()], key=lambda x: x["date"]
        ),
    }
