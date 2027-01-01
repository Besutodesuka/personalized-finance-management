#!/usr/bin/env bash
# Run the app on this Mac at http://localhost:3010. Ctrl+C stops it.
# Both parts listen on this computer only; see the README for opening it over Tailscale.
set -euo pipefail
cd "$(dirname "$0")"

# Kept outside the repository, so deleting a checkout never deletes your books.
export DATA_DIR="${DATA_DIR:-$HOME/.local/share/expense}"
# Local model for the chat and the "Local model" reader: a folder in MODELS_DIR, run by llama.cpp.
# To use Ollama instead: VLLM_URL=http://localhost:11434 MODEL_NAME=gpt-oss-20b-32k:latest ./run.sh
export MODEL_NAME="${MODEL_NAME:-Qwen4-35B-A3B-UD-IQ2_XXS}"
MODELS_DIR="${MODELS_DIR:-$HOME/.local/share/llm-models}"
export BACKEND_URL=http://127.0.0.1:8010

[ -d backend/.venv ] || python3 -m venv backend/.venv
[ backend/.venv/installed -nt backend/requirements.txt ] || {
  backend/.venv/bin/pip install -q -r backend/requirements.txt && touch backend/.venv/installed; }
if command -v swiftc >/dev/null && [ ! backend/.venv/read-slip -nt backend/read_slip.swift ]; then  # reads photos of slips
  swiftc -O backend/read_slip.swift -o backend/.venv/read-slip || echo "Photos of slips cannot be read: see the error above." >&2
fi
[ -d frontend/node_modules ] || (cd frontend && npm ci)
(cd frontend && npx next build)

api= llm=
trap 'kill $api $llm 2>/dev/null' EXIT
if [ -z "${VLLM_URL:-}" ]; then
  export VLLM_URL=http://127.0.0.1:8012
  if command -v llama-server >/dev/null && [ -d "$MODELS_DIR/$MODEL_NAME" ]; then
    # The model takes about 14 GB, so it loads at the first question and leaves after 5 idle minutes.
    # Its n-gram table (11.5 GB) is read from disk. No slots and no page: they would show statement text to any website.
    # Two requests at once (32k tokens each), so the chat does not wait for a statement: 30 s instead of 96 s, for 0.8 GB more.
    llama-server --host 127.0.0.1 --port 8012 --models-dir "$MODELS_DIR" --models-max 1 --sleep-idle-seconds 300 \
      --no-slots --no-ui -c 65536 -np 2 -ngl 99 -fa on --load-mode mmap --lazy-mode on \
      -ot per_layer_token_embd=CPU --spec-type draft-mtp --spec-draft-n-max 2 &
    llm=$!
  else
    echo "No local model: install llama.cpp (brew install llama.cpp) and put $MODEL_NAME in $MODELS_DIR. Claude still works." >&2
  fi
fi

(cd backend && exec .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8010) &
api=$!
# Never serve the page on top of some other program's backend.
until curl -sf http://127.0.0.1:8010/api/health >/dev/null; do kill -0 "$api"; sleep 0.5; done
sleep 1; kill -0 "$api" 2>/dev/null || { echo "The backend did not start. Is port 8010 in use?" >&2; exit 1; }
cd frontend
npx next start -H 127.0.0.1 -p 3010
