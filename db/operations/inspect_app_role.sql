-- Read-only. Run as any login able to inspect PostgreSQL catalogs.
-- These queries name onboard_hq_app explicitly; current_user may be the owner.
SELECT current_database() AS database_name, r.rolname AS role_name,
    r.rolcanlogin AS can_login, r.rolsuper AS superuser,
    r.rolcreatedb AS create_databases, r.rolcreaterole AS create_roles,
    r.rolreplication AS replication, r.rolbypassrls AS bypass_row_security,
    ARRAY(SELECT parent.rolname FROM pg_auth_members m
        JOIN pg_roles parent ON parent.oid=m.roleid
        WHERE m.member=r.oid ORDER BY parent.rolname) AS memberships,
    has_database_privilege(r.oid,current_database(),'CONNECT') AS database_connect,
    has_database_privilege(r.oid,current_database(),'CREATE') AS database_create,
    has_schema_privilege(r.oid,'public','USAGE') AS schema_usage,
    has_schema_privilege(r.oid,'public','CREATE') AS schema_create
FROM pg_roles r WHERE r.rolname='onboard_hq_app';

SELECT c.relname AS table_name, pg_get_userbyid(c.relowner) AS table_owner,
    has_table_privilege('onboard_hq_app',c.oid,'SELECT') AS can_select,
    has_table_privilege('onboard_hq_app',c.oid,'INSERT') AS can_insert,
    ARRAY(SELECT a.attname FROM pg_attribute a WHERE a.attrelid=c.oid
        AND a.attnum>0 AND NOT a.attisdropped
        AND has_column_privilege('onboard_hq_app',c.oid,a.attnum,'SELECT')
        ORDER BY a.attnum) AS selectable_columns,
    ARRAY(SELECT a.attname FROM pg_attribute a WHERE a.attrelid=c.oid
        AND a.attnum>0 AND NOT a.attisdropped
        AND has_column_privilege('onboard_hq_app',c.oid,a.attnum,'INSERT')
        ORDER BY a.attnum) AS insertable_columns,
    has_table_privilege('onboard_hq_app',c.oid,'UPDATE') AS can_update_all_columns,
    ARRAY(SELECT a.attname FROM pg_attribute a WHERE a.attrelid=c.oid
        AND a.attnum>0 AND NOT a.attisdropped
        AND has_column_privilege('onboard_hq_app',c.oid,a.attnum,'UPDATE')
        ORDER BY a.attnum) AS updatable_columns,
    has_table_privilege('onboard_hq_app',c.oid,'DELETE') AS can_delete,
    has_table_privilege('onboard_hq_app',c.oid,'TRUNCATE') AS can_truncate,
    has_table_privilege('onboard_hq_app',c.oid,'TRIGGER') AS can_create_triggers,
    has_table_privilege('onboard_hq_app',c.oid,'REFERENCES') AS can_create_references,
    ARRAY(SELECT a.attname FROM pg_attribute a WHERE a.attrelid=c.oid
        AND a.attnum>0 AND NOT a.attisdropped
        AND has_column_privilege('onboard_hq_app',c.oid,a.attnum,'REFERENCES')
        ORDER BY a.attnum) AS referenceable_columns,
    ARRAY(SELECT privilege FROM unnest(ARRAY[
        'SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER','MAINTAIN'
        ]) AS permissions(privilege)
        WHERE has_table_privilege('onboard_hq_app',c.oid,privilege || ' WITH GRANT OPTION')
        ORDER BY privilege) AS grantable_table_privileges,
    ARRAY(SELECT format('%I: %s',a.attname,privilege)
        FROM pg_attribute a CROSS JOIN unnest(ARRAY[
            'SELECT','INSERT','UPDATE','REFERENCES']) AS permissions(privilege)
        WHERE a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
        AND has_column_privilege('onboard_hq_app',c.oid,a.attnum,privilege || ' WITH GRANT OPTION')
        ORDER BY a.attnum,privilege) AS grantable_column_privileges
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relkind IN ('r','p') ORDER BY c.relname;

SELECT c.relname AS sequence_name,
    has_sequence_privilege('onboard_hq_app',c.oid,'USAGE') AS can_generate_id,
    has_sequence_privilege('onboard_hq_app',c.oid,'UPDATE') AS can_reset_sequence,
    has_sequence_privilege('onboard_hq_app',c.oid,'SELECT') AS can_read_sequence,
    ARRAY(SELECT privilege FROM unnest(ARRAY['USAGE','SELECT','UPDATE']) AS permissions(privilege)
        WHERE has_sequence_privilege('onboard_hq_app',c.oid,privilege || ' WITH GRANT OPTION')
        ORDER BY privilege) AS grantable_privileges
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relkind='S' ORDER BY c.relname;
