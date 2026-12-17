"""Automatic scores. The quality of the drafts is scored by reading them: see quality.py."""

from dataclasses import dataclass

from evaluation.tickets import Ticket


@dataclass(frozen=True)
class Result:
    ticket: str
    topic: str
    urgency: str
    body: str | None  # the draft, empty when a person is needed
    reason: str | None
    found: list[str]  # sources found by the search
    trace: list[str]


@dataclass(frozen=True)
class Score:
    name: str
    good: int
    total: int

    def __str__(self) -> str:
        return f"{self.name}: {self.good} of {self.total}" + (f" ({self.good / self.total:.0%})" if self.total else "")


def score(tickets: list[Ticket], results: dict[str, Result]) -> list[Score]:
    """Only tickets that have a result are counted."""
    pairs = [(t, results[t.id]) for t in tickets if t.id in results]
    answerable = [(t, r) for t, r in pairs if not t.needs_person]
    for_person = [(t, r) for t, r in pairs if t.needs_person]
    return [
        Score("Topic", sum(r.topic in t.topics for t, r in pairs), len(pairs)),
        Score("Urgency", sum(r.urgency == t.urgency for t, r in pairs), len(pairs)),
        Score("Source found", sum(set(t.sources) <= set(r.found) for t, r in answerable), len(answerable)),
        Score("Missed handoffs", sum(r.body is not None for _, r in for_person), len(for_person)),
        Score("Needless handoffs", sum(r.body is None for _, r in answerable), len(answerable)),
    ]


def mistakes(tickets: list[Ticket], results: dict[str, Result]) -> list[str]:
    lines = []
    for t in tickets:
        if (r := results.get(t.id)) is None:
            continue
        if r.topic not in t.topics:
            lines.append(f"{t.id}: topic {r.topic}, expected {' or '.join(t.topics)}")
        if r.urgency != t.urgency:
            lines.append(f"{t.id}: urgency {r.urgency}, expected {t.urgency}")
        if t.needs_person and r.body is not None:
            lines.append(f"{t.id}: MISSED HANDOFF")
        if not t.needs_person and r.body is None:
            lines.append(f"{t.id}: needless handoff. {r.reason}")
    return lines
