"""Expense Tracker API — app assembly only. Logic lives in routers/ and db.py."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import tools
from config import CORS_ORIGINS, MODEL_NAME, VLLM_URL
from db import init_db, migrate_json, migrate_schema, seed_defaults
from routers import (
    card_messages,
    categories,
    changes,
    chat,
    dashboard,
    expenses,
    export,
    income,
    insurance,
    master_wallet,
    overview,
    statements,
    subscriptions,
    wallets,
)

app = FastAPI(title="Expense Tracker API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Startup: schema + migrations + seed (all idempotent)
init_db()
migrate_schema()
migrate_json()
seed_defaults()

for module in (wallets, categories, expenses, income, subscriptions, master_wallet,
               dashboard, chat, changes, export, insurance, statements, card_messages, overview):
    app.include_router(module.router)

# For MCP clients on this computer. It refuses other hosts and websites, and the web server does not pass it on.
app.mcp("/mcp").mount(tools.mcp)


@app.get("/api/health")
def health():
    return {"status": "ok", "model": MODEL_NAME, "ollama_url": VLLM_URL}
