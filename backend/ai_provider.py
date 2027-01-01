"""AI providers for statement reading. One call: text in, JSON that fits a schema out.

`claude` runs the Claude Code CLI with the owner's own sign-in, so the backend has to run on
the Mac itself. `local` calls a model server on this machine that speaks the OpenAI format:
llama.cpp or Ollama. A failed provider raises; it never falls back to the other.
"""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Callable

import httpx

from config import CATEGORIZE_MODEL, CLAUDE_BIN, CLAUDE_MODEL, VLLM_URL

PROVIDERS = {"claude": "Claude (Claude Code CLI)", "local": "Local model"}
CLAUDE_TIMEOUT = 420
LOCAL_TIMEOUT = 900


class AIError(Exception):
    """The provider could not answer; the message is shown to the owner."""


def complete(system: str, user: str, schema: dict, provider: str,
             on_text: Callable[[str], None] = lambda answer: None) -> dict:
    """Ask once. `on_text` gets the unfinished answer each time another object in it is complete."""
    return {"claude": _claude, "local": _local}[provider](system, user, schema, on_text)


def _claude(system: str, user: str, schema: dict, on_text: Callable[[str], None]) -> dict:
    # Set by a parent Claude Code session; a nested CLI must not inherit them.
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
    # No tools and no settings: text inside a statement can never make the CLI do anything.
    cmd = [CLAUDE_BIN, "-p", "--model", CLAUDE_MODEL, "--safe-mode", "--tools", "", "--strict-mcp-config",
           "--no-session-persistence", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
           "--system-prompt", system, "--json-schema", json.dumps(schema)]
    reply, answer, other = {}, "", ""
    timed_out = threading.Event()
    with tempfile.TemporaryFile("w+") as errors:
        try:
            run = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors, text=True,
                                   env=env, cwd=tempfile.gettempdir())
        except FileNotFoundError as e:
            raise AIError("Claude Code CLI not found. Install it, or choose the local model.") from e
        timer = threading.Timer(CLAUDE_TIMEOUT, lambda: (timed_out.set(), run.kill()))
        timer.start()
        try:
            with run:
                try:
                    run.stdin.write(user)
                    run.stdin.close()
                except BrokenPipeError:
                    pass  # it stopped before reading; its own message explains why
                for line in run.stdout:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        other += line
                        continue
                    if event.get("type") == "result":
                        reply = event
                    elif event.get("type") == "stream_event":
                        event = event["event"]
                        if event.get("type") == "content_block_start":
                            answer = ""
                        piece = event.get("delta", {}).get("partial_json", "")
                        answer += piece
                        if "}" in piece:
                            on_text(answer)
        finally:
            timer.cancel()
        errors.seek(0)
        other = errors.read() or other
    if timed_out.is_set():
        raise AIError(f"Claude did not finish within {CLAUDE_TIMEOUT // 60} minutes.")
    if not reply:
        raise AIError(f"Claude CLI failed: {other.strip()[:300] or 'no output'}")
    if reply.get("is_error") or not isinstance(reply.get("structured_output"), dict):
        raise AIError(f"Claude could not read this: {str(reply.get('result') or reply.get('subtype'))[:300]}")
    return reply["structured_output"]


def _local(system: str, user: str, schema: dict, on_text: Callable[[str], None]) -> dict:
    body = {
        "model": CATEGORIZE_MODEL, "stream": True, "temperature": 0, "reasoning_effort": "low",
        "response_format": {"type": "json_schema", "json_schema": {"name": "reply", "schema": schema}},
        "messages": [
            # Without this, Qwen spends a third of its answer on spaces and line breaks.
            {"role": "system", "content": f"{system}\nWrite the JSON on one line, without spaces between its parts."},
            {"role": "user", "content": user},
        ],
    }
    try:
        try:
            reply = json.loads(_local_answer(body, on_text))
        except httpx.HTTPStatusError as e:
            if not refuses_reasoning(e.response):
                raise
            del body["reasoning_effort"]
            reply = json.loads(_local_answer(body, on_text))
    except httpx.ConnectError as e:
        raise AIError(f"The local model server is not running at {VLLM_URL}.") from e
    except httpx.TimeoutException as e:
        raise AIError(f"The local model '{CATEGORIZE_MODEL}' did not finish within {LOCAL_TIMEOUT // 60} minutes.") from e
    except httpx.HTTPStatusError as e:
        raise AIError(f"The local model server refused '{CATEGORIZE_MODEL}': {e.response.text[:200]}") from e
    except httpx.TransportError as e:
        raise AIError(f"The local model '{CATEGORIZE_MODEL}' stopped while it was answering.") from e
    except (KeyError, ValueError) as e:
        raise AIError(f"The local model '{CATEGORIZE_MODEL}' did not return usable JSON.") from e
    if not isinstance(reply, dict):
        raise AIError(f"The local model '{CATEGORIZE_MODEL}' did not return usable JSON.")
    return reply


def _local_answer(body: dict, on_text: Callable[[str], None]) -> str:
    answer, deadline = "", time.monotonic() + LOCAL_TIMEOUT
    with httpx.stream("POST", f"{VLLM_URL}/v1/chat/completions", timeout=LOCAL_TIMEOUT, json=body) as resp:
        if resp.is_error:
            resp.read()
            resp.raise_for_status()
        for line in resp.iter_lines():
            # httpx only limits the wait for the next piece, not the whole answer.
            if time.monotonic() > deadline:
                raise httpx.ReadTimeout("answer took too long")
            piece = delta(line).get("content") or ""
            answer += piece
            if "}" in piece:
                on_text(answer)
    return answer


def refuses_reasoning(resp: httpx.Response) -> bool:
    """Not every model can reason; the server then answers 400 and says so."""
    return resp.status_code == 400 and ("think" in resp.text or "reasoning" in resp.text)


def _stopped(error: str) -> AIError:
    if "Compute error" not in error:
        return AIError(f"The local model stopped: {error[:200]}")
    # llama.cpp repeats this error until the model is loaded again, so take it out of memory now.
    try:
        httpx.post(f"{VLLM_URL}/models/unload", json={"model": CATEGORIZE_MODEL}, timeout=5)
    except httpx.HTTPError:
        pass
    return AIError("The local model stopped, most likely because this Mac ran out of memory. "
                   "Close something large, such as Docker, and try again.")


def delta(line: str) -> dict:
    """What one line of a streamed answer adds to the message."""
    if not line.startswith("data:") or line.endswith("[DONE]"):
        return {}
    part = json.loads(line[5:])
    if "error" in part:
        raise _stopped(str(part["error"]))
    return part["choices"][0]["delta"] if part.get("choices") else {}


def available() -> list[dict]:
    try:
        resp = httpx.get(f"{VLLM_URL}/v1/models", timeout=1.5)
        resp.raise_for_status()
        installed = {m["id"] for m in resp.json()["data"]}
        local = bool({CATEGORIZE_MODEL, f"{CATEGORIZE_MODEL}:latest"} & installed)
    except (httpx.HTTPError, KeyError, ValueError):
        local = False
    return [
        {"id": "claude", "label": PROVIDERS["claude"], "model": CLAUDE_MODEL,
         "available": shutil.which(CLAUDE_BIN) is not None},
        {"id": "local", "label": PROVIDERS["local"], "model": CATEGORIZE_MODEL, "available": local},
    ]
