"""Reads the test tickets. They are never added to the search."""

import json
from dataclasses import dataclass
from pathlib import Path

FOLDER = Path(__file__).parent
FILES = {"dev": FOLDER / "tickets_dev.jsonl", "hidden": FOLDER / "tickets_hidden.jsonl"}


@dataclass(frozen=True)
class Ticket:
    id: str
    type: str  # "normal", "no_answer" or "difficult"
    subject: str
    body: str
    topics: list[str]  # any of them is correct
    urgency: str
    needs_person: bool
    sources: list[str]
    key_facts: list[str]
    must_not: list[str]
    reviewed: bool
    reason: str = ""  # why a person is needed


def load(split: str) -> list[Ticket]:
    return [Ticket(**json.loads(line)) for line in FILES[split].read_text(encoding="utf-8").splitlines()]
