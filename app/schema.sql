CREATE EXTENSION IF NOT EXISTS vector;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

CREATE TABLE IF NOT EXISTS accounts (
 owner_id uuid PRIMARY KEY, handle text UNIQUE NOT NULL, digest text NOT NULL,
 totp bytea, last_step bigint DEFAULT -1 NOT NULL, epoch bigint NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), owner_id uuid NOT NULL REFERENCES accounts ON DELETE CASCADE,
 name text NOT NULL, body text NOT NULL, fingerprint text NOT NULL,
 status text NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','indexing','ready','failed')),
 created timestamptz NOT NULL DEFAULT now(), lease_until timestamptz, attempts integer NOT NULL DEFAULT 0,
 UNIQUE(owner_id,fingerprint), UNIQUE(owner_id,id)
);
CREATE INDEX IF NOT EXISTS jobs ON documents(status,created) WHERE status IN ('queued','indexing');
CREATE TABLE IF NOT EXISTS chunks (
 owner_id uuid NOT NULL, doc uuid NOT NULL, part integer NOT NULL, passage text NOT NULL, embedding vector(384) NOT NULL,
 PRIMARY KEY(owner_id, doc, part), FOREIGN KEY(owner_id,doc) REFERENCES documents(owner_id,id) ON DELETE CASCADE
);
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS location text;
CREATE TABLE IF NOT EXISTS turns (
 owner_id uuid REFERENCES accounts ON DELETE CASCADE, thread uuid NOT NULL,
 seq bigint GENERATED ALWAYS AS IDENTITY, question text NOT NULL, result jsonb NOT NULL,
 PRIMARY KEY(owner_id, thread, seq)
);

-- Enforce isolation even if an application query forgets its WHERE clause.
DO $$
DECLARE t text;
BEGIN
FOREACH t IN ARRAY ARRAY['accounts','documents','chunks','turns'] LOOP
 EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
 EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
 EXECUTE format('DROP POLICY IF EXISTS private_rows ON %I',t);
 EXECUTE format($p$CREATE POLICY private_rows ON %I
 USING (owner_id = nullif(current_setting('quill.owner',true),'')::uuid)
 WITH CHECK (owner_id = nullif(current_setting('quill.owner',true),'')::uuid)$p$,t);
END LOOP;
END $$;
-- The worker can lease one job across owners. No content leaves this privileged function.
CREATE OR REPLACE FUNCTION claim_job() RETURNS TABLE(tenant uuid, job uuid, attempt integer)
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
 UPDATE public.documents d SET attempts=attempts+1, status='indexing', lease_until=now()+interval '5 minutes'
 WHERE id=(SELECT id FROM public.documents WHERE status='queued' OR (status='indexing' AND lease_until<now())
 ORDER BY created FOR UPDATE SKIP LOCKED LIMIT 1)
 RETURNING d.owner_id,d.id,d.attempts
$$;
REVOKE ALL ON FUNCTION claim_job() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION claim_job() TO quill_ingest;
GRANT SELECT, INSERT, UPDATE, DELETE ON accounts TO quill_api;
GRANT SELECT, INSERT, DELETE ON documents,turns TO quill_api;
GRANT UPDATE(name) ON documents TO quill_api;
GRANT SELECT ON chunks TO quill_api;
GRANT SELECT, UPDATE(status,lease_until) ON documents TO quill_ingest;
GRANT INSERT ON chunks TO quill_ingest;
