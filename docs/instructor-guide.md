# Instructor guide

Suggested duration: 18–25 minutes, plus optional hands-on exercises.

## Learning outcomes

By the end, learners should be able to:

1. Distinguish Docker, PostgreSQL, pgvector, and an embedding model.
2. Explain the document-to-chunk one-to-many relationship.
3. Describe what a transaction rollback protects.
4. Read a cosine-distance vector query.
5. Explain why application concurrency needs connection pooling.
6. Identify production controls missing from a local demo.

## Teaching sequence

1. Present slides 1–5 to establish architecture and ingestion.
2. Use slides 6–11 to introduce security, hybrid retrieval, indexing, and operations.
3. Slow down for slides 13–18; these satisfy the core database concepts.
4. Run the CLI seed and search commands.
5. Trigger the rollback exercise described below.

## Suggested exercises

### Exercise A: inspect the relationship

Query `documents` and `chunks`, then join them using `document_id`. Delete a disposable document and observe its derived chunks.

### Exercise B: observe rollback

Inside a transaction, insert a document and one valid chunk, then attempt an invalid chunk with a negative `chunk_index`. Confirm that none of the transaction's rows persist.

### Exercise C: compare retrieval

Run keyword-only, vector-only, and hybrid queries for the sample questions. Explain which method catches exact terms and which handles related language.

### Exercise D: reason about concurrency

Change `DB_POOL_MAX_SIZE` from 10 to 2. Send several slow requests in parallel and observe that the pool bounds database connections.

## Important caveats to state aloud

- The three-dimensional provider is an educational stub, not a semantic model.
- Docker Compose demonstrates reproducibility, not database high availability.
- RLS supplements authentication and authorization; it does not replace them.
- Rollback affects database writes in the transaction, not arbitrary external side effects.
