"""Direct PostgreSQL tests. Run only in a disposable course database."""

import os
import unittest
from uuid import UUID, uuid5

if not (os.getenv("DATABASE_URL") and os.getenv("INGEST_URL")):
    raise unittest.SkipTest("Disposable integration stack required")

import psycopg
from psycopg_pool import ConnectionPool

from app.config import settings
from app.db import _configure_connection, ingest_connection, ready, tenant_transaction
from app.embeddings import DemoEmbeddingProvider, E5_NAME
from app.ingestion import ChunkInput, PreparedDocument, publish
from app.retrieval import retrieve

DEMO = DemoEmbeddingProvider()
A, B, C = [UUID(f"00000000-0000-0000-0000-0000000000{i}") for i in (91, 92, 93)]
MARKERS = {A: "ORCHID91", B: "EMBER92"}


def station(tenant):
    return PreparedDocument(
        "demo://station", "Station access",
        [ChunkInput(f"Station login {MARKERS[tenant]}", {"topic": "login"})],
        [DEMO.embed("login")],
    )


def search(conn, tenant, mode="hybrid", model=DEMO.name, vector=None):
    return retrieve(
        conn, tenant_id=tenant, query="login", mode=mode, model=model,
        vector=vector if vector is not None else DEMO.embed("login"),
    )


class TestStorage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool = ConnectionPool(
            settings.database_url, min_size=1, max_size=1, open=False, timeout=4,
            kwargs={"autocommit": True, "connect_timeout": 3}, configure=_configure_connection,
        )
        cls.pool.open()
        cls.addClassCleanup(cls.pool.close)
        cls.ids = {}
        with ingest_connection() as conn:
            for tenant in MARKERS:
                cls.ids[tenant], = publish(
                    conn, tenant_id=tenant, model=DEMO.name, documents=[station(tenant)]
                )

    def test_runtime_permissions_and_schema(self):
        with self.pool.connection() as conn:
            self.assertTrue(ready(conn, DEMO.name))
            self.assertTrue(ready(conn, E5_NAME))
            self.assertFalse(ready(conn, E5_NAME + "-changed"))
            attrs = conn.execute("""
                SELECT current_user, rolsuper, rolbypassrls, rolcreaterole,
                  has_schema_privilege('public','CREATE'),
                  has_table_privilege('documents', 'INSERT, UPDATE, DELETE, TRUNCATE'),
                  has_table_privilege('chunks', 'INSERT, UPDATE, DELETE, TRUNCATE'),
                  has_table_privilege('chunks_e5_v1', 'INSERT, UPDATE, DELETE, TRUNCATE'),
                  has_table_privilege('embedding_indexes', 'INSERT, UPDATE, DELETE, TRUNCATE'),
                  EXISTS (SELECT FROM pg_namespace WHERE nspowner = r.oid)
                FROM pg_roles r WHERE rolname = current_user
            """).fetchone()
            self.assertEqual(attrs, ("rag_search",) + (False,) * 9)
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                with tenant_transaction(conn, A, DEMO.name, 500):
                    conn.execute("UPDATE documents SET status='failed'")

    def test_reused_connection_and_failed_transaction(self):
        pids = set()
        for tenant in (A, B, B, A) * 3:
            with self.pool.connection() as conn:
                pids.add(conn.info.backend_pid)
                self.assertEqual(conn.execute("SELECT * FROM documents").fetchall(), [])
                with tenant_transaction(conn, tenant, DEMO.name, 500):
                    # No application WHERE clauses.
                    self.assertEqual(
                        conn.execute("SELECT tenant_id, title FROM documents").fetchall(),
                        [(tenant, "Station access")],
                    )
                    rows = conn.execute("SELECT tenant_id, content FROM chunks").fetchall()
                    self.assertEqual(rows, [(tenant, f"Station login {MARKERS[tenant]}")])
                with self.assertRaises(psycopg.errors.DivisionByZero):
                    with tenant_transaction(conn, tenant, DEMO.name, 500):
                        conn.execute("SELECT 1/0")
                self.assertEqual(conn.execute("SELECT * FROM chunks").fetchall(), [])
                self.assertEqual(search(conn, tenant)[0]["document_id"], str(self.ids[tenant]))
        self.assertEqual(len(pids), 1)
        self.assertEqual(self.pool.get_stats()["pool_available"], 1)

    def test_ingester_cannot_cross_tenants_or_reparent(self):
        with ingest_connection() as conn:
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                with tenant_transaction(conn, A, DEMO.name, 500):
                    conn.execute("""
                        INSERT INTO documents VALUES
                        (gen_random_uuid(), %s, 'unauthorized', 'station', 1, 'ready', 'x')
                    """, (B,))
            with self.assertRaises(psycopg.errors.ForeignKeyViolation):
                with tenant_transaction(conn, A, DEMO.name, 500):
                    conn.execute("""
                        INSERT INTO chunks (tenant_id, chunk_id, document_id, chunk_index,
                            content, embedding, embedding_model, content_hash)
                        VALUES (%s,gen_random_uuid(),%s,99,'orphan','[1,0,0]',%s,'abc')
                    """, (A, self.ids[B], DEMO.name))
            with tenant_transaction(conn, A, DEMO.name, 500):
                self.assertEqual(conn.execute("SELECT count(*) FROM documents").fetchone(), (1,))

    def test_replay_conflict_and_mid_write_rollback(self):
        with ingest_connection() as conn:
            doc = station(A)
            self.assertEqual(
                publish(conn, tenant_id=A, model=DEMO.name, documents=[doc]), [self.ids[A]]
            )
            conflict = PreparedDocument(doc.source_uri, "Changed", doc.chunks, doc.vectors)
            with self.assertRaises(ValueError):
                publish(conn, tenant_id=A, model=DEMO.name, documents=[conflict])
            invalid = PreparedDocument("demo://rollback", "Duplicate", doc.chunks * 2, doc.vectors * 2)
            with self.assertRaises(psycopg.errors.UniqueViolation):
                publish(conn, tenant_id=A, model=DEMO.name, documents=[invalid])
            with tenant_transaction(conn, A, DEMO.name, 500):
                self.assertEqual(conn.execute("SELECT document_id FROM documents").fetchall(),
                                 [(self.ids[A],)])
                self.assertEqual(conn.execute("SELECT count(*) FROM chunks").fetchone(), (1,))

    def test_filter_before_cutoff_and_document_deduplication(self):
        # More than a full candidate pool of matching but unpublished chunks.
        pending = uuid5(C, "pending")
        valid = PreparedDocument(
            "demo://guide", "Guide",
            [ChunkInput("Station login", {}), ChunkInput("Other login", {})],
            [DEMO.embed("login")] * 2,
        )
        with ingest_connection() as conn:
            doc, = publish(conn, tenant_id=C, model=DEMO.name, documents=[valid])
            with tenant_transaction(conn, C, DEMO.name, 1000):
                conn.execute("""
                    INSERT INTO documents VALUES
                    (%s, %s, 'pending', 'Unavailable', 1, 'ingesting', 'x')
                    ON CONFLICT DO NOTHING
                """, (pending, C))
                conn.execute("""
                    INSERT INTO chunks (tenant_id, chunk_id, document_id, chunk_index,
                        content, embedding, embedding_model, content_hash)
                    SELECT %s, gen_random_uuid(), %s, i, 'login login login ' || i,
                        '[1,0,0]'::vector, %s, i::text FROM generate_series(1,45) i
                    ON CONFLICT DO NOTHING
                """, (C, pending, DEMO.name))
        with self.pool.connection() as conn:
            for mode in ("keyword", "vector", "hybrid"):
                results = search(conn, C, mode)
                self.assertEqual([r["document_id"] for r in results], [str(doc)])
                self.assertEqual(results, search(conn, C, mode))
            self.assertEqual(search(conn, UUID(int=0)), [])

    def test_versioned_store_and_dimensions(self):
        # Wiring only. Mock vectors make no quality claims.
        v = [1.0] + [0.0] * 383
        with ingest_connection() as conn:
            doc = station(A)
            self.assertEqual(
                publish(conn, tenant_id=A, model=E5_NAME, documents=[
                    PreparedDocument(doc.source_uri, doc.title, doc.chunks, [v])
                ]),
                [self.ids[A]],
            )
        with self.pool.connection() as conn:
            self.assertEqual(search(conn, B, model=E5_NAME, vector=v), [])
            self.assertEqual(search(conn, A, model=E5_NAME, vector=v)[0]["document_id"],
                             str(self.ids[A]))
            with self.assertRaises(ValueError):
                search(conn, A, model=E5_NAME + "-changed", vector=v)
            with self.assertRaises(psycopg.DataError):
                search(conn, A, model=E5_NAME)
            self.assertEqual(len(search(conn, A)), 1)
