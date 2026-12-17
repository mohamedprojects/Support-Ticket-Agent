"""Takes jobs from the queue and saves the results.

A job stays in the queue until its result is saved. While one worker handles it, it is hidden from
the others for a while. If the worker crashes, the job becomes visible again and is tried again.
"""

import json
import logging
from collections.abc import Callable

import psycopg

from worker.embeddings import embed_documents
from worker.graph import Outcome
from worker.learn import Case, Learned, Learner
from worker.llm import LLMUnavailable

log = logging.getLogger("worker")

QUEUE = "ticket_jobs"
HIDDEN_FOR = 120  # seconds: how long a crashed job waits before the next attempt
RETRY_AFTER = 30  # seconds: the wait after a normal error
LEARN_AGAIN_AFTER = 3600  # seconds: learning isn't urgent, so it waits while Gemini's limit is reached
MAX_ATTEMPTS = 3
GAVE_UP = Outcome("other", "normal", None, f"The AI failed {MAX_ATTEMPTS} times on this ticket.")


def handle_next(conn: psycopg.Connection, answer: Callable[[str, str], Outcome]) -> bool:
    """Prepare the draft of one ticket. Returns False if none is waiting."""
    job = _take(conn, "draft")
    if job is None:
        return False

    msg_id, attempt, ticket_id = job
    ticket = conn.execute(
        "SELECT subject, body FROM public.ticket WHERE id = %s AND status = 'new'", (ticket_id,)
    ).fetchone()
    conn.commit()
    if ticket is None:  # deleted or already handled
        _finish(conn, msg_id)
        conn.commit()
        return True

    if attempt > MAX_ATTEMPTS:  # the worker crashed every time
        save(conn, msg_id, ticket_id, GAVE_UP)
        return True

    log.info("Ticket %s: attempt %s", ticket_id, attempt)
    try:
        outcome = answer(*ticket)
    except psycopg.OperationalError:
        raise  # the database is gone, so nothing can be saved: the job comes back later
    except Exception as error:
        conn.rollback()
        # Only the type: the full message could contain the customer's text
        log.warning("Ticket %s: failed with %s", ticket_id, type(error).__name__)
        if attempt == MAX_ATTEMPTS:
            save(conn, msg_id, ticket_id, GAVE_UP)
        else:
            _retry_later(conn, msg_id)
        return True

    save(conn, msg_id, ticket_id, outcome)
    return True


def save(conn: psycopg.Connection, msg_id: int, ticket_id: int, outcome: Outcome) -> None:
    """Save everything together, or nothing: the draft, the status and the end of the job."""
    conn.commit()  # end any open transaction, so the next block is saved immediately
    with conn.transaction():
        updated = conn.execute(
            "UPDATE public.ticket SET status = %s WHERE id = %s AND status = 'new'", (outcome.status, ticket_id)
        ).rowcount
        if updated:
            conn.execute(
                """INSERT INTO public.draft (ticket_id, topic, urgency, body, reason, sources, trace)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (
                    ticket_id, outcome.topic, outcome.urgency, outcome.body, outcome.reason,
                    json.dumps(outcome.sources), json.dumps(outcome.trace),
                ),
            )
        _finish(conn, msg_id)
    log.info("Ticket %s: %s", ticket_id, outcome.status)


def learn_next(conn: psycopg.Connection, learn: Learner) -> bool:
    """Learn from one approved reply. Returns False if none is waiting."""
    job = _take(conn, "learn")
    if job is None:
        return False

    msg_id, attempt, ticket_id = job
    row = conn.execute(
        """SELECT t.subject, t.body, r.body, coalesce(u.email, ''), coalesce(d.topic, 'other')
           FROM public.ticket t JOIN public.reply r ON r.ticket_id = t.id
           JOIN auth.users u ON u.id = t.customer_id LEFT JOIN public.draft d ON d.ticket_id = t.id
           WHERE t.id = %s""",
        (ticket_id,),
    ).fetchone()
    conn.commit()
    if row is None or attempt > MAX_ATTEMPTS:  # the ticket was deleted, or the worker crashed every time
        _finish(conn, msg_id)
        conn.commit()
        return True

    *case, topic = row
    try:
        learned = learn(Case(*case))
        vector = embed_documents([f"{learned.title}\n{learned.content}"])[0]
    except psycopg.OperationalError:
        raise
    except LLMUnavailable:
        log.warning("Ticket %s: Gemini isn't available, learning waits", ticket_id)
        with conn.transaction():  # a new job, so this attempt doesn't count
            conn.execute(
                "SELECT pgmq.send(%s, %s::jsonb, %s)",
                (QUEUE, json.dumps({"type": "learn", "ticket_id": ticket_id}), LEARN_AGAIN_AFTER),
            )
            _finish(conn, msg_id)
        return True
    except Exception as error:
        conn.rollback()
        log.warning("Ticket %s: learning failed with %s", ticket_id, type(error).__name__)
        if attempt == MAX_ATTEMPTS:  # only an example is lost: the customer already has the reply
            _finish(conn, msg_id)
            conn.commit()
        else:
            _retry_later(conn, msg_id)
        return True

    save_example(conn, msg_id, ticket_id, topic, learned, vector)
    return True


def save_example(conn, msg_id: int, ticket_id: int, topic: str, learned: Learned, vector: str) -> None:
    conn.commit()
    with conn.transaction():
        conn.execute(
            """INSERT INTO public.knowledge (kind, ticket_id, topic, title, content, embedding)
               SELECT 'solved', id, %s, %s, %s, %s::extensions.vector FROM public.ticket WHERE id = %s
               ON CONFLICT (ticket_id) DO NOTHING""",
            (topic, learned.title, learned.content, vector, ticket_id),
        )
        _finish(conn, msg_id)
    log.info("Ticket %s: saved as an example", ticket_id)


def _take(conn: psycopg.Connection, kind: str) -> tuple[int, int, int] | None:
    """The next job of this kind: its id, the number of attempts and the ticket."""
    job = conn.execute(
        "SELECT msg_id, read_ct, (message->>'ticket_id')::bigint FROM pgmq.read(%s, %s, 1, %s::jsonb)",
        (QUEUE, HIDDEN_FOR, json.dumps({"type": kind})),
    ).fetchone()
    conn.commit()  # the job is now counted as tried, even if the worker crashes
    return job


def _retry_later(conn: psycopg.Connection, msg_id: int) -> None:
    conn.execute("SELECT pgmq.set_vt(%s, %s, %s)", (QUEUE, msg_id, RETRY_AFTER))
    conn.commit()


def _finish(conn: psycopg.Connection, msg_id: int) -> None:
    conn.execute("SELECT pgmq.delete(%s, %s::bigint)", (QUEUE, msg_id))
