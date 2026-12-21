"""Runs in the encoder container. Model placement is determined at startup."""
import argparse
from collections import Counter
import importlib.metadata
import json
import platform
import resource
from time import perf_counter

from app.config import settings
from app.db import ingest_connection, pool, ready
from app.embeddings import create_provider
from app.ingestion import ChunkInput, PreparedDocument, publish
from bench.fixtures import documents, TENANTS


def environment(provider):
    import torch
    result = dict(python=platform.python_version(), os=platform.platform(),
                  model=provider.name, device=settings.device, threads=torch.get_num_threads(),
                  precision=settings.precision, cuda=torch.version.cuda,
                  tf32=torch.backends.cuda.matmul.allow_tf32,
                  packages={k: importlib.metadata.version(k) for k in
                            ("torch", "transformers", "tokenizers", "numpy", "pgvector",
                             "psycopg", "fastapi", "uvicorn")}, **provider.diagnostic)
    if settings.device == "cuda":
        result.update(gpu=torch.cuda.get_device_name(), bf16=torch.cuda.is_bf16_supported(),
                      memory=torch.cuda.mem_get_info(), **provider.memory())
    elif torch.cuda.is_available():
        raise RuntimeError("GPU visible inside CPU worker")
    return result


def batches(provider, docs, size):
    # Cap the padded token count at 16384 per call, including special tokens.
    ordered = sorted(docs, key=lambda d: len(d.content))
    group, width = [], 0
    for doc in ordered:
        length = min(512, len(provider.tokenizer("passage: " + doc.content, verbose=False)["input_ids"]))
        if len(group) == size or (len(group) + 1) * max(width, length) > 16384:
            yield group
            group, width = [], 0
        width = max(width, length)
        group.append(doc)
    if group:
        yield group


def index(provider, docs, size, commit=True):
    if settings.device == "cuda":
        import torch
        torch.cuda.reset_peak_memory_stats()
    started = perf_counter()
    values, batch_counts = {}, Counter()
    tokens = truncated = 0
    for group in batches(provider, docs, size):
        vectors, stats = provider.encode([d.content for d in group], "passage: ")
        tokens += stats["tokens"]
        truncated += stats["truncations"]
        batch_counts[len(group)] += 1
        values.update((d.document_id, v) for d, v in zip(group, vectors, strict=True))
    encoded = perf_counter() - started
    result = dict(device=settings.device, batch=size, counts=batch_counts, chunks=len(values),
                  tokens=tokens, truncations=truncated, embedding_s=encoded,
                  chunks_s=len(values)/encoded, tokens_s=tokens/encoded, **provider.memory())
    if commit:
        db_start = perf_counter()
        publish_vectors(provider, docs, values)
        end = perf_counter()
        result.update(index_s=end-started, write_s=end-db_start)
    result["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return result, values


def publish_vectors(provider, docs, values):
    with ingest_connection() as connection:
        for n, tenant_id in enumerate(TENANTS):
            prepared = [
                PreparedDocument(d.source_uri, d.title, [ChunkInput(d.content, {"site": n})],
                                 [values[d.document_id]], document_id=d.document_id)
                for d in docs if d.tenant_id == tenant_id
            ]
            ids = publish(connection, tenant_id=tenant_id, model=provider.name, documents=prepared)
            if ids != [doc.document_id for doc in prepared]:
                raise RuntimeError("Document ownership check failed")


def pilot(provider, docs):
    import torch
    import numpy as np
    texts = [d.content for d in docs[:8]]
    batch = np.array(provider.passages(texts))
    single = np.array([provider.passages([t])[0] for t in texts])
    error = float(abs(batch - single).max())
    if error > 1e-4:
        raise RuntimeError("FP32 batch parity failed")
    runs = []
    if settings.device == "cuda":
        for size in (8, 32, 128):
            try:
                runs.append(index(provider, docs[:128], size, False)[0])
            except torch.cuda.OutOfMemoryError:
                runs.append({"batch": size, "error": "oom"})
                torch.cuda.empty_cache()
                break
            if (torch.cuda.mem_get_info()[0] < 2 * 1024**3 or
                    len(runs) > 1 and runs[-1]["chunks_s"] < runs[-2]["chunks_s"] * 1.05):
                break
    return dict(max_abs_error=error, batches=runs)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["preflight", "index", "quality", "pilot"])
    parser.add_argument("--size", type=int, choices=[1, 8, 32, 128], default=32)
    parser.add_argument("--repeat", action="store_true")
    parser.add_argument("--split", choices=["dev", "heldout"], default="dev")
    args = parser.parse_args()
    provider = create_provider()
    docs = documents()
    if args.action == "preflight":
        result = environment(provider)
    elif args.action == "pilot":
        result = pilot(provider, docs)
    elif args.action == "index":
        result, vectors = index(provider, docs, args.size)
        result["load_s"] = provider.load_s
        if args.repeat:
            repeat, _ = index(provider, docs, args.size)
            result["repeat"] = repeat
    else:
        from bench.quality import evaluate
        pool.open()
        try:
            with pool.connection() as db:
                if not ready(db, provider.name):
                    raise RuntimeError("Index not ready")
            result = evaluate(provider, pool, args.split)
        finally:
            pool.close()
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))


if __name__ == "__main__":
    main()
