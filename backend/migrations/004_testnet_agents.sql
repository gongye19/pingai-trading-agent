-- One self-service authorization for the currently bound account. Rebinding
-- deletes this row, including a pending challenge or an encrypted signing key.
CREATE TABLE testnet_agents (
 owner uuid PRIMARY KEY REFERENCES testnet_accounts(owner) ON DELETE CASCADE,
 id uuid NOT NULL UNIQUE,
 address text NOT NULL,
 agent text NOT NULL UNIQUE,
 nonce bigint NOT NULL,
 expires timestamptz NOT NULL,
 state text NOT NULL CHECK (state IN ('pending','unknown','active','disabled','revoked')),
 sealed bytea,
 valid_until timestamptz,
 CHECK ((state IN ('disabled','revoked')) = (sealed IS NULL)),
 CHECK (state <> 'active' OR valid_until IS NOT NULL)
);
