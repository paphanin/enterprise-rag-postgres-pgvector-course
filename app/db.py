"""Connection ownership, transaction-local isolation and index compatibility."""

from contextlib import contextmanager
from uuid import UUID

import psycopg
from pgvector.psycopg import register_vector
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.config import settings
from app.embeddings import E5_NAME, DemoEmbeddingProvider


# The table names are a closed application allowlist, never request parameters.
STORES = {
    DemoEmbeddingProvider.name: ("chunks", 3, {"algorithm": "demo-v1"}),
    E5_NAME: (
        "chunks_e5_v1",
        384,
        {
            "algorithm": "masked-mean-l2",
            "query": "query: ",
            "passage": "passage: ",
            "max_tokens": 512,
            "storage": "fp32",
        },
    ),
}


def _configure_connection(connection, role="rag_search") -> None:
    safe = connection.execute(
        """
        SELECT current_user = %s AND NOT rolsuper AND NOT rolbypassrls
          AND NOT rolcreatedb AND NOT rolcreaterole
          AND NOT has_schema_privilege('public', 'CREATE')
          AND NOT EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid)
        FROM pg_roles r WHERE rolname = current_user
        """,
        (role,),
    ).fetchone()
    if safe != (True,):
        raise PermissionError("Invalid course database role")
    register_vector(connection)


pool = ConnectionPool(
    conninfo=settings.database_url,
    min_size=settings.pool_min_size,
    max_size=settings.pool_max_size,
    max_waiting=32,
    timeout=1,
    kwargs={"autocommit": True, "connect_timeout": 3},
    configure=_configure_connection,
    open=False,
)


@contextmanager
def ingest_connection():
    if not settings.ingest_url:
        raise PermissionError("Seeding requires a separate ingestion identity")
    with psycopg.connect(settings.ingest_url, autocommit=True, connect_timeout=3) as conn:
        _configure_connection(conn, "rag_ingest")
        yield conn


def _compatible(connection, model: str) -> bool:
    store, dimensions, recipe = STORES[model]
    return connection.execute(
        """
        SELECT EXISTS (
          SELECT FROM embedding_indexes
          WHERE store = %s AND model = %s AND dimensions = %s AND recipe = %s
        ) AND (SELECT max(version) FROM course_migrations) = 5
        """,
        (store, model, dimensions, Jsonb(recipe)),
    ).fetchone()[0]


def ready(connection, model: str) -> bool:
    with connection.transaction():
        connection.execute("SET LOCAL statement_timeout = '350ms'")
        if model not in STORES or not _compatible(connection, model):
            return False
        store, dimensions, _ = STORES[model]
        return connection.execute(
            """
            SELECT count(*) = 2 AND bool_and(row_security_active(oid))
              AND bool_and(has_table_privilege(oid, 'SELECT'))
              AND EXISTS (
                SELECT FROM pg_attribute WHERE attrelid = to_regclass(%s)
                 AND attname = 'embedding' AND atttypid = 'vector'::regtype
                 AND atttypmod = %s
              )
            FROM pg_class WHERE oid IN (to_regclass('documents'), to_regclass(%s))
            """,
            (store, dimensions, store),
        ).fetchone()[0]


@contextmanager
def tenant_transaction(connection, tenant_id: UUID, model: str, timeout_ms: int):
    """Never use session-level tenant state, even on a one-connection pool."""
    if timeout_ms <= 0:
        raise TimeoutError("SQL budget expired")
    if model not in STORES:
        raise ValueError("Unknown embedding model")
    # A nested savepoint would leave SET LOCAL in effect on its outer transaction.
    if connection.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
        raise RuntimeError("Caller must supply an idle connection")
    with connection.transaction():
        connection.execute(
            """
            SELECT set_config('statement_timeout', %s, true),
                   set_config('app.tenant_id', %s, true)
            """,
            (f"{timeout_ms}ms", str(tenant_id)),
        )
        if not _compatible(connection, model):
            raise RuntimeError("Incompatible embedding index or schema")
        yield STORES[model][0]
