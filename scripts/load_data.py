"""Load the help articles and solved tickets, with embeddings. Safe to run again.

Only new or changed entries are embedded. Entries removed from the files are removed from the
database. Replies learned from real use (without a source) are never touched.

    python -m scripts.load_data
"""

import psycopg

from worker.config import get_settings
from worker.embeddings import embed_documents
from worker.knowledge import Entry, read_all

UPSERT = """
INSERT INTO public.knowledge (source, kind, topic, title, content, embedding)
VALUES (%s, %s, %s, %s, %s, %s::extensions.vector)
ON CONFLICT (source) DO UPDATE
SET kind = EXCLUDED.kind, topic = EXCLUDED.topic, title = EXCLUDED.title,
    content = EXCLUDED.content, embedding = EXCLUDED.embedding
"""


def load(conn: psycopg.Connection, entries: list[Entry]) -> tuple[int, int]:
    """Returns how many entries were saved and how many were removed."""
    stored = {
        row[0]: row[1:]
        for row in conn.execute(
            "SELECT source, kind, topic, title, content FROM public.knowledge"
            " WHERE source IS NOT NULL AND embedding IS NOT NULL"
        )
    }
    changed = [e for e in entries if stored.get(e.source) != (e.kind, e.topic, e.title, e.content)]
    if changed:
        vectors = embed_documents([f"{e.title}\n{e.content}" for e in changed])
        with conn.cursor() as cursor:
            cursor.executemany(
                UPSERT,
                [(e.source, e.kind, e.topic, e.title, e.content, v) for e, v in zip(changed, vectors, strict=True)],
            )
    removed = conn.execute(
        "DELETE FROM public.knowledge WHERE source IS NOT NULL AND source <> ALL(%s)",
        ([e.source for e in entries],),
    ).rowcount
    return len(changed), removed


def main() -> None:
    with psycopg.connect(get_settings().database_url) as conn:
        saved, removed = load(conn, read_all())
        print(f"{saved} saved, {removed} removed")
        for kind, count in conn.execute("SELECT kind, count(*) FROM public.knowledge GROUP BY kind ORDER BY kind"):
            print(f"{kind}: {count} in the database")


if __name__ == "__main__":
    main()
