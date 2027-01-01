"""R38: an answer is worked out to its end, also when the page that asked is gone."""
import asyncio
import json
from threading import Event

import pytest
from fastapi import HTTPException

from db import get_db
from model_server import local_model  # noqa: F401  (a fixture)
from models import ChatMessage
from routers import chat
from test_chat_page import answer_with, tool_call
from tool_helper import category, expense, row


@pytest.fixture
def hold(local_model):
    """The model answers only after `hold.set()`, as a real one that has to wake up."""
    gate = Event()

    def wait():
        replies = local_model.replies
        local_model.replies = lambda body: (gate.wait(5), replies(body))[1]
    gate.start = wait
    yield gate
    gate.set()


async def ask_and_leave(text="what cost the most?"):
    """Asks, sees that the app took the question, and then the line breaks."""
    response = await chat.chat_stream(ChatMessage(message=text))
    first = await anext(response.body_iterator)
    await response.body_iterator.aclose()
    await asyncio.sleep(0.05)
    return json.loads(first[6:])["session_id"]


async def come_back(session_id):
    for _ in range(200):
        saved = chat.get_session_messages(session_id)
        if not saved["running"]:
            return saved["messages"]
        await asyncio.sleep(0.02)
    raise AssertionError("still running")


def test_the_answer_is_there_when_the_owner_comes_back(client, local_model, hold):
    local_model.replies = lambda body: (200, [{"content": "The shoes."}])
    hold.start()

    async def story():
        sid = await ask_and_leave()
        saved = chat.get_session_messages(sid)
        assert (saved["running"], [m["role"] for m in saved["messages"]]) == (True, ["user"])
        hold.set()
        return await come_back(sid)
    assert [m["content"] for m in asyncio.run(story())] == ["what cost the most?", "The shoes."]


def test_a_change_is_made_once_and_keeps_its_undo(client, local_model, hold):
    e = expense()
    answer_with(local_model, tool_call("set_category", expense_ids=[e], category_name="Transport"))
    hold.start()

    async def story():
        sid = await ask_and_leave("move it")
        hold.set()
        return await come_back(sid)
    last = asyncio.run(story())[-1]
    assert (last["content"], row("expenses", e)["category_id"]) == ("Done.", category("Transport")["id"])
    assert len(last["actions"]) == 1 and last["actions"][0]["change_id"]


def test_a_model_that_fails_leaves_the_question_alone(client, local_model):
    local_model.replies = lambda body: (500, {"error": {"message": "out of memory"}})

    async def story():
        return await come_back(await ask_and_leave())
    assert [m["role"] for m in asyncio.run(story())] == ["user"]


def test_a_second_question_waits_for_the_first(client, local_model, hold):
    local_model.replies = lambda body: (200, [{"content": "The shoes."}])
    hold.start()

    async def story():
        sid = await ask_and_leave()
        with pytest.raises(HTTPException) as refused:
            await chat.chat_stream(ChatMessage(message="and then?", session_id=sid))
        hold.set()
        return refused.value.status_code, len(await come_back(sid))
    assert asyncio.run(story()) == (409, 2)


def test_a_deleted_conversation_stops_and_leaves_nothing(client, local_model, hold):
    local_model.replies = lambda body: (200, [{"content": "The shoes."}])
    hold.start()

    async def story():
        sid = await ask_and_leave()
        await chat.delete_session(sid)
        hold.set()
        await asyncio.sleep(0.2)
    asyncio.run(story())
    with get_db() as conn:
        assert conn.execute("SELECT count(*) FROM chat_messages").fetchone()[0] == 0


def test_the_page_hears_something_while_the_model_is_quiet(client, local_model, hold, monkeypatch):
    """Without it, the page cannot tell a slow model from a dead line."""
    monkeypatch.setattr(chat, "QUIET", 0.02, raising=False)
    local_model.replies = lambda body: (Event().wait(0.2), (200, [{"content": "The shoes."}]))[1]
    text = client.post("/api/chat/stream", json={"message": "what cost the most?"}).text
    assert text.count(": still working\n\n") >= 3
    assert json.loads(text.strip().split("\n\n")[-1][6:])["reply"] == "The shoes."


def test_the_answer_is_not_compressed_on_its_way(client, local_model):
    """Next.js compresses what it passes on, and then holds every word back until the answer is complete."""
    local_model.replies = lambda body: (200, [{"content": "The shoes."}])
    assert "no-transform" in client.post("/api/chat/stream", json={"message": "hi"}).headers["cache-control"]
