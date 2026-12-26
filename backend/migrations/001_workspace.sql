CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE accounts (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 username text UNIQUE,
 password_hash text,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE browser_sessions (
 token_hash text PRIMARY KEY,
 owner uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
 expires_at timestamptz NOT NULL DEFAULT now() + interval '30 days'
);
CREATE TABLE workspaces (
 owner uuid PRIMARY KEY REFERENCES accounts ON DELETE CASCADE,
 version bigint NOT NULL DEFAULT 0,
 state jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE memories (
 owner uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
 id uuid NOT NULL,
 kind text NOT NULL CHECK (kind IN ('preference','thesis','lesson')),
 body text NOT NULL,
 source text NOT NULL,
 enabled boolean NOT NULL DEFAULT true,
 version integer NOT NULL DEFAULT 1,
 embedding vector(384),
 keywords tsvector GENERATED ALWAYS AS (to_tsvector('simple', body)) STORED,
 updated_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(owner,id)
);
CREATE INDEX memory_words ON memories USING gin(keywords);
CREATE TABLE memory_revisions (
 owner uuid NOT NULL, id uuid NOT NULL, version integer NOT NULL, body text NOT NULL,
 kind text NOT NULL, enabled boolean NOT NULL,
 updated_at timestamptz NOT NULL,
 PRIMARY KEY(owner,id,version),
 FOREIGN KEY(owner,id) REFERENCES memories ON DELETE CASCADE
);
