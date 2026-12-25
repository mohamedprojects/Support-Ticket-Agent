"""The AI worker. Prepares a draft for each new ticket, and learns from the replies marked as examples.

    python -m worker.main

Stop it with Ctrl+C. Tickets sent while it is stopped wait in the queue.
"""

import logging
import time

import psycopg

from worker.config import LOCAL_HOSTS, get_settings
from worker.embeddings import get_model
from worker.graph import build_graph, run
from worker.jobs import handle_next, learn_next
from worker.learn import make_example
from worker.llm import get_worker_llm
from worker.search import search

log = logging.getLogger("worker")
WAIT = 2  # seconds between two looks at an empty queue
RECONNECT_AFTER = 5


def describe(host: str) -> str:
    """Says which database is used, so tickets never wait in the other one unnoticed."""
    if host in LOCAL_HOSTS:
        return f"LOCAL database ({host}). For the online one, start with USE_ONLINE=1."
    return f"ONLINE database ({host})."


def work(llm) -> None:
    with psycopg.connect(get_settings().database_url) as conn:
        log.info("Connected to the %s", describe(conn.info.host))

        def find(text: str):
            found = search(conn, text)
            conn.commit()  # don't keep a transaction open while Gemini answers
            return found

        graph = build_graph(llm, find)
        log.info("Waiting for tickets. Stop with Ctrl+C.")
        while True:
            # Customers who are waiting come first. Learning happens when no ticket is waiting.
            if handle_next(conn, lambda subject, body: run(graph, subject, body)):
                continue
            if not learn_next(conn, lambda case: make_example(llm, case)):
                time.sleep(WAIT)


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    log.setLevel(logging.INFO)
    log.info("Starting...")
    llm = get_worker_llm()
    get_model()  # load it now, not during the first ticket
    while True:
        try:
            work(llm)
        except psycopg.OperationalError:
            log.warning("No connection to the database. Next try in %s seconds.", RECONNECT_AFTER)
            time.sleep(RECONNECT_AFTER)
        except KeyboardInterrupt:
            log.info("Stopped.")
            return


if __name__ == "__main__":
    main()
