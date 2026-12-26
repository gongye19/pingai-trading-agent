CREATE TABLE work_items (
 id uuid PRIMARY KEY,
 owner uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
 kind text NOT NULL CHECK (kind IN ('experiment','alert','task','strategy')),
 state text NOT NULL DEFAULT 'draft',
 spec jsonb NOT NULL,
 session_id text,
 source_id uuid REFERENCES work_items(id),
 result jsonb NOT NULL DEFAULT '{}',
 revision integer NOT NULL DEFAULT 1,
 due timestamptz NOT NULL DEFAULT now(),
 lease uuid,
 lease_until timestamptz,
 failures integer NOT NULL DEFAULT 0,
 error text,
 created timestamptz NOT NULL DEFAULT now(),
 updated timestamptz NOT NULL DEFAULT now(),
 UNIQUE(owner, source_id)
);
CREATE INDEX work_due ON work_items(due) WHERE state='active';
CREATE INDEX work_owner ON work_items(owner,created DESC);
CREATE TABLE testnet_accounts (
 owner uuid PRIMARY KEY REFERENCES accounts ON DELETE CASCADE,
 address text NOT NULL
);
CREATE TABLE trade_requests (
 id uuid PRIMARY KEY,
 owner uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
 address text NOT NULL,
 draft jsonb NOT NULL,
 session_id text,
 strategy_id uuid REFERENCES work_items(id),
 trigger_id text,
 state text NOT NULL DEFAULT 'review',
 receipt jsonb NOT NULL DEFAULT '{}',
 created timestamptz NOT NULL DEFAULT now(),
 expires timestamptz NOT NULL,
 updated timestamptz NOT NULL DEFAULT now(),
 UNIQUE(strategy_id, trigger_id)
);
CREATE INDEX trade_owner ON trade_requests(owner,created DESC);
CREATE TABLE work_events (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 owner uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
 ref uuid NOT NULL,
 kind text NOT NULL,
 title text NOT NULL,
 detail jsonb NOT NULL DEFAULT '{}',
 unread boolean NOT NULL DEFAULT false,
 created timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX work_event_owner ON work_events(owner,id DESC);
