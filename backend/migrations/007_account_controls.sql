-- A rebind, including A -> B -> A, never restores signing rights to an old review.
-- Additive rollback: leave receipts and the generation column in place.
ALTER TABLE testnet_accounts ADD COLUMN binding_id uuid NOT NULL DEFAULT gen_random_uuid();
CREATE TABLE testnet_controls (
 id uuid PRIMARY KEY,
 owner uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
 address text NOT NULL,
 binding_id uuid NOT NULL,
 intent jsonb NOT NULL,
 nonce bigint NOT NULL,
 state text NOT NULL CHECK (state IN ('review','replaced','submitting','accepted','rejected','unknown')),
 expires timestamptz NOT NULL,
 UNIQUE(address,nonce)
);
