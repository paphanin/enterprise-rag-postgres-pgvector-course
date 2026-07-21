from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql://rag_app:local_development_only@localhost:5432/rag",
    )
    pool_min_size: int = int(os.getenv("DB_POOL_MIN_SIZE", "2"))
    pool_max_size: int = int(os.getenv("DB_POOL_MAX_SIZE", "10"))
    statement_timeout_ms: int = int(os.getenv("DB_STATEMENT_TIMEOUT_MS", "1500"))


settings = Settings()
