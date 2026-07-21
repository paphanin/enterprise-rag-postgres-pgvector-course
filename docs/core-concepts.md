# Core concepts

## 1. Why documents and chunks are separate

A document is a source-level entity: a PDF, policy page, manual, or ticket thread. A chunk is a smaller passage derived from that source for retrieval.

One document can produce many chunks. Storing both in one table would repeat the source URI, title, version, status, and checksum on every chunk. Separate tables reduce duplication and give each entity an appropriate lifecycle:

- Update document-level metadata once.
- Rebuild all chunks for a new document version.
- Cite the source document from any retrieved chunk.
- Delete or retain derived chunks according to the source's policy.

## 2. How their keys connect

`documents.document_id` is the document primary key. It uniquely identifies one document version.

`chunks.chunk_id` is the chunk primary key. It uniquely identifies one passage.

`chunks.document_id` is a foreign key referencing `documents.document_id`. PostgreSQL rejects a chunk if its document does not exist. `UNIQUE (document_id, chunk_index)` prevents two chunks from claiming the same position.

The workshop uses `ON DELETE CASCADE` because chunks are derived data. Production retention or audit requirements may call for a soft-delete workflow instead.

## 3. What rollback protects

Ingestion writes multiple related rows. Consider a manual that produces 100 chunks:

1. Begin a transaction.
2. Insert the document with status `ingesting`.
3. Insert all 100 chunks.
4. Change the document status to `ready`.
5. Commit.

If chunk 63 fails, the transaction exits without a commit and PostgreSQL rolls back the earlier inserts. Retrieval never sees a document containing only chunks 1–62.

Rollback protects database changes in the transaction. It does not undo an external embedding API call or delete an object previously uploaded to object storage. External side effects require idempotency keys, status records, or compensating actions.

## 4. How a vector is stored and compared

An embedding model converts text into an ordered list of numbers. The workshop stores three numbers to make the example self-contained:

```sql
embedding vector(3)
```

Production models commonly emit many more dimensions. Use the dimension required by the selected model.

The cosine-distance operator is `<=>`:

```sql
SELECT content, embedding <=> $1 AS distance
FROM chunks
ORDER BY embedding <=> $1
LIMIT 5;
```

A smaller cosine distance indicates a more similar vector direction.

## 5. Why pgvector does not create embeddings

pgvector is a PostgreSQL extension. It supplies vector types, distance operators, and approximate indexes. It is not an embedding model.

The application calls an embedding provider, receives numbers, and inserts them:

```python
vector = embedding_provider.embed(text)  # model creates numbers
connection.execute(
    "INSERT INTO chunks (content, embedding) VALUES (%s, %s)",
    (text, vector),                       # pgvector stores numbers
)
```

Document and query vectors must use compatible models and dimensions.

## 6. Why concurrent users need a connection pool

Each PostgreSQL connection consumes server resources. If 500 requests each open a new connection, traffic spikes can exhaust `max_connections` and increase memory or scheduling overhead.

A pool keeps a bounded set of reusable connections. Requests borrow one, run a short transaction, and return it. If the pool is busy, additional requests wait briefly or fail predictably instead of creating unlimited sessions.

The sample API uses `psycopg_pool.ConnectionPool`. Larger deployments may add PgBouncer between application replicas and PostgreSQL.
