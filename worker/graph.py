"""The workflow for one ticket: sort, search, draft and check.

    sort -> search -> draft -> check -> ready for review
      |                 |  ^     |
      |                 |  '-----'  one retry if the checks fail
      '-----------------'---------> needs a person
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from worker.checks import find_problems
from worker.llm import LLM
from worker.prompts import DRAFT, HANDOFF_REASONS, RETRY, SORT, Draft, Sorting, sources_text, ticket_text
from worker.search import Found

MAX_DRAFTS = 2


class State(TypedDict, total=False):
    ticket: str
    query: str
    sorting: Sorting
    found: list[Found]
    draft: Draft
    drafts: int
    problems: list[str]
    reason: str  # set when a person is needed
    trace: list[str]


@dataclass(frozen=True)
class Outcome:
    topic: str
    urgency: str
    body: str | None  # empty when a person is needed
    reason: str | None
    sources: list[dict] = field(default_factory=list)
    trace: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        return "ready" if self.body else "needs_person"


def build_graph(llm: LLM, search: Callable[[str], list[Found]]):
    def sort(state: State) -> State:
        sorting = llm.ask(SORT.format(ticket=state["ticket"]), Sorting)
        update: State = {"sorting": sorting, "trace": [f"Sorted: {sorting.topic}, {sorting.urgency}"]}
        if sorting.handoff != "none":
            update["reason"] = HANDOFF_REASONS[sorting.handoff]
        return update

    def find(state: State) -> State:
        found = search(state["query"])
        names = ", ".join(f.title for f in found) or "nothing"
        return {"found": found, "trace": state["trace"] + [f"Found: {names}"]}

    def write(state: State) -> State:
        prompt = DRAFT.format(sources=sources_text(state["found"]), ticket=state["ticket"])
        if state.get("problems"):
            problems = "\n".join(f"- {p}" for p in state["problems"])
            prompt += RETRY.format(draft=state["draft"].reply, problems=problems)
        draft = llm.ask(prompt, Draft)
        count = state.get("drafts", 0) + 1
        update: State = {"draft": draft, "drafts": count, "trace": state["trace"] + [f"Draft {count}: {draft.reasoning}"]}
        if not draft.can_answer:
            update["reason"] = f"The sources don't contain the answer. {draft.reasoning}"
        return update

    def check(state: State) -> State:
        problems = find_problems(state["draft"], state["found"], state["ticket"])
        result = " ".join(problems) or "passed"
        update: State = {"problems": problems, "trace": state["trace"] + [f"Checks: {result}"]}
        if problems and state["drafts"] >= MAX_DRAFTS:
            update["reason"] = f"The draft didn't pass the automatic checks. {result}"
        return update

    def stop_or(next_node: str):
        return lambda state: END if state.get("reason") else next_node

    graph = StateGraph(State)
    for name, node in (("sort", sort), ("search", find), ("draft", write), ("check", check)):
        graph.add_node(name + "_step", node)
    graph.add_edge(START, "sort_step")
    graph.add_conditional_edges("sort_step", stop_or("search_step"), ["search_step", END])
    graph.add_edge("search_step", "draft_step")
    graph.add_conditional_edges("draft_step", stop_or("check_step"), ["check_step", END])
    graph.add_conditional_edges(
        "check_step",
        lambda state: "draft_step" if state["problems"] and not state.get("reason") else END,
        ["draft_step", END],
    )
    return graph.compile()


def run(graph, subject: str, body: str) -> Outcome:
    state = graph.invoke({"ticket": ticket_text(subject, body), "query": f"{subject}\n{body}"})
    used = state["draft"].sources if "draft" in state else []
    sources = [
        {"id": f.id, "kind": f.kind, "source": f.source, "title": f.title, "content": f.content, "used": f"S{n}" in used}
        for n, f in enumerate(state.get("found", []), 1)
    ]
    reason = state.get("reason")
    return Outcome(
        topic=state["sorting"].topic,
        urgency=state["sorting"].urgency,
        body=None if reason else state["draft"].reply.strip(),
        reason=reason,
        sources=sources,
        trace=state["trace"],
    )
