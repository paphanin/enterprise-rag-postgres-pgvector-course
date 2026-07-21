CREATE TABLE documents (
  document_id uuid PRIMARY KEY,
  tenant_id uuid NOT NULL,
  source_uri text NOT NULL,
  title text NOT NULL,
  version integer NOT NULL CHECK (version > 0),
  status text NOT NULL CHECK (status IN ('ingesting', 'ready', 'failed')),
  checksum text NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, source_uri, version)
);

CREATE TABLE chunks (
  tenant_id uuid NOT NULL,
  chunk_id uuid PRIMARY KEY,
  document_id uuid NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
  chunk_index integer NOT NULL CHECK (chunk_index >= 0),
  content text NOT NULL CHECK (length(content) > 0),
  metadata jsonb NOT NULL DEFAULT '{}',
  content_tsv tsvector GENERATED ALWAYS AS
    (to_tsvector('english', content)) STORED,
  -- Three dimensions keep the workshop self-contained.
  -- Replace with the output dimension of your production embedding model.
  embedding vector(3) NOT NULL,
  embedding_model text NOT NULL,
  content_hash text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (document_id, chunk_index),
  UNIQUE (tenant_id, document_id, content_hash)
);
