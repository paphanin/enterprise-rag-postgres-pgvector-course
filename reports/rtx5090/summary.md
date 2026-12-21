# Building and Benchmarking a Reliable Multilingual RAG System on a Single GPU

**Local choice for five concurrent clients** — index with multilingual E5 small on CUDA FP32 at a batch cap of 128, serve queries with the same weights in batches of up to five with at most 2 ms added wait, keep the reranker off, and serve Qwen3-4B-Instruct-2507 BF16 with ten vLLM scheduler slots. Offer streaming for early provisional text. Use only the terminal event for downstream decisions.

**The multilingual quality limit matters.** The selected path received strict support credit on 37/76 answerable questions, abstained correctly on 18/18 controls and made two unsupported claims. No English-to-Thai question earned support credit. The measurements justify a local configuration choice. They do not establish that the system is ready for unattended use.

## Independent checkpoints

Browse the sealed runs for [retrieval](phase-1/20261221T125505Z-f381d753/), [reranking](phase-2/20261221T134420Z-20e3a9fd/) and [generation](phase-3/20261221T143614Z-7c46c3e1/).

| Stage | Local gate | Measured decision | Immutable evidence |
| --- | --- | --- | --- |
| 1 · Indexing | Passed | CUDA cap 128 processed 2,619.4 chunks/s for embedding alone and 1,024 chunks through commit in 1.078 s. CUDA cap 32 took 1.127 s, CPU 32 took 15.713 s. The two GPU caps were close and each clean setting had one trial. | [Report](phase-1/20261221T125505Z-f381d753/summary.md) · [Raw indexing](phase-1/20261221T125505Z-f381d753/indexing.json) |
| 1 · Search | Passed | Batched GPU FP32 delivered 27.25 ms p95 and 218.39 valid searches/s. CPU FP32 reached 54.05 ms and 104.75/s. Median paired p95 fell 49.59%. | [Selection](phase-1/20261221T125505Z-f381d753/selection.json) · [Timings](phase-1/20261221T125505Z-f381d753/timings.json) |
| 2 · Reranking | Passed, candidate rejected | BGE increased nDCG@5 from 0.7332 to 0.8109 and Recall@5 from 0.8026 to 0.8158. Search p95 rose from 27.67 to 201.62 ms. Keep R0. | [Report](phase-2/20261221T134420Z-20e3a9fd/summary.md) · [Selection](phase-2/20261221T134420Z-20e3a9fd/selection.json) · [Paired scores](phase-2/20261221T134420Z-20e3a9fd/ranking-heldout.json) |
| 3A · Generator alone | Passed | S10 delivered 18.26 validated completions/s and 521.16 ms p95, versus S1 at 5.56/s and 1,282.26 ms. | [Prompts](phase-3/20261221T143614Z-7c46c3e1/prompts.json) · [Timings](phase-3/20261221T143614Z-7c46c3e1/3a.json) · [Scheduler](phase-3/20261221T143614Z-7c46c3e1/selection-3a.json) |
| 3B · Full service | Passed, G1 rejected | G0 finished at 622.98 ms terminal p95 and 15.55 valid answers/s. G1 finished at 872.16 ms and 9.54/s. Supported accuracy and correct abstention tied. | [Report](phase-3/20261221T143614Z-7c46c3e1/summary.md) · [Selection](phase-3/20261221T143614Z-7c46c3e1/selection.json) · [Timings](phase-3/20261221T143614Z-7c46c3e1/3b.json) |

Numbers in the online rows are the medians of three C=5 repetitions. Each controlled pair alternated order, with 15 s warm-up, 60 s measured dispatches and a drain. The full reports also show C=1 and C=10. A separate fixed-size quality sweep kept each arm's denominator identical. Phase 3 uses terminal completion latency including rejections and credits throughput only to validated completions. The contracts differ between stages. Do not combine these ratios into a pipeline speedup.

In the [separate C=5 delivery tests](phase-3/20261221T143614Z-7c46c3e1/delivery.json), stream p95 to visible text was 138.98 ms. Terminal p95 was 572.19 ms streamed and 605.93 ms buffered. Throughput was 15.74 and 15.77 valid answers/s respectively. The order of completion latencies varied across pairs. A buffered client has no streaming TTFT.

## Negative results and limits

- BF16 query encoding lost 0.00658 pooled hybrid MRR@5 and 0.04167 on Thai queries against English documents. Both GPU FP32 quality sweeps matched the CPU ranking. English keyword search alone had overall Recall@5 of 0.2105. The English full-text configuration is a weak control for Thai.
- The Phase 2 source-cluster bootstrap interval for the nDCG change was +0.0369 to +0.1273. The measured paired C=5 p95 penalty was +629.97%, far above the 25% ceiling. Eleven of twelve English queries against Thai documents missed the relevant document at depth 10. Reranking recovered the only available target. The synthetic corpus contains many English inventory distractors and only one labelled relevant document per answerable question.
- In the main 3B C=5 measurements, G0 rejected 90/2,903 requests for missing citations. G1 rejected 178/1,903 for invalid or missing citations. Neither path accepted an out-of-context ID, fell back or experienced transport failures or timeouts. These failures are preserved separately from the held-out quality sweep. A valid citation can still support the wrong fact.
- The [G0 quality review](phase-3/20261221T143614Z-7c46c3e1/quality-G0.json) counted 15 false abstentions, 2 unsupported claims and 22 pending responses. [G1](phase-3/20261221T143614Z-7c46c3e1/quality-G1.json) had 14, 4 and 21 respectively. With both paths a Thai answer said Monday where the source said Tuesday. Three Thai questions received entirely English answers on both paths. The [review queue](review-pending.md) includes all 43 pending responses from 24 questions. No unresolved answer was credited. No human bilingual review took place.
- The selected G0 full path used a median 7.59 sampled GPU Wh per 1,000 validated answers. This includes idle board draw and excludes unsampled periods, under a minimum 90% coverage rule. The [cost ledger](../../docs/costs.md) keeps provider estimates separate. Whole-machine energy and hosted billing are unmeasured.
- The original upstream course at `6386207` had three passing unit tests, no E5 store and no comparable measured baseline. The pinned E5 controls use the same new code and data. The course image needs no ML packages. The encoder image reuses the pinned CUDA distribution in a separate container and virtual environment. No language model process ran in the first two comparisons.
- The host inventory was taken before the existing GPU service was paused, so the Phase 1 manifest reflects its initial memory use. The isolated [in-container forward pass](phase-1/20261221T125505Z-f381d753/environment-B.json) records the actual available GPU memory during testing. [Cold startup](verification/20261221-212402-qwen/sanity.json) initially refused a connection before readiness. A [startup guard](verification/20261221-212831-answer/failure.log) caught an inherited ingestion credential. The authenticated overlay clears it, and the [rerun](verification/20261221-213048-answer/G0.json) succeeded.

## Validation and reproduction

The host was Windows 11 with Ubuntu 24.04 on WSL 2, AMD Ryzen 9 9950X, NVIDIA GeForce RTX 5090, driver 610.88, Docker Desktop and Python 3.12. The experiment used original synthetic data with two fictional tenants. [Trace audit](trace-audit.json) verifies the counts and measured percentiles across 81 full timed windows. [Integration](phase-3/20261221T143614Z-7c46c3e1/integration.json) covers a real schema upgrade, isolation under reuse and load, slow dependencies, authenticated rollback and fresh restore. [Generation faults](phase-3/20261221T143614Z-7c46c3e1/faults.json) include cancellation, 24 bounded rejections under 40 simultaneous calls, and a successful search while the generator was down. Recovery through a warmed answer took 148.86 seconds. Both preceding compatibility sweeps passed after teardown, with the original index intact.

Run the following from the repository root on the same isolated machine. The commands use Ubuntu Make and Windows Python because Docker Desktop's Ubuntu CLI integration was disabled. On Linux with Docker available replace `python.exe` with `python3`. Do not interrupt unrelated GPU users. Only specify run IDs from the local checkout.

```bash
P1=20261221T125505Z-f381d753
P2=20261221T134420Z-20e3a9fd
P3=20261221T143614Z-7c46c3e1
# Audit the existing selections without benchmarking
make PYTHON=python.exe bench-5090 P1_RUN="$P1" P2_RUN="$P2" P3_RUN="$P3"
# Independent reruns create new attempts
make PYTHON=python.exe bench-phase1
make PYTHON=python.exe bench-phase2 P1_RUN="$P1"
make PYTHON=python.exe bench-phase3 P1_RUN="$P1" P2_RUN="$P2"
# An additional CPU-only baseline is intentionally incomplete
python.exe -m bench.phase1 --cpu-only
```

The public tags are `rtx5090-phase1-$P1`, `rtx5090-phase2-$P2`, `rtx5090-phase3-$P3`. Each tag includes the source and results for that phase. The public copy replaces absolute Windows paths with portable paths in the command logs and manifests. The [provenance map](public-metadata.json) ties the original Git revisions and selection digests to the public ones. The public manifests and selections use the corresponding public source commits and updated checksums. The original verification logs still refer to the local digests. A Git attributes file preserves byte-for-byte checkouts and archives on Windows. All source files, measurements, decisions, model revisions and data are unchanged.

See the [retrieval runbook](../../docs/benchmark.md), [generation and teardown commands](../../docs/generation.md), [scoring rules](../../docs/grounding.md), [migrations](../../docs/storage.md) and [operations](../../docs/operations.md).

After the isolated runs, the original vLLM container was restarted and reported healthy. A final `make smoke-phase1 smoke-phase2 smoke-phase3` with Windows Python 3.12 under WSL passed all 79 unit tests and the real database integration suite. The five-client smoke check validated 40 requests with no failures or leaks.

The default course, private deployment, rollback and restore were tested locally. The original local validation did not include GitHub Actions. The source and results are published on the `rtx5090` branch. No container images were published. Hosting is pending an approved account, region, access policy, spending limit and deletion date. No hosting approval is needed to reproduce the local experiment.
