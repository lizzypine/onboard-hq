-- migrate:up
CREATE TABLE workspaces (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind text NOT NULL CHECK (kind IN ('demo','permanent')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE(id,kind)
);
CREATE UNIQUE INDEX one_permanent_workspace ON workspaces(kind) WHERE kind='permanent';
INSERT INTO workspaces(kind) VALUES ('permanent');

CREATE TABLE owner_accounts (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    singleton boolean NOT NULL DEFAULT true UNIQUE CHECK(singleton),
    username text NOT NULL UNIQUE CHECK(username ~ '^[a-z0-9._-]{3,64}$' AND username<>'demo'),
    password_hash text NOT NULL CHECK(btrim(password_hash)<>''),
    credential_version integer NOT NULL DEFAULT 1 CHECK(credential_version>0),
    workspace_id integer NOT NULL,
    workspace_kind text NOT NULL DEFAULT 'permanent' CHECK(workspace_kind='permanent'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE(id,workspace_id),
    FOREIGN KEY(workspace_id,workspace_kind) REFERENCES workspaces(id,kind) ON DELETE RESTRICT
);

CREATE TABLE auth_sessions (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    context_id uuid NOT NULL DEFAULT gen_random_uuid() UNIQUE,
    token_digest bytea NOT NULL UNIQUE CHECK(octet_length(token_digest)=32),
    workspace_id integer NOT NULL,
    workspace_kind text NOT NULL,
    owner_account_id integer,
    credential_version integer,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL,
    CHECK(expires_at>created_at),
    CHECK((workspace_kind='demo' AND owner_account_id IS NULL AND credential_version IS NULL)
       OR (workspace_kind='permanent' AND owner_account_id IS NOT NULL AND credential_version IS NOT NULL AND credential_version>0)),
    FOREIGN KEY(workspace_id,workspace_kind) REFERENCES workspaces(id,kind) ON DELETE CASCADE,
    FOREIGN KEY(owner_account_id,workspace_id) REFERENCES owner_accounts(id,workspace_id) ON DELETE CASCADE
);
CREATE UNIQUE INDEX one_demo_session ON auth_sessions(workspace_id) WHERE workspace_kind='demo';
CREATE INDEX auth_session_workspace ON auth_sessions(workspace_id);
CREATE INDEX auth_session_kind ON auth_sessions(workspace_kind);
CREATE INDEX owner_account_workspace ON owner_accounts(workspace_id);
CREATE INDEX owner_account_kind ON owner_accounts(workspace_kind);
CREATE INDEX auth_session_expiry ON auth_sessions(expires_at,id);
CREATE INDEX auth_session_account ON auth_sessions(owner_account_id) WHERE owner_account_id IS NOT NULL;

CREATE TABLE auth_login_windows (
    bucket text NOT NULL CHECK(bucket IN ('all','demo','owner')),
    window_start timestamptz NOT NULL,
    attempts integer NOT NULL CHECK(attempts>0),
    PRIMARY KEY(bucket,window_start)
);
COMMENT ON TABLE workspaces IS 'One isolated temporary demo or permanent owner dataset.';
COMMENT ON TABLE owner_accounts IS 'Privately provisioned singleton account with an encoded password hash.';
COMMENT ON TABLE auth_sessions IS 'Revocable opaque-token digests and captured browser session identities.';
COMMENT ON TABLE auth_login_windows IS 'Bounded shared login-attempt counters with no credential payloads.';

-- DDL backfill preserves immutable retained rows without disabling their guards.
DO $$ DECLARE owner_id integer; relation text; BEGIN
    SELECT id INTO STRICT owner_id FROM workspaces WHERE kind='permanent';
    FOREACH relation IN ARRAY ARRAY['providers','updates','checklist_edits','requirement_comments','status_choices'] LOOP
        EXECUTE format('ALTER TABLE %I ADD COLUMN workspace_id integer NOT NULL DEFAULT %s',relation,owner_id);
        EXECUTE format('ALTER TABLE %I ALTER COLUMN workspace_id DROP DEFAULT',relation);
    END LOOP;
END $$;
ALTER TABLE providers ADD FOREIGN KEY(workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE;
ALTER TABLE providers ADD UNIQUE(id,workspace_id);
ALTER TABLE providers DROP CONSTRAINT providers_creation_request_id_key;
ALTER TABLE providers ADD UNIQUE(workspace_id,creation_request_id);
ALTER TABLE status_choices ADD FOREIGN KEY(workspace_id) REFERENCES workspaces(id) ON DELETE CASCADE;

DO $$ DECLARE relation text; key_name text; BEGIN
    FOREACH relation IN ARRAY ARRAY['updates','checklist_edits','requirement_comments','status_choices'] LOOP
        key_name := CASE WHEN relation='updates' THEN 'request_id' ELSE 'operation_id' END;
        EXECUTE format('ALTER TABLE %I DROP CONSTRAINT %I',relation,relation||'_'||key_name||'_key');
        EXECUTE format('ALTER TABLE %I ADD UNIQUE(workspace_id,%I)',relation,key_name);
        EXECUTE format('ALTER TABLE %I ADD FOREIGN KEY(provider_id,workspace_id) REFERENCES providers(id,workspace_id) ON DELETE CASCADE',relation);
    END LOOP;
END $$;
DROP INDEX status_choices_global_label;
CREATE UNIQUE INDEX status_choices_global_label ON status_choices(workspace_id,casefold(label COLLATE pg_unicode_fast)) WHERE scope='global';

ALTER TABLE requirement_definitions ADD COLUMN workspace_id integer REFERENCES workspaces(id) ON DELETE RESTRICT;
UPDATE requirement_definitions d SET workspace_id=(SELECT id FROM workspaces WHERE kind='permanent')
WHERE NOT EXISTS(SELECT FROM template_requirements t WHERE t.requirement_definition_id=d.id)
AND NOT EXISTS(SELECT FROM requirement_knowledge_links l WHERE l.requirement_definition_id=d.id);
DROP INDEX requirement_definitions_normalized_name;
CREATE UNIQUE INDEX requirement_definitions_shared_name ON requirement_definitions(lower(btrim(name))) WHERE workspace_id IS NULL;
CREATE UNIQUE INDEX requirement_definitions_private_name ON requirement_definitions(workspace_id,lower(btrim(name))) WHERE workspace_id IS NOT NULL;

CREATE FUNCTION preserve_workspace_owner() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.workspace_id IS DISTINCT FROM OLD.workspace_id THEN
        RAISE EXCEPTION 'Workspace ownership is immutable.' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
DO $$ DECLARE relation text; BEGIN
    FOREACH relation IN ARRAY ARRAY['providers','updates','checklist_edits','requirement_comments','status_choices','requirement_definitions','owner_accounts'] LOOP
        EXECUTE format('CREATE TRIGGER preserve_workspace_owner BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION preserve_workspace_owner()',relation);
    END LOOP;
END $$;
CREATE FUNCTION preserve_auth_identity() RETURNS trigger LANGUAGE plpgsql AS $$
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
CREATE TRIGGER preserve_auth_identity BEFORE UPDATE ON workspaces FOR EACH ROW EXECUTE FUNCTION preserve_auth_identity();
CREATE TRIGGER preserve_auth_identity BEFORE UPDATE ON owner_accounts FOR EACH ROW EXECUTE FUNCTION preserve_auth_identity();
CREATE TRIGGER preserve_auth_identity BEFORE UPDATE ON auth_sessions FOR EACH ROW EXECUTE FUNCTION preserve_auth_identity();

-- Children inherit their parent's scope; a supplied mismatching scope fails its FK.
CREATE FUNCTION derive_provider_workspace() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.workspace_id IS NULL AND NEW.provider_id IS NOT NULL THEN
        SELECT workspace_id INTO NEW.workspace_id FROM providers WHERE id=NEW.provider_id;
    END IF;
    RETURN NEW;
END $$;
DO $$ DECLARE relation text; BEGIN
    FOREACH relation IN ARRAY ARRAY['updates','checklist_edits','requirement_comments','status_choices'] LOOP
        EXECUTE format('CREATE TRIGGER derive_provider_workspace BEFORE INSERT ON %I FOR EACH ROW EXECUTE FUNCTION derive_provider_workspace()',relation);
    END LOOP;
END $$;

CREATE FUNCTION guard_definition_scope() RETURNS trigger LANGUAGE plpgsql AS $$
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
CREATE TRIGGER guard_definition_scope BEFORE INSERT OR UPDATE ON requirements FOR EACH ROW EXECUTE FUNCTION guard_definition_scope();
CREATE TRIGGER guard_definition_scope BEFORE INSERT OR UPDATE ON template_requirements FOR EACH ROW EXECUTE FUNCTION guard_definition_scope();
CREATE TRIGGER guard_definition_scope BEFORE INSERT OR UPDATE ON requirement_knowledge_links FOR EACH ROW EXECUTE FUNCTION guard_definition_scope();

CREATE OR REPLACE FUNCTION preserve_status_choice() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='DELETE' AND (
        NOT EXISTS(SELECT FROM workspaces WHERE id=OLD.workspace_id)
        OR (OLD.provider_id IS NOT NULL AND NOT EXISTS(SELECT FROM providers WHERE id=OLD.provider_id))
    ) THEN RETURN OLD; END IF;
    RAISE EXCEPTION 'Status choices are immutable.';
END $$;

CREATE FUNCTION require_demo_session() RETURNS trigger LANGUAGE plpgsql AS $$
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
CREATE CONSTRAINT TRIGGER require_demo_session AFTER INSERT OR UPDATE ON workspaces DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION require_demo_session();
CREATE CONSTRAINT TRIGGER require_demo_session AFTER INSERT OR UPDATE OR DELETE ON auth_sessions DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION require_demo_session();

-- migrate:down
DO $$ BEGIN
    IF EXISTS(SELECT FROM workspaces WHERE kind='demo') OR EXISTS(SELECT FROM owner_accounts) THEN
        RAISE EXCEPTION 'Auth workspaces require a backup and coordinated rollback.';
    END IF;
END $$;
DROP TRIGGER guard_definition_scope ON requirements;
DROP TRIGGER guard_definition_scope ON template_requirements;
DROP TRIGGER guard_definition_scope ON requirement_knowledge_links;
DROP FUNCTION guard_definition_scope();
DO $$ DECLARE relation text; key_name text; BEGIN
    FOREACH relation IN ARRAY ARRAY['updates','checklist_edits','requirement_comments','status_choices','providers','requirement_definitions','owner_accounts'] LOOP
        EXECUTE format('DROP TRIGGER preserve_workspace_owner ON %I',relation);
    END LOOP;
    FOREACH relation IN ARRAY ARRAY['updates','checklist_edits','requirement_comments','status_choices'] LOOP
        EXECUTE format('DROP TRIGGER derive_provider_workspace ON %I',relation);
        key_name:=CASE WHEN relation='updates' THEN 'request_id' ELSE 'operation_id' END;
        EXECUTE format('ALTER TABLE %I DROP COLUMN workspace_id',relation);
        EXECUTE format('ALTER TABLE %I ADD UNIQUE(%I)',relation,key_name);
    END LOOP;
END $$;
DROP INDEX IF EXISTS status_choices_global_label;
CREATE UNIQUE INDEX status_choices_global_label ON status_choices(casefold(label COLLATE pg_unicode_fast)) WHERE scope='global';
ALTER TABLE providers DROP COLUMN workspace_id;
ALTER TABLE providers ADD UNIQUE(creation_request_id);
DROP INDEX requirement_definitions_shared_name;
DROP INDEX requirement_definitions_private_name;
ALTER TABLE requirement_definitions DROP COLUMN workspace_id;
CREATE UNIQUE INDEX requirement_definitions_normalized_name ON requirement_definitions(lower(btrim(name)));
CREATE OR REPLACE FUNCTION preserve_status_choice() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='DELETE' AND OLD.provider_id IS NOT NULL AND NOT EXISTS(SELECT FROM providers WHERE id=OLD.provider_id) THEN RETURN OLD; END IF;
    RAISE EXCEPTION 'Status choices are immutable.';
END $$;
DROP TABLE auth_sessions,owner_accounts,auth_login_windows,workspaces;
DROP FUNCTION require_demo_session(),preserve_auth_identity(),derive_provider_workspace(),preserve_workspace_owner();
