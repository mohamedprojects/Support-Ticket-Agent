"""Cleaning of personal details. The fake Gemini returns the worst case: a text that still has all of them."""

import pytest

from worker.learn import Case, Example, LearningFailed, clean, find_names, make_example

CASE = Case(
    subject="Refund for Anna Müller",
    body=(
        "Hello,\nMy name is Anna Müller and I returned order ZZ-48213 on Monday. I live at 12 Baker Street, and you can "
        "call me on +33 6 12 34 56 78 or write to anna.private@mail.example.\nHow long does a refund take?\n"
        "Best regards,\nAnna"
    ),
    reply=(
        "Hello Anna,\n\nWe refund order ZZ-48213 within 5 working days. Your bank can need 5 more. A return costs €3.90, "
        "and the limit is 14:00.\n\nZZZ Store support"
    ),
    email="anna.mueller@example.com",
)
PRIVATE = ["Anna", "Müller", "48213", "Baker", "12 34", "anna.private", "mail.example"]


class FakeLLM:
    def __init__(self, example):
        self.example, self.prompt = example, ""

    def ask(self, prompt, schema):
        self.prompt = prompt
        return self.example


def test_nothing_private_is_saved_even_if_the_ai_forgets_everything():
    llm = FakeLLM(Example(title=CASE.subject, question=CASE.body, reply=CASE.reply))
    learned = make_example(llm, CASE)
    for text in (learned.title, learned.content, llm.prompt):
        assert [p for p in PRIVATE if p in text] == []


def test_the_rules_are_kept():
    text = clean(CASE.reply, find_names(CASE))
    for rule in ("within 5 working days", "€3.90", "14:00", "ZZZ Store support"):
        assert rule in text


@pytest.mark.parametrize(
    "text",
    [
        "Pickup points keep packages for 10 days.",
        "Refunds take 5 - 10 working days, and orders of €50 or more ship free.",
        "Our devices need 220 to 240 volts.",
        "Open Settings, then Privacy, then Delete my account.",
    ],
)
def test_normal_sentences_are_not_changed(text):
    assert clean(text, find_names(CASE)) == text


@pytest.mark.parametrize(
    "text",
    ["tom@mail.example", "https://example.com/u/tom", "0612345678", "06.12.34.56.78", "#4521", "ZZ 51877", "4970101234567890",
     "5 rue des Lilas", "Hauptstraße 5"],
)
def test_each_kind_of_detail_is_removed(text):
    cleaned = clean(f"Contact: {text}", set())
    assert text not in cleaned and "[" in cleaned


def test_shop_words_are_not_names():
    case = Case("Hi", "Hello ZZZ Store team,\nthanks,\nTom", "Hello there,", "shop@example.com")
    assert find_names(case) == {"Tom", "Shop"}


@pytest.mark.parametrize(
    "body", ["hi, my name is tom and tom is angry. Call TOM.", "Where is it? Tom asked twice.\nthanks\ntom", "I'm Tom. TOM!"]
)
def test_names_in_any_letter_case(body):
    text = clean(body, find_names(Case("Hi", body, "Hello", "customer1@example.com")))
    assert "tom" not in text.lower()


def test_the_demo_address_does_not_hide_the_word_customer():
    assert find_names(Case("Hi", "Where is it?", "Hello", "customer1@example.com")) == set()


def test_an_invented_number_is_refused():
    with pytest.raises(LearningFailed, match="numbers"):
        make_example(FakeLLM(Example(title="Refund", question="When?", reply="Within 30 days.")), CASE)
