-- Pending idea checks and strategy backtests per account and conversation (INT-02).
-- Rollback: older code never reads this table. DROP TABLE task_drafts only forgets
-- drafts that were never started; started work stays in work_items.
CREATE TABLE task_drafts (
 id uuid PRIMARY KEY,
 owner uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
 session_id text NOT NULL,
 kind text NOT NULL CHECK (kind IN ('idea','strategy')),
 version int NOT NULL CHECK (version > 0),
 state text NOT NULL DEFAULT 'open'
  CHECK (state IN ('open','started','cancelled','superseded')),
 terms jsonb NOT NULL DEFAULT '{}',
 offered int,
 confirmed int,
 question text NOT NULL DEFAULT '',
 work_id uuid,
 created timestamptz NOT NULL DEFAULT now(),
 updated timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX task_draft_open ON task_drafts(owner, session_id)
 WHERE state = 'open';
CREATE INDEX task_draft_recent ON task_drafts(owner, session_id, updated DESC);

-- Each chat request id is answered once per account and conversation, so an
-- identical request sent again cannot start a second task. Rollback: DROP TABLE
-- chat_requests only lets a repeated request run again, as before.
CREATE TABLE chat_requests (
 owner uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
 session_id text NOT NULL,
 request_id uuid NOT NULL,
 created timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY (owner, session_id, request_id)
);
