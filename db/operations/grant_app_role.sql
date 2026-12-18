-- Lock-only UPDATE columns are protected by existing catalog/session identity
-- triggers, or (suggestions.provider_id) by two fixed-parent composite FKs.
-- Cleanup's challenge-claim expiry column is deliberately mutable for row locks.
-- Ingestion/reindex and owner-account provisioning use a separate owner connection.
-- Apply as the migration owner in the reviewed application database.
-- No role/password provisioning, object DDL, application-row writes, or revocations.
BEGIN;
DO $$
DECLARE
    app_role oid;
    relation record;
    attribute record;
    privilege_name text;
    permitted boolean;
    table_name text;
    update_columns text;
    sequence_name text;
    -- Every listed table permits SELECT. Other rights are explicitly enumerated.
    policy jsonb := $policy$
{
    "auth_demo_control": {
        "update": [
            "singleton"
        ]
    },
    "auth_login_windows": {
        "insert": true,
        "delete": true,
        "update": [
            "attempts"
        ]
    },
    "auth_sessions": {
        "insert": true,
        "delete": true,
        "update": [
            "id"
        ]
    },
    "checklist_edits": {
        "insert": true
    },
    "checklist_templates": {
        "update": [
            "id"
        ]
    },
    "demo_ai_slots": {
        "update": [
            "workspace_id",
            "lease_generation",
            "leased_until"
        ]
    },
    "demo_challenge_claims": {
        "insert": true,
        "delete": true,
        "update": [
            "expires_at"
        ]
    },
    "demo_usage": {
        "insert": true,
        "update": [
            "providers_count",
            "updates_count",
            "comments_count",
            "edits_count",
            "choices_count",
            "ai_submissions",
            "ai_minute_start",
            "ai_minute_count"
        ]
    },
    "embedding_spaces": {},
    "knowledge_chunks": {
        "insert": true,
        "delete": true
    },
    "knowledge_documents": {},
    "knowledge_embeddings": {
        "insert": true
    },
    "knowledge_publications": {
        "insert": true
    },
    "knowledge_review_issues": {
        "insert": true,
        "delete": true
    },
    "knowledge_scopes": {
        "insert": true,
        "delete": true
    },
    "knowledge_state": {
        "update": [
            "revision"
        ]
    },
    "knowledge_versions": {
        "insert": true,
        "update": [
            "original",
            "text",
            "stated_revision",
            "effective_from",
            "effective_to",
            "draft_revision",
            "status",
            "reviewed_at"
        ]
    },
    "owner_accounts": {
        "update": [
            "id"
        ]
    },
    "provider_types": {
        "update": [
            "name"
        ]
    },
    "providers": {
        "insert": true,
        "delete": true,
        "update": [
            "archived_at"
        ]
    },
    "requirement_comments": {
        "insert": true
    },
    "requirement_definitions": {
        "insert": true,
        "delete": true,
        "update": [
            "name"
        ]
    },
    "requirement_knowledge_links": {},
    "requirements": {
        "insert": true,
        "update": [
            "status",
            "scheduled_date",
            "deadline",
            "version"
        ]
    },
    "review_decisions": {
        "insert": true
    },
    "status_choices": {
        "insert": true
    },
    "suggestions": {
        "insert": true,
        "update": [
            "provider_id"
        ]
    },
    "template_requirements": {},
    "update_ambiguities": {
        "insert": true
    },
    "update_requirement_snapshots": {
        "insert": true
    },
    "updates": {
        "insert": true,
        "update": [
            "processing_state",
            "message",
            "completed_at",
            "failure_category"
        ]
    },
    "workspaces": {
        "insert": true,
        "delete": true,
        "update": [
            "id"
        ]
    }
}
    $policy$::jsonb;
    allowed_sequences text[] := ARRAY['auth_sessions_id_seq', 'checklist_edits_id_seq', 'knowledge_chunks_id_seq', 'knowledge_publications_id_seq', 'knowledge_versions_id_seq', 'providers_id_seq', 'requirement_comments_id_seq', 'requirement_definitions_id_seq', 'requirements_id_seq', 'review_decisions_id_seq', 'status_choices_id_seq', 'suggestions_id_seq', 'update_ambiguities_id_seq', 'updates_id_seq', 'workspaces_id_seq'];
BEGIN
    SELECT oid INTO app_role FROM pg_roles WHERE rolname='onboard_hq_app';
    IF app_role IS NULL THEN
        RAISE EXCEPTION 'Create the restricted onboard_hq_app role through SQL first';
    END IF;
    IF EXISTS (SELECT FROM pg_roles WHERE oid=app_role
        AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls))
        OR EXISTS (SELECT FROM pg_auth_members WHERE member=app_role) THEN
        RAISE EXCEPTION 'Refusing an administrator role or a role with inherited memberships';
    END IF;
    IF EXISTS (SELECT FROM pg_class WHERE relowner=app_role)
        OR EXISTS (SELECT FROM pg_namespace WHERE nspowner=app_role)
        OR EXISTS (SELECT FROM pg_proc WHERE proowner=app_role)
        OR EXISTS (SELECT FROM pg_database WHERE datdba=app_role)
        OR has_database_privilege(app_role,current_database(),'CREATE')
        OR has_database_privilege(app_role,current_database(),'CONNECT WITH GRANT OPTION')
        OR has_schema_privilege(app_role,'public','CREATE')
        OR has_schema_privilege(app_role,'public','USAGE WITH GRANT OPTION') THEN
        RAISE EXCEPTION 'Refusing object ownership or database/schema creation/grant privileges';
    END IF;

    -- Effective checks include PUBLIC and column grants, not just explicit ACLs.
    FOR relation IN SELECT c.oid,c.relname FROM pg_class c
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','f')
    LOOP
        FOREACH privilege_name IN ARRAY ARRAY[
            'SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER','MAINTAIN']
        LOOP
            permitted := CASE privilege_name
                WHEN 'SELECT' THEN policy ? relation.relname::text
                WHEN 'INSERT' THEN COALESCE((policy->relation.relname::text->>'insert')::boolean,false)
                WHEN 'DELETE' THEN COALESCE((policy->relation.relname::text->>'delete')::boolean,false)
                ELSE false END;
            IF (NOT permitted AND has_table_privilege(app_role,relation.oid,privilege_name))
                OR has_table_privilege(app_role,relation.oid,privilege_name || ' WITH GRANT OPTION') THEN
                RAISE EXCEPTION 'Refusing unexpected effective table privilege: %.%',relation.relname,privilege_name;
            END IF;
        END LOOP;
        FOR attribute IN SELECT attnum,attname FROM pg_attribute
            WHERE attrelid=relation.oid AND attnum>0 AND NOT attisdropped
        LOOP
            FOREACH privilege_name IN ARRAY ARRAY['SELECT','INSERT','UPDATE','REFERENCES']
            LOOP
                permitted := CASE privilege_name
                    WHEN 'SELECT' THEN policy ? relation.relname::text
                    WHEN 'INSERT' THEN COALESCE((policy->relation.relname::text->>'insert')::boolean,false)
                    WHEN 'UPDATE' THEN COALESCE((policy->relation.relname::text->'update') ? attribute.attname::text,false)
                    ELSE false END;
                IF (NOT permitted AND has_column_privilege(app_role,relation.oid,attribute.attnum,privilege_name))
                    OR has_column_privilege(app_role,relation.oid,attribute.attnum,privilege_name || ' WITH GRANT OPTION') THEN
                    RAISE EXCEPTION 'Refusing unexpected effective column privilege: %.% %',relation.relname,attribute.attname,privilege_name;
                END IF;
            END LOOP;
        END LOOP;
    END LOOP;
    FOR relation IN SELECT c.oid,c.relname FROM pg_class c
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND c.relkind='S'
    LOOP
        FOREACH privilege_name IN ARRAY ARRAY['USAGE','SELECT','UPDATE']
        LOOP
            permitted := privilege_name='USAGE' AND relation.relname=ANY(allowed_sequences);
            IF (NOT permitted AND has_sequence_privilege(app_role,relation.oid,privilege_name))
                OR has_sequence_privilege(app_role,relation.oid,privilege_name || ' WITH GRANT OPTION') THEN
                RAISE EXCEPTION 'Refusing unexpected effective sequence privilege: %.%',relation.relname,privilege_name;
            END IF;
        END LOOP;
    END LOOP;
    IF EXISTS (SELECT FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname='public' AND
            ((p.prosecdef AND has_function_privilege(app_role,p.oid,'EXECUTE'))
             OR has_function_privilege(app_role,p.oid,'EXECUTE WITH GRANT OPTION'))) THEN
        RAISE EXCEPTION 'Review executable SECURITY DEFINER functions or routine grant options';
    END IF;

    EXECUTE format('GRANT CONNECT ON DATABASE %I TO onboard_hq_app',current_database());
    GRANT USAGE ON SCHEMA public TO onboard_hq_app;
    FOR table_name IN SELECT jsonb_object_keys(policy) LOOP
        EXECUTE format('GRANT SELECT ON public.%I TO onboard_hq_app',table_name);
        IF COALESCE((policy->table_name->>'insert')::boolean,false) THEN
            EXECUTE format('GRANT INSERT ON public.%I TO onboard_hq_app',table_name);
        END IF;
        IF COALESCE((policy->table_name->>'delete')::boolean,false) THEN
            EXECUTE format('GRANT DELETE ON public.%I TO onboard_hq_app',table_name);
        END IF;
        IF policy->table_name ? 'update' THEN
            SELECT string_agg(format('%I',column_name),', ' ORDER BY position)
                INTO update_columns
                FROM jsonb_array_elements_text(policy->table_name->'update')
                    WITH ORDINALITY AS columns(column_name,position);
            EXECUTE format('GRANT UPDATE (%s) ON public.%I TO onboard_hq_app',update_columns,table_name);
        END IF;
    END LOOP;
    FOREACH sequence_name IN ARRAY allowed_sequences LOOP
        EXECUTE format('GRANT USAGE ON SEQUENCE public.%I TO onboard_hq_app',sequence_name);
    END LOOP;
END $$;
-- No default grants: new objects require an explicit permission review.
COMMIT;
