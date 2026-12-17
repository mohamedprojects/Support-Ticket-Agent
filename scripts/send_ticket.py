"""Send a ticket as the first demo customer, to try the worker before the pages exist.

    python -m scripts.send_ticket "Late package" "I ordered 10 days ago and..."

It waits for the worker's result and shows it.
"""

import sys
import time

import psycopg

from worker.config import get_settings

CUSTOMER = "customer1@example.com"


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit('Use: python -m scripts.send_ticket "subject" "message"')
    sys.stdout.reconfigure(encoding="utf-8")
    with psycopg.connect(get_settings().database_url, autocommit=True) as conn:
        row = conn.execute(
            """INSERT INTO public.ticket (customer_id, subject, body)
               SELECT id, %s, %s FROM auth.users WHERE email = %s RETURNING id""",
            (sys.argv[1], sys.argv[2], CUSTOMER),
        ).fetchone()
        if row is None:
            raise SystemExit("Create the demo users first: python -m scripts.create_demo_users")
        print(f"Ticket {row[0]} sent. Waiting for the worker...")
        for _ in range(150):
            result = conn.execute(
                """SELECT t.status, d.topic, d.urgency, d.body, d.reason, d.trace
                   FROM public.ticket t JOIN public.draft d ON d.ticket_id = t.id WHERE t.id = %s""",
                row,
            ).fetchone()
            if result:
                status, topic, urgency, body, reason, trace = result
                print(f"\nStatus: {status}   Topic: {topic}   Urgency: {urgency}\n")
                print(body or f"No draft: {reason}")
                print("\nSteps:", *(f"- {step}" for step in trace), sep="\n")
                return
            time.sleep(2)
    print("No result after 5 minutes. Is the worker running? The ticket stays in the queue.")


if __name__ == "__main__":
    main()
