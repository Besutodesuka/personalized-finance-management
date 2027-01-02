"""Write the pattern map of this app as archify JSON. Run it through update.sh.

Every line number is looked up from a piece of the code itself. When the code moves, the map follows; when a
piece is gone, the build stops and names it, so the map cannot show code that no longer exists.
"""
import json
import pathlib
import sys

ROOT, OUT, REV = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), sys.argv[3]
URL = "https://github.com/Besutodesuka/personalized-finance-management.git"
AI, SAI, SP, ST, DB, CHAT, MAIN, PAY, REC, EXP, SUB, TOOLS, CHG, SLIPS = (f"backend/{p}" for p in (
    "ai_provider.py", "statement_ai.py", "statement_parser.py", "routers/statements.py", "db.py", "routers/chat.py", "main.py",
    "payees.py", "recurring.py", "routers/expenses.py", "routers/subscriptions.py",
    "tools.py", "changes.py", "slips.py"))
PAGE, API, NEXT, FINDER = ("frontend/src/app/statements/page.tsx", "frontend/src/lib/api.ts", "frontend/next.config.ts",
                           "frontend/src/components/SubscriptionFinder.tsx")
READER, CM, CR, RCR = ("backend/read_card_messages.swift", "backend/card_messages.py", "backend/card_reader.py",
                       "backend/routers/card_reader.py")
CARD = "frontend/src/components/CardMessages.tsx"


def at(path, first, last=None, span=0):
    """The lines from the one containing `first` to the next one containing `last`."""
    lines = (ROOT / path).read_text().splitlines()
    hits = [i for i, l in enumerate(lines, 1) if first in l]
    assert len(hits) == 1, f"{path}: {first!r} found on lines {hits}"
    start = hits[0]
    end = next(i for i, l in enumerate(lines[start - 1:], start) if last in l) if last else start + span
    return {"path": path, "line": start, "end_line": end}


def page(name, kind, version, title, body, parent=True):
    meta = {"title": title, "locale": "en", "output": f"{name}.html", "quality_profile": "showcase",
            "repository": {"url": URL, "revision": REV, "link_mode": "local-only"}}
    if parent:
        meta["parentHref"] = "index.html"
    (OUT / f"{name}.{kind}.json").write_text(json.dumps(
        {"schema_version": version, "diagram_type": kind, "meta": meta} | body, indent=1, ensure_ascii=False))


def cards(why, change, watch):
    return [{"dot": "cyan", "title": "Why it is here", "items": why},
            {"dot": "emerald", "title": "To change it", "items": change},
            {"dot": "amber", "title": "Watch out", "items": watch}]


def m(name, parameters, returns):
    return {"name": name, "parameters": parameters, "returns": returns, "visibility": "public"}


complete = at(AI, "def complete(", "[provider](")
claude, local = at(AI, "def _claude(", 'return reply["structured_output"]'), at(AI, "def _local(", "return reply")
ask = "system, user, schema, on_text"
page("strategy-choose-the-ai", "class", 1, "Strategy: choose the AI", {
    "types": [
        {"id": "client", "label": "Client: statement_ai", "kind": "class", "sublabel": "Asks, never picks a server",
         "methods": [m("read_card", "text, categories, provider", "summary, lines"),
                     m("classify_bank", "rows, categories, provider", "decisions")],
         "sources": [at(SAI, "def read_card(", "reply = ai_provider.complete("),
                     at(SAI, "def classify_bank(", "in ai_provider.complete(")]},
        {"id": "context", "label": "Context: complete()", "kind": "class", "sublabel": "Picks one by name",
         "methods": [m("complete", f"{ask}, provider", "dict")], "sources": [complete],
         "detail": "`complete` looks the name up in a small dict and calls that function."},
        {"id": "contract", "label": "Contract: same signature", "kind": "interface", "sublabel": "Text in, JSON out",
         "methods": [m("call", ask, "dict")], "sources": [at(AI, "def _claude("), at(AI, "def _local(")],
         "detail": "Implicit: no class declares it. `_claude` and `_local` only share the same arguments and result."},
        {"id": "claude", "label": "Strategy: _claude()", "kind": "class", "sublabel": "Also an Adapter: Claude Code CLI",
         "attributes": [{"name": "CLAUDE_TIMEOUT", "type": "420 s"}], "sources": [claude],
         "detail": "`_claude` starts the CLI, reads its event stream and returns `structured_output`."},
        {"id": "local", "label": "Strategy: _local()", "kind": "class", "sublabel": "Also an Adapter: OpenAI-format server",
         "attributes": [{"name": "LOCAL_TIMEOUT", "type": "900 s"}],
         "sources": [local, at(AI, "def _local_answer(", "return answer")],
         "detail": "`_local` streams `/v1/chat/completions` and parses the text as JSON."},
        {"id": "error", "label": "Failure: AIError", "kind": "class", "sublabel": "The one failure callers handle",
         "sources": [at(AI, "class AIError(", span=1)]},
    ],
    "relationships": [
        {"id": "asks", "from": "client", "to": "context", "kind": "dependency", "label": "asks once",
         "citations": [at(SAI, "reply = ai_provider.complete("), at(SAI, "in ai_provider.complete(")]},
        {"id": "picks", "from": "context", "to": "contract", "kind": "dependency", "label": "calls by name",
         "citations": [at(AI, "[provider](")]},
        {"id": "is_claude", "from": "claude", "to": "contract", "kind": "realization"},
        {"id": "is_local", "from": "local", "to": "contract", "kind": "realization"},
        {"id": "raises", "from": "context", "to": "error", "kind": "dependency", "label": "failure passes through",
         "detail": "`complete` has no fallback: the chosen function's `AIError` reaches the caller.",
         "citations": [at(AI, "class AIError("), complete]},
    ],
    "cards": cards(
        ["The owner chooses, for each PDF, whether its text goes to Claude or stays on this Mac.",
         "Each server speaks its own protocol; the statement code sees one dict."],
        ["Write a function with the same four arguments. Return a dict; raise AIError on failure.",
         "Register it in three places in ai_provider.py: PROVIDERS, the dict in complete(), and available().",
         "statements/page.tsx has a privacy sentence for 'claude' only. Add one if the new server is not on this Mac."],
        ["No type checks the contract: a wrong signature fails only when that provider is used.",
         "The chat does not come through here. chat.py always calls the local server itself."]),
})

page("chain-decide-each-row", "workflow", 2, "Chain: decide what a row is", {
    "lanes": [{"id": "code", "label": "Code"}, {"id": "ai", "label": "AI"}, {"id": "result", "label": "Result"}],
    "mainPath": ["rows", "remembered", "rules", "classify", "default", "review"],
    "nodes": [
        {"id": "rows", "lane": "code", "col": 0, "type": "backend", "icon": "doc", "label": "extract_rows()",
         "sublabel": "Request: open rows", "sources": [at(ST, "rows = [_draft_row({k:", span=1)]},
        {"id": "remembered", "lane": "code", "col": 1, "type": "backend", "icon": "brain", "label": "apply_remembered()",
         "sublabel": "Handler 1: past choice", "sources": [at(PAY, "def apply_remembered(", 'matched_by="remembered"')],
         "detail": "`apply_remembered` finds the payee in payee_rules. A choice you change yourself is saved there."},
        {"id": "rules", "lane": "code", "col": 2, "type": "backend", "icon": "filter", "label": "apply_rules()",
         "sublabel": "Handler 2: keywords", "sources": [at(SP, "def apply_rules(", "return rows")],
         "detail": "`apply_rules` only gets money going out that has no kind yet."},
        {"id": "classify", "lane": "ai", "col": 3, "type": "external", "icon": "ai", "label": "classify_bank()",
         "sublabel": "Handler 3: if sure", "sources": [at(SAI, "def classify_bank(", "return decisions")],
         "detail": "`classify_bank` drops an answer that contradicts the bank's own in or out column."},
        {"id": "default", "lane": "code", "col": 4, "type": "backend", "icon": "flag", "label": "kind by direction",
         "sublabel": "Last: always answers", "sources": [at(ST, 'if not row["kind"]:', "guess_income_source")],
         "detail": "Out becomes an expense, in becomes income with `guess_income_source`."},
        {"id": "decided", "lane": "result", "col": 2, "type": "database", "icon": "bookmark", "label": "matched_by",
         "sublabel": "Mark: others skip it", "sources": [at(ST, 'open_rows = [r for r in rows if not r["matched_by"]]')],
         "detail": "`matched_by` is remembered, rule or ai."},
        {"id": "review", "lane": "result", "col": 5, "type": "frontend", "icon": "eye", "label": "Check page",
         "sublabel": "The owner decides", "sources": [at(ST, '**doc, "status": "review"')]},
    ],
    "edges": [
        {"id": "e1", "from": "rows", "to": "remembered", "label": "all rows", "variant": "emphasis",
         "citations": [at(ST, "apply_remembered(conn, rows, ids)")]},
        {"id": "e2", "from": "remembered", "to": "rules", "label": "still open", "variant": "emphasis",
         "citations": [at(ST, "statement_parser.apply_rules([")]},
        {"id": "e3", "from": "rules", "to": "classify", "label": "still open", "variant": "emphasis",
         "citations": [at(ST, "decisions = statement_ai.classify_bank(")]},
        {"id": "e4", "from": "classify", "to": "default", "label": "not sure", "variant": "emphasis",
         "citations": [at(ST, 'if not row["kind"]:', span=1)]},
        {"id": "e5", "from": "default", "to": "review", "label": "every row has a kind", "variant": "emphasis",
         "citations": [at(ST, '**doc, "status": "review"')]},
        {"id": "e6", "from": "remembered", "to": "decided", "label": "known payee",
         "citations": [at(PAY, 'matched_by="remembered"')]},
        {"id": "e7", "from": "rules", "to": "decided", "label": "keyword hit",
         "citations": [at(SP, 'row["matched_by"] = "rule"')]},
        {"id": "e8", "from": "classify", "to": "decided", "label": "sure",
         "citations": [at(ST, 'row.update(kind=d["kind"], matched_by="ai"')]},
        {"id": "e9", "from": "decided", "to": "review", "label": "shown with its origin",
         "citations": [at(ST, '**doc, "status": "review"')]},
    ],
    "cards": cards(
        ["Your own past choice must beat a keyword, and a keyword must beat a guess by the AI.",
         "It runs twice: for a new PDF here, and for saved expenses in suggest_categories() in expenses.py."],
        ["A new handler goes in _read_bank() in statements.py and in suggest_categories() in expenses.py, in the same place.",
         "It must set matched_by, or the next handler decides the row again."],
        ["The order is the priority. Moving a call changes results without any error.",
         "Card statements skip this chain: _read_card() lets the AI read every line, then applies your past choices."]),
})

poll = at(PAGE, "const timer = setInterval(load, 1000)")
page("async-read-a-pdf", "sequence", 1, "Async request-reply: read a PDF", {
    "participants": [
        {"id": "page", "type": "frontend", "label": "Statements page", "sublabel": "Client",
         "sources": [at(PAGE, "const reading = statements?.some(", "}, [reading, load])")]},
        {"id": "routes", "type": "backend", "label": "Statement routes", "sublabel": "Accepts the job",
         "sources": [at(ST, "def upload_statement(", 'return {"id": statement_id, "status": "processing"}'),
                     at(ST, "def list_statements(", "return found")]},
        {"id": "worker", "type": "backend", "label": "_process()", "sublabel": "Worker",
         "sources": [at(ST, "def _process(", '{"status": "failed", "error": error}')]},
        {"id": "ai", "type": "external", "label": "ai_provider", "sublabel": "Subject",
         "sources": [complete], "detail": "`on_text` is the callback it is given."},
        {"id": "progress", "type": "database", "label": "_progress", "sublabel": "Observer",
         "sources": [at(ST, "_progress: dict[str, dict] = {}"), at(ST, "def _start_progress(", "return report")]},
        {"id": "table", "type": "database", "label": "statements table", "sublabel": "Result store",
         "sources": [at(DB, "processing|review|imported|failed")]},
    ],
    "segments": [{"from": 165, "to": 290, "label": "Accept"}, {"from": 305, "to": 460, "label": "Work and watch"},
                 {"from": 475, "to": 590, "label": "Finish"}],
    "messages": [
        {"id": "m1", "from": "page", "to": "routes", "y": 185, "label": "POST the PDF", "variant": "emphasis",
         "citations": [at(PAGE, "await api.upload('/statements'")]},
        {"id": "m2", "from": "routes", "to": "table", "y": 215, "label": "insert, status processing",
         "citations": [at(ST, 'insert(conn, "statements", {', '"file_hash": digest')]},
        {"id": "m3", "from": "routes", "to": "worker", "y": 245, "label": "add_task", "variant": "dashed",
         "citations": [at(ST, "jobs.add_task(_process")]},
        {"id": "m4", "from": "routes", "to": "page", "y": 275, "label": "202 and the id", "variant": "return",
         "citations": [at(ST, '@router.post("", status_code=202)')]},
        {"id": "m5", "from": "worker", "to": "ai", "y": 325, "label": "text and a callback",
         "citations": [at(ST, "doc, lines = statement_ai.read_card(", span=1),
                       at(ST, "decisions = statement_ai.classify_bank(", span=1)]},
        {"id": "m6", "from": "ai", "to": "progress", "y": 355, "label": "report(done, total, row)", "variant": "dashed",
         "detail": "Three callbacks in a row: `on_text`, then progress, then report.",
         "citations": [at(SAI, "reply = ai_provider.complete("), at(ST, "def report(", '"amount": row["amount"]')]},
        {"id": "m7", "from": "page", "to": "routes", "y": 385, "label": "GET, every second", "citations": [poll]},
        {"id": "m8", "from": "routes", "to": "progress", "y": 415, "label": "read",
         "citations": [at(ST, "if running := _progress.get(")]},
        {"id": "m9", "from": "routes", "to": "page", "y": 445, "label": "12 of 24 rows", "variant": "return",
         "citations": [at(ST, 'd["progress"] = {k: running[k]', span=1)]},
        {"id": "m10", "from": "ai", "to": "worker", "y": 495, "label": "all rows, or AIError", "variant": "return",
         "citations": [at(ST, "except (AIError, StatementError) as e:", "error = str(e)")]},
        {"id": "m11", "from": "worker", "to": "table", "y": 525, "label": "status review, or failed", "variant": "emphasis",
         "citations": [at(ST, '**doc, "status": "review"'), at(ST, '{"status": "failed", "error": error}')]},
        {"id": "m12", "from": "page", "to": "routes", "y": 555, "label": "last GET, polling stops",
         "citations": [at(PAGE, "if (!reading) return")]},
    ],
    "cards": cards(
        ["Reading takes up to minutes and a phone may lock its screen, so the upload must not wait.",
         "The bar counts real rows, so the AI has to report while it is still writing."],
        ["New progress detail: add the key in _start_progress(), in _public(), and in the Statement type in types.ts.",
         "A new long job can copy this shape: status row, add_task, polling."],
        ["_progress and _originals live in memory. A second backend process would not see them.",
         "A restart ends the job; migrate_schema() then marks every 'processing' row as failed."]),
})

page("state-statement-status", "lifecycle", 3, "State: a statement's life", {
    "mainPath": ["processing", "review", "imported"],
    "states": [
        {"id": "processing", "type": "active", "label": "processing", "sublabel": "The AI is reading", "step": "01",
         "sources": [at(ST, '"status": "processing", "provider": provider')]},
        {"id": "review", "type": "waiting", "label": "review", "sublabel": "Waits for the owner", "step": "02",
         "sources": [at(ST, '**doc, "status": "review"')]},
        {"id": "imported", "type": "success", "label": "imported", "sublabel": "Counted in the books", "step": "03",
         "sources": [at(ST, "UPDATE statements SET status='imported'")]},
        {"id": "failed", "type": "failure", "label": "failed", "sublabel": "Shows the reason",
         "sources": [at(ST, '{"status": "failed", "error": error}')]},
        {"id": "deleted", "type": "neutral", "label": "(deleted)", "sublabel": "Row removed",
         "sources": [at(ST, 'conn.execute("DELETE FROM statements WHERE id=?"')]},
    ],
    "transitions": [
        {"id": "t1", "from": "processing", "to": "review", "label": "rows read",
         "citations": [at(ST, '**doc, "status": "review"')]},
        {"id": "t2", "from": "review", "to": "imported", "label": "import, only once",
         "detail": "`status='review'` in the WHERE clause makes a double click import once.",
         "citations": [at(ST, "UPDATE statements SET status='imported'")]},
        {"id": "t3", "from": "processing", "to": "failed", "label": "error or restart", "variant": "security",
         "citations": [at(ST, '{"status": "failed", "error": error}'), at(DB, "UPDATE statements SET status='failed'", span=2)]},
        {"id": "t4", "from": "failed", "to": "deleted", "label": "delete, or same PDF again",
         "citations": [at(ST, "DELETE FROM statements WHERE file_hash=? AND status='failed'")]},
        {"id": "t5", "from": "review", "to": "deleted", "label": "delete",
         "citations": [at(ST, "def delete_statement(", 'return {"ok": True}')]},
        {"id": "t6", "from": "imported", "to": "deleted", "label": "delete, with its rows",
         "citations": [at(ST, "def delete_statement(", 'return {"ok": True}')]},
    ],
    "cards": cards(
        ["Rows read by an AI must never reach the books before the owner has checked them.",
         "Two clicks or two tabs must not count the same statement twice."],
        ["Add the word to the comment in db.py, guard each move with WHERE status=..., and handle it in statements/page.tsx.",
         "Check the duplicate search in _process(): it only looks at 'review' and 'imported'."],
        ["There are no state classes. The guards are in SQL and if statements, so search for status before you change it.",
         "A statement in 'processing' cannot be deleted: the answer is 409."]),
})

page("command-chat-tools", "sequence", 1, "Command: let an AI act, with undo", {
    "participants": [
        {"id": "invoker", "type": "backend", "label": "_run_turn()", "sublabel": "Invoker: at most 6 rounds",
         "sources": [at(CHAT, "async def _run_turn(", 'yield {"type": "done"')]},
        {"id": "model", "type": "external", "label": "Local model", "sublabel": "Client: writes the command",
         "sources": [at(CHAT, 'client.stream("POST"')]},
        {"id": "receiver", "type": "backend", "label": "tools.py", "sublabel": "One function per command",
         "sources": [at(TOOLS, "async def call(", "_turn.reset(token)")]},
        {"id": "log", "type": "database", "label": "record()", "sublabel": "Rows before and after",
         "sources": [at(CHG, "def record(", 'return result | {"change_id"')]},
    ],
    "messages": [
        {"id": "c1", "from": "invoker", "to": "model", "y": 185, "label": "messages, page and tool list",
         "detail": "The list comes from the decorated functions, the same ones an MCP client gets.",
         "citations": [at(CHAT, '"tools": tool_list')]},
        {"id": "c2", "from": "model", "to": "invoker", "y": 215, "label": "command: name, arguments", "variant": "return",
         "detail": "It arrives in pieces; `calls` joins them.",
         "citations": [at(CHAT, "call = calls.setdefault(", 'call["function"][key] +=')]},
        {"id": "c3", "from": "invoker", "to": "receiver", "y": 245, "label": "tools.call(name, args)", "variant": "emphasis",
         "citations": [at(CHAT, "result = await _use_tool(")]},
        {"id": "c4", "from": "receiver", "to": "log", "y": 275, "label": "run in one transaction",
         "citations": [at(TOOLS, "writes = _tool(", "destructiveHint=False)")]},
        {"id": "c5", "from": "log", "to": "receiver", "y": 305, "label": "change id, or waits for a yes", "variant": "return",
         "citations": [at(CHG, "wait = turn is not None")]},
        {"id": "c6", "from": "receiver", "to": "invoker", "y": 335, "label": "ok or error, as data", "variant": "return",
         "citations": [at(TOOLS, "except HTTPException as e:", '"error": str(e.detail)}')]},
        {"id": "c7", "from": "invoker", "to": "model", "y": 365, "label": "result as a tool message",
         "citations": [at(CHAT, 'messages.append({"role": "tool"', span=1)]},
        {"id": "c8", "from": "model", "to": "invoker", "y": 395, "label": "answer, no more commands", "variant": "return",
         "citations": [at(CHAT, "if not tool_calls:", "break")]},
    ],
    "cards": cards(
        ["A language model can only write text. Name and arguments as data let code decide what really runs.",
         "The chat and Claude Code (over /mcp) use the same list."],
        ["Add a function to tools.py with @reads or @writes. Its name, text and types are what the model sees.",
         "Raise HTTPException for a problem the model can repair. Undo needs no extra code."],
        ["A new table that a tool may change must be added to TRACKED in changes.py, or Undo misses it.",
         "The question above 10 rows exists only in the chat. An MCP client asks for permission itself.",
         "The turn is a task of its own in chat_stream(). It ends on the Mac also when the phone is gone, so never tie it to the response."]),
})

page("unit-of-work-save", "class", 1, "Unit of Work: all or nothing", {
    "types": [
        {"id": "importer", "label": "Client: import_statement()", "kind": "class", "sublabel": "Many rows, one block",
         "sources": [at(ST, "def import_statement(", '"rows_json": json.dumps(rows, ensure_ascii=False)})')]},
        {"id": "tool", "label": "Client: record()", "kind": "class", "sublabel": "One block per AI command",
         "sources": [at(CHG, "def record(", 'return result | {"change_id"')]},
        {"id": "uow", "label": "Unit of Work: get_db()", "kind": "class", "sublabel": "Commit or roll back",
         "methods": [m("__enter__", "", "conn"), m("__exit__", "error?", "commit or rollback")],
         "sources": [at(DB, "def get_db(", "conn.close()")],
         "detail": "`get_db` is a generator used with 'with'; an exception inside the block rolls back."},
        {"id": "helpers", "label": "Helpers: insert(), update()", "kind": "class", "sublabel": "SQL from a dict",
         "methods": [m("insert", "conn, table, data", "dict"), m("update", "conn, table, id, data", "Row or None")],
         "sources": [at(DB, "def insert(", "return data"), at(DB, "def update(", ").fetchone()")]},
    ],
    "relationships": [
        {"id": "u1", "from": "importer", "to": "uow", "kind": "dependency", "label": "opens one block",
         "citations": [at(ST, "def import_statement(", "with get_db() as conn:")]},
        {"id": "u2", "from": "tool", "to": "uow", "kind": "dependency", "label": "opens one block",
         "citations": [at(CHG, "def record(", "with one_transaction() as conn:")]},
        {"id": "u3", "from": "importer", "to": "helpers", "kind": "dependency", "label": "writes with its conn",
         "citations": [at(ST, 'insert(conn, "transfers"')]},
    ],
    "cards": cards(
        ["One bad row must stop the whole import, or the books would hold half a statement."],
        ["Put every write that belongs together inside one 'with get_db() as conn'.",
         "Pass conn to helpers. Never open a second block inside the first."],
        ["Catching an exception inside the block commits what came before it.",
         "Raising HTTPException inside the block also rolls back. The import relies on that."]),
})


def use(id, row, col, kind, icon, label, tag, sublabel, sources, child=None, child_kind=None):
    node = {"id": id, "type": kind, "icon": icon, "label": label, "sublabel": f"{tag}: {sublabel}", "row": row, "col": col,
            "sources": sources}
    if child:
        node["drilldowns"] = [{"href": f"{child}.html", "label": f"{tag}: open the roles", "diagram_type": child_kind}]
    return node


page("pipeline-find-subscriptions", "workflow", 2, "Pipeline: find subscriptions", {
    "lanes": [{"id": "read", "label": "Search, writes nothing"}, {"id": "owner", "label": "The owner"}, {"id": "write", "label": "Save and follow"}],
    "mainPath": ["charges", "payee", "find", "tick", "confirm", "history"],
    "nodes": [
        {"id": "charges", "lane": "read", "col": 0, "type": "database", "icon": "database", "label": "untagged charges",
         "sublabel": "Expenses, older card SMS", "sources": [at(SUB, "def _charges(", "return sorted("), at(SUB, 'if e["subscription_id"] is None', "payees[expense_key(e)]")],
         "detail": "Card purchases from before the first statement count here too. Fees and refunds do not."},
        {"id": "payee", "lane": "read", "col": 1, "type": "backend", "icon": "filter", "label": "expense_key()",
         "sublabel": "Step 1: one payee", "sources": [at(PAY, "def expense_key(", "return payee_key(")],
         "detail": "`expense_key` is the same key the remembered choices use."},
        {"id": "find", "lane": "read", "col": 2, "type": "backend", "icon": "clock", "label": "recurring.find()",
         "sublabel": "Step 2: rhythm, price", "sources": [at(REC, "def find(", "return found if")],
         "detail": "`find` looks at dates and prices only. No AI, no database. A first charge in the category Subscriptions is listed as too new to tell."},
        {"id": "tick", "lane": "owner", "col": 3, "type": "frontend", "icon": "eye", "label": "Possible subscriptions",
         "sublabel": "Gate: you tick them", "sources": [at(FINDER, "'/subscriptions/candidates/apply'")]},
        {"id": "confirm", "lane": "write", "col": 4, "type": "backend", "icon": "bookmark", "label": "confirm_subscriptions()",
         "sublabel": "Step 3: tag, all or none", "sources": [at(SUB, "def confirm_subscriptions(", '"expenses": tagged}')],
         "detail": "`confirm_subscriptions` searches again first. A changed list is refused with 409. `_take_charges_along` moves the charges to the category of the subscription, except those you put elsewhere."},
        {"id": "import", "lane": "write", "col": 3, "type": "backend", "icon": "doc", "label": "matching_subscription()",
         "sublabel": "Next PDF or SMS tags itself", "sources": [at(SUB, "def matching_subscription(", "return min(fits)"), at(SUB, "def category_of(", "return found and")],
         "detail": "`category_of` gives the next charge the category of its subscription."},
        {"id": "history", "lane": "write", "col": 5, "type": "backend", "icon": "flag", "label": "recurring.history()",
         "sublabel": "Result: paid, missed", "sources": [at(REC, "def history(", '"missed": missed')],
         "detail": "`history` calls a date missed only when a statement covers it."},
    ],
    "edges": [
        {"id": "s1", "from": "charges", "to": "payee", "label": "purchases", "variant": "emphasis", "citations": [at(SUB, "payees[expense_key(e)].append(e)")]},
        {"id": "s2", "from": "payee", "to": "find", "label": "per payee", "variant": "emphasis", "citations": [at(SUB, "repeated = recurring.find(expenses)")]},
        {"id": "s3", "from": "find", "to": "tick", "label": "candidates", "variant": "emphasis", "citations": [at(SUB, "def find_subscriptions(", "return _candidates(conn, ")]},
        {"id": "s4", "from": "tick", "to": "confirm", "label": "ticked ones", "variant": "emphasis", "citations": [at(FINDER, "'/subscriptions/candidates/apply'")]},
        {"id": "s5", "from": "confirm", "to": "history", "label": "tagged", "variant": "emphasis", "citations": [at(SUB, "recurring.history(")]},
    ],
    "cards": cards(
        ["A guess about money must not change the books, so searching and saving are two requests.",
         "Dates and prices can be tested exactly; an AI answer cannot."],
        ["Another rhythm, such as every three months: MONTHS, TOLERANCE and LONGEST_GAP in recurring.py, then every place that names billing_cycle: subscriptions.py, dashboard.py, subscriptions/page.tsx, MonthPanels.tsx and Cycle in tools.py.",
         "Another reason to leave a charge out: _candidates() in subscriptions.py."],
        ["A payee whose name changes on the statement gets a new key and looks like a new subscription.",
         "A card file without a total does not count as covered, so its months say 'no statement'."]),
})

page("pipeline-card-messages", "workflow", 2, "Pipeline: card SMS into the books", {
    "lanes": [{"id": "mac", "label": "Reader on the Mac"}, {"id": "app", "label": "The app"}, {"id": "books", "label": "Your books"},
              {"id": "EX", "label": "Left out or stopped", "variant": "exception"}],
    "mainPath": ["start", "sender", "filter", "new", "category", "expense"],
    "nodes": [
        {"id": "start", "lane": "app", "col": 0, "type": "backend", "icon": "clock", "label": "keep_reading()",
         "sublabel": "At start, then every 5 min", "sources": [at(RCR, "def keep_reading(", "time.sleep(EVERY)")],
         "detail": "Nothing runs while the app is off. Each read takes all messages again."},
        {"id": "sender", "lane": "mac", "col": 1, "type": "backend", "icon": "mail", "label": "Read one sender",
         "sublabel": "BANGKOKBANK, old and new", "sources": [at(READER, 'let query = """', "WHERE h.id LIKE")],
         "detail": "Opens the database of Messages read-only and asks for this sender alone."},
        {"id": "filter", "lane": "mac", "col": 2, "type": "backend", "icon": "filter", "label": "Keep card purchases",
         "sublabel": "Nothing else leaves", "sources": [at(READER, "let purchase = try!")]},
        {"id": "new", "lane": "app", "col": 3, "type": "backend", "icon": "search", "label": "New to the books?",
         "sublabel": "Each SMS counts once", "sources": [at(RCR, 'if found["date"] < start', "continue"), at(CM, "def parse(", "return found")]},
        {"id": "category", "lane": "app", "col": 4, "type": "backend", "icon": "brain", "label": "Find the category",
         "sublabel": "Last choice, then rules", "sources": [at(RCR, "apply_remembered(conn, [row]", "fallback_category(conn)")]},
        {"id": "bill", "lane": "books", "col": 3, "type": "external", "icon": "calendar", "label": "Card bill imported",
         "sublabel": "Once a month", "sources": [at(ST, 'messages = card_messages.on_bill(conn, rows) if')]},
        {"id": "match", "lane": "books", "col": 4, "type": "backend", "icon": "sync", "label": "on_bill()",
         "sublabel": "Same price, 3 days apart", "sources": [at(CM, "def on_bill(", "waiting.remove(")],
         "detail": "The first part of an installment matches the full price. The category goes along."},
        {"id": "expense", "lane": "books", "col": 5, "type": "database", "icon": "database", "label": "Card expense",
         "sublabel": "Counted once", "sources": [at(RCR, 'insert(conn, "expenses", found')]},
        {"id": "denied", "lane": "EX", "col": 1, "type": "security", "icon": "lock", "label": "Messages closed",
         "sublabel": "Full Disk Access is off", "sources": [at(READER, "if file < 0 {")],
         "drilldowns": [{"href": "connect-imessage.html", "label": "Connect with a click", "diagram_type": "workflow"}]},
        {"id": "private", "lane": "EX", "col": 2, "type": "security", "icon": "stop", "label": "Codes, balances",
         "sublabel": "Dropped on the Mac", "sources": [at(READER, "if let match = purchase", span=2)]},
        {"id": "known", "lane": "EX", "col": 3, "type": "security", "icon": "stop", "label": "Kept apart",
         "sublabel": "Before the first statement", "sources": [at(RCR, 'if found["date"] < start', "continue")],
         "detail": "Not in the monthly totals. The Credit card page and the search for subscriptions use them."},
        {"id": "page", "lane": "app", "col": 5, "type": "frontend", "icon": "calendar", "label": "Credit card page",
         "sublabel": "What to pay on the 19th", "sources": [at("backend/routers/card.py", "def get_card(", '"unread_messages"')],
         "detail": "One round closes on the 18th. The bill takes the place of the SMS when it is imported."},
    ],
    "edges": [
        {"id": "c0", "from": "start", "to": "sender", "label": "opens it", "variant": "emphasis", "citations": [at(CR, '_run("open", "-g"')]},
        {"id": "c1", "from": "sender", "to": "filter", "label": "all its SMS", "variant": "emphasis", "citations": [at(READER, "while sqlite3_step(rows)")]},
        {"id": "c2", "from": "filter", "to": "new", "label": "on this Mac only", "variant": "emphasis", "citations": [at(CR, "return json.loads(out.read_text())")]},
        {"id": "c4", "from": "new", "to": "category", "label": "new", "variant": "emphasis", "citations": [at(RCR, 'insert(conn, "card_messages", seen)')]},
        {"id": "c5", "from": "category", "to": "expense", "label": "save", "variant": "emphasis", "citations": [at(RCR, 'insert(conn, "expenses", found')]},
        {"id": "c6", "from": "bill", "to": "match", "label": "its lines", "citations": [at(ST, 'messages = card_messages.on_bill(conn, rows) if')]},
        {"id": "c7", "from": "match", "to": "expense", "label": "bill replaces SMS", "citations": [at(ST, 'conn.execute("UPDATE card_messages SET statement_id')]},
        {"id": "c12", "from": "expense", "to": "page", "label": "by round", "citations": [at("backend/routers/card.py", 'if e["on_card"]), *older]')]},
        {"id": "c8", "from": "sender", "to": "denied", "label": "no right", "role": "error", "variant": "security", "citations": [at(READER, "if file < 0 {")]},
        {"id": "c9", "from": "filter", "to": "private", "label": "not a purchase", "role": "error", "variant": "security", "citations": [at(READER, "if let match = purchase", span=2)]},
        {"id": "c11", "from": "new", "to": "known", "label": "too old", "role": "error", "variant": "security", "citations": [at(RCR, 'if found["date"] < start', "continue")]},
    ],
    "cards": cards(
        ["Card purchases show up weeks before the bill does.",
         "The reader is a program of its own, so the app itself never gets the right to open Messages."],
        ["Another bank: the sender and the pattern in read_card_messages.swift, then PURCHASE in card_messages.py. macOS then wants the switch turned on again.",
         "How often it reads: EVERY in routers/card_reader.py."],
        ["A refund or a cancelled purchase has another text. It has not been seen yet and is left out.",
         "A card message in a form the app does not know is counted, and the page says so.",
         "The master wallet does not change: the card is paid later, from the bank account."]),
})

page("connect-imessage", "workflow", 2, "Gate: connect iMessage with a click", {
    "lanes": [{"id": "you", "label": "You"}, {"id": "app", "label": "The app"}, {"id": "mac", "label": "Reader on the Mac"},
              {"id": "EX", "label": "What the page says when stuck", "variant": "exception"}],
    "mainPath": ["click", "prepare", "try", "switch", "again", "read", "connected"],
    "nodes": [
        {"id": "click", "lane": "you", "col": 0, "type": "frontend", "icon": "mobile", "label": "Connect iMessage",
         "sublabel": "On the Statements page", "sources": [at(CARD, "'Connect iMessage'}")]},
        {"id": "prepare", "lane": "app", "col": 0, "type": "backend", "icon": "tool", "label": "connect()",
         "sublabel": "Builds the reader", "sources": [at(RCR, "def connect(", "return now"), at(CR, "def build(", "BUILT_FROM.write_bytes(")],
         "detail": "Built again only when its source changed. Another website that presses the button gets 403."},
        {"id": "try", "lane": "mac", "col": 1, "type": "backend", "icon": "key", "label": "Try to open Messages",
         "sublabel": "macOS refuses at first", "sources": [at(READER, "let file = open(messages", "if file < 0")]},
        {"id": "switch", "lane": "you", "col": 2, "type": "external", "icon": "lock", "label": "Turn on the switch",
         "sublabel": "On the Mac, only by you", "sources": [at(CR, "def ask_for_access(", "check=False")],
         "detail": "`ask_for_access` opens System Settings and Finder. macOS lets no program turn the switch on."},
        {"id": "again", "lane": "app", "col": 3, "type": "backend", "icon": "sync", "label": "Notice it by itself",
         "sublabel": "Tries every 4 seconds", "sources": [at(CARD, "if (reader?.state !== 'no_access'", "}, 4000)")]},
        {"id": "read", "lane": "mac", "col": 4, "type": "backend", "icon": "mail", "label": "Read all card SMS",
         "sublabel": "Old ones too", "sources": [at(READER, 'let query = """', "WHERE h.id LIKE")],
         "drilldowns": [{"href": "pipeline-card-messages.html", "label": "How each SMS gets into the books", "diagram_type": "workflow"}]},
        {"id": "connected", "lane": "you", "col": 5, "type": "frontend", "icon": "success", "label": "Connected",
         "sublabel": "Last read, and how many", "sources": [at(CARD, "✓ Connected.")]},
        {"id": "start", "lane": "app", "col": 5, "type": "backend", "icon": "clock", "label": "While the app runs",
         "sublabel": "At start, then every 5 min", "sources": [at(RCR, "def keep_reading(", "time.sleep(EVERY)")]},
        {"id": "unfinished", "lane": "EX", "col": 1, "type": "security", "icon": "waiting", "label": "One step is left",
         "sublabel": "From an iPhone: go to the Mac", "sources": [at(CARD, "One step is left, on the Mac")]},
        {"id": "nochat", "lane": "EX", "col": 4, "type": "security", "icon": "mail", "label": "No BANGKOKBANK SMS",
         "sublabel": "Shows how to get them", "sources": [at(CARD, "There is no SMS from BANGKOKBANK")]},
    ],
    "edges": [
        {"id": "p1", "from": "click", "to": "prepare", "label": "click", "variant": "emphasis", "citations": [at(CARD, "const connect = ")]},
        {"id": "p2", "from": "prepare", "to": "try", "label": "start it", "variant": "emphasis", "citations": [at(CR, '_run("open", "-g"')]},
        {"id": "p3", "from": "try", "to": "switch", "label": "open Settings", "variant": "emphasis", "citations": [at(RCR, 'if now["state"] == "no_access":', span=1)]},
        {"id": "p4", "from": "switch", "to": "again", "label": "turned on", "variant": "emphasis", "citations": [at(CARD, "if (reader?.state !== 'no_access'", "}, 4000)")]},
        {"id": "p5", "from": "again", "to": "read", "label": "allowed", "variant": "emphasis", "citations": [at(RCR, "found = card_reader.read()")]},
        {"id": "p6", "from": "read", "to": "connected", "label": "purchases added", "variant": "emphasis", "citations": [at(RCR, '"added": add_purchases(conn, text)')]},
        {"id": "p7", "from": "start", "to": "read", "label": "read again", "citations": [at(RCR, "def keep_reading(", "time.sleep(EVERY)")]},
        {"id": "p8", "from": "try", "to": "unfinished", "label": "not yet", "role": "error", "variant": "security", "citations": [at(READER, "if file < 0 {")]},
        {"id": "p9", "from": "read", "to": "nochat", "label": "none found", "role": "error", "variant": "security", "citations": [at(READER, 'finish(total == 0 ?')]},
    ],
    "cards": cards(
        ["Full Disk Access is a decision of the owner. The app can only show the switch and wait.",
         "Only this small program gets the right, not the app, a terminal or an AI."],
        ["The words on the page: CardMessages.tsx.",
         "What macOS is asked to open: ask_for_access() in card_reader.py."],
        ["A change to read_card_messages.swift builds it again, and macOS then wants the switch turned off and on.",
         "Disconnect stops the reading and keeps the expenses. The switch in System Settings stays until you turn it off.",
         "macOS 27.3 can limit some apps to chosen folders. If the Mac offers it, choose only Messages."]),
})

page("index", "architecture", 1, "Expense app: its design patterns", {
    "layout": {"mode": "grid"},
    "components": [
        use("proxy", 1, 0, "frontend", "globe", "One address everywhere", "Proxy", "next.config.ts", [at(NEXT, "rewrites: async", "],")]),
        use("root", 1, 1, "backend", "server", "Wire the backend", "Composition root", "main.py", [at(MAIN, "app = FastAPI(", "app.include_router(")]),
        use("command", 0, 1, "backend", "bot", "Let an AI act", "Command", "tools.py", [at(TOOLS, "async def call(", "_turn.reset(token)")], "command-chat-tools", "sequence"),
        use("slips", 2, 1, "backend", "mobile", "Read photos of slips", "Adapter", "slips.py", [at(SLIPS, "def recognize(", "return json.loads("), at(SLIPS, "def parse(")]),
        use("uow", 0, 2, "database", "database", "Save all or nothing", "Unit of Work", "db.py", [at(DB, "def get_db(", "conn.close()")], "unit-of-work-save", "class"),
        use("async", 1, 2, "backend", "clock", "Read PDFs in background", "Async + Observer", "statements.py", [at(ST, "jobs.add_task(_process"), at(ST, "def _start_progress(", "return report")], "async-read-a-pdf", "sequence"),
        use("subs", 0, 3, "backend", "bookmark", "Find subscriptions", "Pipeline", "recurring.py", [at(REC, "def find(", "return found if"), at(SUB, "def _candidates(", "return sorted(found")], "pipeline-find-subscriptions", "workflow"),
        use("state", 1, 3, "database", "flag", "Follow a statement", "State", "statements table", [at(DB, "processing|review|imported|failed")], "state-statement-status", "lifecycle"),
        use("chain", 2, 2, "backend", "filter", "Decide what a row is", "Chain", "_read_bank()", [at(ST, "def _read_bank(", "return doc, rows")], "chain-decide-each-row", "workflow"),
        use("sms", 2, 0, "external", "mail", "Read card SMS", "Pipeline", "read_card_messages.swift", [at(READER, 'let query = """', "WHERE h.id LIKE")], "pipeline-card-messages", "workflow"),
        use("strategy", 2, 3, "external", "ai", "Choose the AI", "Strategy + Adapter", "ai_provider.py", [complete], "strategy-choose-the-ai", "class"),
    ],
    "connections": [
        {"id": "o2", "from": "proxy", "to": "root", "label": "forwards", "variant": "emphasis", "citations": [at(NEXT, "source: '/api/:path*'")]},
        {"id": "o3", "from": "root", "to": "command", "label": "chat message", "citations": [at(MAIN, "for module in (wallets", "app.include_router(")]},
        {"id": "o4", "from": "root", "to": "async", "label": "PDF", "variant": "emphasis", "citations": [at(MAIN, "for module in (wallets", "app.include_router(")]},
        {"id": "o12", "from": "root", "to": "slips", "label": "photo", "citations": [at(EXP, "slips.parse(slips.recognize(raw))")]},
        {"id": "o13", "from": "sms", "to": "root", "label": "purchases", "citations": [at(CR, "return json.loads(out.read_text())")]},
        {"id": "o5", "from": "async", "to": "state", "label": "moves status", "citations": [at(ST, '**doc, "status": "review"')]},
        {"id": "o6", "from": "async", "to": "chain", "label": "bank rows", "variant": "emphasis", "citations": [at(ST, "doc, rows = _read_bank(")]},
        {"id": "o7", "from": "async", "to": "strategy", "label": "card text", "citations": [at(ST, "doc, rows = _read_card(")]},
        {"id": "o8", "from": "chain", "to": "strategy", "label": "open rows", "variant": "emphasis", "citations": [at(ST, "decisions = statement_ai.classify_bank("), at(SAI, "in ai_provider.complete(")]},
        {"id": "o9", "from": "command", "to": "uow", "label": "writes", "citations": [at(CHG, "def record(", "with one_transaction() as conn:")]},
        {"id": "o11", "from": "subs", "to": "uow", "label": "tags", "citations": [at(SUB, "def confirm_subscriptions(", "with get_db() as conn:")]},
        {"id": "o10", "from": "async", "to": "uow", "label": "writes", "citations": [at(ST, '**doc, "status": "review"')]},
    ],
    "cards": [
        {"dot": "emerald", "title": "Start here", "items": [
            "Click a box to see which code plays each role. Boxes without a page: Proxy, Composition root, Adapter.",
            "Another AI server: Choose the AI.", "A row lands in the wrong category: Decide what a row is.", "A subscription is not found: Find subscriptions.", "A slip is read wrong: the patterns at the top of slips.py.",
            "A new thing the chat can do: Let an AI act."]},
        {"dot": "amber", "title": "Looks like, but is not", "items": [
            "Repository: insert() and update() only build SQL. Every router still writes its own queries.",
            "Strategy in the chat: it always calls the local server, whatever AI you chose for statements.",
            "Facade: most pages use lib/api.ts, but the chat stream, downloads and page images only take its BASE address.",
            "State classes: only a status column with guards."]},
    ],
}, parent=False)
print("written", len(list(OUT.glob("*.json"))))
