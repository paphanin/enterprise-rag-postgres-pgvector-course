from dataclasses import dataclass, field
import json
import os
from urllib.parse import urlsplit
from uuid import UUID


def number(key, default):
    return int(os.getenv(key, str(default)))


def tokens():
    return {k: UUID(v) for k, v in json.loads(os.getenv("TENANT_TOKENS", "{}")).items()}


@dataclass(frozen=True)
class Settings:
    mode: str = os.getenv("APP_MODE", "teaching")
    database_url: str = field(default=os.getenv(
        "DATABASE_URL", "postgresql://rag_search:local_search_only@localhost:5432/rag"
    ), repr=False)
    ingest_url: str = field(default=os.getenv("INGEST_URL", ""), repr=False)
    tenant_tokens: dict = field(default_factory=tokens, repr=False)
    metrics_token: str = field(default=os.getenv("METRICS_TOKEN", ""), repr=False)
    pool_min_size: int = number("DB_POOL_MIN_SIZE", 2)
    pool_max_size: int = number("DB_POOL_MAX_SIZE", 10)
    statement_timeout_ms: int = number("DB_STATEMENT_TIMEOUT_MS", 1500)
    pool_timeout_ms: int = number("POOL_TIMEOUT_MS", 400)
    embedding_timeout_ms: int = number("EMBEDDING_TIMEOUT_MS", 1800)
    request_timeout_ms: int = number("REQUEST_TIMEOUT_MS", 4000)
    provider: str = os.getenv("EMBEDDING_PROVIDER", "demo")
    device: str = os.getenv("EMBEDDING_DEVICE", "cpu")
    precision: str = os.getenv("EMBEDDING_PRECISION", "fp32")
    threads: int = number("ENCODER_THREADS", 4)
    batch: int = number("QUERY_BATCH", 1)
    capacity: int = number("MAX_INFLIGHT", 24)
    test_delay: int = number("TEST_EMBEDDING_DELAY_MS", 0)
    diagnostics: bool = os.getenv("BENCH_TIMINGS") == "1"

    generator: bool = os.getenv("GENERATOR_ENABLED") == "1"
    reranker: str = os.getenv("RERANKER", "off")
    candidate_depth: int = number("CANDIDATE_DEPTH", 0)
    pair_batch: int = number("RERANK_BATCH", 8)
    fallback: bool = os.getenv("RERANK_FALLBACK") == "1"
    test_rank_failure: bool = os.getenv("TEST_RERANK_FAILURE") == "1"

    def __post_init__(self):
        if self.generator and self.mode != "deployed":
            raise ValueError("Generation requires authenticated deployed mode")
        if (self.reranker not in ("off", "bge") or self.pair_batch not in (1, 8)
                or self.candidate_depth not in (0, 10, 20)
                or self.reranker == "bge" and (not self.candidate_depth or self.provider != "e5")
                or self.test_rank_failure and (self.mode != "teaching" or not self.diagnostics)):
            raise ValueError("Invalid reranking configuration")
        if (self.mode not in ("teaching", "deployed") or
                self.provider not in ("demo", "e5") or
                self.device not in ("cpu", "cuda") or
                self.precision not in ("fp32", "bf16") or
                self.device == "cpu" and (self.precision != "fp32" or self.batch != 1) or
                self.provider == "demo" and self.device != "cpu" or
                self.batch not in (1, 5) or self.threads < 1 or
                not 1 <= self.pool_min_size <= self.pool_max_size or
                min(self.capacity, self.pool_timeout_ms, self.embedding_timeout_ms,
                    self.statement_timeout_ms, self.request_timeout_ms - 50) <= 0):
            raise ValueError("Invalid server or embedding configuration")
        if self.mode == "deployed":
            secrets = [*self.tenant_tokens, self.metrics_token, urlsplit(self.database_url).password or ""]
            if (not self.tenant_tokens or len(set(secrets)) != len(secrets)
                    or any(len(s) < 32 or s.lower().startswith(("example", "local_", "change"))
                           for s in secrets)
                    or self.test_delay or self.diagnostics or self.ingest_url):
                raise ValueError("Deployment needs private credentials, tenant mapping and read-only API")


settings = Settings()
