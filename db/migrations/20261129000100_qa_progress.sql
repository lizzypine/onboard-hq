-- migrate:up
ALTER TABLE qa_runs ADD COLUMN mode text NOT NULL DEFAULT 'licensing'
    CHECK (mode IN ('licensing','unified'));
ALTER TABLE qa_runs ADD COLUMN guidance_unavailable boolean NOT NULL DEFAULT false;
ALTER TABLE qa_runs ADD UNIQUE (id,provider_id);
ALTER TABLE qa_claims DROP CONSTRAINT qa_claims_position_check;
ALTER TABLE qa_claims ADD CHECK (position BETWEEN 1 AND 240);
ALTER TABLE suggestions ADD UNIQUE (id,provider_id,requirement_id,update_id);
ALTER TABLE review_decisions ADD UNIQUE (id,suggestion_id);
ALTER TABLE checklist_edits ADD UNIQUE (id,provider_id,requirement_id);

CREATE TABLE qa_progress_snapshots (
    run_id integer PRIMARY KEY,
    provider_id integer NOT NULL,
    creation_request_id uuid NOT NULL,
    checklist_template_id integer NOT NULL REFERENCES checklist_templates ON DELETE RESTRICT,
    template_version integer NOT NULL CHECK (template_version>0),
    name text NOT NULL CHECK (btrim(name)<>''),
    provider_type text NOT NULL CHECK (btrim(provider_type)<>''),
    proposed_start_date date,
    archived_at timestamptz,
    captured_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    as_of date NOT NULL,
    history_truncated boolean NOT NULL,
    fingerprint text NOT NULL CHECK (fingerprint ~ '^[a-f0-9]{64}$'),
    monitoring_rules_version text NOT NULL DEFAULT '1' CHECK (monitoring_rules_version='1'),
    UNIQUE (run_id,provider_id),
    FOREIGN KEY (run_id,provider_id) REFERENCES qa_runs(id,provider_id) ON DELETE CASCADE
);
COMMENT ON TABLE qa_progress_snapshots IS 'Immutable fictional provider profile and full-progress freshness identity captured before unified outbound work; never embedded.';
CREATE INDEX qa_progress_snapshots_provider ON qa_progress_snapshots(provider_id);
CREATE INDEX qa_progress_snapshots_template ON qa_progress_snapshots(checklist_template_id);

CREATE TABLE qa_progress_requirements (
    run_id integer NOT NULL,
    requirement_id integer NOT NULL,
    provider_id integer NOT NULL,
    checklist_template_id integer REFERENCES checklist_templates ON DELETE RESTRICT,
    requirement_definition_id integer NOT NULL REFERENCES requirement_definitions ON DELETE RESTRICT,
    name text NOT NULL CHECK (btrim(name)<>''),
    status text NOT NULL CHECK (btrim(status)<>''),
    scheduled_date date,
    deadline date,
    version integer NOT NULL CHECK (version>=0),
    PRIMARY KEY (run_id,requirement_id),
    UNIQUE (run_id,requirement_id,provider_id),
    FOREIGN KEY (run_id,provider_id) REFERENCES qa_progress_snapshots(run_id,provider_id) ON DELETE CASCADE,
    FOREIGN KEY (requirement_id,provider_id) REFERENCES requirements(id,provider_id) ON DELETE CASCADE
);
COMMENT ON TABLE qa_progress_requirements IS 'Complete captured checklist, including assigned membership, saved values, dates, names and versions; no derived dashboard counts.';
CREATE INDEX qa_progress_requirements_owner ON qa_progress_requirements(requirement_id,provider_id);
CREATE INDEX qa_progress_requirements_provider ON qa_progress_requirements(provider_id);
CREATE INDEX qa_progress_requirements_template ON qa_progress_requirements(checklist_template_id);
CREATE INDEX qa_progress_requirements_definition ON qa_progress_requirements(requirement_definition_id);

CREATE TABLE qa_progress_evidence (
    run_id integer NOT NULL,
    position integer NOT NULL CHECK (position>0),
    provider_id integer NOT NULL,
    kind text NOT NULL CHECK (kind IN ('provider','requirement','update','review','edit')),
    text text NOT NULL CHECK (btrim(text)<>''),
    label text NOT NULL CHECK (btrim(label)<>''),
    requirement_id integer,
    update_id integer,
    suggestion_id integer,
    review_id integer,
    edit_id integer,
    created_at timestamptz,
    review_state text,
    attribution_text text CHECK (attribution_text IS NULL OR (btrim(attribution_text)<>'' AND strpos(text,attribution_text)>0)),
    clipped boolean NOT NULL DEFAULT false,
    PRIMARY KEY (run_id,position),
    FOREIGN KEY (run_id,provider_id) REFERENCES qa_progress_snapshots(run_id,provider_id) ON DELETE CASCADE,
    FOREIGN KEY (run_id,requirement_id,provider_id) REFERENCES qa_progress_requirements(run_id,requirement_id,provider_id) ON DELETE CASCADE,
    FOREIGN KEY (update_id,provider_id) REFERENCES updates(id,provider_id) ON DELETE CASCADE,
    FOREIGN KEY (suggestion_id,provider_id,requirement_id,update_id) REFERENCES suggestions(id,provider_id,requirement_id,update_id) ON DELETE CASCADE,
    FOREIGN KEY (review_id,suggestion_id) REFERENCES review_decisions(id,suggestion_id) ON DELETE CASCADE,
    FOREIGN KEY (edit_id,provider_id,requirement_id) REFERENCES checklist_edits(id,provider_id,requirement_id) ON DELETE CASCADE,
    CHECK (attribution_text IS NULL OR (kind IN ('update','review') AND NOT clipped)),
    CHECK (
      (kind='provider' AND num_nonnulls(requirement_id,update_id,suggestion_id,review_id,edit_id,created_at,review_state)=0)
      OR (kind='requirement' AND requirement_id IS NOT NULL AND num_nonnulls(update_id,suggestion_id,review_id,edit_id,created_at,review_state)=0)
      OR (kind='update' AND update_id IS NOT NULL AND created_at IS NOT NULL AND review_state IS NOT NULL
          AND num_nonnulls(suggestion_id,review_id,edit_id)=0)
      OR (kind='review' AND num_nonnulls(requirement_id,update_id,suggestion_id,review_id,created_at,review_state)=6 AND edit_id IS NULL)
      OR (kind='edit' AND num_nonnulls(requirement_id,edit_id,created_at,review_state)=4 AND num_nonnulls(update_id,suggestion_id,review_id)=0)
    )
);
COMMENT ON TABLE qa_progress_evidence IS 'Exact supplied progress excerpts with positive run-local identities and relationally enforced provider/history ownership; history is bounded to 50 events and 24000 characters.';
CREATE INDEX qa_progress_evidence_requirement ON qa_progress_evidence(run_id,requirement_id,provider_id);
CREATE INDEX qa_progress_evidence_provider ON qa_progress_evidence(provider_id);
CREATE INDEX qa_progress_evidence_requirement_owner ON qa_progress_evidence(requirement_id);
CREATE INDEX qa_progress_evidence_update ON qa_progress_evidence(update_id,provider_id);
CREATE INDEX qa_progress_evidence_suggestion ON qa_progress_evidence(suggestion_id,provider_id,requirement_id,update_id);
CREATE INDEX qa_progress_evidence_review ON qa_progress_evidence(review_id,suggestion_id);
CREATE INDEX qa_progress_evidence_edit ON qa_progress_evidence(edit_id,provider_id,requirement_id);
CREATE UNIQUE INDEX qa_progress_evidence_profile ON qa_progress_evidence(run_id) WHERE kind='provider';
CREATE UNIQUE INDEX qa_progress_evidence_checklist ON qa_progress_evidence(run_id,requirement_id) WHERE kind='requirement';

CREATE TABLE qa_question_plans (
    run_id integer PRIMARY KEY REFERENCES qa_runs ON DELETE CASCADE,
    scope text NOT NULL CHECK (scope IN ('onboarding','licensing','mixed','clarification','unsupported')),
    reason text CHECK (reason IN ('clarify_question','other_provider','write_request','unrelated_topic')),
    responsibility_requested boolean NOT NULL,
    model text CHECK (btrim(model)<>''),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
COMMENT ON TABLE qa_question_plans IS 'One immutable structured scope decision and planning model per unified question; no regeneration on retry.';

CREATE TABLE qa_progress_citations (
    run_id integer NOT NULL,
    claim_position integer NOT NULL,
    position integer NOT NULL CHECK (position>0),
    evidence_position integer NOT NULL,
    quote text NOT NULL CHECK (btrim(quote)<>''),
    quote_start integer NOT NULL CHECK (quote_start>=0),
    quote_end integer NOT NULL,
    PRIMARY KEY (run_id,claim_position,position),
    FOREIGN KEY (run_id,claim_position) REFERENCES qa_claims ON DELETE CASCADE,
    FOREIGN KEY (run_id,evidence_position) REFERENCES qa_progress_evidence(run_id,position) ON DELETE CASCADE,
    UNIQUE (run_id,claim_position,evidence_position,quote_start,quote_end),
    CHECK (quote_end-quote_start=char_length(quote))
);
COMMENT ON TABLE qa_progress_citations IS 'Exact end-exclusive spans of supplied progress evidence supporting each immutable answer claim, separate from licensing-source citations.';
CREATE INDEX qa_progress_citations_evidence ON qa_progress_citations(run_id,evidence_position);
CREATE INDEX qa_progress_citations_claim ON qa_progress_citations(claim_position);
CREATE INDEX qa_progress_citations_evidence_position ON qa_progress_citations(evidence_position);

CREATE FUNCTION qa_progress_guard() RETURNS trigger LANGUAGE plpgsql AS $$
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
CREATE TRIGGER qa_progress_snapshot_guard BEFORE INSERT OR UPDATE OR DELETE ON qa_progress_snapshots FOR EACH ROW EXECUTE FUNCTION qa_progress_guard();
CREATE TRIGGER qa_progress_requirement_guard BEFORE INSERT OR UPDATE OR DELETE ON qa_progress_requirements FOR EACH ROW EXECUTE FUNCTION qa_progress_guard();
CREATE TRIGGER qa_progress_evidence_guard BEFORE INSERT OR UPDATE OR DELETE ON qa_progress_evidence FOR EACH ROW EXECUTE FUNCTION qa_progress_guard();
CREATE TRIGGER qa_question_plan_guard BEFORE INSERT OR UPDATE OR DELETE ON qa_question_plans FOR EACH ROW EXECUTE FUNCTION qa_progress_guard();
CREATE TRIGGER qa_progress_citation_guard BEFORE INSERT OR UPDATE OR DELETE ON qa_progress_citations FOR EACH ROW EXECUTE FUNCTION qa_progress_guard();

CREATE FUNCTION qa_progress_check_quote() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (SELECT substring(text FROM NEW.quote_start+1 FOR NEW.quote_end-NEW.quote_start)
        FROM qa_progress_evidence WHERE run_id=NEW.run_id AND position=NEW.evidence_position)
        IS DISTINCT FROM NEW.quote THEN
        RAISE EXCEPTION 'Progress citation must match its captured evidence span';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER qa_progress_check_quote BEFORE INSERT ON qa_progress_citations FOR EACH ROW EXECUTE FUNCTION qa_progress_check_quote();

CREATE OR REPLACE FUNCTION qa_run_guard() RETURNS trigger LANGUAGE plpgsql AS $$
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

-- migrate:down
DO $$ BEGIN
 IF EXISTS (SELECT FROM qa_progress_snapshots) OR EXISTS (SELECT FROM qa_question_plans)
    OR EXISTS (SELECT FROM qa_runs WHERE mode='unified') THEN
    RAISE EXCEPTION 'Retained unified answer history requires a backup before rollback';
 END IF;
END $$;
DROP TABLE qa_progress_citations,qa_question_plans,qa_progress_evidence,qa_progress_requirements,qa_progress_snapshots;
DROP FUNCTION qa_progress_guard(),qa_progress_check_quote();
ALTER TABLE qa_runs DROP COLUMN mode, DROP COLUMN guidance_unavailable, DROP CONSTRAINT qa_runs_id_provider_id_key;
ALTER TABLE qa_claims DROP CONSTRAINT qa_claims_position_check;
ALTER TABLE qa_claims ADD CHECK (position BETWEEN 1 AND 12);
ALTER TABLE suggestions DROP CONSTRAINT suggestions_id_provider_id_requirement_id_update_id_key;
ALTER TABLE review_decisions DROP CONSTRAINT review_decisions_id_suggestion_id_key;
ALTER TABLE checklist_edits DROP CONSTRAINT checklist_edits_id_provider_id_requirement_id_key;

CREATE OR REPLACE FUNCTION qa_run_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='INSERT' AND NEW.state='processing' THEN RETURN NEW; END IF;
    IF TG_OP='DELETE' AND NOT EXISTS (SELECT FROM providers WHERE id=OLD.provider_id) THEN
        RETURN OLD;
    END IF;
    IF TG_OP<>'UPDATE' OR OLD.state<>'processing' THEN
        RAISE EXCEPTION 'A retained answer can only leave processing once';
    END IF;
    IF NEW.state='processing' OR
        (to_jsonb(NEW) - ARRAY['state','outcome','completed_at','generation_model','explanation','missing_facts','conflict_explanation','failure_message','became_outdated'])
        IS DISTINCT FROM
        (to_jsonb(OLD) - ARRAY['state','outcome','completed_at','generation_model','explanation','missing_facts','conflict_explanation','failure_message','became_outdated']) THEN
        RAISE EXCEPTION 'Captured question identity is immutable';
    END IF;
    IF (NEW.outcome='supported' AND NOT EXISTS (SELECT FROM qa_claims WHERE run_id=NEW.id))
        OR (NEW.outcome IN ('cannot_answer','service_unavailable') AND EXISTS (SELECT FROM qa_claims WHERE run_id=NEW.id))
        OR EXISTS (
            SELECT FROM qa_claims c WHERE c.run_id=NEW.id AND NOT EXISTS (
                SELECT FROM qa_citations e WHERE e.run_id=c.run_id AND e.claim_position=c.position
            )
        ) THEN
        RAISE EXCEPTION 'Terminal claims require validated citation evidence';
    END IF;
    RETURN NEW;
END $$;
