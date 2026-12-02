CREATE TABLE IF NOT EXISTS demo_meetings (
    id text PRIMARY KEY,
    owner text NOT NULL,
    data jsonb NOT NULL,
    expires_at timestamptz NOT NULL DEFAULT (now() + interval '24 hours')
);

CREATE INDEX IF NOT EXISTS demo_meetings_expiry ON demo_meetings (expires_at);
