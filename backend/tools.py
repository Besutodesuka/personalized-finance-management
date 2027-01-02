"""What an AI may read and change in the books: one list for the chat and for MCP clients such as Claude Code.

A tool is a function with a decorator. It calls the function behind the page, so every rule exists once.
Deleting, uploading and importing are left out on purpose: they stay buttons.
"""
import functools
from contextvars import ContextVar
from datetime import date as Date
from typing import Annotated, Literal, Optional

from fastapi import HTTPException
from fastmcp import FastMCP
from fastmcp.exceptions import FastMCPError, NotFoundError
from pydantic import Field, ValidationError

import changes
import statement_parser
from db import get_db, insert, row_to_dict, sql, update, usual_category
from models import Category, Expense, Income, InsuranceClaim, InsurancePolicy, Subscription, Wallet
from payees import apply_remembered, expense_key, norm, remember
from routers import (card, categories, dashboard, expenses, income, insurance, overview, statements, subscriptions, wallets)
from routers.statements import fallback_category

SHOWN = 60  # rows given to a model; the rest is a count and a total
SHORT_ID = 8  # letters of an id that a model sees and may give back

mcp = FastMCP("Expense Tracker", mask_error_details=True)
_turn: ContextVar[Optional[changes.Turn]] = ContextVar("chat message", default=None)

Month = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="YYYY-MM")]
Baht = Annotated[float, Field(gt=0, description="THB, above 0")]
Id = Annotated[str, Field(description="The id from the page or from a find or list tool")]
CategoryName = Annotated[str, Field(description="One of the app's categories")]


def _tool(run, **hints):
    def register(fn):
        @functools.wraps(fn)
        def tool(**args):
            try:
                return {"ok": True, "action": fn.__name__} | run(fn, args)
            except HTTPException as e:
                return {"ok": False, "action": fn.__name__, "error": str(e.detail)}
        return mcp.tool(tool, annotations={"openWorldHint": False} | hints)
    return register


reads = _tool(lambda fn, args: fn(**args), readOnlyHint=True)
# The change is listed and can be undone. Its summary is what the owner sees.
writes = _tool(lambda fn, args: changes.record(fn.__name__, lambda: fn(**args), _turn.get()),
               readOnlyHint=False, destructiveHint=False)
undoes = _tool(lambda fn, args: fn(**args), readOnlyHint=False, destructiveHint=False)


async def call(name: str, args: dict, turn: Optional[changes.Turn] = None) -> dict:
    """Run one tool. A mistake comes back as one line that a model can correct. `turn` is set for the chat."""
    token = _turn.set(turn)
    try:
        return (await mcp.call_tool(name, args)).structured_content
    except (FastMCPError, NotFoundError) as e:
        wrong = e.__cause__
        text = "; ".join(f"{'.'.join(map(str, p['loc']))}: {p['msg']}" for p in wrong.errors()) if isinstance(
            wrong, ValidationError) else str(e)
        return {"ok": False, "action": name, "error": text}
    finally:
        _turn.reset(token)


async def for_model() -> list[dict]:
    """The list as the chat's model gets it. "This or null" becomes "this": an argument that is not needed is left out."""
    def plain(arg: dict) -> dict:
        kinds = [k for k in arg.get("anyOf", []) if k != {"type": "null"}]
        return {k: v for k, v in arg.items() if k not in ("anyOf", "default")} | kinds[0] if kinds else arg
    return [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": {
        "type": "object", "properties": {k: plain(v) for k, v in t.parameters["properties"].items()},
        "required": t.parameters.get("required", [])}}} for t in await mcp.list_tools()]


# --- Finding what the model means ---

def _row(conn, table: str, id_: str) -> dict:
    found = conn.execute(sql("SELECT * FROM {table} WHERE id=? OR (length(?)>=? AND substr(id, 1, length(?))=?)", table=table),
                         (id_, id_, SHORT_ID, id_, id_)).fetchall()
    if len(found) != 1:
        raise HTTPException(404, f"No row with the id '{id_}'. Look it up first; nothing was changed.")
    return row_to_dict(found[0])


def _named(conn, table: str, name: str) -> dict:
    rows = [row_to_dict(r) for r in conn.execute(sql("SELECT * FROM {table}", table=table))]
    wanted = norm(name)
    found = [r for r in rows if norm(r["name"]) == wanted] or [r for r in rows if wanted and wanted in norm(r["name"])]
    if len(found) == 1:
        return found[0]
    names = ", ".join(sorted(r["name"] for r in found or rows))
    raise HTTPException(404, f"'{name}' fits {'more than one' if found else 'none'} of the {table}. Choose from: {names}")


def _short(row: dict, *fields: str) -> dict:
    """The fields a model needs. Ids are cut, because it copies a short one more reliably."""
    return {k: row[k][:SHORT_ID] if k == "id" else row[k] for k in fields if row[k] is not None}


def figures(rows: list[dict]) -> dict:
    """What a small model gets wrong on a long list: it misses rows when it compares, counts or adds up itself."""
    rows = [r for r in rows if isinstance(r.get("amount"), (int, float))]
    if len(rows) < 6:
        return {}
    ranked = [{k: r[k] for k in ("id", "date", "description", "name", "amount") if r.get(k) is not None}
              for r in sorted(rows, key=lambda r: r["amount"], reverse=True)]
    out = {"largest_rows": ranked[:5], "smallest_rows": ranked[:-4:-1]}
    for key in ("category", "date"):
        groups: dict[str, list[float]] = {}
        for r in rows:
            if r.get(key):
                groups.setdefault(r[key], []).append(r["amount"])
        if groups:
            lines = [{key: name, "count": len(v), "total": round(sum(v), 2)} for name, v in groups.items()]
            out[f"by_{key}"] = sorted(lines, key=lambda g: g["total"], reverse=True)[:12]
    return out


def _baht(amount: float) -> str:
    return f"฿{amount:,.2f}".removesuffix(".00")


def _count(rows: list, what: str) -> str:
    return f"{len(rows)} {what}" + ("" if len(rows) == 1 else "s")


def _given(**fields) -> dict:
    return {k: v for k, v in fields.items() if v is not None}


def _iso(day: Optional[Date]) -> Optional[str]:
    return day.isoformat() if day else None


# --- Reading ---

@reads
def find_expenses(month: Optional[Month] = None, text: Optional[str] = None,
                  category_name: Optional[CategoryName] = None) -> dict:
    """Find saved expenses by calendar month, by words in the description, or by category. Gives their ids, the count and the total. Without any filter: this month."""
    if not (month or text or category_name):
        month = Date.today().strftime("%Y-%m")
    with get_db() as conn:
        names = {r["id"]: r["name"] for r in conn.execute("SELECT * FROM categories")}
        only = _named(conn, "categories", category_name)["id"] if category_name else None
    found = [e | {"category": names.get(e["category_id"], "Uncategorized"), "tag": e["type"],
                  "paid_by": "credit card" if e["on_card"] else None}
             for e in expenses.get_expenses(month, None)
             if norm(text) in norm(e["description"]) and only in (None, e["category_id"])]
    found.sort(key=lambda e: e["date"], reverse=True)
    total = round(sum(e["amount"] for e in found), 2)
    return {"summary": f"Found {_count(found, 'expense')}, {_baht(total)}", "count": len(found), "total": total,
            **figures([_short(e, "id", "date", "description", "amount", "category") for e in found]),
            "expenses": [_short(e, "id", "date", "description", "amount", "category", "tag", "paid_by") for e in found[:SHOWN]]}


@reads
def round_summary(month: Optional[Month] = None) -> dict:
    """One month as the overview shows it: the calendar month for the bank account, plus the card round that closes in it (the 19th to the 18th). Spending against the month before, by type, cash flow of the last months, the card bill, installments and where the salary went. Without a month: the newest one with a card bill, or with data."""
    o = overview.get_overview(month, None)
    bill = next((b for b in o["bills"] if b["round"] == o["round"]), None)
    return {"summary": f"Looked at {o['round']}: {_baht(o['spent'])} spent",
            **{k: o[k] for k in ("round", "start", "end", "is_open", "spent", "previous_spent", "previous_same_day", "cash_flow", "salary")},
            "by_type": [{k: t[k] for k in ("type", "amount", "previous")} for t in o["by_type"]], "card_bill": bill,
            "installments": [{k: i[k] for k in ("label", "monthly", "remaining_months", "remaining_amount", "ends", "status")}
                             for i in o["installments"]]}


@reads
def card_round(month: Optional[Month] = None) -> dict:
    """The credit card: what to pay on the pay day (the day after the round closes), what it is made of, and whether earlier rounds were paid. Without a month: the round to pay next. source "messages" means it is worked out from the bank's SMS, not printed on a bill."""
    c = card.get_card(month, None)
    chosen = next(r for r in c["rounds"] if r["round"] == c["round"])
    return {"summary": f"Looked at the card round {c['round']}: {_baht(chosen['total'])} to pay on {chosen['pay_on']}",
            "chosen": chosen, "purchase_count": len(c["lines"]), "spent_at_the_same_day_of_the_round_before": c["previous_same_day"],
            "maybe_left_from_rounds_before_and_not_in_the_total": c["maybe_left"],
            "rounds": [{k: r[k] for k in ("round", "pay_on", "total", "paid", "paid_on", "status", "source")} for r in c["rounds"]]}


@reads
def budget_status(month: Optional[Month] = None) -> dict:
    """The limit of the month (the owner's salary) and of each wallet and category, what was spent in that calendar month and what is left. Without a month: this month."""
    d = dashboard.get_dashboard(month)

    def line(name, spent, limit):
        return {"name": name, "spent": spent} | ({"limit": limit, "left": round(limit - spent, 2)} if limit else {})
    return {"summary": f"Looked at the limits of {d['month']}", "month": d["month"], "monthly_limit": d["total_budget"],
            "total_spent": d["total_spent"],
            "wallets": [line(w["wallet"]["name"], round(w["spent"], 2), w["budget"]) for w in d["wallet_breakdown"]],
            "categories": [line(c["name"], c["spent"], c["budget"]) for c in d["category_breakdown"] if c["spent"] or c["budget"]],
            "over_the_limit": [{k: o[k] for k in ("kind", "name", "over")} for o in d["over_limit"]]}


@reads
def list_statements() -> dict:
    """The uploaded bank and card statements: period, whether the rows were added, and the bill."""
    found = statements.list_statements()
    return {"summary": f"Looked at {_count(found, 'statement')}", "statements": [
        _short(s, "id", "doc_type", "bank", "period_start", "period_end", "status", "row_count", "total_due", "due_date")
        for s in found]}


@reads
def list_income_and_transfers(month: Optional[Month] = None) -> dict:
    """Money that came in, and money that moved but was not spent (own accounts, card payments, savings, investment), with ids. By calendar month, or the newest."""
    with get_db() as conn:
        moved = [row_to_dict(r) for r in conn.execute(
            "SELECT * FROM transfers WHERE date LIKE ? ORDER BY date DESC", (f"{month or ''}%",))]
    came = income.get_income(month, None)
    return {"summary": f"Looked at {_count(came, 'income')} and {_count(moved, 'transfer')}",
            "income_count": len(came), "transfer_count": len(moved),
            "income": [_short(i, "id", "date", "description", "amount", "source", "for_month") for i in came[:SHOWN]],
            "transfers": [_short(t, "id", "date", "description", "amount", "direction", "purpose") for t in moved[:SHOWN]]}


@reads
def list_subscriptions() -> dict:
    """Every subscription with its id, price, total paid, price changes and missed charges."""
    found = subscriptions.get_subscriptions(None)
    names = {c["id"]: c["name"] for c in categories.get_categories()}
    return {"summary": f"Looked at {_count(found, 'subscription')}", "subscriptions": [
        {"category": names.get(s["category_id"]), "paid_by": "credit card" if s["on_card"] else None} | _short(s, "id", "name", "amount", "billing_cycle", "billing_day", "renewal_date", "active")
        | {k: s["history"][k] for k in ("total_paid", "last_date", "price_changes", "missed")} for s in found]}


@reads
def list_insurance(include_inactive: bool = False) -> dict:
    """The insurance policies with ids, premium, cover, tax status and the days until each renewal."""
    days = {p["id"]: p["days_until_renewal"] for p in insurance.upcoming_renewals()}
    found = insurance.list_policies(include_inactive)
    return {"summary": f"Looked at {len(found)} insurance policies", "policies": [
        _short(p, "id", "type", "insurer", "premium", "billing_cycle", "renewal_date", "coverage_amount", "tax_deductible",
               "active") | {"days_until_renewal": days.get(p["id"])} for p in found]}


# --- Expenses ---

@writes
def add_expense(amount: Baht, description: str, category_name: Optional[CategoryName] = None, date: Optional[Date] = None,
                tag: Optional[Literal["planned", "unexpected"]] = None,
                wallet_name: Annotated[Optional[str], Field(description="Only when the owner names a wallet and no category fits")] = None) -> dict:
    """Save money the owner spent. Choose the category that fits best. Without a date: today."""
    with get_db() as conn:
        if category_name:
            category = _named(conn, "categories", category_name)
        else:
            known = {r["id"]: row_to_dict(r) for r in conn.execute("SELECT * FROM categories")}
            guess = {"description": description, "direction": "debit", "category_id": None, "matched_by": None}
            apply_remembered(conn, [guess], set(known))
            statement_parser.apply_rules([guess], list(known.values()))
            category = known.get(guess["category_id"]) or fallback_category(conn)
            if wallet_name and not guess["category_id"]:
                category = category | {"wallet_id": _named(conn, "wallets", wallet_name)["id"]}
    day = _iso(date or Date.today())
    expenses.create_expense(Expense(date=day, amount=amount, description=description, category_id=category["id"],
                                    wallet_id=category["wallet_id"], type=tag))
    return {"summary": f"Added {description}, {_baht(amount)}, {category['name']}, {day}"}


@writes
def edit_expense(expense_id: Id, amount: Optional[Baht] = None, description: Optional[str] = None,
                 date: Optional[Date] = None, category_name: Optional[CategoryName] = None,
                 tag: Optional[Literal["planned", "unexpected", "none"]] = None) -> dict:
    """Correct one saved expense. Give only what changes."""
    with get_db() as conn:
        old = _row(conn, "expenses", expense_id)
        category = _named(conn, "categories", category_name) if category_name else None
    if amount and old["amount"] < 0:
        amount = -amount  # a refund stays a refund
    new = old | _given(amount=amount, description=description, date=_iso(date))
    if category:
        new |= {"category_id": category["id"], "wallet_id": category["wallet_id"]}
    if tag:
        new["type"] = None if tag == "none" else tag
    expenses.update_expense(old["id"], Expense(**new))
    return {"summary": f"Changed {new['description']}, {_baht(new['amount'])}, {new['date']}"
                       + (f", to {category['name']}" if category else "")}


@writes
def set_category(expense_ids: Annotated[list[Id], Field(min_length=1)], category_name: CategoryName) -> dict:
    """Move the listed expenses to one category."""
    with get_db() as conn:
        category = _named(conn, "categories", category_name)
        for id_ in expense_ids:
            update(conn, "expenses", _row(conn, "expenses", id_)["id"],
                   {"category_id": category["id"], "wallet_id": category["wallet_id"]})
    return {"summary": f"Moved {_count(expense_ids, 'expense')} to {category['name']}"}


@writes
def set_payee_category(payee: Annotated[str, Field(min_length=2, description="Words from the description, such as Grab")],
                       category_name: CategoryName) -> dict:
    """Move every expense of one shop or person, in all months, to one category, and remember it for the next statement."""
    with get_db() as conn:
        category = _named(conn, "categories", category_name)
        found = [e for e in conn.execute("SELECT * FROM expenses").fetchall() if norm(payee) in norm(e["description"])]
        if not found:
            raise HTTPException(404, f"No expense mentions '{payee}'.")
        for e in found:
            update(conn, "expenses", e["id"], {"category_id": category["id"], "wallet_id": category["wallet_id"]})
            remember(conn, expense_key(e), "expense", category["id"])
    return {"summary": f"Moved every expense of {payee} ({len(found)}) to {category['name']}"}


@writes
def mark_as_transfer(expense_ids: Annotated[list[Id], Field(min_length=1)],
                     purpose: Literal["own_account", "card_payment", "savings", "investment"]) -> dict:
    """The listed expenses were not spending: the money moved to the owner's own account, paid the card bill, or was saved or invested."""
    with get_db() as conn:
        for id_ in expense_ids:
            expense = _row(conn, "expenses", id_)
            conn.execute("DELETE FROM expenses WHERE id=?", (expense["id"],))
            expenses.to_transfer(conn, expense, purpose)
    return {"summary": f"Marked {_count(expense_ids, 'expense')} as a transfer ({purpose.replace('_', ' ')})"}


@writes
def mark_as_expense(transfer_id: Id, category_name: CategoryName) -> dict:
    """A transfer was spending after all: count it as an expense in a category."""
    with get_db() as conn:
        t, category = _row(conn, "transfers", transfer_id), _named(conn, "categories", category_name)
        conn.execute("DELETE FROM transfers WHERE id=?", (t["id"],))
        insert(conn, "expenses", {
            "id": t["id"], "date": t["date"], "amount": t["amount"] if t["direction"] == "debit" else -t["amount"],
            "description": t["description"], "category_id": category["id"], "wallet_id": category["wallet_id"],
            "statement_id": t["statement_id"]})
    return {"summary": f"Counted {t['description']}, {_baht(t['amount'])}, as {category['name']}"}


# --- Income ---

Source = Literal["salary", "transfer", "refund", "interest", "investment", "other"]


@writes
def add_income(amount: Baht, description: str, source: Source = "other", date: Optional[Date] = None,
               for_month: Optional[Month] = None) -> dict:
    """Save money the owner received. Without a date: today. for_month: the month a salary counts for, when it is not the usual one."""
    saved = income.create_income(Income(date=_iso(date or Date.today()), amount=amount, description=description,
                                        source=source, for_month=for_month))
    return {"summary": f"Added income {saved['description']}, {_baht(amount)}, {saved['date']}"}


@writes
def edit_income(income_id: Id, amount: Optional[Baht] = None, description: Optional[str] = None,
                source: Optional[Source] = None, date: Optional[Date] = None,
                for_month: Optional[Month] = None) -> dict:
    """Correct one saved income. Give only what changes. for_month: the month a salary counts for; its date stays."""
    with get_db() as conn:
        old = _row(conn, "income", income_id)
    new = income.update_income(old["id"], Income(**old | _given(
        amount=amount, description=description, source=source, date=_iso(date), for_month=for_month)))
    return {"summary": f"Changed income {new['description']}, {_baht(new['amount'])}, {new['date']}"}


# --- Limits and categories ---

@writes
def set_limit(name: Annotated[str, Field(description="A wallet or a category")],
              monthly_limit: Annotated[float, Field(ge=0, description="THB a month; 0 removes the limit")]) -> dict:
    """Set the monthly limit of one wallet or one category. It only informs, and it is the same every month."""
    with get_db() as conn:
        both = [(t, row_to_dict(r)) for t in ("wallets", "categories") for r in conn.execute(sql("SELECT * FROM {table}", table=t))]
        exact = [x for x in both if norm(x[1]["name"]) == norm(name)]
        found = exact or [x for x in both if norm(name) and norm(name) in norm(x[1]["name"])]
        if not found:
            raise HTTPException(404, f"No wallet or category is called '{name}'.")
        if len(found) > 1 and not exact:
            raise HTTPException(404, f"'{name}' fits more than one: {', '.join(r['name'] for _, r in found)}")
    table, row = found[0]
    if table == "wallets":
        wallets.update_wallet(row["id"], Wallet(**row | {"budget": monthly_limit, "budget_percent": None}))
    else:
        categories.update_category(row["id"], Category(**row | {"budget": monthly_limit or None}))
    return {"summary": f"Set the monthly limit of {row['name']} to {_baht(monthly_limit)}" if monthly_limit
            else f"Removed the monthly limit of {row['name']}"}


@writes
def set_total_budget(total: Baht) -> dict:
    """Share one amount out as the limits of all wallets. Each wallet keeps its share. The limit of the month itself is the salary."""
    found = [b["wallet"] | {"budget": b["budget"]} for b in dashboard.get_dashboard()["wallet_breakdown"]]
    with get_db() as conn:
        if not found:
            raise HTTPException(404, "There is no wallet yet.")
        now = sum(w["budget"] for w in found)
        parts = [round(total * (w["budget"] / now if now else 1 / len(found))) for w in found]
        parts[-1] = round(parts[-1] + total - sum(parts), 2)  # so that the parts add up to the total
        for w, part in zip(found, parts):
            update(conn, "wallets", w["id"], {"budget": part, "budget_percent": None})
    return {"summary": f"Set the limits of all wallets together to {_baht(total)}: "
                       + ", ".join(f"{w['name']} {_baht(p)}" for w, p in zip(found, parts))}


def _new_name(conn, name: str, own_id: Optional[str] = None) -> str:
    if not name.strip() or any(norm(r["name"]) == norm(name) and r["id"] != own_id
                               for r in conn.execute("SELECT * FROM categories")):
        raise HTTPException(409, f"The name '{name}' is empty or already used by a category.")
    return name.strip()


@writes
def add_category(name: str, wallet_name: str, monthly_limit: Optional[Baht] = None) -> dict:
    """Add a category to a wallet. Only when the owner asks for a new one."""
    with get_db() as conn:
        wallet = _named(conn, "wallets", wallet_name)
        name = _new_name(conn, name)
    categories.create_category(Category(name=name, wallet_id=wallet["id"], budget=monthly_limit))
    return {"summary": f"Added the category {name} to {wallet['name']}"}


@writes
def rename_category(category_name: CategoryName, new_name: str) -> dict:
    """Give a category another name. Its expenses stay in it."""
    with get_db() as conn:
        old = _named(conn, "categories", category_name)
        new_name = _new_name(conn, new_name, old["id"])
    categories.update_category(old["id"], Category(**old | {"name": new_name}))
    return {"summary": f"Renamed the category {old['name']} to {new_name}"}


# --- Subscriptions ---

Day = Annotated[int, Field(ge=1, le=31, description="Day of the month it is charged")]
Cycle = Literal["monthly", "yearly"]


@writes
def add_subscription(name: str, amount: Baht, billing_cycle: Cycle = "monthly", billing_day: Day = 1,
                     renewal_date: Annotated[Optional[Date], Field(description="Next renewal, for a yearly one")] = None,
                     category_name: Optional[CategoryName] = None) -> dict:
    """Add a charge that comes back every month or year."""
    with get_db() as conn:
        category_id = _named(conn, "categories", category_name)["id"] if category_name else usual_category(conn)
    subscriptions.create_subscription(Subscription(name=name, amount=amount, billing_day=billing_day, category_id=category_id,
                                                   billing_cycle=billing_cycle, renewal_date=_iso(renewal_date)))
    return {"summary": f"Added the {billing_cycle} subscription {name}, {_baht(amount)}"}


@writes
def edit_subscription(subscription_id: Id, name: Optional[str] = None, amount: Optional[Baht] = None,
                      billing_day: Optional[Day] = None, billing_cycle: Optional[Cycle] = None,
                      renewal_date: Optional[Date] = None, category_name: Optional[CategoryName] = None,
                      active: Annotated[Optional[bool], Field(description="false pauses it, true resumes it")] = None) -> dict:
    """Correct, pause or resume one subscription. Give only what changes. Its charges move to a new category too."""
    with get_db() as conn:
        old = _row(conn, "subscriptions", subscription_id)
        category_id = _named(conn, "categories", category_name)["id"] if category_name else None
    new = subscriptions.update_subscription(old["id"], Subscription(**old | _given(
        name=name, amount=amount, billing_day=billing_day, billing_cycle=billing_cycle, renewal_date=_iso(renewal_date),
        category_id=category_id, active=active)))
    state = {True: "Resumed", False: "Paused", None: "Changed"}[active]
    return {"summary": f"{state} the subscription {new['name']}, {_baht(new['amount'])}"}


@writes
def tag_subscription_charge(expense_id: Id, subscription_id: Annotated[
        Optional[str], Field(description="Leave out to take the tag off")] = None) -> dict:
    """Say that an expense is a charge of a subscription, or that it is not."""
    with get_db() as conn:
        e = _row(conn, "expenses", expense_id)
        s = _row(conn, "subscriptions", subscription_id) if subscription_id else None
        update(conn, "expenses", e["id"], {"subscription_id": s and s["id"]})
    what = f"{e['description']}, {_baht(e['amount'])}, {e['date']}"
    return {"summary": f"Tagged {what} as a charge of {s['name']}" if s else f"Took the subscription tag off {what}"}


# --- Insurance ---

@writes
def add_insurance_policy(
        type: Literal["health", "life", "accident", "travel", "auto", "gadget", "home", "pension"], insurer: str,
        premium: Baht, billing_cycle: Cycle = "yearly", renewal_date: Optional[Date] = None,
        policy_number: Optional[str] = None, coverage_amount: Optional[Baht] = None, beneficiary: Optional[str] = None,
        tax_deductible: Annotated[bool, Field(description="Only when the owner says so. Never for travel, auto, gadget or home")] = False,
        tax_deduction_bucket: Optional[Literal["life", "health_self", "health_parent", "pension"]] = None,
        tax_deductible_amount: Annotated[Optional[Baht], Field(description="Needed for accident: the health part")] = None,
        notes: Optional[str] = None) -> dict:
    """Add an insurance policy. Its premium is added as a subscription too."""
    insurance.create_policy(InsurancePolicy(
        type=type, insurer=insurer, premium=premium, billing_cycle=billing_cycle, renewal_date=_iso(renewal_date),
        policy_number=policy_number, coverage_amount=coverage_amount, beneficiary=beneficiary,
        tax_deductible=tax_deductible, tax_deduction_bucket=tax_deduction_bucket,
        tax_deductible_amount=tax_deductible_amount, notes=notes))
    return {"summary": f"Added the {type} insurance of {insurer}, {_baht(premium)} {billing_cycle}"}


@writes
def log_insurance_claim(policy_id: Id, date: Date, amount_claimed: Optional[Baht] = None,
                        amount_paid: Optional[Baht] = None,
                        status: Literal["submitted", "approved", "paid", "rejected"] = "submitted",
                        notes: Optional[str] = None) -> dict:
    """Write down a claim on an insurance policy."""
    with get_db() as conn:
        policy = _row(conn, "insurance_policies", policy_id)
    insurance.create_claim(policy["id"], InsuranceClaim(date=_iso(date), amount_claimed=amount_claimed,
                                                        amount_paid=amount_paid, status=status, notes=notes))
    return {"summary": f"Logged a claim on {policy['insurer']} {policy['type']}, {date}"}


# --- Undo ---

@undoes
def undo_change(change_id: Annotated[Optional[str], Field(description="Leave out for the last change")] = None) -> dict:
    """Take back a change that a tool made, when the owner asks for it."""
    return changes.undo(change_id)
