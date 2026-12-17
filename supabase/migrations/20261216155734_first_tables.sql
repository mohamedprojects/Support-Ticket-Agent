-- First version of the database: tables, access rules, staff actions and live updates.

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;
CREATE EXTENSION IF NOT EXISTS pgmq;
SELECT pgmq.create('ticket_jobs');
CREATE SCHEMA IF NOT EXISTS private;

-- ---------- Tables ----------

CREATE TABLE public.profile (
    id        UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    role      TEXT NOT NULL DEFAULT 'customer' CHECK (role IN ('customer', 'staff'))
);

CREATE TABLE public.ticket (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id UUID NOT NULL DEFAULT auth.uid() REFERENCES public.profile(id) ON DELETE CASCADE,
    subject     TEXT NOT NULL CHECK (length(subject) BETWEEN 3 AND 150),
    body        TEXT NOT NULL CHECK (length(body) BETWEEN 10 AND 4000),
    status      TEXT NOT NULL DEFAULT 'new'
                CHECK (status IN ('new', 'ready', 'needs_person', 'answered')),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ticket_customer_idx ON public.ticket (customer_id);

-- What the customer sees
CREATE TABLE public.reply (
    ticket_id  BIGINT PRIMARY KEY REFERENCES public.ticket(id) ON DELETE CASCADE,
    author_id  UUID REFERENCES public.profile(id) ON DELETE SET NULL,
    body       TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- The AI's work, for staff only
CREATE TABLE public.draft (
    ticket_id  BIGINT PRIMARY KEY REFERENCES public.ticket(id) ON DELETE CASCADE,
    topic      TEXT,
    urgency    TEXT CHECK (urgency IN ('low', 'normal', 'high')),
    body       TEXT,                          -- empty when there is no draft
    reason     TEXT,                          -- why a person is needed
    sources    JSONB NOT NULL DEFAULT '[]',
    trace      JSONB NOT NULL DEFAULT '[]',
    decision   TEXT CHECK (decision IN ('approved', 'edited', 'rejected')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Help articles and solved tickets, used by the search
CREATE TABLE public.knowledge (
    id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source    TEXT UNIQUE,                    -- file entry it was loaded from; empty when learned
    kind      TEXT NOT NULL CHECK (kind IN ('article', 'solved')),
    ticket_id BIGINT UNIQUE REFERENCES public.ticket(id) ON DELETE CASCADE,
    title     TEXT NOT NULL,
    content   TEXT NOT NULL,
    topic     TEXT NOT NULL,
    embedding extensions.vector(384),
    search    TSVECTOR GENERATED ALWAYS AS
              (to_tsvector('english', title || ' ' || content)) STORED
);
CREATE INDEX knowledge_search_idx ON public.knowledge USING GIN (search);

-- ---------- Automatic actions ----------

CREATE FUNCTION private.create_profile() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    INSERT INTO public.profile (id) VALUES (NEW.id);
    RETURN NEW;
END $$;
CREATE TRIGGER on_user_created AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION private.create_profile();

CREATE FUNCTION private.queue_ticket() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    PERFORM pgmq.send('ticket_jobs',
                      jsonb_build_object('type', 'draft', 'ticket_id', NEW.id));
    RETURN NEW;
END $$;
CREATE TRIGGER on_ticket_created AFTER INSERT ON public.ticket
    FOR EACH ROW EXECUTE FUNCTION private.queue_ticket();

-- ---------- Access rules ----------

CREATE FUNCTION private.is_staff() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = '' AS $$
    SELECT EXISTS (SELECT 1 FROM public.profile
                   WHERE id = (SELECT auth.uid()) AND role = 'staff')
$$;
GRANT USAGE ON SCHEMA private TO authenticated;

ALTER TABLE public.profile   ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ticket    ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.reply     ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.draft     ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.knowledge ENABLE ROW LEVEL SECURITY;

-- Start from nothing, then allow only what is needed
REVOKE ALL ON public.profile, public.ticket, public.reply, public.draft, public.knowledge
    FROM anon, authenticated;
GRANT SELECT ON public.profile, public.ticket, public.reply, public.draft, public.knowledge
    TO authenticated;
GRANT INSERT (subject, body) ON public.ticket TO authenticated;  -- not status or customer_id

CREATE POLICY read_profile ON public.profile FOR SELECT TO authenticated
    USING (id = (SELECT auth.uid()) OR (SELECT private.is_staff()));
CREATE POLICY read_ticket ON public.ticket FOR SELECT TO authenticated
    USING (customer_id = (SELECT auth.uid()) OR (SELECT private.is_staff()));
CREATE POLICY create_ticket ON public.ticket FOR INSERT TO authenticated
    WITH CHECK (customer_id = (SELECT auth.uid()));
CREATE POLICY read_reply ON public.reply FOR SELECT TO authenticated
    USING (EXISTS (SELECT 1 FROM public.ticket t WHERE t.id = ticket_id));
CREATE POLICY staff_read_draft ON public.draft FOR SELECT TO authenticated
    USING ((SELECT private.is_staff()));
CREATE POLICY staff_read_knowledge ON public.knowledge FOR SELECT TO authenticated
    USING ((SELECT private.is_staff()));

-- ---------- Staff actions ----------

CREATE FUNCTION public.send_reply(p_ticket_id BIGINT, p_body TEXT, p_use_as_example BOOLEAN)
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
       SET decision = CASE WHEN body = p_body THEN 'approved' ELSE 'edited' END
     WHERE ticket_id = p_ticket_id AND body IS NOT NULL AND decision IS NULL;

    IF p_use_as_example THEN
        PERFORM pgmq.send('ticket_jobs',
                          jsonb_build_object('type', 'learn', 'ticket_id', p_ticket_id));
    END IF;
END $$;

CREATE FUNCTION public.reject_draft(p_ticket_id BIGINT)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
BEGIN
    IF NOT private.is_staff() THEN RAISE EXCEPTION 'Staff only'; END IF;
    UPDATE public.ticket SET status = 'needs_person'
     WHERE id = p_ticket_id AND status = 'ready';
    IF NOT FOUND THEN RAISE EXCEPTION 'There is no draft to reject'; END IF;
    UPDATE public.draft SET decision = 'rejected' WHERE ticket_id = p_ticket_id;
END $$;

REVOKE EXECUTE ON FUNCTION public.send_reply(BIGINT, TEXT, BOOLEAN) FROM PUBLIC, anon;
REVOKE EXECUTE ON FUNCTION public.reject_draft(BIGINT) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.send_reply(BIGINT, TEXT, BOOLEAN) TO authenticated;
GRANT EXECUTE ON FUNCTION public.reject_draft(BIGINT) TO authenticated;

-- ---------- Live updates ----------

ALTER PUBLICATION supabase_realtime ADD TABLE public.ticket;
