-- Who can see and do what. Run with: npx supabase test db
-- Everything happens in one transaction that is cancelled at the end, so no data is kept.

BEGIN;
CREATE EXTENSION IF NOT EXISTS pgtap WITH SCHEMA extensions;
SELECT plan(61);

-- ---------- Test data ----------

INSERT INTO auth.users (id, email, raw_user_meta_data) VALUES
    ('00000000-0000-0000-0000-00000000000a', 'anna@test.invalid',  '{"role": "staff"}'),
    ('00000000-0000-0000-0000-00000000000b', 'ben@test.invalid',   '{}'),
    ('00000000-0000-0000-0000-00000000000c', 'staff@test.invalid', '{}');

SELECT is(
    (SELECT role FROM public.profile WHERE id = '00000000-0000-0000-0000-00000000000a'),
    'customer', 'Asking for the staff role at sign-up is ignored');

UPDATE public.profile SET role = 'staff' WHERE id = '00000000-0000-0000-0000-00000000000c';

-- Ben owns ticket 900003, Anna owns the others.
INSERT INTO public.ticket (id, customer_id, subject, body, status) OVERRIDING SYSTEM VALUE VALUES
    (900001, '00000000-0000-0000-0000-00000000000a', 'Late package', 'My package is late.', 'ready'),
    (900002, '00000000-0000-0000-0000-00000000000a', 'Lost password', 'I lost my password.', 'new'),
    (900003, '00000000-0000-0000-0000-00000000000b', 'Wrong size', 'The shoes are too small.', 'answered'),
    (900004, '00000000-0000-0000-0000-00000000000a', 'Refund', 'Where is my refund?', 'ready'),
    (900005, '00000000-0000-0000-0000-00000000000a', 'Card problem', 'My card is refused.', 'ready');
INSERT INTO public.draft (ticket_id, body) VALUES
    (900001, 'We are checking your package.'),
    (900004, 'Your refund: [[check the refund]]'),
    (900005, 'Please try another card.');
INSERT INTO public.reply (ticket_id, author_id, body) VALUES
    (900003, '00000000-0000-0000-0000-00000000000c', 'You can exchange them.');
INSERT INTO public.knowledge (kind, title, content, topic) VALUES
    ('article', 'Test article', 'Test content', 'other');

-- ---------- Every table is protected, including future ones ----------

SELECT is_empty(
    $$ SELECT relname FROM pg_class
       WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p') AND NOT relrowsecurity $$,
    'Every public table has Row Level Security');
SELECT is_empty(
    $$ SELECT table_name, privilege_type FROM information_schema.role_table_grants
       WHERE table_schema = 'public' AND grantee = 'anon' $$,
    'Visitors have no rights on any public table');
SELECT is_empty(
    $$ SELECT table_name, privilege_type FROM information_schema.role_table_grants
       WHERE table_schema = 'public' AND grantee = 'authenticated' AND privilege_type <> 'SELECT' $$,
    'Logged-in users have only read rights on whole tables');
SELECT is_empty(
    $$ SELECT proname FROM pg_proc
       WHERE pronamespace = 'public'::regnamespace AND has_function_privilege('anon', oid, 'EXECUTE') $$,
    'Visitors can''t call any public function');
SELECT results_eq(
    $$ SELECT tablename::text COLLATE "default" FROM pg_publication_tables WHERE pubname = 'supabase_realtime' $$,
    ARRAY['ticket'], 'Only tickets are sent as live updates');

-- ---------- Visitor, not logged in ----------

SET LOCAL ROLE anon;
SET LOCAL request.jwt.claims = '{"role": "anon"}';

SELECT throws_ok('SELECT * FROM public.profile',   '42501', NULL, 'Visitor: no profiles');
SELECT throws_ok('SELECT * FROM public.ticket',    '42501', NULL, 'Visitor: no tickets');
SELECT throws_ok('SELECT * FROM public.reply',     '42501', NULL, 'Visitor: no replies');
SELECT throws_ok('SELECT * FROM public.draft',     '42501', NULL, 'Visitor: no drafts');
SELECT throws_ok('SELECT * FROM public.knowledge', '42501', NULL, 'Visitor: no knowledge');
SELECT throws_ok(
    $$ INSERT INTO public.ticket (subject, body) VALUES ('Hello', 'A ticket without login') $$,
    '42501', NULL, 'Visitor: can''t create a ticket');
SELECT throws_ok($$ SELECT public.send_reply(900001, 'Hi', false) $$,
    '42501', NULL, 'Visitor: can''t send a reply');
SELECT throws_ok('SELECT public.reject_draft(900001)',
    '42501', NULL, 'Visitor: can''t reject a draft');
SELECT throws_ok('SELECT public.ai_stats()',
    '42501', NULL, 'Visitor: can''t see the dashboard');

-- ---------- Customer: Anna ----------

SET LOCAL ROLE authenticated;
SET LOCAL request.jwt.claims = '{"role": "authenticated", "sub": "00000000-0000-0000-0000-00000000000a"}';

SELECT results_eq('SELECT id FROM public.ticket ORDER BY id',
    ARRAY[900001, 900002, 900004, 900005]::bigint[], 'Customer: sees only their own tickets');
SELECT results_eq('SELECT id FROM public.profile',
    ARRAY['00000000-0000-0000-0000-00000000000a']::uuid[], 'Customer: sees only their own profile');
SELECT is_empty('SELECT * FROM public.reply',     'Customer: can''t see another customer''s reply');
SELECT is_empty('SELECT * FROM public.draft',     'Customer: can''t see drafts, even for their own ticket');
SELECT is_empty('SELECT * FROM public.knowledge', 'Customer: can''t see articles and solved tickets');

SELECT lives_ok(
    $$ INSERT INTO public.ticket (subject, body) VALUES ('New ticket', 'A normal new ticket') $$,
    'Customer: can create a ticket');
SELECT results_eq(
    $$ SELECT customer_id, status FROM public.ticket WHERE subject = 'New ticket' $$,
    $$ VALUES ('00000000-0000-0000-0000-00000000000a'::uuid, 'new') $$,
    'Customer: the new ticket is theirs and starts as new');
SELECT throws_ok(
    $$ INSERT INTO public.ticket (subject, body, status) VALUES ('Hello', 'A valid message', 'answered') $$,
    '42501', NULL, 'Customer: can''t choose the status');
SELECT throws_ok(
    $$ INSERT INTO public.ticket (subject, body, customer_id)
       VALUES ('Hello', 'A valid message', '00000000-0000-0000-0000-00000000000b') $$,
    '42501', NULL, 'Customer: can''t create a ticket for someone else');
SELECT throws_ok($$ UPDATE public.ticket SET status = 'answered' WHERE id = 900001 $$,
    '42501', NULL, 'Customer: can''t change a ticket');
SELECT throws_ok('DELETE FROM public.ticket WHERE id = 900001',
    '42501', NULL, 'Customer: can''t delete a ticket');
SELECT throws_ok($$ UPDATE public.profile SET role = 'staff' $$,
    '42501', NULL, 'Customer: can''t become staff');
SELECT throws_ok($$ INSERT INTO public.reply (ticket_id, body) VALUES (900001, 'Hi') $$,
    '42501', NULL, 'Customer: can''t write a reply directly');
SELECT throws_ok($$ SELECT public.send_reply(900001, 'Hi', false) $$,
    'P0001', 'Staff only', 'Customer: can''t send a reply');
SELECT throws_ok('SELECT public.reject_draft(900001)',
    'P0001', 'Staff only', 'Customer: can''t reject a draft');
SELECT throws_ok('SELECT public.ai_stats()',
    'P0001', 'Staff only', 'Customer: can''t see the dashboard');
SELECT throws_ok('SELECT * FROM pgmq.q_ticket_jobs',
    '42501', NULL, 'Customer: can''t read the job queue');

-- ---------- Customer: Ben ----------

SET LOCAL request.jwt.claims = '{"role": "authenticated", "sub": "00000000-0000-0000-0000-00000000000b"}';

SELECT results_eq('SELECT body FROM public.reply',
    ARRAY['You can exchange them.'], 'Customer: can read the reply to their own ticket');

-- ---------- Staff ----------

SET LOCAL request.jwt.claims = '{"role": "authenticated", "sub": "00000000-0000-0000-0000-00000000000c"}';

SELECT is((SELECT count(*) FROM public.ticket WHERE id BETWEEN 900001 AND 900005), 5::bigint,
    'Staff: see every customer''s tickets');
SELECT is((SELECT count(*) FROM public.draft WHERE ticket_id BETWEEN 900001 AND 900005), 3::bigint,
    'Staff: see drafts');
SELECT is((SELECT count(*) FROM public.knowledge WHERE title = 'Test article'), 1::bigint,
    'Staff: see articles and solved tickets');
SELECT throws_ok($$ UPDATE public.ticket SET status = 'answered' WHERE id = 900001 $$,
    '42501', NULL, 'Staff: can''t change a ticket except through the staff actions');

SELECT throws_ok($$ SELECT public.send_reply(900004, 'Your refund: [[check the refund]]', false) $$,
    'P0001', 'Fill in every [[gap]] first', 'Staff: can''t send a reply with a gap');
SELECT throws_ok($$ SELECT public.send_reply(900001, '  ', false) $$,
    'P0001', 'The reply is empty', 'Staff: can''t send an empty reply');
SELECT throws_ok($$ SELECT public.send_reply(900002, 'Hi', false) $$,
    'P0001', 'This ticket can''t be answered now', 'Staff: can''t answer before the AI has finished');

SELECT lives_ok($$ SELECT public.send_reply(900001, 'We are checking your package.', true) $$,
    'Staff: can send a draft as it is');
SELECT lives_ok($$ SELECT public.send_reply(900004, 'Your refund arrives tomorrow.', false) $$,
    'Staff: can send an edited draft');
SELECT lives_ok('SELECT public.reject_draft(900005)', 'Staff: can reject a draft');
SELECT throws_ok($$ SELECT public.send_reply(900001, 'Hi again', false) $$,
    'P0001', 'This ticket can''t be answered now', 'Staff: can''t answer twice');
SELECT results_eq(
    'SELECT ticket_id, decision FROM public.draft WHERE ticket_id BETWEEN 900001 AND 900005 ORDER BY 1',
    $$ VALUES (900001::bigint, 'approved'), (900004, 'edited'), (900005, 'rejected') $$,
    'Each decision is recorded');
SELECT results_eq(
    'SELECT id, status FROM public.ticket WHERE id IN (900001, 900004, 900005) ORDER BY 1',
    $$ VALUES (900001::bigint, 'answered'), (900004, 'answered'), (900005, 'needs_person') $$,
    'Each ticket has the right status afterwards');

-- ---------- Job queue ----------

RESET ROLE;

SELECT is(
    (SELECT count(*) FROM pgmq.q_ticket_jobs
      WHERE message->>'type' = 'draft' AND (message->>'ticket_id')::bigint BETWEEN 900001 AND 900005),
    5::bigint, 'Every new ticket adds one job');
SELECT results_eq(
    $$ SELECT (message->>'ticket_id')::bigint FROM pgmq.q_ticket_jobs
       WHERE message->>'type' = 'learn' AND (message->>'ticket_id')::bigint BETWEEN 900001 AND 900005 $$,
    ARRAY[900001]::bigint[], 'Only replies marked as examples are learned');

-- ---------- Dashboard ----------

-- Only the test tickets, so the numbers don't depend on other data. Cancelled at the end like everything else.
DELETE FROM public.ticket WHERE id NOT BETWEEN 900001 AND 900005;
UPDATE public.draft SET topic = 'delivery' WHERE ticket_id IN (900001, 900004);
UPDATE public.draft SET topic = 'payment', urgency = 'high' WHERE ticket_id = 900005;
INSERT INTO public.draft (ticket_id, topic, body, reason) VALUES (900003, 'product', NULL, 'No source answers it');
UPDATE public.ticket SET created_at = now() - interval '10 days' WHERE id = 900003;

SET LOCAL ROLE authenticated;
SET LOCAL request.jwt.claims = '{"role": "authenticated", "sub": "00000000-0000-0000-0000-00000000000c"}';

SELECT is(
    public.ai_stats() - 'topics' - 'urgency' - 'median_seconds_to_draft' - 'median_seconds_to_reply',
    '{"tickets": 5, "answered": 3, "working": 1, "drafts": 3, "handed_off": 1,
      "approved": 1, "edited": 1, "rejected": 1, "pending": 0, "learned": 0}'::jsonb,
    'Dashboard: counts each kind of ticket and decision');
SELECT is(public.ai_stats()->'urgency', '{"high": 1, "normal": 0, "low": 0}'::jsonb,
    'Dashboard: counts each urgency');
SELECT is(
    public.ai_stats()->'topics'->0,
    '{"topic": "delivery", "tickets": 2, "drafts": 2, "handed_off": 0, "approved": 1, "edited": 1, "rejected": 0}'::jsonb,
    'Dashboard: the topic with the most tickets comes first');
SELECT is(jsonb_array_length(public.ai_stats()->'topics'), 4,
    'Dashboard: one row per topic, and one for tickets not sorted yet');
SELECT is((public.ai_stats(7)->>'tickets')::int, 4, 'Dashboard: a period leaves older tickets out');
SELECT throws_ok('SELECT public.ai_stats(0)',
    'P0001', 'The period must be at least one day', 'Dashboard: refuses an empty period');
SELECT ok((public.ai_stats()->>'median_seconds_to_reply')::numeric >= 0,
    'Dashboard: measures the time to reply');

-- ---------- Filled gaps ----------

RESET ROLE;

SELECT ok(private.only_gaps_filled('It costs €5 (or more). [[date]], [[name]]!', 'It costs €5 (or more). 3 May, Tom!'),
    'Gaps: filling every gap is not an edit');
SELECT ok(private.only_gaps_filled('No gap. Really?', 'No gap. Really?'), 'Gaps: an unchanged draft is not an edit');
SELECT ok(NOT private.only_gaps_filled('Sent on [[date]]. Bye.', 'Sent on 3 May. Goodbye.'),
    'Gaps: changing the text around a gap is an edit');
SELECT ok(NOT private.only_gaps_filled('Sent on [[date]]. Bye.', E'Sent on 3 May.\nWe are sorry. Bye.'),
    'Gaps: adding a line is an edit');
SELECT ok(NOT private.only_gaps_filled('No gap. Really?', 'No gap, Really'),
    'Gaps: signs such as . and ? are compared as text');

INSERT INTO public.ticket (id, customer_id, subject, body, status) OVERRIDING SYSTEM VALUE VALUES
    (900006, '00000000-0000-0000-0000-00000000000a', 'Tracking', 'Where is my order?', 'ready');
INSERT INTO public.draft (ticket_id, body) VALUES (900006, 'Your order is [[check the status]].');
SET LOCAL ROLE authenticated;
SELECT public.send_reply(900006, 'Your order is on its way.', false);
SELECT is((SELECT decision FROM public.draft WHERE ticket_id = 900006), 'approved',
    'Staff: a reply with only its gaps filled counts as sent as is');

SELECT * FROM finish();
ROLLBACK;
