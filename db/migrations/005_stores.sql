-- Additive upgrade from the four original course scripts.
-- A chunk's parent must belong to the same tenant, even on direct SQL writes.
ALTER TABLE documents ADD UNIQUE (tenant_id, document_id);
ALTER TABLE chunks ADD FOREIGN KEY (tenant_id, document_id)
  REFERENCES documents(tenant_id, document_id) ON DELETE CASCADE;

CREATE TABLE chunks_e5_v1 (
  LIKE chunks INCLUDING CONSTRAINTS INCLUDING DEFAULTS INCLUDING GENERATED,
  PRIMARY KEY (chunk_id),
  UNIQUE (document_id, chunk_index),
  UNIQUE (tenant_id, document_id, content_hash),
  FOREIGN KEY (tenant_id, document_id)
    REFERENCES documents(tenant_id, document_id) ON DELETE CASCADE
);
ALTER TABLE chunks_e5_v1 ALTER COLUMN embedding TYPE vector(384);
ALTER TABLE chunks_e5_v1 ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunks_e5_v1 FORCE ROW LEVEL SECURITY;
CREATE POLICY chunks_e5_tenant_isolation ON chunks_e5_v1
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
CREATE INDEX chunks_e5_hnsw_cosine ON chunks_e5_v1 USING hnsw (embedding vector_cosine_ops)
  WITH (m = 16, ef_construction = 64);
CREATE INDEX chunks_e5_fts ON chunks_e5_v1 USING gin (content_tsv);
CREATE INDEX chunks_e5_tenant_document ON chunks_e5_v1 (tenant_id, document_id);

CREATE TABLE embedding_indexes (
  store text PRIMARY KEY,
  model text UNIQUE NOT NULL,
  dimensions integer NOT NULL,
  recipe jsonb NOT NULL
);
INSERT INTO embedding_indexes VALUES
 ('chunks', 'educational-keyword-v1', 3, '{"algorithm":"demo-v1"}'),
 ('chunks_e5_v1', 'intfloat/multilingual-e5-small@614241f622f53c4eeff9890bdc4f31cfecc418b3:mean-l2-v1',
  384, '{"algorithm":"masked-mean-l2","query":"query: ","passage":"passage: ","max_tokens":512,"storage":"fp32"}');
ALTER TABLE chunks ADD CONSTRAINT chunks_demo_model
  CHECK (embedding_model = 'educational-keyword-v1');
ALTER TABLE chunks_e5_v1 ADD CONSTRAINT chunks_e5_model
  CHECK (embedding_model = 'intfloat/multilingual-e5-small@614241f622f53c4eeff9890bdc4f31cfecc418b3:mean-l2-v1');
