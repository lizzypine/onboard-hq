-- migrate:up
ALTER TABLE owner_accounts
    ADD COLUMN account_kind text NOT NULL DEFAULT 'primary',
    ADD CONSTRAINT owner_accounts_kind_check CHECK(account_kind IN ('primary','persistent_demo_admin')),
    ADD CONSTRAINT owner_accounts_kind_key UNIQUE(account_kind),
    ADD CONSTRAINT owner_accounts_named_admin_check CHECK(
        (account_kind='persistent_demo_admin')=(username='demo-persistent-storage')
    );
ALTER TABLE owner_accounts DROP COLUMN singleton;

CREATE FUNCTION preserve_account_kind() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.account_kind IS DISTINCT FROM OLD.account_kind THEN
        RAISE EXCEPTION 'Account kind is immutable.' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER preserve_account_kind BEFORE UPDATE ON owner_accounts
    FOR EACH ROW EXECUTE FUNCTION preserve_account_kind();
COMMENT ON TABLE owner_accounts IS 'Privately provisioned primary and fixed persistent-demo administrator sharing one permanent workspace.';

-- migrate:down
DO $$ BEGIN
    IF EXISTS(SELECT FROM owner_accounts WHERE account_kind='persistent_demo_admin') THEN
        RAISE EXCEPTION 'The persistent administrator requires a coordinated rollback.';
    END IF;
END $$;
DROP TRIGGER preserve_account_kind ON owner_accounts;
DROP FUNCTION preserve_account_kind();
ALTER TABLE owner_accounts
    ADD COLUMN singleton boolean NOT NULL DEFAULT true UNIQUE CHECK(singleton),
    DROP COLUMN account_kind;
COMMENT ON TABLE owner_accounts IS 'Privately provisioned singleton account with an encoded password hash.';
