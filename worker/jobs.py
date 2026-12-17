"""Takes jobs from the queue and saves the results.

A job stays in the queue until its result is saved. While one worker handles it, it is hidden from
the others for a while. If the worker crashes, the job becomes visible again and is tried again.
"""

import json
import logging
from collections.abc import Callable

import psycopg

from worker.graph import Outcome

log = logging.getLogger("worker")

QUEUE = "ticket_jobs"
HIDDEN_FOR = 120  # seconds: how long a crashed job waits before the next attempt
RETRY_AFTER = 30  # seconds: the wait after a normal error
MAX_ATTEMPTS = 3
GAVE_UP = Outcome("other", "normal", None, f"The AI failed {MAX_ATTEMPTS} times on this ticket.")


def handle_next(conn: psycopg.Connection, answer: Callable[[str, str], Outcome]) -> bool:
    """Handle one ticket. Returns False if the queue is empty."""
    # Only draft jobs for now. The learning jobs wait in the queue until step 7.
    job = conn.execute(
        "SELECT msg_id, read_ct, (message->>'ticket_id')::bigint FROM pgmq.read(%s, %s, 1, %s::jsonb)",
        (QUEUE, HIDDEN_FOR, json.dumps({"type": "draft"})),
    ).fetchone()
    conn.commit()  # the job is now counted as tried, even if the worker crashes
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
            conn.execute("SELECT pgmq.set_vt(%s, %s, %s)", (QUEUE, msg_id, RETRY_AFTER))
            conn.commit()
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


def _finish(conn: psycopg.Connection, msg_id: int) -> None:
    conn.execute("SELECT pgmq.delete(%s, %s::bigint)", (QUEUE, msg_id))
