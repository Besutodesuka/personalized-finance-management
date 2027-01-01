"""Call the AI tools as the chat or an MCP client does, and compare the books before and after."""
import asyncio

import changes
import db
import tools


def use(tool, turn=None, /, **args):
    """Without a turn it is an MCP client; with one it is a message in the chat."""
    return asyncio.run(tools.call(tool, args, turn))


def message():
    return changes.Turn()


def books():
    """Every table except the list of changes itself, so a tool that writes somewhere unexpected is seen."""
    with db.get_db() as conn:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        return {t: sorted(map(repr, map(tuple, conn.execute(db.sql("SELECT * FROM {t}", t=t))))) for t in tables if t != "changes"}


def add(table, **row):
    with db.get_db() as conn:
        return db.insert(conn, table, {"id": db.new_id()} | row)["id"]


def category(name):
    with db.get_db() as conn:
        return dict(conn.execute("SELECT * FROM categories WHERE name=?", (name,)).fetchone())


def expense(description="Grab", amount=100, category_name="Cafe", **more):
    c = category(category_name)
    return add("expenses", **{"date": "2026-12-20", "amount": amount, "description": description,
                              "category_id": c["id"], "wallet_id": c["wallet_id"]} | more)


def row(table, id_):
    with db.get_db() as conn:
        found = conn.execute(db.sql("SELECT * FROM {table} WHERE id=?", table=table), (id_,)).fetchone()
        return dict(found) if found else None
