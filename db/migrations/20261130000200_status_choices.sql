-- migrate:up
-- One row stores one immutable Manager-created in-progress choice for a global or assigned-requirement status list.
CREATE TABLE status_choices (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    operation_id uuid NOT NULL UNIQUE,
    label text NOT NULL CHECK (
        length(label) BETWEEN 1 AND 80
        AND label COLLATE pg_unicode_fast !~ '^[[:space:]]|[[:space:]]$'
        AND label COLLATE pg_unicode_fast !~ '[[:cntrl:]\u0080-\u009f\u2028\u2029]'
        AND casefold(label COLLATE pg_unicode_fast) NOT IN (
            'outstanding','pending','scheduled','submitted','incomplete','signed',
            'received','completed','approved','sent to candidate'
        )
    ),
    scope text NOT NULL,
    provider_id integer,
    requirement_id integer,
    reviewer_role text NOT NULL CHECK (reviewer_role='manager'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (
        (scope='global' AND provider_id IS NULL AND requirement_id IS NULL)
        OR (scope='requirement' AND provider_id IS NOT NULL AND requirement_id IS NOT NULL)
    ),
    FOREIGN KEY (requirement_id,provider_id) REFERENCES requirements(id,provider_id) ON DELETE CASCADE
);
COMMENT ON TABLE status_choices IS 'One row stores one immutable Manager-created in-progress choice for a global or assigned-requirement status list.';
CREATE UNIQUE INDEX status_choices_global_label ON status_choices (casefold(label COLLATE pg_unicode_fast)) WHERE scope='global';
CREATE INDEX status_choices_requirement_owner ON status_choices (requirement_id,provider_id);
CREATE UNIQUE INDEX status_choices_requirement_label ON status_choices (provider_id,requirement_id,casefold(label COLLATE pg_unicode_fast)) WHERE scope='requirement';

CREATE FUNCTION preserve_status_choice() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='DELETE' AND OLD.provider_id IS NOT NULL
        AND NOT EXISTS (SELECT 1 FROM public.providers WHERE id=OLD.provider_id) THEN RETURN OLD; END IF;
    RAISE EXCEPTION 'Status choices are immutable.';
END;
$$;
CREATE TRIGGER preserve_status_choice BEFORE UPDATE OR DELETE ON status_choices
    FOR EACH ROW EXECUTE FUNCTION preserve_status_choice();

ALTER TABLE qa_progress_requirements ADD COLUMN status_choice_id integer REFERENCES status_choices(id) ON DELETE NO ACTION;
COMMENT ON COLUMN qa_progress_requirements.status_choice_id IS 'Custom vocabulary identity matched at capture time, if any.';
CREATE INDEX qa_progress_requirements_status_choice ON qa_progress_requirements(status_choice_id) WHERE status_choice_id IS NOT NULL;

ALTER TABLE qa_progress_snapshots DROP CONSTRAINT qa_progress_snapshots_monitoring_rules_version_check;
ALTER TABLE qa_progress_snapshots ADD CHECK (monitoring_rules_version IN ('1','2'));
ALTER TABLE qa_progress_snapshots ALTER COLUMN monitoring_rules_version SET DEFAULT '2';

-- migrate:down
DO $$ BEGIN
    IF EXISTS (SELECT FROM status_choices) THEN
        RAISE EXCEPTION 'Saved custom status choices require a backup before rollback';
    END IF;
    IF EXISTS (SELECT FROM qa_progress_snapshots WHERE monitoring_rules_version='2') THEN
        RAISE EXCEPTION 'Saved status vocabulary snapshots require a backup before rollback';
    END IF;
END $$;
ALTER TABLE qa_progress_snapshots DROP CONSTRAINT qa_progress_snapshots_monitoring_rules_version_check;
ALTER TABLE qa_progress_snapshots ADD CHECK (monitoring_rules_version='1');
ALTER TABLE qa_progress_snapshots ALTER COLUMN monitoring_rules_version SET DEFAULT '1';
ALTER TABLE qa_progress_requirements DROP COLUMN status_choice_id;
DROP TABLE status_choices;
DROP FUNCTION preserve_status_choice();
