from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from app.config import settings
from app.embeddings import EmbeddingProvider


@dataclass(frozen=True)
class ChunkInput:
    content: str
    metadata: dict


def ingest_document(
    connection,
    embedding_provider: EmbeddingProvider,
    *,
    tenant_id: UUID,
    source_uri: str,
    title: str,
    version: int,
    chunks: list[ChunkInput],
) -> UUID:
    """Insert one complete document version in a single transaction."""

    document_id = uuid4()
    checksum = sha256("\n".join(chunk.content for chunk in chunks).encode()).hexdigest()

    with connection.transaction():
        connection.execute(
            "SELECT set_config('app.tenant_id', %s, true)", (str(tenant_id),)
        )
        connection.execute(
            "SELECT set_config('statement_timeout', %s, true)",
            (f"{settings.statement_timeout_ms}ms",),
        )
        connection.execute(
            """
            INSERT INTO documents (
              document_id, tenant_id, source_uri, title, version, status, checksum
            ) VALUES (%s, %s, %s, %s, %s, 'ingesting', %s)
            """,
            (document_id, tenant_id, source_uri, title, version, checksum),
        )

        for index, chunk in enumerate(chunks):
            vector = embedding_provider.embed(chunk.content)
            content_hash = sha256(chunk.content.encode()).hexdigest()
            connection.execute(
                """
                INSERT INTO chunks (
                  tenant_id, chunk_id, document_id, chunk_index, content,
                  metadata, embedding, embedding_model, content_hash
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    tenant_id,
                    uuid4(),
                    document_id,
                    index,
                    chunk.content,
                    Jsonb(chunk.metadata),
                    vector,
                    embedding_provider.name,
                    content_hash,
                ),
            )

        connection.execute(
            "UPDATE documents SET status = 'ready', updated_at = now() "
            "WHERE document_id = %s",
            (document_id,),
        )

    return document_id
