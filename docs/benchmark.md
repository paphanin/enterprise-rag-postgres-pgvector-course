# Building and Benchmarking a Reliable Multilingual RAG System on a Single GPU

## Local execution

The default course uses three teaching dimensions and downloads no weights. The
opt-in experiments run in a disposable Compose project with a separate volume.
Use an idle, dedicated RTX 5090 with Docker Engine and the NVIDIA runtime on
Linux, or [Docker Desktop with WSL 2 GPU support](https://docs.docker.com/desktop/features/gpu/).
Only the API container gets a [Compose device reservation](https://docs.docker.com/compose/how-tos/gpu-support/).
The load client and database stay on CPU. Do not stop another project's service
without permission. Verify free disk space and GPU memory before starting.

Use Python 3.12 with Git, Docker Compose supporting !override and !reset, and
nvidia-smi. Run from the checkout root. On WSL with Desktop integration disabled,
use Windows Python from the mounted checkout, e.g. `make PYTHON=python.exe bench-phase1`.
This keeps the HTTP client on the same side of the loopback binding as Docker.
Use `python` from PowerShell or `python3` on native Linux.

```bash
python3 -m bench.phase1 --preflight
python3 -m bench.cache
python3 -m bench.phase1
# Incomplete CPU evidence only on a machine without CUDA
python3 -m bench.phase1 --cpu-only
```

The full run checks the real forward pass inside Docker. The host-only preflight
prints hardware information without allocating a device. The disposable project
and its volumes are removed in a finally block. If interrupted abruptly, inspect
`docker compose ls` and the project name in the run's commands.json, then use
`docker compose -p <that-ragbench-project> -f compose.yaml down -v --remove-orphans`
only for that project. The private CPU demo has a separate runbook.

## Phase 1 design

The encoder image reuses immutable CUDA and PyTorch layers from a pinned
OpenAI-compatible server distribution for both profiles. The image resets
the entry point, creates a separate application virtual environment, and
runs only our encoder and HTTP worker. No language model or reranker is
started. The CPU profile disables GPU visibility. Application dependencies
come from requirements.txt. The ML stack is fixed by the base digest and
requirements-encoder.txt. Review updates in isolation, run `uv pip compile
requirements.in -o requirements.txt` on Linux Python 3.12, then repeat all
checks. A model change also requires a new store and manifest.

The [MIT-licensed multilingual E5 small model](https://huggingface.co/intfloat/multilingual-e5-small)
uses revision 614241f622f53c4eeff9890bdc4f31cfecc418b3 for both weights and
tokenizer. Verified files live under ~/.cache/rag-5090 outside Git, mounted
read-only. Tokenization includes query or passage prefixes and special tokens,
keeps the final separator and caps each sequence at 512. Pooling excludes pad
tokens, then L2 normalizes in FP32. Vectors use 384 FP32 components. TF32 is
disabled. Eager attention keeps the same implementation across profiles.

One worker serves an exact eligible scan, cosine plus English keyword reciprocal
rank fusion with offset 60, top 40 per mode and deterministic document ties.
The small scan is deliberate. HNSW has a separate speed and recall trade-off.
The upstream commit has a different 3D provider, privileges and candidate
semantics. There is no matching historical E5 baseline. Arm A supplies the
matched control on the new implementation. Use the frozen [fixtures](fixtures.md)
and [label review](label-review.md) to interpret lexical and multilingual results.

After batch pilots, compare clean CPU and GPU FP32 indexes at 1 and 32 with a
16,384 padded-token ceiling, then select the fastest through committed publication.
Offline throughput includes the length prepass, tokenization, transfer and
pooling. Write time includes connection setup and both per-tenant transactions.
Retain that exact index for every arm, verify its digest before and after load,
and test it with the selected query profile. Do not combine indexing throughput
with query speed. Only development cases determine precision and whether to
batch. Five requests can share up to 2 ms of wait. The ordinary API dispatches
one query at a time. A paired repetition uses the same per-client case sequence.
The measured interval counts dispatched requests and drains their validated
responses. Each compressed trace includes warm-up with a flag and only numeric
case ordinals. End-to-end time includes parsing, ownership and content checks.
Do not add percentiles. Batch size and token counts in stage metadata are counts,
not durations. GPU board samples include idle and desktop load. Gaps and the
unsampled edges are excluded from energy integration. No electricity tariff or
whole-machine energy is assumed.

## Isolation and failure behavior

In teaching mode the caller selects a fictional tenant. Deployed mode requires
a bearer mapping. The privileged ingestion CLI is absent from the API environment.
Embedding has an 1800 ms budget, pool checkout 400 ms and SQL 1500 ms per
statement, all subject to a 4000 ms request deadline with 50 ms reserved for
serialization. A bounded queue retains a running model slot after caller timeout.
Only a disconnected read may get one jittered retry. SQL cancellation rolls back.
Validation returns 422, authentication 401, mismatch 403, exhaustion or
unavailability 503 and deadline expiry 504. The readiness check verifies the
role, RLS, schema and manifest. Liveness has no DB dependency.

## Monitoring view

Scrape /metrics privately with the separate bearer token. Use a 5-minute range
for the following three Prometheus queries. The first shows overall HTTP p95
in seconds, the next completions/s, and the last the fraction of HTTP failures.

```promql
histogram_quantile(0.95, sum by (le) (rate(rag_request_duration_seconds_bucket[5m])))
sum(rate(rag_requests_total[5m]))
sum(rate(rag_requests_total{status=~"4xx|5xx"}[5m])) / sum(rate(rag_requests_total[5m]))
```

For saturation, graph rag_pool_used and rag_inflight together and break down
rag_stage_duration_seconds_bucket by stage. Telemetry excludes identities,
queries, raw errors and credentials. Request IDs exist only in structured logs.
See [storage](storage.md), [deployment](operations.md) and [costs](costs.md).
