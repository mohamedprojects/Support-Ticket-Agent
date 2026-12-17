"""Scores one version of the worker on the test tickets.

    python -m evaluation.run_eval C
    python -m evaluation.run_eval C --name C-new-prompt --limit 10

Versions: A = no search, B = help articles, C = help articles and solved tickets.
It can be stopped and started again: Gemini's answers are saved, so nothing is asked twice.
The hidden tickets are for the final score only (step 8): they need --hidden.
"""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

import psycopg

from evaluation.baseline import run_alone
from evaluation.metrics import Result, mistakes, score
from evaluation.tickets import load
from worker.config import get_settings
from worker.graph import build_graph, run
from worker.llm import LLMUnavailable, get_llm
from worker.search import LIMITS, search

RUNS = Path(__file__).parent / "runs"
KINDS = {"A": (), "B": ("article",), "C": ("article", "solved")}


def save(name: str, results: dict[str, Result]) -> None:
    RUNS.mkdir(exist_ok=True)
    text = json.dumps([asdict(r) for r in results.values()], ensure_ascii=False, indent=1)
    (RUNS / f"{name}.json").write_text(text + "\n", encoding="utf-8", newline="\n")


def read(name: str) -> dict[str, Result]:
    rows = json.loads((RUNS / f"{name}.json").read_text(encoding="utf-8"))
    return {row["ticket"]: Result(**row) for row in rows}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("version", choices=KINDS)
    parser.add_argument("--name", help="name of the saved run (default: the version)")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--every", type=int, default=1, help="3 = every third ticket, for a small mix of all types")
    parser.add_argument("--mode", choices=["meaning", "hybrid"], default="meaning")
    parser.add_argument("--articles", type=int, default=LIMITS["article"])
    parser.add_argument("--llm", choices=["gemini", "groq"], default="gemini")
    parser.add_argument("--hidden", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    tickets = load("hidden" if args.hidden else "dev")[:: args.every][: args.limit]
    llm, results = get_llm(args.llm), {}
    limits = LIMITS | {"article": args.articles}
    with psycopg.connect(get_settings().database_url, autocommit=True) as conn:
        # Replies learned from real use would change the scores, so they must not be there
        if conn.execute("SELECT count(*) FROM public.knowledge WHERE source IS NULL").fetchone()[0]:
            raise SystemExit("The database has learned replies. Run the tests on a clean database.")

        def find(text: str):
            return search(conn, text, KINDS[args.version], args.mode, limits)

        graph = build_graph(llm, find)
        for number, t in enumerate(tickets, 1):
            try:
                if args.version == "A":
                    outcome = run_alone(llm, t.subject, t.body)
                else:
                    outcome = run(graph, t.subject, t.body)
            except LLMUnavailable as error:
                print(f"\nStopped at {t.id}: {error}")
                break
            found = [f.source for f in find(f"{t.subject}\n{t.body}")]
            results[t.id] = Result(
                t.id, outcome.topic, outcome.urgency, outcome.body, outcome.reason, found, outcome.trace
            )
            print(f"{number}/{len(tickets)} {t.id}: {outcome.status}", flush=True)

    name = args.name or (args.version if args.llm == "gemini" else f"{args.version}-{args.llm}")
    save(name + ("-hidden" if args.hidden else ""), results)
    print(f"\n{name}: {len(results)} of {len(tickets)} tickets, {llm.calls} {llm.name} calls")
    print(*score(tickets, results), sep="\n")
    print("\nMistakes", *mistakes(tickets, results), sep="\n")


if __name__ == "__main__":
    main()
