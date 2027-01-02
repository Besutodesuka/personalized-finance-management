"""What the AI tools changed in the books, so that each change can be undone.

A change is every tracked row as it was before a tool ran and as it is after. The tools need no code to reverse
themselves, and Undo can see whether a row was changed again since.
"""
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Optional

from fastapi import HTTPException

from db import insert, new_id, one_transaction, row_to_dict, sql, update

ASK_ABOVE = 10  # rows one chat message may change before the owner has to say yes

TRACKED = {"wallets": "id", "categories": "id", "expenses": "id", "income": "id", "transfers": "id",
           "subscriptions": "id", "payee_rules": "key", "insurance_policies": "id", "insurance_claims": "id"}
# (table, column, the table it points at): a row that something points at is not taken away.
POINTERS = [("categories", "wallet_id", "wallets"), ("expenses", "wallet_id", "wallets"),
            ("subscriptions", "category_id", "categories"), ("expenses", "category_id", "categories"),
            ("payee_rules", "category_id", "categories"), ("expenses", "subscription_id", "subscriptions"),
            ("insurance_policies", "subscription_id", "subscriptions"),
            ("insurance_claims", "policy_id", "insurance_policies")]


@dataclass
class Turn:
    """One message of the owner in the chat, and how many rows it changed so far."""
    rows: int = 0


def _snapshot(conn) -> dict:
    return {(table, r[key]): dict(r) for table, key in TRACKED.items() for r in conn.execute(sql("SELECT * FROM {table}", table=table))}


def _name(row: dict) -> str:
    return next((str(row[k]) for k in ("description", "name", "insurer", "key") if row.get(k)), "a row")


def record(tool: str, run: Callable[[], dict], turn: Optional[Turn]) -> dict:
    """Run a tool and list what it changed. More rows than the chat may change wait for the owner instead."""
    with one_transaction() as conn:
        before = _snapshot(conn)
        conn.execute("SAVEPOINT tool")
        result = run()
        after = _snapshot(conn)
        rows = [{"table": table, "key": key, "before": before.get((table, key)), "after": after.get((table, key))}
                for table, key in {**before, **after} if before.get((table, key)) != after.get((table, key))]
        if not rows:
            return result | {"summary": f"Already so: {result['summary']}"}
        count = sum(r["table"] != "payee_rules" for r in rows)
        wait = turn is not None and turn.rows + count > ASK_ABOVE
        if wait:
            conn.execute("ROLLBACK TO tool")
        elif turn:
            turn.rows += count
        change = insert(conn, "changes", {
            "id": new_id(), "created_at": datetime.now().isoformat(), "who": "chat" if turn else "mcp", "tool": tool,
            "summary": result["summary"], "rows_json": json.dumps(rows, ensure_ascii=False),
            "state": "pending" if wait else "done"})
    if wait:
        return {"summary": f"Not saved yet, because it changes {count} rows and needs the owner's yes: {result['summary']}",
                "pending_id": change["id"]}
    return result | {"change_id": change["id"]}


def _claim(conn, change_id: str, state: str, next_state: str) -> dict:
    change = conn.execute("UPDATE changes SET state=? WHERE id=? AND state=? RETURNING *",
                          (next_state, change_id, state)).fetchone()
    if change:
        return row_to_dict(change)
    if conn.execute("SELECT 1 FROM changes WHERE id=?", (change_id,)).fetchone():
        raise HTTPException(409, "This was already answered." if state == "pending" else "This was already undone.")
    raise HTTPException(404, "This change is not in the list.")


def _write(conn, change: dict, old: str, new: str) -> None:
    """Turn the rows of a change from one side into the other, if the books still hold the first side."""
    rows = json.loads(change["rows_json"])
    for r in rows:
        now = conn.execute(sql("SELECT * FROM {table} WHERE {key}=?", table=r["table"], key=TRACKED[r["table"]]),
                           (r["key"],)).fetchone()
        # Only the columns it had then: a newer version of the app may have added one.
        if bool(now) != bool(r[old]) or (now and any(now[c] != v for c, v in r[old].items())):
            raise HTTPException(409, f"\"{_name(dict(now) if now else r[old])}\" was changed since, so nothing was "
                                     "changed now. Edit it by hand on its page.")
    for r in rows:
        key = TRACKED[r["table"]]
        if r[new] is None:
            conn.execute(sql("DELETE FROM {table} WHERE {key}=?", table=r["table"], key=key), (r["key"],))
        elif r[old] is None:
            insert(conn, r["table"], r[new])
        else:
            update(conn, r["table"], r["key"], r[new], key)
    for r in rows:
        for table, column, target in POINTERS:
            if r[new] is None and r["table"] == target and conn.execute(
                    sql("SELECT 1 FROM {table} WHERE {column}=?", table=table, column=column), (r["key"],)).fetchone():
                raise HTTPException(409, f"\"{_name(r[old])}\" is in use in {table.replace('_', ' ')}, so it stays.")


def undo(change_id: Optional[str] = None) -> dict:
    """Undo one change, or the last one."""
    with one_transaction() as conn:
        if not change_id:
            last = conn.execute("SELECT id FROM changes WHERE state='done' ORDER BY created_at DESC, rowid DESC").fetchone()
            if not last:
                raise HTTPException(404, "There is no change to undo.")
            change_id = last["id"]
        change = _claim(conn, change_id, "done", "undone")
        _write(conn, change, "after", "before")
    return {"ok": True, "summary": f"Undone: {change['summary']}"}


def apply_pending(pending_id: str) -> dict:
    with one_transaction() as conn:
        change = _claim(conn, pending_id, "pending", "done")
        _write(conn, change, "before", "after")
    return {"ok": True, "action": change["tool"], "summary": change["summary"], "change_id": change["id"]}


def decline_pending(pending_id: str) -> dict:
    with one_transaction() as conn:
        change = _claim(conn, pending_id, "pending", "declined")
    return {"ok": True, "summary": f"Not changed: {change['summary']}"}


def as_they_are_now(conn, actions: list[dict]) -> list[dict]:
    """The actions of an earlier chat, with what the owner did about them since: undone, yes or no."""
    out = []
    for a in actions:
        change = conn.execute("SELECT * FROM changes WHERE id=?", (a.get("change_id") or a.get("pending_id"),)).fetchone()
        if change and change["state"] == "declined":
            a = {k: v for k, v in a.items() if k != "pending_id"} | {"declined": True}
        elif change and change["state"] != "pending":
            a = {"ok": True, "action": change["tool"], "summary": change["summary"], "change_id": change["id"]}
            if change["state"] == "undone":
                a["undone"] = True
        out.append(a)
    return out
