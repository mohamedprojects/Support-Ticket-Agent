"""The AI worker. Waits for new tickets and prepares a draft for each one.

    python -m worker.main

Stop it with Ctrl+C. Tickets sent while it is stopped wait in the queue.
"""

import logging
import time

import psycopg

from worker.config import get_settings
from worker.embeddings import get_model
from worker.graph import build_graph, run
from worker.jobs import handle_next
from worker.llm import get_llm
from worker.search import search

log = logging.getLogger("worker")
WAIT = 2  # seconds between two looks at an empty queue
RECONNECT_AFTER = 5


def work(llm) -> None:
    with psycopg.connect(get_settings().database_url) as conn:

        def find(text: str):
            found = search(conn, text)
            conn.commit()  # don't keep a transaction open while Gemini answers
            return found

        graph = build_graph(llm, find)
        log.info("Waiting for tickets. Stop with Ctrl+C.")
        while True:
            if not handle_next(conn, lambda subject, body: run(graph, subject, body)):
                time.sleep(WAIT)


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    log.setLevel(logging.INFO)
    log.info("Starting...")
    llm = get_llm()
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
