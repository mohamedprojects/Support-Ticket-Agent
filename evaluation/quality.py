"""Draft quality: scores given by reading each draft, without knowing which version wrote it.

    python -m evaluation.quality mix A B C      writes the drafts without a score to runs/quality_sheet.json
    python -m evaluation.quality report A B C   reads runs/quality_scores.json: {"draft id": [2, "comment"], ...}

Scores: 2 = send as it is (after filling the gaps), 1 = small edits, 0 = the main rule is missing or wrong.
"""

import hashlib
import json
import sys
from collections import Counter

from evaluation.metrics import Result
from evaluation.run_eval import RUNS, read
from evaluation.tickets import load

SHEET, SCORES = RUNS / "quality_sheet.json", RUNS / "quality_scores.json"


def draft_id(result: Result) -> str:
    """The same for the same draft, so scores stay valid when another run is added."""
    return hashlib.sha256(f"{result.ticket}\n{result.body}".encode()).hexdigest()[:8]


def read_scores() -> dict:
    return json.loads(SCORES.read_text(encoding="utf-8")) if SCORES.exists() else {}


def mix(names: list[str]) -> None:
    """Only drafts for tickets that the AI should answer. The others are already "missed handoffs"."""
    tickets = {t.id: t for t in load("dev") if not t.needs_person}
    scored, sheet = read_scores(), {}
    for name in names:
        for r in read(name).values():
            if r.body and r.ticket in tickets and (id := draft_id(r)) not in scored:
                t = tickets[r.ticket]
                sheet[id] = {"ticket": f"{t.subject}: {t.body}", "key_facts": t.key_facts, "must_not": t.must_not,
                             "draft": r.body}
    text = json.dumps(dict(sorted(sheet.items())), ensure_ascii=False, indent=1)  # sorted by id, so in no real order
    SHEET.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(f"{len(sheet)} drafts to read in {SHEET.name}")


def report(names: list[str]) -> None:
    scores = read_scores()
    answerable = {t.id for t in load("dev") if not t.needs_person}
    for name in names:
        own = [r for r in read(name).values() if r.ticket in answerable]
        drafts = {r.ticket: draft_id(r) for r in own if r.body}
        if missing := [t for t, id in drafts.items() if id not in scores]:
            print(f"{name}: not scored yet: {missing}")
            continue
        count = Counter(scores[id][0] for id in drafts.values())
        print(f"{name}: {len(own)} answerable tickets: {count[2]} send as is, {count[1]} small edits, "
              f"{count[0]} not usable, {len(own) - len(drafts)} without a draft")
        for ticket, id in drafts.items():
            if scores[id][0] < 2:
                print(f"   {scores[id][0]}  {ticket}: {scores[id][1]}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    commands = {"mix": mix, "report": report}
    if len(sys.argv) < 3 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    commands[sys.argv[1]](sys.argv[2:])
