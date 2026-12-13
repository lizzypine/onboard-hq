"""Synthetic demo setup shared by protection tests, never production bypasses."""

import psycopg


def demo_control_exists(conn):
    return conn.execute("SELECT to_regclass('auth_demo_control')").fetchone()[0] is not None


def enable_demo(url):
    # Let behavioral RED tests exercise the pre-feature implementation too.
    with psycopg.connect(url) as conn:
        if demo_control_exists(conn):
            conn.execute("UPDATE auth_demo_control SET enabled=true")


def disable_demo(url):
    with psycopg.connect(url) as conn:
        if demo_control_exists(conn):
            conn.execute("UPDATE auth_demo_control SET enabled=false,generation=generation+1")


def retained_demos(url):
    with psycopg.connect(url) as conn:
        return conn.execute("SELECT count(*) FROM workspaces WHERE kind='demo'").fetchone()[0]


def fill_demos(conn, count):
    """Create real retained sessions, respecting the deferred workspace invariant."""
    modern = demo_control_exists(conn)
    columns = ",demo_generation" if modern else ""
    generation = ",(SELECT generation FROM auth_demo_control)" if modern else ""
    conn.execute(
        "WITH created AS (INSERT INTO workspaces(kind) SELECT 'demo' FROM generate_series(1,%s) RETURNING id) "
        "INSERT INTO auth_sessions(workspace_id,workspace_kind,token_digest,expires_at" + columns + ") "
        "SELECT id,'demo',sha256(convert_to(id::text,'UTF8')),clock_timestamp()+interval '8 hours'" + generation + " FROM created",
        (count,),
    )
