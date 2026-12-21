# Phase 2 multilingual reranking

**Select R0 for the next phase.** R1 missed these requirements — median paired C=5 p95 increase at most 25%. R1 changed macro nDCG@5 by +0.0778 and pooled Recall@5 by +0.0132. At five clients the median paired p95 change was +174.20 ms (+629.97%). Validated throughput changed by -86.22%.

Both arms use the Phase 1 FP32 query encoder and the same 10-document candidate depth for five results. R0 keeps the original order. R1 scores pairs in BF16 with BGE reranker v2-m3 and a batch cap of 8. Development choices were frozen before the held-out sweep.

## Five-client decision

| Arm | Median p95 ms | Median valid/s | Peak board MiB | Median Wh / 1,000 |
|---|---:|---:|---:|---:|
| R0 | 27.67 | 217.28 | 3857 | 0.1357 |
| R1 | 201.62 | 29.57 | 5113 | 2.2953 |

- **Pass** macro nDCG@5 gain of at least 0.02
- **Pass** preserved pooled Recall@5
- **Fail** median paired C=5 p95 increase at most 25%
- **Pass** error-free normal runs including warm-up

Changes below compare R1 with R0 within the same repetition. The decision takes the median of the three C=5 ratios before rounding. 0/3 pairs met the latency limit.

| C | Rep | R0 p95 ms | R1 p95 ms | Change ms | Change % | Change valid/s | Throughput change |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 5 | 1 | 27.41 | 201.62 | +174.20 | +635.43% | -187.16 | -86.14% |
| 5 | 2 | 27.67 | 200.58 | +172.91 | +624.99% | -189.76 | -86.59% |
| 5 | 3 | 27.79 | 202.83 | +175.05 | +629.97% | -185.02 | -86.22% |
| 1 | 1 | 13.06 | 42.42 | +29.35 | +224.73% | -58.10 | -63.48% |
| 1 | 2 | 13.45 | 42.82 | +29.37 | +218.31% | -56.35 | -62.72% |
| 1 | 3 | 13.14 | 43.13 | +29.99 | +228.18% | -57.68 | -63.71% |
| 10 | 1 | 47.93 | 391.06 | +343.13 | +715.92% | -201.76 | -87.05% |
| 10 | 2 | 47.37 | 396.77 | +349.40 | +737.54% | -202.29 | -86.98% |
| 10 | 3 | 48.14 | 400.99 | +352.85 | +732.98% | -201.90 | -87.09% |

## Fixed candidate results

### Ranking replay on heldout cases

Depth 10, pair batch cap 8, output five documents. R0 keeps the frozen order. R1 scores the same authorized texts. Both include candidate misses in the answerable denominator. Scores use binary relevance. Direction runs from query to source. This pilot reuses the complete Campus v1 labels with no extension.

Candidate fingerprint `2b508ff6512067453388354d8729afe6b93661ada6596414850afd66197fe933`. The selected replay truncated 36 passages.

| Direction | Answerable | Sources | Candidate recall | Arm | Recall@5 | MRR@5 | nDCG@5 |
|---|---:|---:|---:|---|---:|---:|---:|
| overall | 76 | 52 | 0.8158 | R0 | 0.8026 | 0.7103 | 0.7332 |
| overall | 76 | 52 | 0.8158 | R1 | 0.8158 | 0.8092 | 0.8109 |
| en-en | 40 | 40 | 0.9500 | R0 | 0.9500 | 0.8833 | 0.9006 |
| en-en | 40 | 40 | 0.9500 | R1 | 0.9500 | 0.9375 | 0.9408 |
| th-en | 12 | 12 | 0.9167 | R0 | 0.9167 | 0.5958 | 0.6721 |
| th-en | 12 | 12 | 0.9167 | R1 | 0.9167 | 0.9167 | 0.9167 |
| th-th | 12 | 12 | 1.0000 | R0 | 1.0000 | 0.9583 | 0.9692 |
| th-th | 12 | 12 | 1.0000 | R1 | 1.0000 | 1.0000 | 1.0000 |
| en-th | 12 | 12 | 0.0833 | R0 | 0.0000 | 0.0000 | 0.0000 |
| en-th | 12 | 12 | 0.0833 | R1 | 0.0833 | 0.0833 | 0.0833 |

R1 minus R0, with paired 95% percentile intervals from 2,000 bootstrap draws of sources with replacement (seed 5090). Each sampled source contributes all its translated questions together. Small groups yield imprecise intervals. The fixture is synthetic and the labels are not exhaustive.

| Direction | Δ Recall@5 | Δ MRR@5 | Δ nDCG@5 | Regressions |
|---|---:|---:|---:|---|
| overall | +0.0132 [+0.0000, +0.0417] | +0.0989 [+0.0477, +0.1595] | +0.0778 [+0.0369, +0.1273] | none |
| en-en | +0.0000 [+0.0000, +0.0000] | +0.0542 [+0.0125, +0.1042] | +0.0402 [+0.0092, +0.0777] | none |
| th-en | +0.0000 [+0.0000, +0.0000] | +0.3208 [+0.1250, +0.5333] | +0.2445 [+0.0949, +0.4088] | none |
| th-th | +0.0000 [+0.0000, +0.0000] | +0.0417 [+0.0000, +0.1250] | +0.0308 [+0.0000, +0.0923] | none |
| en-th | +0.0833 [+0.0000, +0.2500] | +0.0833 [+0.0000, +0.2500] | +0.0833 [+0.0000, +0.2500] | none |

Recoverable misses have a relevant candidate outside R0's first five. Lost means an R0 top-five hit disappeared from R1's first five. Neither ranking abstains, so a nonempty result on a no-answer case earns no credit.

| Direction | No relevant candidate | Recovered / recoverable | Lost | No-answer | Other tenant only | R0 nonempty | R1 nonempty |
|---|---:|---:|---:|---:|---:|---:|---:|
| overall | 14 | 1 / 1 | 0 | 18 | 4 | 18 | 18 |
| en-en | 2 | 0 / 0 | 0 | 12 | 2 | 12 | 12 |
| th-en | 1 | 0 / 0 | 0 | 0 | 0 | 0 | 0 |
| th-th | 0 | 0 / 0 | 0 | 6 | 2 | 6 | 6 |
| en-th | 11 | 1 / 1 | 0 | 0 | 0 | 0 | 0 |

- `telescope-en` (en-en) had a first-stage miss. R0 put `register-185` first with the target outside the first five. R1 put `register-025` first with the target outside the first five. The queue start is different from the next viewing slot.
- `canoe-en` (en-en) had a remaining ranking error. R0 put `maps` first with the target at rank 3. R1 put `sail-metal` first with the target at rank 2. The check-in location is for the reed marsh excursion.


## Live POST /search

Each pair uses the same seeded per-client sequence on the frozen Phase 1 index. The API performs live retrieval for every request. There is no candidate replay or generator in the HTTP test. The synchronized clients warm up for 15 s, dispatch for 60 s and drain outstanding requests. Rates divide validated searches by elapsed time through drain. Dispatch-to-validation latency uses nearest rank on successes. Fallbacks count as failures. The fallback rate denominator is all measured attempts.

| Arm | C | Rep | Peak | Attempts | Valid | Failed | Timeout | Fallbacks | Rate | Passage truncations | Valid/s | p50 ms | p95 ms | p99 ms | Trace |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| R0 | 5 | 1 | 5 | 13040 | 13040 | 0 | 0 | 0 | 0.000% | 0 | 217.28 | 21.92 | 27.41 | 36.39 | [trace](load-R0-c5-r1.jsonl.gz) |
| R1 | 5 | 1 | 5 | 1811 | 1811 | 0 | 0 | 0 | 0.000% | 851 | 30.12 | 159.37 | 201.62 | 401.02 | [trace](load-R1-c5-r1.jsonl.gz) |
| R1 | 5 | 2 | 5 | 1765 | 1765 | 0 | 0 | 0 | 0.000% | 826 | 29.39 | 163.89 | 200.58 | 436.43 | [trace](load-R1-c5-r2.jsonl.gz) |
| R0 | 5 | 2 | 5 | 13152 | 13152 | 0 | 0 | 0 | 0.000% | 0 | 219.15 | 21.67 | 27.67 | 32.63 | [trace](load-R0-c5-r2.jsonl.gz) |
| R0 | 5 | 3 | 5 | 12878 | 12878 | 0 | 0 | 0 | 0.000% | 0 | 214.59 | 22.20 | 27.79 | 32.52 | [trace](load-R0-c5-r3.jsonl.gz) |
| R1 | 5 | 3 | 5 | 1776 | 1776 | 0 | 0 | 0 | 0.000% | 828 | 29.57 | 163.01 | 202.83 | 404.99 | [trace](load-R1-c5-r3.jsonl.gz) |
| R0 | 1 | 1 | 1 | 5492 | 5492 | 0 | 0 | 0 | 0.000% | 0 | 91.53 | 10.24 | 13.06 | 15.73 | [trace](load-R0-c1-r1.jsonl.gz) |
| R1 | 1 | 1 | 1 | 2006 | 2006 | 0 | 0 | 0 | 0.000% | 940 | 33.43 | 26.80 | 42.42 | 47.31 | [trace](load-R1-c1-r1.jsonl.gz) |
| R1 | 1 | 2 | 1 | 2010 | 2010 | 0 | 0 | 0 | 0.000% | 942 | 33.49 | 26.99 | 42.82 | 47.87 | [trace](load-R1-c1-r2.jsonl.gz) |
| R0 | 1 | 2 | 1 | 5391 | 5391 | 0 | 0 | 0 | 0.000% | 0 | 89.85 | 10.37 | 13.45 | 17.55 | [trace](load-R0-c1-r2.jsonl.gz) |
| R0 | 1 | 3 | 1 | 5433 | 5433 | 0 | 0 | 0 | 0.000% | 0 | 90.54 | 10.42 | 13.14 | 16.36 | [trace](load-R0-c1-r3.jsonl.gz) |
| R1 | 1 | 3 | 1 | 1972 | 1972 | 0 | 0 | 0 | 0.000% | 922 | 32.86 | 27.18 | 43.13 | 49.82 | [trace](load-R1-c1-r3.jsonl.gz) |
| R0 | 10 | 1 | 10 | 13914 | 13914 | 0 | 0 | 0 | 0.000% | 0 | 231.77 | 41.36 | 47.93 | 56.43 | [trace](load-R0-c10-r1.jsonl.gz) |
| R1 | 10 | 1 | 10 | 1807 | 1807 | 0 | 0 | 0 | 0.000% | 841 | 30.01 | 319.60 | 391.06 | 640.21 | [trace](load-R1-c10-r1.jsonl.gz) |
| R1 | 10 | 2 | 10 | 1823 | 1823 | 0 | 0 | 0 | 0.000% | 856 | 30.28 | 318.41 | 396.77 | 609.94 | [trace](load-R1-c10-r2.jsonl.gz) |
| R0 | 10 | 2 | 10 | 13960 | 13960 | 0 | 0 | 0 | 0.000% | 0 | 232.57 | 41.38 | 47.37 | 58.15 | [trace](load-R0-c10-r2.jsonl.gz) |
| R0 | 10 | 3 | 10 | 13914 | 13914 | 0 | 0 | 0 | 0.000% | 0 | 231.81 | 41.26 | 48.14 | 59.61 | [trace](load-R0-c10-r3.jsonl.gz) |
| R1 | 10 | 3 | 10 | 1800 | 1800 | 0 | 0 | 0 | 0.000% | 842 | 29.92 | 322.56 | 400.99 | 672.05 | [trace](load-R1-c10-r3.jsonl.gz) |

No failures during warm-up or measurement.

## Stage p95 and GPU use

Each stage has its own distribution in milliseconds. Encoding includes tokenization. Stage percentiles cannot be added. Dashes indicate disabled stages or missing telemetry.

| Arm | C | Rep | Encoder queue | Tokenizer | Encoding | Pool | SQL | Serialization | Reranker queue | Reranker compute |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| R0 | 5 | 1 | 6.140 | 0.577 | 16.203 | 0.021 | 10.897 | 0.054 | — | — |
| R1 | 5 | 1 | 2.280 | 0.355 | 34.845 | 0.032 | 6.054 | 0.073 | 135.315 | 46.368 |
| R1 | 5 | 2 | 2.280 | 0.364 | 35.285 | 0.033 | 5.138 | 0.073 | 134.929 | 46.651 |
| R0 | 5 | 2 | 6.263 | 0.585 | 16.114 | 0.022 | 10.892 | 0.055 | — | — |
| R0 | 5 | 3 | 6.455 | 0.573 | 16.555 | 0.022 | 10.948 | 0.054 | — | — |
| R1 | 5 | 3 | 2.284 | 0.354 | 35.773 | 0.034 | 6.263 | 0.073 | 135.514 | 47.230 |
| R0 | 1 | 1 | 2.231 | 0.288 | 5.748 | 0.028 | 3.858 | 0.060 | — | — |
| R1 | 1 | 1 | 2.231 | 0.273 | 5.829 | 0.030 | 4.081 | 0.077 | 0.115 | 31.915 |
| R1 | 1 | 2 | 2.230 | 0.281 | 5.885 | 0.032 | 4.138 | 0.079 | 0.120 | 31.922 |
| R0 | 1 | 2 | 2.233 | 0.294 | 6.039 | 0.029 | 3.896 | 0.060 | — | — |
| R0 | 1 | 3 | 2.233 | 0.290 | 5.859 | 0.028 | 3.872 | 0.060 | — | — |
| R1 | 1 | 3 | 2.234 | 0.275 | 6.074 | 0.032 | 4.101 | 0.080 | 0.118 | 32.179 |
| R0 | 10 | 1 | 8.104 | 1.394 | 24.988 | 0.023 | 15.002 | 0.053 | — | — |
| R1 | 10 | 1 | 2.290 | 0.359 | 35.267 | 0.033 | 6.169 | 0.073 | 339.429 | 46.672 |
| R1 | 10 | 2 | 2.301 | 0.369 | 35.496 | 0.033 | 5.528 | 0.073 | 343.041 | 46.889 |
| R0 | 10 | 2 | 8.118 | 1.393 | 24.672 | 0.021 | 14.959 | 0.053 | — | — |
| R0 | 10 | 3 | 8.119 | 1.401 | 25.106 | 0.022 | 15.037 | 0.053 | — | — |
| R1 | 10 | 3 | 2.296 | 0.356 | 35.609 | 0.033 | 5.910 | 0.073 | 345.569 | 47.210 |

CUDA allocation and reservation are process peaks. Board samples include idle draw and other device consumers. The 500 ms sampler uses trapezoidal integration, skips gaps of at least 1 s and reports energy only at 90% or greater coverage. Missing intervals are not extrapolated. These are GPU-only readings without a tariff.

| Arm | C | Rep | Peak allocated / reserved MiB | Peak board MiB | Unsampled s | Wh / 1,000 validated searches |
|---|---:|---:|---:|---:|---:|---:|
| R0 | 5 | 1 | 514.5 / 528.0 | 3857 | 0.62 | 0.1341 |
| R1 | 5 | 1 | 1718.3 / 1776.0 | 5113 | 0.31 | 2.2823 |
| R1 | 5 | 2 | 1718.3 / 1776.0 | 5113 | 0.72 | 2.3432 |
| R0 | 5 | 2 | 514.5 / 528.0 | 3857 | 0.58 | 0.1357 |
| R0 | 5 | 3 | 514.5 / 528.0 | 3857 | 0.61 | 0.1370 |
| R1 | 5 | 3 | 1718.3 / 1776.0 | 5113 | 0.73 | 2.2953 |
| R0 | 1 | 1 | 513.2 / 526.0 | 3855 | 0.45 | 0.2133 |
| R1 | 1 | 1 | 1717.9 / 1776.0 | 5113 | 0.73 | 2.1432 |
| R1 | 1 | 2 | 1717.9 / 1776.0 | 5113 | 0.77 | 2.1792 |
| R0 | 1 | 2 | 513.2 / 526.0 | 3855 | 0.45 | 0.2224 |
| R0 | 1 | 3 | 513.2 / 526.0 | 3855 | 0.46 | 0.2159 |
| R1 | 1 | 3 | 1717.9 / 1776.0 | 5113 | 0.73 | 2.1599 |
| R0 | 10 | 1 | 514.5 / 528.0 | 3887 | 0.55 | 0.1125 |
| R1 | 10 | 1 | 1718.8 / 1776.0 | 5143 | 0.42 | 2.2916 |
| R1 | 10 | 2 | 1718.8 / 1776.0 | 5143 | 0.38 | 2.3352 |
| R0 | 10 | 2 | 514.5 / 528.0 | 3887 | 0.54 | 0.1128 |
| R0 | 10 | 3 | 514.5 / 528.0 | 3887 | 0.58 | 0.1109 |
| R1 | 10 | 3 | 1718.2 / 1780.0 | 5147 | 0.38 | 2.2900 |

## Reproduction

Use the verified Phase 1 run ID with `make bench-phase2 P1_RUN=<id>` on the isolated RTX 5090. See the [manifest](manifest.json), [control replay](replay.json), [development sweep](ranking-dev.json), [held-out scores](ranking-heldout.json), [raw timings](timings.json), [checks](checks.json) and [selection](selection.json). The results apply to this local synthetic workload.


## Development sweep

### Ranking replay on dev cases

Depth 10, pair batch cap 8, output five documents. R0 keeps the frozen order. R1 scores the same authorized texts. Both include candidate misses in the answerable denominator. Scores use binary relevance. Direction runs from query to source. This pilot reuses the complete Campus v1 labels with no extension.

Candidate fingerprint `4687716dbc532d08b262998bcbe85282f969dbf14106729a06daf0dcd6972551`. The selected replay truncated 15 passages.

The development rule maximizes R1 nDCG@5, then R1 Recall@5. Ties prefer lower p95 scoring time, then smaller depth and batch.

| Depth | Batch | Candidate recall | R0 nDCG@5 | R1 nDCG@5 | R1 Recall@5 | Scoring p95 ms | Truncated |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 10 | 1 | 0.8333 | 0.7346 | 0.8333 | 0.8333 | 61.74 | 15 |
| 10 | 8 | 0.8333 | 0.7346 | 0.8333 | 0.8333 | 30.09 | 15 |
| 20 | 8 | 0.8333 | 0.7346 | 0.8333 | 0.8333 | 53.17 | 28 |
| 20 | 1 | 0.8333 | 0.7346 | 0.8333 | 0.8333 | 180.69 | 28 |

| Direction | Answerable | Sources | Candidate recall | Arm | Recall@5 | MRR@5 | nDCG@5 |
|---|---:|---:|---:|---|---:|---:|---:|
| overall | 24 | 16 | 0.8333 | R0 | 0.7500 | 0.7292 | 0.7346 |
| overall | 24 | 16 | 0.8333 | R1 | 0.8333 | 0.8333 | 0.8333 |
| en-en | 8 | 8 | 1.0000 | R0 | 1.0000 | 1.0000 | 1.0000 |
| en-en | 8 | 8 | 1.0000 | R1 | 1.0000 | 1.0000 | 1.0000 |
| th-en | 2 | 2 | 1.0000 | R0 | 0.5000 | 0.5000 | 0.5000 |
| th-en | 2 | 2 | 1.0000 | R1 | 1.0000 | 1.0000 | 1.0000 |
| th-th | 8 | 8 | 1.0000 | R0 | 1.0000 | 1.0000 | 1.0000 |
| th-th | 8 | 8 | 1.0000 | R1 | 1.0000 | 1.0000 | 1.0000 |
| en-th | 6 | 6 | 0.3333 | R0 | 0.1667 | 0.0833 | 0.1052 |
| en-th | 6 | 6 | 0.3333 | R1 | 0.3333 | 0.3333 | 0.3333 |

R1 minus R0, with paired 95% percentile intervals from 2,000 bootstrap draws of sources with replacement (seed 5090). Each sampled source contributes all its translated questions together. Small groups yield imprecise intervals. The fixture is synthetic and the labels are not exhaustive.

| Direction | Δ Recall@5 | Δ MRR@5 | Δ nDCG@5 | Regressions |
|---|---:|---:|---:|---|
| overall | +0.0833 [+0.0000, +0.2000] | +0.1042 [+0.0000, +0.2115] | +0.0987 [+0.0000, +0.2083] | none |
| en-en | +0.0000 [+0.0000, +0.0000] | +0.0000 [+0.0000, +0.0000] | +0.0000 [+0.0000, +0.0000] | none |
| th-en | +0.5000 [+0.0000, +1.0000] | +0.5000 [+0.0000, +1.0000] | +0.5000 [+0.0000, +1.0000] | none |
| th-th | +0.0000 [+0.0000, +0.0000] | +0.0000 [+0.0000, +0.0000] | +0.0000 [+0.0000, +0.0000] | none |
| en-th | +0.1667 [+0.0000, +0.5000] | +0.2500 [+0.0000, +0.5833] | +0.2282 [+0.0000, +0.5615] | none |

Recoverable misses have a relevant candidate outside R0's first five. Lost means an R0 top-five hit disappeared from R1's first five. Neither ranking abstains, so a nonempty result on a no-answer case earns no credit.

| Direction | No relevant candidate | Recovered / recoverable | Lost | No-answer | Other tenant only | R0 nonempty | R1 nonempty |
|---|---:|---:|---:|---:|---:|---:|---:|
| overall | 4 | 2 / 2 | 0 | 8 | 4 | 8 | 8 |
| en-en | 0 | 0 / 0 | 0 | 4 | 2 | 4 | 4 |
| th-en | 0 | 1 / 1 | 0 | 0 | 0 | 0 | 0 |
| th-th | 0 | 0 / 0 | 0 | 4 | 2 | 4 | 4 |
| en-th | 4 | 1 / 1 | 0 | 0 | 0 | 0 | 0 |

- `pond-en` (en-th) had a first-stage miss. R0 put `lantern` first with the target outside the first five. R1 put `hatch-summer` first with the target outside the first five. The time belongs to the painting activity.
- `wallet-th` (th-en) had a corrected first-stage ordering. R0 put `kites` first with the target outside the first five. R1 put `wallet` first with the target at rank 1. The replacement window is specific to rooftop passes.


Only the development split selected depth and batch. The same frozen multilingual questions and labels were used in both phases. The independent [label audit](../../../../docs/label-review.md) is an agent review. No human bilingual adjudication took place. See [failure exercise](fault.json) and [replay](replay.json). No generator was running.
