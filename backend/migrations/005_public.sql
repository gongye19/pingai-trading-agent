-- Additive. Reverting the application needs no table changes. Keep counters
-- through rollback so a redeploy cannot silently reset the current allowance.
CREATE TABLE public_usage (
    bucket text PRIMARY KEY,
    window_start timestamptz NOT NULL,
    used integer NOT NULL CHECK (used > 0)
);
CREATE INDEX public_usage_expiry ON public_usage (window_start);

-- Never store a raw address or accept a network identifier from a job spec.
CREATE TABLE public_job_sources (
    work_id uuid PRIMARY KEY REFERENCES work_items(id) ON DELETE CASCADE,
    source text NOT NULL
);
