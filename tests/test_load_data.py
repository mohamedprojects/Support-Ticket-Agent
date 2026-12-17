"""Uses the local database. Everything is cancelled at the end of each test."""

import psycopg
import pytest

from scripts import load_data
from worker.config import get_settings
from worker.knowledge import Entry

A = Entry("test-a", "article", "other", "Title A", "Content A")
B = Entry("test-b", "solved", "other", "Title B", "Content B")


@pytest.fixture
def conn(monkeypatch):
    monkeypatch.setattr(load_data, "embed_documents", lambda texts: ["[" + ",".join(["0.1"] * 384) + "]"] * len(texts))
    connection = psycopg.connect(get_settings().database_url)
    connection.execute("DELETE FROM public.knowledge")
    yield connection
    connection.rollback()
    connection.close()


def test_loading_twice_changes_nothing(conn):
    assert load_data.load(conn, [A, B]) == (2, 0)
    assert load_data.load(conn, [A, B]) == (0, 0)


def test_changed_and_removed_entries(conn):
    load_data.load(conn, [A, B])
    changed = Entry("test-a", "article", "other", "Title A", "New content")
    assert load_data.load(conn, [changed]) == (1, 1)
    assert conn.execute("SELECT source, content FROM public.knowledge").fetchall() == [("test-a", "New content")]


def test_learned_replies_are_kept(conn):
    conn.execute("INSERT INTO public.knowledge (kind, topic, title, content) VALUES ('solved', 'other', 'T', 'Learned')")
    load_data.load(conn, [A])
    load_data.load(conn, [])
    assert conn.execute("SELECT content FROM public.knowledge").fetchall() == [("Learned",)]
