CREATE INDEX chunks_hnsw_cosine
ON chunks USING hnsw (embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);

CREATE INDEX chunks_fts ON chunks USING gin (content_tsv);
CREATE INDEX chunks_tenant_document ON chunks (tenant_id, document_id);
CREATE INDEX documents_tenant_status ON documents (tenant_id, status);
