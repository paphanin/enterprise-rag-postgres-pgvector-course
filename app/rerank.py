"""Rerank a frozen, authorized first-stage pool. No model imports in the course."""

from concurrent.futures import CancelledError, Future
from copy import deepcopy
from dataclasses import dataclass, field
from math import isfinite
import os
from queue import Empty, Queue
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic
from typing import Protocol

from app.dispatch import Busy


BGE_REV = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
BGE_NAME = f"BAAI/bge-reranker-v2-m3@{BGE_REV}"
MAX_PAIR_TOKENS = 512


class QueryTooLong(ValueError):
    """No passage token fits if the entire query is retained."""


class TransientError(Exception):
    """The only scoring failure eligible for explicit fallback."""


@dataclass(frozen=True)
class Candidate:
    document_id: str
    chunk_id: str
    content: str


class Scorer(Protocol):
    def score(self, query: str, pairs: tuple[Candidate, ...]) -> tuple[list[tuple[str, float]], int]:
        """Return chunk-keyed raw logits plus the number of truncated passages."""
        ...


class FakeScorer:
    """Exact substring match for deterministic, dependency-free wiring tests."""

    def score(self, query, pairs):
        return [(p.chunk_id, float(query.casefold() in p.content.casefold())) for p in pairs], 0


def _prepare_inputs(tokenizer, query, pairs):
    # Inspect sequence boundaries before padding. Keep the complete query and
    # closing special tokens, shortening only the tail of the second sequence.
    raw = tokenizer([query] * len(pairs), [p.content for p in pairs], truncation=False,
                    padding=False, verbose=False)
    truncated = 0
    for i, ids in enumerate(raw["input_ids"]):
        overflow = len(ids) - MAX_PAIR_TOKENS
        if overflow <= 0:
            continue
        passage = [j for j, seq in enumerate(raw.sequence_ids(i)) if seq == 1]
        if len(passage) <= overflow:
            raise QueryTooLong
        end = passage[-1] + 1
        for column in raw.values():
            column[i] = column[i][:end - overflow] + column[i][end:]
        truncated += 1
    return tokenizer.pad(raw, padding=True, return_tensors="pt", verbose=False), truncated


class BGE:
    """One warmed, local Apache-2.0 BGE cross-encoder on the requested GPU."""

    name = BGE_NAME

    def __init__(self):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.torch = torch
        if (torch.cuda.device_count() != 1 or "RTX 5090" not in torch.cuda.get_device_name(0)
                or not torch.cuda.is_bf16_supported()):
            raise RuntimeError("BGE requires a single visible BF16-capable RTX 5090")
        path = os.path.join(os.getenv("MODEL_CACHE", "/models"), BGE_REV)
        start = monotonic()
        self.tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, use_fast=True)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            path, local_files_only=True, use_safetensors=True, dtype=torch.bfloat16,
            attn_implementation="sdpa",
        ).to("cuda:0").eval()
        if (not self.tokenizer.is_fast or self.model.config.num_labels != 1 or
                any(p.device != torch.device("cuda:0") or p.dtype != torch.bfloat16
                    for p in self.model.parameters())):
            raise RuntimeError("Invalid BGE tokenizer, classification head or device")
        self.load_s = monotonic() - start
        warm = (Candidate("one", "a", "Return overdue library books at the library desk."),
                Candidate("two", "b", "Bring an umbrella if rain is expected."))
        scores, _ = self.score("Where can I return library books?", warm)
        torch.cuda.synchronize()
        if not all(isfinite(v) for _, v in scores) or scores[0][1] <= scores[1][1]:
            raise RuntimeError("BGE known retrieval failed")
        self.diagnostic = {
            "model": self.name, "tokenizer": type(self.tokenizer).__name__, "precision": "bf16",
            "device": torch.cuda.get_device_name(0), "attention": "sdpa", "load_s": self.load_s,
            "max_pair_tokens": MAX_PAIR_TOKENS, "known_retrieval": True, **self.memory(),
        }

    def memory(self):
        return {"peak_allocated": self.torch.cuda.max_memory_allocated(),
                "peak_reserved": self.torch.cuda.max_memory_reserved()}

    def score(self, query, pairs):
        if not 1 <= len(pairs) <= 8:
            raise ValueError("Invalid pair batch")
        inputs, truncated = _prepare_inputs(self.tokenizer, query, pairs)
        with self.torch.inference_mode():
            try:
                inputs = inputs.to("cuda:0")
                if any(v.device.type != "cuda" for v in inputs.values()):
                    raise RuntimeError("BGE input device mismatch")
                logits = self.model(**inputs).logits
                if logits.shape != (len(pairs), 1) or logits.device.type != "cuda":
                    raise RuntimeError("Unexpected BGE output")
                values = logits[:, 0].float().cpu().tolist()
            except self.torch.cuda.OutOfMemoryError as error:
                raise TransientError("BGE capacity exhausted") from error
        return [(p.chunk_id, value) for p, value in zip(pairs, values, strict=True)], truncated


def _number(value):
    return type(value) in (float, int) and isfinite(value)


def _freeze(rows):
    # SQL already chooses the best eligible chunk per document. Recheck the
    # contract for offline replays and keep original rank as the final tie break.
    if len(rows) > 20 or len({r.get("tenant_id") for r in rows}) > 1:
        raise ValueError("Invalid candidate pool")
    documents, chunks = {}, {}
    for row in rows:
        if (not all(isinstance(row.get(k), str) and row[k] for k in
                    ("document_id", "chunk_id", "content")) or not _number(row.get("score"))):
            raise ValueError("Malformed first-stage row")
        doc, chunk = row["document_id"], row["chunk_id"]
        if chunks.setdefault(chunk, row) != row:
            raise ValueError("Inconsistent chunk identity")
        best = documents.get(doc)
        if best is None or (-row["score"], chunk) < (-best["score"], best["chunk_id"]):
            documents[doc] = row
    return tuple(deepcopy(r) for r in documents.values())


def _timings():
    return {"rerank_queue": 0.0, "rerank_compute": 0.0, "rerank_truncations": 0, "fallback": 0}


def _check(deadline, cancelled=None):
    if cancelled is not None and cancelled.is_set():
        raise CancelledError
    if monotonic() >= deadline:
        raise TimeoutError


class NoOp:
    def rank(self, query, rows, limit, deadline):
        _check(deadline)
        return rows[:limit], _timings()

    def close(self):
        pass


def _score(scorer, query, frozen, limit, batch_size, timings, deadline, cancelled):
    if batch_size not in (1, 8) or not 1 <= limit <= 20:
        raise ValueError("Invalid reranker batch or limit")
    scores = {}
    for offset in range(0, len(frozen), batch_size):
        _check(deadline, cancelled)
        pairs = tuple(Candidate(r["document_id"], r["chunk_id"], r["content"])
                      for r in frozen[offset:offset + batch_size])
        outputs, truncated = scorer.score(query, pairs)
        if type(truncated) is not int or not 0 <= truncated <= len(pairs):
            raise ValueError("Invalid truncation count")
        timings["rerank_truncations"] += truncated
        missing = {p.chunk_id for p in pairs}
        for key, value in outputs:
            if key not in missing or not _number(value):
                raise ValueError("Invalid score or mismatched chunk ID")
            missing.remove(key)
            scores[key] = float(value)
        if missing:
            raise ValueError("Incomplete pair scores")
    _check(deadline, cancelled)
    ordered = sorted(frozen, key=lambda r: -scores[r["chunk_id"]])
    return [dict(row, reranker_score=scores[row["chunk_id"]]) for row in ordered[:limit]]


def rank_rows(scorer: Scorer, query, rows, limit=5, batch_size=8):
    """Synchronous offline replay. No automatic fallback, retries or shared cache."""
    timings = _timings()
    frozen = _freeze(rows)
    start = monotonic()
    result = _score(scorer, query, frozen, limit, batch_size, timings, float("inf"), None)
    timings["rerank_compute"] = (monotonic() - start) * 1000
    return result, timings


@dataclass
class _Job:
    query: str
    rows: tuple
    limit: int
    queued: float
    dispatch_by: float
    finish_by: float
    started: Event = field(default_factory=Event)
    cancelled: Event = field(default_factory=Event)
    result: Future = field(default_factory=Future)


class Reranker:
    """A single GPU owner. Admission counts both queued and executing work."""

    def __init__(self, scorer: Scorer, batch_size=8, capacity=16, wait_ms=250,
                 timeout_ms=1200, allow_fallback=False):
        if batch_size not in (1, 8) or min(capacity, wait_ms, timeout_ms) <= 0:
            raise ValueError("Invalid reranker limits")
        self.scorer, self.batch_size = scorer, batch_size
        self.wait_s, self.timeout_s = wait_ms / 1000, timeout_ms / 1000
        self.allow_fallback = allow_fallback
        self.slots = BoundedSemaphore(capacity)
        self.queue = Queue(maxsize=capacity)
        self.stop = Event()
        self.lock = Lock()
        self.worker = Thread(target=self._run, name="reranker", daemon=True)
        self.worker.start()

    def rank(self, query, rows, limit, deadline, *, cancelled=None):
        _check(deadline, cancelled)
        frozen = _freeze(rows)
        if not frozen:
            return [], _timings()
        now = monotonic()
        finish = min(deadline, now + self.timeout_s)
        job = _Job(query, frozen, limit, now, min(finish, now + self.wait_s), finish)
        if cancelled is not None:
            job.cancelled = cancelled
        with self.lock:
            if self.stop.is_set() or not self.slots.acquire(blocking=False):
                raise Busy
            self.queue.put_nowait(job)
        try:
            if not job.started.wait(max(0.0, job.dispatch_by - monotonic())):
                raise TimeoutError
            result = job.result.result(timeout=max(0.0, finish - monotonic()))
            _check(finish, cancelled)
            return result
        except TimeoutError:
            # A running forward cannot be preempted safely. The worker retains
            # its slot and skips any remaining batches for this request.
            job.cancelled.set()
            raise

    def _execute(self, job):
        start = monotonic()
        _check(job.dispatch_by, job.cancelled)
        timings = _timings()
        timings["rerank_queue"] = (start - job.queued) * 1000
        try:
            rows = _score(self.scorer, job.query, job.rows, job.limit, self.batch_size,
                          timings, job.finish_by, job.cancelled)
        except TransientError:
            _check(job.finish_by, job.cancelled)
            if not self.allow_fallback:
                raise
            rows = list(job.rows[:job.limit])
            timings["fallback"] = 1
        timings["rerank_compute"] = (monotonic() - start) * 1000
        return rows, timings

    def _run(self):
        while not self.stop.is_set() or not self.queue.empty():
            try:
                job = self.queue.get(timeout=.05)
            except Empty:
                continue
            job.started.set()
            try:
                if self.stop.is_set():
                    raise CancelledError
                result = self._execute(job)
            except Exception as exc:
                self.slots.release()
                job.result.set_exception(exc)
            else:
                self.slots.release()
                job.result.set_result(result)
            finally:
                self.queue.task_done()
                del job

    def close(self):
        with self.lock:
            self.stop.set()
        self.worker.join(timeout=5)
