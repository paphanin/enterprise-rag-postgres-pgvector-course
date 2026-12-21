import hmac
import json
import random
import threading
from contextlib import asynccontextmanager
from time import monotonic, sleep
from uuid import UUID

import psycopg
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest
from psycopg_pool import PoolTimeout, TooManyRequests
from pydantic import BaseModel, ConfigDict, Field

from app import monitor
from app.answer import AnswerService, router
from app.config import settings
from app.db import pool, ready
from app.dispatch import Busy, EncoderQueue
from app.embeddings import create_provider
from app.retrieval import retrieve
from app.rerank import QueryTooLong, Reranker, TransientError


def build_ranker():
    if settings.reranker == "off":
        return None
    from app.rerank import BGE
    scorer = BGE()
    if settings.test_rank_failure:
        original = scorer.score

        def fail_once(query, pairs):
            scorer.score = original
            raise TransientError()

        scorer.score = fail_once
    return Reranker(scorer, batch_size=settings.pair_batch, allow_fallback=settings.fallback,
                    wait_ms=750, timeout_ms=2100)


@asynccontextmanager
async def lifespan(app: FastAPI):
    provider = create_provider()
    queue = EncoderQueue(provider, settings.capacity, settings.batch, settings.test_delay)
    app.state.encoder = queue
    app.state.ranker = build_ranker()
    app.state.answers = AnswerService(search_rows) if settings.generator else None
    pool.open(wait=False)
    try:
        yield
    finally:
        if app.state.answers:
            await app.state.answers.close()
        if app.state.ranker:
            app.state.ranker.close()
        queue.close()
        pool.close()


app = FastAPI(title="Enterprise RAG with PostgreSQL and pgvector", lifespan=lifespan,
              openapi_url="/openapi.json" if settings.mode == "teaching" else None)
app.add_middleware(monitor.Monitoring)
app.include_router(router)
peak = Gauge("rag_model_memory_bytes", "Process peak device memory", ["kind"])
admission = threading.BoundedSemaphore(settings.capacity)


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    tenant_id: UUID
    query: str = Field(min_length=1, max_length=2000)
    limit: int = Field(default=5, ge=1, le=20, strict=True)


@app.exception_handler(RequestValidationError)
async def invalid_input(request, exc):
    return JSONResponse({"detail": "invalid input"}, status_code=422)


def authorized(request, token):
    return bool(token) and hmac.compare_digest(
        request.headers.get("authorization", "").encode(), f"Bearer {token}".encode())


def tenant(request, requested):
    if settings.mode == "teaching":
        return requested
    for token, identity in settings.tenant_tokens.items():
        if authorized(request, token):
            if requested != identity:
                raise HTTPException(403, "tenant mismatch")
            return identity
    raise HTTPException(401, "authentication required")


@app.get("/livez")
async def live():
    return {"status": "ok"}


@app.get("/readyz")
@app.get("/health")
def health(request: Request):
    try:
        encoder = request.app.state.encoder
        with pool.connection(timeout=.25) as connection:
            if (encoder.worker.is_alive() and
                    (not request.app.state.ranker or request.app.state.ranker.worker.is_alive())
                    and ready(connection, encoder.provider.name)):
                return {"status": "ok"}
    except Exception:
        pass
    monitor.errors.labels("readiness", "unavailable").inc()
    raise HTTPException(503, "not ready")


@app.get("/metrics", include_in_schema=False)
def metrics(request: Request):
    if not authorized(request, settings.metrics_token):
        raise HTTPException(401, "authentication required")
    provider = request.app.state.encoder.provider
    for name, value in getattr(provider, "memory", dict)().items():
        peak.labels(name).set(value)
    stats = pool.get_stats()
    monitor.pool_used.set(stats["pool_size"] - stats["pool_available"])
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})


def remaining(deadline, budget_ms):
    allowance = min(budget_ms / 1000, deadline - monotonic())
    if allowance <= 0:
        raise TimeoutError
    return allowance


def read(tenant_id, query, limit, vector, model, deadline, timings):
    for attempt in range(2):
        start = monotonic()
        try:
            with pool.connection(timeout=remaining(deadline, settings.pool_timeout_ms)) as db:
                before_sql = monotonic()
                timings["pool"] = (before_sql - start) * 1000
                result = retrieve(db, tenant_id=tenant_id, query=query, vector=vector,
                                  model=model, limit=limit, timeout_ms=int(
                                      remaining(deadline, settings.statement_timeout_ms) * 1000))
                timings["sql"] = (monotonic() - before_sql) * 1000
                return result
        except (PoolTimeout, TooManyRequests, psycopg.errors.QueryCanceled):
            raise
        except psycopg.OperationalError as exc:
            # Only a broken transport or a server shutdown merits one read retry.
            if (attempt or deadline - monotonic() < .08 or
                    exc.sqlstate and not exc.sqlstate.startswith(("08", "57P0"))):
                raise
            monitor.errors.labels("sql", "retry").inc()
            timings["retry"] = 1
            sleep(random.uniform(.005, .025))


def failure(stage, code):
    reason = "timeout" if code == 504 else "unavailable"
    monitor.errors.labels(stage, reason).inc()
    return HTTPException(code, reason)


def search_rows(request, body, tenant_id, deadline):
    encoder = request.app.state.encoder
    stage = "embedding"
    try:
        cutoff = monotonic() + remaining(deadline, settings.embedding_timeout_ms)
        future = encoder.submit(body.query, cutoff)
        try:
            vector, timings = future.result(timeout=max(0, cutoff - monotonic()))
        except TimeoutError:
            future.cancel()
            raise
        monitor.truncated.inc(timings["truncations"] / timings["batch"])
        stage = "sql"
        depth = max(settings.candidate_depth, body.limit)
        rows = read(tenant_id, body.query, depth, vector, encoder.provider.name, deadline, timings)
        if request.url.path == "/answer":
            timings["candidates"] = [r["document_id"] for r in rows]
        # read() returns after both the transaction and pool lease have ended.
        ranker = request.app.state.ranker
        if ranker:
            stage = "reranking"
            rows, stats = ranker.rank(body.query, rows, body.limit, deadline)
            timings.update(stats)
            for key in ("rerank_queue", "rerank_compute"):
                monitor.stages.labels(key).observe(stats[key] / 1000)
            if stats["fallback"]:
                monitor.errors.labels(stage, "fallback").inc()
        else:
            rows = rows[:body.limit]
        remaining(deadline, 1000)
        return rows, timings
    except QueryTooLong:
        raise HTTPException(422, "query exceeds pair budget") from None
    except (PoolTimeout, TooManyRequests):
        raise failure("pool", 503) from None
    except (TimeoutError, psycopg.errors.QueryCanceled):
        raise failure(stage, 504) from None
    except Busy:
        raise failure("admission", 503) from None
    except Exception:
        raise failure(stage, 503) from None


@app.post("/search")
def search(request: Request, body: SearchRequest):
    tenant_id = tenant(request, body.tenant_id)
    if not admission.acquire(blocking=False):
        raise failure("admission", 503)
    try:
        deadline = request.scope["start"] + settings.request_timeout_ms / 1000
        rows, timings = search_rows(request, body, tenant_id, deadline - .05)
        start = monotonic()
        response = JSONResponse({"query": body.query, "results": rows})
        timings["serialization"] = (monotonic() - start) * 1000
        for name in ("tokenizer", "queue", "embedding", "pool", "sql", "serialization"):
            monitor.stages.labels(name).observe(timings[name] / 1000)
        if monotonic() >= deadline:
            raise failure("serialization", 504)
        if timings.get("fallback"):
            response.headers["X-Rerank-Fallback"] = "1"
        if settings.diagnostics:
            response.headers["X-Stage-Ms"] = json.dumps(
                {k: round(v, 4) for k, v in timings.items()}, separators=(",", ":"))
        return response
    finally:
        admission.release()
