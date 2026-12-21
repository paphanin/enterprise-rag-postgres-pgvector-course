# Enterprise RAG with PostgreSQL, pgvector, and Docker

A runnable educational project that explains how an enterprise retrieval-augmented generation (RAG) system stores documents, chunks, metadata, and vectors—and how it stays correct under failures and concurrent traffic.

![Course cover](assets/course-cover.png)

## What you will learn

- What Docker, PostgreSQL, and pgvector each do
- Why source documents and derived chunks belong in separate tables
- How primary and foreign keys connect one document to many chunks
- How a transaction and `ROLLBACK` prevent partial ingestion
- How vectors are stored and compared with cosine distance
- Why pgvector stores and searches embeddings but does not create them
- How hybrid keyword and vector retrieval works
- Why concurrent API requests need a bounded connection pool
- How tenant isolation, evaluation, monitoring, and recovery affect production RAG

## Architecture

```mermaid
flowchart LR
    A[Documents] --> B[Ingestion worker]
    B --> C[Embedding model]
    C --> D[(PostgreSQL + pgvector)]
    U[User question] --> E[Retrieval API]
    E --> C
    E --> D
    D --> E
    E --> F[Reranker / LLM]
```

The embedding model is deliberately outside PostgreSQL. pgvector receives numeric vectors created elsewhere, stores them, indexes them, and compares their distances.

## Repository map

```text
.
├── app/                    # API, demo embedding provider, ingestion, retrieval
├── db/init/                # Extensions, normalized schema, RLS, indexes
├── docs/                   # Course notes, production guidance, references
├── slides/                 # PowerPoint lesson and narration script
├── tests/                  # Dependency-light unit tests
├── compose.yaml            # Reproducible local environment
└── Dockerfile
```

## Quick start

Requirements: Docker with the Compose plugin.

```bash
cp .env.example .env
docker compose up --build -d
docker compose exec api python -m app.cli seed
docker compose exec api python -m app.cli search "How do I reset my password?"
```

Expected top result:

```text
Password reset policy
```

Open the interactive API documentation at <http://localhost:8000/docs>, or query it directly:

```bash
curl -s -X POST http://localhost:8000/search \
  -H 'content-type: application/json' \
  -d '{"tenant_id":"00000000-0000-0000-0000-000000000001","query":"How do I reset my password?","limit":3}'
```

Stop the services while retaining database data:

```bash
docker compose down
```

Delete the local database volume intentionally:

```bash
docker compose down -v
```

## The central data model

```mermaid
erDiagram
    DOCUMENTS ||--o{ CHUNKS : contains
    DOCUMENTS {
        uuid document_id PK
        uuid tenant_id
        text source_uri
        int version
        text status
    }
    CHUNKS {
        uuid chunk_id PK
        uuid document_id FK
        int chunk_index
        text content
        vector embedding
    }
```

`documents` stores facts about the source as a whole. `chunks` stores smaller passages that retrieval can rank. A foreign key prevents orphan chunks, and a transaction makes a complete document version visible atomically.

Read [Core concepts](docs/core-concepts.md) for worked explanations.

## Educational embedding provider

This repository ships with a small deterministic provider so the workshop runs without an external account. It returns three-dimensional vectors for three example topics. It is not a production embedding model and must not be used to evaluate semantic-search quality.

For production:

1. Select an embedding model.
2. Change `vector(3)` in the schema to that model's output dimension.
3. Implement the `EmbeddingProvider` protocol.
4. Use the same compatible model for document chunks and user queries.
5. Record the model name and migrate vectors deliberately when it changes.

## Production boundaries

The local Compose environment demonstrates behavior; it is not an HA database deployment. A production design normally adds:

- Managed PostgreSQL or a mature HA operator
- Private networking and TLS
- Secret management and restricted database roles
- An external connection pooler such as PgBouncer when appropriate
- Automated backups, point-in-time recovery, and restore drills
- Golden-set retrieval evaluation and tenant-isolation tests
- Monitoring for latency, connections, locks, replication, vacuum, and index health

See [Production checklist](docs/production-checklist.md).

## Testing

Install the CPU dependencies in a Python 3.12 virtual environment and run the tests.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

Validate Python syntax:

```bash
python -m compileall app tests
```

## Building and Benchmarking a Reliable Multilingual RAG System on a Single GPU

The [RTX 5090 results](reports/rtx5090/summary.md) link the three local checkpoints,
raw measurements, rejected configurations and unresolved grounding cases.

See the [benchmark runbook](docs/benchmark.md) for the exact model cache,
device preflight, measurement protocol, monitoring queries and teardown.
The [storage guide](docs/storage.md) covers upgrades from the original data volume.
Use the [private single-host demo](docs/operations.md) for authenticated search.
Hosting is optional and the [cost ledger](docs/costs.md) contains projections.

Run from the repository root with Python 3.12 and Docker Compose. In WSL with
Docker Desktop integration disabled, append `PYTHON=python.exe` to make calls.
For the smoke tests, point `PYTHON` at a Python 3.12 environment with
`requirements.txt` installed. The default course and CI need no model downloads.

| Command | Scope |
| --- | --- |
| `make test` or `make eval-fixture` | Unit checks or the synthetic evaluation fixture |
| `make smoke-phase1` or `make integration` | Fresh disposable DB, upgrade, CLI, HTTP, isolation, metrics and short C=5 smoke |
| `make recovery` | Also exercise outages, saturation, rollback and a fresh restore |
| `make preflight` | Host inventory |
| `make bench-phase1` | Full real CPU/GPU indexing, retrieval quality and paired HTTP runs. `make load` and `make eval-real` run this same complete experiment |
| `make smoke-phase2` | Test reranker ordering, deadlines, fallback, metrics and the course API without weights |
| `make bench-phase2 P1_RUN=<id>` | Verify and restore a sealed Phase 1 index. Run fixed-candidate and HTTP reranking comparisons |
| `make smoke-phase3` | Exercise streaming, citations, faults and the inference-free course |
| `make bench-phase3 P1_RUN=<id> P2_RUN=<id>` | Verify both precursors and run isolated scheduling, live RAG and delivery tests |
| `make bench-5090` | Run all phases in order. Supply a contiguous prefix of P1_RUN, P2_RUN, P3_RUN to verify and skip completed runs |
| `make demo-up` and `make demo-down` | Start or stop the private CPU teaching demo |

A benchmark requires a clean local commit. Its unique directory under
`reports/rtx5090/phase-1/` includes the source revision, input hashes, test results,
compressed per-request data, frozen index, quality tables, report and decision.
Only verified, passing selections can be used as baselines.

See [local generation](docs/generation.md) for the opt-in authenticated service,
protocol and exact resume commands. Rejected model outputs never receive success
credit. [Scoring and limitations](docs/grounding.md) explain why a valid citation
alone does not demonstrate factual support.

## Contributing

Issues and pull requests that improve correctness, accessibility, examples, or database safety are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first.

To create a public repository from this folder, follow [Publishing on GitHub](docs/publishing.md).

## License

Code and original educational material are released under the [MIT License](LICENSE).

## References

Claims and examples are grounded in primary documentation. See [References](docs/references.md).
