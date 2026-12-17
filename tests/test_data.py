from dataclasses import replace

from evaluation.check_tickets import find_problems
from evaluation.tickets import FILES, load
from worker.knowledge import TOPICS, read_all, read_articles, read_solved


def test_articles_and_solved_tickets_are_complete():
    articles, solved = read_articles(), read_solved()
    assert (len(articles), len(solved)) == (8, 80)
    entries = articles + solved
    assert len({e.source for e in entries}) == len({e.content for e in entries}) == 88
    assert all(e.topic in TOPICS and e.title and e.content for e in entries)
    assert not any("topic:" in a.content or a.title.startswith("#") for a in articles)


def test_notes_about_old_rules_are_not_searchable():
    assert not any("Old rule" in e.content for e in read_all())


def test_test_tickets_have_no_problems():
    assert find_problems({split: load(split) for split in FILES}, read_all()) == []


def test_wrong_labels_are_found():
    sets = {split: load(split) for split in FILES}
    first = sets["dev"][0]
    sets["dev"][0] = replace(first, topics=["shoes"], urgency="huge", sources=["nothing"])
    problems = " ".join(find_problems(sets, read_all()))
    assert all(word in problems for word in ("wrong topic", "wrong urgency", "unknown source"))
