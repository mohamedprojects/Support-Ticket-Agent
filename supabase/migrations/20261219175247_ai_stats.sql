-- The dashboard: how well the AI is doing, from the decisions staff already make.
-- Staff only. It runs with the caller's rights, so the access rules still apply.

CREATE FUNCTION public.ai_stats(p_days INTEGER DEFAULT NULL)  -- NULL: every ticket
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY INVOKER SET search_path = '' AS $$
DECLARE
    result jsonb;
BEGIN
    IF NOT private.is_staff() THEN RAISE EXCEPTION 'Staff only'; END IF;
    IF p_days IS NOT NULL AND p_days < 1 THEN RAISE EXCEPTION 'The period must be at least one day'; END IF;

    WITH t AS (
        SELECT t.id, t.status, t.created_at,
               d.ticket_id IS NOT NULL AS done,          -- the AI has finished
               d.body IS NOT NULL      AS drafted,       -- ... and wrote a draft
               coalesce(d.topic, 'not sorted yet') AS topic,
               d.urgency, d.decision,
               extract(epoch FROM d.created_at - t.created_at) AS seconds_to_draft,
               extract(epoch FROM r.created_at - t.created_at) AS seconds_to_reply
        FROM public.ticket t
        LEFT JOIN public.draft d ON d.ticket_id = t.id
        LEFT JOIN public.reply r ON r.ticket_id = t.id
        WHERE p_days IS NULL OR t.created_at >= now() - make_interval(days => p_days)
    ),
    by_topic AS (
        SELECT topic,
               count(*)                                     AS tickets,
               count(*) FILTER (WHERE drafted)              AS drafts,
               count(*) FILTER (WHERE done AND NOT drafted) AS handed_off,
               count(*) FILTER (WHERE decision = 'approved') AS approved,
               count(*) FILTER (WHERE decision = 'edited')   AS edited,
               count(*) FILTER (WHERE decision = 'rejected') AS rejected
        FROM t GROUP BY topic
    )
    SELECT jsonb_build_object(
        'tickets',    count(*),
        'answered',   count(*) FILTER (WHERE status = 'answered'),
        'working',    count(*) FILTER (WHERE status = 'new'),
        'drafts',     count(*) FILTER (WHERE drafted),
        'handed_off', count(*) FILTER (WHERE done AND NOT drafted),
        'approved',   count(*) FILTER (WHERE decision = 'approved'),
        'edited',     count(*) FILTER (WHERE decision = 'edited'),
        'rejected',   count(*) FILTER (WHERE decision = 'rejected'),
        'pending',    count(*) FILTER (WHERE drafted AND decision IS NULL),
        'urgency',    jsonb_build_object(
                          'high',   count(*) FILTER (WHERE urgency = 'high'),
                          'normal', count(*) FILTER (WHERE urgency = 'normal'),
                          'low',    count(*) FILTER (WHERE urgency = 'low')),
        'median_seconds_to_draft', percentile_cont(0.5) WITHIN GROUP (ORDER BY seconds_to_draft),
        'median_seconds_to_reply', percentile_cont(0.5) WITHIN GROUP (ORDER BY seconds_to_reply),
        'learned', (SELECT count(*) FROM public.knowledge k WHERE k.ticket_id IN (SELECT id FROM t)),
        'topics',  (SELECT coalesce(jsonb_agg(to_jsonb(b) ORDER BY b.tickets DESC, b.topic), '[]'::jsonb)
                    FROM by_topic b)
    ) INTO result
    FROM t;

    RETURN result;
END $$;

REVOKE EXECUTE ON FUNCTION public.ai_stats(INTEGER) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.ai_stats(INTEGER) TO authenticated;
