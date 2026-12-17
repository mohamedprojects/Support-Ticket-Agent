"""Finds the help articles and solved tickets closest to a ticket, by meaning (vectors).

Articles and solved tickets are searched separately. Otherwise the 80 short solved tickets
would push the 8 articles, which hold the official rules, out of the results.

A second search by words, merged with the first, found the right article less often.
It is kept only to compare scores: see evaluation/RESULTS.md.
"""

from dataclasses import dataclass
from typing import Literal

import psycopg
from psycopg.rows import class_row

from worker.embeddings import embed_search

Mode = Literal["meaning", "hybrid"]
LIMITS = {"article": 3, "solved": 3}  # entries given to Gemini
CANDIDATES = 10  # from each ranking, before merging
RRF_K = 60  # usual value: lowers the advantage of the very first ranks


@dataclass(frozen=True)
class Found:
    id: int
    kind: str
    source: str | None  # empty for replies learned from real use
    title: str
    content: str


def search(
    conn: psycopg.Connection,
    text: str,
    kinds: tuple[str, ...] = ("article", "solved"),
    mode: Mode = "meaning",
    limits: dict[str, int] = LIMITS,
) -> list[Found]:
    vector = embed_search(text)
    results = []
    for kind in kinds:
        ranking = _by_meaning(conn, vector, kind)
        if mode == "hybrid":
            ranking = merge(ranking, _by_words(conn, text, kind))
        results += ranking[: limits[kind]]
    return results


def merge(*rankings: list[Found]) -> list[Found]:
    """Reciprocal rank fusion: add 1 / (60 + rank) from each ranking."""
    scores: dict[int, float] = {}
    entries = {e.id: e for ranking in rankings for e in ranking}
    for ranking in rankings:
        for rank, entry in enumerate(ranking, 1):
            scores[entry.id] = scores.get(entry.id, 0) + 1 / (RRF_K + rank)
    return [entries[i] for i in sorted(scores, key=lambda i: (-scores[i], i))]


def _by_meaning(conn, vector: str, kind: str) -> list[Found]:
    with conn.cursor(row_factory=class_row(Found)) as cursor:
        return cursor.execute(
            """SELECT id, kind, source, title, content FROM public.knowledge
               WHERE kind = %s AND embedding IS NOT NULL
               ORDER BY embedding OPERATOR(extensions.<=>) %s::extensions.vector, id LIMIT %s""",
            (kind, vector, CANDIDATES),
        ).fetchall()


def _by_words(conn, text: str, kind: str) -> list[Found]:
    """An entry scores more for each ticket word it has, and rare words count more."""
    with conn.cursor(row_factory=class_row(Found)) as cursor:
        return cursor.execute(
            """WITH candidate AS MATERIALIZED (
                   SELECT id, search FROM public.knowledge WHERE kind = %(kind)s
               ), word AS (
                   SELECT quote_literal(w)::tsquery AS query
                   FROM unnest(tsvector_to_array(to_tsvector('english', %(text)s))) w
               ), weight AS (
                   SELECT query, ln((SELECT count(*) FROM candidate)::float / count(*)) AS value
                   FROM word JOIN candidate ON search @@ query GROUP BY query
               ), best AS (
                   SELECT id, sum(value) AS score FROM candidate JOIN weight ON search @@ query
                   GROUP BY id HAVING sum(value) > 0
                   ORDER BY score DESC, id LIMIT %(limit)s
               )
               SELECT k.id, k.kind, k.source, k.title, k.content
               FROM public.knowledge k JOIN best USING (id) ORDER BY best.score DESC, id""",
            {"kind": kind, "text": text, "limit": CANDIDATES},
        ).fetchall()
