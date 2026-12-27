-- This UUID changes even if a disconnected manual account reconnects unchanged.
ALTER TABLE testnet_accounts ADD COLUMN advanced_binding uuid NOT NULL DEFAULT gen_random_uuid();

CREATE TABLE advanced_orders (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
 address text NOT NULL,
 binding uuid NOT NULL,
 agent_id uuid,
 signer text,
 spec jsonb NOT NULL,
 state text NOT NULL DEFAULT 'review'
   CHECK(state IN ('review','active','executing','completed','stopped','cancelled','expired')),
 revision integer NOT NULL DEFAULT 1,
 created timestamptz NOT NULL DEFAULT now(),
 started timestamptz,
 due timestamptz NOT NULL DEFAULT now(),
 expires timestamptz NOT NULL DEFAULT now()+interval '5 minutes',
 lease uuid,
 completed integer NOT NULL DEFAULT 0 CHECK (completed BETWEEN 0 AND 10),
 anchor numeric,
 trades uuid[] NOT NULL DEFAULT '{}',
 copied text[] NOT NULL DEFAULT '{}',
 reason text
);
CREATE INDEX advanced_owner ON advanced_orders(owner,created DESC);
CREATE INDEX advanced_due ON advanced_orders(due) WHERE state IN ('active','executing');
CREATE UNIQUE INDEX advanced_trigger ON trade_requests(owner,trigger_id)
 WHERE trigger_id LIKE 'advanced:%';
