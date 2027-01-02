from fastapi import APIRouter
from pydantic import BaseModel

import statement_parser
from card_messages import parse
from db import get_db, insert, new_id, row_to_dict
from payees import apply_remembered, payee_key
from rounds import round_of
from routers.statements import fallback_category
from routers.subscriptions import matching_subscription

router = APIRouter(prefix="/api/card-messages", tags=["card-messages"])


class Messages(BaseModel):
    text: str


@router.post("")
def add_card_messages(messages: Messages):
    """Save the card purchases in these SMS. Sending the same ones again adds nothing."""
    added = 0
    with get_db() as conn:
        categories = {c["id"]: row_to_dict(c) for c in conn.execute("SELECT * FROM categories")}
        bills = {r["period_end"][:7]: r["id"] for r in conn.execute(
            "SELECT id, period_end FROM statements WHERE doc_type='credit_card' AND status='imported'")}
        # Older months would hold card purchases alone. An older statement lets their messages in.
        start = conn.execute("SELECT min(period_start) FROM statements WHERE status='imported'").fetchone()[0] or ""
        for found in parse(messages.text):
            if found["date"] < start or conn.execute(
                    "SELECT 1 FROM card_messages WHERE ref=?", (found["ref"],)).fetchone():
                continue
            bill = bills.get(round_of(found["date"]))
            seen = {"ref": found.pop("ref"), "expense_id": None if bill else new_id(), "statement_id": bill}
            insert(conn, "card_messages", seen)
            if bill:
                continue
            row = found | {"direction": "debit", "kind": "expense", "category_id": None, "matched_by": None}
            apply_remembered(conn, [row], set(categories))
            statement_parser.apply_rules([row], list(categories.values()))
            category = categories.get(row["category_id"]) or fallback_category(conn)
            insert(conn, "expenses", found | {
                "id": seen["expense_id"], "category_id": category["id"], "wallet_id": category["wallet_id"],
                "subscription_id": matching_subscription(conn, payee_key(row), found["date"], found["amount"])})
            added += 1
    return {"added": added}
