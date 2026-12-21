"""Tenant-scoped lexical, exact cosine and reciprocal-rank-fusion retrieval."""

from uuid import UUID

from psycopg import sql

from app.db import tenant_transaction


# Materialization keeps the same eligible set for both arms, before either
# top-40 cutoff. Exact cosine with deterministic ties is intentional at course
# scale. HNSW is available for separate approximate-recall experiments.
HYBRID_SQL = sql.SQL("""
WITH eligible AS MATERIALIZED (
  SELECT c.chunk_id, c.document_id, c.embedding, c.content_tsv
  FROM {store} c
  JOIN documents d USING (tenant_id, document_id)
  WHERE c.tenant_id = %(tenant)s AND d.status = 'ready'
    AND c.embedding_model = %(model)s
), semantic AS (
  SELECT chunk_id, document_id, row_number() OVER by_distance AS rank
  FROM eligible WHERE %(mode)s <> 'keyword'
  WINDOW by_distance AS (ORDER BY embedding <=> %(vector)s::vector, chunk_id)
  ORDER BY rank LIMIT 40
), keyword AS (
  SELECT chunk_id, document_id, row_number() OVER by_relevance AS rank
  FROM eligible
  WHERE %(mode)s <> 'vector'
    AND content_tsv @@ websearch_to_tsquery('english', %(query)s)
  WINDOW by_relevance AS (
    ORDER BY ts_rank_cd(content_tsv, websearch_to_tsquery('english', %(query)s)) DESC,
             chunk_id
  )
  ORDER BY rank LIMIT 40
), fused AS (
  SELECT chunk_id, document_id,
         coalesce(1.0 / (60 + s.rank), 0) + coalesce(1.0 / (60 + k.rank), 0) AS score
  FROM semantic s FULL JOIN keyword k USING (chunk_id, document_id)
), best AS (
  SELECT DISTINCT ON (document_id) chunk_id, document_id, score
  FROM fused ORDER BY document_id, score DESC, chunk_id
)
SELECT b.chunk_id, b.document_id, d.title, c.content, c.metadata, b.score
FROM best b
JOIN {store} c USING (chunk_id, document_id)
JOIN documents d USING (tenant_id, document_id)
ORDER BY b.score DESC, b.document_id
LIMIT %(limit)s
""")


def retrieve(
    connection,
    *,
    tenant_id: UUID,
    query: str,
    vector,
    model: str,
    limit: int = 5,
    mode: str = "hybrid",
    timeout_ms: int = 1500,
) -> list[dict]:
    if mode not in ("hybrid", "keyword", "vector") or not 1 <= limit <= 20:
        raise ValueError("Invalid retrieval mode or limit")
    with tenant_transaction(connection, tenant_id, model, timeout_ms) as store:
        rows = connection.execute(
            HYBRID_SQL.format(store=sql.Identifier(store)),
            {
                "tenant": tenant_id,
                "query": query,
                "vector": vector,
                "model": model,
                "mode": mode,
                "limit": limit,
            },
        ).fetchall()

    return [
        {
            "chunk_id": str(row[0]),
            "document_id": str(row[1]),
            "title": row[2],
            "content": row[3],
            "metadata": row[4],
            "score": float(row[5]),
        }
        for row in rows
    ]
