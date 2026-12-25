-- Filling a [[gap]] is the employee's normal work, not a correction of the AI.
-- A draft where only the gaps were filled now counts as sent as is ('approved'), not 'edited'.

CREATE FUNCTION private.only_gaps_filled(p_draft TEXT, p_reply TEXT) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = '' AS $$
    -- The text around the gaps must be the same. Each gap can become any text on one line.
    SELECT p_reply ~ ('^' || string_agg(
               regexp_replace(part, '([][\\.*+?^$(){}|])', '\\\1', 'g'), '[^\n]+' ORDER BY place) || '$')
    FROM regexp_split_to_table(p_draft, '\[\[.*?\]\]') WITH ORDINALITY AS s(part, place)
$$;
REVOKE EXECUTE ON FUNCTION private.only_gaps_filled(TEXT, TEXT) FROM PUBLIC, anon, authenticated;

-- Same as before, except for the decision. The rights on the function are kept.
CREATE OR REPLACE FUNCTION public.send_reply(p_ticket_id BIGINT, p_body TEXT, p_use_as_example BOOLEAN)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    IF NOT private.is_staff() THEN RAISE EXCEPTION 'Staff only'; END IF;
    IF p_body IS NULL OR length(trim(p_body)) = 0 THEN RAISE EXCEPTION 'The reply is empty'; END IF;
    IF position('[[' IN p_body) > 0 THEN RAISE EXCEPTION 'Fill in every [[gap]] first'; END IF;

    UPDATE public.ticket SET status = 'answered'
     WHERE id = p_ticket_id AND status IN ('ready', 'needs_person');
    IF NOT FOUND THEN RAISE EXCEPTION 'This ticket can''t be answered now'; END IF;

    INSERT INTO public.reply (ticket_id, author_id, body)
    VALUES (p_ticket_id, auth.uid(), p_body);

    UPDATE public.draft
       SET decision = CASE WHEN private.only_gaps_filled(body, p_body) THEN 'approved' ELSE 'edited' END
     WHERE ticket_id = p_ticket_id AND body IS NOT NULL AND decision IS NULL;

    IF p_use_as_example THEN
        PERFORM pgmq.send('ticket_jobs',
                          jsonb_build_object('type', 'learn', 'ticket_id', p_ticket_id));
    END IF;
END $$;

-- Correct the replies already sent
UPDATE public.draft d SET decision = 'approved'
  FROM public.reply r
 WHERE r.ticket_id = d.ticket_id AND d.decision = 'edited' AND private.only_gaps_filled(d.body, r.body);
