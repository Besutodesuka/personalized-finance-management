import logging
import subprocess
import time
from datetime import datetime
from threading import Lock
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Header, HTTPException

import card_reader
import statement_parser
from card_messages import form, parse, unread
from db import get_db, insert, new_id, row_to_dict, update
from payees import apply_remembered, payee_key
from rounds import round_of
from routers.statements import fallback_category
from routers.subscriptions import category_of, matching_subscription

EVERY = 300  # seconds
_one_at_a_time = Lock()


def _from_this_app(sec_fetch_site: Annotated[Optional[str], Header()] = None):
    if sec_fetch_site not in (None, "none", "same-origin"):
        raise HTTPException(403, "Another website cannot start a program on this computer")


router = APIRouter(prefix="/api/card-reader", tags=["card-reader"], dependencies=[Depends(_from_this_app)])


def add_purchases(conn, text: str) -> int:
    """Save the card purchases in these SMS. Giving the same ones again adds nothing."""
    added = 0
    categories = {c["id"]: row_to_dict(c) for c in conn.execute("SELECT * FROM categories")}
    bills = {r["period_end"][:7]: r["id"] for r in conn.execute(
        "SELECT id, period_end FROM statements WHERE doc_type='credit_card' AND status='imported'")}
    # Older months would hold card purchases alone, so these are kept apart. An older statement lets them in.
    start = conn.execute("SELECT min(period_start) FROM statements WHERE status='imported'").fetchone()[0] or ""
    for found in parse(text):
        if conn.execute("SELECT 1 FROM card_messages WHERE ref=?", (found["ref"],)).fetchone():
            continue
        kept = conn.execute("SELECT * FROM older_card_purchases WHERE id=?", (found["ref"],)).fetchone()
        if found["date"] < start:
            if not kept:
                key = payee_key(found | {"direction": "debit"})
                insert(conn, "older_card_purchases", {("id" if k == "ref" else k): v for k, v in found.items()} | {
                    "subscription_id": matching_subscription(conn, key, found["date"], found["amount"])})
            continue
        conn.execute("DELETE FROM older_card_purchases WHERE id=?", (found["ref"],))
        bill = bills.get(round_of(found["date"]))
        seen = {"ref": found.pop("ref"), "expense_id": None if bill else new_id(), "statement_id": bill}
        insert(conn, "card_messages", seen)
        if bill:
            continue
        row = found | {"direction": "debit", "kind": "expense", "category_id": None, "matched_by": None}
        apply_remembered(conn, [row], set(categories))
        statement_parser.apply_rules([row], list(categories.values()))
        sub_id = kept["subscription_id"] if kept else matching_subscription(conn, payee_key(row), found["date"], found["amount"])
        category = categories.get(category_of(conn, sub_id)) or categories.get(row["category_id"]) or fallback_category(conn)
        insert(conn, "expenses", found | {
            "id": seen["expense_id"], "category_id": category["id"], "wallet_id": category["wallet_id"], "subscription_id": sub_id})
        added += 1
    return added


@router.get("")
def get_reader():
    with get_db() as conn:
        row = conn.execute("SELECT state, read_at, messages, purchases, added, unread FROM card_reader").fetchone()
    return {"available": card_reader.AVAILABLE, "state": "off"} | (row_to_dict(row) if row else {})


@router.post("/check")
def check():
    """Read Messages now, if the owner connected it."""
    with _one_at_a_time:
        if get_reader()["state"] == "off":
            return get_reader()
        try:
            found = card_reader.read()
        except (OSError, ValueError, subprocess.SubprocessError):
            logging.exception("The card messages could not be read")
            found = {"state": "failed"}
        now = {"state": found["state"]}
        with get_db() as conn:
            if found["state"] == "ok":
                text = "\n".join(found["purchases"])
                strange = unread(found["purchases"])
                if strange:
                    logging.warning("%d card messages have a form that is not known: %s", len(strange), sorted(set(map(form, strange)))[:5])
                now |= {"read_at": datetime.now().isoformat(timespec="seconds"), "messages": found["messages"],
                        "purchases": len(parse(text)), "added": add_purchases(conn, text),
                        "unread": len(strange)}
            update(conn, "card_reader", 1, now)
        return get_reader()


@router.post("/connect")
def connect():
    """Build the reader, try it, and show the owner the switch in System Settings when macOS refuses it."""
    if not card_reader.AVAILABLE:
        raise HTTPException(409, "Messages can only be read on a Mac")
    try:
        with _one_at_a_time:
            card_reader.build()
    except (OSError, subprocess.SubprocessError) as e:
        logging.exception("The reader could not be built")
        raise HTTPException(503, "The reader could not be built. Run xcode-select --install on the Mac, then try again.") from e
    with get_db() as conn:
        conn.execute("INSERT OR IGNORE INTO card_reader (id, state) VALUES (1, 'failed')")
    now = check()
    if now["state"] == "no_access":
        card_reader.ask_for_access()
    return now


@router.delete("")
def disconnect():
    with _one_at_a_time, get_db() as conn:  # a read that is still going would write its result after this
        conn.execute("DELETE FROM card_reader")
    return get_reader()


def keep_reading():
    """Runs as long as the app does. What came while the app was off is found at the next start."""
    while True:
        try:
            check()
        except Exception:  # one bad moment must not end the reading for good
            logging.exception("The card messages could not be saved")
        time.sleep(EVERY)
