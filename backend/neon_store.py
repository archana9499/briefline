"""Transactional, expiring demo state for the Vercel deployment."""
import os
from contextlib import contextmanager

from fastapi import HTTPException

MAX_SESSIONS = 500


@contextmanager
def connection():
    url = os.getenv("DATABASE_URL")
    if not url:
        raise HTTPException(503, "Demo storage is unavailable.")
    import psycopg

    try:
        with psycopg.connect(url, connect_timeout=8, prepare_threshold=None) as conn:
            conn.execute("SET LOCAL statement_timeout = '8s'")
            conn.execute("SET LOCAL lock_timeout = '4s'")
            yield conn
    except psycopg.Error:
        raise HTTPException(503, "Demo storage is temporarily unavailable.") from None


def cleanup(conn):
    return conn.execute("DELETE FROM demo_meetings WHERE expires_at <= now()").rowcount


def create(meeting, owner):
    from psycopg.types.json import Jsonb

    with connection() as conn:
        # Serialize admissions so concurrent functions cannot exceed the storage cap.
        conn.execute("SELECT pg_advisory_xact_lock(97142615)")
        cleanup(conn)
        if conn.execute("SELECT count(*) FROM demo_meetings").fetchone()[0] >= MAX_SESSIONS:
            raise HTTPException(503, "The public demo is at capacity. Try again later.")
        conn.execute("INSERT INTO demo_meetings (id, owner, data) VALUES (%s, %s, %s)",
                     (meeting["id"], owner, Jsonb(meeting)))


def lookup(conn, meeting_id, owner, *, lock=False):
    query = "SELECT data FROM demo_meetings WHERE id = %s AND owner = %s AND expires_at > now()"
    if lock:
        query += " FOR UPDATE"
    row = conn.execute(query, (meeting_id, owner)).fetchone()
    if not row:
        raise HTTPException(404, "Meeting not found.")
    return row[0]


def read(meeting_id, owner):
    with connection() as conn:
        return lookup(conn, meeting_id, owner)


@contextmanager
def edit(meeting_id, owner):
    from psycopg.types.json import Jsonb

    with connection() as conn:
        meeting = lookup(conn, meeting_id, owner, lock=True)
        yield meeting
        conn.execute("UPDATE demo_meetings SET data = %s WHERE id = %s",
                     (Jsonb(meeting), meeting_id))


def delete(meeting_id, owner):
    with connection() as conn:
        count = conn.execute(
            "DELETE FROM demo_meetings WHERE id = %s AND owner = %s AND expires_at > now()",
            (meeting_id, owner)).rowcount
        if not count:
            raise HTTPException(404, "Meeting not found.")
