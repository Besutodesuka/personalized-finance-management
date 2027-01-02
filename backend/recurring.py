"""Charges that come back every month or year. Dates and prices decide; no AI, no database."""
from calendar import monthrange
from collections import Counter
from datetime import date, timedelta
from itertools import count

MONTHS = {"monthly": 1, "yearly": 12}
TOLERANCE = {"monthly": 5, "yearly": 15}  # days early or late
LONGEST_GAP = {"monthly": 3, "yearly": 1}  # a missing statement leaves a hole, so a few skipped months still count


def step(day: str, cycle: str, n: int) -> date:
    """The day `n` cycles later. The 31st becomes the last day of a shorter month."""
    start = date.fromisoformat(day)
    year, month = divmod(start.year * 12 + start.month - 1 + n * MONTHS[cycle], 12)
    return date(year, month + 1, min(start.day, monthrange(year, month + 1)[1]))


def cycles_between(a: str, b: str, cycle: str) -> int:
    """How many cycles apart two charges are; 0 when they are not on the same rhythm."""
    first, last = min(a, b), date.fromisoformat(max(a, b))
    for n in count(1):
        due = step(first, cycle, n)
        if abs((last - due).days) <= TOLERANCE[cycle]:
            return n
        if due > last:
            return 0


def similar_price(a: float, b: float) -> bool:
    return max(a, b) <= 1.5 * min(a, b)


def _cycle(charges: list[dict]) -> str | None:
    if len(charges) > 1:
        for cycle, longest in LONGEST_GAP.items():
            if all(1 <= cycles_between(a["date"], b["date"], cycle) <= longest for a, b in zip(charges, charges[1:])):
                return cycle
    return None


def find(charges: list[dict]) -> list[tuple[str, list[dict]]]:
    """The subscriptions among one payee's charges, as (cycle, charges). `charges` are in date order."""
    prices = [c["amount"] for c in charges]
    if similar_price(min(prices), max(prices)) and (cycle := _cycle(charges)):
        return [(cycle, charges)]
    # One payee can bill several subscriptions (an app store). Follow each price on its own; a new price
    # continues the closest one that stopped before it.
    streams: list[list[dict]] = []
    for price in dict.fromkeys(prices):
        run = [c for c in charges if c["amount"] == price]
        before = [s for s in streams if s[-1]["date"] < run[0]["date"]
                  and similar_price(s[-1]["amount"], price) and _cycle(s + run)]
        if before:
            min(before, key=lambda s: abs(s[-1]["amount"] - price)).extend(run)
        else:
            streams.append(run)
    # A power bill never repeats a price; a cafe repeats one by chance among many other visits.
    found = [(cycle, s) for s in streams
             if max(Counter(c["amount"] for c in s).values()) > 1 and (cycle := _cycle(s))]
    return found if 2 * sum(len(s) for _, s in found) > len(charges) else []


def still_due(charge: dict, today: str) -> bool:
    """A monthly charge that had no time yet to come back."""
    return step(charge["date"], "monthly", 1) + timedelta(days=TOLERANCE["monthly"]) >= date.fromisoformat(today)


def history(cycle: str, charges: list[dict], covered, today: str, active: bool) -> dict:
    """What one subscription cost so far. `covered(source, day)` says whether a statement was read for that day.

    A date without a charge is only "missed" when the statements would have shown it.
    """
    gaps = []
    for a, b in zip(charges, charges[1:]):
        for n in count(1):
            due = step(a["date"], cycle, n)
            if due + timedelta(days=15 * MONTHS[cycle]) >= date.fromisoformat(b["date"]):
                break
            gaps.append((due, {a["source"], b["source"]}))
    if charges and active:
        for n in count(1):
            due = step(charges[-1]["date"], cycle, n)
            if due + timedelta(days=TOLERANCE[cycle]) > date.fromisoformat(today):
                break
            gaps.append((due, {charges[-1]["source"]}))
    missed, no_statement = [], []
    for due, sources in gaps:
        around = [(due + timedelta(days=d)).isoformat() for d in (-TOLERANCE[cycle], 0, TOLERANCE[cycle])]
        seen = all(covered(source, day) for source in sources for day in around)
        (missed if seen else no_statement).append(due.isoformat())
    by_month = Counter()
    for c in charges:
        by_month[c["date"][:7]] += c["amount"]
    last = charges[-1] if charges else {"date": None, "amount": None}
    return {
        "total_paid": round(sum(c["amount"] for c in charges), 2), "count": len(charges),
        "last_date": last["date"], "last_amount": last["amount"],
        "price_changes": [{"date": b["date"], "from": a["amount"], "to": b["amount"]}
                          for a, b in zip(charges, charges[1:]) if a["amount"] != b["amount"]],
        "by_month": {m: round(a, 2) for m, a in by_month.items()},
        "missed": missed, "no_statement": no_statement}
