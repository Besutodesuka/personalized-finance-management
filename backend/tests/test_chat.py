"""The chat with a local model: reasoning, tool calls and problems, over real HTTP."""
import json

import pytest

from model_server import local_model  # noqa: F401  (a fixture)


def events(client, text="lunch 250"):
    lines = client.post("/api/chat/stream", json={"message": text}).text.splitlines()
    return [json.loads(line[6:]) for line in lines if line.startswith("data: ")]


def call(index, name=None, arguments="", id=None):
    function = {"arguments": arguments} | ({"name": name} if name else {})
    return {"tool_calls": [{"index": index, "function": function} | ({"id": id, "type": "function"} if id else {})]}


def test_reasoning_and_answer_are_streamed(client, local_model):
    local_model.replies = lambda body: (200, [{"role": "assistant", "content": None},
                                              {"reasoning_content": "hm"}, {"content": "Hel"}, {"content": "lo"}])
    got = events(client)
    assert [e["delta"] for e in got if e["type"] == "thinking"] == ["hm"]
    assert [e["delta"] for e in got if e["type"] == "content"] == ["Hel", "lo"]
    assert got[-1]["reply"] == "Hello"
    assert (local_model.sent[0]["model"], local_model.sent[0]["reasoning_effort"]) == ("mine", "low")


def test_ollama_names_the_reasoning_differently(client, local_model):
    local_model.replies = lambda body: (200, [{"reasoning": "hm"}, {"content": "Hello"}])
    assert [e["delta"] for e in events(client) if e["type"] == "thinking"] == ["hm"]


def test_tool_calls_that_arrive_in_pieces_are_run(client, local_model):
    """llama.cpp sends the name first and the arguments a few letters at a time."""
    first = [call(0, "add_expense", id="a"), call(0, arguments='{"amount": 145, "wallet_name": "Relax",'),
             call(0, arguments=' "category_name": "Cafe", "description": "Grab"}'),
             call(1, "add_expense", id="b"),
             call(1, arguments='{"amount": 85, "wallet_name": "Relax", "category_name": "Cafe", "description": "Coffee"}')]
    local_model.replies = lambda body: (200, [{"content": "Saved."}] if body["messages"][-1]["role"] == "tool" else first)
    got = events(client)
    assert sorted(e["amount"] for e in client.get("/api/expenses").json()) == [85, 145]
    assert (got[-1]["reply"], len(got[-1]["actions"])) == ("Saved.", 2)
    asked, *answers = local_model.sent[1]["messages"][-3:]
    assert [c["id"] for c in asked["tool_calls"]] == [a["tool_call_id"] for a in answers] == ["a", "b"]


def test_a_model_that_cannot_reason_is_asked_again_without_it(client, local_model):
    local_model.replies = lambda body: ((400, {"error": {"message": "does not support thinking"}})
                                        if "reasoning_effort" in body else (200, [{"content": "Hello"}]))
    assert events(client)[-1]["reply"] == "Hello"


@pytest.mark.parametrize("reply", [
    (400, {"error": {"message": "the request exceeds the available context size"}}),
    (200, [{"content": "Hel"}, {"error": {"message": "the request exceeds the available context size"}}]),
])
def test_a_problem_is_explained_in_the_words_of_the_model_server(client, local_model, reply):
    local_model.replies = lambda body: reply
    last = events(client)[-1]
    assert last["type"] == "error"
    assert "exceeds the available context size" in last["message"]


def test_a_long_conversation_is_summarized(client, local_model, monkeypatch):
    from routers import chat
    monkeypatch.setattr(chat, "CONTEXT_TOKEN_LIMIT", 10)
    monkeypatch.setattr(chat, "RECENT_TOKEN_BUDGET", 5)
    local_model.replies = lambda body: (200, [{"content": "Hello" if body.get("stream") else "They bought lunch."}])
    sid = client.post("/api/chat/sessions").json()["id"]
    for n in range(3):
        client.post("/api/chat", json={"message": f"message number {n}, with some words", "session_id": sid})
    asked = local_model.sent[-1]["messages"]
    assert "They bought lunch." in "".join(m["content"] for m in asked)
    assert not any("message number 0" in m["content"] for m in asked)


def test_a_model_server_that_is_not_running_is_explained(client, monkeypatch):
    from routers import chat
    monkeypatch.setattr(chat, "VLLM_URL", "http://127.0.0.1:1")
    assert "not running" in events(client)[-1]["message"]
