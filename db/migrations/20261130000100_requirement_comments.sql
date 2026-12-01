-- migrate:up
ALTER TABLE checklist_edits ADD COLUMN comment text
    CHECK (comment IS NULL OR (comment !~ '^[[:space:]]|[[:space:]]$' AND length(comment) BETWEEN 1 AND 2000 AND comment ~ '[^[:space:]]'));
ALTER TABLE review_decisions ADD COLUMN comment text
    CHECK (comment IS NULL OR (comment !~ '^[[:space:]]|[[:space:]]$' AND length(comment) BETWEEN 1 AND 2000 AND comment ~ '[^[:space:]]'));

-- One row stores one immutable reported comment on one provider requirement.
CREATE TABLE requirement_comments (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    operation_id uuid NOT NULL UNIQUE,
    provider_id integer NOT NULL,
    requirement_id integer NOT NULL,
    comment text NOT NULL CHECK (comment !~ '^[[:space:]]|[[:space:]]$' AND length(comment) BETWEEN 1 AND 2000 AND comment ~ '[^[:space:]]'),
    author_role text NOT NULL CHECK (author_role IN ('proposer','manager')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (requirement_id,provider_id) REFERENCES requirements(id,provider_id) ON DELETE CASCADE
);
COMMENT ON TABLE requirement_comments IS 'One row stores one immutable reported comment on one provider requirement.';
CREATE INDEX requirement_comments_requirement ON requirement_comments(requirement_id);
CREATE INDEX requirement_comments_provider_created ON requirement_comments(provider_id,created_at,id);

-- migrate:statementbegin
CREATE FUNCTION preserve_requirement_comment() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='DELETE' AND NOT EXISTS (SELECT 1 FROM public.providers WHERE id=OLD.provider_id) THEN RETURN OLD; END IF;
    RAISE EXCEPTION 'Requirement comments are immutable.';
END;
$$;
-- migrate:statementend
CREATE TRIGGER preserve_requirement_comment BEFORE UPDATE OR DELETE ON requirement_comments
    FOR EACH ROW EXECUTE FUNCTION preserve_requirement_comment();

-- migrate:down
DROP TABLE requirement_comments;
DROP FUNCTION preserve_requirement_comment();
ALTER TABLE review_decisions DROP COLUMN comment;
ALTER TABLE checklist_edits DROP COLUMN comment;
