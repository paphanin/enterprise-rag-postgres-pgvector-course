# Phase 1 retrieval decision

**Index on CUDA at batch cap 128 and serve with D.** The selected index took 1.078 s through commit at 2619.4 embedding-only chunks/s. At five clients the selected service delivered a median p95 of 27.25 ms and 218.39 validated searches/s. The GPU candidate passed reliability, quality and both performance thresholds.

Indexing uses the shortest full FP32 commit time. Each clean indexing setting has a single observation. The serving decision uses the same winning stored vectors for every query encoder. These synthetic local tests carry no traffic or availability guarantee. No hosting was requested or tested. Hosted spend remains unverified.

## Five-client promotion test

The proposed 250 ms p95 budget is separate from the relative decision. The candidate must have a median within-pair p95 ratio at most 0.90 and a median throughput ratio at least 0.95, pass reliability and lose no pooled hybrid Recall@5, MRR@5 or previously correct first hit. A median of ratios need not equal the ratio of medians.

| Rep | CPU p95 ms | D p95 ms | Change ms | Change % | CPU/s | D/s | Retained throughput | Both performance criteria |
|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 54.51 | 27.51 | -27.01 | -49.54 | 104.21 | 217.19 | 208.42% | yes |
| 2 | 54.04 | 27.06 | -26.98 | -49.93 | 104.75 | 218.78 | 208.86% | yes |
| 3 | 54.05 | 27.25 | -26.80 | -49.59 | 104.98 | 218.39 | 208.03% | yes |

Median paired p95 change was -26.98 ms (-49.59%). Median throughput retained was 208.42%. 3/3 pairs met both performance criteria. All three pairs gave the same performance verdict.

- A had median p95 54.05 ms and 104.75 validated searches/s.
- B had median p95 35.12 ms and 169.05 validated searches/s.
- D had median p95 27.25 ms and 218.39 validated searches/s.

## Offline indexing

FP32 with one chunk per document. Load is separate. Encoding includes packing, tokenization, inference and return to host memory. Total runs through commit. Replay checks idempotence and is excluded from clean comparisons.

| Device | Batch cap | Chunks | Truncated | Load s | Encode s | Chunks/s | Tokens/s | Write s | Total s | Peak RSS MiB | CUDA allocated / reserved MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cpu | 1 | 1024 | 10 | 2.13 | 15.221 | 67.3 | 4476 | 0.699 | 15.920 | 1262.2 | — / — |
| cpu | 32 | 1024 | 10 | 2.19 | 15.020 | 68.2 | 4536 | 0.693 | 15.713 | 2297.7 | — / — |
| cpu replay | 32 | 1024 | 10 | — | 15.456 | 66.3 | 4408 | 0.392 | 15.847 | 2312.9 | — / — |
| cuda | 1 | 1024 | 10 | 4.00 | 4.469 | 229.2 | 15246 | 0.671 | 5.140 | 1938.2 | 508.6 / 524.0 |
| cuda | 32 | 1024 | 10 | 3.99 | 0.462 | 2214.8 | 147353 | 0.664 | 1.127 | 1939.2 | 1401.1 / 1650.0 |
| cuda | 128 | 1024 | 10 | 4.26 | 0.391 | 2619.4 | 174276 | 0.687 | 1.078 | 1937.5 | 1343.6 / 2344.0 |

The snapshot prefixes below identify full hashes in [indexing.json](indexing.json).

- cpu batch 1 used 68129 input tokens. Observed board peak including load was 2621 MiB. Snapshot `b210bfad8c840b7d`. Actual batch size × calls were 1 × 1024.
- cpu batch 32 used 68129 input tokens. Observed board peak including load was 2621 MiB. Snapshot `b210bfad8c840b7d`. Actual batch size × calls were 32 × 32.
- cuda batch 1 used 68129 input tokens. Observed board peak including load was 3763 MiB. Snapshot `88e4f9dc6524da1c`. Actual batch size × calls were 1 × 1024.
- cuda batch 32 used 68129 input tokens. Observed board peak including load was 4889 MiB. Snapshot `555cc7fbcaef6c92`. Actual batch size × calls were 32 × 32.
- cuda batch 128 used 68129 input tokens. Observed board peak including load was 5583 MiB. Snapshot `b77fc3eddf8576f8`. Actual batch size × calls were 128 × 7, 30 × 1, 98 × 1.

## Live POST /search

One warm API worker and one fixed FP32 index. A uses CPU FP32. B uses GPU FP32. C uses GPU BF16 if supported. D, if present, uses up to five queries per batch with at most 2 ms of added wait. [Profiles](profiles.json) record the precision. The comparison baseline is A on the same implementation. The original course has no equivalent E5 path.

Each repetition uses synchronized closed-loop clients, a 15 s warm-up and 60 s of new dispatches. Each client follows its seeded development sequence. Rates divide validated successes by wall time through the last response, including time spent on failures. Latency includes response reading and validation. Percentiles use nearest rank among successes only. The rows follow execution order. See [timings.json](timings.json) and the linked compressed traces.

| Arm | C | Rep | Peak | Attempted | Valid | Failed | Timeout | Valid/s | p50 ms | p95 ms | p99 ms | Trace |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| A fp32 | 5 | 1 | 5 | 6257 | 6257 | 0 | 0 | 104.21 | 47.16 | 54.51 | 59.89 | [load-A-c5-r1.jsonl.gz](load-A-c5-r1.jsonl.gz) |
| B fp32 | 5 | 1 | 5 | 10143 | 10143 | 0 | 0 | 168.97 | 27.87 | 35.68 | 41.85 | [load-B-c5-r1.jsonl.gz](load-B-c5-r1.jsonl.gz) |
| D fp32 | 5 | 1 | 5 | 13035 | 13035 | 0 | 0 | 217.19 | 21.94 | 27.51 | 31.89 | [load-D-c5-r1.jsonl.gz](load-D-c5-r1.jsonl.gz) |
| D fp32 | 5 | 2 | 5 | 13130 | 13130 | 0 | 0 | 218.78 | 21.69 | 27.06 | 31.43 | [load-D-c5-r2.jsonl.gz](load-D-c5-r2.jsonl.gz) |
| B fp32 | 5 | 2 | 5 | 10148 | 10148 | 0 | 0 | 169.05 | 28.02 | 35.10 | 41.91 | [load-B-c5-r2.jsonl.gz](load-B-c5-r2.jsonl.gz) |
| A fp32 | 5 | 2 | 5 | 6289 | 6289 | 0 | 0 | 104.75 | 47.01 | 54.04 | 58.64 | [load-A-c5-r2.jsonl.gz](load-A-c5-r2.jsonl.gz) |
| A fp32 | 5 | 3 | 5 | 6303 | 6303 | 0 | 0 | 104.98 | 46.89 | 54.05 | 57.98 | [load-A-c5-r3.jsonl.gz](load-A-c5-r3.jsonl.gz) |
| B fp32 | 5 | 3 | 5 | 10291 | 10291 | 0 | 0 | 171.45 | 27.43 | 35.12 | 41.73 | [load-B-c5-r3.jsonl.gz](load-B-c5-r3.jsonl.gz) |
| D fp32 | 5 | 3 | 5 | 13107 | 13107 | 0 | 0 | 218.39 | 21.80 | 27.25 | 32.52 | [load-D-c5-r3.jsonl.gz](load-D-c5-r3.jsonl.gz) |
| A fp32 | 1 | 1 | 1 | 4636 | 4636 | 0 | 0 | 77.25 | 12.75 | 14.77 | 16.45 | [load-A-c1-r1.jsonl.gz](load-A-c1-r1.jsonl.gz) |
| D fp32 | 1 | 1 | 1 | 5421 | 5421 | 0 | 0 | 90.29 | 10.49 | 13.26 | 15.74 | [load-D-c1-r1.jsonl.gz](load-D-c1-r1.jsonl.gz) |
| D fp32 | 1 | 2 | 1 | 5393 | 5393 | 0 | 0 | 89.87 | 10.51 | 13.07 | 15.17 | [load-D-c1-r2.jsonl.gz](load-D-c1-r2.jsonl.gz) |
| A fp32 | 1 | 2 | 1 | 4608 | 4608 | 0 | 0 | 76.80 | 12.81 | 15.02 | 16.41 | [load-A-c1-r2.jsonl.gz](load-A-c1-r2.jsonl.gz) |
| A fp32 | 1 | 3 | 1 | 4589 | 4589 | 0 | 0 | 76.47 | 12.88 | 14.88 | 16.14 | [load-A-c1-r3.jsonl.gz](load-A-c1-r3.jsonl.gz) |
| D fp32 | 1 | 3 | 1 | 5422 | 5422 | 0 | 0 | 90.36 | 10.41 | 13.11 | 16.69 | [load-D-c1-r3.jsonl.gz](load-D-c1-r3.jsonl.gz) |
| A fp32 | 10 | 1 | 10 | 6226 | 6226 | 0 | 0 | 103.61 | 94.63 | 109.16 | 118.68 | [load-A-c10-r1.jsonl.gz](load-A-c10-r1.jsonl.gz) |
| D fp32 | 10 | 1 | 10 | 14245 | 14245 | 0 | 0 | 237.30 | 40.20 | 48.13 | 58.21 | [load-D-c10-r1.jsonl.gz](load-D-c10-r1.jsonl.gz) |
| D fp32 | 10 | 2 | 10 | 14285 | 14285 | 0 | 0 | 238.00 | 40.15 | 47.36 | 55.88 | [load-D-c10-r2.jsonl.gz](load-D-c10-r2.jsonl.gz) |
| A fp32 | 10 | 2 | 10 | 6239 | 6239 | 0 | 0 | 103.84 | 94.57 | 108.53 | 117.74 | [load-A-c10-r2.jsonl.gz](load-A-c10-r2.jsonl.gz) |
| A fp32 | 10 | 3 | 10 | 6240 | 6240 | 0 | 0 | 103.78 | 94.59 | 109.71 | 118.86 | [load-A-c10-r3.jsonl.gz](load-A-c10-r3.jsonl.gz) |
| D fp32 | 10 | 3 | 10 | 14195 | 14195 | 0 | 0 | 236.43 | 40.32 | 47.13 | 57.04 | [load-D-c10-r3.jsonl.gz](load-D-c10-r3.jsonl.gz) |

No HTTP errors in measured or warm-up windows.

### Stage diagnostics

Independent p95 times in ms. Tokenization falls within embedding. Do not sum percentiles. Batch counts weight each validated request once.

| Arm | C | Rep | Queue | Tokenizer | Embedding | Pool | SQL | Serialization | Batch size × requests |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| A | 5 | 1 | 37.700 | 0.395 | 11.553 | 0.036 | 5.381 | 0.064 | 1 × 6257 |
| B | 5 | 1 | 22.880 | 0.432 | 7.960 | 0.022 | 5.178 | 0.054 | 1 × 10143 |
| D | 5 | 1 | 6.339 | 0.557 | 16.104 | 0.021 | 11.162 | 0.054 | 1 × 2345, 2 × 468, 3 × 726, 4 × 9396, 5 × 100 |
| D | 5 | 2 | 6.116 | 0.591 | 15.585 | 0.021 | 10.774 | 0.055 | 1 × 1870, 2 × 1490, 3 × 2253, 4 × 7492, 5 × 25 |
| B | 5 | 2 | 22.592 | 0.451 | 7.932 | 0.021 | 5.426 | 0.054 | 1 × 10148 |
| A | 5 | 2 | 37.570 | 0.406 | 11.503 | 0.035 | 5.388 | 0.065 | 1 × 6289 |
| A | 5 | 3 | 37.572 | 0.399 | 11.541 | 0.035 | 5.378 | 0.065 | 1 × 6303 |
| B | 5 | 3 | 22.902 | 0.483 | 7.998 | 0.022 | 5.114 | 0.053 | 1 × 10291 |
| D | 5 | 3 | 6.333 | 0.575 | 15.944 | 0.022 | 11.085 | 0.056 | 1 × 2213, 2 × 768, 3 × 1176, 4 × 8860, 5 × 90 |
| A | 1 | 1 | 0.084 | 0.287 | 8.741 | 0.040 | 4.544 | 0.067 | 1 × 4636 |
| D | 1 | 1 | 2.226 | 0.283 | 5.899 | 0.027 | 4.036 | 0.059 | 1 × 5421 |
| D | 1 | 2 | 2.223 | 0.284 | 5.651 | 0.027 | 4.016 | 0.059 | 1 × 5393 |
| A | 1 | 2 | 0.080 | 0.294 | 8.964 | 0.039 | 4.508 | 0.066 | 1 × 4608 |
| A | 1 | 3 | 0.084 | 0.294 | 8.873 | 0.039 | 4.527 | 0.066 | 1 × 4589 |
| D | 1 | 3 | 2.227 | 0.284 | 5.620 | 0.027 | 4.041 | 0.060 | 1 × 5422 |
| A | 10 | 1 | 95.571 | 0.406 | 11.780 | 0.036 | 5.471 | 0.066 | 1 × 6226 |
| D | 10 | 1 | 8.739 | 1.416 | 24.839 | 0.022 | 14.676 | 0.054 | 5 × 14245 |
| D | 10 | 2 | 8.347 | 1.369 | 24.606 | 0.022 | 14.796 | 0.055 | 5 × 14285 |
| A | 10 | 2 | 94.928 | 0.408 | 11.713 | 0.038 | 5.456 | 0.065 | 1 × 6239 |
| A | 10 | 3 | 95.849 | 0.408 | 11.776 | 0.038 | 5.451 | 0.066 | 1 × 6240 |
| D | 10 | 3 | 8.369 | 1.373 | 24.306 | 0.022 | 14.711 | 0.054 | 5 × 14195 |

### GPU resource cost

Model memory is the process high-water mark. Board power and used memory include other consumers and idle draw even in CPU runs. The sampler targets 500 ms intervals. Trapezoidal integration skips gaps of at least one second. Energy is reported for at least 90% coverage without extrapolating missing samples. Dashes indicate unavailable readings. No electricity tariff, whole-machine energy or host CPU utilization was measured.

| Arm | C | Rep | CUDA allocated / reserved MiB | Board peak MiB | Unsampled s | GPU Wh / 1,000 validated searches |
|---|---:|---:|---:|---:|---:|---:|
| A | 5 | 1 | — / — | 2618 | 0.58 | 0.0745 |
| B | 5 | 1 | 513.2 / 526.0 | 3772 | 0.67 | 0.1905 |
| D | 5 | 1 | 514.5 / 528.0 | 3804 | 0.60 | 0.1342 |
| D | 5 | 2 | 514.5 / 528.0 | 3804 | 0.58 | 0.1343 |
| B | 5 | 2 | 513.2 / 526.0 | 3802 | 0.67 | 0.1875 |
| A | 5 | 2 | — / — | 2648 | 0.59 | 0.0719 |
| A | 5 | 3 | — / — | 2648 | 0.53 | 0.0724 |
| B | 5 | 3 | 513.2 / 526.0 | 3802 | 0.62 | 0.1870 |
| D | 5 | 3 | 514.5 / 528.0 | 3806 | 0.61 | 0.1333 |
| A | 1 | 1 | — / — | 2651 | 0.68 | 0.0978 |
| D | 1 | 1 | 513.2 / 526.0 | 3804 | 0.51 | 0.2143 |
| D | 1 | 2 | 513.2 / 526.0 | 3804 | 0.48 | 0.2191 |
| A | 1 | 2 | — / — | 2761 | 0.66 | 0.1014 |
| A | 1 | 3 | — / — | 2599 | 0.67 | 0.1019 |
| D | 1 | 3 | 513.2 / 526.0 | 3752 | 0.44 | 0.2234 |
| A | 10 | 1 | — / — | 2599 | 0.64 | 0.0759 |
| D | 10 | 1 | 514.5 / 528.0 | 3827 | 0.61 | 0.1101 |
| D | 10 | 2 | 514.5 / 528.0 | 3826 | 0.58 | 0.1113 |
| A | 10 | 2 | — / — | 2672 | 0.64 | 0.0776 |
| A | 10 | 3 | — / — | 2672 | 0.68 | 0.0765 |
| D | 10 | 3 | 514.5 / 528.0 | 3827 | 0.61 | 0.1114 |

## Fixed held-out sweep

The following search modes share one index. All language directions have their own rows. The control follows the same evaluation protocol as each candidate. This sweep does not count timed HTTP traffic.

### [Profile A](quality-A.json)

### Retrieval quality (heldout, real model)

Direction runs from query to document. Overall pools answerable queries equally. Each question contributes once after document deduplication. No-answer controls are counted separately. The rankers cannot abstain. Returning a hit on those controls earns no credit.

| Ranking | Direction | Answerable | Recall@5 | MRR@5 | Nonempty on no-answer |
|---|---|---:|---:|---:|---:|
| keyword | overall | 76 | 0.2105 | 0.2105 | 0/18 |
| keyword | en-en | 40 | 0.4000 | 0.4000 | 0/12 |
| keyword | th-en | 12 | 0.0000 | 0.0000 | — |
| keyword | th-th | 12 | 0.0000 | 0.0000 | 0/6 |
| keyword | en-th | 12 | 0.0000 | 0.0000 | — |
| vector | overall | 76 | 0.8026 | 0.7103 | 18/18 |
| vector | en-en | 40 | 0.9500 | 0.8833 | 12/12 |
| vector | th-en | 12 | 0.9167 | 0.5958 | — |
| vector | th-th | 12 | 1.0000 | 0.9583 | 6/6 |
| vector | en-th | 12 | 0.0000 | 0.0000 | — |
| hybrid | overall | 76 | 0.8026 | 0.7103 | 18/18 |
| hybrid | en-en | 40 | 0.9500 | 0.8833 | 12/12 |
| hybrid | th-en | 12 | 0.9167 | 0.5958 | — |
| hybrid | th-th | 12 | 1.0000 | 0.9583 | 6/6 |
| hybrid | en-th | 12 | 0.0000 | 0.0000 | — |

These are author-labelled synthetic cases. Translations share sources. One label per answerable question may miss alternate evidence. English text search is a lexical control and cannot establish Thai lexical quality.

- `canoe-en` (hybrid) had relevant below first (rank 3). First result was `maps`. The check-in location is for the reed marsh excursion.
- `canoe-th` (hybrid) had relevant below first (rank 5). First result was `ferry-first`. The check-in location is for the reed marsh excursion.


### [Profile B](quality-B.json)

### Retrieval quality (heldout, real model)

Direction runs from query to document. Overall pools answerable queries equally. Each question contributes once after document deduplication. No-answer controls are counted separately. The rankers cannot abstain. Returning a hit on those controls earns no credit.

| Ranking | Direction | Answerable | Recall@5 | MRR@5 | Nonempty on no-answer |
|---|---|---:|---:|---:|---:|
| keyword | overall | 76 | 0.2105 | 0.2105 | 0/18 |
| keyword | en-en | 40 | 0.4000 | 0.4000 | 0/12 |
| keyword | th-en | 12 | 0.0000 | 0.0000 | — |
| keyword | th-th | 12 | 0.0000 | 0.0000 | 0/6 |
| keyword | en-th | 12 | 0.0000 | 0.0000 | — |
| vector | overall | 76 | 0.8026 | 0.7103 | 18/18 |
| vector | en-en | 40 | 0.9500 | 0.8833 | 12/12 |
| vector | th-en | 12 | 0.9167 | 0.5958 | — |
| vector | th-th | 12 | 1.0000 | 0.9583 | 6/6 |
| vector | en-th | 12 | 0.0000 | 0.0000 | — |
| hybrid | overall | 76 | 0.8026 | 0.7103 | 18/18 |
| hybrid | en-en | 40 | 0.9500 | 0.8833 | 12/12 |
| hybrid | th-en | 12 | 0.9167 | 0.5958 | — |
| hybrid | th-th | 12 | 1.0000 | 0.9583 | 6/6 |
| hybrid | en-th | 12 | 0.0000 | 0.0000 | — |

These are author-labelled synthetic cases. Translations share sources. One label per answerable question may miss alternate evidence. English text search is a lexical control and cannot establish Thai lexical quality.

- `canoe-en` (hybrid) had relevant below first (rank 3). First result was `maps`. The check-in location is for the reed marsh excursion.
- `canoe-th` (hybrid) had relevant below first (rank 5). First result was `ferry-first`. The check-in location is for the reed marsh excursion.

[B against A](comparison-B.json) passed the quality gate. 0 case and ranking combinations changed their IDs or scores, including 0 first-result changes.


### [Profile C](quality-C.json)

### Retrieval quality (heldout, real model)

Direction runs from query to document. Overall pools answerable queries equally. Each question contributes once after document deduplication. No-answer controls are counted separately. The rankers cannot abstain. Returning a hit on those controls earns no credit.

| Ranking | Direction | Answerable | Recall@5 | MRR@5 | Nonempty on no-answer |
|---|---|---:|---:|---:|---:|
| keyword | overall | 76 | 0.2105 | 0.2105 | 0/18 |
| keyword | en-en | 40 | 0.4000 | 0.4000 | 0/12 |
| keyword | th-en | 12 | 0.0000 | 0.0000 | — |
| keyword | th-th | 12 | 0.0000 | 0.0000 | 0/6 |
| keyword | en-th | 12 | 0.0000 | 0.0000 | — |
| vector | overall | 76 | 0.8026 | 0.7037 | 18/18 |
| vector | en-en | 40 | 0.9500 | 0.8833 | 12/12 |
| vector | th-en | 12 | 0.9167 | 0.5542 | — |
| vector | th-th | 12 | 1.0000 | 0.9583 | 6/6 |
| vector | en-th | 12 | 0.0000 | 0.0000 | — |
| hybrid | overall | 76 | 0.8026 | 0.7037 | 18/18 |
| hybrid | en-en | 40 | 0.9500 | 0.8833 | 12/12 |
| hybrid | th-en | 12 | 0.9167 | 0.5542 | — |
| hybrid | th-th | 12 | 1.0000 | 0.9583 | 6/6 |
| hybrid | en-th | 12 | 0.0000 | 0.0000 | — |

These are author-labelled synthetic cases. Translations share sources. One label per answerable question may miss alternate evidence. English text search is a lexical control and cannot establish Thai lexical quality.

- `canoe-en` (hybrid) had relevant below first (rank 3). First result was `maps`. The check-in location is for the reed marsh excursion.
- `canoe-th` (hybrid) had relevant below first (rank 5). First result was `ferry-first`. The check-in location is for the reed marsh excursion.

[C against A](comparison-C.json) failed the quality gate. 24 case and ranking combinations changed their IDs or scores, including 6 first-result changes.

- Regression in vector overall. Recall@5 changed by +0.0000 and MRR@5 by -0.0066.
- Regression in vector th-en. Recall@5 changed by +0.0000 and MRR@5 by -0.0417.
- Regression in hybrid overall. Recall@5 changed by +0.0000 and MRR@5 by -0.0066.
- Regression in hybrid th-en. Recall@5 changed by +0.0000 and MRR@5 by -0.0417.
- `repair-th` (th-en, vector) changed from `96b5d9e4-ca22-5274-b981-90ce602ec19d` to `73e3ae26-715d-52fe-8311-e53a395f8534` (loss).
- `repair-th` (th-en, hybrid) changed from `96b5d9e4-ca22-5274-b981-90ce602ec19d` to `73e3ae26-715d-52fe-8311-e53a395f8534` (loss).
- `photo-upper-en` (en-th, vector) changed from `3741b401-e1c1-5f43-8eea-8c69d955ad8f` to `8eb87dfd-9158-546b-9dcf-85251a2fccfe` (both wrong).
- `photo-upper-en` (en-th, hybrid) changed from `3741b401-e1c1-5f43-8eea-8c69d955ad8f` to `8eb87dfd-9158-546b-9dcf-85251a2fccfe` (both wrong).
- `ferry-en` (en-th, vector) changed from `f168027b-d7d0-5a45-aa48-9bbf5d71cdfd` to `673226f8-87c3-561c-b145-57bd5fb4f761` (both wrong).
- `ferry-en` (en-th, hybrid) changed from `f168027b-d7d0-5a45-aa48-9bbf5d71cdfd` to `673226f8-87c3-561c-b145-57bd5fb4f761` (both wrong).

### [Profile D](quality-D.json)

### Retrieval quality (heldout, real model)

Direction runs from query to document. Overall pools answerable queries equally. Each question contributes once after document deduplication. No-answer controls are counted separately. The rankers cannot abstain. Returning a hit on those controls earns no credit.

| Ranking | Direction | Answerable | Recall@5 | MRR@5 | Nonempty on no-answer |
|---|---|---:|---:|---:|---:|
| keyword | overall | 76 | 0.2105 | 0.2105 | 0/18 |
| keyword | en-en | 40 | 0.4000 | 0.4000 | 0/12 |
| keyword | th-en | 12 | 0.0000 | 0.0000 | — |
| keyword | th-th | 12 | 0.0000 | 0.0000 | 0/6 |
| keyword | en-th | 12 | 0.0000 | 0.0000 | — |
| vector | overall | 76 | 0.8026 | 0.7103 | 18/18 |
| vector | en-en | 40 | 0.9500 | 0.8833 | 12/12 |
| vector | th-en | 12 | 0.9167 | 0.5958 | — |
| vector | th-th | 12 | 1.0000 | 0.9583 | 6/6 |
| vector | en-th | 12 | 0.0000 | 0.0000 | — |
| hybrid | overall | 76 | 0.8026 | 0.7103 | 18/18 |
| hybrid | en-en | 40 | 0.9500 | 0.8833 | 12/12 |
| hybrid | th-en | 12 | 0.9167 | 0.5958 | — |
| hybrid | th-th | 12 | 1.0000 | 0.9583 | 6/6 |
| hybrid | en-th | 12 | 0.0000 | 0.0000 | — |

These are author-labelled synthetic cases. Translations share sources. One label per answerable question may miss alternate evidence. English text search is a lexical control and cannot establish Thai lexical quality.

- `canoe-en` (hybrid) had relevant below first (rank 3). First result was `maps`. The check-in location is for the reed marsh excursion.
- `canoe-th` (hybrid) had relevant below first (rank 5). First result was `ferry-first`. The check-in location is for the reed marsh excursion.

[D against A](comparison-D.json) passed the quality gate. 0 case and ranking combinations changed their IDs or scores, including 0 first-result changes.


## Reproduction

Use the source revision, machine description, fingerprints and workload rules in [manifest.json](manifest.json). Run `make bench-phase1` on the isolated host. See the [commands](commands.json), [frozen schedule](frozen.json), [reference index](reference.json), [integration results](integration.json), [checks](checks.json) and [selection](selection.json). The development pilots are separate from the reported timed comparisons.
