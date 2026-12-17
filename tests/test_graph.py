"""The workflow with a fake Gemini: it returns prepared answers, in order."""

from worker.graph import build_graph, run
from worker.prompts import Draft, Sorting
from worker.search import Found

FOUND = [Found(1, "article", "refunds", "Refunds", "We refund within 5 working days.")]
SORTED = Sorting(topic="return_refund", urgency="low", handoff="none")


def draft(reply, can_answer=True):
    return Draft(reasoning="Because.", can_answer=can_answer, sources=["S1"] if can_answer else [], reply=reply)


def run_with(*answers):
    answers, prompts = list(answers), []

    class FakeLLM:
        def ask(self, prompt, schema):
            prompts.append(prompt)
            answer = answers.pop(0)
            assert isinstance(answer, schema)
            return answer

    outcome = run(build_graph(FakeLLM(), lambda text: FOUND), "Refund", "How long does it take?")
    assert not answers, "some prepared answers were not used"
    return outcome, prompts


def test_a_good_draft_is_ready_for_review():
    outcome, _ = run_with(SORTED, draft("Within 5 working days."))
    assert (outcome.status, outcome.body, outcome.reason) == ("ready", "Within 5 working days.", None)
    assert outcome.sources[0]["source"] == "refunds" and outcome.sources[0]["used"]


def test_a_bad_draft_is_corrected_once():
    outcome, prompts = run_with(SORTED, draft("Within 9 days."), draft("Within 5 working days."))
    assert outcome.status == "ready"
    assert "Within 9 days." in prompts[2] and "aren't in the sources" in prompts[2]


def test_two_bad_drafts_need_a_person():
    outcome, _ = run_with(SORTED, draft("Within 9 days."), draft("Within 8 days."))
    assert (outcome.status, outcome.body) == ("needs_person", None)
    assert "automatic checks" in outcome.reason


def test_no_answer_in_the_sources_needs_a_person():
    outcome, _ = run_with(SORTED, draft("", can_answer=False))
    assert outcome.status == "needs_person" and "don't contain" in outcome.reason


def test_danger_goes_to_a_person_without_a_draft():
    outcome, prompts = run_with(Sorting(topic="product", urgency="high", handoff="danger"))
    assert outcome.status == "needs_person" and outcome.urgency == "high"
    assert len(prompts) == 1
