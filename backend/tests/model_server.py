"""A small server that answers like llama.cpp and Ollama do (the OpenAI format)."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest


@pytest.fixture
def local_model(monkeypatch):
    """`replies(body)` gives (status, parts): each part is a delta to stream, or {"error": ...}.
    `sent` keeps each request."""
    import ai_provider
    from routers import chat

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _reply(self, status, text):
            self.send_response(status)
            self.end_headers()
            self.wfile.write(text.encode())

        def do_GET(self):
            self._reply(200, json.dumps({"data": [{"id": name} for name in server.models]}))

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/models/unload":
                server.unloaded.append(body["model"])
                return self._reply(200, "{}")
            if self.path != "/v1/chat/completions":
                return self._reply(404, "{}")
            server.sent.append(body)
            status, parts = server.replies(body)
            if status != 200:
                return self._reply(status, json.dumps(parts))
            if not body.get("stream"):
                return self._reply(200, json.dumps({"choices": [{"message": parts[0]}]}))
            self._reply(200, "")
            try:
                for part in parts:
                    event = part if "error" in part else {"choices": [{"index": 0, "delta": part}]}
                    self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
                    self.wfile.flush()
                self.wfile.write(b'data: {"choices": [], "usage": {}}\n\ndata: [DONE]\n\n')
            except OSError:
                pass  # the app gave up on this answer

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    server.sent, server.models, server.unloaded = [], ["mine"], []
    server.replies = lambda body: (200, [{"content": '{"ok": 1}'}])
    for module in (ai_provider, chat):
        monkeypatch.setattr(module, "VLLM_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(ai_provider, "CATEGORIZE_MODEL", "mine")
    monkeypatch.setattr(chat, "MODEL_NAME", "mine")
    Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()
