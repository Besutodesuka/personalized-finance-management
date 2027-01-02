"""DB connection, query helpers, schema init / migration / seed.

The insert()/update() helpers build column-named SQL from a dict so routes
never depend on column order or count — adding a column can't silently break
an INSERT (which is exactly how the subscriptions/master tables broke before).
Table and column names go into a query through sql(), which refuses anything
but a plain name; all values stay parameterized.
"""
import re
import sqlite3
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterable

from config import DB_PATH

_shared: ContextVar = ContextVar("shared connection", default=None)


@contextmanager
def get_db():
    if outer := _shared.get():
        yield outer  # part of one_transaction(), which saves or drops everything together
        return
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def one_transaction():
    """Every get_db() inside, also in the functions it calls, is saved as one or not at all."""
    with get_db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        token = _shared.set(conn)
        try:
            yield conn
        finally:
            _shared.reset(token)


def new_id() -> str:
    return str(uuid.uuid4())


def row_to_dict(row) -> dict:
    d = dict(row)
    if "active" in d:
        d["active"] = bool(d["active"])
    return d


# A table or a column, a column that is set, or the place of a value.
PLAIN = re.compile(r"[a-z_][a-z0-9_]*(=\?)?|\?")


def sql(query: str, **names: str | Iterable[str]) -> str:
    """Write names of tables and columns into a query. A value never belongs here: pass it to execute()."""
    pieces = {k: [v] if isinstance(v, str) else list(v) for k, v in names.items()}
    for piece in (p for some in pieces.values() for p in some):
        if not PLAIN.fullmatch(piece):
            raise ValueError(f"Not a plain table or column name: {piece!r}")
    return query.format(**{k: ", ".join(v) for k, v in pieces.items()})


def insert(conn, table: str, data: dict) -> dict:
    """INSERT a row from a dict. Returns the dict unchanged (incl. its id)."""
    conn.execute(
        sql("INSERT INTO {table} ({columns}) VALUES ({values})", table=table, columns=data, values=["?"] * len(data)),
        tuple(data.values()),
    )
    return data


def update(conn, table: str, id_value: str, data: dict, id_col: str = "id"):
    """UPDATE a row by id from a dict. Returns the updated sqlite3.Row or None."""
    return conn.execute(
        sql("UPDATE {table} SET {sets} WHERE {key}=? RETURNING *", table=table, sets=[f"{k}=?" for k in data], key=id_col),
        (*data.values(), id_value),
    ).fetchone()


# --- Schema init / migration / seed ---

def init_db():
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS wallets (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                budget REAL NOT NULL,
                budget_percent REAL,         -- of the salary; takes the place of budget
                color TEXT DEFAULT '#6366f1',
                icon TEXT DEFAULT '💰'
            );
            CREATE TABLE IF NOT EXISTS categories (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                wallet_id TEXT NOT NULL,
                type TEXT,
                spend_type TEXT,             -- groups categories on the overview; NULL = its own name
                budget REAL                  -- NULL = no limit
            );
            CREATE TABLE IF NOT EXISTS expenses (
                id TEXT PRIMARY KEY,
                date TEXT NOT NULL,
                amount REAL NOT NULL,
                description TEXT NOT NULL,
                category_id TEXT NOT NULL,
                wallet_id TEXT NOT NULL,
                type TEXT,                   -- planned|unexpected; NULL = no tag
                statement_id TEXT,           -- NULL = typed by hand or added in chat
                line_type TEXT,              -- purchase|installment|refund|interest|fee
                installment_no INTEGER,
                installment_total INTEGER,
                subscription_id TEXT,        -- NULL = not a subscription charge
                slip_ref TEXT,               -- the code of the payment slip it was read from
                card_last4 TEXT              -- the card, when it came from an SMS of the bank
            );
            CREATE TABLE IF NOT EXISTS card_messages (  -- each SMS counts once, also after its expense is gone
                ref TEXT PRIMARY KEY,        -- card, day, time and amount
                expense_id TEXT,
                statement_id TEXT            -- the bill that took its place
            );
            CREATE TABLE IF NOT EXISTS older_card_purchases (  -- SMS from before the first statement: not in the books
                id TEXT PRIMARY KEY,         -- the ref of the message
                card_last4 TEXT NOT NULL,
                date TEXT NOT NULL,
                amount REAL NOT NULL,
                description TEXT NOT NULL,
                subscription_id TEXT
            );
            CREATE TABLE IF NOT EXISTS card_reader (  -- one row while the owner lets the app read the bank's SMS
                id INTEGER PRIMARY KEY CHECK (id = 1),
                state TEXT NOT NULL,         -- ok|no_access|no_messages|failed
                unread INTEGER,              -- messages about the card in a form that is not known
                read_at TEXT,                -- the last read that worked, and what it found
                messages INTEGER,
                purchases INTEGER,
                added INTEGER
            );
            CREATE TABLE IF NOT EXISTS income (
                id TEXT PRIMARY KEY,
                date TEXT NOT NULL,
                amount REAL NOT NULL,
                description TEXT NOT NULL,
                source TEXT DEFAULT 'other',   -- salary|transfer|refund|interest|investment|other
                wallet_id TEXT,                -- nullable: income need not land in a wallet
                statement_id TEXT,
                for_month TEXT                 -- the month a salary counts for; NULL = the round of its date
            );
            CREATE INDEX IF NOT EXISTS idx_income_date ON income (date);
            CREATE TABLE IF NOT EXISTS transfers (  -- money that moved but was not spent
                id TEXT PRIMARY KEY,
                date TEXT NOT NULL,
                amount REAL NOT NULL,
                direction TEXT NOT NULL,       -- debit|credit, seen from the statement's account
                description TEXT NOT NULL,
                purpose TEXT NOT NULL,         -- own_account|card_payment|savings|investment
                statement_id TEXT
            );
            CREATE TABLE IF NOT EXISTS statements (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL,          -- processing|review|imported|failed
                error TEXT,
                provider TEXT NOT NULL,
                filename TEXT NOT NULL,
                file_hash TEXT NOT NULL UNIQUE,
                doc_type TEXT NOT NULL,        -- bank|credit_card
                bank TEXT,
                account_last4 TEXT,
                period_start TEXT,
                period_end TEXT,               -- a card's cut-off date
                due_date TEXT,
                previous_balance REAL,
                payments REAL,
                interest REAL,
                fees REAL,
                total_due REAL,
                minimum_due REAL,
                check_json TEXT,
                rows_json TEXT                 -- the draft the owner reviews
            );
            CREATE TABLE IF NOT EXISTS payee_rules (  -- what the owner decided last time
                key TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                category_id TEXT,
                purpose TEXT,
                source TEXT
            );
            CREATE TABLE IF NOT EXISTS installment_labels (
                key TEXT PRIMARY KEY,
                label TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS subscriptions (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                amount REAL NOT NULL,
                billing_day INTEGER NOT NULL DEFAULT 1,
                billing_cycle TEXT NOT NULL DEFAULT 'monthly',
                renewal_date TEXT,
                category_id TEXT,            -- of its charges; the wallet follows from it
                active INTEGER DEFAULT 1,
                payee_key TEXT               -- tags matching charges of the next statement
            );
            CREATE TABLE IF NOT EXISTS chat_sessions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT 'New chat',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS chat_messages (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL DEFAULT '',
                seq INTEGER NOT NULL,
                role TEXT NOT NULL,          -- 'user' | 'assistant' | 'system' (compacted summary)
                content TEXT NOT NULL,
                actions TEXT,                -- JSON array of tool results (assistant only)
                token_est INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_chat_seq ON chat_messages (seq);
            CREATE TABLE IF NOT EXISTS insurance_policies (
                id TEXT PRIMARY KEY,
                type TEXT NOT NULL,                 -- health|life|accident|travel|auto|gadget|home|pension
                insurer TEXT NOT NULL,
                policy_number TEXT,
                premium REAL NOT NULL,
                billing_cycle TEXT DEFAULT 'yearly',
                renewal_date TEXT,                  -- YYYY-MM-DD
                coverage_amount REAL,               -- sum insured
                beneficiary TEXT,
                deductible REAL,                    -- policy excess (NOT the tax field)
                tax_deductible INTEGER DEFAULT 0,   -- 0 = protection-only (DEFAULT); 1 = PIT-deductible
                tax_deduction_bucket TEXT,          -- life|health_self|health_parent|pension|null
                tax_deductible_amount REAL,         -- portion that qualifies (e.g. health part of a PA rider)
                subscription_id TEXT,               -- auto-created recurring bill
                document_path TEXT,                 -- local file under DATA_DIR/files
                notes TEXT,
                active INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS insurance_claims (
                id TEXT PRIMARY KEY,
                policy_id TEXT NOT NULL,
                date TEXT NOT NULL,
                amount_claimed REAL,
                amount_paid REAL,
                status TEXT DEFAULT 'submitted',    -- submitted|approved|paid|rejected
                notes TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_claims_policy ON insurance_claims (policy_id);
            CREATE TABLE IF NOT EXISTS changes (    -- what the AI tools changed, for Undo
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                who TEXT NOT NULL,                  -- chat|mcp
                tool TEXT NOT NULL,
                summary TEXT NOT NULL,
                rows_json TEXT NOT NULL,            -- [{table, key, before, after}]
                state TEXT NOT NULL                 -- done|pending|undone
            );
        """)
        # idx_chat_session is created in migrate_schema, after the session_id
        # column is guaranteed to exist — legacy DBs predate that column, so
        # indexing it here (before migration) would fail on an old chat_messages.


STARTING_CATEGORIES = [  # (name, wallet it belongs to, group on the overview when it is not its own)
    ("Groceries & Convenience", "Basic Survival", "Food"), ("Dining Out", "Relax", "Food"), ("Cafe", "Relax", "Food"),
    ("Food Delivery", "Relax", "Food"), ("Home & Rent", "Basic Survival", None), ("Utilities", "Basic Survival", None),
    ("Phone & Internet", "Basic Survival", None), ("Transport", "Basic Survival", None),
    ("Car & Fuel", "Basic Survival", None), ("Travel", "Travelling", None), ("Health", "Basic Survival", None),
    ("Insurance", "Basic Survival", None), ("Fees Interest & Tax", "Basic Survival", None),
    ("Parents", "Basic Survival", "Parents"), ("Family", "Basic Survival", None), ("Gifts & Events", "Relax", None),
    ("Donations", "Relax", None), ("Friends & Social", "Relax", None), ("Shopping", "Relax", None),
    ("Self-care", "Relax", None), ("Fitness & Sport", "Relax", None), ("Entertainment", "Relax", None),
    ("Subscriptions", "Relax", None), ("Software & Dev Tools", "Relax", None), ("Gadgets", "Relax", None),
    ("Learning", "Relax", None),
]

# Only for a database from before the overview: the names it had, and the ones it gains.
SPEND_TYPES = {
    "Cafe": "Food", "Dining Out": "Food", "Groceries": "Food",
    "Flight": "Travel", "Hotel": "Travel", "Stocks/ETF": "Investment",
}
LIFE_CATEGORIES = [  # (name, wallet it belongs to)
    ("Parents", "Basic Survival"), ("Health", "Basic Survival"), ("Insurance", "Basic Survival"),
    ("Fees & Interest", "Basic Survival"), ("Self-care", "Relax"), ("Gifts", "Relax"),
    ("Shopping", "Relax"), ("Subscriptions", "Relax"),
]


def _add_life_categories(conn):
    wallets = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM wallets")}
    have = {r["name"].lower() for r in conn.execute("SELECT name FROM categories")}
    for name, wallet in LIFE_CATEGORIES:
        if wallets and name.lower() not in have:
            insert(conn, "categories", {
                "id": new_id(), "name": name, "type": "daily", "spend_type": name,
                "wallet_id": wallets.get(wallet) or next(iter(wallets.values())),
            })


def usual_category(conn, name: str = "Subscriptions"):
    """The category of that name, for a subscription that got none."""
    found = conn.execute("SELECT id FROM categories WHERE lower(name)=lower(?)", (name,)).fetchone()
    return found and found["id"]


def migrate_schema():
    """Add new columns / rows to existing DBs (idempotent)."""
    with get_db() as conn:
        sub_cols = [row[1] for row in conn.execute("PRAGMA table_info(subscriptions)")]
        if "billing_cycle" not in sub_cols:
            conn.execute("ALTER TABLE subscriptions ADD COLUMN billing_cycle TEXT NOT NULL DEFAULT 'monthly'")
        if "renewal_date" not in sub_cols:
            conn.execute("ALTER TABLE subscriptions ADD COLUMN renewal_date TEXT")

        def add_columns(table: str, columns: dict) -> list[str]:
            have = {row[1] for row in conn.execute(sql("PRAGMA table_info({table})", table=table))}
            missing = [c for c in columns if c not in have]
            for c in missing:
                conn.execute(sql("ALTER TABLE {table} ADD COLUMN {column} {kind}", table=table, column=c, kind=columns[c].lower()))
            return missing

        add_columns("expenses", {"statement_id": "TEXT", "line_type": "TEXT",
                                 "installment_no": "INTEGER", "installment_total": "INTEGER",
                                 "subscription_id": "TEXT", "slip_ref": "TEXT", "card_last4": "TEXT"})
        add_columns("subscriptions", {"payee_key": "TEXT"})
        add_columns("card_reader", {"unread": "INTEGER"})
        add_columns("income", {"statement_id": "TEXT", "for_month": "TEXT"})
        # Only when the column is new, so a category the owner deletes stays deleted.
        if add_columns("categories", {"spend_type": "TEXT"}):
            for name, spend_type in SPEND_TYPES.items():
                conn.execute("UPDATE categories SET spend_type=? WHERE lower(name)=lower(?)", (spend_type, name))
            _add_life_categories(conn)
        add_columns("categories", {"budget": "REAL"})
        add_columns("wallets", {"budget_percent": "REAL"})
        add_columns("subscriptions", {"category_id": "TEXT"})
        # It had a wallet before. Asked this way round, an update that stopped halfway is finished at the next start.
        if "wallet_id" in sub_cols:
            conn.execute("UPDATE subscriptions SET category_id = COALESCE("
                         "(SELECT category_id FROM expenses WHERE subscription_id = subscriptions.id AND category_id IN "
                         "(SELECT id FROM categories WHERE lower(name) <> 'uncategorized') "
                         "GROUP BY category_id ORDER BY COUNT(*) DESC LIMIT 1), "
                         "(SELECT id FROM categories WHERE lower(name) = 'subscriptions'))")
            conn.execute("ALTER TABLE subscriptions DROP COLUMN wallet_id")

        # A read that was running when the app stopped will never finish.
        conn.execute("UPDATE statements SET status='failed', "
                     "error='The app restarted while reading this file. Upload it again.' "
                     "WHERE status='processing'")

        # chat_messages predates sessions: add session_id and fold any orphan
        # messages into one recovered session so old history stays reachable.
        chat_cols = [row[1] for row in conn.execute("PRAGMA table_info(chat_messages)")]
        if chat_cols and "session_id" not in chat_cols:
            conn.execute("ALTER TABLE chat_messages ADD COLUMN session_id TEXT NOT NULL DEFAULT ''")
        # Safe now: column exists on both fresh (init_db) and migrated legacy DBs.
        conn.execute("CREATE INDEX IF NOT EXISTS idx_chat_session ON chat_messages (session_id)")
        orphans = conn.execute(
            "SELECT COUNT(*) FROM chat_messages WHERE session_id = '' OR session_id IS NULL"
        ).fetchone()[0]
        if orphans:
            import uuid
            from datetime import datetime
            sid = str(uuid.uuid4())
            now = datetime.now().isoformat()
            conn.execute(
                "INSERT INTO chat_sessions (id, title, created_at, updated_at) VALUES (?,?,?,?)",
                (sid, "Recovered chat", now, now),
            )
            conn.execute(
                "UPDATE chat_messages SET session_id=? WHERE session_id = '' OR session_id IS NULL",
                (sid,),
            )


def migrate_json():
    """One-time legacy migration: JSON files → SQLite (only if wallets empty)."""
    import json
    from config import DATA_DIR

    with get_db() as conn:
        if conn.execute("SELECT COUNT(*) FROM wallets").fetchone()[0] > 0:
            return

        def load_json(name):
            path = DATA_DIR / name
            return json.loads(path.read_text()) if path.exists() else []

        for w in load_json("wallets.json"):
            insert(conn, "wallets", {
                "id": w["id"], "name": w["name"], "budget": w["budget"],
                "color": w.get("color", "#6366f1"), "icon": w.get("icon", "💰"),
            })
        for c in load_json("categories.json"):
            insert(conn, "categories", {
                "id": c["id"], "name": c["name"],
                "wallet_id": c["wallet_id"], "type": c.get("type"),
            })
        for e in load_json("expenses.json"):
            insert(conn, "expenses", {
                "id": e["id"], "date": e["date"], "amount": e["amount"],
                "description": e["description"], "category_id": e["category_id"],
                "wallet_id": e["wallet_id"], "type": e.get("type"),
            })
        for s in load_json("subscriptions.json"):
            insert(conn, "subscriptions", {
                "id": s["id"], "name": s["name"], "amount": s["amount"],
                "billing_day": s.get("billing_day", 1),
                "billing_cycle": s.get("billing_cycle", "monthly"),
                "renewal_date": s.get("renewal_date"),
                "category_id": usual_category(conn),
                "active": 1 if s.get("active", True) else 0,
            })


def seed_defaults():
    with get_db() as conn:
        if conn.execute("SELECT COUNT(*) FROM wallets").fetchone()[0] > 0:
            return
        wids = {
            "Basic Survival": new_id(),
            "Travelling": new_id(),
            "Relax": new_id(),
            "Investment": new_id(),
        }
        defaults = [
            (wids["Basic Survival"], "Basic Survival", 10000, "#10b981", "🏠"),
            (wids["Travelling"], "Travelling", 5000, "#3b82f6", "✈️"),
            (wids["Relax"], "Relax", 3000, "#f59e0b", "☕"),
            (wids["Investment"], "Investment", 8000, "#8b5cf6", "📈"),
        ]
        for wid, name, budget, color, icon in defaults:
            insert(conn, "wallets", {
                "id": wid, "name": name, "budget": budget, "color": color, "icon": icon,
            })
        for name, wallet, spend_type in STARTING_CATEGORIES:
            insert(conn, "categories", {"id": new_id(), "name": name, "wallet_id": wids[wallet], "spend_type": spend_type})
