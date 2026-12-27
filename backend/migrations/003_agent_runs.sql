-- Agent runs paused for a person's decision, and background idea checks.
CREATE TABLE agent_runs (
 id uuid PRIMARY KEY,
 owner uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
 session_id text,
 question text NOT NULL,
 messages jsonb NOT NULL,
 pending jsonb NOT NULL,
 carry jsonb NOT NULL DEFAULT '{}',
 state text NOT NULL DEFAULT 'waiting',
 created timestamptz NOT NULL DEFAULT now(),
 expires timestamptz NOT NULL
);
CREATE INDEX agent_run_owner ON agent_runs(owner, created DESC);
ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check;
ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check
 CHECK (kind IN ('experiment','alert','task','strategy','idea'));
