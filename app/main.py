from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI
from pydantic import BaseModel, Field

from app.db import pool
from app.embeddings import embedding_provider
from app.retrieval import retrieve


@asynccontextmanager
async def lifespan(_: FastAPI):
    pool.open()
    pool.wait()
    yield
    pool.close()


app = FastAPI(
    title="Enterprise RAG with PostgreSQL and pgvector",
    version="1.0.0",
    lifespan=lifespan,
)


class SearchRequest(BaseModel):
    tenant_id: UUID
    query: str = Field(min_length=1, max_length=2_000)
    limit: int = Field(default=5, ge=1, le=20)


@app.get("/health")
def health() -> dict:
    with pool.connection() as connection:
        connection.execute("SELECT 1")
    return {"status": "ok"}


@app.post("/search")
def search(request: SearchRequest) -> dict:
    with pool.connection() as connection:
        results = retrieve(
            connection,
            embedding_provider,
            tenant_id=request.tenant_id,
            query=request.query,
            limit=request.limit,
        )
    return {"query": request.query, "results": results}
