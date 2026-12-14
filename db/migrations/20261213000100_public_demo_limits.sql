-- migrate:up
CREATE TABLE auth_demo_control (
    singleton boolean PRIMARY KEY DEFAULT true CONSTRAINT auth_demo_control_singleton_check CHECK(singleton),
    enabled boolean NOT NULL DEFAULT false,
    generation bigint NOT NULL DEFAULT 1 CONSTRAINT auth_demo_control_generation_check CHECK(generation>0)
);
INSERT INTO auth_demo_control(singleton) VALUES (true);

CREATE TABLE demo_usage (
    workspace_id integer PRIMARY KEY,
    workspace_kind text NOT NULL DEFAULT 'demo' CONSTRAINT demo_usage_kind_check CHECK(workspace_kind='demo'),
    providers_count integer NOT NULL DEFAULT 0 CONSTRAINT demo_usage_providers_check CHECK(providers_count>=0),
    updates_count integer NOT NULL DEFAULT 0 CONSTRAINT demo_usage_updates_check CHECK(updates_count>=0),
    comments_count integer NOT NULL DEFAULT 0 CONSTRAINT demo_usage_comments_check CHECK(comments_count>=0),
    edits_count integer NOT NULL DEFAULT 0 CONSTRAINT demo_usage_edits_check CHECK(edits_count>=0),
    choices_count integer NOT NULL DEFAULT 0 CONSTRAINT demo_usage_choices_check CHECK(choices_count>=0),
    ai_submissions integer NOT NULL DEFAULT 0 CONSTRAINT demo_usage_ai_submissions_check CHECK(ai_submissions>=0),
    ai_minute_count integer NOT NULL DEFAULT 0 CONSTRAINT demo_usage_ai_minute_count_check CHECK(ai_minute_count>=0),
    ai_minute_start timestamptz,
    CONSTRAINT demo_usage_minute_check CHECK(ai_minute_start IS NOT NULL OR ai_minute_count=0),
    CONSTRAINT demo_usage_workspace_fk FOREIGN KEY(workspace_id,workspace_kind) REFERENCES workspaces(id,kind) ON DELETE CASCADE
);
CREATE INDEX demo_usage_kind ON demo_usage(workspace_kind);
CREATE TABLE demo_ai_slots (
    slot_id integer PRIMARY KEY CONSTRAINT demo_ai_slots_id_check CHECK(slot_id BETWEEN 1 AND 4),
    workspace_id integer CONSTRAINT demo_ai_slots_workspace_fk REFERENCES demo_usage(workspace_id) ON DELETE SET NULL,
    lease_generation bigint NOT NULL DEFAULT 0 CONSTRAINT demo_ai_slots_generation_check CHECK(lease_generation>=0),
    leased_until timestamptz,
    CONSTRAINT demo_ai_slots_deadline_check CHECK(workspace_id IS NULL OR leased_until IS NOT NULL)
);
INSERT INTO demo_ai_slots(slot_id) SELECT generate_series(1,4);
CREATE UNIQUE INDEX demo_ai_slots_one_per_workspace ON demo_ai_slots(workspace_id) WHERE workspace_id IS NOT NULL;

CREATE TABLE demo_challenge_claims (
    token_digest bytea PRIMARY KEY CONSTRAINT demo_challenge_claims_digest_check CHECK(octet_length(token_digest)=32),
    expires_at timestamptz NOT NULL
);
CREATE INDEX demo_challenge_claims_expiry ON demo_challenge_claims(expires_at);

ALTER TABLE auth_sessions ADD COLUMN demo_generation bigint;
UPDATE auth_sessions SET demo_generation=0 WHERE workspace_kind='demo';
SET CONSTRAINTS ALL IMMEDIATE;
ALTER TABLE auth_sessions ADD CONSTRAINT auth_sessions_demo_generation_check CHECK(
    (workspace_kind='demo' AND demo_generation IS NOT NULL AND demo_generation>=0)
    OR (workspace_kind='permanent' AND demo_generation IS NULL)
);
CREATE OR REPLACE FUNCTION preserve_auth_identity() RETURNS trigger LANGUAGE plpgsql AS $$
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
COMMENT ON TABLE auth_demo_control IS 'Shared demo admission switch and revocation generation; no visitor identity.';
COMMENT ON TABLE demo_usage IS 'Aggregate temporary demo consumption only; no question identifiers or content.';
COMMENT ON TABLE demo_ai_slots IS 'Four reusable expiring operational leases; no retained question records.';
COMMENT ON TABLE demo_challenge_claims IS 'Expiring accepted challenge digests only; never raw tokens or visitor metadata.';

-- migrate:down
DO $$ BEGIN
    IF EXISTS(SELECT FROM workspaces WHERE kind='demo') OR EXISTS(SELECT FROM owner_accounts) THEN
        RAISE EXCEPTION 'Demo protection requires a backup and coordinated rollback.';
    END IF;
END $$;
CREATE OR REPLACE FUNCTION preserve_auth_identity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_TABLE_NAME='workspaces' THEN
        IF ROW(NEW.id,NEW.kind) IS DISTINCT FROM ROW(OLD.id,OLD.kind) THEN
            RAISE EXCEPTION 'Workspace identity is immutable.' USING ERRCODE='23514';
        END IF;
    ELSIF TG_TABLE_NAME='auth_sessions' THEN
        IF ROW(NEW.id,NEW.context_id,NEW.token_digest,NEW.workspace_id,NEW.workspace_kind,NEW.owner_account_id,NEW.credential_version)
            IS DISTINCT FROM ROW(OLD.id,OLD.context_id,OLD.token_digest,OLD.workspace_id,OLD.workspace_kind,OLD.owner_account_id,OLD.credential_version) THEN
            RAISE EXCEPTION 'Session identity is immutable.' USING ERRCODE='23514';
        END IF;
    ELSIF ROW(NEW.id,NEW.username) IS DISTINCT FROM ROW(OLD.id,OLD.username) THEN
        RAISE EXCEPTION 'Account identity is immutable.' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
ALTER TABLE auth_sessions DROP CONSTRAINT auth_sessions_demo_generation_check;
ALTER TABLE auth_sessions DROP COLUMN demo_generation;
DROP TABLE demo_challenge_claims;
DROP TABLE demo_ai_slots;
DROP TABLE demo_usage;
DROP TABLE auth_demo_control;
