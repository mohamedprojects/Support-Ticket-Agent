from evaluation.metrics import Result, mistakes, score
from evaluation.tickets import Ticket


def ticket(id, needs_person=False, sources=("returns",)):
    return Ticket(id, "normal", "S", "B", ["delivery", "order"], "high", needs_person, list(sources), ["fact"], [], True)


def result(id, topic="order", urgency="high", body="Hello", found=("returns", "refunds")):
    return Result(id, topic, urgency, body, None if body else "Because.", list(found), [])


def test_scores():
    tickets = [ticket("a"), ticket("b"), ticket("c", True, ()), ticket("d", True, ()), ticket("not-run")]
    results = {
        "a": result("a"),
        "b": result("b", topic="other", body=None, found=["refunds"]),  # wrong topic, source, needless handoff
        "c": result("c", urgency="low"),  # wrong urgency, and drafted when a person was needed
        "d": result("d", body=None),
    }
    assert [(s.good, s.total) for s in score(tickets, results)] == [(3, 4), (3, 4), (1, 2), (1, 2), (1, 2)]
    text = " ".join(mistakes(tickets, results))
    assert "b: topic other" in text and "c: urgency low" in text
    assert "c: MISSED HANDOFF" in text and "b: needless handoff" in text and "d:" not in text
