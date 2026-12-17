"""Uses the real queue of the local database. Each test removes what it created.
"""

import uuid

import psycopg
import pytest

from worker import jobs
from worker.config import get_settings
from worker.graph import Outcome
from worker.learn import Learned
from worker.llm import LLMUnavailable

GOOD = Outcome("delivery", "high", "Hello", None, [{"id": 1}], ["Sorted"])


@pytest.fixture
def conn(monkeypatch):
    # A queue of its own, so a running worker never takes the test tickets
    queue = f"test_{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(jobs, "QUEUE", queue)
    monkeypatch.setattr(jobs, "RETRY_AFTER", 0)
    user = uuid.uuid4()
    with psycopg.connect(get_settings().database_url) as connection:
        connection.execute("SELECT pgmq.create(%s)", (queue,))
        connection.execute("INSERT INTO auth.users (id, email) VALUES (%s, %s)", (user, f"{user}@test.invalid"))
        connection.commit()
        connection.user = user
        yield connection
        connection.rollback()
        connection.execute("SELECT pgmq.drop_queue(%s)", (queue,))
        connection.execute("DELETE FROM auth.users WHERE id = %s", (user,))
        connection.commit()


def add_ticket(conn, kind="draft"):
    ticket_id = conn.execute(
        "INSERT INTO public.ticket (customer_id, subject, body) VALUES (%s, 'Test', 'A test ticket') RETURNING id",
        (conn.user,),
    ).fetchone()[0]
    # Move the job from the real queue to the test queue, before anybody else can see it
    conn.execute("DELETE FROM pgmq.q_ticket_jobs WHERE (message->>'ticket_id')::bigint = %s", (ticket_id,))
    conn.execute("SELECT pgmq.send(%s, jsonb_build_object('type', %s::text, 'ticket_id', %s::bigint))", (jobs.QUEUE, kind, ticket_id))
    conn.commit()
    return ticket_id


def state(conn, ticket_id):
    row = conn.execute(
        "SELECT t.status, d.body, d.reason FROM public.ticket t LEFT JOIN public.draft d ON d.ticket_id = t.id WHERE t.id = %s",
        (ticket_id,),
    ).fetchone()
    waiting = conn.execute(f"SELECT count(*) FROM pgmq.q_{jobs.QUEUE}").fetchone()[0]
    return (*row, waiting)


def fail(subject, body):
    raise ValueError("test")


def test_a_ticket_gets_its_draft_and_the_job_ends(conn):
    ticket = add_ticket(conn)
    assert jobs.handle_next(conn, lambda subject, body: GOOD)
    assert state(conn, ticket) == ("ready", "Hello", None, 0)
    assert not jobs.handle_next(conn, fail)  # the queue is empty


def test_the_result_is_saved_at_once(conn):
    """Even when the answer used the same connection to search, like the real worker."""
    ticket = add_ticket(conn)

    def answer(subject, body):
        conn.execute("SELECT 1")
        return GOOD

    jobs.handle_next(conn, answer)
    with psycopg.connect(get_settings().database_url) as other:
        assert state(other, ticket) == ("ready", "Hello", None, 0)


def test_an_error_is_retried(conn):
    ticket = add_ticket(conn)
    jobs.handle_next(conn, fail)
    assert state(conn, ticket) == ("new", None, None, 1)
    jobs.handle_next(conn, lambda subject, body: GOOD)
    assert state(conn, ticket) == ("ready", "Hello", None, 0)


def test_a_ticket_that_always_fails_goes_to_a_person(conn):
    ticket = add_ticket(conn)
    for _ in range(3):
        jobs.handle_next(conn, fail)
    assert state(conn, ticket) == ("needs_person", None, "The AI failed 3 times on this ticket.", 0)


def test_a_ticket_that_always_crashes_the_worker_goes_to_a_person(conn, monkeypatch):
    class Crash(BaseException):
        pass

    def crash(subject, body):
        raise Crash

    monkeypatch.setattr(jobs, "HIDDEN_FOR", 0)
    ticket = add_ticket(conn)
    for _ in range(3):
        with pytest.raises(Crash):
            jobs.handle_next(conn, crash)
        conn.rollback()
    assert state(conn, ticket)[0] == "new"
    jobs.handle_next(conn, crash)  # not called a fourth time
    assert state(conn, ticket)[0] == "needs_person"


def test_an_answered_ticket_is_left_alone(conn):
    ticket = add_ticket(conn)
    conn.execute("UPDATE public.ticket SET status = 'answered' WHERE id = %s", (ticket,))
    jobs.handle_next(conn, fail)
    assert state(conn, ticket) == ("answered", None, None, 0)


# ---------- Learning ----------


@pytest.fixture
def answered(conn, monkeypatch):
    """An answered ticket with a learning job."""
    monkeypatch.setattr(jobs, "embed_documents", lambda texts: ["[" + ",".join(["0.1"] * 384) + "]"])
    ticket = add_ticket(conn, kind="learn")
    conn.execute("UPDATE public.ticket SET status = 'answered' WHERE id = %s", (ticket,))
    conn.execute("INSERT INTO public.draft (ticket_id, topic) VALUES (%s, 'payment')", (ticket,))
    conn.execute("INSERT INTO public.reply (ticket_id, body) VALUES (%s, 'Our reply')", (ticket,))
    conn.commit()
    return ticket


def examples(conn, ticket_id):
    return conn.execute(
        "SELECT kind, topic, title, content, source FROM public.knowledge WHERE ticket_id = %s", (ticket_id,)
    ).fetchall()


def test_an_approved_reply_becomes_an_example(conn, answered):
    seen = []

    def learn(case):
        seen.append(case)
        return Learned("Title", "Content")

    assert not jobs.handle_next(conn, fail)  # it isn't a draft job
    assert jobs.learn_next(conn, learn)
    assert (seen[0].body, seen[0].reply, seen[0].email) == ("A test ticket", "Our reply", f"{conn.user}@test.invalid")
    assert examples(conn, answered) == [("solved", "payment", "Title", "Content", None)]
    assert not jobs.learn_next(conn, learn)  # the job ended


def test_deleting_the_ticket_deletes_the_example(conn, answered):
    jobs.learn_next(conn, lambda case: Learned("Title", "Content"))
    conn.execute("DELETE FROM public.ticket WHERE id = %s", (answered,))
    assert examples(conn, answered) == []


def test_learning_that_always_fails_saves_nothing_and_ends(conn, answered):
    def broken(case):
        raise ValueError("test")

    for _ in range(3):
        assert jobs.learn_next(conn, broken)
    assert not jobs.learn_next(conn, broken)
    assert examples(conn, answered) == []
    assert state(conn, answered)[0] == "answered"


def test_learning_waits_while_gemini_is_not_available(conn, answered, monkeypatch):
    monkeypatch.setattr(jobs, "LEARN_AGAIN_AFTER", 0)

    def limit_reached(case):
        raise LLMUnavailable("test")

    for _ in range(5):  # more than the 3 attempts of a normal error
        assert jobs.learn_next(conn, limit_reached)
    assert jobs.learn_next(conn, lambda case: Learned("Title", "Content"))
    assert len(examples(conn, answered)) == 1
