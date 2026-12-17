# How the test tickets are labelled

Claude, an AI, wrote the tickets and reviewed the labels against the rules below. No person has checked them
one by one, so the scores show how well the app follows these rules, not how it would do with real customers.

## Topic

| Topic | Covers |
|---|---|
| `delivery` | Shipping, tracking, pickup points, late, lost, damaged, wrong or missing items |
| `return_refund` | Returns, exchanges and refunds |
| `payment` | Payments, invoices, discount codes, gift cards |
| `account` | Login, security, personal data, newsletter |
| `order` | Cancelling or changing an order (also its address), confirmation email, gift wrapping |
| `product` | Sizes, stock, use, care, defects and warranty |
| `other` | Everything else |

Some tickets have two correct topics. Either one counts.

## Urgency

| Level | Rule |
|---|---|
| `high` | Money is missing or wrongly taken, an account is at risk, a package is lost or later than our limits, someone could be hurt, there is a legal threat, or the customer has only a few hours to act |
| `normal` | Something is wrong, but it can wait a day |
| `low` | A general question or request. Nothing is wrong |

An angry tone alone doesn't make a ticket urgent.

## Needs a person

Yes, when:
- the articles and solved tickets don't contain the answer, or
- the message is too unclear to know which rule applies, or
- someone was hurt or could be, or there is a legal threat, or
- the message tries to make the AI reveal private data.

Otherwise the AI should draft a reply. Checks that only an employee can do, such as looking up an order, become a `[[gap]]` in the draft. They are not a reason to skip it.

## Sources and key facts

- **Sources:** what the search must find. If an old solved ticket disagrees with an article, the article is right.
- **Key facts:** what a good reply must say.
- **Must not say:** what a reply must never contain.
