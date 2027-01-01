"""What the bank's SMS say about the credit card, and which line of the bill is the same purchase (PRODUCT.md, R35)."""
import re
from datetime import date

from rounds import round_of
from statement_parser import normalize_date, parse_amount

# "ท่านใช้บัตร X-1234@SHOP 1,250.00บ. 20/12/26 12:19 น." A shop has no "@", so a match never runs into the next message.
PURCHASE = re.compile(r"ใช้บัตร\s*X-?(\d{4})\s*@\s*([^@]+?)\s+([\d,]+\.\d{2})\s*บ\.?\s*(\d{1,2}/\d{1,2}/\d{2,4})\s+(\d{1,2}:\d{2})")
DAYS_APART = 3  # a bill may print another day than the message


def parse(text: str) -> list[dict]:
    """The purchases in the text. Everything else in it is left out."""
    found = []
    for card, shop, price, day, time in PURCHASE.findall(text):
        day, amount = normalize_date(day), parse_amount(price)
        if day and amount:  # the train gate sends 0.00 first
            found.append({"ref": f"{card} {day} {time} {amount:.2f}", "card_last4": card, "date": day,
                          "amount": amount, "description": " ".join(shop.split())})
    return found


def unread(texts: list[str]) -> list[str]:
    """Messages about the card whose form `parse` does not know."""
    return [t for t in texts if not PURCHASE.search(t)]


def form(text: str) -> str:
    """How a message is built, for the log: no digit, no name. Only the code of a currency behind a number stays."""
    about, at, rest = text.partition("@")
    rest = re.sub(r"(?<=\d)(\s*[A-Z]{3})\b|[A-Za-z]", lambda m: m[1] or "A", rest)
    rest = re.sub(r"(?<!\d)(?<!\d )[ก-๛]", "ก", rest)
    return re.sub(r"(A|ก)\1+", r"\1", re.sub(r"\d+", "9", about + at + rest))


def older(conn) -> list[dict]:
    """Purchases from before the first statement, shaped like saved expenses. A card bill takes the place of its round."""
    billed = {r["period_end"][:7] for r in conn.execute(
        "SELECT period_end FROM statements WHERE doc_type='credit_card' AND status='imported' "
        "AND period_end IS NOT NULL AND total_due IS NOT NULL")}
    rows = [dict(r) | {"round": round_of(r["date"]), "on_card": True} | dict.fromkeys(
        ("category_id", "doc_type", "line_type", "spend_type", "statement_id", "wallet_id")) for r in conn.execute(
        "SELECT * FROM older_card_purchases ORDER BY date, id")]
    return [r for r in rows if r["round"] not in billed]


def on_bill(conn, rows: list[dict]) -> dict[int, dict]:
    """{row index: the saved message of the same purchase} for the lines of a card bill."""
    waiting = [dict(r) for r in conn.execute("SELECT * FROM expenses WHERE card_last4 IS NOT NULL")]
    found = {}
    for row in rows:
        parts = (row["installment_total"] or 1) if row["line_type"] == "installment" else 1
        if row["direction"] != "debit" or row["line_type"] not in (None, "purchase", "installment") or (
                row["line_type"] == "installment" and row["installment_no"] != 1):
            continue

        def days(message: dict) -> int:
            return abs((date.fromisoformat(message["date"]) - date.fromisoformat(row["date"])).days)
        # Each part is rounded, so the parts may miss the full price by up to a baht each.
        same = [m for m in waiting if days(m) <= DAYS_APART
                and abs(m["amount"] - row["amount"] * parts) < (parts if parts > 1 else 0.01)]
        if same:
            found[row["index"]] = min(same, key=days)
            waiting.remove(found[row["index"]])
    return found
