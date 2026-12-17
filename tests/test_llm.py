import json
from types import SimpleNamespace

import httpx
import pytest
from google.genai import errors
from pydantic import BaseModel

from worker.llm import TRY_GEMINI_AGAIN_AFTER, GroqLLM, LLM, LLMUnavailable, WithBackup
from worker.prompts import Draft, Sorting


class Reply(BaseModel):
    text: str


def fake_llm(tmp_path, *outcomes):
    """Gemini replaced by a list of outcomes: an error code or a text."""
    outcomes, waits = list(outcomes), []

    def generate_content(**_):
        outcome = outcomes.pop(0)
        if isinstance(outcome, int):
            raise errors.APIError(outcome, {"error": {"message": "test"}})
        return SimpleNamespace(text=Reply(text=outcome).model_dump_json())

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    return LLM(client, "test-model", 60_000, tmp_path, sleep=waits.append), waits


def test_same_question_is_asked_once(tmp_path):
    llm, _ = fake_llm(tmp_path, "hello")
    assert llm.ask("q", Reply) == llm.ask("q", Reply) == Reply(text="hello")
    assert llm.calls == 1


def test_waits_and_retries_when_the_limit_is_reached(tmp_path):
    llm, waits = fake_llm(tmp_path, 429, 503, "hello")
    assert llm.ask("q", Reply).text == "hello"
    assert [w for w in waits if w > 1] == [15, 30]


def test_gives_up_with_a_clear_message_and_saves_nothing(tmp_path):
    llm, _ = fake_llm(tmp_path, 429, 429, 429, 429)
    with pytest.raises(LLMUnavailable, match="again later"):
        llm.ask("q", Reply)
    assert list(tmp_path.iterdir()) == []


def test_a_wrong_key_is_not_retried(tmp_path):
    llm, _ = fake_llm(tmp_path, 400)
    with pytest.raises(errors.APIError):
        llm.ask("q", Reply)
    assert llm.calls == 1


# ---------- Groq as a backup ----------


def fake_groq(tmp_path, *outcomes):
    outcomes, requests, waits = list(outcomes), [], []

    def answer(request):
        requests.append(json.loads(request.content))
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, int):
            return httpx.Response(outcome, json={"error": {"message": "test"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": Reply(text=outcome).model_dump_json()}}]})

    client = httpx.Client(transport=httpx.MockTransport(answer))
    return GroqLLM(client, "test-groq", 60_000, tmp_path, sleep=waits.append), requests, waits


def test_groq_waits_after_a_limit_or_a_lost_connection(tmp_path):
    groq, requests, waits = fake_groq(tmp_path, 429, httpx.ConnectError("test"), "hello")
    assert groq.ask("q", Reply).text == "hello"
    assert [w for w in waits if w > 1] == [15, 30]
    assert requests[0]["messages"] == [{"role": "user", "content": "q"}]


def test_groq_wrong_key_is_not_retried(tmp_path):
    groq, requests, _ = fake_groq(tmp_path, 401)
    with pytest.raises(httpx.HTTPStatusError):
        groq.ask("q", Reply)
    assert len(requests) == 1


@pytest.mark.parametrize("schema", [Sorting, Draft])
def test_our_formats_follow_the_strict_rules_of_groq(tmp_path, schema):
    groq, requests, _ = fake_groq(tmp_path, "hello")
    with pytest.raises(ValueError):  # the fake answer has another format: only the request matters here
        groq.ask("q", schema)
    sent = requests[0]["response_format"]["json_schema"]
    assert sent["strict"] and sent["schema"]["additionalProperties"] is False
    assert set(sent["schema"]["required"]) == set(sent["schema"]["properties"])


def test_the_backup_answers_and_gemini_rests(tmp_path):
    now = [1000.0]
    gemini, _ = fake_llm(tmp_path, 429, "from gemini")
    gemini._waits = ()
    groq, _, _ = fake_groq(tmp_path, "one", "two")
    llm = WithBackup(gemini, groq, clock=lambda: now[0])
    assert llm.ask("q1", Reply).text == "one"
    assert llm.ask("q2", Reply).text == "two"
    assert gemini.calls == 1  # not asked again while it rests
    now[0] += TRY_GEMINI_AGAIN_AFTER
    assert llm.ask("q3", Reply).text == "from gemini"


def test_answers_saved_from_gemini_are_used_while_it_rests(tmp_path):
    gemini, _ = fake_llm(tmp_path, "saved", 429)
    gemini._waits = ()
    gemini.ask("old", Reply)
    groq, requests, _ = fake_groq(tmp_path, "new")
    llm = WithBackup(gemini, groq)
    assert [llm.ask("q", Reply).text, llm.ask("old", Reply).text] == ["new", "saved"]
    assert len(requests) == 1


def test_both_unavailable(tmp_path):
    gemini, _ = fake_llm(tmp_path, 429)
    gemini._waits = ()
    groq, _, _ = fake_groq(tmp_path, 429, 429, 429, 429)
    with pytest.raises(LLMUnavailable, match="Groq"):
        WithBackup(gemini, groq).ask("q", Reply)
