"""Compare generator scheduling, live upstream paths and delivery independently."""
from math import isclose, isfinite
from statistics import median

from bench import grounding
from bench.decision import REPS, _counts, _n
from bench.generation_load import REJECTIONS

ENGINE = ("S1", "S10")
PATH = ("G0", "G1")
DELIVERY = ("stream", "buffer")


def _validate(r):
    duration = r["elapsed_s"]
    if (r["warmup"] != 15 or r["seconds"] != 60 or not isfinite(duration)
            or duration < 59.999 or r["max_inflight"] != r["concurrency"]):
        raise ValueError("Incomplete timed window or concurrency")
    if r["stream"] != (r["arm"] != "buffer") or r["seed"] != 5090 + r["rep"]:
        raise ValueError("Mismatched delivery or request sequence")
    if (r["invalid_citations"] or r["fallbacks"] or
            any(issues.get(k) for issues in (r["errors"], r["warmup_errors"])
                for k in ("fallback", "isolation", "accepted_invalid_citation", "wrong_arm"))):
        raise ValueError("Invalid arm, tenant or accepted citation")
    if (r["terminal"] != r["success"] + r["rejected"] or r["attempted"] <= 0
            or r["success"] + r["failed"] != r["attempted"]
            or sum(r["errors"].values()) != r["failed"]
            or sum(r["rejections"].values()) != r["rejected"]
            or sum(r["transport_errors"].values()) + r["rejected"] != r["failed"]
            or not isclose(r["validated_s"], r["success"] / duration)
            or not isclose(r["output_tokens_s"], r["output_tokens"] / duration)
            or not r["terminal"] <= r["prompt_tokens"] <= 1984 * r["terminal"]
            or not r["success"] <= r["output_tokens"] <= 64 * r["terminal"]):
        raise ValueError("Inconsistent generation counts")
    if r["stream"]:
        if not r["success"] <= r["ttft_count"] <= r["terminal"]:
            raise ValueError("Missing client text timestamps")
    elif r["ttft_ms"] or r["ttft_count"] or r["inter_chunk_ms"]:
        raise ValueError("Buffered client cannot measure streaming TTFT")
    for key, count in (("terminal_latency_ms", r["terminal"]), ("latency_ms", r["success"]),
                       ("ttft_ms", r["ttft_count"])):
        p = r[key]
        if count and not 0 <= p["p50"] <= p["p95"] <= p["p99"] < float("inf"):
            raise ValueError("Invalid percentiles")
    if not r["terminal"] or r["terminal_latency_ms"]["p95"] <= 0:
        raise ValueError("No terminal p95 for paired comparison")


def _compare(rows, arms):
    clients = (5,) if arms == DELIVERY else (5, 1, 10)
    schedule = [(c, rep, arm) for c in clients for rep in REPS
                for arm in (arms if rep % 2 else arms[::-1])]
    if [(r["concurrency"], r["rep"], r["arm"]) for r in rows] != schedule:
        raise ValueError("Incomplete, duplicate or incorrectly ordered paired runs")
    if len({r["trace"] for r in rows}) != len(rows):
        raise ValueError("Repeated timing trace")
    for row in rows:
        _validate(row)
    reliable = {
        arm: all(not (r["transport_errors"] or r["timed_out"] or r["cancellations"]
                      or set(r["warmup_errors"]) - REJECTIONS) for r in rows if r["arm"] == arm)
        for arm in arms
    }
    if not reliable[arms[0]]:
        raise ValueError("Broken control")
    matrix = dict(zip(schedule, rows, strict=True))
    pairs = []
    for c in clients:
        for rep in REPS:
            a, b = (matrix[c, rep, arm] for arm in arms)
            pa, pb = (r["terminal_latency_ms"]["p95"] for r in (a, b))
            pairs.append(dict(concurrency=c, rep=rep, p95_delta_ms=pb - pa, p95_ratio=pb / pa,
                              validated_delta_s=b["validated_s"] - a["validated_s"],
                              output_delta_s=b["output_tokens_s"] - a["output_tokens_s"]))
    c5 = {}
    for arm in arms:
        sample = [matrix[5, rep, arm] for rep in REPS]

        def mid(*keys):
            values = sample
            for key in keys:
                values = [(v or {}).get(key) for v in values]
            return median(values) if None not in values else None

        c5[arm] = dict(p95_ms=mid("terminal_latency_ms", "p95"),
                       valid_p95_ms=mid("latency_ms", "p95"), validated_s=mid("validated_s"),
                       ttft_ms=mid("ttft_ms", "p95"), output_tokens_s=mid("output_tokens_s"),
                       peak_board_mib=max((r.get("board", {}).get("peak_used_mib") or 0
                                           for r in sample)) or None,
                       wh_per_1000=mid("board", "sampled_wh_per_1000"))
    target = [p for p in pairs if p["concurrency"] == 5]
    return dict(c5=c5, reliable=reliable, pairs=pairs,
                median_p95_ratio=median(p["p95_ratio"] for p in target),
                median_p95_delta_ms=median(p["p95_delta_ms"] for p in target),
                median_validated_delta_s=median(p["validated_delta_s"] for p in target))


def select_engine(rows):
    result = _compare(rows, ENGINE)
    a, b = (result["c5"][arm] for arm in ENGINE)
    if not result["reliable"]["S10"]:
        arm, reason = "S1", "S10 failed the reliability requirement."
    elif a["validated_s"] != b["validated_s"]:
        arm = "S10" if b["validated_s"] > a["validated_s"] else "S1"
        reason = f"{arm} delivered higher median validated throughput at five clients."
    elif b["p95_ms"] < a["p95_ms"]:
        arm, reason = "S10", "Throughput tied and S10 had lower median terminal p95."
    else:
        arm, reason = "S1", "Throughput tied and S1 had equal or lower median terminal p95."
    return dict(**result, arm=arm, reason=reason, sequences=10 if arm == "S10" else 1)


def select_path(rows, quality):
    result = _compare(rows, PATH)
    control, candidate = (quality[k] for k in PATH)
    expected = list(grounding.references("heldout"))
    for report in (control, candidate):
        if (report["split"] != "heldout" or report["fingerprint"] != grounding.fingerprint()
                or [q["id"] for q in report["cases"]] != expected
                or report["accepted_invalid_ids"] or report["task_failures"]):
            raise ValueError("Missing or unsafe held-out answer evidence")
        for numerator, denominator, metric in (("supported", "answerable", "supported_accuracy"),
                                               ("correct_abstentions", "unanswerable", "abstention_rate")):
            if (not 0 <= report[numerator] <= report[denominator] or not report[denominator]
                    or not isclose(report[numerator] / report[denominator], report[metric])):
                raise ValueError("Invalid held-out rates")
    comparison = grounding.compare(control, candidate)
    deltas = comparison["delta_supported_accuracy"], comparison["delta_abstention_rate"]
    ratio = result["median_p95_ratio"]
    arm = "G0"
    if not result["reliable"]["G1"]:
        reason = "G1 failed the reliability requirement."
    elif min(deltas) < 0:
        lost = [s for s, d in zip(("supported accuracy", "correct abstention"), deltas) if d < 0]
        reason = "G1 reduced " + " and ".join(lost) + "."
    elif max(deltas) > 0:
        if ratio > 1.25:
            reason = ("G1 improved quality but added over 25% to paired p95. "
                      "Keep G0 pending a latency decision.")
        else:
            arm = "G1"
            reason = "G1 improved quality within the 25% latency allowance."
    elif ratio < 1:
        arm, reason = "G1", "Quality tied and G1 had lower paired terminal p95."
    else:
        reason = "Quality tied and G0 had equal or lower paired terminal p95."
    return dict(**result, **comparison, arm=arm, reason=reason)


def _percentiles(r, key, fmt=".2f"):
    p = r.get(key) or {}
    return " / ".join(format(p[k], fmt) for k in ("p50", "p95", "p99")) if p else "—"


def _change(d):
    return (f"At five clients the median paired terminal p95 change was "
            f"{d['median_p95_delta_ms']:+.2f} ms ({d['median_p95_ratio'] - 1:+.2%}). "
            f"The median paired throughput change was {d['median_validated_delta_s']:+.2f} validated/s.")


def _comparison(d):
    first, second = d["c5"]
    yield f"**{second} compared with {first}.** {_change(d)}"
    yield ""
    yield ("| Arm at C=5 | Terminal p95 ms | Valid p95 ms | Valid/s | Output tokens/s | "
           "Client TTFT p95 ms | Peak board MiB | GPU Wh / 1,000 valid |")
    yield "|---|" + "---:|" * 7
    for arm, r in d["c5"].items():
        yield (f"| {arm} | {r['p95_ms']:.2f} | {_n(r['valid_p95_ms'])} | {r['validated_s']:.2f} | "
               f"{r['output_tokens_s']:.2f} | {_n(r['ttft_ms'])} | {_n(r['peak_board_mib'], '.0f')} | "
               f"{_n(r['wh_per_1000'], '.4f')} |")
    a, b = d["c5"][first], d["c5"][second]
    if a["wh_per_1000"] is not None and b["wh_per_1000"] is not None:
        yield ""
        yield (f"The difference in median board energy was {b['wh_per_1000'] - a['wh_per_1000']:+.4f} "
               "Wh per 1,000 validated completions.")
    yield ""
    yield "| C | Rep | Terminal p95 change ms | Change % | Valid/s change | Output tokens/s change |"
    yield "|---:|" + "---:|" * 5
    for p in d["pairs"]:
        yield (f"| {p['concurrency']} | {p['rep']} | {p['p95_delta_ms']:+.2f} | "
               f"{p['p95_ratio'] - 1:+.2%} | {p['validated_delta_s']:+.2f} | {p['output_delta_s']:+.2f} |")


def _details(rows, direct=False):
    yield "### Closed-loop measurements"
    yield ""
    yield ("| Arm | C | Rep | Peak | Attempts | Valid | Rejected | Other failures | Valid/s | "
           "Terminal ms | Valid-only ms | Output tokens/s | Trace |")
    yield "|---|" + "---:|" * 11 + "---|"
    for r in rows:
        yield (f"| {r['arm']} | {r['concurrency']} | {r['rep']} | {r['max_inflight']} | "
               f"{r['attempted']} | {r['success']} | {r['rejected']} | "
               f"{r['failed'] - r['rejected']} | {r['validated_s']:.2f} | "
               f"{_percentiles(r, 'terminal_latency_ms')} | {_percentiles(r, 'latency_ms')} | "
               f"{r['output_tokens_s']:.2f} | [raw]({r['trace']}) |")
    yield ""
    yield "### Tokens, truncations and failures"
    yield ""
    yield ("| Arm | C | Rep | Terminals | Input total | Output total | Input lengths | Output lengths | "
           "Packed / reranked / output cuts | Timeout / cancellation | Measured errors | Warm-up errors |")
    yield "|---|" + "---:|" * 9 + "---|---|"
    for r in rows:
        yield (f"| {r['arm']} | {r['concurrency']} | {r['rep']} | {r['terminal']} | "
               f"{r['prompt_tokens']} | {r['output_tokens']} | {_percentiles(r, 'prompt_lengths', 'd')} | "
               f"{_percentiles(r, 'output_lengths', 'd')} | {r['truncations']} / {r['rerank_truncations']} / "
               f"{r['output_truncations']} | {r['timed_out']} / {r['cancellations']} | "
               f"{_counts(r['errors'])} | {_counts(r['warmup_errors'])} |")
    yield ""
    yield "### First output and chunk arrivals"
    yield ""
    yield ("| Arm | C | Rep | Visible count | Client TTFT ms | Client inter-chunk ms | "
           "API first text count | API first text ms | Generator dispatch to text ms | API inter-chunk ms |")
    yield "|---|" + "---:|" * 9
    for r in rows:
        yield (f"| {r['arm']} | {r['concurrency']} | {r['rep']} | {r['ttft_count']} | "
               f"{_percentiles(r, 'ttft_ms')} | {_percentiles(r, 'inter_chunk_ms')} | "
               f"{r['server_ttft_count']} | {_percentiles(r, 'server_ttft_ms')} | "
               f"{_percentiles(r, 'generation_ttft_ms')} | {_percentiles(r, 'server_inter_chunk_ms')} |")
    if not direct:
        yield ""
        yield "### API stage p95 in ms"
        yield ""
        yield ("| Arm | C | Rep | Retrieval complete | Reranker queue | Reranker compute | Packing | "
               "Admission wait | Generator dispatch | Validation complete |")
        yield "|---|" + "---:|" * 9
        for r in rows:
            stages = ("retrieval_ms", "rerank_queue_ms", "rerank_compute_ms", "pack_ms",
                      "queue_ms", "generator_dispatch_ms", "validation_ms")
            cells = " | ".join(_n(r[k].get("p95")) for k in stages)
            yield f"| {r['arm']} | {r['concurrency']} | {r['rep']} | {cells} |"
    yield ""
    yield "### Scheduler observations and device cost"
    yield ""
    yield ("| Arm | C | Rep | Mean engine queue ms | Mean engine TTFT ms | Peak running | "
           "Peak waiting | Mean tokens / iteration | Peak KV fill | Peak board MiB | Missing s | Wh / 1,000 valid |")
    yield "|---|" + "---:|" * 11
    for r in rows:
        engine, board = r.get("engine_metrics") or {}, r.get("board") or {}
        cells = " | ".join(_n(engine.get(k)) for k in
                           ("mean_queue_ms", "mean_ttft_ms", "max_running", "max_waiting",
                            "mean_tokens_per_engine_iteration"))
        yield (f"| {r['arm']} | {r['concurrency']} | {r['rep']} | {cells} | "
               f"{_n(engine.get('max_kv_fraction'), '.2%')} | "
               f"{_n(board.get('peak_used_mib'), '.0f')} | {_n(board.get('unsampled_s'))} | "
               f"{_n(board.get('sampled_wh_per_1000'), '.4f')} |")


def markdown(engine_rows, path_rows, delivery_rows, quality, engine, path):
    delivery = _compare(delivery_rows, DELIVERY)
    choice = path["arm"]
    selected, scores = path["c5"][choice], quality[choice]
    lines = [
        "# Phase 3 local generation decision", "",
        f"**Use {engine['arm']} with {choice}.** At five clients this full path reached a median "
        f"terminal p95 of {selected['p95_ms']:.2f} ms and {selected['validated_s']:.2f} validated "
        f"answers/s. On held-out questions it supported {scores['supported']}/{scores['answerable']} "
        f"answers and correctly abstained on {scores['correct_abstentions']}/{scores['unanswerable']} "
        f"unanswerable cases. {path['reason']}", "",
        "The generator is Qwen3-4B-Instruct-2507 in BF16 on the local RTX 5090. The profiles "
        "reserve 4 GiB of KV cache, disable prefix caching and share the 2,048-token context, "
        "64-token output cap, temperature zero and seed 5090. All traffic is synthetic.", "",
        "## 3A · Fixed prompts", "",
        f"**Select {engine['arm']} with a limit of {engine['sequences']} scheduled sequences.** "
        f"{engine['reason']} S1 schedules one sequence at a time. S10 allows up to ten. "
        "Client concurrency is independent of this limit. This [generator-only comparison](3a.json) "
        "replays frozen token arrays directly to vLLM with the upstream models stopped. "
        "Validation checks complete nonempty outputs and usage. No answer-grounding score is inferred.", "",
        *_comparison(engine), "",
        "## 3B · Live retrieval and generation", "",
        "G0 uses the Phase 1 encoder and index. G1 adds the Phase 2 reranker at the same "
        "candidate depth. Both stream the live [full-path measurements](3b.json) with the selected "
        "scheduler. Neither arm receives cached retrieval or generated answers.", "",
        f"G1 changed supported accuracy by {path['delta_supported_accuracy'] * 100:+.2f} percentage "
        f"points and correct abstention by {path['delta_abstention_rate'] * 100:+.2f} points. "
        "Promotion requires no loss in either rate. An improvement permits at most 25% more "
        "paired terminal p95. A quality tie favors lower paired terminal p95. "
        f"{len(path['changes'])} held-out cases changed outcome. {path['reason']}", "",
        *_comparison(path), "",
        f"## Delivery on {choice}", "",
        "The [delivery comparison](delivery.json) repeats the same full path at C=5. Streaming "
        "makes provisional text visible before validation. Only the final event earns completion "
        "credit. Buffered responses expose no streaming TTFT.", "",
        *_comparison(delivery), "",
    ]
    for arm in PATH:
        lines += [f"## [{arm} held-out score table](quality-{arm}.json)", "",
                  grounding.markdown(quality[arm]), ""]
    lines += [
        "## Reading the traces", "",
        "Each pair alternates order across three repetitions. Per-client sequences share a seed "
        "within each repetition. A 15 s warm-up precedes 60 s of measured dispatches. Rates use "
        "wall time through drain. All slash-separated distributions are nearest-rank p50 / p95 / p99. "
        "Five-client summaries take medians across repetitions except peak memory. Relative changes "
        "use medians of within-pair ratios. Dashes mark missing or inapplicable readings.", "",
        "Terminal latency covers dispatch through validation, including rejected outputs. A rejection "
        "is a task failure. Only successful validations enter valid-only latency and validated rate. "
        "Usage counts include rejected terminal responses. A valid answer can still be unsupported. "
        "The separate fixed-size held-out sweep assesses evidence and facts. Timeouts and observed "
        "cancellations count separately. See the [fault drills](faults.json) for injected failures.", "",
        "Client TTFT starts at dispatch and ends with the first visible text. API first text starts "
        "at request arrival. Generator dispatch to text isolates the upstream wait. Inter-chunk "
        "intervals include all observed gaps between text chunks. A chunk may contain multiple tokens. "
        "Retrieval completion, generator dispatch and validation are elapsed times from API arrival. "
        "Packing and admission are durations. Never sum the stage percentiles.", "",
        "Engine means and peak running or waiting requests cover warm-up, measurement and drain. "
        "Mean tokens per scheduler iteration can include prefill. Sampled active requests do not "
        "establish the exact kernel batch size. GPU board measurements include "
        "idle draw and other consumers. The 500 ms sampler skips gaps of at least one second and "
        "integrates covered intervals only when coverage reaches 90%. Energy is per 1,000 validated "
        "completions. No tariff or whole-machine power is assumed.", "",
    ]
    for title, rows, direct in (("3A", engine_rows, True), ("3B", path_rows, False),
                                ("Delivery", delivery_rows, False)):
        lines += [f"## {title} measurements", "", *_details(rows, direct), ""]
    lines += ["## Reproduction", "",
              "Run `make bench-phase3 P1_RUN=<phase1-id> P2_RUN=<phase2-id>` on the isolated host "
              "using verified matching selections. See [manifest](manifest.json), [commands](commands.json), "
              "[checks](checks.json) and [selection](selection.json).", ""]
    return "\n".join(lines)
