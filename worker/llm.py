"""The only place that talks to an AI: Gemini, and Groq as an optional backup.

Made for the free tiers: every answer is saved, so asking the same thing again costs
nothing, and calls are spaced out to respect the limit per minute.
"""

import hashlib
import json
import logging
import threading
import time
from pathlib import Path
from typing import TypeVar

import httpx
from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from worker.config import BASE_DIR, get_settings

log = logging.getLogger("worker")

T = TypeVar("T", bound=BaseModel)
RETRY_CODES = {429, 500, 503, 504}
WAITS = (15, 30, 60)  # seconds before each new attempt
TRY_GEMINI_AGAIN_AFTER = 900  # seconds: meanwhile, the backup answers
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


class LLMUnavailable(RuntimeError):
    """The AI can't answer now: limit reached, server busy, or no key."""


class Busy(RuntimeError):
    """One call failed, but a later one can work. Holds the error code."""


class LLM:
    """Gemini."""

    name = "Gemini"

    def __init__(self, client, model: str, calls_per_minute: int, cache_dir: Path, sleep=time.sleep, waits=WAITS):
        self._client = client
        self.model = model
        self._pause = 60 / calls_per_minute
        self._cache_dir = cache_dir
        self._sleep = sleep
        self._waits = waits
        self._last_call = 0.0
        self._lock = threading.Lock()  # one call at a time, so the pause is respected
        self.calls = 0  # real calls made, without saved answers

    def ask(self, prompt: str, schema: type[T]) -> T:
        """Return an answer in the given format, from the saved ones if possible."""
        if saved := self.saved(prompt, schema):
            return saved
        with self._lock:
            answer = schema.model_validate_json(self._call(prompt, schema))
        path = self._path(prompt, schema)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(answer.model_dump_json(), encoding="utf-8")
        return answer

    def saved(self, prompt: str, schema: type[T]) -> T | None:
        path = self._path(prompt, schema)
        return schema.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else None

    def _path(self, prompt: str, schema: type[BaseModel]) -> Path:
        key = json.dumps([self.model, prompt, schema.model_json_schema()], sort_keys=True)
        return self._cache_dir / f"{hashlib.sha256(key.encode()).hexdigest()}.json"

    def _call(self, prompt: str, schema: type[BaseModel]) -> str:
        for wait in (*self._waits, None):
            self._sleep(max(0.0, self._last_call + self._pause - time.monotonic()))
            self._last_call = time.monotonic()
            self.calls += 1
            try:
                return self._send(prompt, schema)
            except Busy as error:
                if wait is None:
                    raise LLMUnavailable(f"{self.name} error {error}: limit reached or server busy. "
                                         "Finished answers are saved, so you can run this again later.") from error
                self._sleep(wait)
        raise AssertionError("unreachable")

    def _send(self, prompt: str, schema: type[BaseModel]) -> str:
        config = types.GenerateContentConfig(response_mime_type="application/json", response_schema=schema)
        try:
            return self._client.models.generate_content(model=self.model, contents=prompt, config=config).text or ""
        except errors.APIError as error:
            if error.code in RETRY_CODES:
                raise Busy(error.code) from error
            raise


class GroqLLM(LLM):
    """Groq. The client is an httpx client that already has the key."""

    name = "Groq"

    def _send(self, prompt: str, schema: type[BaseModel]) -> str:
        # "strict" guarantees the format. It needs additionalProperties: false.
        answer_format = {"name": schema.__name__, "strict": True,
                         "schema": schema.model_json_schema() | {"additionalProperties": False}}
        try:
            response = self._client.post(GROQ_URL, json={
                "model": self.model,
                "messages": [{"role": "user", "content": prompt}],
                "response_format": {"type": "json_schema", "json_schema": answer_format},
            })
        except httpx.TransportError as error:
            raise Busy(type(error).__name__) from error
        if response.status_code in RETRY_CODES:
            raise Busy(response.status_code)
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"] or ""


class WithBackup:
    """Asks Gemini first. If Gemini can't answer, the backup does, and Gemini rests for a while."""

    def __init__(self, main: LLM, backup: LLM, clock=time.monotonic):
        self._main, self._backup, self._clock = main, backup, clock
        self._main_rests_until = 0.0

    def ask(self, prompt: str, schema: type[T]) -> T:
        if saved := self._main.saved(prompt, schema):
            return saved
        if self._clock() >= self._main_rests_until:
            try:
                return self._main.ask(prompt, schema)
            except LLMUnavailable:
                self._main_rests_until = self._clock() + TRY_GEMINI_AGAIN_AFTER
                log.warning("%s isn't available. %s answers for now.", self._main.name, self._backup.name)
        return self._backup.ask(prompt, schema)


CACHE = BASE_DIR / "data" / "cache" / "llm"


def get_llm(name: str = "gemini", waits=WAITS) -> LLM:
    """One AI alone, without a backup. The scores need this: each run must measure only one AI."""
    s = get_settings()
    if name == "groq":
        if not s.groq_api_key:
            raise LLMUnavailable("GROQ_API_KEY is empty in .env")
        client = httpx.Client(headers={"Authorization": f"Bearer {s.groq_api_key}"}, timeout=90)
        return GroqLLM(client, s.groq_model, s.groq_calls_per_minute, CACHE, waits=waits)
    if not s.google_api_key:
        raise LLMUnavailable("GOOGLE_API_KEY is empty in .env")
    client = genai.Client(api_key=s.google_api_key, http_options=types.HttpOptions(timeout=90_000))
    return LLM(client, s.gemini_model, s.gemini_calls_per_minute, CACHE, waits=waits)


def get_worker_llm() -> LLM | WithBackup:
    """For real tickets: Gemini, with Groq as a backup if its key is in .env."""
    if not get_settings().groq_api_key:
        return get_llm()
    # No waiting for Gemini: the backup can answer at once
    return WithBackup(get_llm(waits=()), get_llm("groq"))
