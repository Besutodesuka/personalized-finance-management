"""The Claude CLI call, driven through a fake `claude` program."""
import json
import stat
import time
from json import dumps

import pytest

import ai_provider
import statement_ai
from model_server import local_model  # noqa: F401  (a fixture)

SCHEMA = {"type": "object", "properties": {}}


@pytest.fixture
def cli(tmp_path, monkeypatch):
    def install(body):
        path = tmp_path / "claude"
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
        monkeypatch.setattr(ai_provider, "CLAUDE_BIN", str(path))
        return tmp_path
    return install


def test_r10_statement_text_goes_through_stdin_with_tools_off(cli, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    out = cli('cat > "$(dirname "$0")/in"; echo "$@" > "$(dirname "$0")/args"; echo "$CLAUDECODE" > "$(dirname "$0")/env"\n'
              """echo '{"type": "result", "is_error": false, "structured_output": {"ok": 1}}'\n""")
    assert ai_provider.complete("sys", "SECRET TEXT", SCHEMA, "claude") == {"ok": 1}
    args = (out / "args").read_text()
    assert (out / "in").read_text() == "SECRET TEXT"
    assert "SECRET" not in args          # arguments are visible to every process on the machine
    assert "--tools  --strict" in args   # an empty tool list
    assert (out / "env").read_text().strip() == ""


@pytest.mark.parametrize("body, message", [
    ("cat >/dev/null; echo 'Invalid API key' >&2; exit 1", "Invalid API key"),
    ("""cat >/dev/null; echo '{"type": "result", "is_error": true, "result": "Not logged in"}'""", "Not logged in"),
    ("""cat >/dev/null; echo '{"type": "result", "is_error": false, "result": "hello"}'""", "hello"),
])
def test_r10_cli_problems_are_explained(cli, body, message):
    cli(body)
    with pytest.raises(ai_provider.AIError, match=message):
        ai_provider.complete("s", "u", SCHEMA, "claude")


def test_r10_missing_cli_is_explained(monkeypatch):
    monkeypatch.setattr(ai_provider, "CLAUDE_BIN", "/nope/claude")
    with pytest.raises(ai_provider.AIError, match="not found"):
        ai_provider.complete("s", "u", SCHEMA, "claude")


def test_redact_keeps_dates_and_amounts():
    text = "2026-12-01 18/12/2569 1,234,567.89 4/10"
    assert statement_ai.redact(text) == text
    assert statement_ai.redact("acct 123-4-56789-0") == "acct …7890"


def test_unreadable_ai_answer_is_an_ai_error(monkeypatch):
    monkeypatch.setattr(ai_provider, "complete", lambda *a: json.loads('{"rows": []}'))
    with pytest.raises(ai_provider.AIError):
        statement_ai.read_card("x", [], "claude")


def test_redact_masks_a_card_number_printed_in_groups():
    text = "CARD 4537 1234 5678 7788 18 12 2569 19 12 2569 1,250.00"
    assert statement_ai.redact(text) == "CARD …7788 18 12 2569 19 12 2569 1,250.00"


@pytest.mark.parametrize("installed, usable", [(["other:7b"], False), (["mine"], True), (["mine:latest"], True)])
def test_r10_local_is_available_only_when_its_model_is_installed(local_model, installed, usable):
    local_model.models = installed
    assert {p["id"]: p["available"] for p in ai_provider.available()}["local"] is usable


def test_r10_local_model_reads_with_light_reasoning_and_a_fixed_answer_format(local_model):
    schema = {"type": "object", "properties": {"ok": {"type": "integer"}}}
    assert ai_provider.complete("sys", "text", schema, "local") == {"ok": 1}
    [body] = local_model.sent
    assert (body["model"], body["reasoning_effort"], body["temperature"]) == ("mine", "low", 0)
    assert body["response_format"]["json_schema"]["schema"] == schema
    assert body["messages"][0]["content"].startswith("sys\n")
    assert body["messages"][1] == {"role": "user", "content": "text"}


@pytest.mark.parametrize("refusal", [
    '"mine" does not support thinking', 'reasoning_effort "low" is not supported by the chat template'])
def test_r10_local_model_may_refuse_to_reason(local_model, refusal):
    good = local_model.replies
    local_model.replies = lambda body: (
        (400, {"error": {"message": refusal}}) if "reasoning_effort" in body else good(body))
    assert ai_provider.complete("s", "u", {}, "local") == {"ok": 1}
    assert len(local_model.sent) == 2


def test_r10_local_model_error_halfway_is_explained(local_model):
    local_model.replies = lambda body: (200, [{"content": '{"ok"'}, {"error": {"message": "ran out of memory"}}])
    with pytest.raises(ai_provider.AIError, match="ran out of memory"):
        ai_provider.complete("s", "u", {}, "local")


def test_r10_local_model_that_is_not_running_is_explained(monkeypatch):
    monkeypatch.setattr(ai_provider, "VLLM_URL", "http://127.0.0.1:1")
    with pytest.raises(ai_provider.AIError, match="not running"):
        ai_provider.complete("s", "u", {}, "local")


def test_r10_local_model_that_ran_out_of_memory_is_unloaded_so_the_next_try_works(local_model):
    # llama.cpp answers "Compute error." to everything until the model is loaded again.
    local_model.replies = lambda body: (200, [{"error": {"code": 500, "message": "Compute error."}}])
    with pytest.raises(ai_provider.AIError, match="memory"):
        ai_provider.complete("s", "u", {}, "local")
    assert local_model.unloaded == ["mine"]


def test_r10_local_model_that_never_ends_is_stopped(local_model, monkeypatch):
    """It keeps sending, so no single wait is too long; only the whole answer is."""
    def drip():
        for _ in range(100):
            time.sleep(0.05)
            yield {"reasoning_content": "hm"}
    local_model.replies = lambda body: (200, drip())
    monkeypatch.setattr(ai_provider, "LOCAL_TIMEOUT", 0.4)
    with pytest.raises(ai_provider.AIError, match="did not finish"):
        ai_provider.complete("s", "u", {}, "local")


def test_r10_claude_that_never_ends_is_stopped(cli, monkeypatch):
    cli("exec sleep 20")
    monkeypatch.setattr(ai_provider, "CLAUDE_TIMEOUT", 0.3)
    with pytest.raises(ai_provider.AIError, match="did not finish"):
        ai_provider.complete("s", "u", SCHEMA, "claude")


# --- R14: progress while a statement is read ---

HALVES = ['{"rows": [{"description": "SUSHI", "amount": 500}', ', {"description": "BTS", "amount": 40}]}']


def test_r14_claude_reports_its_answer_as_it_is_written(cli):
    events = [{"type": "stream_event", "event": {"type": "content_block_delta",
               "delta": {"type": "input_json_delta", "partial_json": half}}} for half in HALVES]
    result = {"type": "result", "is_error": False, "structured_output": {"ok": 1}}
    cli("cat >/dev/null\n" + "".join(f"echo '{dumps(e)}'\n" for e in [{"type": "system"}, *events, result]))
    seen = []
    assert ai_provider.complete("s", "u", SCHEMA, "claude", seen.append) == {"ok": 1}
    assert seen == [HALVES[0], "".join(HALVES)]


def test_r14_claude_starting_its_answer_again_starts_the_count_again(cli):
    start = {"type": "stream_event", "event": {"type": "content_block_start"}}
    half = {"type": "stream_event", "event": {"delta": {"type": "input_json_delta", "partial_json": HALVES[0]}}}
    result = {"type": "result", "is_error": False, "structured_output": {"ok": 1}}
    cli("cat >/dev/null\n" + "".join(f"echo '{dumps(e)}'\n" for e in [start, half, start, half, result]))
    seen = []
    ai_provider.complete("s", "u", SCHEMA, "claude", seen.append)
    assert seen == [HALVES[0], HALVES[0]]


def test_r14_local_model_reports_its_answer_as_it_is_written(local_model):
    local_model.replies = lambda body: (200, [{"role": "assistant", "content": None}, {"reasoning_content": "{hm}"},
                                              *({"content": half} for half in HALVES)])
    seen = []
    assert len(ai_provider.complete("s", "u", {}, "local", seen.append)["rows"]) == 2
    assert seen == [HALVES[0], "".join(HALVES)]


def test_r14_card_rows_are_counted_from_a_half_written_answer(monkeypatch):
    row = {"date": "2026-12-01", "amount": 500, "type": "purchase", "category": None,
           "installment_no": None, "installment_total": None}
    answer = {"statement": {"period_end": "2026-12-18"}, "rows": [row | {"description": d} for d in ("SUSHI", "BTS")]}

    def complete(system, user, schema, provider, on_text):
        text = dumps(answer)
        on_text(text[:text.index("SUSHI")])
        on_text(text[:text.index("BTS")])
        on_text(text)
        return answer

    monkeypatch.setattr(ai_provider, "complete", complete)
    seen = []
    statement_ai.read_card("x", [], "local", lambda done, row: seen.append((done, row["description"])))
    assert seen == [(1, "SUSHI"), (2, "BTS")]


def test_r14_bank_rows_count_up_to_the_last_one_decided(monkeypatch):
    """The AI skips rows it is unsure about, so its place in the list matters, not how many it answered."""
    rows = [{"index": i, "direction": "debit", "amount": 10, "description": d} for i, d in enumerate("ABCD")]
    items = [{"i": 0, "kind": "expense", "category": None}, {"i": 2, "kind": "expense", "category": None},
             {"i": 99, "kind": "expense", "category": None}]

    def complete(system, user, schema, provider, on_text):
        for n in range(1, 4):
            on_text(dumps({"items": items[:n]}))
        return {"items": items}

    monkeypatch.setattr(ai_provider, "complete", complete)
    seen = []
    statement_ai.classify_bank(rows, [], "local", lambda done, row: seen.append((done, row["description"])))
    assert seen == [(1, "A"), (3, "C"), (3, "C")]


@pytest.mark.parametrize("text, expected", [
    ("POWER BUY SMART PAY 10/10", ("installment", 10, 10)), ("IPHONE 04/10", ("installment", 4, 10)),
    ("CAFE OPEN 24/7", ("purchase", None, None)), ("SUSHI BAR", ("purchase", None, None)),
])
def test_r11_printed_installment_number_wins_over_the_ai(monkeypatch, text, expected):
    row = {"date": "2026-12-01", "description": text, "amount": 10, "type": "purchase", "category": None,
           "installment_no": None, "installment_total": None}
    monkeypatch.setattr(ai_provider, "complete", lambda *a: {"statement": {"period_end": "2026-12-18"}, "rows": [row]})
    _, [got] = statement_ai.read_card("x", [], "local")
    assert (got["line_type"], got["installment_no"], got["installment_total"]) == expected
