"""The only place that talks to Gemini.

Made for the free tier: every answer is saved, so asking the same thing again costs
nothing, and calls are spaced out to respect the limit per minute.
"""
import hashlib
import json
import threading
import time
from pathlib import Path
from typing import TypeVar

from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from worker.config import BASE_DIR, get_settings

T = TypeVar("T", bound=BaseModel)
RETRY_CODES = {429, 500, 503, 504}
WAITS = (15, 30, 60)  # seconds before each new attempt


class LLMUnavailable(RuntimeError):
    """Gemini can't answer now: limit reached, server busy, or no key."""


class LLM:
    def __init__(self, client, model: str, calls_per_minute: int, cache_dir: Path, sleep=time.sleep):
        self._client = client
        self.model = model
        self._pause = 60 / calls_per_minute
        self._cache_dir = cache_dir
        self._sleep = sleep
        self._last_call = 0.0
        self._lock = threading.Lock()  # one call at a time, so the pause is respected
        self.calls = 0  # real calls made, without saved answers

    def ask(self, prompt: str, schema: type[T]) -> T:
        """Return an answer in the given format, from the saved ones if possible."""
        key = json.dumps([self.model, prompt, schema.model_json_schema()], sort_keys=True)
        path = self._cache_dir / f"{hashlib.sha256(key.encode()).hexdigest()}.json"
        if path.exists():
            return schema.model_validate_json(path.read_text(encoding="utf-8"))

        with self._lock:
            answer = schema.model_validate_json(self._call(prompt, schema))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(answer.model_dump_json(), encoding="utf-8")
        return answer

    def _call(self, prompt: str, schema: type[BaseModel]) -> str:
        config = types.GenerateContentConfig(response_mime_type="application/json", response_schema=schema)
        for wait in (*WAITS, None):
            self._sleep(max(0.0, self._last_call + self._pause - time.monotonic()))
            self._last_call = time.monotonic()
            self.calls += 1
            try:
                return self._client.models.generate_content(model=self.model, contents=prompt, config=config).text or ""
            except errors.APIError as error:
                if error.code not in RETRY_CODES:
                    raise
                if wait is None:
                    raise LLMUnavailable(f"Gemini error {error.code}: limit reached or server busy. "
                                         "Finished answers are saved, so you can run this again later.") from error
                self._sleep(wait)
        raise AssertionError("unreachable")


def get_llm() -> LLM:
    s = get_settings()
    if not s.google_api_key:
        raise LLMUnavailable("GOOGLE_API_KEY is empty in .env")
    client = genai.Client(api_key=s.google_api_key, http_options=types.HttpOptions(timeout=90_000))
    return LLM(client, s.gemini_model, s.gemini_calls_per_minute, BASE_DIR / "data" / "cache" / "llm")
