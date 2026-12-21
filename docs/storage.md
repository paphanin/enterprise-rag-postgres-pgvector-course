# PostgreSQL storage and recovery

Use a dedicated Compose project and database cluster. PostgreSQL roles are cluster-wide. The original course set `POSTGRES_USER=rag_app`, which makes that account the bootstrap superuser on the stock image. Keep the original bootstrap identity when upgrading an existing volume. Only the database and the one-shot migration service need its password.

| Connection | Purpose | Table access |
| --- | --- | --- |
| Bootstrap owner | Initialize, migrate, back up and restore | Administrative |
| `rag_search` | API and course CLI search | Read the two manifests, documents and chunk stores |
| `rag_ingest` | Private seeding or indexing process | Same reads, plus insert documents and chunks and update only document status and timestamp |

The two runtime logins have no superuser, role-creation, database-creation, or RLS-bypass privileges. They own no schema. The migration checks for conflicting role names and reinstalls grants after a restore. The migration service uses [psql password handling](https://www.postgresql.org/docs/17/sql-alterrole.html) to avoid putting plaintext passwords into SQL. Use different URL-safe random passwords per login. Keep credentials outside the repository and avoid printing rendered Compose configurations.

## Upgrade the teaching project

1. From the **existing** project, record its name, database image digest, API revision, database volume name and extension version. Keep the same project name and volume. Check for a healthy backup that can be restored independently. Pause writers and stop the old API. Use Bash for binary redirection in the following example.

```bash
docker compose ps
docker compose stop api
docker compose exec -T postgres sh -ec 'psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "TABLE pg_extension"'
umask 077
backup=$(mktemp "$HOME/rag-before-005.XXXXXXXX")
docker compose exec -T postgres sh -ec 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --no-owner --no-acl' > "$backup"
docker compose exec -T postgres pg_restore --list < "$backup"
```

2. Check out the release, keeping the original `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD`. Add `SEARCH_PASSWORD` and `INGEST_PASSWORD`. Remove any old `DATABASE_URL` override pointing to the bootstrap role. Confirm compatibility with the pinned PostgreSQL 17 and pgvector images before replacing a container. Never downgrade a newer installed extension. A customized vector model, different dimension, or a legacy row whose tenant disagrees with its parent needs a reviewed migration first.

3. Bring up PostgreSQL, apply the migration and verify the migration ledger. The one-shot service also runs during normal Compose startup. Version 5 records a SHA-256 digest of the migration file. Verify that it matches the checked-out migration.

```bash
docker compose up -d --wait postgres
docker compose run --rm --no-deps migrate
sha256sum db/migrations/005_stores.sql
docker compose exec -T postgres sh -ec 'psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "TABLE course_migrations" -c "TABLE embedding_indexes"'
docker compose up --build -d api
curl --fail --retry 15 --retry-connrefused --retry-delay 1 http://127.0.0.1:8000/readyz
docker compose exec -T api python -m app.cli seed
docker compose exec -T api python -m app.cli search "How do I reset my password?"
```

The original `001`–`004` scripts run on a new volume. The migration can also initialize a completely empty database. It serializes migrations using a transaction-scoped advisory lock. Version 5 adds composite tenant foreign keys, a separate E5 store and model constraints. It retains original document IDs and existing three-dimensional vectors. Repeating the migration verifies the digest, checks dimensions and forced row security, and refreshes login passwords and grants. A version or checksum mismatch stops the process. Add a new numbered migration for future changes and update the verification logic together with its compatibility tests.

## Index and access rules

`documents` identifies an immutable source version by tenant, URI and version. Replays compare title, content, chunk hashes and metadata. Publish the next version when content changes. Both stores can reference the same source version. E5 uses `chunks_e5_v1.embedding vector(384)` and the deterministic workshop provider uses `chunks.embedding vector(3)`. The `embedding_indexes` manifest records the recipe, model revision and dimensionality. Query and publication transactions reject incompatible manifests. Introduce a new store when changing the recipe, populate it from the source, validate it and switch readers explicitly. Keep the previous store through rollback testing.

API authentication supplies the trusted tenant in deployed mode. The application sets `app.tenant_id` transaction-locally, and [forced PostgreSQL row-level security](https://www.postgresql.org/docs/17/ddl-rowsecurity.html) applies the same tenant scope to reads and writes. An unset tenant sees no rows. The composite foreign key also prevents a chunk from claiming a parent in another tenant. The tenant setting is writable by a database client, so never give users these DB credentials or accept arbitrary SQL. The teaching API permits an explicit tenant switch and stays on loopback.

The API embeds each question before taking an idle connection from its bounded pool. The CLI prepares seed vectors before connecting for publication. A single write transaction covers inserting the headers, inserting chunks, verifying complete versions and marking them ready. The code never retries a write automatically. After a lost acknowledgement, inspect committed IDs and checksums before replaying the same immutable input. A transaction failure rolls back the local tenant and timeout settings before the connection is reused.

The measured query first materializes eligible, ready chunks. It ranks up to 40 candidates per arm, fuses reciprocal ranks with offset 60 and returns the best chunk per document with deterministic ID tie breaks. Exact cosine comparisons at this corpus size keep candidate selection repeatable. Both stores have HNSW cosine indexes available for separate approximate-recall tests. The English text search configuration provides a lexical baseline only.

## Recovery and image maintenance

- A failed migration rolls back its transaction. Correct the cause before restarting the API. Leave the old volume intact. An API-only rollback may reuse the migrated database when both revisions support its schema and restricted roles. Never restore an API that connects as bootstrap.
- For incompatible changes, stop writers, keep a final copy, restore the known-good backup into a fresh isolated project with the matching PostgreSQL and extension versions, reinstall grants, and verify row counts, checksums, readiness, isolation and authenticated search. Cut over only after those checks. Reconcile writes after the backup separately. [PostgreSQL's dump and restore guide](https://www.postgresql.org/docs/17/backup-dump.html) explains the scope of logical backups.
- For the private demo, use `python scripts/demo.py backup --file /private/path/course.dump` and `python scripts/demo.py restore-test --file /private/path/course.dump`. Use a new filename inside an existing private directory. The restore test creates its own project and removes only its temporary volume. Preserve the original backup and the installation credentials independently.
- To update pgvector, review release notes and available upgrade scripts. Pin the new tag and digest in the shared database image anchor in `compose.yaml`. Rehearse on a restored copy and, if required, apply an explicit [extension update](https://www.postgresql.org/docs/17/sql-alterextension.html) as the owner. Verify installed and default versions, query compatibility and recovery before changing the deployment. For a PostgreSQL major version change, follow the [cluster upgrade guide](https://www.postgresql.org/docs/17/upgrading.html) with separate data directories.
- Run `python tests/integration/stack.py --suite all` to exercise the unmodified original schema with a preexisting row, repeated migration, direct SQL isolation on a one-connection pool, HTTP tests, bounded failure recovery, cold restart, authenticated deployment, restore and failed-image rollback. This uses randomly named disposable projects. Do not point the storage fixtures at an existing user database.
