# Production checklist

## Data and ingestion

- Version source documents and embedding models.
- Preserve document lineage, access-control metadata, and content hashes.
- Make ingestion idempotent and resumable.
- Use transactions so a document version becomes visible atomically.
- Record failed jobs and support deliberate retries.

## Retrieval

- Establish exact-search results as a recall baseline.
- Compare vector-only, keyword-only, and hybrid retrieval.
- Benchmark filtered recall@k and p95/p99 latency on representative data.
- Rerank a bounded candidate set when quality justifies the cost.
- Return stable document and chunk IDs for citations.

## Security

- Authenticate before retrieval and resolve tenant plus document permissions.
- Use row-level security as defense in depth.
- Use a restricted application role, parameterized SQL, and statement timeouts.
- Keep PostgreSQL on a private network and use TLS.
- Avoid logging raw sensitive content unless policy explicitly allows it.

## Reliability

- Bound database connections with an application pool and, when appropriate, PgBouncer.
- Monitor active connections, locks, I/O, index use, vacuum health, and replication lag.
- Automate backups and point-in-time recovery.
- Run restore drills; backup creation alone does not prove recoverability.
- Use controlled schema, embedding-model, and index migrations.

## Evaluation

- Maintain golden questions with expected documents and permission boundaries.
- Track recall@k, MRR or nDCG, latency percentiles, errors, and cost.
- Test for zero cross-tenant retrieval.
- Canary changes and keep a rollback plan.
