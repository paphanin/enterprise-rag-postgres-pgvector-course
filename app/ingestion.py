"""Embed before acquiring a connection. Publish complete versions atomically."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID, uuid5

from psycopg import sql
from psycopg.types.json import Jsonb

from app.config import settings
from app.db import tenant_transaction
from app.embeddings import EmbeddingProvider


@dataclass(frozen=True)
class ChunkInput:
    content: str
    metadata: dict


@dataclass(frozen=True)
class PreparedDocument:
    source_uri: str
    title: str
    chunks: list[ChunkInput]
    vectors: list
    version: int = 1
    document_id: UUID | None = None


def prepare(
    provider: EmbeddingProvider, *, source_uri: str, title: str, chunks: list[ChunkInput],
    version: int = 1,
) -> PreparedDocument:
    vectors = []
    for start in range(0, len(chunks), 32):
        vectors.extend(provider.passages([chunk.content for chunk in chunks[start:start + 32]]))
    return PreparedDocument(source_uri, title, chunks, vectors, version)


def publish(connection, *, tenant_id: UUID, model: str, documents: list[PreparedDocument]) -> list[UUID]:
    """One atomic batch. Replays must agree with immutable source versions."""
    if not documents:
        return []
    headers = []
    for doc in documents:
        if not doc.chunks or len(doc.chunks) != len(doc.vectors):
            raise ValueError("Expected one embedding per chunk")
        checksum = sha256("\n".join(c.content for c in doc.chunks).encode()).hexdigest()
        proposed_id = doc.document_id or uuid5(tenant_id, f"{doc.source_uri}\n{doc.version}")
        headers.append((proposed_id, tenant_id, doc.source_uri, doc.title, doc.version, checksum))
    keys = [(d.source_uri, d.version) for d in documents]
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate source version in batch")

    with tenant_transaction(connection, tenant_id, model, settings.statement_timeout_ms) as store:
        with connection.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO documents (
                  document_id, tenant_id, source_uri, title, version, status, checksum
                ) VALUES (%s, %s, %s, %s, %s, 'ingesting', %s)
                ON CONFLICT (tenant_id, source_uri, version) DO NOTHING
                """,
                headers,
            )
            # A pre-upgrade document may have a random UUID. Reuse it.
            rows = cur.execute(
                """
                SELECT source_uri, version, document_id, title, checksum, status
                FROM documents
                WHERE tenant_id = %s AND source_uri = ANY(%s)
                ORDER BY document_id FOR UPDATE
                """,
                (tenant_id, [d.source_uri for d in documents]),
            ).fetchall()
            existing = {(uri, version): fields for uri, version, *fields in rows}
            ids, chunks, expected = [], [], {}
            for doc, key, header in zip(documents, keys, headers, strict=True):
                document_id, title, checksum, status = existing[key]
                if (title != doc.title or checksum != header[-1] or status == "failed"
                        or doc.document_id and doc.document_id != document_id):
                    raise ValueError("Source version conflict. Use a new version")
                ids.append(document_id)
                for i, (chunk, vector) in enumerate(zip(doc.chunks, doc.vectors, strict=True)):
                    digest = sha256(chunk.content.encode()).hexdigest()
                    expected[document_id, i] = (digest, chunk.metadata)
                    chunks.append((
                        tenant_id, uuid5(document_id, f"{i}/{digest}"), document_id, i,
                        chunk.content, Jsonb(chunk.metadata), vector, model, digest,
                    ))

            table = sql.Identifier(store)
            cur.executemany(
                sql.SQL("""
                    INSERT INTO {} (
                      tenant_id, chunk_id, document_id, chunk_index, content,
                      metadata, embedding, embedding_model, content_hash
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s::vector, %s, %s)
                    ON CONFLICT (document_id, chunk_index) DO NOTHING
                """).format(table),
                chunks,
            )
            rows = cur.execute(
                sql.SQL("""
                    SELECT document_id, chunk_index, content_hash, metadata FROM {}
                    WHERE document_id = ANY(%s)
                """).format(table),
                (ids,),
            ).fetchall()
            if {(doc, i): (digest, meta) for doc, i, digest, meta in rows} != expected:
                raise ValueError("Chunk version conflict. Use a new version")
            cur.execute(
                """
                UPDATE documents SET status = 'ready', updated_at = now()
                WHERE document_id = ANY(%s) AND status = 'ingesting'
                """,
                (ids,),
            )
    return ids


def ingest_document(
    connection, embedding_provider: EmbeddingProvider, *, tenant_id: UUID, source_uri: str,
    title: str, version: int, chunks: list[ChunkInput],
) -> UUID:
    """Backwards-compatible teaching helper. No write transaction during encoding."""
    doc = prepare(
        embedding_provider, source_uri=source_uri, title=title, version=version, chunks=chunks
    )
    return publish(
        connection, tenant_id=tenant_id, model=embedding_provider.name, documents=[doc]
    )[0]
