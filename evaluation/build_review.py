"""Creates a page to check the test tickets by hand: evaluation/review.html

    python -m evaluation.build_review

Open the page in a browser. It works offline and sends nothing anywhere.
"""

import html
from pathlib import Path

from evaluation.tickets import FILES, Ticket, load
from worker.knowledge import Entry, read_all

OUTPUT = Path(__file__).parent / "review.html"
GROUPS = {
    "no_answer": ("A person must answer", "Is it right that the AI should not draft a reply?"),
    "difficult": ("Difficult tickets", "Angry, unclear, two problems, or instructions for the AI. Are the labels fair?"),
    "normal": ("Normal tickets", "Are the topic and urgency right? Do the key facts match the source?"),
}
CHOICES = {"ok": "OK", "change": "Change something", "reject": "Remove this ticket"}
RULES = """<details><summary>Show the labelling rules</summary><ul>
<li><b>High:</b> money missing or wrongly taken, account at risk, package lost or later than our limits,
someone could be hurt, a legal threat, or only a few hours to act.</li>
<li><b>Normal:</b> something is wrong, but it can wait a day.</li>
<li><b>Low:</b> a general question or request. Nothing is wrong.</li>
<li><b>Needs a person:</b> the answer isn't in our sources, the message is too unclear, or there is danger or a
legal threat.</li></ul></details>"""


def facts_html(title: str, facts: list[str]) -> str:
    items = "".join(f"<li>{html.escape(f)}</li>" for f in facts)
    return f'<p class="label">{title}</p><ul>{items}</ul>' if facts else ""


def source_html(entry: Entry) -> str:
    kind = "Article" if entry.kind == "article" else "Solved ticket"
    return (
        f"<details><summary>{kind}: {html.escape(entry.title)}</summary>"
        f"<pre>{html.escape(entry.content)}</pre></details>"
    )


def card(t: Ticket, entries: dict[str, Entry]) -> str:
    result = f"Needs a person: {t.reason}" if t.needs_person else "The AI should draft a reply"
    choices = "".join(
        f'<label><input type="radio" name="{t.id}" value="{value}"> {label}</label>'
        for value, label in CHOICES.items()
    )
    return f"""
<article data-id="{t.id}"{' data-done="1"' if t.reviewed else ""}>
  <h3><span>{t.id}</span> {html.escape(t.subject)}</h3>
  <p class="message">{html.escape(t.body)}</p>
  <p class="labels"><span>Topic: <b>{" or ".join(t.topics)}</b></span><span>Urgency: <b>{t.urgency}</b></span></p>
  <p class="answer">{html.escape(result)}</p>
  {facts_html("A good reply must say:", t.key_facts)}
  {facts_html("It must not say:", t.must_not)}
  {"".join(source_html(entries[s]) for s in t.sources)}
  <div class="choice">
    {choices}
    <input type="text" aria-label="Comment for {t.id}" placeholder="What should change?">
  </div>
</article>"""


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Check the test tickets</title>
<style>
  :root { color-scheme: light dark; --line: light-dark(#d8dde3, #3a4149); --soft: light-dark(#f5f7f9, #1e2328);
          --muted: light-dark(#57606a, #9aa4ae); --accent: light-dark(#0b6e4f, #58c79b); }
  body { font: 16px/1.5 system-ui, sans-serif; max-width: 820px; margin: 0 auto; padding: 24px 16px 120px; }
  h2 { margin: 40px 0 4px; } h3 { margin: 0 0 8px; font-size: 1.05rem; }
  h3 span { color: var(--muted); font-weight: 400; margin-right: 6px; }
  .hint, .label, summary { color: var(--muted); } .label { margin: 8px 0 0; font-size: .9rem; }
  .message { white-space: pre-wrap; background: var(--soft); padding: 10px 12px; border-radius: 6px; margin: 0 0 8px; }
  .labels { display: flex; flex-wrap: wrap; gap: 4px 20px; margin: 0 0 8px; } .labels b { font-weight: 600; }
  ul { margin: 2px 0 8px; } .answer { margin: 0 0 8px; } .missing { color: #c0392b; }
  article { border-top: 1px solid var(--line); padding: 20px 0; }
  summary { cursor: pointer; }
  pre { white-space: pre-wrap; overflow-wrap: anywhere; background: var(--soft); padding: 12px; border-radius: 6px;
        font: 13px/1.5 ui-monospace, Consolas, monospace; max-height: 380px; overflow: auto; }
  a { color: var(--accent); }
  .choice { display: flex; flex-wrap: wrap; gap: 8px 18px; align-items: center; margin-top: 12px; }
  .choice input[type=text] { flex: 1 1 240px; padding: 6px 8px; font: inherit; display: none; }
  article:has([value=change]:checked) input[type=text], article:has([value=reject]:checked) input[type=text] { display: block; }
  footer { position: fixed; inset: auto 0 0; background: Canvas; border-top: 1px solid var(--line); padding: 12px 16px; }
  footer div { max-width: 820px; margin: auto; display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; }
  button { font: inherit; font-weight: 600; padding: 8px 16px; border: 0; border-radius: 6px; cursor: pointer;
           background: var(--accent); color: light-dark(#fff, #10231b); }
</style></head><body>
<h1>Check the test tickets</h1>
<p>Compare each ticket with its labels and source, then make a choice. Your choices are saved in this
browser. When you finish, copy your review and paste it into the chat.</p>
<p id="nosave" class="missing" hidden>Your choices can't be saved in this window. Open the page in your normal browser instead.</p>
__RULES__
__CONTENT__
<footer><div><span id="count" role="status"></span><button id="copy" type="button">Copy my review</button></div></footer>
<script>
  const KEY = "support-ticket-review", cards = [...document.querySelectorAll("article")];
  let saved = {}, canSave = true;
  try { saved = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch { canSave = false; }
  document.getElementById("nosave").hidden = canSave;
  const read = c => ({ choice: c.querySelector("input:checked")?.value, note: c.querySelector("[type=text]").value.trim() });
  function refresh() {
    const all = Object.fromEntries(cards.map(c => [c.dataset.id, read(c)]));
    if (canSave) localStorage.setItem(KEY, JSON.stringify(all));
    count.textContent = `${Object.values(all).filter(r => r.choice).length} of ${cards.length} checked`;
    return all;
  }
  for (const c of cards) {
    const s = saved[c.dataset.id] || (c.dataset.done ? { choice: "ok" } : {});
    if (s.choice) c.querySelector(`[value=${s.choice}]`).checked = true;
    c.querySelector("[type=text]").value = s.note || "";
  }
  const count = document.getElementById("count"), copy = document.getElementById("copy");
  document.addEventListener("input", refresh); refresh();
  copy.onclick = async () => {
    const all = Object.entries(refresh()), ids = v => all.filter(([, r]) => r.choice === v);
    const text = ["My ticket review", `OK: ${ids("ok").map(([id]) => id).join(", ") || "none"}`,
      ...["change", "reject"].flatMap(v => ids(v).map(([id, r]) => `${v} ${id}: ${r.note || "(no comment)"}`)),
      `Not checked: ${all.filter(([, r]) => !r.choice).map(([id]) => id).join(", ") || "none"}`].join("\\n");
    try { await navigator.clipboard.writeText(text); copy.textContent = "Copied"; }
    catch { prompt("Copy this text:", text); }
    setTimeout(() => copy.textContent = "Copy my review", 2000);
  };
</script></body></html>"""


def main() -> None:
    entries = {e.source: e for e in read_all()}
    tickets = [t for split in FILES for t in load(split)]
    content = ""
    for kind, (title, hint) in GROUPS.items():
        cards = [card(t, entries) for t in tickets if t.type == kind]
        content += f'<h2>{title} ({len(cards)})</h2><p class="hint">{hint}</p>' + "".join(cards)
    page = PAGE.replace("__RULES__", RULES).replace("__CONTENT__", content)
    OUTPUT.write_text(page, encoding="utf-8", newline="\n")
    print(f"Open {OUTPUT}")


if __name__ == "__main__":
    main()
