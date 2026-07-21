from psycopg_pool import ConnectionPool
from pgvector.psycopg import register_vector

from app.config import settings


def _configure_connection(connection) -> None:
    register_vector(connection)


pool = ConnectionPool(
    conninfo=settings.database_url,
    min_size=settings.pool_min_size,
    max_size=settings.pool_max_size,
    timeout=5,
    kwargs={"autocommit": True},
    configure=_configure_connection,
    open=False,
)
