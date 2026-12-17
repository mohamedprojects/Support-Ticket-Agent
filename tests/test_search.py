from worker.search import Found, merge


def entry(i):
    return Found(i, "article", None, f"Title {i}", "Content")


def test_an_entry_in_both_rankings_comes_first():
    assert [e.id for e in merge([entry(1), entry(2)], [entry(3), entry(2)])] == [2, 1, 3]
