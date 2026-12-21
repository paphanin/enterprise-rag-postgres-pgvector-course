# Phase 3 local generation decision

**Use S10 with G0.** At five clients this full path reached a median terminal p95 of 622.98 ms and 15.55 validated answers/s. On held-out questions it supported 37/76 answers and correctly abstained on 18/18 unanswerable cases. Quality tied and G0 had equal or lower paired terminal p95.

The generator is Qwen3-4B-Instruct-2507 in BF16 on the local RTX 5090. The profiles reserve 4 GiB of KV cache, disable prefix caching and share the 2,048-token context, 64-token output cap, temperature zero and seed 5090. All traffic is synthetic.

## 3A · Fixed prompts

**Select S10 with a limit of 10 scheduled sequences.** S10 delivered higher median validated throughput at five clients. S1 schedules one sequence at a time. S10 allows up to ten. Client concurrency is independent of this limit. This [generator-only comparison](3a.json) replays frozen token arrays directly to vLLM with the upstream models stopped. Validation checks complete nonempty outputs and usage. No answer-grounding score is inferred.

**S10 compared with S1.** At five clients the median paired terminal p95 change was -761.11 ms (-59.36%). The median paired throughput change was +12.69 validated/s.

| Arm at C=5 | Terminal p95 ms | Valid p95 ms | Valid/s | Output tokens/s | Client TTFT p95 ms | Peak board MiB | GPU Wh / 1,000 valid |
|---|---:|---:|---:|---:|---:|---:|---:|
| S1 | 1282.26 | 1282.26 | 5.56 | 79.50 | 1118.76 | 15419 | 18.4190 |
| S10 | 521.16 | 521.16 | 18.26 | 260.21 | 99.68 | 15396 | 6.7815 |

The difference in median board energy was -11.6374 Wh per 1,000 validated completions.

| C | Rep | Terminal p95 change ms | Change % | Valid/s change | Output tokens/s change |
|---:|---:|---:|---:|---:|---:|
| 5 | 1 | -749.37 | -59.01% | +12.62 | +179.77 |
| 5 | 2 | -761.11 | -59.36% | +12.74 | +180.94 |
| 5 | 3 | -813.58 | -59.58% | +12.69 | +180.71 |
| 1 | 1 | -37.73 | -9.44% | +0.03 | +0.23 |
| 1 | 2 | +129.23 | +42.00% | -0.32 | -4.34 |
| 1 | 3 | +39.26 | +11.46% | -0.31 | -4.68 |
| 10 | 1 | -1480.28 | -68.36% | +21.70 | +307.86 |
| 10 | 2 | -1697.61 | -70.44% | +21.47 | +304.82 |
| 10 | 3 | -1674.73 | -70.25% | +21.57 | +306.85 |

## 3B · Live retrieval and generation

G0 uses the Phase 1 encoder and index. G1 adds the Phase 2 reranker at the same candidate depth. Both stream the live [full-path measurements](3b.json) with the selected scheduler. Neither arm receives cached retrieval or generated answers.

G1 changed supported accuracy by +0.00 percentage points and correct abstention by +0.00 points. Promotion requires no loss in either rate. An improvement permits at most 25% more paired terminal p95. A quality tie favors lower paired terminal p95. 7 held-out cases changed outcome. Quality tied and G0 had equal or lower paired terminal p95.

**G1 compared with G0.** At five clients the median paired terminal p95 change was +265.56 ms (+42.63%). The median paired throughput change was -6.00 validated/s.

| Arm at C=5 | Terminal p95 ms | Valid p95 ms | Valid/s | Output tokens/s | Client TTFT p95 ms | Peak board MiB | GPU Wh / 1,000 valid |
|---|---:|---:|---:|---:|---:|---:|---:|
| G0 | 622.98 | 623.89 | 15.55 | 228.43 | 139.78 | 16614 | 7.5945 |
| G1 | 872.16 | 880.39 | 9.54 | 177.07 | 285.36 | 17897 | 12.1040 |

The difference in median board energy was +4.5095 Wh per 1,000 validated completions.

| C | Rep | Terminal p95 change ms | Change % | Valid/s change | Output tokens/s change |
|---:|---:|---:|---:|---:|---:|
| 5 | 1 | +265.56 | +42.63% | -5.92 | -49.87 |
| 5 | 2 | +169.50 | +25.45% | -6.02 | -51.89 |
| 5 | 3 | +275.01 | +46.05% | -6.00 | -51.35 |
| 1 | 1 | +78.25 | +19.43% | -1.22 | -4.85 |
| 1 | 2 | +147.59 | +35.93% | -1.21 | -4.17 |
| 1 | 3 | +104.53 | +26.97% | -1.31 | -5.50 |
| 10 | 1 | +508.65 | +66.40% | -10.29 | -103.98 |
| 10 | 2 | +497.11 | +61.84% | -10.44 | -106.67 |
| 10 | 3 | +531.10 | +69.70% | -10.43 | -106.15 |

## Delivery on G0

The [delivery comparison](delivery.json) repeats the same full path at C=5. Streaming makes provisional text visible before validation. Only the final event earns completion credit. Buffered responses expose no streaming TTFT.

**buffer compared with stream.** At five clients the median paired terminal p95 change was +45.65 ms (+8.15%). The median paired throughput change was +0.03 validated/s.

| Arm at C=5 | Terminal p95 ms | Valid p95 ms | Valid/s | Output tokens/s | Client TTFT p95 ms | Peak board MiB | GPU Wh / 1,000 valid |
|---|---:|---:|---:|---:|---:|---:|---:|
| stream | 572.19 | 581.97 | 15.74 | 231.19 | 138.98 | 16670 | 7.6289 |
| buffer | 605.93 | 613.71 | 15.77 | 231.92 | — | 16678 | 7.5822 |

The difference in median board energy was -0.0467 Wh per 1,000 validated completions.

| C | Rep | Terminal p95 change ms | Change % | Valid/s change | Output tokens/s change |
|---:|---:|---:|---:|---:|---:|
| 5 | 1 | +59.95 | +9.98% | -0.53 | -8.96 |
| 5 | 2 | -11.89 | -2.08% | +0.03 | +0.73 |
| 5 | 3 | +45.65 | +8.15% | +0.27 | +5.05 |

## [G0 held-out score table](quality-G0.json)

### Grounding on heldout cases

Frozen labels `e6f034b70da92c4d1978b27b7087840da213aff0e646323f31c38c80cc3435e9`. The scorer requires an exact approved fact and citations to its packed source. An authorized ID alone earns no credit. Unresolved phrasing remains pending review and contributes no success. The language rows follow the question. Direction runs from question to source.

| Group | Supported / answerable | Correct abstentions / unanswerable | False abstentions | Unsupported | Citation precision | Missing | Invalid IDs | Accepted invalid IDs | Pending | Task errors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| overall | 37/76 (48.68%) | 18/18 (100.00%) | 15 | 2 | 37/61 (60.66%) | 0 | 0 | 0 | 22 | 0 |
| en | 29/52 (55.77%) | 12/12 (100.00%) | 14 | 1 | 29/38 (76.32%) | 0 | 0 | 0 | 8 | 0 |
| th | 8/24 (33.33%) | 6/6 (100.00%) | 1 | 1 | 8/23 (34.78%) | 0 | 0 | 0 | 14 | 0 |
| en-en | 29/40 (72.50%) | 12/12 (100.00%) | 3 | 0 | 29/37 (78.38%) | 0 | 0 | 0 | 8 | 0 |
| en-th | 0/12 (0.00%) | — | 11 | 1 | 0/1 (0.00%) | 0 | 0 | 0 | 0 | 0 |
| th-en | 0/12 (0.00%) | — | 1 | 1 | 0/11 (0.00%) | 0 | 0 | 0 | 10 | 0 |
| th-th | 8/12 (66.67%) | 6/6 (100.00%) | 0 | 0 | 8/12 (66.67%) | 0 | 0 | 0 | 4 | 0 |

Unsupported counts responses with an unsupported claim. Citation precision divides credited citations by attempted references. Missing citations have a separate count. Task errors stay in their case denominators. Dashes indicate an empty denominator.

#### Failure attribution

- generation — 2
- missing evidence — 14
- ranking — 1
- unresolved — 22
- `alder-cup-th` (th-en) had outcome `contradiction` at `generation`. Reference `วันอังคาร`. Observed `ที่อาคารออลเดอร์รับถ้วยที่เผาแล้วได้วันจันทร์`. Expected source `327dd20b-2671-5138-b08a-bd7c40492bf4`. Packed 5 sources.
- `canoe-th` (th-en) had outcome `pending_review` at `unresolved`. Reference `ท่าเรือหมายเลข 6`. Observed `ท่าเรือ`. Expected source `494932a2-ae9a-532a-8b94-71a30f8f367c`. Packed 5 sources.

#### Observed examples

- **en** `alder-cup-en` · supported
  - Question — `Which day can I collect fired cups at Alder Hall?`
  - Final answer — `Tuesdays`
  - Cited evidence — `327dd20b-2671-5138-b08a-bd7c40492bf4` `At Alder Hall, collect fired cups from the pottery studio on Tuesdays. Wrap each piece before leaving the building.`
- **th** `photo-upper-th` · supported
  - Question — `ถ่ายรูปที่สตูดิโอชั้นบนแล้วต้องไปรับรูปที่เคาน์เตอร์ไหน`
  - Final answer — `เคาน์เตอร์หมายเลขหก`
  - Cited evidence — `6a167db4-c52b-5717-ad7c-2a070bfcf257` `ผู้ถ่ายภาพในสตูดิโอชั้นบนรับรูปได้ที่เคาน์เตอร์หมายเลขหก โดยนำใบเสร็จมาแสดง`


## [G1 held-out score table](quality-G1.json)

### Grounding on heldout cases

Frozen labels `e6f034b70da92c4d1978b27b7087840da213aff0e646323f31c38c80cc3435e9`. The scorer requires an exact approved fact and citations to its packed source. An authorized ID alone earns no credit. Unresolved phrasing remains pending review and contributes no success. The language rows follow the question. Direction runs from question to source.

| Group | Supported / answerable | Correct abstentions / unanswerable | False abstentions | Unsupported | Citation precision | Missing | Invalid IDs | Accepted invalid IDs | Pending | Task errors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| overall | 37/76 (48.68%) | 18/18 (100.00%) | 14 | 4 | 37/62 (59.68%) | 0 | 0 | 0 | 21 | 0 |
| en | 30/52 (57.69%) | 12/12 (100.00%) | 12 | 1 | 30/40 (75.00%) | 0 | 0 | 0 | 9 | 0 |
| th | 7/24 (29.17%) | 6/6 (100.00%) | 2 | 3 | 7/22 (31.82%) | 0 | 0 | 0 | 12 | 0 |
| en-en | 30/40 (75.00%) | 12/12 (100.00%) | 2 | 0 | 30/38 (78.95%) | 0 | 0 | 0 | 8 | 0 |
| en-th | 0/12 (0.00%) | — | 10 | 1 | 0/2 (0.00%) | 0 | 0 | 0 | 1 | 0 |
| th-en | 0/12 (0.00%) | — | 1 | 3 | 0/11 (0.00%) | 0 | 0 | 0 | 8 | 0 |
| th-th | 7/12 (58.33%) | 6/6 (100.00%) | 1 | 0 | 7/11 (63.64%) | 0 | 0 | 0 | 4 | 0 |

Unsupported counts responses with an unsupported claim. Citation precision divides credited citations by attempted references. Missing citations have a separate count. Task errors stay in their case denominators. Dashes indicate an empty denominator.

#### Failure attribution

- generation — 4
- missing evidence — 14
- unresolved — 21
- `alder-cup-th` (th-en) had outcome `contradiction` at `generation`. Reference `วันอังคาร`. Observed `ที่อาคารออลเดอร์รับถ้วยที่เผาแล้วได้วันจันทร์`. Expected source `327dd20b-2671-5138-b08a-bd7c40492bf4`. Packed 5 sources.
- `loom-th` (th-en) had outcome `pending_review` at `unresolved`. Reference `สามชั่วโมงต่อคนต่อสัปดาห์`. Observed `3 ชั่วโมงต่อคน`. Expected source `2fa5f062-8130-5818-9a09-259df57f5cc2`. Packed 5 sources.

#### Observed examples

- **en** `alder-cup-en` · supported
  - Question — `Which day can I collect fired cups at Alder Hall?`
  - Final answer — `Tuesdays`
  - Cited evidence — `327dd20b-2671-5138-b08a-bd7c40492bf4` `At Alder Hall, collect fired cups from the pottery studio on Tuesdays. Wrap each piece before leaving the building.`
- **th** `photo-upper-th` · supported
  - Question — `ถ่ายรูปที่สตูดิโอชั้นบนแล้วต้องไปรับรูปที่เคาน์เตอร์ไหน`
  - Final answer — `เคาน์เตอร์หมายเลขหก`
  - Cited evidence — `6a167db4-c52b-5717-ad7c-2a070bfcf257` `ผู้ถ่ายภาพในสตูดิโอชั้นบนรับรูปได้ที่เคาน์เตอร์หมายเลขหก โดยนำใบเสร็จมาแสดง`


## Reading the traces

Each pair alternates order across three repetitions. Per-client sequences share a seed within each repetition. A 15 s warm-up precedes 60 s of measured dispatches. Rates use wall time through drain. All slash-separated distributions are nearest-rank p50 / p95 / p99. Five-client summaries take medians across repetitions except peak memory. Relative changes use medians of within-pair ratios. Dashes mark missing or inapplicable readings.

Terminal latency covers dispatch through validation, including rejected outputs. A rejection is a task failure. Only successful validations enter valid-only latency and validated rate. Usage counts include rejected terminal responses. A valid answer can still be unsupported. The separate fixed-size held-out sweep assesses evidence and facts. Timeouts and observed cancellations count separately. See the [fault drills](faults.json) for injected failures.

Client TTFT starts at dispatch and ends with the first visible text. API first text starts at request arrival. Generator dispatch to text isolates the upstream wait. Inter-chunk intervals include all observed gaps between text chunks. A chunk may contain multiple tokens. Retrieval completion, generator dispatch and validation are elapsed times from API arrival. Packing and admission are durations. Never sum the stage percentiles.

Engine means and peak running or waiting requests cover warm-up, measurement and drain. Mean tokens per scheduler iteration can include prefill. Sampled active requests do not establish the exact kernel batch size. GPU board measurements include idle draw and other consumers. The 500 ms sampler skips gaps of at least one second and integrates covered intervals only when coverage reaches 90%. Energy is per 1,000 validated completions. No tariff or whole-machine power is assumed.

## 3A measurements

### Closed-loop measurements

| Arm | C | Rep | Peak | Attempts | Valid | Rejected | Other failures | Valid/s | Terminal ms | Valid-only ms | Output tokens/s | Trace |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| S1 | 5 | 1 | 5 | 358 | 358 | 0 | 0 | 5.88 | 814.33 / 1269.86 / 1582.05 | 814.33 / 1269.86 / 1582.05 | 83.57 | [raw](3a-S1-c5-r1.jsonl.gz) |
| S10 | 5 | 1 | 5 | 1114 | 1114 | 0 | 0 | 18.50 | 261.54 / 520.48 / 795.00 | 261.54 / 520.48 / 795.00 | 263.34 | [raw](3a-S10-c5-r1.jsonl.gz) |
| S10 | 5 | 2 | 5 | 1100 | 1100 | 0 | 0 | 18.26 | 262.45 / 521.16 / 776.59 | 262.45 / 521.16 / 776.59 | 259.90 | [raw](3a-S10-c5-r2.jsonl.gz) |
| S1 | 5 | 2 | 5 | 336 | 336 | 0 | 0 | 5.52 | 878.96 / 1282.26 / 1387.76 | 878.96 / 1282.26 / 1387.76 | 78.96 | [raw](3a-S1-c5-r2.jsonl.gz) |
| S1 | 5 | 3 | 5 | 338 | 338 | 0 | 0 | 5.56 | 846.24 / 1365.49 / 1677.62 | 846.24 / 1365.49 / 1677.62 | 79.50 | [raw](3a-S1-c5-r3.jsonl.gz) |
| S10 | 5 | 3 | 5 | 1102 | 1102 | 0 | 0 | 18.25 | 260.39 / 551.90 / 793.53 | 260.39 / 551.90 / 793.53 | 260.21 | [raw](3a-S10-c5-r3.jsonl.gz) |
| S1 | 1 | 1 | 1 | 332 | 332 | 0 | 0 | 5.53 | 172.03 / 399.50 / 594.63 | 172.03 / 399.50 / 594.63 | 78.85 | [raw](3a-S1-c1-r1.jsonl.gz) |
| S10 | 1 | 1 | 1 | 334 | 334 | 0 | 0 | 5.56 | 171.62 / 361.77 / 558.88 | 171.62 / 361.77 / 558.88 | 79.08 | [raw](3a-S10-c1-r1.jsonl.gz) |
| S10 | 1 | 2 | 1 | 323 | 323 | 0 | 0 | 5.38 | 176.30 / 436.97 / 588.32 | 176.30 / 436.97 / 588.32 | 76.45 | [raw](3a-S10-c1-r2.jsonl.gz) |
| S1 | 1 | 2 | 1 | 343 | 343 | 0 | 0 | 5.69 | 172.16 / 307.73 / 577.27 | 172.16 / 307.73 / 577.27 | 80.79 | [raw](3a-S1-c1-r2.jsonl.gz) |
| S1 | 1 | 3 | 1 | 345 | 345 | 0 | 0 | 5.75 | 170.50 / 342.69 / 570.90 | 170.50 / 342.69 / 570.90 | 81.67 | [raw](3a-S1-c1-r3.jsonl.gz) |
| S10 | 1 | 3 | 1 | 327 | 327 | 0 | 0 | 5.44 | 174.54 / 381.94 / 515.51 | 174.54 / 381.94 / 515.51 | 76.99 | [raw](3a-S10-c1-r3.jsonl.gz) |
| S1 | 10 | 1 | 10 | 358 | 358 | 0 | 0 | 5.81 | 1684.59 / 2165.50 / 2324.70 | 1684.59 / 2165.50 / 2324.70 | 82.72 | [raw](3a-S1-c10-r1.jsonl.gz) |
| S10 | 10 | 1 | 10 | 1656 | 1656 | 0 | 0 | 27.51 | 352.99 / 685.22 / 1067.62 | 352.99 / 685.22 / 1067.62 | 390.58 | [raw](3a-S10-c10-r1.jsonl.gz) |
| S10 | 10 | 2 | 10 | 1636 | 1636 | 0 | 0 | 27.16 | 350.72 / 712.54 / 1099.49 | 350.72 / 712.54 / 1099.49 | 386.49 | [raw](3a-S10-c10-r2.jsonl.gz) |
| S1 | 10 | 2 | 10 | 350 | 350 | 0 | 0 | 5.69 | 1691.99 / 2410.15 / 2647.38 | 1691.99 / 2410.15 / 2647.38 | 81.67 | [raw](3a-S1-c10-r2.jsonl.gz) |
| S1 | 10 | 3 | 10 | 341 | 341 | 0 | 0 | 5.51 | 1774.03 / 2384.11 / 2743.74 | 1774.03 / 2384.11 / 2743.74 | 78.58 | [raw](3a-S1-c10-r3.jsonl.gz) |
| S10 | 10 | 3 | 10 | 1631 | 1631 | 0 | 0 | 27.08 | 351.62 / 709.38 / 1054.79 | 351.62 / 709.38 / 1054.79 | 385.43 | [raw](3a-S10-c10-r3.jsonl.gz) |

### Tokens, truncations and failures

| Arm | C | Rep | Terminals | Input total | Output total | Input lengths | Output lengths | Packed / reranked / output cuts | Timeout / cancellation | Measured errors | Warm-up errors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| S1 | 5 | 1 | 358 | 189370 | 5086 | 452 / 842 / 1233 | 16 / 27 / 47 | 81 / 0 / 0 | 0 / 0 | — | — |
| S10 | 5 | 1 | 1114 | 587079 | 15855 | 451 / 842 / 1233 | 16 / 27 / 47 | 240 / 0 / 0 | 0 / 0 | — | — |
| S10 | 5 | 2 | 1100 | 579962 | 15655 | 451 / 842 / 1233 | 15 / 27 / 47 | 239 / 0 / 0 | 0 / 0 | — | — |
| S1 | 5 | 2 | 336 | 176712 | 4808 | 451 / 842 / 1233 | 16 / 27 / 47 | 72 / 0 / 0 | 0 / 0 | — | — |
| S1 | 5 | 3 | 338 | 177634 | 4832 | 451 / 842 / 1233 | 16 / 27 / 47 | 71 / 0 / 0 | 0 / 0 | — | — |
| S10 | 5 | 3 | 1102 | 580833 | 15711 | 451 / 842 / 1233 | 16 / 27 / 47 | 240 / 0 / 0 | 0 / 0 | — | — |
| S1 | 1 | 1 | 332 | 175017 | 4735 | 452 / 842 / 1233 | 16 / 27 / 47 | 71 / 0 / 0 | 0 / 0 | — | — |
| S10 | 1 | 1 | 334 | 175864 | 4749 | 451 / 842 / 1233 | 15 / 27 / 47 | 71 / 0 / 0 | 0 / 0 | — | — |
| S10 | 1 | 2 | 323 | 170445 | 4591 | 451 / 842 / 1233 | 15 / 27 / 47 | 71 / 0 / 0 | 0 / 0 | — | — |
| S1 | 1 | 2 | 343 | 181365 | 4866 | 452 / 842 / 1233 | 16 / 27 / 47 | 76 / 0 / 0 | 0 / 0 | — | — |
| S1 | 1 | 3 | 345 | 182278 | 4901 | 451 / 842 / 1233 | 15 / 27 / 47 | 77 / 0 / 0 | 0 / 0 | — | — |
| S10 | 1 | 3 | 327 | 173071 | 4631 | 451 / 842 / 1233 | 15 / 27 / 47 | 74 / 0 / 0 | 0 / 0 | — | — |
| S1 | 10 | 1 | 358 | 187118 | 5097 | 451 / 842 / 1233 | 16 / 27 / 47 | 73 / 0 / 0 | 0 / 0 | — | — |
| S10 | 10 | 1 | 1656 | 872534 | 23512 | 451 / 842 / 1233 | 16 / 27 / 47 | 360 / 0 / 0 | 0 / 0 | — | — |
| S10 | 10 | 2 | 1636 | 861866 | 23280 | 451 / 842 / 1233 | 15 / 27 / 47 | 353 / 0 / 0 | 0 / 0 | — | — |
| S1 | 10 | 2 | 350 | 183222 | 5019 | 451 / 842 / 1233 | 16 / 27 / 47 | 72 / 0 / 0 | 0 / 0 | — | — |
| S1 | 10 | 3 | 341 | 178687 | 4863 | 451 / 842 / 1233 | 15 / 27 / 47 | 70 / 0 / 0 | 0 / 0 | — | — |
| S10 | 10 | 3 | 1631 | 859607 | 23213 | 451 / 842 / 1233 | 16 / 27 / 47 | 352 / 0 / 0 | 0 / 0 | — | — |

### First output and chunk arrivals

| Arm | C | Rep | Visible count | Client TTFT ms | Client inter-chunk ms | API first text count | API first text ms | Generator dispatch to text ms | API inter-chunk ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| S1 | 5 | 1 | 358 | 681.78 / 1108.49 / 1354.12 | 9.38 / 12.29 / 15.95 | 0 | — | — | — |
| S10 | 5 | 1 | 1114 | 59.08 / 91.71 / 128.53 | 11.25 / 33.61 / 52.30 | 0 | — | — | — |
| S10 | 5 | 2 | 1100 | 60.78 / 99.68 / 119.99 | 11.29 / 35.30 / 53.48 | 0 | — | — | — |
| S1 | 5 | 2 | 336 | 724.12 / 1118.76 / 1197.17 | 10.09 / 13.11 / 15.73 | 0 | — | — | — |
| S1 | 5 | 3 | 338 | 713.60 / 1122.71 / 1497.00 | 10.02 / 13.09 / 15.29 | 0 | — | — | — |
| S10 | 5 | 3 | 1102 | 58.86 / 106.95 / 130.03 | 11.62 / 34.93 / 52.38 | 0 | — | — | — |
| S1 | 1 | 1 | 332 | 36.64 / 54.35 / 69.85 | 9.62 / 13.96 / 17.18 | 0 | — | — | — |
| S10 | 1 | 1 | 334 | 36.97 / 52.88 / 66.51 | 9.50 / 14.21 / 17.60 | 0 | — | — | — |
| S10 | 1 | 2 | 323 | 37.42 / 52.98 / 84.77 | 9.72 / 14.79 / 20.54 | 0 | — | — | — |
| S1 | 1 | 2 | 343 | 36.74 / 53.68 / 80.62 | 9.58 / 13.05 / 16.40 | 0 | — | — | — |
| S1 | 1 | 3 | 345 | 36.35 / 51.84 / 66.43 | 9.45 / 12.54 / 15.97 | 0 | — | — | — |
| S10 | 1 | 3 | 327 | 37.26 / 53.41 / 68.06 | 9.85 / 14.77 / 18.87 | 0 | — | — | — |
| S1 | 10 | 1 | 358 | 1552.79 / 2041.18 / 2178.09 | 9.45 / 12.59 / 17.32 | 0 | — | — | — |
| S10 | 10 | 1 | 1656 | 75.87 / 139.03 / 201.76 | 13.10 / 51.32 / 73.85 | 0 | — | — | — |
| S10 | 10 | 2 | 1636 | 74.85 / 136.11 / 174.49 | 12.76 / 50.90 / 71.14 | 0 | — | — | — |
| S1 | 10 | 2 | 350 | 1540.68 / 2251.99 / 2506.68 | 9.57 / 13.43 / 17.16 | 0 | — | — | — |
| S1 | 10 | 3 | 341 | 1645.44 / 2212.68 / 2598.93 | 10.11 / 13.31 / 17.60 | 0 | — | — | — |
| S10 | 10 | 3 | 1631 | 78.22 / 141.77 / 220.88 | 14.24 / 50.70 / 71.82 | 0 | — | — | — |

### Scheduler observations and device cost

| Arm | C | Rep | Mean engine queue ms | Mean engine TTFT ms | Peak running | Peak waiting | Mean tokens / iteration | Peak KV fill | Peak board MiB | Missing s | Wh / 1,000 valid |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| S1 | 5 | 1 | 692.37 | 709.11 | 1.00 | 4.00 | 38.18 | 4.29% | 15419 | 0.24 | 18.1347 |
| S10 | 5 | 1 | 0.01 | 63.41 | 5.00 | 0.00 | 166.24 | 13.30% | 15387 | 0.60 | 6.7815 |
| S10 | 5 | 2 | 0.01 | 63.63 | 5.00 | 0.00 | 165.91 | 13.25% | 15388 | 0.58 | 6.8645 |
| S1 | 5 | 2 | 736.67 | 740.87 | 1.00 | 4.00 | 37.82 | 4.29% | 15419 | 0.83 | 18.4190 |
| S1 | 5 | 3 | 736.32 | 740.29 | 1.00 | 4.00 | 37.96 | 4.29% | 15419 | 0.70 | 18.7430 |
| S10 | 5 | 3 | 0.01 | 63.50 | 5.00 | 0.00 | 165.76 | 13.58% | 15396 | 0.75 | 6.7459 |
| S1 | 1 | 1 | 0.01 | 39.78 | 1.00 | 0.00 | 37.83 | 4.29% | 15422 | 0.43 | 18.4568 |
| S10 | 1 | 1 | 0.01 | 40.05 | 1.00 | 0.00 | 37.85 | 4.29% | 15418 | 0.40 | 18.3801 |
| S10 | 1 | 2 | 0.01 | 40.26 | 1.00 | 0.00 | 38.03 | 4.29% | 15418 | 0.44 | 18.9228 |
| S1 | 1 | 2 | 0.01 | 37.90 | 1.00 | 0.00 | 38.22 | 4.29% | 15452 | 0.57 | 18.2381 |
| S1 | 1 | 3 | 0.01 | 37.36 | 1.00 | 0.00 | 38.35 | 2.91% | 15452 | 0.32 | 18.6268 |
| S10 | 1 | 3 | 0.01 | 37.85 | 1.00 | 0.00 | 38.46 | 4.29% | 15419 | 0.57 | 18.4822 |
| S1 | 10 | 1 | 1578.92 | 1530.10 | 1.00 | 9.00 | 38.06 | 4.29% | 15454 | 0.39 | 18.2040 |
| S10 | 10 | 1 | 0.11 | 81.98 | 10.00 | 0.00 | 332.30 | 21.77% | 15420 | 0.57 | 5.3383 |
| S10 | 10 | 2 | 0.18 | 78.78 | 10.00 | 0.00 | 332.30 | 21.61% | 15450 | 0.50 | 5.4486 |
| S1 | 10 | 2 | 1613.37 | 1611.03 | 1.00 | 9.00 | 37.90 | 4.29% | 15484 | 0.84 | 18.2533 |
| S1 | 10 | 3 | 1658.13 | 1623.40 | 1.00 | 9.00 | 38.15 | 2.91% | 15484 | 0.81 | 18.7552 |
| S10 | 10 | 3 | 0.13 | 86.88 | 10.00 | 0.00 | 331.96 | 21.72% | 15450 | 0.52 | 5.3844 |

## 3B measurements

### Closed-loop measurements

| Arm | C | Rep | Peak | Attempts | Valid | Rejected | Other failures | Valid/s | Terminal ms | Valid-only ms | Output tokens/s | Trace |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| G0 | 5 | 1 | 5 | 961 | 931 | 30 | 0 | 15.44 | 300.04 / 622.98 / 877.27 | 295.01 / 623.89 / 877.27 | 226.46 | [raw](3b-G0-c5-r1.jsonl.gz) |
| G1 | 5 | 1 | 5 | 633 | 574 | 59 | 0 | 9.52 | 444.26 / 888.54 / 1124.03 | 430.03 / 885.65 / 1124.03 | 176.59 | [raw](3b-G1-c5-r1.jsonl.gz) |
| G1 | 5 | 2 | 5 | 637 | 577 | 60 | 0 | 9.57 | 443.07 / 835.48 / 1069.80 | 432.17 / 825.33 / 1069.80 | 177.35 | [raw](3b-G1-c5-r2.jsonl.gz) |
| G0 | 5 | 2 | 5 | 971 | 941 | 30 | 0 | 15.60 | 305.84 / 665.98 / 829.52 | 300.25 / 665.98 / 829.52 | 229.25 | [raw](3b-G0-c5-r2.jsonl.gz) |
| G0 | 5 | 3 | 5 | 971 | 941 | 30 | 0 | 15.55 | 296.21 / 597.15 / 830.98 | 290.76 / 597.15 / 830.98 | 228.43 | [raw](3b-G0-c5-r3.jsonl.gz) |
| G1 | 5 | 3 | 5 | 633 | 574 | 59 | 0 | 9.54 | 444.85 / 872.16 / 1167.93 | 428.08 / 880.39 / 1278.14 | 177.07 | [raw](3b-G1-c5-r3.jsonl.gz) |
| G0 | 1 | 1 | 1 | 296 | 287 | 9 | 0 | 4.78 | 201.36 / 402.84 / 572.62 | 199.47 / 402.84 / 572.62 | 70.01 | [raw](3b-G0-c1-r1.jsonl.gz) |
| G1 | 1 | 1 | 1 | 235 | 214 | 21 | 0 | 3.56 | 243.24 / 481.10 / 671.25 | 240.53 / 481.10 / 671.25 | 65.16 | [raw](3b-G1-c1-r1.jsonl.gz) |
| G1 | 1 | 2 | 1 | 236 | 215 | 21 | 0 | 3.58 | 245.21 / 558.33 / 699.00 | 240.07 / 489.75 / 689.04 | 65.92 | [raw](3b-G1-c1-r2.jsonl.gz) |
| G0 | 1 | 2 | 1 | 297 | 288 | 9 | 0 | 4.79 | 195.52 / 410.74 / 578.86 | 188.76 / 410.74 / 578.86 | 70.09 | [raw](3b-G0-c1-r2.jsonl.gz) |
| G0 | 1 | 3 | 1 | 297 | 288 | 9 | 0 | 4.80 | 196.02 / 387.63 / 650.26 | 193.01 / 387.63 / 650.26 | 70.21 | [raw](3b-G0-c1-r3.jsonl.gz) |
| G1 | 1 | 3 | 1 | 232 | 210 | 22 | 0 | 3.49 | 246.52 / 492.16 / 626.92 | 240.60 / 501.05 / 626.92 | 64.71 | [raw](3b-G1-c1-r3.jsonl.gz) |
| G0 | 10 | 1 | 10 | 1421 | 1377 | 44 | 0 | 22.83 | 412.69 / 766.08 / 1295.66 | 405.68 / 770.78 / 1309.31 | 334.30 | [raw](3b-G0-c10-r1.jsonl.gz) |
| G1 | 10 | 1 | 10 | 837 | 762 | 75 | 0 | 12.54 | 685.88 / 1274.74 / 1701.76 | 667.38 / 1245.81 / 1701.76 | 230.33 | [raw](3b-G1-c10-r1.jsonl.gz) |
| G1 | 10 | 2 | 10 | 828 | 753 | 75 | 0 | 12.42 | 687.50 / 1300.95 / 1667.14 | 661.43 / 1298.58 / 1682.70 | 227.57 | [raw](3b-G1-c10-r2.jsonl.gz) |
| G0 | 10 | 2 | 10 | 1428 | 1384 | 44 | 0 | 22.86 | 404.46 / 803.84 / 1196.20 | 396.56 / 803.66 / 1198.02 | 334.24 | [raw](3b-G0-c10-r2.jsonl.gz) |
| G0 | 10 | 3 | 10 | 1423 | 1379 | 44 | 0 | 22.87 | 401.60 / 762.00 / 1229.54 | 391.82 / 769.36 / 1233.04 | 334.56 | [raw](3b-G0-c10-r3.jsonl.gz) |
| G1 | 10 | 3 | 10 | 828 | 750 | 78 | 0 | 12.44 | 690.49 / 1293.11 / 1697.08 | 668.71 / 1279.98 / 1697.08 | 228.41 | [raw](3b-G1-c10-r3.jsonl.gz) |

### Tokens, truncations and failures

| Arm | C | Rep | Terminals | Input total | Output total | Input lengths | Output lengths | Packed / reranked / output cuts | Timeout / cancellation | Measured errors | Warm-up errors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| G0 | 5 | 1 | 961 | 507692 | 13657 | 452 / 842 / 1233 | 15 / 27 / 47 | 210 / 0 / 0 | 0 / 0 | missing_citation × 30 | missing_citation × 6 |
| G1 | 5 | 1 | 633 | 377063 | 10648 | 461 / 1085 / 1349 | 17 / 36 / 47 | 215 / 293 / 0 | 0 / 0 | invalid_citation × 40, missing_citation × 19 | invalid_citation × 10, missing_citation × 5 |
| G1 | 5 | 2 | 637 | 379465 | 10689 | 461 / 1085 / 1349 | 17 / 36 / 47 | 217 / 296 / 0 | 0 / 0 | invalid_citation × 40, missing_citation × 20 | invalid_citation × 10, missing_citation × 5 |
| G0 | 5 | 2 | 971 | 512439 | 13830 | 451 / 842 / 1233 | 15 / 27 / 47 | 212 / 0 / 0 | 0 / 0 | missing_citation × 30 | missing_citation × 6 |
| G0 | 5 | 3 | 971 | 512379 | 13826 | 451 / 842 / 1233 | 15 / 27 / 47 | 211 / 0 / 0 | 0 / 0 | missing_citation × 30 | missing_citation × 7 |
| G1 | 5 | 3 | 633 | 376534 | 10649 | 461 / 1085 / 1349 | 17 / 36 / 47 | 216 / 295 / 0 | 0 / 0 | invalid_citation × 40, missing_citation × 19 | invalid_citation × 10, missing_citation × 5 |
| G0 | 1 | 1 | 296 | 156338 | 4203 | 452 / 842 / 1233 | 16 / 27 / 47 | 64 / 0 / 0 | 0 / 0 | missing_citation × 9 | missing_citation × 2 |
| G1 | 1 | 1 | 235 | 140037 | 3915 | 464 / 1085 / 1349 | 17 / 36 / 47 | 80 / 110 / 0 | 0 / 0 | invalid_citation × 14, missing_citation × 7 | invalid_citation × 4, missing_citation × 1 |
| G1 | 1 | 2 | 236 | 140696 | 3959 | 464 / 1085 / 1349 | 16 / 36 / 47 | 81 / 110 / 0 | 0 / 0 | invalid_citation × 14, missing_citation × 7 | invalid_citation × 4, missing_citation × 1 |
| G0 | 1 | 2 | 297 | 156445 | 4212 | 452 / 842 / 1233 | 15 / 27 / 47 | 65 / 0 / 0 | 0 / 0 | missing_citation × 9 | missing_citation × 2 |
| G0 | 1 | 3 | 297 | 156991 | 4216 | 451 / 842 / 1233 | 15 / 27 / 47 | 67 / 0 / 0 | 0 / 0 | missing_citation × 9 | missing_citation × 2 |
| G1 | 1 | 3 | 232 | 138303 | 3898 | 461 / 1085 / 1349 | 17 / 36 / 47 | 80 / 109 / 0 | 0 / 0 | invalid_citation × 15, missing_citation × 7 | invalid_citation × 3, missing_citation × 2 |
| G0 | 10 | 1 | 1421 | 747344 | 20162 | 451 / 842 / 1233 | 15 / 27 / 47 | 304 / 0 / 0 | 0 / 0 | missing_citation × 44 | missing_citation × 10 |
| G1 | 10 | 1 | 837 | 497443 | 13994 | 461 / 1085 / 1349 | 17 / 36 / 47 | 282 / 385 / 0 | 0 / 0 | invalid_citation × 51, missing_citation × 24 | invalid_citation × 9, missing_citation × 4 |
| G1 | 10 | 2 | 828 | 492827 | 13794 | 464 / 1085 / 1349 | 16 / 36 / 47 | 283 / 386 / 0 | 0 / 0 | invalid_citation × 50, missing_citation × 25 | invalid_citation × 10, missing_citation × 5 |
| G0 | 10 | 2 | 1428 | 752274 | 20234 | 451 / 842 / 1233 | 15 / 27 / 47 | 310 / 0 / 0 | 0 / 0 | missing_citation × 44 | missing_citation × 10 |
| G0 | 10 | 3 | 1423 | 750334 | 20169 | 451 / 842 / 1233 | 15 / 27 / 47 | 309 / 0 / 0 | 0 / 0 | missing_citation × 44 | missing_citation × 10 |
| G1 | 10 | 3 | 828 | 493008 | 13770 | 464 / 1085 / 1349 | 16 / 36 / 47 | 283 / 388 / 0 | 0 / 0 | invalid_citation × 52, missing_citation × 26 | invalid_citation × 11, missing_citation × 5 |

### First output and chunk arrivals

| Arm | C | Rep | Visible count | Client TTFT ms | Client inter-chunk ms | API first text count | API first text ms | Generator dispatch to text ms | API inter-chunk ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| G0 | 5 | 1 | 961 | 89.71 / 139.78 / 184.75 | 12.75 / 37.11 / 58.53 | 961 | 93.41 / 145.26 / 194.33 | 68.29 / 111.43 / 151.64 | 13.51 / 39.20 / 61.61 |
| G1 | 5 | 1 | 633 | 155.32 / 300.97 / 501.30 | 14.44 / 43.36 / 67.76 | 633 | 162.71 / 316.22 / 526.58 | 76.30 / 130.42 / 183.73 | 15.25 / 45.70 / 71.38 |
| G1 | 5 | 2 | 637 | 155.10 / 271.30 / 317.49 | 14.56 / 44.70 / 73.20 | 637 | 162.43 / 285.07 / 333.79 | 76.43 / 124.47 / 159.86 | 15.35 / 47.02 / 77.19 |
| G0 | 5 | 2 | 971 | 82.90 / 137.63 / 387.63 | 12.46 / 36.04 / 57.12 | 971 | 86.08 / 143.81 / 407.09 | 62.27 / 114.28 / 344.96 | 13.14 / 37.89 / 60.09 |
| G0 | 5 | 3 | 971 | 87.70 / 145.09 / 361.39 | 12.15 / 36.84 / 56.67 | 971 | 91.31 / 151.20 / 380.34 | 66.33 / 120.20 / 280.80 | 12.84 / 38.79 / 59.65 |
| G1 | 5 | 3 | 633 | 169.89 / 285.36 / 459.92 | 14.18 / 44.20 / 70.75 | 633 | 177.76 / 300.27 / 484.08 | 80.21 / 135.91 / 371.08 | 14.97 / 46.56 / 74.64 |
| G0 | 1 | 1 | 296 | 52.39 / 70.74 / 86.21 | 10.37 / 13.66 / 18.24 | 296 | 54.08 / 73.50 / 89.98 | 41.29 / 58.92 / 73.17 | 10.96 / 14.37 / 19.18 |
| G1 | 1 | 1 | 235 | 70.63 / 108.51 / 124.68 | 10.45 / 14.14 / 18.10 | 235 | 73.28 / 113.24 / 130.07 | 42.20 / 66.79 / 81.53 | 11.06 / 14.85 / 19.10 |
| G1 | 1 | 2 | 236 | 70.86 / 110.32 / 121.75 | 10.11 / 14.41 / 18.42 | 236 | 73.51 / 115.19 / 127.24 | 41.61 / 65.63 / 80.82 | 10.68 / 15.20 / 19.57 |
| G0 | 1 | 2 | 297 | 52.46 / 74.40 / 89.12 | 10.17 / 13.74 / 17.26 | 297 | 54.06 / 77.48 / 92.58 | 41.21 / 58.50 / 73.96 | 10.76 / 14.47 / 18.30 |
| G0 | 1 | 3 | 297 | 52.55 / 70.63 / 86.08 | 10.24 / 14.11 / 18.57 | 297 | 54.26 / 73.55 / 89.60 | 41.27 / 56.59 / 73.17 | 10.82 / 14.84 / 19.58 |
| G1 | 1 | 3 | 232 | 69.36 / 109.17 / 121.79 | 10.63 / 14.39 / 20.47 | 232 | 71.88 / 113.66 / 127.31 | 42.21 / 64.99 / 80.12 | 11.21 / 15.19 / 21.52 |
| G0 | 10 | 1 | 1421 | 121.79 / 201.22 / 410.06 | 13.81 / 60.44 / 83.99 | 1421 | 126.88 / 210.07 / 431.42 | 95.53 / 166.00 / 372.50 | 14.62 / 63.50 / 88.26 |
| G1 | 10 | 1 | 837 | 238.55 / 461.79 / 677.55 | 20.09 / 72.52 / 104.47 | 837 | 249.80 / 486.04 / 713.83 | 105.17 / 180.82 / 430.84 | 21.24 / 76.38 / 110.47 |
| G1 | 10 | 2 | 828 | 262.74 / 511.46 / 722.35 | 19.60 / 72.91 / 104.49 | 828 | 276.06 / 538.70 / 761.32 | 107.95 / 191.28 / 445.01 | 20.71 / 76.90 / 110.65 |
| G0 | 10 | 2 | 1428 | 125.53 / 211.26 / 459.83 | 13.57 / 63.29 / 86.08 | 1428 | 131.39 / 219.45 / 483.76 | 99.31 / 176.93 / 445.74 | 14.30 / 66.40 / 90.48 |
| G0 | 10 | 3 | 1423 | 120.69 / 211.84 / 318.07 | 13.48 / 59.42 / 87.08 | 1423 | 126.04 / 221.70 / 333.54 | 93.11 / 179.97 / 250.42 | 14.33 / 62.57 / 91.47 |
| G1 | 10 | 3 | 828 | 258.51 / 467.90 / 640.14 | 19.92 / 75.15 / 107.50 | 828 | 271.21 / 490.99 / 673.51 | 105.11 / 193.88 / 404.00 | 21.10 / 79.13 / 113.43 |

### API stage p95 in ms

| Arm | C | Rep | Retrieval complete | Reranker queue | Reranker compute | Packing | Admission wait | Generator dispatch | Validation complete |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| G0 | 5 | 1 | 35.34 | 0.00 | 0.00 | 3.70 | 0.05 | 37.82 | 656.63 |
| G1 | 5 | 1 | 181.49 | 81.05 | 76.72 | 3.58 | 0.04 | 182.58 | 936.13 |
| G1 | 5 | 2 | 164.83 | 74.93 | 75.57 | 4.02 | 0.04 | 166.51 | 880.22 |
| G0 | 5 | 2 | 34.25 | 0.00 | 0.00 | 3.46 | 0.05 | 36.21 | 701.41 |
| G0 | 5 | 3 | 34.25 | 0.00 | 0.00 | 3.52 | 0.04 | 36.44 | 629.50 |
| G1 | 5 | 3 | 170.32 | 74.92 | 76.98 | 3.91 | 0.04 | 171.40 | 919.39 |
| G0 | 1 | 1 | 12.89 | 0.00 | 0.00 | 2.18 | 0.03 | 14.86 | 424.10 |
| G1 | 1 | 1 | 44.54 | 0.12 | 32.22 | 3.22 | 0.04 | 47.36 | 506.19 |
| G1 | 1 | 2 | 45.85 | 0.12 | 33.24 | 2.98 | 0.04 | 48.87 | 587.68 |
| G0 | 1 | 2 | 12.80 | 0.00 | 0.00 | 2.12 | 0.04 | 15.09 | 431.98 |
| G0 | 1 | 3 | 13.64 | 0.00 | 0.00 | 2.11 | 0.03 | 15.24 | 408.39 |
| G1 | 1 | 3 | 43.99 | 0.12 | 31.98 | 3.10 | 0.04 | 47.13 | 519.03 |
| G0 | 10 | 1 | 48.09 | 0.00 | 0.00 | 4.03 | 0.04 | 51.32 | 806.41 |
| G1 | 10 | 1 | 322.55 | 202.61 | 89.35 | 4.29 | 0.05 | 324.53 | 1344.64 |
| G1 | 10 | 2 | 348.56 | 234.90 | 94.02 | 4.32 | 0.05 | 350.73 | 1372.60 |
| G0 | 10 | 2 | 49.57 | 0.00 | 0.00 | 4.36 | 0.04 | 52.00 | 849.28 |
| G0 | 10 | 3 | 49.22 | 0.00 | 0.00 | 4.34 | 0.04 | 52.37 | 803.51 |
| G1 | 10 | 3 | 319.03 | 203.21 | 91.80 | 4.33 | 0.05 | 321.32 | 1364.66 |

### Scheduler observations and device cost

| Arm | C | Rep | Mean engine queue ms | Mean engine TTFT ms | Peak running | Peak waiting | Mean tokens / iteration | Peak KV fill | Peak board MiB | Missing s | Wh / 1,000 valid |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| G0 | 5 | 1 | 0.02 | 60.33 | 5.00 | 0.00 | 156.22 | 13.36% | 16614 | 0.75 | 7.4767 |
| G1 | 5 | 1 | 0.01 | 73.39 | 5.00 | 0.00 | 135.64 | 14.57% | 17861 | 0.16 | 12.0070 |
| G1 | 5 | 2 | 0.01 | 74.94 | 5.00 | 0.00 | 136.96 | 16.38% | 17861 | 0.12 | 12.1260 |
| G0 | 5 | 2 | 0.01 | 61.73 | 5.00 | 0.00 | 155.84 | 13.69% | 16605 | 0.28 | 7.5945 |
| G0 | 5 | 3 | 0.01 | 63.43 | 5.00 | 0.00 | 155.75 | 13.47% | 16607 | 0.46 | 7.6597 |
| G1 | 5 | 3 | 0.01 | 80.07 | 5.00 | 0.00 | 132.90 | 15.67% | 17897 | 0.49 | 12.1040 |
| G0 | 1 | 1 | 0.01 | 39.63 | 1.00 | 0.00 | 38.25 | 4.29% | 16641 | 0.45 | 20.0361 |
| G1 | 1 | 1 | 0.02 | 44.11 | 1.00 | 0.00 | 36.60 | 4.67% | 17893 | 0.47 | 26.8265 |
| G1 | 1 | 2 | 0.02 | 41.43 | 1.00 | 0.00 | 36.54 | 4.67% | 17893 | 0.42 | 27.1978 |
| G0 | 1 | 2 | 0.01 | 40.56 | 1.00 | 0.00 | 38.03 | 2.91% | 16635 | 0.52 | 20.1046 |
| G0 | 1 | 3 | 0.01 | 40.11 | 1.00 | 0.00 | 38.15 | 4.29% | 16635 | 0.44 | 20.2058 |
| G1 | 1 | 3 | 0.02 | 44.18 | 1.00 | 0.00 | 36.54 | 3.85% | 17893 | 0.60 | 27.1939 |
| G0 | 10 | 1 | 0.22 | 95.23 | 10.00 | 1.00 | 307.46 | 22.48% | 16637 | 0.63 | 5.8645 |
| G1 | 10 | 1 | 0.01 | 103.99 | 10.00 | 0.00 | 256.54 | 25.45% | 17893 | 0.54 | 9.8637 |
| G1 | 10 | 2 | 0.01 | 109.41 | 10.00 | 0.00 | 254.95 | 25.78% | 17893 | 0.87 | 9.9330 |
| G0 | 10 | 2 | 0.20 | 99.53 | 10.00 | 4.00 | 310.26 | 22.76% | 16637 | 0.88 | 5.8657 |
| G0 | 10 | 3 | 0.17 | 92.74 | 10.00 | 1.00 | 310.20 | 22.26% | 16636 | 0.14 | 5.9776 |
| G1 | 10 | 3 | 0.01 | 106.91 | 10.00 | 0.00 | 258.07 | 25.51% | 17921 | 0.06 | 10.0221 |

## Delivery measurements

### Closed-loop measurements

| Arm | C | Rep | Peak | Attempts | Valid | Rejected | Other failures | Valid/s | Terminal ms | Valid-only ms | Output tokens/s | Trace |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| stream | 5 | 1 | 5 | 962 | 932 | 30 | 0 | 15.49 | 299.62 / 600.50 / 878.14 | 293.55 / 583.46 / 878.14 | 227.27 | [raw](delivery-stream-c5-r1.jsonl.gz) |
| buffer | 5 | 1 | 5 | 929 | 901 | 28 | 0 | 14.96 | 303.62 / 660.45 / 916.33 | 296.91 / 663.97 / 916.33 | 218.31 | [raw](delivery-buffer-c5-r1.jsonl.gz) |
| buffer | 5 | 2 | 5 | 980 | 949 | 31 | 0 | 15.77 | 293.99 / 560.30 / 867.07 | 289.25 / 560.58 / 867.07 | 231.92 | [raw](delivery-buffer-c5-r2.jsonl.gz) |
| stream | 5 | 2 | 5 | 979 | 949 | 30 | 0 | 15.74 | 291.20 / 572.19 / 853.75 | 286.01 / 581.97 / 853.75 | 231.19 | [raw](delivery-stream-c5-r2.jsonl.gz) |
| stream | 5 | 3 | 5 | 980 | 950 | 30 | 0 | 15.77 | 290.60 / 560.28 / 816.46 | 285.78 / 560.28 / 816.46 | 231.47 | [raw](delivery-stream-c5-r3.jsonl.gz) |
| buffer | 5 | 3 | 5 | 1003 | 971 | 32 | 0 | 16.05 | 282.83 / 605.93 / 795.62 | 278.90 / 613.71 / 795.93 | 236.52 | [raw](delivery-buffer-c5-r3.jsonl.gz) |

### Tokens, truncations and failures

| Arm | C | Rep | Terminals | Input total | Output total | Input lengths | Output lengths | Packed / reranked / output cuts | Timeout / cancellation | Measured errors | Warm-up errors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| stream | 5 | 1 | 962 | 508102 | 13676 | 451 / 842 / 1233 | 15 / 27 / 47 | 210 / 0 / 0 | 0 / 0 | missing_citation × 30 | missing_citation × 6 |
| buffer | 5 | 1 | 929 | 489829 | 13150 | 451 / 842 / 1233 | 15 / 27 / 47 | 202 / 0 / 0 | 0 / 0 | missing_citation × 28 | missing_citation × 6 |
| buffer | 5 | 2 | 980 | 516541 | 13954 | 451 / 842 / 1233 | 16 / 27 / 47 | 213 / 0 / 0 | 0 / 0 | missing_citation × 31 | missing_citation × 6 |
| stream | 5 | 2 | 979 | 516158 | 13936 | 451 / 842 / 1233 | 16 / 27 / 47 | 213 / 0 / 0 | 0 / 0 | missing_citation × 30 | missing_citation × 6 |
| stream | 5 | 3 | 980 | 516303 | 13943 | 451 / 842 / 1233 | 15 / 27 / 47 | 211 / 0 / 0 | 0 / 0 | missing_citation × 30 | missing_citation × 7 |
| buffer | 5 | 3 | 1003 | 529595 | 14313 | 451 / 842 / 1233 | 16 / 27 / 47 | 222 / 0 / 0 | 0 / 0 | missing_citation × 32 | missing_citation × 7 |

### First output and chunk arrivals

| Arm | C | Rep | Visible count | Client TTFT ms | Client inter-chunk ms | API first text count | API first text ms | Generator dispatch to text ms | API inter-chunk ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| stream | 5 | 1 | 962 | 86.08 / 138.98 / 196.23 | 12.67 / 37.26 / 58.09 | 962 | 89.70 / 145.38 / 205.71 | 66.24 / 110.09 / 146.42 | 13.37 / 39.06 / 61.23 |
| buffer | 5 | 1 | 0 | — | — | 929 | 93.80 / 141.72 / 183.38 | 68.16 / 112.84 / 145.36 | 13.67 / 38.99 / 62.09 |
| buffer | 5 | 2 | 0 | — | — | 980 | 90.38 / 138.09 / 168.34 | 66.44 / 106.04 / 134.26 | 12.38 / 38.96 / 59.27 |
| stream | 5 | 2 | 979 | 87.55 / 140.03 / 329.41 | 11.94 / 36.27 / 57.10 | 979 | 91.21 / 146.77 / 347.34 | 67.10 / 115.05 / 160.54 | 12.64 / 38.05 / 60.04 |
| stream | 5 | 3 | 980 | 87.53 / 137.36 / 397.28 | 11.69 / 36.93 / 55.32 | 980 | 91.30 / 144.00 / 418.39 | 65.46 / 113.73 / 389.32 | 12.35 / 38.94 / 58.25 |
| buffer | 5 | 3 | 0 | — | — | 1003 | 90.26 / 148.32 / 188.96 | 65.42 / 115.69 / 139.71 | 11.78 / 37.83 / 61.53 |

### API stage p95 in ms

| Arm | C | Rep | Retrieval complete | Reranker queue | Reranker compute | Packing | Admission wait | Generator dispatch | Validation complete |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| stream | 5 | 1 | 35.73 | 0.00 | 0.00 | 3.49 | 0.06 | 37.94 | 632.26 |
| buffer | 5 | 1 | 34.82 | 0.00 | 0.00 | 3.67 | 0.05 | 37.33 | 695.70 |
| buffer | 5 | 2 | 33.28 | 0.00 | 0.00 | 3.48 | 0.04 | 35.27 | 591.99 |
| stream | 5 | 2 | 35.53 | 0.00 | 0.00 | 3.72 | 0.04 | 37.62 | 602.83 |
| stream | 5 | 3 | 34.67 | 0.00 | 0.00 | 3.73 | 0.05 | 36.78 | 590.67 |
| buffer | 5 | 3 | 35.18 | 0.00 | 0.00 | 3.62 | 0.04 | 37.53 | 638.38 |

### Scheduler observations and device cost

| Arm | C | Rep | Mean engine queue ms | Mean engine TTFT ms | Peak running | Peak waiting | Mean tokens / iteration | Peak KV fill | Peak board MiB | Missing s | Wh / 1,000 valid |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| stream | 5 | 1 | 0.01 | 64.25 | 5.00 | 0.00 | 156.09 | 13.30% | 16670 | 0.61 | 7.5771 |
| buffer | 5 | 1 | 0.01 | 64.43 | 5.00 | 0.00 | 155.81 | 12.48% | 16678 | 0.40 | 7.6864 |
| buffer | 5 | 2 | 0.01 | 62.96 | 5.00 | 0.00 | 155.66 | 13.63% | 16670 | 0.34 | 7.5822 |
| stream | 5 | 2 | 0.01 | 64.23 | 5.00 | 0.00 | 155.14 | 13.25% | 16669 | 0.18 | 7.6289 |
| stream | 5 | 3 | 0.02 | 69.16 | 5.00 | 0.00 | 155.55 | 13.47% | 16669 | 0.61 | 7.6327 |
| buffer | 5 | 3 | 0.02 | 63.81 | 5.00 | 0.00 | 154.69 | 12.86% | 16665 | 0.64 | 7.5758 |

## Reproduction

Run `make bench-phase3 P1_RUN=<phase1-id> P2_RUN=<phase2-id>` on the isolated host using verified matching selections. See [manifest](manifest.json), [commands](commands.json), [checks](checks.json) and [selection](selection.json).


## Verification and limitations

The authenticated outage, client cancellation, overload and restart exercises are recorded in [faults.json](faults.json). The generator was then stopped. The retrieval index survived teardown, and both earlier quality controls were replayed. Observed startup times and memory deltas are in [starts.json](starts.json). The device delta includes the CUDA context and allocator. WSL did not expose per-process GPU accounting. The synthetic labels are conservative, with unresolved language variants left pending. This is a single-machine test with no hosted run.
