from __future__ import annotations

from uuid import UUID

from app.config import settings
from app.embeddings import EmbeddingProvider


HYBRID_SQL = """
WITH semantic AS (
  SELECT chunk_id,
         row_number() OVER (ORDER BY embedding <=> %(query_embedding)s) AS rank
  FROM chunks
  WHERE tenant_id = %(tenant_id)s
  ORDER BY embedding <=> %(query_embedding)s
  LIMIT 40
), keyword AS (
  SELECT chunk_id,
         row_number() OVER (
           ORDER BY ts_rank_cd(
             content_tsv,
             websearch_to_tsquery('english', %(query_text)s)
           ) DESC
         ) AS rank
  FROM chunks
  WHERE tenant_id = %(tenant_id)s
    AND content_tsv @@ websearch_to_tsquery('english', %(query_text)s)
  LIMIT 40
)
SELECT c.chunk_id, c.document_id, d.title, c.content, c.metadata,
       coalesce(1.0 / (60 + s.rank), 0) +
       coalesce(1.0 / (60 + k.rank), 0) AS score
FROM chunks c
JOIN documents d USING (document_id)
LEFT JOIN semantic s USING (chunk_id)
LEFT JOIN keyword k USING (chunk_id)
WHERE (s.chunk_id IS NOT NULL OR k.chunk_id IS NOT NULL)
  AND d.status = 'ready'
ORDER BY score DESC
LIMIT %(limit)s;
"""


def retrieve(
    connection,
    embedding_provider: EmbeddingProvider,
    *,
    tenant_id: UUID,
    query: str,
    limit: int = 5,
) -> list[dict]:
    vector = embedding_provider.embed(query)

    with connection.transaction():
        connection.execute(
            "SELECT set_config('app.tenant_id', %s, true)", (str(tenant_id),)
        )
        connection.execute(
            "SELECT set_config('statement_timeout', %s, true)",
            (f"{settings.statement_timeout_ms}ms",),
        )
        rows = connection.execute(
            HYBRID_SQL,
            {
                "tenant_id": tenant_id,
                "query_text": query,
                "query_embedding": vector,
                "limit": min(max(limit, 1), 20),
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
