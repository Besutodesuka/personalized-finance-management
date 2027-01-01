"""Who was paid, and what the owner decided about them last time. Used by the statement import and the saved expenses."""
import re


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def payee_key(row: dict) -> str:
    """The same payee next month: no channel code in brackets, no installment number."""
    text = re.sub(r"\([^)]*\)|\b\d+\s*/\s*\d+\b", " ", row["description"])
    return f"{row['direction']}:{norm(text)}"


def expense_key(expense) -> str:
    """The key of a saved expense: money that came back is stored below zero."""
    return payee_key({"description": expense["description"], "direction": "debit" if expense["amount"] >= 0 else "credit"})


def apply_remembered(conn, rows: list[dict], category_ids: set) -> None:
    rules = {r["key"]: r for r in conn.execute("SELECT * FROM payee_rules")}
    for row in rows:
        rule = rules.get(payee_key(row))
        if not rule or (rule["category_id"] and rule["category_id"] not in category_ids):
            continue
        row.update(kind=rule["kind"], category_id=rule["category_id"], purpose=rule["purpose"],
                   source=rule["source"], matched_by="remembered")


def remember(conn, key: str, kind: str, category_id=None, purpose=None, source=None) -> None:
    conn.execute("INSERT OR REPLACE INTO payee_rules (key, kind, category_id, purpose, source) VALUES (?,?,?,?,?)",
                 (key, kind, category_id, purpose, source))
