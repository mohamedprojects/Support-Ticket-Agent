"""Checks a draft before an employee sees it. No LLM is used here."""

import re

from worker.prompts import Draft
from worker.search import Found

GAP = re.compile(r"\[\[.+?\]\]", re.DOTALL)
SOURCE_ID = re.compile(r"\bS\d{1,2}\b")  # "S2" means something only to the AI
LINK = re.compile(r"https?://\S+|www\.\S+|\S+@\S+\.\w+")
# "We have opened an investigation" is false: the AI can't do anything. "Once we have checked" is fine.
DONE = re.compile(
    r"(?<!once )(?<!after )(?<!when )(?<!until )(?<!if )\b(?:I|we)(?: have|['’]ve) (?:now |already |just |also )?"
    r"(?:checked|opened|started|refunded|cancelled|canceled|blocked|processed|issued|sent|shipped|asked|applied)\b",
    re.IGNORECASE,
)


def find_problems(draft: Draft, found: list[Found], ticket: str) -> list[str]:
    """An empty list means that the draft can be shown."""
    problems = []
    if not draft.reply.strip():
        problems.append("The reply is empty.")

    known = {f"S{n}": f for n, f in enumerate(found, 1)}
    unknown = [s for s in draft.sources if s not in known]
    if unknown or not draft.sources:
        problems.append(f"List the sources you used. Choose only from: {', '.join(known)}.")
    used = " ".join(f"{known[s].title} {known[s].content}" for s in draft.sources if s in known)

    text = GAP.sub(" ", draft.reply)
    if "[[" in text or "]]" in text:
        problems.append("A gap isn't closed. Write it like [[check the tracking status]].")

    if SOURCE_ID.search(text):
        problems.append("Don't write source ids such as S1 in the reply. The customer can't see the sources.")
    if wrong := sorted(numbers(text) - numbers(used) - numbers(ticket), key=float):
        problems.append(f"These numbers aren't in the sources you listed: {', '.join(wrong)}.")
    if wrong := [link for link in LINK.findall(text) if link.rstrip(".,)") not in used]:
        problems.append(f"These links or addresses aren't in the sources: {', '.join(wrong)}.")
    if claims := DONE.findall(text):
        problems.append(
            f"You can't know or do this yourself: {', '.join(claims)}. Say what will happen, or write a [[gap]]."
        )
    return problems


def numbers(text: str) -> set[str]:
    """'€1,234.50 and 30%' -> {'1234.5', '30'}. The numbers of a list (1. 2. 3.) don't count."""
    text = re.sub(r"^\s*\d+[.)]\s", "", text, flags=re.MULTILINE)
    found = re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", text)
    return {f"{float(n.replace(',', '')):.10g}" for n in found}
