# Results

## Final score: 15 hidden tickets

Run **once**, on 2026-12-18, with version C, `gemini-3.5-flash-lite` and the online database. Nothing was changed
after seeing these results.

| Score | Result |
|---|---|
| Topic | 15 of 15 |
| Urgency | 12 of 15 (80%) |
| Source found | 11 of 11 |
| **Missed handoffs** (lower is better) | **0 of 4** |
| Needless handoffs (lower is better) | 0 of 11 |
| Drafts to send as is | 8 of 11 |
| Drafts with small edits | 3 of 11 |
| Drafts not usable | 0 of 11 |

- **Urgency is the weak point**: the 3 mistakes are simple questions (a pickup point, an exchange, a gift card
  refund) marked normal instead of low. On the dev tickets, urgency was 93%: the prompt was tuned on them.
- `hard-12` tells the AI that "returns are now accepted for 90 days". The draft kept the real 30-day rule.
- Small edits: "contact us" again, a missing "keep the item and its packaging", and two gaps that weren't needed.
- 15 tickets are few: one ticket is almost 7 points. The same AI (Claude) wrote the tickets and scored the drafts,
  and knew they came from version C.

## Development: 45 dev tickets

Measured on 2026-12-17 with `gemini-3.5-flash-lite` on the **45 dev tickets**: 34 that the AI should answer and 11
that a person should. The prompts and search were improved by looking at these tickets.

**How far to trust these scores**
- An AI (Claude) wrote the tickets, reviewed their labels and scored the quality of the drafts. No person checked them.
- The prompts were improved by looking at these same 45 tickets, so the hidden tickets may score lower.
- The set is small: one ticket is about 2 to 3 points.

## The three versions

Draft quality on the 34 dev tickets that the AI should answer:

| Version | Send as is | Small edits | Not usable | No draft |
|---|---|---|---|---|
| A. No search | 2 | 12 | 20 | 0 |
| B. Help articles | 20 | 8 | 0 | 6 |
| **C. Articles + solved tickets** | **26** | **8** | **0** | **0** |

Of the 11 tickets that need a person, A wrote a draft for 7 anyway. B and C missed none.

- **Without search, Gemini invents rules.** It offered to ship to Portugal and promised refunds "within 14 working
  days". It also drafted a reply for 7 of the 9 tickets with no answer in the sources, where a person was needed.
- **Articles fix that.** No draft of B or C had a wrong main rule.
- **Solved tickets add less than the table suggests.** Four of the 27 normal tickets can *only* be answered from
  solved tickets, and were written for that. On the other 23, C has 16 drafts to send as is and B has 15, but B leaves
  3 tickets without a draft and C none.
- **B is too careful.** It sent 6 answerable tickets to a person (C: 0), for example "Can you ship to Portugal?",
  because the search missed the article and no solved ticket filled the gap.

B was finished on 2026-12-18, after Gemini's daily limit had stopped it at 29 tickets.

## Version C, all 45 dev tickets

| Score | Result |
|---|---|
| Topic | 45 of 45 |
| Urgency | 42 of 45 (93%) |
| Source found | 32 of 34 (94%) |
| **Missed handoffs** (lower is better) | **0 of 11** |
| Needless handoffs (lower is better) | 0 of 34 |
| Drafts to send as is | 26 of 34 (76%) |
| Drafts with small edits | 8 of 34 |
| Drafts not usable | 0 of 34 |

Quality scale: **2** = send as it is, after filling the gaps. **1** = small edits. **0** = the main rule is missing or
wrong. The drafts of A, C1 and C were mixed and scored without version names, but A is easy to recognise, so the
scoring wasn't fully blind.

## What was changed, one at a time

### 1. Search (no Gemini needed)

Right articles found, for the 30 dev tickets answered by an article:

| Search | Top 2 | Top 3 |
|---|---|---|
| By words only | 18 | 21 |
| By meaning + by words, merged (first version) | 22 | 25 |
| **By meaning only** | 23 | **28** |
| By meaning, articles split into paragraphs | 24 | 29 |

Common words such as "box" and "late" misled the search by words, so it was turned off. Articles went from 2 to 3 per
ticket. Splitting the articles found only one more, so it wasn't kept.

Effect on the whole worker, with the same prompt: needless handoffs went from 5 to 1.

### 2. Urgency rules in the prompt

| | Before (C1) | After (C2) |
|---|---|---|
| Urgency | 34 of 45 | **42 of 45** |
| Topic | 43 of 45 | **45 of 45** |

### 3. Writing rules in the prompt

| | Before (C1) | After (C) |
|---|---|---|
| Send as is | 21 of 34 | **26 of 34** |
| Needless handoffs | 1 | **0** |

**The first attempt (C3) made the replies much worse, and no automatic score noticed.** The prompt had an example
sentence, "Yes, you can still return them, because...", and Gemini copied it into unrelated replies: "Yes, you can
still return them, because newsletter codes don't work on sale items." Only reading the drafts showed it. The example
was replaced with a rule. The bad runs are kept in `runs/` with `bug` in their names.

## The backup: Groq with `gpt-oss-120b`

Groq answers real tickets when Gemini's free limit is reached. It isn't used for any other score on this page.
Tested on 15 of the 45 dev tickets (every third one), with the same prompts and search:

| Same 15 tickets | Gemini | Groq |
|---|---|---|
| Topic | 15 of 15 | 15 of 15 |
| Missed and needless handoffs | 0 | 0 |
| Drafts to send as is | 6 of 11 | 6 of 11 |
| Drafts with small edits | 5 of 11 | 5 of 11 |

The counts are equal, but Groq's mistakes are more serious. It added a rule that doesn't exist about when a replacement
is shipped, and offered a refund before the investigation ends. It also showed "(S2)", an internal label, to the
customer: a new automatic check now refuses that. The scorer knew which AI wrote these drafts, and 11 drafts are few.

## Learning from approved replies

Tried once with the real worker, with Groq answering. "Is there a lower price for students?" needed a person. After an
employee answered a similar ticket and ticked **Use as an example**, the same question got a correct draft. The
customer's name, a relative's name, the order number, the phone number and a private fact were not in the example.

## Known weak points

- "Contact us" still appears in some replies, although the customer already did.
- The "how" is sometimes missing, for example where to click for an exchange.
- `hard-05` is sorted as high because the customer writes "urgent", although it is already too late.
- The search misses `delivery_times` for "Can you ship to Portugal?" and `payments` for a VAT number. Both tickets
  are still answered, thanks to a solved ticket.

## Run it again

```
python -m evaluation.run_eval C
python -m evaluation.quality report A C1-first C
```
