"""Central config — env vars and paths in one place."""
import os
from pathlib import Path

# DATA_DIR defaults to /app/data (docker). Override for local dev: DATA_DIR=./data
DATA_DIR = Path(os.getenv("DATA_DIR", "/app/data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "expense.db"

VLLM_URL = os.getenv("VLLM_URL", "http://ollama:11434")
MODEL_NAME = os.getenv("MODEL_NAME", "qwen2.5:3b")
# Ask the model to emit its reasoning ("thinking") so the UI can stream it.
# Only thinking-capable models support this; set CHAT_THINK=false otherwise.
CHAT_THINK = os.getenv("CHAT_THINK", "true").lower() in ("1", "true", "yes")

# Statement categorization is a one-shot JSON classification, not a chat turn, so
# it can afford a much larger model than the interactive chat. Defaults to
# MODEL_NAME when unset.
CATEGORIZE_MODEL = os.getenv("CATEGORIZE_MODEL") or MODEL_NAME

# Statement reading. `claude` runs the Claude Code CLI signed in on this machine.
AI_PROVIDER = os.getenv("AI_PROVIDER", "claude")
CLAUDE_BIN = os.getenv("CLAUDE_BIN", "claude")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "sonnet")

# Reads the text of a photo with macOS. run.sh compiles it from read_slip.swift.
SLIP_READER = Path(os.getenv("SLIP_READER") or Path(__file__).parent / ".venv/read-slip")

# The bank's SMS. Empty: the real Messages of this Mac. Set it to try the reader with made-up ones.
MESSAGES_DB = os.getenv("MESSAGES_DB", "")

# The card closes on this day; a round runs from the day after it to the next one.
CARD_CUTOFF_DAY = int(os.getenv("CARD_CUTOFF_DAY", "18"))
if not 1 <= CARD_CUTOFF_DAY <= 28:
    raise ValueError("CARD_CUTOFF_DAY must be between 1 and 28")

# Other websites open in the same browser must not be able to read this API.
CORS_ORIGINS = [o for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o]
