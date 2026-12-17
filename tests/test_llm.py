from types import SimpleNamespace

import pytest
from google.genai import errors
from pydantic import BaseModel

from worker.llm import LLM, LLMUnavailable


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
