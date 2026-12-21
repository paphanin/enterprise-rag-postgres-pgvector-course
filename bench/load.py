"""Loopback-only closed-loop HTTP driver, standard library on the load host."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
from http.client import HTTPConnection
import json
import math
import random
from threading import Barrier, Lock
from time import perf_counter
from urllib.parse import urlsplit

from bench.fixtures import TENANTS, cases, documents


def percentiles(values):
    data = sorted(values)
    if not data:
        return {}
    return {f"p{p}": data[math.ceil(len(data) * p / 100) - 1] for p in (50, 95, 99)}


def connect(url, timeout=6):
    target = urlsplit(url)
    if (target.scheme != "http" or target.hostname not in ("127.0.0.1", "::1")
            or target.username or target.password or target.path not in ("", "/")
            or target.query or target.fragment):
        raise ValueError("Only local loopback origins are permitted")
    return HTTPConnection(target.hostname, target.port, timeout=timeout)


class Search:
    def __init__(self, reranked=False):
        self.reranked = reranked
        self.queries = cases("dev")
        self.docs = {str(d.document_id): d for d in documents()}

    def __call__(self, client, i):
        case = self.queries[i]
        payload = json.dumps(dict(query=case.query, tenant_id=str(case.tenant_id), limit=5))
        client.request("POST", "/search", payload, {"Content-Type": "application/json"})
        response = client.getresponse()
        data = json.loads(response.read())
        if response.status != 200:
            return {"error": f"http_{response.status}"}
        rows = data["results"]
        if data.get("query") != case.query or len(rows) != 5 or len({r["document_id"] for r in rows}) != 5:
            return {"error": "shape"}
        for row in rows:
            doc = self.docs.get(row["document_id"])
            if (not doc or doc.tenant_id != case.tenant_id or doc.content != row["content"]
                    or doc.title != row["title"] or row["metadata"] != {"site": TENANTS.index(case.tenant_id)}):
                return {"error": "isolation"}
            if not math.isfinite(row["score"]) or not row["chunk_id"]:
                return {"error": "shape"}
        stats = json.loads(response.getheader("X-Stage-Ms"))
        if stats.get("fallback") or response.getheader("X-Rerank-Fallback"):
            return {"error": "fallback", "ms": stats}
        if self.reranked:
            scores = [r.get("reranker_score") for r in rows]
            if (not all(isinstance(v, (int, float)) and math.isfinite(v) for v in scores)
                    or scores != sorted(scores, reverse=True) or "rerank_compute" not in stats):
                return {"error": "invalid_reranking"}
        elif any("reranker_score" in row for row in rows):
            return {"error": "unexpected_reranking"}
        return {"ms": stats}


def exercise(url, request, concurrency, warmup, seconds, trace, seed=5090, timeout=6, observer=None):
    connect(url, timeout).close()
    if not 1 <= concurrency <= 128 or seconds <= 0 or warmup < 0:
        raise ValueError("Invalid load parameters")
    guard = Lock()
    active = peak = 0
    epochs = []

    def synchronize():
        epochs.append(perf_counter())

    barrier = Barrier(concurrency, action=synchronize, timeout=timeout + 30)

    def loop(n):
        nonlocal active, peak
        client = connect(url, timeout)
        rows = []
        try:
            for stage, duration in enumerate([warmup, seconds]):
                sequence = list(range(len(request.queries)))
                random.Random(seed + n + stage * 1000).shuffle(sequence)
                barrier.wait()
                epoch = epochs[stage]
                seq = 0
                while perf_counter() < epoch + duration:
                    index = sequence[seq % len(sequence)]
                    with guard:
                        if stage:
                            active += 1
                            peak = max(peak, active)
                    start = perf_counter()
                    try:
                        result = request(client, index)
                    except Exception as exc:
                        client.close()
                        result = {"error": "timeout" if isinstance(exc, TimeoutError) else type(exc).__name__}
                    end = perf_counter()
                    with guard:
                        if stage:
                            active -= 1
                    rows.append(dict(measured=bool(stage), client=n, seq=seq, case=index,
                                     t=round(start-epoch, 6), latency=round((end-start)*1000, 5), **result))
                    seq += 1
        finally:
            client.close()
        return rows

    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        rows = [r for batch in executor.map(loop, range(concurrency)) for r in batch]
    with gzip.open(trace, "xt", encoding="utf-8", compresslevel=3) as out:
        for row in rows:
            out.write(json.dumps(row, separators=(",", ":")) + "\n")
    measured = [r for r in rows if r["measured"]]
    valid = [r for r in measured if "error" not in r]
    elapsed = max(r["t"] + r["latency"]/1000 for r in measured)
    errors = Counter(r["error"] for r in measured if "error" in r)
    result = dict(concurrency=concurrency, max_inflight=peak, seed=seed, seconds=seconds,
                  warmup=warmup, warmup_errors=Counter(r["error"] for r in rows if not r["measured"] and "error" in r),
                  elapsed_s=elapsed, attempted=len(measured), success=len(valid), failed=len(measured)-len(valid),
                  timed_out=errors["timeout"] + errors["http_504"], errors=errors,
                  validated_s=len(valid)/elapsed, latency_ms=percentiles([r["latency"] for r in valid]),
                  stages={k: percentiles([r["ms"][k] for r in valid if k in r.get("ms", {})])
                          for k in sorted({k for r in valid for k in r.get("ms", {})})},
                  batches=Counter(r["ms"]["batch"] for r in valid if "batch" in r.get("ms", {})),
                  trace=trace.name)
    result.update(fallbacks=errors["fallback"], rerank_truncations=sum(
        r.get("ms", {}).get("rerank_truncations", 0) for r in measured))
    if observer:
        observer(result, measured, epochs[-1], elapsed)
    return result
