"""Reads the help articles and solved tickets from the data folder."""

import json
from dataclasses import dataclass

from worker.config import BASE_DIR

ARTICLES = BASE_DIR / "data" / "articles"
SOLVED = BASE_DIR / "data" / "solved_tickets.jsonl"
TOPICS = ("delivery", "return_refund", "payment", "account", "order", "product", "other")


@dataclass(frozen=True)
class Entry:
    source: str  # "returns" for an article, "solved-001" for a ticket
    kind: str  # "article" or "solved"
    topic: str
    title: str
    content: str


def solved_content(question: str, reply: str) -> str:
    return f"Customer: {question}\nReply: {reply}"


def read_articles() -> list[Entry]:
    entries = []
    for path in sorted(ARTICLES.glob("*.md")):
        head, title, content = path.read_text(encoding="utf-8").split("\n\n", 2)
        entries.append(Entry(path.stem, "article", head.removeprefix("topic: "), title.removeprefix("# "), content.strip()))
    return entries


def read_solved() -> list[Entry]:
    rows = [json.loads(line) for line in SOLVED.read_text(encoding="utf-8").splitlines()]
    return [Entry(r["id"], "solved", r["topic"], r["subject"], solved_content(r["body"], r["reply"])) for r in rows]


def read_all() -> list[Entry]:
    return read_articles() + read_solved()
