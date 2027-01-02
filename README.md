# 💸 Expense Tracker

A **self-hosted personal finance app**. Upload the PDF statements from your bank and credit card, and
the overview shows each month: what you spent, whether the bill was paid in full, what was carried
over, what interest it cost and which installments are left. It also has monthly limits and a chat
assistant on every page that runs on your own machine via [llama.cpp](https://github.com/ggml-org/llama.cpp) or [Ollama](https://ollama.com).

Your data lives in a local SQLite file. **What leaves your computer:** when you read a statement with
Claude (the default), the text of its transactions is sent to Claude. For a card statement that includes
your printed name and address. Account and card numbers are cut to their last 4 digits first. The PDF and
its password are never sent or saved. Choose the local model on the upload form to send nothing. If you connect
Claude Code to the app's [tools](#-tools-for-claude-code-and-other-mcp-clients), what it reads through them is sent to Claude too.

What the app must do, and why, is in **[PRODUCT.md](./PRODUCT.md)**.

Currency: **THB (฿)**.

---

## ✨ Features

| Area | What you get |
|------|--------------|
| **Overview** | One month at a time, with the card round that closes in it: cash flow, what was paid by credit card, the bill and how it was paid, carried-over debt, interest, installments, pie charts of the spending by category and by mobile banking or credit card, spending by type and by day against the month before, and where the salary went |
| **Statements** | Upload a Krungthai account or Bangkok Bank credit card PDF, watch the rows being read, check them, then add them. Duplicates are left out |
| **Wallet** | Today's spend, the totals, daily average and charts of a month, and each wallet (*Basic Survival, Travelling, Relax, Investment*) with its categories, what was spent, and a monthly limit for the wallet, in baht or as a percent of your salary, and, if you want, for one category. The limit of the whole month is your salary. **Choose categories** on a wallet says which ones belong to it. Passing a limit shows a notice and blocks nothing |
| **Master Wallet** | What your account held before the first bank statement, plus money in, minus money out of every item in the app. It changes only when you upload a statement, or add, edit or delete an item. Card purchases are left out, because the card payment pays them |
| **Expenses** | Log spending by category; the wallet follows. `planned` / `unexpected` is an optional tag. Suggest categories for saved expenses. Add expenses from photos of payment slips, read on this Mac (not in Docker) |
| **Credit card** | What to pay on the day after the round closes, from the bill, or from the bank's SMS while there is no bill. Every round with when it was paid, its purchases, installments and possible subscriptions |
| **Card messages** | Credit card purchases from the bank's SMS, read from Messages on this Mac every 5 minutes. When the card bill is imported, its lines take their place |
| **Subscriptions** | Recurring `monthly` / `yearly` bills, found in your expenses and card purchases, with total paid, price changes and missed charges, and a line of what they cost in each month. Each has a category, which its charges follow, and a tag when the credit card pays it |
| **AI Chat** | A panel on every page. It knows what the page shows, and can change it: "move this to Transport". Every change has an **Undo**; more than 10 rows at once wait for your yes |
| **Export** | One-click CSV (expenses) and JSON (full data) |

> Looking for what's *next*? See the **[Feature Roadmap & Backlog → FEATURES.md](./FEATURES.md)**
> (insurance vault, Thai tax optimizer, multi-currency trips, portfolio tracking, and more).

---

## 🧱 Tech Stack

| Layer | Tech |
|-------|------|
| **Frontend** | Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS 3, Chart.js |
| **Backend** | FastAPI, Pydantic v2, Uvicorn, httpx |
| **Database** | SQLite (WAL mode) — zero-config, file-based |
| **AI** | llama.cpp (`run.sh`: Qwen4) or Ollama (Docker: `qwen2.5:3b`), one tool list with [FastMCP](https://gofastmcp.com), SSE streaming |
| **Orchestration** | Docker Compose |

---

## 🗺️ Architecture

```
┌──────────────┐  HTTP   ┌──────────────┐  HTTP   ┌──────────────┐
│   Frontend   │────────▶│   Backend    │────────▶│  llama.cpp   │
│  Next.js 15  │  + SSE  │   FastAPI    │         │  or Ollama   │
│ :3010 (3000) │◀────────│ :8010 (8000) │◀────────│:8012 (11434) │
└──────────────┘         └──────┬───────┘         └──────────────┘
                                │
                          ┌─────▼──────┐
                          │   SQLite   │
                          │ data/*.db  │
                          └────────────┘
```

Ports are those of `run.sh`, with Docker's in brackets.

The backend is **assembly-only** in `main.py`; page logic lives in `routers/`, and `tools.py` calls the same functions for the AI.
DB helpers build column-named SQL from dicts, so adding a column can't silently break an INSERT.
Startup runs four **idempotent** steps: `init_db → migrate_schema → migrate_json → seed_defaults`.

---

## 📁 Project Structure

```
expense/
├── docker-compose.yml        # backend + frontend + ollama (ai profile)
├── .env.example              # copy to .env and edit
├── fix_manual.md             # operational fixes (Ollama pulls, Docker networking)
├── FEATURES.md               # roadmap & nice-to-have backlog
├── data/                     # SQLite db (gitignored) — your data lives here
├── backend/
│   ├── main.py               # app assembly + CORS + startup + /api/health
│   ├── config.py             # env vars & paths
│   ├── db.py                 # connection, query helpers, schema/migration/seed
│   ├── models.py             # Pydantic request/response schemas
│   ├── tools.py              # what an AI may read and change: one list for chat and MCP
│   ├── changes.py            # what the tools changed, and undo
│   ├── statement_parser.py, statement_ai.py, ai_provider.py   # reading PDFs
│   ├── payees.py, recurring.py, rounds.py                     # payee memory, subscriptions, card rounds
│   ├── routers/              # one file per page, plus chat, changes, export
│   └── tests/                # pytest suite
└── frontend/
    └── src/
        ├── app/              # pages: overview, card, statements, expenses, wallet,
        │                     #   subscriptions, insurance
        ├── components/       # ChatPanel, ExpenseForm, StatementReview, ...
        └── lib/              # api client, types, utils, screen (what the page tells the chat)
```

---

## 🚀 Run on this Mac (needed for reading statements with Claude)

**Prerequisites:** Python 3.11+, Node 20+, and the [Claude Code](https://claude.com/claude-code) CLI, signed in.

```bash
./run.sh                    # http://localhost:3010, books in ~/.local/share/expense
```

The local model is optional: Claude can read statements without it, but the chat needs it. `run.sh` uses
[Qwen4-35B-A3B UD-IQ2_XXS](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) (24 GB on disk, about 14 GB of memory
while in use). Install llama.cpp with `brew install llama.cpp`, and put both `.gguf` files in
`~/.local/share/llm-models/Qwen4-35B-A3B-UD-IQ2_XXS`. The model loads at the first question and leaves memory after
5 idle minutes. To use an Ollama model instead:

```bash
VLLM_URL=http://localhost:11434 MODEL_NAME=gpt-oss-20b-32k:latest ./run.sh
```

To open it from your phone over [Tailscale](https://tailscale.com):

```bash
tailscale serve --bg --https=8443 http://127.0.0.1:3010     # stop with: tailscale serve --https=8443 off
```

> The app has no login. Anyone on your tailnet who can reach this Mac can see your books.
> Do not publish it with `tailscale funnel`.

### Card purchases from the bank's SMS

The Mac can read the SMS of Bangkok Bank from Messages and add each card purchase, old ones too, before the bill is out.

1. Open **Statements** and press **Connect iMessage**. It needs the Xcode command line tools (`xcode-select --install`).
2. System Settings opens on the Mac. Turn on **Expense Card Messages** under Full Disk Access. The page notices it by itself.
3. No SMS found? For the old ones, turn on Messages in iCloud on both, with the same Apple Account. On the iPhone: Settings > your name > iCloud > Messages > Use on this iPhone. On the Mac: Messages > Settings > iMessage > Enable Messages in iCloud. For the new ones, on the iPhone: Settings > Apps > Messages > Text Message Forwarding, and choose the Mac.

The reader is a small program of its own. It asks Messages for one sender and passes on only the messages that say a card was used, to the app on this Mac. The app starts it every 5 minutes, and nothing runs while the app is off. Purchases from before your first statement are not in the monthly totals: they are on the **Credit card** page and help to find subscriptions. **Disconnect** stops it; the expenses stay.

---

## 🐳 Quick Start (Docker)

The Claude CLI is not in the image, so statements are read with the local model here.

**Prerequisites:** Docker + Docker Compose.

```bash
cd expense
cp .env.example .env        # adjust if you like (model, ports)
```

**Without AI** (tracker only — the chat says that the local model is not running):

```bash
docker compose up -d
```

**With AI** (also starts Ollama and auto-pulls the model on first run):

```bash
docker compose --profile ai up -d
```

Then open:

| Service | URL |
|---------|-----|
| Frontend | http://localhost:3000 |
| Backend API | http://localhost:8000 |
| API docs (Swagger) | http://localhost:8000/docs |
| Health check | http://localhost:8000/api/health |

> Your books are in `./data`. The backend runs as user 1000, so on Linux that folder must be writable for it: `sudo chown 1000 data`.

> First AI start downloads the model (~2 GB for the default `qwen2.5:3b`) — give it a minute.

---

## 🛠️ Local Development

### Backend

```bash
cd backend
pip install -r requirements-dev.txt        # app deps + pytest
DATA_DIR=../data uvicorn main:app --reload --port 8000
```

> `DATA_DIR` is required locally — the default (`/app/data`) is the Docker path and isn't
> writable on your host. For AI chat, run Ollama natively and set
> `VLLM_URL=http://localhost:11434`.

### Frontend

```bash
cd frontend
npm install
npm run dev                                 # http://localhost:3000
```

> The browser only talks to the frontend, which passes `/api` on to `http://127.0.0.1:8000`. Set
> `BACKEND_URL` (when building or running `npm run dev`) if your backend runs elsewhere.

---

## ⚙️ Configuration

Set via `.env` (Docker) or your shell (local). All are optional with sane defaults.

| Variable | Default | Description |
|----------|---------|-------------|
| `MODEL_NAME` | `qwen2.5:3b` (`run.sh`: Qwen4) | Local model for chat (must support tool calling) |
| `CHAT_THINK` | `true` | Stream the model's reasoning to the UI (thinking-capable models only) |
| `VLLM_URL` | `http://ollama:11434` (`run.sh`: its own llama.cpp) | Any server with an OpenAI-style API (use `http://host.docker.internal:11434` for native Ollama) |
| `DATA_DIR` | `/app/data` | Where the SQLite file lives (set `./data` for local dev) |
| `OLLAMA_MODELS_DIR` | `~/.ollama` | Host dir for Ollama model storage |
| `BACKEND_URL` | `http://127.0.0.1:8000` | Where the frontend passes `/api` on to. Read at build time |
| `AI_PROVIDER` | `claude` (Docker: `local`) | Default reader for statements: `claude` or `local` |
| `CLAUDE_MODEL` | `sonnet` | Model the Claude CLI uses |
| `CLAUDE_BIN` | `claude` | Path to the Claude CLI |
| `CATEGORIZE_MODEL` | same as `MODEL_NAME` | Local model that reads statements |
| `CARD_CUTOFF_DAY` | `18` | Day the credit card closes. A round runs from the next day to this day |
| `CORS_ORIGINS` | `http://localhost:3000` | Other web addresses allowed to call the API directly |

**CPU-friendly model options** (all support tool calling):
`qwen2.5:3b` (2 GB, fastest) · `llama3.2:3b` (2 GB) · `qwen2.5:7b` (5 GB, higher quality).

---

## 🗃️ Data Model

| Table | Purpose |
|-------|---------|
| `wallets` | Budget envelopes — `name, budget, budget_percent` (of the salary, takes the place of `budget`), `color, icon` |
| `categories` | `name, wallet_id, spend_type, budget` (an optional monthly limit) |
| `expenses` | `date, amount, description, category_id, wallet_id, type` (`planned` / `unexpected` / empty), `subscription_id`, `slip_ref`, `card_last4` (from an SMS) |
| `older_card_purchases` | Card purchases from an SMS dated before the first statement: `card_last4, date, amount, description, subscription_id` |
| `subscriptions` | `name, amount, billing_day, billing_cycle, renewal_date, category_id, active` |
| `income` | Money in: `date, amount, description, source, statement_id, for_month` (the month a salary counts for) |
| `transfers` | Money that moved but was not spent: `purpose` is `own_account` / `card_payment` / `savings` / `investment` |
| `statements` | Each uploaded statement: period, bill totals, check result and the rows read |
| `payee_rules` | What you answered for a payee last time |
| `installment_labels` | Product names you gave to installments |
| `changes` | What an AI tool changed: the rows before and after, for Undo |
| `chat_sessions` | Conversation list for the AI history sidebar |
| `chat_messages` | Per-session turns + tool actions, with token estimates for compaction |

**Clickable map of the code:** open `.archify/map/index.html` in a browser and click a box to see which code plays each
part. After changing code, run `./.archify/update.sh` to redraw it. It needs the archify skill for Claude Code and Node.

---

## 🔌 API Reference

Base path: `/api`. Full interactive docs at `/docs`.

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/health` | Status + active model |
| `GET/POST` | `/wallets` · `PUT/DELETE /wallets/{id}` | Manage wallets |
| `PUT` | `/wallets/{id}/categories` | Say which categories are in a wallet |
| `GET/POST` | `/categories` · `PUT/DELETE /categories/{id}` | Manage categories |
| `GET` | `/expenses?month=YYYY-MM&wallet_id=` | List expenses (filterable) |
| `POST` | `/expenses` · `PUT/DELETE /expenses/{id}` | Manage expenses |
| `POST` | `/expenses/slip` | Read a photo of a payment slip; saves nothing |
| `GET` | `/card?round=YYYY-MM` | One card round: to pay, paid, purchases; and the list of all rounds |
| `GET` `DELETE` | `/card-reader` | What the reader of the bank's SMS found last; stop it |
| `POST` | `/card-reader/connect` `/check` | Turn the reader on; read the SMS now |
| `POST` | `/expenses/suggestions` · `/expenses/suggestions/apply` | Suggest categories for saved expenses; save the reviewed ones |
| `GET/POST` | `/subscriptions` · `PUT/DELETE /subscriptions/{id}` | Manage subscriptions |
| `GET` | `/subscriptions/candidates` · `POST /subscriptions/candidates/apply` | Find recurring charges; save the confirmed ones |
| `GET` | `/master-wallet` | The amount before the first bank statement, plus money in, minus money out of all items |
| `GET` | `/overview?round=YYYY-MM` | One month: bank and cash by the calendar, the credit card by the round that closes in it. `PUT /overview/installments` names a product |
| `GET/POST` | `/statements` · `GET/DELETE /statements/{id}` | Upload (multipart), list, read, delete |
| `POST` | `/statements/{id}/import` | Add the reviewed rows |
| `GET` | `/statements/providers` | AI readers and whether they are available |
| `GET` | `/dashboard?month=YYYY-MM` | Aggregated monthly stats + chart data |
| `GET` | `/export/expenses.csv` · `/export/data.json` | Export |
| `POST` | `/chat` · `/chat/stream` | Chat (JSON / SSE streaming) |
| `GET/POST` | `/chat/sessions` · `DELETE /chat/sessions/{id}` | Conversation management |
| `GET` | `/chat/sessions/{id}/messages` | Load a conversation |
| `POST` | `/changes/{id}/undo` | Undo what a tool changed |
| `POST` | `/changes/pending/{id}/apply` · `/decline` | Answer a change of more than 10 rows |

---

## 🤖 AI Assistant

The chat runs against a **local** model with tool calling. With each message it gets today's date, your wallets and
categories, and what the open page shows: its title, filters and at most 60 rows, plus the count and total of all.

| Page | Reads | Changes |
|------|-------|---------|
| Overview | `round_summary` | |
| Credit card | `card_round` | |
| Statements | `list_statements` | |
| Expenses | `find_expenses` | `add_expense`, `edit_expense`, `set_category`, `set_payee_category`, `mark_as_transfer`, `mark_as_expense` |
| Income and transfers | `list_income_and_transfers` | `add_income`, `edit_income` |
| Wallet | `budget_status` | `set_limit`, `set_total_budget`, `add_category`, `rename_category` |
| Subscriptions | `list_subscriptions` | `add_subscription`, `edit_subscription`, `tag_subscription_charge` |
| Insurance | `list_insurance` | `add_insurance_policy`, `log_insurance_claim` |
| All | | `undo_change` |

Not tools, on purpose: deleting, uploading and importing statements, and the original PDF pages. To add a tool, write a
function in `backend/tools.py` with `@reads` or `@writes`; Undo works without extra code.

### 🔗 Tools for Claude Code and other MCP clients

The same tools are at `http://127.0.0.1:8010/mcp` while `run.sh` runs, for programs on this Mac only (not over Tailscale):

```bash
claude mcp add --transport http expense http://127.0.0.1:8010/mcp
```

> What Claude Code reads through these tools (expenses, income, policies) is sent to Anthropic, like anything else in its chat.
> The 10-row question exists only in the app's chat. Here Claude Code asks for permission itself. Undo works for both.

**Notable behavior**

- **Streaming** — reply tokens *and* model reasoning stream live over SSE.
- **Multi-session** — conversations are titled from the first message and listed in a sidebar.
- **Context compaction** — once history passes a token threshold, older turns are folded into a
  rolling summary so long chats stay cheap and in-context.
- **Graceful degradation** — if the model cannot reason, the turn retries without it;
  if the model server is down, you get a clear hint instead of a crash.

Answers follow the user's language and use THB.

---

## 🌱 Default Seed Data

On first run (empty DB), the app seeds four wallets and 26 categories so you start with something usable:

| Wallet | Budget | Categories |
|--------|--------|------------|
| 🏠 Basic Survival | ฿10,000 | Groceries & Convenience, Home & Rent, Utilities, Phone & Internet, Transport, Car & Fuel, Health, Insurance, Fees Interest & Tax, Parents, Family |
| ✈️ Travelling | ฿5,000 | Travel |
| ☕ Relax | ฿3,000 | Dining Out, Cafe, Food Delivery, Gifts & Events, Donations, Friends & Social, Shopping, Self-care, Fitness & Sport, Entertainment, Subscriptions, Software & Dev Tools, Gadgets, Learning |
| 📈 Investment | ฿8,000 | None: money you invest counts as a transfer, not as spending |

You can rename, add and delete all of them on the Wallet page.

---

## 🧪 Testing

```bash
cd backend
pip install -r requirements-dev.txt
pytest
```

Each test runs against a fresh, isolated, seeded SQLite DB (see `tests/conftest.py`).

---

## 💾 Data & Backups

- All data is a single SQLite file at `data/expense.db` (plus WAL/SHM files), mounted into the
  backend container via the `./data` volume.
- **Back up** by copying the `data/` directory, or use `GET /api/export/data.json` for a portable
  snapshot.
- `data/*.db` is gitignored — your finances never get committed.

---

## 🩺 Troubleshooting

See **[fix_manual.md](./fix_manual.md)** for known operational fixes, including:

- Pulling a custom GGUF model into Ollama.
- Resolving Docker `network ... not found` errors (`docker compose down --remove-orphans && up`).

Quick checks:

```bash
docker compose ps                 # backend + frontend should be Up
curl localhost:8000/api/health    # {"status":"ok", ...}
docker compose logs -f backend    # tail backend logs
```

---

## 🛣️ Roadmap

Planned and proposed features — insurance vault, Thai tax optimizer, multi-currency trip budgets,
investment/DCA tracking, credit-card rewards optimizer, and proactive LINE/Telegram alerts — are
documented in **[FEATURES.md](./FEATURES.md)**.
