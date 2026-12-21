"""Authenticated retrieval and bounded local generation. The course can run without vLLM."""

import asyncio
import hmac
import json
from time import monotonic
from types import SimpleNamespace
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
import httpx
from prometheus_client import Counter
from pydantic import BaseModel, ConfigDict, Field

from app import monitor
from app.config import settings
from app.generation import BudgetExceeded, MAX_TOKENS, MODEL, load_tokenizer, pack, payload, validate
from app.rerank import QueryTooLong


router = APIRouter()
passage_truncations = Counter("rag_passage_truncations", "Passage cuts and drops during packing")
results = Counter("rag_answer_results", "Terminal answer outcomes", ["status"])


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    tenant_id: UUID
    question: str = Field(min_length=1, max_length=2000)
    stream: bool = Field(default=False, strict=True)


class ProtocolError(Exception):
    """An upstream stream failed validation."""


async def _events(chunks):
    """Decode only complete UTF-8 lines and join fragmented SSE data fields."""
    pending = b""
    fields = []
    size = 0
    async for chunk in chunks:
        size += len(chunk)
        if size > 256_000:
            raise ProtocolError
        pending += chunk
        while b"\n" in pending:
            line, pending = pending.split(b"\n", 1)
            line = line.removesuffix(b"\r")
            if line.startswith(b"data:"):
                fields.append(line[5:].lstrip(b" "))
            elif not line and fields:
                data = b"\n".join(fields).decode("utf-8")
                fields.clear()
                if data == "[DONE]":
                    return
                yield json.loads(data)
    # A closed socket without [DONE] is never a successful generation.
    raise ProtocolError


def _elapsed(start):
    return (monotonic() - start) * 1000


class AnswerService:
    def __init__(self, search_rows, *, tokenizer=None, transport=None, capacity=12,
                 waiting=4, queue_s=2, first_s=20, idle_s=10, overall_s=45):
        if min(capacity, queue_s, first_s, idle_s, overall_s) <= 0 or waiting < 0:
            raise ValueError("Invalid generation limits")
        self.search_rows = search_rows
        self.tokenizer = load_tokenizer() if tokenizer is None else tokenizer
        self.queue_s, self.first_s, self.idle_s, self.overall_s = queue_s, first_s, idle_s, overall_s
        self.admitted, self.limit = 0, capacity + waiting
        self.slots = asyncio.Semaphore(capacity)
        self.client = httpx.AsyncClient(
            base_url="http://generator:8000/v1/", trust_env=False, transport=transport,
            timeout=httpx.Timeout(None, connect=3, write=3, pool=queue_s),
            limits=httpx.Limits(max_connections=capacity),
        )

    async def close(self):
        await self.client.aclose()

    def _prepare(self, request, question, identity, start):
        # search_rows releases the connection before returning. No database
        # lease spans tokenization, generation admission or streaming.
        query = SimpleNamespace(query=question, limit=5)
        deadline = start + min(self.overall_s, settings.request_timeout_ms / 1000)
        rows, stats = self.search_rows(request, query, identity, deadline)
        retrieved = monotonic()
        packed = pack(self.tokenizer, question, rows)
        fallback = int(stats.get("fallback", 0))
        timings = dict(
            retrieval_ms=(retrieved - start) * 1000, pack_ms=_elapsed(retrieved),
            queue_ms=0.0, server_ttft_ms=None, generation_ttft_ms=None, inter_chunk_ms=[],
            truncations=packed.truncations, fallback=fallback,
            reranked=int("rerank_compute" in stats and not fallback),
            rerank_queue_ms=stats.get("rerank_queue", 0.0),
            rerank_compute_ms=stats.get("rerank_compute", 0.0),
            rerank_truncations=stats.get("rerank_truncations", 0),
        )
        return packed, timings, stats.get("candidates", packed.retrieved)

    async def _generate(self, packed, timings, start, delta):
        finish, usage, last = None, None, None
        text = []
        dispatch = monotonic()
        timings["generator_dispatch_ms"] = (dispatch - start) * 1000
        # Neither role metadata, empty deltas nor keepalives extend the deadline.
        async with asyncio.timeout(self.first_s) as clock:
            async with self.client.stream("POST", "completions", json=payload(packed.input_ids)) as response:
                response.raise_for_status()
                async for data in _events(response.aiter_bytes()):
                    if data.get("model") != MODEL or data.get("error") is not None:
                        raise ProtocolError
                    if data.get("usage") is not None:
                        if usage is not None:
                            raise ProtocolError
                        usage = data["usage"]
                    choices = data["choices"]
                    if not isinstance(choices, list):
                        raise ProtocolError
                    if not choices:
                        continue
                    if len(choices) != 1 or choices[0]["index"] != 0 or finish is not None:
                        raise ProtocolError
                    item = choices[0]
                    finish = item.get("finish_reason")
                    part = item.get("text", "")
                    if not isinstance(part, str):
                        raise ProtocolError
                    if part:
                        now = monotonic()
                        if last is None:
                            timings["server_ttft_ms"] = (now - start) * 1000
                            timings["generation_ttft_ms"] = (now - dispatch) * 1000
                        else:
                            timings["inter_chunk_ms"].append((now - last) * 1000)
                        last = now
                        clock.reschedule(asyncio.get_running_loop().time() + self.idle_s)
                        text.append(part)
                        await delta(part)
        if (finish not in ("stop", "length") or not isinstance(usage, dict)
                or usage.get("prompt_tokens") != len(packed.input_ids)
                or type(usage.get("completion_tokens")) is not int
                or not int(bool(text)) <= usage["completion_tokens"] <= MAX_TOKENS):
            raise ProtocolError
        counts = {key: usage[key] for key in ("prompt_tokens", "completion_tokens")}
        if "total_tokens" in usage and usage["total_tokens"] != sum(counts.values()):
            raise ProtocolError
        return validate("".join(text), packed.sources, finish), counts

    async def respond(self, request, body, identity, send):
        start = request.scope.get("start", monotonic())
        started = False

        async def event(name, data, more=False):
            message = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            wire = f"event: {name}\ndata: {message}\n\n".encode()
            await send({"type": "http.response.body", "body": wire, "more_body": more})

        async def delta(part):
            if body.stream:
                await event("delta", {"provisional": True, "text": part}, more=True)

        async def fail(code, reason):
            monitor.errors.labels("generation", reason).inc()
            results.labels("error").inc()
            record = {"code": code, "reason": reason}
            if started:
                await event("error", record)
            else:
                await JSONResponse(record, status_code=code)(request.scope, request.receive, send)

        # Check and increment on this event loop before the first suspension.
        if self.admitted >= self.limit:
            return await fail(503, "overload")
        self.admitted += 1
        prepare = asyncio.create_task(asyncio.to_thread(
            self._prepare, request, body.question, identity, start
        ))

        def release(task):
            self.admitted -= 1
            if not task.cancelled():
                task.exception()  # consume a late failure from an abandoned retrieval

        try:
            async with asyncio.timeout(self.overall_s - (monotonic() - start)):
                packed, timings, candidates = await asyncio.shield(prepare)
                passage_truncations.inc(packed.truncations)
                queued = monotonic()
                try:
                    async with asyncio.timeout(self.queue_s):
                        await self.slots.acquire()
                except TimeoutError:
                    return await fail(503, "queue_timeout")
                try:
                    timings["queue_ms"] = _elapsed(queued)
                    monitor.stages.labels("generation_queue").observe(timings["queue_ms"] / 1000)
                    if body.stream:
                        await send({"type": "http.response.start", "status": 200, "headers": [
                            (b"content-type", b"text/event-stream; charset=utf-8"),
                            (b"cache-control", b"no-store"), (b"x-accel-buffering", b"no"),
                        ]})
                        started = True
                    result, usage = await self._generate(packed, timings, start, delta)
                finally:
                    self.slots.release()
                timings["validation_ms"] = _elapsed(start)
                result.update(sources=packed.sources, retrieved=packed.retrieved, candidates=candidates,
                              usage=usage, timings=timings)
                results.labels(result["status"]).inc()
                if started:
                    await event("final", result)
                else:
                    await JSONResponse(result, headers={"cache-control": "no-store"})(
                        request.scope, request.receive, send)
        except asyncio.CancelledError:
            results.labels("cancelled").inc()
            raise
        except HTTPException as error:
            await fail(error.status_code, "retrieval_failed")
        except (BudgetExceeded, QueryTooLong):
            await fail(422, "input_budget")
        except (TimeoutError, httpx.TimeoutException):
            await fail(504, "timeout")
        except httpx.HTTPError:
            await fail(503, "generator_unavailable")
        except (ValueError, KeyError, TypeError, AttributeError, ProtocolError):
            await fail(502, "invalid_stream")
        finally:
            # A cancelled HTTP client cannot preempt synchronous retrieval.
            if prepare.done():
                release(prepare)
            else:
                prepare.add_done_callback(release)


class _AnswerResponse(Response):
    """Monitor disconnects during both buffered and streaming generation."""

    def __init__(self, service, request, body, identity):
        super().__init__()
        self.service, self.request, self.body, self.identity = service, request, body, identity

    async def __call__(self, scope, receive, send):
        task = asyncio.create_task(self.service.respond(self.request, self.body, self.identity, send))

        async def watch():
            while (await receive())["type"] != "http.disconnect":
                pass
            task.cancel()

        watcher = asyncio.create_task(watch())
        try:
            await task
        except asyncio.CancelledError:
            if not watcher.done():
                raise
        except OSError:
            # A send on an already closed downstream socket also tears down
            # the upstream HTTP stream through its async context manager.
            results.labels("cancelled").inc()
        finally:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)


@router.post("/answer")
async def answer(request: Request, body: Question):
    header = request.headers.get("authorization", "").encode()
    identity = next((tenant for token, tenant in settings.tenant_tokens.items() if token
                     and hmac.compare_digest(header, f"Bearer {token}".encode())), None)
    if identity is None:
        raise HTTPException(401, "authentication required")
    if identity != body.tenant_id:
        raise HTTPException(403, "tenant mismatch")
    service = getattr(request.app.state, "answers", None)
    if service is None:
        raise HTTPException(503, "generation disabled")
    return _AnswerResponse(service, request, body, identity)
