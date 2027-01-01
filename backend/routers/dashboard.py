from datetime import datetime
from typing import Optional

from fastapi import APIRouter

from db import get_db, row_to_dict
from rounds import month_days
from routers.expenses import get_expenses

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("")
def get_dashboard(month: Optional[str] = None):
    now = datetime.now()
    this_month = now.strftime("%Y-%m")
    month = month or this_month

    expenses = get_expenses(month)
    with get_db() as conn:
        wallets = [row_to_dict(r) for r in conn.execute("SELECT * FROM wallets")]
        subscriptions = [row_to_dict(r) for r in conn.execute("SELECT * FROM subscriptions")]
        categories = conn.execute("SELECT * FROM categories").fetchall()

    active_subs = [s for s in subscriptions if s["active"]]
    sub_total = sum(s["amount"] / (12 if s["billing_cycle"] == "yearly" else 1) for s in active_subs)
    total_spent = sum(e["amount"] for e in expenses)
    total_budget = sum(w["budget"] for w in wallets)
    days_passed = now.day if month == this_month else int(month_days(month)[1][8:])
    today_str = now.strftime("%Y-%m-%d")
    today_expenses = [e for e in expenses if e["date"] == today_str]

    wallet_breakdown = []
    for w in wallets:
        spent = sum(e["amount"] for e in expenses if e["wallet_id"] == w["id"])
        wallet_breakdown.append({
            "wallet": w,
            "spent": spent,
            "budget": w["budget"],
            "remaining": w["budget"] - spent,
            "pct": round(spent / w["budget"] * 100, 1) if w["budget"] else 0,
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
