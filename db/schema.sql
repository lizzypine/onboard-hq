\restrict dbmate

-- Dumped from database version 18.6 (Homebrew)
-- Dumped by pg_dump version 18.6 (Homebrew)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: vector; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;


--
-- Name: EXTENSION vector; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION vector IS 'vector data type and ivfflat and hnsw access methods';


--
-- Name: configure_synthetic_knowledge_links(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.configure_synthetic_knowledge_links() RETURNS void
    LANGUAGE sql
    AS $$
INSERT INTO requirement_knowledge_links(provider_type_id,requirement_definition_id,topic)
                SELECT DISTINCT t.id,d.id,b.topic FROM provider_types t
                JOIN checklist_templates c ON c.provider_type_id=t.id
                JOIN template_requirements m ON m.checklist_template_id=c.id
                JOIN requirement_definitions d ON m.requirement_definition_id=d.id
                JOIN (VALUES ('Hawaii dental license','dental'),('State NED license','ned')) b(name,topic)
                ON d.name=b.name WHERE t.name='Dentist' ON CONFLICT DO NOTHING;
$$;


--
-- Name: derive_provider_workspace(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.derive_provider_workspace() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF NEW.workspace_id IS NULL AND NEW.provider_id IS NOT NULL THEN
        SELECT workspace_id INTO NEW.workspace_id FROM providers WHERE id=NEW.provider_id;
    END IF;
    RETURN NEW;
END $$;


--
-- Name: guard_definition_scope(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.guard_definition_scope() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE definition_owner integer; provider_owner integer;
BEGIN
    SELECT workspace_id INTO definition_owner FROM requirement_definitions WHERE id=NEW.requirement_definition_id FOR KEY SHARE;
    IF definition_owner IS NULL THEN RETURN NEW; END IF;
    IF TG_TABLE_NAME='requirements' THEN
        SELECT workspace_id INTO provider_owner FROM providers WHERE id=NEW.provider_id FOR KEY SHARE;
        IF definition_owner=provider_owner THEN RETURN NEW; END IF;
    END IF;
    RAISE EXCEPTION 'Requirement definition is outside this scope.' USING ERRCODE='23503';
END $$;


--
-- Name: knowledge_draft_children(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.knowledge_draft_children() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
 IF TG_OP <> 'INSERT' AND (SELECT status FROM knowledge_versions WHERE id=OLD.version_id FOR UPDATE) <> 'draft' THEN
    RAISE EXCEPTION 'Published evidence is immutable'; END IF;
 IF TG_OP <> 'DELETE' AND (SELECT status FROM knowledge_versions WHERE id=NEW.version_id FOR UPDATE) <> 'draft' THEN
    RAISE EXCEPTION 'Published evidence is immutable'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; END IF;
 RETURN NEW;
END $$;


--
-- Name: knowledge_freeze_version(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.knowledge_freeze_version() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
 IF TG_OP='INSERT' THEN
   IF NEW.status='draft' THEN RETURN NEW; END IF;
   RAISE EXCEPTION 'A new source version must begin as a draft';
 END IF;
 IF OLD.status='draft' AND TG_OP='UPDATE' THEN
   IF NEW.status='draft' THEN RETURN NEW; END IF;
   IF NEW.status='published' AND EXISTS(SELECT FROM knowledge_scopes WHERE version_id=NEW.id)
      AND NOT EXISTS(SELECT FROM knowledge_review_issues WHERE version_id=NEW.id)
      AND EXISTS(SELECT FROM knowledge_chunks WHERE version_id=NEW.id)
      AND NOT EXISTS(SELECT FROM knowledge_chunks c WHERE c.version_id=NEW.id AND
         (substring(NEW.text FROM c.char_start+1 FOR c.char_end-c.char_start)<>c.text
          OR NOT EXISTS(SELECT FROM knowledge_embeddings e JOIN knowledge_state s ON s.active_space_id=e.space_id
             WHERE e.chunk_id=c.id))) THEN RETURN NEW; END IF;
   RAISE EXCEPTION 'Publication requires reviewed scopes, correct locators and complete active-space vectors';
 END IF;
 IF TG_OP='UPDATE' AND OLD.status='published' AND NEW.status IN ('withdrawn','superseded')
    AND (to_jsonb(OLD)-'status'-'checksum')=(to_jsonb(NEW)-'status'-'checksum') THEN RETURN NEW; END IF;
 RAISE EXCEPTION 'Retained knowledge version is immutable';
END $$;


--
-- Name: knowledge_reject_change(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.knowledge_reject_change() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN RAISE EXCEPTION 'Retained knowledge evidence is immutable'; END $$;


--
-- Name: preserve_account_kind(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.preserve_account_kind() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF NEW.account_kind IS DISTINCT FROM OLD.account_kind THEN
        RAISE EXCEPTION 'Account kind is immutable.' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;


--
-- Name: preserve_auth_identity(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.preserve_auth_identity() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF TG_TABLE_NAME='workspaces' THEN
        IF ROW(NEW.id,NEW.kind) IS DISTINCT FROM ROW(OLD.id,OLD.kind) THEN
            RAISE EXCEPTION 'Workspace identity is immutable.' USING ERRCODE='23514';
        END IF;
    ELSIF TG_TABLE_NAME='auth_sessions' THEN
        IF ROW(NEW.id,NEW.context_id,NEW.token_digest,NEW.workspace_id,NEW.workspace_kind,NEW.owner_account_id,NEW.credential_version,NEW.demo_generation)
            IS DISTINCT FROM ROW(OLD.id,OLD.context_id,OLD.token_digest,OLD.workspace_id,OLD.workspace_kind,OLD.owner_account_id,OLD.credential_version,OLD.demo_generation) THEN
            RAISE EXCEPTION 'Session identity is immutable.' USING ERRCODE='23514';
        END IF;
    ELSIF ROW(NEW.id,NEW.username) IS DISTINCT FROM ROW(OLD.id,OLD.username) THEN
        RAISE EXCEPTION 'Account identity is immutable.' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;


--
-- Name: preserve_catalog_label(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.preserve_catalog_label() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF NEW.name IS DISTINCT FROM OLD.name THEN RAISE EXCEPTION 'Catalog labels are immutable; use a new definition/version.'; END IF;
    RETURN NEW;
END;
$$;


--
-- Name: preserve_checklist_edit(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.preserve_checklist_edit() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF TG_OP='DELETE' AND NOT EXISTS (SELECT 1 FROM public.providers WHERE id=OLD.provider_id) THEN RETURN OLD; END IF;
    RAISE EXCEPTION 'Checklist edit history is immutable.';
END;
$$;


--
-- Name: preserve_provider_profile(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.preserve_provider_profile() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF TG_OP='UPDATE' AND ROW(NEW.id,NEW.creation_request_id,NEW.name,NEW.checklist_template_id,NEW.proposed_start_date)
        IS DISTINCT FROM ROW(OLD.id,OLD.creation_request_id,OLD.name,OLD.checklist_template_id,OLD.proposed_start_date) THEN
        RAISE EXCEPTION 'Provider profile and assigned checklist version are fixed.';
    END IF;
    IF TG_OP='INSERT' THEN PERFORM id FROM checklist_templates WHERE id=NEW.checklist_template_id FOR UPDATE; END IF;
    RETURN NEW;
END;
$$;


--
-- Name: preserve_requirement_comment(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.preserve_requirement_comment() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF TG_OP='DELETE' AND NOT EXISTS (SELECT 1 FROM public.providers WHERE id=OLD.provider_id) THEN RETURN OLD; END IF;
    RAISE EXCEPTION 'Requirement comments are immutable.';
END;
$$;


--
-- Name: preserve_requirement_owner(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.preserve_requirement_owner() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF ROW(NEW.id,NEW.provider_id,NEW.checklist_template_id,NEW.requirement_definition_id,
           NEW.initial_status,NEW.initial_scheduled_date,NEW.initial_deadline)
        IS DISTINCT FROM ROW(OLD.id,OLD.provider_id,OLD.checklist_template_id,OLD.requirement_definition_id,
                             OLD.initial_status,OLD.initial_scheduled_date,OLD.initial_deadline) THEN
        RAISE EXCEPTION 'Requirement ownership, origin, and initial values are fixed.';
    END IF;
    RETURN NEW;
END;
$$;


--
-- Name: preserve_status_choice(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.preserve_status_choice() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF TG_OP='DELETE' AND (
        NOT EXISTS(SELECT FROM workspaces WHERE id=OLD.workspace_id)
        OR (OLD.provider_id IS NOT NULL AND NOT EXISTS(SELECT FROM providers WHERE id=OLD.provider_id))
    ) THEN RETURN OLD; END IF;
    RAISE EXCEPTION 'Status choices are immutable.';
END $$;


--
-- Name: preserve_template_identity(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.preserve_template_identity() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF ROW(NEW.id,NEW.provider_type_id,NEW.template_version) IS DISTINCT FROM ROW(OLD.id,OLD.provider_type_id,OLD.template_version) THEN
        RAISE EXCEPTION 'Checklist version identity is immutable.';
    END IF;
    RETURN NEW;
END;
$$;


--
-- Name: preserve_template_membership(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.preserve_template_membership() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE old_template integer; new_template integer;
BEGIN
    IF TG_OP<>'INSERT' THEN old_template:=OLD.checklist_template_id; END IF;
    IF TG_OP<>'DELETE' THEN new_template:=NEW.checklist_template_id; END IF;
    PERFORM id FROM checklist_templates WHERE id IN (old_template,new_template) ORDER BY id FOR UPDATE;
    IF EXISTS (SELECT 1 FROM providers WHERE checklist_template_id IN (old_template,new_template)) THEN
        RAISE EXCEPTION 'An assigned checklist version is immutable.';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;


--
-- Name: preserve_workspace_owner(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.preserve_workspace_owner() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF NEW.workspace_id IS DISTINCT FROM OLD.workspace_id THEN
        RAISE EXCEPTION 'Workspace ownership is immutable.' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;


--
-- Name: qa_check_quote(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.qa_check_quote() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF (SELECT substring(text FROM NEW.quote_start+1 FOR NEW.quote_end-NEW.quote_start)
        FROM knowledge_chunks WHERE id=NEW.chunk_id) IS DISTINCT FROM NEW.quote THEN
        RAISE EXCEPTION 'Citation quote must match its retained passage span';
    END IF;
    RETURN NEW;
END $$;


--
-- Name: qa_evidence_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.qa_evidence_guard() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF TG_OP='DELETE' AND NOT EXISTS (SELECT FROM qa_runs WHERE id=OLD.run_id) THEN
        RETURN OLD;
    END IF;
    IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Retained question evidence is immutable'; END IF;
    IF (SELECT state FROM qa_runs WHERE id=NEW.run_id FOR UPDATE) <> 'processing' THEN
        RAISE EXCEPTION 'A terminal answer cannot acquire more evidence';
    END IF;
    RETURN NEW;
END $$;


--
-- Name: qa_progress_check_quote(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.qa_progress_check_quote() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF (SELECT substring(text FROM NEW.quote_start+1 FOR NEW.quote_end-NEW.quote_start)
        FROM qa_progress_evidence WHERE run_id=NEW.run_id AND position=NEW.evidence_position)
        IS DISTINCT FROM NEW.quote THEN
        RAISE EXCEPTION 'Progress citation must match its captured evidence span';
    END IF;
    RETURN NEW;
END $$;


--
-- Name: qa_progress_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.qa_progress_guard() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE run_state text; run_mode text;
BEGIN
    IF TG_OP='DELETE' AND NOT EXISTS (
        SELECT FROM qa_runs r JOIN providers p ON p.id=r.provider_id WHERE r.id=OLD.run_id
    ) THEN RETURN OLD; END IF;
    IF TG_OP<>'INSERT' THEN RAISE EXCEPTION 'Retained progress evidence is immutable'; END IF;
    SELECT state,mode INTO run_state,run_mode FROM qa_runs WHERE id=NEW.run_id FOR UPDATE;
    IF run_state IS DISTINCT FROM 'processing' OR run_mode IS DISTINCT FROM 'unified' THEN
        RAISE EXCEPTION 'Only processing unified questions can acquire progress evidence';
    END IF;
    RETURN NEW;
END $$;


--
-- Name: qa_run_guard(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.qa_run_guard() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
BEGIN
    IF TG_OP='INSERT' AND NEW.state='processing' THEN RETURN NEW; END IF;
    IF TG_OP='DELETE' AND NOT EXISTS (SELECT FROM providers WHERE id=OLD.provider_id) THEN RETURN OLD; END IF;
    IF TG_OP<>'UPDATE' OR OLD.state<>'processing' THEN
        RAISE EXCEPTION 'A retained answer can only leave processing once';
    END IF;
    IF NEW.state='processing' OR
        (to_jsonb(NEW) - ARRAY['state','outcome','completed_at','generation_model','explanation','missing_facts','conflict_explanation','failure_message','became_outdated','guidance_unavailable'])
        IS DISTINCT FROM
        (to_jsonb(OLD) - ARRAY['state','outcome','completed_at','generation_model','explanation','missing_facts','conflict_explanation','failure_message','became_outdated','guidance_unavailable']) THEN
        RAISE EXCEPTION 'Captured question identity is immutable';
    END IF;
    IF NEW.mode='licensing' AND EXISTS (
        SELECT FROM qa_claims WHERE run_id=NEW.id AND position>12
    ) THEN RAISE EXCEPTION 'Licensing answers retain at most 12 claims'; END IF;
    IF (NEW.outcome='supported' AND NOT EXISTS (SELECT FROM qa_claims WHERE run_id=NEW.id))
        OR (NEW.outcome IN ('cannot_answer','service_unavailable') AND EXISTS (SELECT FROM qa_claims WHERE run_id=NEW.id))
        OR EXISTS (
            SELECT FROM qa_claims c WHERE c.run_id=NEW.id AND NOT EXISTS (
                SELECT FROM qa_citations e WHERE e.run_id=c.run_id AND e.claim_position=c.position
            ) AND NOT EXISTS (
                SELECT FROM qa_progress_citations e WHERE e.run_id=c.run_id AND e.claim_position=c.position
            )
        ) THEN RAISE EXCEPTION 'Terminal claims require validated citation evidence'; END IF;
    RETURN NEW;
END $$;


--
-- Name: require_demo_session(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.require_demo_session() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
DECLARE scope_id integer;
BEGIN
    IF TG_TABLE_NAME='workspaces' THEN scope_id:=NEW.id;
    ELSIF TG_OP='DELETE' THEN scope_id:=OLD.workspace_id;
    ELSE scope_id:=NEW.workspace_id;
    END IF;
    IF EXISTS(SELECT FROM workspaces WHERE id=scope_id AND kind='demo')
       AND (SELECT count(*) FROM auth_sessions WHERE workspace_id=scope_id)<>1 THEN
        RAISE EXCEPTION 'A demo workspace requires exactly one session.' USING ERRCODE='23514';
    END IF;
    RETURN NULL;
END $$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: auth_demo_control; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_demo_control (
    singleton boolean DEFAULT true NOT NULL,
    enabled boolean DEFAULT false NOT NULL,
    generation bigint DEFAULT 1 NOT NULL,
    CONSTRAINT auth_demo_control_generation_check CHECK ((generation > 0)),
    CONSTRAINT auth_demo_control_singleton_check CHECK (singleton)
);


--
-- Name: TABLE auth_demo_control; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.auth_demo_control IS 'Shared demo admission switch and revocation generation; no visitor identity.';


--
-- Name: auth_login_windows; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_login_windows (
    bucket text NOT NULL,
    window_start timestamp with time zone NOT NULL,
    attempts integer NOT NULL,
    CONSTRAINT auth_login_windows_attempts_check CHECK ((attempts > 0)),
    CONSTRAINT auth_login_windows_bucket_check CHECK ((bucket = ANY (ARRAY['all'::text, 'demo'::text, 'owner'::text])))
);


--
-- Name: TABLE auth_login_windows; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.auth_login_windows IS 'Bounded shared login-attempt counters with no credential payloads.';


--
-- Name: auth_sessions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.auth_sessions (
    id integer NOT NULL,
    context_id uuid DEFAULT gen_random_uuid() NOT NULL,
    token_digest bytea NOT NULL,
    workspace_id integer NOT NULL,
    workspace_kind text NOT NULL,
    owner_account_id integer,
    credential_version integer,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    demo_generation bigint,
    CONSTRAINT auth_sessions_check CHECK ((expires_at > created_at)),
    CONSTRAINT auth_sessions_check1 CHECK ((((workspace_kind = 'demo'::text) AND (owner_account_id IS NULL) AND (credential_version IS NULL)) OR ((workspace_kind = 'permanent'::text) AND (owner_account_id IS NOT NULL) AND (credential_version IS NOT NULL) AND (credential_version > 0)))),
    CONSTRAINT auth_sessions_demo_generation_check CHECK ((((workspace_kind = 'demo'::text) AND (demo_generation IS NOT NULL) AND (demo_generation >= 0)) OR ((workspace_kind = 'permanent'::text) AND (demo_generation IS NULL)))),
    CONSTRAINT auth_sessions_token_digest_check CHECK ((octet_length(token_digest) = 32))
);


--
-- Name: TABLE auth_sessions; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.auth_sessions IS 'Revocable opaque-token digests and captured browser session identities.';


--
-- Name: auth_sessions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.auth_sessions ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.auth_sessions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: checklist_edits; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.checklist_edits (
    id integer NOT NULL,
    operation_id uuid NOT NULL,
    provider_id integer NOT NULL,
    requirement_id integer NOT NULL,
    expected_version integer NOT NULL,
    resulting_version integer NOT NULL,
    previous_status text NOT NULL,
    previous_scheduled_date date,
    previous_deadline date,
    applied_status text NOT NULL,
    applied_scheduled_date date,
    applied_deadline date,
    reviewer_role text NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    comment text,
    workspace_id integer NOT NULL,
    CONSTRAINT checklist_edits_applied_status_check CHECK ((btrim(applied_status) <> ''::text)),
    CONSTRAINT checklist_edits_check CHECK ((resulting_version = (expected_version + 1))),
    CONSTRAINT checklist_edits_check1 CHECK ((((previous_status IS DISTINCT FROM applied_status) OR (previous_scheduled_date IS DISTINCT FROM applied_scheduled_date)) OR (previous_deadline IS DISTINCT FROM applied_deadline))),
    CONSTRAINT checklist_edits_comment_check CHECK (((comment IS NULL) OR ((comment !~ '^[[:space:]]|[[:space:]]$'::text) AND ((length(comment) >= 1) AND (length(comment) <= 2000)) AND (comment ~ '[^[:space:]]'::text)))),
    CONSTRAINT checklist_edits_expected_version_check CHECK ((expected_version >= 0)),
    CONSTRAINT checklist_edits_previous_status_check CHECK ((btrim(previous_status) <> ''::text)),
    CONSTRAINT checklist_edits_reviewer_role_check CHECK ((reviewer_role = 'manager'::text))
);


--
-- Name: TABLE checklist_edits; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.checklist_edits IS 'One row stores the before-and-after evidence for one direct Manager checklist save.';


--
-- Name: checklist_edits_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.checklist_edits ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.checklist_edits_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: checklist_templates; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.checklist_templates (
    id integer NOT NULL,
    provider_type_id integer NOT NULL,
    template_version integer NOT NULL,
    CONSTRAINT checklist_templates_template_version_check CHECK ((template_version > 0))
);


--
-- Name: TABLE checklist_templates; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.checklist_templates IS 'One row stores one complete checklist version for a provider type.';


--
-- Name: checklist_templates_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.checklist_templates ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.checklist_templates_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: demo_ai_slots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.demo_ai_slots (
    slot_id integer NOT NULL,
    workspace_id integer,
    lease_generation bigint DEFAULT 0 NOT NULL,
    leased_until timestamp with time zone,
    CONSTRAINT demo_ai_slots_deadline_check CHECK (((workspace_id IS NULL) OR (leased_until IS NOT NULL))),
    CONSTRAINT demo_ai_slots_generation_check CHECK ((lease_generation >= 0)),
    CONSTRAINT demo_ai_slots_id_check CHECK (((slot_id >= 1) AND (slot_id <= 4)))
);


--
-- Name: TABLE demo_ai_slots; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.demo_ai_slots IS 'Four reusable expiring operational leases; no retained question records.';


--
-- Name: demo_challenge_claims; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.demo_challenge_claims (
    token_digest bytea NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    CONSTRAINT demo_challenge_claims_digest_check CHECK ((octet_length(token_digest) = 32))
);


--
-- Name: TABLE demo_challenge_claims; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.demo_challenge_claims IS 'Expiring accepted challenge digests only; never raw tokens or visitor metadata.';


--
-- Name: demo_usage; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.demo_usage (
    workspace_id integer NOT NULL,
    workspace_kind text DEFAULT 'demo'::text NOT NULL,
    providers_count integer DEFAULT 0 NOT NULL,
    updates_count integer DEFAULT 0 NOT NULL,
    comments_count integer DEFAULT 0 NOT NULL,
    edits_count integer DEFAULT 0 NOT NULL,
    choices_count integer DEFAULT 0 NOT NULL,
    ai_submissions integer DEFAULT 0 NOT NULL,
    ai_minute_count integer DEFAULT 0 NOT NULL,
    ai_minute_start timestamp with time zone,
    CONSTRAINT demo_usage_ai_minute_count_check CHECK ((ai_minute_count >= 0)),
    CONSTRAINT demo_usage_ai_submissions_check CHECK ((ai_submissions >= 0)),
    CONSTRAINT demo_usage_choices_check CHECK ((choices_count >= 0)),
    CONSTRAINT demo_usage_comments_check CHECK ((comments_count >= 0)),
    CONSTRAINT demo_usage_edits_check CHECK ((edits_count >= 0)),
    CONSTRAINT demo_usage_kind_check CHECK ((workspace_kind = 'demo'::text)),
    CONSTRAINT demo_usage_minute_check CHECK (((ai_minute_start IS NOT NULL) OR (ai_minute_count = 0))),
    CONSTRAINT demo_usage_providers_check CHECK ((providers_count >= 0)),
    CONSTRAINT demo_usage_updates_check CHECK ((updates_count >= 0))
);


--
-- Name: TABLE demo_usage; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.demo_usage IS 'Aggregate temporary demo consumption only; no question identifiers or content.';


--
-- Name: embedding_spaces; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.embedding_spaces (
    id integer NOT NULL,
    model text NOT NULL,
    version text NOT NULL,
    dimensions integer NOT NULL,
    CONSTRAINT embedding_spaces_dimensions_check CHECK (((dimensions >= 1) AND (dimensions <= 16000))),
    CONSTRAINT embedding_spaces_model_check CHECK ((btrim(model) <> ''::text)),
    CONSTRAINT embedding_spaces_version_check CHECK ((btrim(version) <> ''::text))
);


--
-- Name: TABLE embedding_spaces; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.embedding_spaces IS 'Immutable identity for compatible embedding vectors.';


--
-- Name: embedding_spaces_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.embedding_spaces ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.embedding_spaces_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: knowledge_chunks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.knowledge_chunks (
    id integer NOT NULL,
    version_id integer NOT NULL,
    section text NOT NULL,
    page integer,
    char_start integer NOT NULL,
    char_end integer NOT NULL,
    text text NOT NULL,
    terms tsvector GENERATED ALWAYS AS (to_tsvector('english'::regconfig, text)) STORED,
    CONSTRAINT knowledge_chunks_char_start_check CHECK ((char_start >= 0)),
    CONSTRAINT knowledge_chunks_check CHECK (((char_end - char_start) = char_length(text))),
    CONSTRAINT knowledge_chunks_page_check CHECK ((page > 0)),
    CONSTRAINT knowledge_chunks_section_check CHECK ((btrim(section) <> ''::text)),
    CONSTRAINT knowledge_chunks_text_check CHECK ((btrim(text) <> ''::text))
);


--
-- Name: TABLE knowledge_chunks; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.knowledge_chunks IS 'Immutable published passages with offsets into the retained extraction.';


--
-- Name: knowledge_chunks_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.knowledge_chunks ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.knowledge_chunks_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: knowledge_documents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.knowledge_documents (
    id integer NOT NULL,
    source_key text NOT NULL,
    title text NOT NULL,
    source_kind text NOT NULL,
    publisher text NOT NULL,
    original_url text,
    CONSTRAINT knowledge_documents_check CHECK (((source_kind = 'official'::text) = (original_url IS NOT NULL))),
    CONSTRAINT knowledge_documents_publisher_check CHECK ((btrim(publisher) <> ''::text)),
    CONSTRAINT knowledge_documents_source_key_check CHECK ((btrim(source_key) <> ''::text)),
    CONSTRAINT knowledge_documents_source_kind_check CHECK ((source_kind = ANY (ARRAY['official'::text, 'internal'::text]))),
    CONSTRAINT knowledge_documents_title_check CHECK ((btrim(title) <> ''::text))
);


--
-- Name: TABLE knowledge_documents; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.knowledge_documents IS 'Immutable configured source identity and provenance.';


--
-- Name: knowledge_documents_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.knowledge_documents ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.knowledge_documents_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: knowledge_embeddings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.knowledge_embeddings (
    chunk_id integer NOT NULL,
    space_id integer NOT NULL,
    dimensions integer NOT NULL,
    embedding public.vector NOT NULL,
    CONSTRAINT knowledge_embeddings_check CHECK (((public.vector_dims(embedding) = dimensions) AND (public.vector_norm(embedding) > (0)::double precision)))
);


--
-- Name: TABLE knowledge_embeddings; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.knowledge_embeddings IS 'A complete vector for a specific passage and compatible model space.';


--
-- Name: knowledge_publications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.knowledge_publications (
    id integer NOT NULL,
    operation_id uuid NOT NULL,
    request_hash text NOT NULL,
    action text NOT NULL,
    version_id integer NOT NULL,
    draft_revision integer NOT NULL,
    corpus_revision bigint NOT NULL,
    superseded_version_id integer,
    decided_at timestamp with time zone DEFAULT now() NOT NULL,
    role text DEFAULT 'manager'::text NOT NULL,
    CONSTRAINT knowledge_publications_action_check CHECK ((action = ANY (ARRAY['create'::text, 'edit'::text, 'publish'::text, 'withdraw'::text]))),
    CONSTRAINT knowledge_publications_corpus_revision_check CHECK ((corpus_revision >= 0)),
    CONSTRAINT knowledge_publications_draft_revision_check CHECK ((draft_revision > 0)),
    CONSTRAINT knowledge_publications_request_hash_check CHECK ((length(request_hash) = 64)),
    CONSTRAINT knowledge_publications_role_check CHECK ((role = 'manager'::text))
);


--
-- Name: TABLE knowledge_publications; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.knowledge_publications IS 'Immutable simulated Manager operation receipts including supersession history.';


--
-- Name: knowledge_publications_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.knowledge_publications ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.knowledge_publications_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: knowledge_review_issues; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.knowledge_review_issues (
    version_id integer NOT NULL,
    issue text NOT NULL,
    CONSTRAINT knowledge_review_issues_issue_check CHECK ((btrim(issue) <> ''::text))
);


--
-- Name: TABLE knowledge_review_issues; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.knowledge_review_issues IS 'Unresolved review issues that block publication.';


--
-- Name: knowledge_scopes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.knowledge_scopes (
    version_id integer NOT NULL,
    provider_type_id integer NOT NULL,
    jurisdiction text NOT NULL,
    topic text NOT NULL,
    CONSTRAINT knowledge_scopes_jurisdiction_check CHECK ((btrim(jurisdiction) <> ''::text)),
    CONSTRAINT knowledge_scopes_topic_check CHECK ((btrim(topic) <> ''::text))
);


--
-- Name: TABLE knowledge_scopes; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.knowledge_scopes IS 'Reviewed version applicability by configured provider type, jurisdiction and topic.';


--
-- Name: knowledge_state; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.knowledge_state (
    singleton boolean DEFAULT true NOT NULL,
    revision bigint DEFAULT 0 NOT NULL,
    active_space_id integer NOT NULL,
    CONSTRAINT knowledge_state_revision_check CHECK ((revision >= 0)),
    CONSTRAINT knowledge_state_singleton_check CHECK (singleton)
);


--
-- Name: TABLE knowledge_state; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.knowledge_state IS 'Atomic published corpus revision and active vector space.';


--
-- Name: knowledge_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.knowledge_versions (
    id integer NOT NULL,
    document_id integer NOT NULL,
    status text DEFAULT 'draft'::text NOT NULL,
    draft_revision integer DEFAULT 1 NOT NULL,
    stated_revision text,
    original bytea NOT NULL,
    checksum text GENERATED ALWAYS AS (encode(sha256(original), 'hex'::text)) STORED,
    media_type text NOT NULL,
    text text NOT NULL,
    retrieved_at timestamp with time zone NOT NULL,
    reviewed_at timestamp with time zone,
    effective_from date,
    effective_to date,
    CONSTRAINT knowledge_versions_check CHECK ((effective_from <= effective_to)),
    CONSTRAINT knowledge_versions_check1 CHECK (((status = 'draft'::text) = (reviewed_at IS NULL))),
    CONSTRAINT knowledge_versions_draft_revision_check CHECK ((draft_revision > 0)),
    CONSTRAINT knowledge_versions_media_type_check CHECK ((media_type = ANY (ARRAY['text/plain'::text, 'text/html'::text, 'application/pdf'::text]))),
    CONSTRAINT knowledge_versions_original_check CHECK (((octet_length(original) >= 1) AND (octet_length(original) <= 16777216))),
    CONSTRAINT knowledge_versions_status_check CHECK ((status = ANY (ARRAY['draft'::text, 'published'::text, 'superseded'::text, 'withdrawn'::text]))),
    CONSTRAINT knowledge_versions_text_check CHECK ((btrim(text) <> ''::text))
);


--
-- Name: TABLE knowledge_versions; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.knowledge_versions IS 'Draft or retained source bytes, effective dates and immutable published evidence.';


--
-- Name: knowledge_versions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.knowledge_versions ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.knowledge_versions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: owner_accounts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.owner_accounts (
    id integer NOT NULL,
    username text NOT NULL,
    password_hash text NOT NULL,
    credential_version integer DEFAULT 1 NOT NULL,
    workspace_id integer NOT NULL,
    workspace_kind text DEFAULT 'permanent'::text NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    account_kind text DEFAULT 'primary'::text NOT NULL,
    CONSTRAINT owner_accounts_credential_version_check CHECK ((credential_version > 0)),
    CONSTRAINT owner_accounts_kind_check CHECK ((account_kind = ANY (ARRAY['primary'::text, 'persistent_demo_admin'::text]))),
    CONSTRAINT owner_accounts_named_admin_check CHECK (((account_kind = 'persistent_demo_admin'::text) = (username = 'demo-persistent-storage'::text))),
    CONSTRAINT owner_accounts_password_hash_check CHECK ((btrim(password_hash) <> ''::text)),
    CONSTRAINT owner_accounts_username_check CHECK (((username ~ '^[a-z0-9._-]{3,64}$'::text) AND (username <> 'demo'::text))),
    CONSTRAINT owner_accounts_workspace_kind_check CHECK ((workspace_kind = 'permanent'::text))
);


--
-- Name: TABLE owner_accounts; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.owner_accounts IS 'Privately provisioned primary and fixed persistent-demo administrator sharing one permanent workspace.';


--
-- Name: owner_accounts_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.owner_accounts ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.owner_accounts_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: provider_types; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.provider_types (
    id integer NOT NULL,
    name text NOT NULL,
    CONSTRAINT provider_types_name_check CHECK ((btrim(name) <> ''::text))
);


--
-- Name: TABLE provider_types; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.provider_types IS 'One row stores one provider type.';


--
-- Name: provider_types_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.provider_types ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.provider_types_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: providers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.providers (
    id integer NOT NULL,
    creation_request_id uuid NOT NULL,
    name text NOT NULL,
    checklist_template_id integer NOT NULL,
    proposed_start_date date,
    archived_at timestamp with time zone,
    workspace_id integer NOT NULL,
    CONSTRAINT providers_name_check CHECK ((btrim(name) <> ''::text))
);


--
-- Name: TABLE providers; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.providers IS 'One row stores one fictional provider and their assigned checklist version.';


--
-- Name: providers_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.providers ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.providers_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: qa_citations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.qa_citations (
    run_id integer NOT NULL,
    claim_position integer NOT NULL,
    "position" integer NOT NULL,
    chunk_id integer NOT NULL,
    context_order integer NOT NULL,
    quote text NOT NULL,
    quote_start integer NOT NULL,
    quote_end integer NOT NULL,
    CONSTRAINT qa_citations_check CHECK (((quote_end - quote_start) = char_length(quote))),
    CONSTRAINT qa_citations_position_check CHECK ((("position" >= 1) AND ("position" <= 8))),
    CONSTRAINT qa_citations_quote_check CHECK ((btrim(quote) <> ''::text)),
    CONSTRAINT qa_citations_quote_start_check CHECK ((quote_start >= 0))
);


--
-- Name: TABLE qa_citations; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.qa_citations IS 'A claim’s exact end-exclusive, passage-relative quote from supplied generation context.';


--
-- Name: qa_claims; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.qa_claims (
    run_id integer NOT NULL,
    "position" integer NOT NULL,
    text text NOT NULL,
    CONSTRAINT qa_claims_position_check CHECK ((("position" >= 1) AND ("position" <= 240))),
    CONSTRAINT qa_claims_text_check CHECK ((btrim(text) <> ''::text))
);


--
-- Name: TABLE qa_claims; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.qa_claims IS 'An ordered answer claim with separately retained supporting citations.';


--
-- Name: qa_corpus_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.qa_corpus_versions (
    run_id integer NOT NULL,
    version_id integer NOT NULL
);


--
-- Name: TABLE qa_corpus_versions; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.qa_corpus_versions IS 'Eligible approved source version membership captured before outbound work.';


--
-- Name: qa_progress_citations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.qa_progress_citations (
    run_id integer NOT NULL,
    claim_position integer NOT NULL,
    "position" integer NOT NULL,
    evidence_position integer NOT NULL,
    quote text NOT NULL,
    quote_start integer NOT NULL,
    quote_end integer NOT NULL,
    CONSTRAINT qa_progress_citations_check CHECK (((quote_end - quote_start) = char_length(quote))),
    CONSTRAINT qa_progress_citations_position_check CHECK (("position" > 0)),
    CONSTRAINT qa_progress_citations_quote_check CHECK ((btrim(quote) <> ''::text)),
    CONSTRAINT qa_progress_citations_quote_start_check CHECK ((quote_start >= 0))
);


--
-- Name: TABLE qa_progress_citations; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.qa_progress_citations IS 'Exact end-exclusive spans of supplied progress evidence supporting each immutable answer claim, separate from licensing-source citations.';


--
-- Name: qa_progress_evidence; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.qa_progress_evidence (
    run_id integer NOT NULL,
    "position" integer NOT NULL,
    provider_id integer NOT NULL,
    kind text NOT NULL,
    text text NOT NULL,
    label text NOT NULL,
    requirement_id integer,
    update_id integer,
    suggestion_id integer,
    review_id integer,
    edit_id integer,
    created_at timestamp with time zone,
    review_state text,
    attribution_text text,
    clipped boolean DEFAULT false NOT NULL,
    CONSTRAINT qa_progress_evidence_check CHECK (((attribution_text IS NULL) OR ((btrim(attribution_text) <> ''::text) AND (strpos(text, attribution_text) > 0)))),
    CONSTRAINT qa_progress_evidence_check1 CHECK (((attribution_text IS NULL) OR ((kind = ANY (ARRAY['update'::text, 'review'::text])) AND (NOT clipped)))),
    CONSTRAINT qa_progress_evidence_check2 CHECK ((((kind = 'provider'::text) AND (num_nonnulls(requirement_id, update_id, suggestion_id, review_id, edit_id, created_at, review_state) = 0)) OR ((kind = 'requirement'::text) AND (requirement_id IS NOT NULL) AND (num_nonnulls(update_id, suggestion_id, review_id, edit_id, created_at, review_state) = 0)) OR ((kind = 'update'::text) AND (update_id IS NOT NULL) AND (created_at IS NOT NULL) AND (review_state IS NOT NULL) AND (num_nonnulls(suggestion_id, review_id, edit_id) = 0)) OR ((kind = 'review'::text) AND (num_nonnulls(requirement_id, update_id, suggestion_id, review_id, created_at, review_state) = 6) AND (edit_id IS NULL)) OR ((kind = 'edit'::text) AND (num_nonnulls(requirement_id, edit_id, created_at, review_state) = 4) AND (num_nonnulls(update_id, suggestion_id, review_id) = 0)))),
    CONSTRAINT qa_progress_evidence_kind_check CHECK ((kind = ANY (ARRAY['provider'::text, 'requirement'::text, 'update'::text, 'review'::text, 'edit'::text]))),
    CONSTRAINT qa_progress_evidence_label_check CHECK ((btrim(label) <> ''::text)),
    CONSTRAINT qa_progress_evidence_position_check CHECK (("position" > 0)),
    CONSTRAINT qa_progress_evidence_text_check CHECK ((btrim(text) <> ''::text))
);


--
-- Name: TABLE qa_progress_evidence; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.qa_progress_evidence IS 'Exact supplied progress excerpts with positive run-local identities and relationally enforced provider/history ownership; history is bounded to 50 events and 24000 characters.';


--
-- Name: qa_progress_requirements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.qa_progress_requirements (
    run_id integer NOT NULL,
    requirement_id integer NOT NULL,
    provider_id integer NOT NULL,
    checklist_template_id integer,
    requirement_definition_id integer NOT NULL,
    name text NOT NULL,
    status text NOT NULL,
    scheduled_date date,
    deadline date,
    version integer NOT NULL,
    status_choice_id integer,
    CONSTRAINT qa_progress_requirements_name_check CHECK ((btrim(name) <> ''::text)),
    CONSTRAINT qa_progress_requirements_status_check CHECK ((btrim(status) <> ''::text)),
    CONSTRAINT qa_progress_requirements_version_check CHECK ((version >= 0))
);


--
-- Name: TABLE qa_progress_requirements; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.qa_progress_requirements IS 'Complete captured checklist, including assigned membership, saved values, dates, names and versions; no derived dashboard counts.';


--
-- Name: COLUMN qa_progress_requirements.status_choice_id; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON COLUMN public.qa_progress_requirements.status_choice_id IS 'Custom vocabulary identity matched at capture time, if any.';


--
-- Name: qa_progress_snapshots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.qa_progress_snapshots (
    run_id integer NOT NULL,
    provider_id integer NOT NULL,
    creation_request_id uuid NOT NULL,
    checklist_template_id integer NOT NULL,
    template_version integer NOT NULL,
    name text NOT NULL,
    provider_type text NOT NULL,
    proposed_start_date date,
    archived_at timestamp with time zone,
    captured_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    as_of date NOT NULL,
    history_truncated boolean NOT NULL,
    fingerprint text NOT NULL,
    monitoring_rules_version text DEFAULT '2'::text NOT NULL,
    CONSTRAINT qa_progress_snapshots_fingerprint_check CHECK ((fingerprint ~ '^[a-f0-9]{64}$'::text)),
    CONSTRAINT qa_progress_snapshots_monitoring_rules_version_check CHECK ((monitoring_rules_version = ANY (ARRAY['1'::text, '2'::text]))),
    CONSTRAINT qa_progress_snapshots_name_check CHECK ((btrim(name) <> ''::text)),
    CONSTRAINT qa_progress_snapshots_provider_type_check CHECK ((btrim(provider_type) <> ''::text)),
    CONSTRAINT qa_progress_snapshots_template_version_check CHECK ((template_version > 0))
);


--
-- Name: TABLE qa_progress_snapshots; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.qa_progress_snapshots IS 'Immutable fictional provider profile and full-progress freshness identity captured before unified outbound work; never embedded.';


--
-- Name: qa_question_plans; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.qa_question_plans (
    run_id integer NOT NULL,
    scope text NOT NULL,
    reason text,
    responsibility_requested boolean NOT NULL,
    model text,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT qa_question_plans_model_check CHECK ((btrim(model) <> ''::text)),
    CONSTRAINT qa_question_plans_reason_check CHECK ((reason = ANY (ARRAY['clarify_question'::text, 'other_provider'::text, 'write_request'::text, 'unrelated_topic'::text]))),
    CONSTRAINT qa_question_plans_scope_check CHECK ((scope = ANY (ARRAY['onboarding'::text, 'licensing'::text, 'mixed'::text, 'clarification'::text, 'unsupported'::text])))
);


--
-- Name: TABLE qa_question_plans; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.qa_question_plans IS 'One immutable structured scope decision and planning model per unified question; no regeneration on retry.';


--
-- Name: qa_retrieved_chunks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.qa_retrieved_chunks (
    run_id integer NOT NULL,
    chunk_id integer NOT NULL,
    version_id integer NOT NULL,
    keyword_rank integer,
    vector_rank integer,
    fused_rank integer,
    context_order integer,
    CONSTRAINT qa_retrieved_chunks_check CHECK (((fused_rank IS NOT NULL) = ((keyword_rank IS NOT NULL) OR (vector_rank IS NOT NULL)))),
    CONSTRAINT qa_retrieved_chunks_check1 CHECK (((fused_rank IS NOT NULL) OR (context_order IS NOT NULL))),
    CONSTRAINT qa_retrieved_chunks_context_order_check CHECK (((context_order >= 1) AND (context_order <= 12))),
    CONSTRAINT qa_retrieved_chunks_fused_rank_check CHECK (((fused_rank >= 1) AND (fused_rank <= 40))),
    CONSTRAINT qa_retrieved_chunks_keyword_rank_check CHECK (((keyword_rank >= 1) AND (keyword_rank <= 20))),
    CONSTRAINT qa_retrieved_chunks_vector_rank_check CHECK (((vector_rank >= 1) AND (vector_rank <= 20)))
);


--
-- Name: TABLE qa_retrieved_chunks; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.qa_retrieved_chunks IS 'One fused candidate or adjacent context passage, with path ranks and optional generation context order.';


--
-- Name: qa_run_topics; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.qa_run_topics (
    run_id integer NOT NULL,
    topic text NOT NULL,
    CONSTRAINT qa_run_topics_topic_check CHECK (((btrim(topic) <> ''::text) AND (topic = lower(btrim(topic)))))
);


--
-- Name: TABLE qa_run_topics; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.qa_run_topics IS 'One applicable topic resolved at capture and retained for later eligibility checks.';


--
-- Name: qa_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.qa_runs (
    id integer NOT NULL,
    request_id uuid NOT NULL,
    provider_id integer NOT NULL,
    provider_type_id integer NOT NULL,
    provider_name text NOT NULL,
    provider_type text NOT NULL,
    requirement_id integer,
    requirement_name text,
    topic_hint text,
    jurisdiction text NOT NULL,
    question text NOT NULL,
    as_of date NOT NULL,
    corpus_revision bigint NOT NULL,
    embedding_space_id integer NOT NULL,
    generation_model text,
    state text DEFAULT 'processing'::text NOT NULL,
    outcome text,
    explanation text,
    missing_facts text,
    conflict_explanation text,
    failure_message text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    completed_at timestamp with time zone,
    became_outdated boolean DEFAULT false NOT NULL,
    mode text DEFAULT 'licensing'::text NOT NULL,
    guidance_unavailable boolean DEFAULT false NOT NULL,
    CONSTRAINT qa_runs_check CHECK (((requirement_id IS NULL) = (requirement_name IS NULL))),
    CONSTRAINT qa_runs_check1 CHECK (((topic_hint IS NULL) OR (requirement_id IS NOT NULL))),
    CONSTRAINT qa_runs_check2 CHECK ((((state = 'processing'::text) AND (completed_at IS NULL) AND (outcome IS NULL) AND (NOT became_outdated)) OR ((state = 'completed'::text) AND (completed_at IS NOT NULL) AND (outcome IS NOT NULL) AND (outcome <> 'service_unavailable'::text)) OR ((state = 'failed'::text) AND (completed_at IS NOT NULL) AND (NOT (outcome IS DISTINCT FROM 'service_unavailable'::text))))),
    CONSTRAINT qa_runs_check3 CHECK (((state = 'failed'::text) = (failure_message IS NOT NULL))),
    CONSTRAINT qa_runs_check4 CHECK (((NOT (outcome IS DISTINCT FROM 'more_information_needed'::text)) = (missing_facts IS NOT NULL))),
    CONSTRAINT qa_runs_check5 CHECK (((NOT (outcome IS DISTINCT FROM 'conflicting_guidance'::text)) = (conflict_explanation IS NOT NULL))),
    CONSTRAINT qa_runs_check6 CHECK (((explanation IS NULL) OR ((state = 'completed'::text) AND (outcome = 'cannot_answer'::text)))),
    CONSTRAINT qa_runs_conflict_explanation_check CHECK ((btrim(conflict_explanation) <> ''::text)),
    CONSTRAINT qa_runs_corpus_revision_check CHECK ((corpus_revision >= 0)),
    CONSTRAINT qa_runs_explanation_check CHECK ((btrim(explanation) <> ''::text)),
    CONSTRAINT qa_runs_failure_message_check CHECK ((btrim(failure_message) <> ''::text)),
    CONSTRAINT qa_runs_generation_model_check CHECK ((btrim(generation_model) <> ''::text)),
    CONSTRAINT qa_runs_jurisdiction_check CHECK ((btrim(jurisdiction) <> ''::text)),
    CONSTRAINT qa_runs_missing_facts_check CHECK ((btrim(missing_facts) <> ''::text)),
    CONSTRAINT qa_runs_mode_check CHECK ((mode = ANY (ARRAY['licensing'::text, 'unified'::text]))),
    CONSTRAINT qa_runs_outcome_check CHECK ((outcome = ANY (ARRAY['supported'::text, 'more_information_needed'::text, 'conflicting_guidance'::text, 'cannot_answer'::text, 'service_unavailable'::text]))),
    CONSTRAINT qa_runs_provider_name_check CHECK ((btrim(provider_name) <> ''::text)),
    CONSTRAINT qa_runs_provider_type_check CHECK ((btrim(provider_type) <> ''::text)),
    CONSTRAINT qa_runs_question_check CHECK (((btrim(question) <> ''::text) AND (char_length(question) <= 2000))),
    CONSTRAINT qa_runs_state_check CHECK ((state = ANY (ARRAY['processing'::text, 'completed'::text, 'failed'::text])))
);


--
-- Name: TABLE qa_runs; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.qa_runs IS 'Captured read-only licensing questions with UUID receipts and immutable terminal outcomes.';


--
-- Name: qa_runs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.qa_runs ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.qa_runs_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: requirement_comments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.requirement_comments (
    id integer NOT NULL,
    operation_id uuid NOT NULL,
    provider_id integer NOT NULL,
    requirement_id integer NOT NULL,
    comment text NOT NULL,
    author_role text NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    workspace_id integer NOT NULL,
    CONSTRAINT requirement_comments_author_role_check CHECK ((author_role = ANY (ARRAY['proposer'::text, 'manager'::text]))),
    CONSTRAINT requirement_comments_comment_check CHECK (((comment !~ '^[[:space:]]|[[:space:]]$'::text) AND ((length(comment) >= 1) AND (length(comment) <= 2000)) AND (comment ~ '[^[:space:]]'::text)))
);


--
-- Name: TABLE requirement_comments; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.requirement_comments IS 'One row stores one immutable reported comment on one provider requirement.';


--
-- Name: requirement_comments_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.requirement_comments ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.requirement_comments_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: requirement_definitions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.requirement_definitions (
    id integer NOT NULL,
    name text NOT NULL,
    workspace_id integer,
    CONSTRAINT requirement_definitions_name_check CHECK ((btrim(name) <> ''::text))
);


--
-- Name: TABLE requirement_definitions; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.requirement_definitions IS 'One row stores one reusable requirement definition.';


--
-- Name: requirement_definitions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.requirement_definitions ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.requirement_definitions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: requirement_knowledge_links; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.requirement_knowledge_links (
    provider_type_id integer NOT NULL,
    requirement_definition_id integer NOT NULL,
    topic text NOT NULL,
    CONSTRAINT requirement_knowledge_links_topic_check CHECK ((btrim(topic) <> ''::text))
);


--
-- Name: TABLE requirement_knowledge_links; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.requirement_knowledge_links IS 'Configured type and definition bindings for optional question context.';


--
-- Name: requirements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.requirements (
    id integer NOT NULL,
    provider_id integer NOT NULL,
    checklist_template_id integer,
    requirement_definition_id integer NOT NULL,
    status text NOT NULL,
    scheduled_date date,
    deadline date,
    version integer DEFAULT 0 NOT NULL,
    initial_status text,
    initial_scheduled_date date,
    initial_deadline date,
    CONSTRAINT requirements_initial_values CHECK ((((checklist_template_id IS NOT NULL) AND (initial_status IS NULL) AND (initial_scheduled_date IS NULL) AND (initial_deadline IS NULL)) OR ((checklist_template_id IS NULL) AND (initial_status IS NOT NULL) AND (btrim(initial_status) <> ''::text)))),
    CONSTRAINT requirements_status_check CHECK ((btrim(status) <> ''::text)),
    CONSTRAINT requirements_version_check CHECK ((version >= 0))
);


--
-- Name: TABLE requirements; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.requirements IS 'One row stores one provider''s progress on a standard or provider-only requirement.';


--
-- Name: requirements_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.requirements ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.requirements_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: review_decisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.review_decisions (
    id integer NOT NULL,
    suggestion_id integer NOT NULL,
    outcome text NOT NULL,
    previous_status text NOT NULL,
    previous_scheduled_date date,
    applied_status text,
    applied_scheduled_date date,
    reviewer_role text NOT NULL,
    reviewed_at timestamp with time zone DEFAULT now() NOT NULL,
    comment text,
    CONSTRAINT review_decisions_applied_status_check CHECK (((applied_status IS NULL) OR (btrim(applied_status) <> ''::text))),
    CONSTRAINT review_decisions_check CHECK ((((outcome = 'rejected'::text) AND (applied_status IS NULL) AND (applied_scheduled_date IS NULL)) OR ((outcome <> 'rejected'::text) AND (applied_status IS NOT NULL)))),
    CONSTRAINT review_decisions_comment_check CHECK (((comment IS NULL) OR ((comment !~ '^[[:space:]]|[[:space:]]$'::text) AND ((length(comment) >= 1) AND (length(comment) <= 2000)) AND (comment ~ '[^[:space:]]'::text)))),
    CONSTRAINT review_decisions_outcome_check CHECK ((outcome = ANY (ARRAY['approved'::text, 'corrected'::text, 'rejected'::text]))),
    CONSTRAINT review_decisions_previous_status_check CHECK ((btrim(previous_status) <> ''::text)),
    CONSTRAINT review_decisions_reviewer_role_check CHECK ((reviewer_role = 'manager'::text))
);


--
-- Name: TABLE review_decisions; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.review_decisions IS 'One row stores the terminal Manager decision on one suggestion.';


--
-- Name: review_decisions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.review_decisions ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.review_decisions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: schema_migrations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.schema_migrations (
    version character varying NOT NULL
);


--
-- Name: status_choices; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.status_choices (
    id integer NOT NULL,
    operation_id uuid NOT NULL,
    label text NOT NULL,
    scope text NOT NULL,
    provider_id integer,
    requirement_id integer,
    reviewer_role text NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    workspace_id integer NOT NULL,
    CONSTRAINT status_choices_check CHECK ((((scope = 'global'::text) AND (provider_id IS NULL) AND (requirement_id IS NULL)) OR ((scope = 'requirement'::text) AND (provider_id IS NOT NULL) AND (requirement_id IS NOT NULL)))),
    CONSTRAINT status_choices_label_check CHECK ((((length(label) >= 1) AND (length(label) <= 80)) AND ((label COLLATE pg_unicode_fast) !~ '^[[:space:]]|[[:space:]]$'::text) AND ((label COLLATE pg_unicode_fast) !~ '[[:cntrl:]\u0080-\u009f\u2028\u2029]'::text) AND (casefold((label COLLATE pg_unicode_fast)) <> ALL (ARRAY['outstanding'::text, 'pending'::text, 'scheduled'::text, 'submitted'::text, 'incomplete'::text, 'signed'::text, 'received'::text, 'completed'::text, 'approved'::text, 'sent to candidate'::text])))),
    CONSTRAINT status_choices_reviewer_role_check CHECK ((reviewer_role = 'manager'::text))
);


--
-- Name: TABLE status_choices; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.status_choices IS 'One row stores one immutable Manager-created in-progress choice for a global or assigned-requirement status list.';


--
-- Name: status_choices_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.status_choices ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.status_choices_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: suggestions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.suggestions (
    id integer NOT NULL,
    update_id integer NOT NULL,
    requirement_id integer NOT NULL,
    provider_id integer NOT NULL,
    requirement_version integer NOT NULL,
    proposed_status text NOT NULL,
    proposed_date date,
    supporting_text text NOT NULL,
    date_text text,
    date_inferred boolean DEFAULT false NOT NULL,
    date_explanation text,
    date_requires_confirmation boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT suggestions_proposed_status_check CHECK ((btrim(proposed_status) <> ''::text)),
    CONSTRAINT suggestions_requirement_version_check CHECK ((requirement_version >= 0))
);


--
-- Name: TABLE suggestions; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.suggestions IS 'One row stores one proposed change to one provider requirement.';


--
-- Name: suggestions_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.suggestions ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.suggestions_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: template_requirements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.template_requirements (
    checklist_template_id integer NOT NULL,
    requirement_definition_id integer NOT NULL
);


--
-- Name: TABLE template_requirements; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.template_requirements IS 'One row assigns one requirement definition to one checklist version.';


--
-- Name: update_ambiguities; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.update_ambiguities (
    id integer NOT NULL,
    update_id integer NOT NULL,
    message text NOT NULL,
    CONSTRAINT update_ambiguities_message_check CHECK ((btrim(message) <> ''::text))
);


--
-- Name: TABLE update_ambiguities; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.update_ambiguities IS 'One row stores one warning or ambiguity associated with an update.';


--
-- Name: update_ambiguities_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.update_ambiguities ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.update_ambiguities_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: update_requirement_snapshots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.update_requirement_snapshots (
    update_id integer NOT NULL,
    requirement_id integer NOT NULL,
    provider_id integer NOT NULL,
    status text NOT NULL,
    scheduled_date date,
    deadline date,
    requirement_version integer NOT NULL,
    CONSTRAINT update_requirement_snapshots_requirement_version_check CHECK ((requirement_version >= 0)),
    CONSTRAINT update_requirement_snapshots_status_check CHECK ((btrim(status) <> ''::text))
);


--
-- Name: TABLE update_requirement_snapshots; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.update_requirement_snapshots IS 'One row stores one requirement''s state when an update was submitted.';


--
-- Name: updates; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.updates (
    id integer NOT NULL,
    request_id uuid NOT NULL,
    provider_id integer NOT NULL,
    original_text text NOT NULL,
    processing_state text NOT NULL,
    message text NOT NULL,
    failure_category text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    completed_at timestamp with time zone,
    workspace_id integer NOT NULL,
    CONSTRAINT updates_check CHECK (((processing_state = 'failed'::text) = (failure_category IS NOT NULL))),
    CONSTRAINT updates_failure_category_check CHECK ((failure_category = ANY (ARRAY['configuration'::text, 'timeout'::text, 'model'::text]))),
    CONSTRAINT updates_original_text_check CHECK ((btrim(original_text) <> ''::text)),
    CONSTRAINT updates_processing_state_check CHECK ((processing_state = ANY (ARRAY['processing'::text, 'completed'::text, 'failed'::text])))
);


--
-- Name: TABLE updates; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.updates IS 'One row stores one original provider update and its analysis state.';


--
-- Name: updates_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.updates ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.updates_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: workspaces; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.workspaces (
    id integer NOT NULL,
    kind text NOT NULL,
    created_at timestamp with time zone DEFAULT clock_timestamp() NOT NULL,
    CONSTRAINT workspaces_kind_check CHECK ((kind = ANY (ARRAY['demo'::text, 'permanent'::text])))
);


--
-- Name: TABLE workspaces; Type: COMMENT; Schema: public; Owner: -
--

COMMENT ON TABLE public.workspaces IS 'One isolated temporary demo or permanent owner dataset.';


--
-- Name: workspaces_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.workspaces ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.workspaces_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: auth_demo_control auth_demo_control_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_demo_control
    ADD CONSTRAINT auth_demo_control_pkey PRIMARY KEY (singleton);


--
-- Name: auth_login_windows auth_login_windows_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_login_windows
    ADD CONSTRAINT auth_login_windows_pkey PRIMARY KEY (bucket, window_start);


--
-- Name: auth_sessions auth_sessions_context_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_sessions
    ADD CONSTRAINT auth_sessions_context_id_key UNIQUE (context_id);


--
-- Name: auth_sessions auth_sessions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_sessions
    ADD CONSTRAINT auth_sessions_pkey PRIMARY KEY (id);


--
-- Name: auth_sessions auth_sessions_token_digest_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_sessions
    ADD CONSTRAINT auth_sessions_token_digest_key UNIQUE (token_digest);


--
-- Name: checklist_edits checklist_edits_id_provider_id_requirement_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.checklist_edits
    ADD CONSTRAINT checklist_edits_id_provider_id_requirement_id_key UNIQUE (id, provider_id, requirement_id);


--
-- Name: checklist_edits checklist_edits_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.checklist_edits
    ADD CONSTRAINT checklist_edits_pkey PRIMARY KEY (id);


--
-- Name: checklist_edits checklist_edits_workspace_id_operation_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.checklist_edits
    ADD CONSTRAINT checklist_edits_workspace_id_operation_id_key UNIQUE (workspace_id, operation_id);


--
-- Name: checklist_templates checklist_templates_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.checklist_templates
    ADD CONSTRAINT checklist_templates_pkey PRIMARY KEY (id);


--
-- Name: checklist_templates checklist_templates_provider_type_id_template_version_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.checklist_templates
    ADD CONSTRAINT checklist_templates_provider_type_id_template_version_key UNIQUE (provider_type_id, template_version);


--
-- Name: demo_ai_slots demo_ai_slots_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.demo_ai_slots
    ADD CONSTRAINT demo_ai_slots_pkey PRIMARY KEY (slot_id);


--
-- Name: demo_challenge_claims demo_challenge_claims_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.demo_challenge_claims
    ADD CONSTRAINT demo_challenge_claims_pkey PRIMARY KEY (token_digest);


--
-- Name: demo_usage demo_usage_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.demo_usage
    ADD CONSTRAINT demo_usage_pkey PRIMARY KEY (workspace_id);


--
-- Name: embedding_spaces embedding_spaces_id_dimensions_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.embedding_spaces
    ADD CONSTRAINT embedding_spaces_id_dimensions_key UNIQUE (id, dimensions);


--
-- Name: embedding_spaces embedding_spaces_model_version_dimensions_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.embedding_spaces
    ADD CONSTRAINT embedding_spaces_model_version_dimensions_key UNIQUE (model, version, dimensions);


--
-- Name: embedding_spaces embedding_spaces_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.embedding_spaces
    ADD CONSTRAINT embedding_spaces_pkey PRIMARY KEY (id);


--
-- Name: knowledge_chunks knowledge_chunks_id_version_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_chunks
    ADD CONSTRAINT knowledge_chunks_id_version_id_key UNIQUE (id, version_id);


--
-- Name: knowledge_chunks knowledge_chunks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_chunks
    ADD CONSTRAINT knowledge_chunks_pkey PRIMARY KEY (id);


--
-- Name: knowledge_chunks knowledge_chunks_version_id_char_start_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_chunks
    ADD CONSTRAINT knowledge_chunks_version_id_char_start_key UNIQUE (version_id, char_start);


--
-- Name: knowledge_documents knowledge_documents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_documents
    ADD CONSTRAINT knowledge_documents_pkey PRIMARY KEY (id);


--
-- Name: knowledge_documents knowledge_documents_source_key_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_documents
    ADD CONSTRAINT knowledge_documents_source_key_key UNIQUE (source_key);


--
-- Name: knowledge_embeddings knowledge_embeddings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_embeddings
    ADD CONSTRAINT knowledge_embeddings_pkey PRIMARY KEY (chunk_id, space_id);


--
-- Name: knowledge_publications knowledge_publications_operation_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_publications
    ADD CONSTRAINT knowledge_publications_operation_id_key UNIQUE (operation_id);


--
-- Name: knowledge_publications knowledge_publications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_publications
    ADD CONSTRAINT knowledge_publications_pkey PRIMARY KEY (id);


--
-- Name: knowledge_review_issues knowledge_review_issues_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_review_issues
    ADD CONSTRAINT knowledge_review_issues_pkey PRIMARY KEY (version_id, issue);


--
-- Name: knowledge_scopes knowledge_scopes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_scopes
    ADD CONSTRAINT knowledge_scopes_pkey PRIMARY KEY (version_id, provider_type_id, jurisdiction, topic);


--
-- Name: knowledge_state knowledge_state_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_state
    ADD CONSTRAINT knowledge_state_pkey PRIMARY KEY (singleton);


--
-- Name: knowledge_versions knowledge_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_versions
    ADD CONSTRAINT knowledge_versions_pkey PRIMARY KEY (id);


--
-- Name: owner_accounts owner_accounts_id_workspace_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.owner_accounts
    ADD CONSTRAINT owner_accounts_id_workspace_id_key UNIQUE (id, workspace_id);


--
-- Name: owner_accounts owner_accounts_kind_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.owner_accounts
    ADD CONSTRAINT owner_accounts_kind_key UNIQUE (account_kind);


--
-- Name: owner_accounts owner_accounts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.owner_accounts
    ADD CONSTRAINT owner_accounts_pkey PRIMARY KEY (id);


--
-- Name: owner_accounts owner_accounts_username_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.owner_accounts
    ADD CONSTRAINT owner_accounts_username_key UNIQUE (username);


--
-- Name: provider_types provider_types_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.provider_types
    ADD CONSTRAINT provider_types_pkey PRIMARY KEY (id);


--
-- Name: providers providers_id_checklist_template_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.providers
    ADD CONSTRAINT providers_id_checklist_template_id_key UNIQUE (id, checklist_template_id);


--
-- Name: providers providers_id_workspace_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.providers
    ADD CONSTRAINT providers_id_workspace_id_key UNIQUE (id, workspace_id);


--
-- Name: providers providers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.providers
    ADD CONSTRAINT providers_pkey PRIMARY KEY (id);


--
-- Name: providers providers_workspace_id_creation_request_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.providers
    ADD CONSTRAINT providers_workspace_id_creation_request_id_key UNIQUE (workspace_id, creation_request_id);


--
-- Name: qa_citations qa_citations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_citations
    ADD CONSTRAINT qa_citations_pkey PRIMARY KEY (run_id, claim_position, "position");


--
-- Name: qa_citations qa_citations_run_id_claim_position_chunk_id_quote_start_quo_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_citations
    ADD CONSTRAINT qa_citations_run_id_claim_position_chunk_id_quote_start_quo_key UNIQUE (run_id, claim_position, chunk_id, quote_start, quote_end);


--
-- Name: qa_claims qa_claims_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_claims
    ADD CONSTRAINT qa_claims_pkey PRIMARY KEY (run_id, "position");


--
-- Name: qa_corpus_versions qa_corpus_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_corpus_versions
    ADD CONSTRAINT qa_corpus_versions_pkey PRIMARY KEY (run_id, version_id);


--
-- Name: qa_progress_citations qa_progress_citations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_citations
    ADD CONSTRAINT qa_progress_citations_pkey PRIMARY KEY (run_id, claim_position, "position");


--
-- Name: qa_progress_citations qa_progress_citations_run_id_claim_position_evidence_positi_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_citations
    ADD CONSTRAINT qa_progress_citations_run_id_claim_position_evidence_positi_key UNIQUE (run_id, claim_position, evidence_position, quote_start, quote_end);


--
-- Name: qa_progress_evidence qa_progress_evidence_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_evidence
    ADD CONSTRAINT qa_progress_evidence_pkey PRIMARY KEY (run_id, "position");


--
-- Name: qa_progress_requirements qa_progress_requirements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_requirements
    ADD CONSTRAINT qa_progress_requirements_pkey PRIMARY KEY (run_id, requirement_id);


--
-- Name: qa_progress_requirements qa_progress_requirements_run_id_requirement_id_provider_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_requirements
    ADD CONSTRAINT qa_progress_requirements_run_id_requirement_id_provider_id_key UNIQUE (run_id, requirement_id, provider_id);


--
-- Name: qa_progress_snapshots qa_progress_snapshots_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_snapshots
    ADD CONSTRAINT qa_progress_snapshots_pkey PRIMARY KEY (run_id);


--
-- Name: qa_progress_snapshots qa_progress_snapshots_run_id_provider_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_snapshots
    ADD CONSTRAINT qa_progress_snapshots_run_id_provider_id_key UNIQUE (run_id, provider_id);


--
-- Name: qa_question_plans qa_question_plans_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_question_plans
    ADD CONSTRAINT qa_question_plans_pkey PRIMARY KEY (run_id);


--
-- Name: qa_retrieved_chunks qa_retrieved_chunks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_retrieved_chunks
    ADD CONSTRAINT qa_retrieved_chunks_pkey PRIMARY KEY (run_id, chunk_id);


--
-- Name: qa_retrieved_chunks qa_retrieved_chunks_run_id_chunk_id_context_order_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_retrieved_chunks
    ADD CONSTRAINT qa_retrieved_chunks_run_id_chunk_id_context_order_key UNIQUE (run_id, chunk_id, context_order);


--
-- Name: qa_retrieved_chunks qa_retrieved_chunks_run_id_context_order_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_retrieved_chunks
    ADD CONSTRAINT qa_retrieved_chunks_run_id_context_order_key UNIQUE (run_id, context_order);


--
-- Name: qa_retrieved_chunks qa_retrieved_chunks_run_id_fused_rank_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_retrieved_chunks
    ADD CONSTRAINT qa_retrieved_chunks_run_id_fused_rank_key UNIQUE (run_id, fused_rank);


--
-- Name: qa_retrieved_chunks qa_retrieved_chunks_run_id_keyword_rank_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_retrieved_chunks
    ADD CONSTRAINT qa_retrieved_chunks_run_id_keyword_rank_key UNIQUE (run_id, keyword_rank);


--
-- Name: qa_retrieved_chunks qa_retrieved_chunks_run_id_vector_rank_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_retrieved_chunks
    ADD CONSTRAINT qa_retrieved_chunks_run_id_vector_rank_key UNIQUE (run_id, vector_rank);


--
-- Name: qa_run_topics qa_run_topics_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_run_topics
    ADD CONSTRAINT qa_run_topics_pkey PRIMARY KEY (run_id, topic);


--
-- Name: qa_runs qa_runs_id_provider_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_runs
    ADD CONSTRAINT qa_runs_id_provider_id_key UNIQUE (id, provider_id);


--
-- Name: qa_runs qa_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_runs
    ADD CONSTRAINT qa_runs_pkey PRIMARY KEY (id);


--
-- Name: qa_runs qa_runs_request_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_runs
    ADD CONSTRAINT qa_runs_request_id_key UNIQUE (request_id);


--
-- Name: requirement_comments requirement_comments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirement_comments
    ADD CONSTRAINT requirement_comments_pkey PRIMARY KEY (id);


--
-- Name: requirement_comments requirement_comments_workspace_id_operation_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirement_comments
    ADD CONSTRAINT requirement_comments_workspace_id_operation_id_key UNIQUE (workspace_id, operation_id);


--
-- Name: requirement_definitions requirement_definitions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirement_definitions
    ADD CONSTRAINT requirement_definitions_pkey PRIMARY KEY (id);


--
-- Name: requirement_knowledge_links requirement_knowledge_links_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirement_knowledge_links
    ADD CONSTRAINT requirement_knowledge_links_pkey PRIMARY KEY (provider_type_id, requirement_definition_id, topic);


--
-- Name: requirements requirements_id_provider_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirements
    ADD CONSTRAINT requirements_id_provider_id_key UNIQUE (id, provider_id);


--
-- Name: requirements requirements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirements
    ADD CONSTRAINT requirements_pkey PRIMARY KEY (id);


--
-- Name: requirements requirements_provider_id_requirement_definition_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirements
    ADD CONSTRAINT requirements_provider_id_requirement_definition_id_key UNIQUE (provider_id, requirement_definition_id);


--
-- Name: review_decisions review_decisions_id_suggestion_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_decisions
    ADD CONSTRAINT review_decisions_id_suggestion_id_key UNIQUE (id, suggestion_id);


--
-- Name: review_decisions review_decisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_decisions
    ADD CONSTRAINT review_decisions_pkey PRIMARY KEY (id);


--
-- Name: review_decisions review_decisions_suggestion_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_decisions
    ADD CONSTRAINT review_decisions_suggestion_id_key UNIQUE (suggestion_id);


--
-- Name: schema_migrations schema_migrations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.schema_migrations
    ADD CONSTRAINT schema_migrations_pkey PRIMARY KEY (version);


--
-- Name: status_choices status_choices_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.status_choices
    ADD CONSTRAINT status_choices_pkey PRIMARY KEY (id);


--
-- Name: status_choices status_choices_workspace_id_operation_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.status_choices
    ADD CONSTRAINT status_choices_workspace_id_operation_id_key UNIQUE (workspace_id, operation_id);


--
-- Name: suggestions suggestions_id_provider_id_requirement_id_update_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.suggestions
    ADD CONSTRAINT suggestions_id_provider_id_requirement_id_update_id_key UNIQUE (id, provider_id, requirement_id, update_id);


--
-- Name: suggestions suggestions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.suggestions
    ADD CONSTRAINT suggestions_pkey PRIMARY KEY (id);


--
-- Name: template_requirements template_requirements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.template_requirements
    ADD CONSTRAINT template_requirements_pkey PRIMARY KEY (checklist_template_id, requirement_definition_id);


--
-- Name: update_ambiguities update_ambiguities_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.update_ambiguities
    ADD CONSTRAINT update_ambiguities_pkey PRIMARY KEY (id);


--
-- Name: update_requirement_snapshots update_requirement_snapshots_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.update_requirement_snapshots
    ADD CONSTRAINT update_requirement_snapshots_pkey PRIMARY KEY (update_id, requirement_id);


--
-- Name: updates updates_id_provider_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.updates
    ADD CONSTRAINT updates_id_provider_id_key UNIQUE (id, provider_id);


--
-- Name: updates updates_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.updates
    ADD CONSTRAINT updates_pkey PRIMARY KEY (id);


--
-- Name: updates updates_workspace_id_request_id_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.updates
    ADD CONSTRAINT updates_workspace_id_request_id_key UNIQUE (workspace_id, request_id);


--
-- Name: workspaces workspaces_id_kind_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspaces
    ADD CONSTRAINT workspaces_id_kind_key UNIQUE (id, kind);


--
-- Name: workspaces workspaces_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.workspaces
    ADD CONSTRAINT workspaces_pkey PRIMARY KEY (id);


--
-- Name: auth_session_account; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_session_account ON public.auth_sessions USING btree (owner_account_id) WHERE (owner_account_id IS NOT NULL);


--
-- Name: auth_session_expiry; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_session_expiry ON public.auth_sessions USING btree (expires_at, id);


--
-- Name: auth_session_kind; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_session_kind ON public.auth_sessions USING btree (workspace_kind);


--
-- Name: auth_session_workspace; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX auth_session_workspace ON public.auth_sessions USING btree (workspace_id);


--
-- Name: checklist_edits_provider_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX checklist_edits_provider_created ON public.checklist_edits USING btree (provider_id, created_at, id);


--
-- Name: checklist_edits_requirement; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX checklist_edits_requirement ON public.checklist_edits USING btree (requirement_id);


--
-- Name: demo_ai_slots_one_per_workspace; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX demo_ai_slots_one_per_workspace ON public.demo_ai_slots USING btree (workspace_id) WHERE (workspace_id IS NOT NULL);


--
-- Name: demo_challenge_claims_expiry; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX demo_challenge_claims_expiry ON public.demo_challenge_claims USING btree (expires_at);


--
-- Name: demo_usage_kind; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX demo_usage_kind ON public.demo_usage USING btree (workspace_kind);


--
-- Name: knowledge_chunk_terms; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX knowledge_chunk_terms ON public.knowledge_chunks USING gin (terms);


--
-- Name: knowledge_embeddings_dimensions; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX knowledge_embeddings_dimensions ON public.knowledge_embeddings USING btree (dimensions);


--
-- Name: knowledge_embeddings_space; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX knowledge_embeddings_space ON public.knowledge_embeddings USING btree (space_id);


--
-- Name: knowledge_publications_superseded; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX knowledge_publications_superseded ON public.knowledge_publications USING btree (superseded_version_id);


--
-- Name: knowledge_publications_version; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX knowledge_publications_version ON public.knowledge_publications USING btree (version_id);


--
-- Name: knowledge_scope_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX knowledge_scope_type ON public.knowledge_scopes USING btree (provider_type_id);


--
-- Name: knowledge_state_active_space; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX knowledge_state_active_space ON public.knowledge_state USING btree (active_space_id);


--
-- Name: knowledge_versions_document; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX knowledge_versions_document ON public.knowledge_versions USING btree (document_id);


--
-- Name: one_demo_session; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX one_demo_session ON public.auth_sessions USING btree (workspace_id) WHERE (workspace_kind = 'demo'::text);


--
-- Name: one_permanent_workspace; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX one_permanent_workspace ON public.workspaces USING btree (kind) WHERE (kind = 'permanent'::text);


--
-- Name: one_published_version; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX one_published_version ON public.knowledge_versions USING btree (document_id) WHERE (status = 'published'::text);


--
-- Name: owner_account_kind; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX owner_account_kind ON public.owner_accounts USING btree (workspace_kind);


--
-- Name: owner_account_workspace; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX owner_account_workspace ON public.owner_accounts USING btree (workspace_id);


--
-- Name: provider_types_normalized_name; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX provider_types_normalized_name ON public.provider_types USING btree (lower(btrim(name)));


--
-- Name: providers_template; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX providers_template ON public.providers USING btree (checklist_template_id);


--
-- Name: qa_citations_chunk; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_citations_chunk ON public.qa_citations USING btree (chunk_id, run_id, context_order);


--
-- Name: qa_citations_claim; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_citations_claim ON public.qa_citations USING btree (claim_position);


--
-- Name: qa_citations_context_order; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_citations_context_order ON public.qa_citations USING btree (context_order);


--
-- Name: qa_corpus_versions_version; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_corpus_versions_version ON public.qa_corpus_versions USING btree (version_id);


--
-- Name: qa_progress_citations_claim; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_citations_claim ON public.qa_progress_citations USING btree (claim_position);


--
-- Name: qa_progress_citations_evidence; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_citations_evidence ON public.qa_progress_citations USING btree (run_id, evidence_position);


--
-- Name: qa_progress_citations_evidence_position; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_citations_evidence_position ON public.qa_progress_citations USING btree (evidence_position);


--
-- Name: qa_progress_evidence_checklist; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX qa_progress_evidence_checklist ON public.qa_progress_evidence USING btree (run_id, requirement_id) WHERE (kind = 'requirement'::text);


--
-- Name: qa_progress_evidence_edit; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_evidence_edit ON public.qa_progress_evidence USING btree (edit_id, provider_id, requirement_id);


--
-- Name: qa_progress_evidence_profile; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX qa_progress_evidence_profile ON public.qa_progress_evidence USING btree (run_id) WHERE (kind = 'provider'::text);


--
-- Name: qa_progress_evidence_provider; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_evidence_provider ON public.qa_progress_evidence USING btree (provider_id);


--
-- Name: qa_progress_evidence_requirement; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_evidence_requirement ON public.qa_progress_evidence USING btree (run_id, requirement_id, provider_id);


--
-- Name: qa_progress_evidence_requirement_owner; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_evidence_requirement_owner ON public.qa_progress_evidence USING btree (requirement_id);


--
-- Name: qa_progress_evidence_review; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_evidence_review ON public.qa_progress_evidence USING btree (review_id, suggestion_id);


--
-- Name: qa_progress_evidence_suggestion; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_evidence_suggestion ON public.qa_progress_evidence USING btree (suggestion_id, provider_id, requirement_id, update_id);


--
-- Name: qa_progress_evidence_update; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_evidence_update ON public.qa_progress_evidence USING btree (update_id, provider_id);


--
-- Name: qa_progress_requirements_definition; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_requirements_definition ON public.qa_progress_requirements USING btree (requirement_definition_id);


--
-- Name: qa_progress_requirements_owner; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_requirements_owner ON public.qa_progress_requirements USING btree (requirement_id, provider_id);


--
-- Name: qa_progress_requirements_provider; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_requirements_provider ON public.qa_progress_requirements USING btree (provider_id);


--
-- Name: qa_progress_requirements_status_choice; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_requirements_status_choice ON public.qa_progress_requirements USING btree (status_choice_id) WHERE (status_choice_id IS NOT NULL);


--
-- Name: qa_progress_requirements_template; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_requirements_template ON public.qa_progress_requirements USING btree (checklist_template_id);


--
-- Name: qa_progress_snapshots_provider; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_snapshots_provider ON public.qa_progress_snapshots USING btree (provider_id);


--
-- Name: qa_progress_snapshots_template; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_progress_snapshots_template ON public.qa_progress_snapshots USING btree (checklist_template_id);


--
-- Name: qa_retrieved_chunk; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_retrieved_chunk ON public.qa_retrieved_chunks USING btree (chunk_id, version_id);


--
-- Name: qa_retrieved_version; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_retrieved_version ON public.qa_retrieved_chunks USING btree (version_id, run_id);


--
-- Name: qa_runs_provider_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_runs_provider_created ON public.qa_runs USING btree (provider_id, created_at DESC, id DESC);


--
-- Name: qa_runs_provider_type; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_runs_provider_type ON public.qa_runs USING btree (provider_type_id);


--
-- Name: qa_runs_requirement; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_runs_requirement ON public.qa_runs USING btree (requirement_id, provider_id);


--
-- Name: qa_runs_space; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX qa_runs_space ON public.qa_runs USING btree (embedding_space_id);


--
-- Name: requirement_comments_provider_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX requirement_comments_provider_created ON public.requirement_comments USING btree (provider_id, created_at, id);


--
-- Name: requirement_comments_requirement; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX requirement_comments_requirement ON public.requirement_comments USING btree (requirement_id);


--
-- Name: requirement_definitions_private_name; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX requirement_definitions_private_name ON public.requirement_definitions USING btree (workspace_id, lower(btrim(name))) WHERE (workspace_id IS NOT NULL);


--
-- Name: requirement_definitions_shared_name; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX requirement_definitions_shared_name ON public.requirement_definitions USING btree (lower(btrim(name))) WHERE (workspace_id IS NULL);


--
-- Name: requirement_knowledge_definition; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX requirement_knowledge_definition ON public.requirement_knowledge_links USING btree (requirement_definition_id);


--
-- Name: requirements_definition; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX requirements_definition ON public.requirements USING btree (requirement_definition_id);


--
-- Name: requirements_membership; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX requirements_membership ON public.requirements USING btree (checklist_template_id, requirement_definition_id);


--
-- Name: status_choices_global_label; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX status_choices_global_label ON public.status_choices USING btree (workspace_id, casefold((label COLLATE pg_unicode_fast))) WHERE (scope = 'global'::text);


--
-- Name: status_choices_requirement_label; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX status_choices_requirement_label ON public.status_choices USING btree (provider_id, requirement_id, casefold((label COLLATE pg_unicode_fast))) WHERE (scope = 'requirement'::text);


--
-- Name: status_choices_requirement_owner; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX status_choices_requirement_owner ON public.status_choices USING btree (requirement_id, provider_id);


--
-- Name: suggestions_provider; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX suggestions_provider ON public.suggestions USING btree (provider_id);


--
-- Name: suggestions_requirement; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX suggestions_requirement ON public.suggestions USING btree (requirement_id);


--
-- Name: suggestions_update; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX suggestions_update ON public.suggestions USING btree (update_id);


--
-- Name: template_requirements_definition; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX template_requirements_definition ON public.template_requirements USING btree (requirement_definition_id);


--
-- Name: update_ambiguities_update; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX update_ambiguities_update ON public.update_ambiguities USING btree (update_id);


--
-- Name: update_requirement_snapshots_provider; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX update_requirement_snapshots_provider ON public.update_requirement_snapshots USING btree (provider_id);


--
-- Name: update_requirement_snapshots_requirement; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX update_requirement_snapshots_requirement ON public.update_requirement_snapshots USING btree (requirement_id);


--
-- Name: updates_provider_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX updates_provider_created ON public.updates USING btree (provider_id, created_at, id);


--
-- Name: checklist_edits derive_provider_workspace; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER derive_provider_workspace BEFORE INSERT ON public.checklist_edits FOR EACH ROW EXECUTE FUNCTION public.derive_provider_workspace();


--
-- Name: requirement_comments derive_provider_workspace; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER derive_provider_workspace BEFORE INSERT ON public.requirement_comments FOR EACH ROW EXECUTE FUNCTION public.derive_provider_workspace();


--
-- Name: status_choices derive_provider_workspace; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER derive_provider_workspace BEFORE INSERT ON public.status_choices FOR EACH ROW EXECUTE FUNCTION public.derive_provider_workspace();


--
-- Name: updates derive_provider_workspace; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER derive_provider_workspace BEFORE INSERT ON public.updates FOR EACH ROW EXECUTE FUNCTION public.derive_provider_workspace();


--
-- Name: knowledge_chunks draft_chunks; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER draft_chunks BEFORE INSERT OR DELETE OR UPDATE ON public.knowledge_chunks FOR EACH ROW EXECUTE FUNCTION public.knowledge_draft_children();


--
-- Name: knowledge_review_issues draft_issues; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER draft_issues BEFORE INSERT OR DELETE OR UPDATE ON public.knowledge_review_issues FOR EACH ROW EXECUTE FUNCTION public.knowledge_draft_children();


--
-- Name: knowledge_scopes draft_scopes; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER draft_scopes BEFORE INSERT OR DELETE OR UPDATE ON public.knowledge_scopes FOR EACH ROW EXECUTE FUNCTION public.knowledge_draft_children();


--
-- Name: knowledge_versions freeze_version; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER freeze_version BEFORE INSERT OR DELETE OR UPDATE ON public.knowledge_versions FOR EACH ROW EXECUTE FUNCTION public.knowledge_freeze_version();


--
-- Name: requirement_knowledge_links guard_definition_scope; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER guard_definition_scope BEFORE INSERT OR UPDATE ON public.requirement_knowledge_links FOR EACH ROW EXECUTE FUNCTION public.guard_definition_scope();


--
-- Name: requirements guard_definition_scope; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER guard_definition_scope BEFORE INSERT OR UPDATE ON public.requirements FOR EACH ROW EXECUTE FUNCTION public.guard_definition_scope();


--
-- Name: template_requirements guard_definition_scope; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER guard_definition_scope BEFORE INSERT OR UPDATE ON public.template_requirements FOR EACH ROW EXECUTE FUNCTION public.guard_definition_scope();


--
-- Name: knowledge_documents immutable_documents; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER immutable_documents BEFORE DELETE OR UPDATE ON public.knowledge_documents FOR EACH ROW EXECUTE FUNCTION public.knowledge_reject_change();


--
-- Name: knowledge_embeddings immutable_embeddings; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER immutable_embeddings BEFORE DELETE OR UPDATE ON public.knowledge_embeddings FOR EACH ROW EXECUTE FUNCTION public.knowledge_reject_change();


--
-- Name: knowledge_publications immutable_operations; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER immutable_operations BEFORE DELETE OR UPDATE ON public.knowledge_publications FOR EACH ROW EXECUTE FUNCTION public.knowledge_reject_change();


--
-- Name: embedding_spaces immutable_spaces; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER immutable_spaces BEFORE DELETE OR UPDATE ON public.embedding_spaces FOR EACH ROW EXECUTE FUNCTION public.knowledge_reject_change();


--
-- Name: owner_accounts preserve_account_kind; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_account_kind BEFORE UPDATE ON public.owner_accounts FOR EACH ROW EXECUTE FUNCTION public.preserve_account_kind();


--
-- Name: auth_sessions preserve_auth_identity; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_auth_identity BEFORE UPDATE ON public.auth_sessions FOR EACH ROW EXECUTE FUNCTION public.preserve_auth_identity();


--
-- Name: owner_accounts preserve_auth_identity; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_auth_identity BEFORE UPDATE ON public.owner_accounts FOR EACH ROW EXECUTE FUNCTION public.preserve_auth_identity();


--
-- Name: workspaces preserve_auth_identity; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_auth_identity BEFORE UPDATE ON public.workspaces FOR EACH ROW EXECUTE FUNCTION public.preserve_auth_identity();


--
-- Name: checklist_edits preserve_checklist_edit; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_checklist_edit BEFORE DELETE OR UPDATE ON public.checklist_edits FOR EACH ROW EXECUTE FUNCTION public.preserve_checklist_edit();


--
-- Name: requirement_definitions preserve_definition_label; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_definition_label BEFORE UPDATE ON public.requirement_definitions FOR EACH ROW EXECUTE FUNCTION public.preserve_catalog_label();


--
-- Name: providers preserve_provider_profile; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_provider_profile BEFORE INSERT OR UPDATE ON public.providers FOR EACH ROW EXECUTE FUNCTION public.preserve_provider_profile();


--
-- Name: requirement_comments preserve_requirement_comment; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_requirement_comment BEFORE DELETE OR UPDATE ON public.requirement_comments FOR EACH ROW EXECUTE FUNCTION public.preserve_requirement_comment();


--
-- Name: requirements preserve_requirement_owner; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_requirement_owner BEFORE UPDATE ON public.requirements FOR EACH ROW EXECUTE FUNCTION public.preserve_requirement_owner();


--
-- Name: status_choices preserve_status_choice; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_status_choice BEFORE DELETE OR UPDATE ON public.status_choices FOR EACH ROW EXECUTE FUNCTION public.preserve_status_choice();


--
-- Name: checklist_templates preserve_template_identity; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_template_identity BEFORE UPDATE ON public.checklist_templates FOR EACH ROW EXECUTE FUNCTION public.preserve_template_identity();


--
-- Name: template_requirements preserve_template_membership; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_template_membership BEFORE INSERT OR DELETE OR UPDATE ON public.template_requirements FOR EACH ROW EXECUTE FUNCTION public.preserve_template_membership();


--
-- Name: provider_types preserve_type_label; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_type_label BEFORE UPDATE ON public.provider_types FOR EACH ROW EXECUTE FUNCTION public.preserve_catalog_label();


--
-- Name: checklist_edits preserve_workspace_owner; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_workspace_owner BEFORE UPDATE ON public.checklist_edits FOR EACH ROW EXECUTE FUNCTION public.preserve_workspace_owner();


--
-- Name: owner_accounts preserve_workspace_owner; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_workspace_owner BEFORE UPDATE ON public.owner_accounts FOR EACH ROW EXECUTE FUNCTION public.preserve_workspace_owner();


--
-- Name: providers preserve_workspace_owner; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_workspace_owner BEFORE UPDATE ON public.providers FOR EACH ROW EXECUTE FUNCTION public.preserve_workspace_owner();


--
-- Name: requirement_comments preserve_workspace_owner; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_workspace_owner BEFORE UPDATE ON public.requirement_comments FOR EACH ROW EXECUTE FUNCTION public.preserve_workspace_owner();


--
-- Name: requirement_definitions preserve_workspace_owner; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_workspace_owner BEFORE UPDATE ON public.requirement_definitions FOR EACH ROW EXECUTE FUNCTION public.preserve_workspace_owner();


--
-- Name: status_choices preserve_workspace_owner; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_workspace_owner BEFORE UPDATE ON public.status_choices FOR EACH ROW EXECUTE FUNCTION public.preserve_workspace_owner();


--
-- Name: updates preserve_workspace_owner; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER preserve_workspace_owner BEFORE UPDATE ON public.updates FOR EACH ROW EXECUTE FUNCTION public.preserve_workspace_owner();


--
-- Name: qa_citations qa_check_quote; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER qa_check_quote BEFORE INSERT ON public.qa_citations FOR EACH ROW EXECUTE FUNCTION public.qa_check_quote();


--
-- Name: qa_citations qa_citation_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER qa_citation_guard BEFORE INSERT OR DELETE OR UPDATE ON public.qa_citations FOR EACH ROW EXECUTE FUNCTION public.qa_evidence_guard();


--
-- Name: qa_claims qa_claim_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER qa_claim_guard BEFORE INSERT OR DELETE OR UPDATE ON public.qa_claims FOR EACH ROW EXECUTE FUNCTION public.qa_evidence_guard();


--
-- Name: qa_corpus_versions qa_corpus_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER qa_corpus_guard BEFORE INSERT OR DELETE OR UPDATE ON public.qa_corpus_versions FOR EACH ROW EXECUTE FUNCTION public.qa_evidence_guard();


--
-- Name: qa_progress_citations qa_progress_check_quote; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER qa_progress_check_quote BEFORE INSERT ON public.qa_progress_citations FOR EACH ROW EXECUTE FUNCTION public.qa_progress_check_quote();


--
-- Name: qa_progress_citations qa_progress_citation_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER qa_progress_citation_guard BEFORE INSERT OR DELETE OR UPDATE ON public.qa_progress_citations FOR EACH ROW EXECUTE FUNCTION public.qa_progress_guard();


--
-- Name: qa_progress_evidence qa_progress_evidence_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER qa_progress_evidence_guard BEFORE INSERT OR DELETE OR UPDATE ON public.qa_progress_evidence FOR EACH ROW EXECUTE FUNCTION public.qa_progress_guard();


--
-- Name: qa_progress_requirements qa_progress_requirement_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER qa_progress_requirement_guard BEFORE INSERT OR DELETE OR UPDATE ON public.qa_progress_requirements FOR EACH ROW EXECUTE FUNCTION public.qa_progress_guard();


--
-- Name: qa_progress_snapshots qa_progress_snapshot_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER qa_progress_snapshot_guard BEFORE INSERT OR DELETE OR UPDATE ON public.qa_progress_snapshots FOR EACH ROW EXECUTE FUNCTION public.qa_progress_guard();


--
-- Name: qa_question_plans qa_question_plan_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER qa_question_plan_guard BEFORE INSERT OR DELETE OR UPDATE ON public.qa_question_plans FOR EACH ROW EXECUTE FUNCTION public.qa_progress_guard();


--
-- Name: qa_retrieved_chunks qa_retrieval_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER qa_retrieval_guard BEFORE INSERT OR DELETE OR UPDATE ON public.qa_retrieved_chunks FOR EACH ROW EXECUTE FUNCTION public.qa_evidence_guard();


--
-- Name: qa_runs qa_run_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER qa_run_guard BEFORE INSERT OR DELETE OR UPDATE ON public.qa_runs FOR EACH ROW EXECUTE FUNCTION public.qa_run_guard();


--
-- Name: qa_run_topics qa_topic_guard; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER qa_topic_guard BEFORE INSERT OR DELETE OR UPDATE ON public.qa_run_topics FOR EACH ROW EXECUTE FUNCTION public.qa_evidence_guard();


--
-- Name: auth_sessions require_demo_session; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER require_demo_session AFTER INSERT OR DELETE OR UPDATE ON public.auth_sessions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.require_demo_session();


--
-- Name: workspaces require_demo_session; Type: TRIGGER; Schema: public; Owner: -
--

CREATE CONSTRAINT TRIGGER require_demo_session AFTER INSERT OR UPDATE ON public.workspaces DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION public.require_demo_session();


--
-- Name: auth_sessions auth_sessions_owner_account_id_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_sessions
    ADD CONSTRAINT auth_sessions_owner_account_id_workspace_id_fkey FOREIGN KEY (owner_account_id, workspace_id) REFERENCES public.owner_accounts(id, workspace_id) ON DELETE CASCADE;


--
-- Name: auth_sessions auth_sessions_workspace_id_workspace_kind_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.auth_sessions
    ADD CONSTRAINT auth_sessions_workspace_id_workspace_kind_fkey FOREIGN KEY (workspace_id, workspace_kind) REFERENCES public.workspaces(id, kind) ON DELETE CASCADE;


--
-- Name: checklist_edits checklist_edits_provider_id_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.checklist_edits
    ADD CONSTRAINT checklist_edits_provider_id_workspace_id_fkey FOREIGN KEY (provider_id, workspace_id) REFERENCES public.providers(id, workspace_id) ON DELETE CASCADE;


--
-- Name: checklist_edits checklist_edits_requirement_id_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.checklist_edits
    ADD CONSTRAINT checklist_edits_requirement_id_provider_id_fkey FOREIGN KEY (requirement_id, provider_id) REFERENCES public.requirements(id, provider_id) ON DELETE CASCADE;


--
-- Name: checklist_templates checklist_templates_provider_type_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.checklist_templates
    ADD CONSTRAINT checklist_templates_provider_type_id_fkey FOREIGN KEY (provider_type_id) REFERENCES public.provider_types(id) ON DELETE RESTRICT;


--
-- Name: demo_ai_slots demo_ai_slots_workspace_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.demo_ai_slots
    ADD CONSTRAINT demo_ai_slots_workspace_fk FOREIGN KEY (workspace_id) REFERENCES public.demo_usage(workspace_id) ON DELETE SET NULL;


--
-- Name: demo_usage demo_usage_workspace_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.demo_usage
    ADD CONSTRAINT demo_usage_workspace_fk FOREIGN KEY (workspace_id, workspace_kind) REFERENCES public.workspaces(id, kind) ON DELETE CASCADE;


--
-- Name: knowledge_chunks knowledge_chunks_version_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_chunks
    ADD CONSTRAINT knowledge_chunks_version_id_fkey FOREIGN KEY (version_id) REFERENCES public.knowledge_versions(id) ON DELETE RESTRICT;


--
-- Name: knowledge_embeddings knowledge_embeddings_chunk_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_embeddings
    ADD CONSTRAINT knowledge_embeddings_chunk_id_fkey FOREIGN KEY (chunk_id) REFERENCES public.knowledge_chunks(id) ON DELETE RESTRICT;


--
-- Name: knowledge_embeddings knowledge_embeddings_space_id_dimensions_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_embeddings
    ADD CONSTRAINT knowledge_embeddings_space_id_dimensions_fkey FOREIGN KEY (space_id, dimensions) REFERENCES public.embedding_spaces(id, dimensions) ON DELETE RESTRICT;


--
-- Name: knowledge_publications knowledge_publications_superseded_version_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_publications
    ADD CONSTRAINT knowledge_publications_superseded_version_id_fkey FOREIGN KEY (superseded_version_id) REFERENCES public.knowledge_versions(id) ON DELETE RESTRICT;


--
-- Name: knowledge_publications knowledge_publications_version_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_publications
    ADD CONSTRAINT knowledge_publications_version_id_fkey FOREIGN KEY (version_id) REFERENCES public.knowledge_versions(id) ON DELETE RESTRICT;


--
-- Name: knowledge_review_issues knowledge_review_issues_version_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_review_issues
    ADD CONSTRAINT knowledge_review_issues_version_id_fkey FOREIGN KEY (version_id) REFERENCES public.knowledge_versions(id) ON DELETE RESTRICT;


--
-- Name: knowledge_scopes knowledge_scopes_provider_type_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_scopes
    ADD CONSTRAINT knowledge_scopes_provider_type_id_fkey FOREIGN KEY (provider_type_id) REFERENCES public.provider_types(id) ON DELETE RESTRICT;


--
-- Name: knowledge_scopes knowledge_scopes_version_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_scopes
    ADD CONSTRAINT knowledge_scopes_version_id_fkey FOREIGN KEY (version_id) REFERENCES public.knowledge_versions(id) ON DELETE RESTRICT;


--
-- Name: knowledge_state knowledge_state_active_space_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_state
    ADD CONSTRAINT knowledge_state_active_space_id_fkey FOREIGN KEY (active_space_id) REFERENCES public.embedding_spaces(id) ON DELETE RESTRICT;


--
-- Name: knowledge_versions knowledge_versions_document_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.knowledge_versions
    ADD CONSTRAINT knowledge_versions_document_id_fkey FOREIGN KEY (document_id) REFERENCES public.knowledge_documents(id) ON DELETE RESTRICT;


--
-- Name: owner_accounts owner_accounts_workspace_id_workspace_kind_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.owner_accounts
    ADD CONSTRAINT owner_accounts_workspace_id_workspace_kind_fkey FOREIGN KEY (workspace_id, workspace_kind) REFERENCES public.workspaces(id, kind) ON DELETE RESTRICT;


--
-- Name: providers providers_checklist_template_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.providers
    ADD CONSTRAINT providers_checklist_template_id_fkey FOREIGN KEY (checklist_template_id) REFERENCES public.checklist_templates(id) ON DELETE RESTRICT;


--
-- Name: providers providers_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.providers
    ADD CONSTRAINT providers_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id) ON DELETE CASCADE;


--
-- Name: qa_citations qa_citations_run_id_chunk_id_context_order_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_citations
    ADD CONSTRAINT qa_citations_run_id_chunk_id_context_order_fkey FOREIGN KEY (run_id, chunk_id, context_order) REFERENCES public.qa_retrieved_chunks(run_id, chunk_id, context_order) ON DELETE CASCADE;


--
-- Name: qa_citations qa_citations_run_id_claim_position_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_citations
    ADD CONSTRAINT qa_citations_run_id_claim_position_fkey FOREIGN KEY (run_id, claim_position) REFERENCES public.qa_claims(run_id, "position") ON DELETE CASCADE;


--
-- Name: qa_claims qa_claims_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_claims
    ADD CONSTRAINT qa_claims_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.qa_runs(id) ON DELETE CASCADE;


--
-- Name: qa_corpus_versions qa_corpus_versions_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_corpus_versions
    ADD CONSTRAINT qa_corpus_versions_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.qa_runs(id) ON DELETE CASCADE;


--
-- Name: qa_corpus_versions qa_corpus_versions_version_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_corpus_versions
    ADD CONSTRAINT qa_corpus_versions_version_id_fkey FOREIGN KEY (version_id) REFERENCES public.knowledge_versions(id) ON DELETE RESTRICT;


--
-- Name: qa_progress_citations qa_progress_citations_run_id_claim_position_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_citations
    ADD CONSTRAINT qa_progress_citations_run_id_claim_position_fkey FOREIGN KEY (run_id, claim_position) REFERENCES public.qa_claims(run_id, "position") ON DELETE CASCADE;


--
-- Name: qa_progress_citations qa_progress_citations_run_id_evidence_position_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_citations
    ADD CONSTRAINT qa_progress_citations_run_id_evidence_position_fkey FOREIGN KEY (run_id, evidence_position) REFERENCES public.qa_progress_evidence(run_id, "position") ON DELETE CASCADE;


--
-- Name: qa_progress_evidence qa_progress_evidence_edit_id_provider_id_requirement_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_evidence
    ADD CONSTRAINT qa_progress_evidence_edit_id_provider_id_requirement_id_fkey FOREIGN KEY (edit_id, provider_id, requirement_id) REFERENCES public.checklist_edits(id, provider_id, requirement_id) ON DELETE CASCADE;


--
-- Name: qa_progress_evidence qa_progress_evidence_review_id_suggestion_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_evidence
    ADD CONSTRAINT qa_progress_evidence_review_id_suggestion_id_fkey FOREIGN KEY (review_id, suggestion_id) REFERENCES public.review_decisions(id, suggestion_id) ON DELETE CASCADE;


--
-- Name: qa_progress_evidence qa_progress_evidence_run_id_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_evidence
    ADD CONSTRAINT qa_progress_evidence_run_id_provider_id_fkey FOREIGN KEY (run_id, provider_id) REFERENCES public.qa_progress_snapshots(run_id, provider_id) ON DELETE CASCADE;


--
-- Name: qa_progress_evidence qa_progress_evidence_run_id_requirement_id_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_evidence
    ADD CONSTRAINT qa_progress_evidence_run_id_requirement_id_provider_id_fkey FOREIGN KEY (run_id, requirement_id, provider_id) REFERENCES public.qa_progress_requirements(run_id, requirement_id, provider_id) ON DELETE CASCADE;


--
-- Name: qa_progress_evidence qa_progress_evidence_suggestion_id_provider_id_requirement_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_evidence
    ADD CONSTRAINT qa_progress_evidence_suggestion_id_provider_id_requirement_fkey FOREIGN KEY (suggestion_id, provider_id, requirement_id, update_id) REFERENCES public.suggestions(id, provider_id, requirement_id, update_id) ON DELETE CASCADE;


--
-- Name: qa_progress_evidence qa_progress_evidence_update_id_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_evidence
    ADD CONSTRAINT qa_progress_evidence_update_id_provider_id_fkey FOREIGN KEY (update_id, provider_id) REFERENCES public.updates(id, provider_id) ON DELETE CASCADE;


--
-- Name: qa_progress_requirements qa_progress_requirements_checklist_template_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_requirements
    ADD CONSTRAINT qa_progress_requirements_checklist_template_id_fkey FOREIGN KEY (checklist_template_id) REFERENCES public.checklist_templates(id) ON DELETE RESTRICT;


--
-- Name: qa_progress_requirements qa_progress_requirements_requirement_definition_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_requirements
    ADD CONSTRAINT qa_progress_requirements_requirement_definition_id_fkey FOREIGN KEY (requirement_definition_id) REFERENCES public.requirement_definitions(id) ON DELETE RESTRICT;


--
-- Name: qa_progress_requirements qa_progress_requirements_requirement_id_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_requirements
    ADD CONSTRAINT qa_progress_requirements_requirement_id_provider_id_fkey FOREIGN KEY (requirement_id, provider_id) REFERENCES public.requirements(id, provider_id) ON DELETE CASCADE;


--
-- Name: qa_progress_requirements qa_progress_requirements_run_id_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_requirements
    ADD CONSTRAINT qa_progress_requirements_run_id_provider_id_fkey FOREIGN KEY (run_id, provider_id) REFERENCES public.qa_progress_snapshots(run_id, provider_id) ON DELETE CASCADE;


--
-- Name: qa_progress_requirements qa_progress_requirements_status_choice_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_requirements
    ADD CONSTRAINT qa_progress_requirements_status_choice_id_fkey FOREIGN KEY (status_choice_id) REFERENCES public.status_choices(id);


--
-- Name: qa_progress_snapshots qa_progress_snapshots_checklist_template_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_snapshots
    ADD CONSTRAINT qa_progress_snapshots_checklist_template_id_fkey FOREIGN KEY (checklist_template_id) REFERENCES public.checklist_templates(id) ON DELETE RESTRICT;


--
-- Name: qa_progress_snapshots qa_progress_snapshots_run_id_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_progress_snapshots
    ADD CONSTRAINT qa_progress_snapshots_run_id_provider_id_fkey FOREIGN KEY (run_id, provider_id) REFERENCES public.qa_runs(id, provider_id) ON DELETE CASCADE;


--
-- Name: qa_question_plans qa_question_plans_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_question_plans
    ADD CONSTRAINT qa_question_plans_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.qa_runs(id) ON DELETE CASCADE;


--
-- Name: qa_retrieved_chunks qa_retrieved_chunks_chunk_id_version_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_retrieved_chunks
    ADD CONSTRAINT qa_retrieved_chunks_chunk_id_version_id_fkey FOREIGN KEY (chunk_id, version_id) REFERENCES public.knowledge_chunks(id, version_id) ON DELETE RESTRICT;


--
-- Name: qa_retrieved_chunks qa_retrieved_chunks_run_id_version_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_retrieved_chunks
    ADD CONSTRAINT qa_retrieved_chunks_run_id_version_id_fkey FOREIGN KEY (run_id, version_id) REFERENCES public.qa_corpus_versions(run_id, version_id) ON DELETE CASCADE;


--
-- Name: qa_run_topics qa_run_topics_run_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_run_topics
    ADD CONSTRAINT qa_run_topics_run_id_fkey FOREIGN KEY (run_id) REFERENCES public.qa_runs(id) ON DELETE CASCADE;


--
-- Name: qa_runs qa_runs_embedding_space_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_runs
    ADD CONSTRAINT qa_runs_embedding_space_id_fkey FOREIGN KEY (embedding_space_id) REFERENCES public.embedding_spaces(id) ON DELETE RESTRICT;


--
-- Name: qa_runs qa_runs_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_runs
    ADD CONSTRAINT qa_runs_provider_id_fkey FOREIGN KEY (provider_id) REFERENCES public.providers(id) ON DELETE CASCADE;


--
-- Name: qa_runs qa_runs_provider_type_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_runs
    ADD CONSTRAINT qa_runs_provider_type_id_fkey FOREIGN KEY (provider_type_id) REFERENCES public.provider_types(id) ON DELETE RESTRICT;


--
-- Name: qa_runs qa_runs_requirement_id_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.qa_runs
    ADD CONSTRAINT qa_runs_requirement_id_provider_id_fkey FOREIGN KEY (requirement_id, provider_id) REFERENCES public.requirements(id, provider_id) ON DELETE CASCADE;


--
-- Name: requirement_comments requirement_comments_provider_id_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirement_comments
    ADD CONSTRAINT requirement_comments_provider_id_workspace_id_fkey FOREIGN KEY (provider_id, workspace_id) REFERENCES public.providers(id, workspace_id) ON DELETE CASCADE;


--
-- Name: requirement_comments requirement_comments_requirement_id_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirement_comments
    ADD CONSTRAINT requirement_comments_requirement_id_provider_id_fkey FOREIGN KEY (requirement_id, provider_id) REFERENCES public.requirements(id, provider_id) ON DELETE CASCADE;


--
-- Name: requirement_definitions requirement_definitions_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirement_definitions
    ADD CONSTRAINT requirement_definitions_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id) ON DELETE RESTRICT;


--
-- Name: requirement_knowledge_links requirement_knowledge_links_provider_type_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirement_knowledge_links
    ADD CONSTRAINT requirement_knowledge_links_provider_type_id_fkey FOREIGN KEY (provider_type_id) REFERENCES public.provider_types(id) ON DELETE RESTRICT;


--
-- Name: requirement_knowledge_links requirement_knowledge_links_requirement_definition_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirement_knowledge_links
    ADD CONSTRAINT requirement_knowledge_links_requirement_definition_id_fkey FOREIGN KEY (requirement_definition_id) REFERENCES public.requirement_definitions(id) ON DELETE RESTRICT;


--
-- Name: requirements requirements_checklist_template_id_requirement_definition__fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirements
    ADD CONSTRAINT requirements_checklist_template_id_requirement_definition__fkey FOREIGN KEY (checklist_template_id, requirement_definition_id) REFERENCES public.template_requirements(checklist_template_id, requirement_definition_id) ON DELETE RESTRICT;


--
-- Name: requirements requirements_definition_owner; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirements
    ADD CONSTRAINT requirements_definition_owner FOREIGN KEY (requirement_definition_id) REFERENCES public.requirement_definitions(id) ON DELETE RESTRICT;


--
-- Name: requirements requirements_provider_id_checklist_template_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirements
    ADD CONSTRAINT requirements_provider_id_checklist_template_id_fkey FOREIGN KEY (provider_id, checklist_template_id) REFERENCES public.providers(id, checklist_template_id) ON DELETE CASCADE;


--
-- Name: requirements requirements_provider_owner; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.requirements
    ADD CONSTRAINT requirements_provider_owner FOREIGN KEY (provider_id) REFERENCES public.providers(id) ON DELETE CASCADE;


--
-- Name: review_decisions review_decisions_suggestion_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.review_decisions
    ADD CONSTRAINT review_decisions_suggestion_id_fkey FOREIGN KEY (suggestion_id) REFERENCES public.suggestions(id) ON DELETE CASCADE;


--
-- Name: status_choices status_choices_provider_id_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.status_choices
    ADD CONSTRAINT status_choices_provider_id_workspace_id_fkey FOREIGN KEY (provider_id, workspace_id) REFERENCES public.providers(id, workspace_id) ON DELETE CASCADE;


--
-- Name: status_choices status_choices_requirement_id_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.status_choices
    ADD CONSTRAINT status_choices_requirement_id_provider_id_fkey FOREIGN KEY (requirement_id, provider_id) REFERENCES public.requirements(id, provider_id) ON DELETE CASCADE;


--
-- Name: status_choices status_choices_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.status_choices
    ADD CONSTRAINT status_choices_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES public.workspaces(id) ON DELETE CASCADE;


--
-- Name: suggestions suggestions_requirement_id_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.suggestions
    ADD CONSTRAINT suggestions_requirement_id_provider_id_fkey FOREIGN KEY (requirement_id, provider_id) REFERENCES public.requirements(id, provider_id) ON DELETE CASCADE;


--
-- Name: suggestions suggestions_update_id_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.suggestions
    ADD CONSTRAINT suggestions_update_id_provider_id_fkey FOREIGN KEY (update_id, provider_id) REFERENCES public.updates(id, provider_id) ON DELETE CASCADE;


--
-- Name: template_requirements template_requirements_checklist_template_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.template_requirements
    ADD CONSTRAINT template_requirements_checklist_template_id_fkey FOREIGN KEY (checklist_template_id) REFERENCES public.checklist_templates(id) ON DELETE CASCADE;


--
-- Name: template_requirements template_requirements_requirement_definition_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.template_requirements
    ADD CONSTRAINT template_requirements_requirement_definition_id_fkey FOREIGN KEY (requirement_definition_id) REFERENCES public.requirement_definitions(id) ON DELETE RESTRICT;


--
-- Name: update_ambiguities update_ambiguities_update_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.update_ambiguities
    ADD CONSTRAINT update_ambiguities_update_id_fkey FOREIGN KEY (update_id) REFERENCES public.updates(id) ON DELETE CASCADE;


--
-- Name: update_requirement_snapshots update_requirement_snapshots_requirement_id_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.update_requirement_snapshots
    ADD CONSTRAINT update_requirement_snapshots_requirement_id_provider_id_fkey FOREIGN KEY (requirement_id, provider_id) REFERENCES public.requirements(id, provider_id) ON DELETE CASCADE;


--
-- Name: update_requirement_snapshots update_requirement_snapshots_update_id_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.update_requirement_snapshots
    ADD CONSTRAINT update_requirement_snapshots_update_id_provider_id_fkey FOREIGN KEY (update_id, provider_id) REFERENCES public.updates(id, provider_id) ON DELETE CASCADE;


--
-- Name: updates updates_provider_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.updates
    ADD CONSTRAINT updates_provider_id_fkey FOREIGN KEY (provider_id) REFERENCES public.providers(id) ON DELETE CASCADE;


--
-- Name: updates updates_provider_id_workspace_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.updates
    ADD CONSTRAINT updates_provider_id_workspace_id_fkey FOREIGN KEY (provider_id, workspace_id) REFERENCES public.providers(id, workspace_id) ON DELETE CASCADE;


--
-- PostgreSQL database dump complete
--

\unrestrict dbmate


--
-- Dbmate schema migrations
--

INSERT INTO public.schema_migrations (version) VALUES
    ('20261111000100'),
    ('20261112000100'),
    ('20261114000100'),
    ('20261115000100'),
    ('20261122000100'),
    ('20261122000200'),
    ('20261122000300'),
    ('20261129000100'),
    ('20261130000100'),
    ('20261130000200'),
    ('20261212000100'),
    ('20261213000100'),
    ('20261215000100');
