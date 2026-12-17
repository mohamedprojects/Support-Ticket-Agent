"""Checks the test tickets: balance, labels, sources, and no near-copies of the solved tickets.

    python -m evaluation.check_tickets
"""

from collections import Counter

from evaluation.tickets import FILES, Ticket, load
from worker.knowledge import TOPICS, Entry, read_all

EXPECTED = {
    "dev": {"normal": 27, "no_answer": 9, "difficult": 9},
    "hidden": {"normal": 9, "no_answer": 3, "difficult": 3},
}
URGENCIES = ("low", "normal", "high")


def find_problems(sets: dict[str, list[Ticket]], entries: list[Entry]) -> list[str]:
    problems = []
    for split, tickets in sets.items():
        found = Counter(t.type for t in tickets)
        if found != EXPECTED[split]:
            problems.append(f"{split}: expected {EXPECTED[split]}, found {dict(found)}")

    tickets = [t for split in sets.values() for t in split]
    for field in ("id", "body"):
        values = Counter(getattr(t, field) for t in tickets)
        problems += [f"duplicate {field}: {value}" for value, n in values.items() if n > 1]

    sources = {e.source for e in entries}
    for t in tickets:
        if not t.topics or not set(t.topics) <= set(TOPICS):
            problems.append(f"{t.id}: wrong topic {t.topics}")
        if t.urgency not in URGENCIES:
            problems.append(f"{t.id}: wrong urgency {t.urgency}")
        if missing := set(t.sources) - sources:
            problems.append(f"{t.id}: unknown source {sorted(missing)}")
        if t.needs_person and (t.sources or t.key_facts or not t.reason):
            problems.append(f"{t.id}: needs a person, so it needs a reason and no sources or key facts")
        if not t.needs_person and not (t.sources and t.key_facts):
            problems.append(f"{t.id}: needs sources and key facts")
    return problems


def most_similar(tickets: list[Ticket]) -> list[tuple[float, str, str]]:
    """For each test ticket, the closest customer message in the solved and test tickets."""
    from worker.embeddings import get_model

    solved = [e for e in read_all() if e.kind == "solved"]
    messages = [(t.id, f"{t.subject}\n{t.body}") for t in tickets]
    messages += [(e.source, f"{e.title}\n{e.content.split(chr(10) + 'Reply: ')[0].removeprefix('Customer: ')}") for e in solved]
    vectors = get_model().encode([text for _, text in messages], normalize_embeddings=True, show_progress_bar=False)
    scores = vectors[: len(tickets)] @ vectors.T
    result = []
    for i, row in enumerate(scores):
        row[i] = -1  # not itself
        result.append((float(row.max()), messages[i][0], messages[int(row.argmax())][0]))
    return sorted(result, reverse=True)


def main() -> None:
    sets = {split: load(split) for split in FILES}
    problems = find_problems(sets, read_all())
    for problem in problems:
        print("PROBLEM", problem)

    tickets = [t for split in sets.values() for t in split]
    print("Closest messages (1.00 = the same). Read them to make sure none is a copy:")
    for score, first, second in most_similar(tickets)[:10]:
        print(f"  {score:.2f}  {first}  {second}")

    print(f"{len(tickets)} tickets, {sum(t.reviewed for t in tickets)} reviewed, {len(problems)} problems")
    raise SystemExit(bool(problems))


if __name__ == "__main__":
    main()
