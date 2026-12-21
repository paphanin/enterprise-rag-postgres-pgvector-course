"""Matched Phase 2 ranking and latency gates. Never pool ranking labels with HTTP traffic."""
from math import isfinite
from statistics import median

from bench.decision import REPS, STAGES, _check_run, _counts, _memory, _n

CLIENTS = (5, 1, 10)
RERANK_STAGES = ("rerank_queue", "rerank_compute")


def _validate(rows, quality):
    if quality.get("split", "heldout") != "heldout":
        raise ValueError("Only held-out ranking scores can determine promotion")
    if quality["depth"] not in (10, 20) or quality["batch"] not in (1, 8):
        raise ValueError("Unknown frozen development configuration")
    for key in ("delta_ndcg", "delta_recall"):
        if type(quality[key]) not in (float, int) or not -1 <= quality[key] <= 1:
            raise ValueError(f"Invalid held-out {key}")

    expected = [(c, rep, arm) for c in CLIENTS for rep in REPS
                for arm in (("R0", "R1") if rep % 2 else ("R1", "R0"))]
    if [(r["concurrency"], r["rep"], r["arm"]) for r in rows] != expected:
        raise ValueError("Missing, duplicate or out-of-order paired measurements")
    if len({r["trace"] for r in rows}) != len(rows):
        raise ValueError("Duplicate timing trace")
    for r in rows:
        _check_run(r)
        if r["precision"] != "fp32" or r["seed"] != 5090 + r["rep"]:
            raise ValueError("Changed encoder precision or query sequence")
        if any(type(r[k]) not in (int, float) or not isfinite(r[k]) or r[k] < 0 or r[k] % 1
               for k in ("fallbacks", "rerank_truncations")):
            raise ValueError("Invalid reranker counts")
        if r["fallbacks"] > r["failed"] or r["fallbacks"] != r["errors"].get("fallback", 0):
            raise ValueError("A fallback cannot count as a validated reranked search")
        if r["arm"] == "R0":
            if r["failed"] or r["warmup_errors"] or r["rerank_truncations"] or r["fallbacks"]:
                raise ValueError("Broken R0 control")
            if any(r["stages"].get(k, {}).get("p99", 0) for k in RERANK_STAGES):
                raise ValueError("Reranker active in control")
        elif r["success"]:
            for k in RERANK_STAGES:
                ms = r["stages"][k]
                if not 0 <= ms["p50"] <= ms["p95"] <= ms["p99"] or not isfinite(ms["p99"]):
                    raise ValueError(f"Invalid {k} percentiles")
    return dict(zip(expected, rows, strict=True))


def _paired(r0, r1):
    base = r0["latency_ms"]["p95"]
    candidate = r1["latency_ms"].get("p95") if r1["success"] else None
    return dict(
        rep=r0["rep"], concurrency=r0["concurrency"], r0_p95_ms=base, r1_p95_ms=candidate,
        p95_ratio=candidate / base if candidate is not None else None,
        p95_delta_ms=candidate - base if candidate is not None else None,
        throughput_ratio=r1["validated_s"] / r0["validated_s"],
        throughput_delta=r1["validated_s"] - r0["validated_s"],
    )


def _median(values):
    data = list(values)
    return median(data) if None not in data else None


def decide(timings, quality):
    """Incomplete evidence blocks the checkpoint. A measured loss retains the control."""
    try:
        matrix = _validate(timings, quality)
    except (KeyError, TypeError) as exc:
        raise ValueError("Missing or malformed Phase 2 evidence") from exc
    pairs = [_paired(matrix[c, rep, "R0"], matrix[c, rep, "R1"])
             for c in CLIENTS for rep in REPS]
    target = [p for p in pairs if p["concurrency"] == 5]
    ratio = _median(p["p95_ratio"] for p in target)
    met = sum(p["p95_ratio"] is not None and p["p95_ratio"] <= 1.25 for p in target)
    gates = {
        "macro nDCG@5 gain of at least 0.02": quality["delta_ndcg"] >= .02,
        "preserved pooled Recall@5": quality["delta_recall"] >= 0,
        "median paired C=5 p95 increase at most 25%": ratio is not None and ratio <= 1.25,
        "error-free normal runs including warm-up": all(
            not (r["failed"] or r["warmup_errors"] or r["fallbacks"]) for r in timings),
    }
    failed = [label for label, passed in gates.items() if not passed]
    c5 = {}
    for arm in ("R0", "R1"):
        rows = [matrix[5, rep, arm] for rep in REPS]
        c5[arm] = dict(
            p95_ms=_median(r["latency_ms"].get("p95") if r["success"] else None for r in rows),
            validated_s=median(r["validated_s"] for r in rows),
            peak_board_mib=max((r.get("board", {}).get("peak_used_mib", 0) for r in rows)) or None,
            wh_per_1000=_median(r.get("board", {}).get("sampled_wh_per_1000") for r in rows),
        )
    return dict(
        arm="R0" if failed else "R1", gates=gates,
        reason=("R1 missed these requirements — " + ", ".join(failed) + "." if failed else
                "R1 passed both ranking gates, the latency limit and the reliability checks."),
        depth=quality["depth"], batch=quality["batch"], delta_ndcg=quality["delta_ndcg"],
        delta_recall=quality["delta_recall"], pairs=pairs, c5=c5, median_p95_ratio=ratio,
        median_p95_delta_ms=_median(p["p95_delta_ms"] for p in target),
        median_throughput_ratio=median(p["throughput_ratio"] for p in target),
        pairs_meeting_latency=met, inconsistent=met in (1, 2) or ratio is None,
    )


def _change(ratio):
    return _n(ratio - 1 if ratio is not None else None, "+.2%")


def _http(rows):
    yield "## Live POST /search"
    yield ""
    yield ("Each pair uses the same seeded per-client sequence on the frozen Phase 1 index. "
           "The API performs live retrieval for every request. There is no candidate replay or "
           "generator in the HTTP test. The synchronized clients warm up for 15 s, dispatch "
           "for 60 s and drain outstanding requests. Rates divide validated searches by elapsed "
           "time through drain. Dispatch-to-validation latency uses nearest rank on successes. "
           "Fallbacks count as failures. The fallback rate denominator is all measured attempts.")
    yield ""
    yield ("| Arm | C | Rep | Peak | Attempts | Valid | Failed | Timeout | Fallbacks | Rate | "
           "Passage truncations | Valid/s | p50 ms | p95 ms | p99 ms | Trace |")
    yield "|---|" + "---:|" * 14 + "---|"
    failures = []
    for r in rows:
        latencies = " | ".join(_n(r["latency_ms"].get(k)) for k in ("p50", "p95", "p99"))
        yield (f"| {r['arm']} | {r['concurrency']} | {r['rep']} | {r['max_inflight']} | "
               f"{r['attempted']} | {r['success']} | {r['failed']} | {r['timed_out']} | "
               f"{r['fallbacks']} | {r['fallbacks'] / r['attempted']:.3%} | "
               f"{r['rerank_truncations']} | {r['validated_s']:.2f} | {latencies} | "
               f"[trace]({r['trace']}) |")
        for label, key in (("Warm-up", "warmup_errors"), ("Measured", "errors")):
            if r[key]:
                failures.append(f"- {label} failures in `{r['trace']}` were {_counts(r[key])}.")
    yield ""
    yield from failures or ["No failures during warm-up or measurement."]


def _diagnostics(rows):
    yield "## Stage p95 and GPU use"
    yield ""
    yield ("Each stage has its own distribution in milliseconds. Encoding includes tokenization. "
           "Stage percentiles cannot be added. Dashes indicate disabled stages or missing telemetry.")
    yield ""
    yield ("| Arm | C | Rep | Encoder queue | Tokenizer | Encoding | Pool | SQL | Serialization | "
           "Reranker queue | Reranker compute |")
    yield "|---|" + "---:|" * 10
    for row in rows:
        stages = " | ".join(_n(row["stages"].get(key, {}).get("p95"), ".3f")
                            for key in STAGES + RERANK_STAGES)
        yield f"| {row['arm']} | {row['concurrency']} | {row['rep']} | {stages} |"
    yield ""
    yield ("CUDA allocation and reservation are process peaks. Board samples include idle draw and "
           "other device consumers. The 500 ms sampler uses trapezoidal integration, skips gaps "
           "of at least 1 s and reports energy only at 90% or greater coverage. Missing intervals "
           "are not extrapolated. These are GPU-only readings without a tariff.")
    yield ""
    yield ("| Arm | C | Rep | Peak allocated / reserved MiB | Peak board MiB | Unsampled s | "
           "Wh / 1,000 validated searches |")
    yield "|---|" + "---:|" * 6
    for row in rows:
        board = row.get("board", {})
        yield (f"| {row['arm']} | {row['concurrency']} | {row['rep']} | "
               f"{_memory(row.get('model_memory', {}))} | {_n(board.get('peak_used_mib'), '.0f')} | "
               f"{_n(board.get('unsampled_s'))} | {_n(board.get('sampled_wh_per_1000'), '.4f')} |")


def markdown(timings, quality, decision):
    from bench.ranking import markdown as ranking_report

    d = decision
    lines = [
        "# Phase 2 multilingual reranking", "",
        f"**Select {d['arm']} for the next phase.** {d['reason']} "
        f"R1 changed macro nDCG@5 by {d['delta_ndcg']:+.4f} and pooled Recall@5 by "
        f"{d['delta_recall']:+.4f}. At five clients the median paired p95 change was "
        f"{_n(d['median_p95_delta_ms'], '+.2f')} ms ({_change(d['median_p95_ratio'])}). "
        f"Validated throughput changed by {_change(d['median_throughput_ratio'])}.", "",
        f"Both arms use the Phase 1 FP32 query encoder and the same {d['depth']}-document "
        f"candidate depth for five results. R0 keeps the original order. R1 scores pairs in "
        f"BF16 with BGE reranker v2-m3 and a batch cap of {d['batch']}. Development choices "
        "were frozen before the held-out sweep.", "",
        "## Five-client decision", "",
        "| Arm | Median p95 ms | Median valid/s | Peak board MiB | Median Wh / 1,000 |",
        "|---|---:|---:|---:|---:|",
    ]
    for arm, r in d["c5"].items():
        lines.append(f"| {arm} | {_n(r['p95_ms'])} | {_n(r['validated_s'])} | "
                     f"{_n(r['peak_board_mib'], '.0f')} | {_n(r['wh_per_1000'], '.4f')} |")
    lines += ["", *(f"- **{'Pass' if ok else 'Fail'}** {gate}" for gate, ok in d["gates"].items()), "",
              "Changes below compare R1 with R0 within the same repetition. The decision takes "
              "the median of the three C=5 ratios before rounding. "
              f"{d['pairs_meeting_latency']}/3 pairs met the latency limit."
              + (" The pair outcomes were mixed or incomplete." if d["inconsistent"] else ""), "",
              "| C | Rep | R0 p95 ms | R1 p95 ms | Change ms | Change % | Change valid/s | Throughput change |",
              "|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for p in d["pairs"]:
        lines.append(f"| {p['concurrency']} | {p['rep']} | {p['r0_p95_ms']:.2f} | "
                     f"{_n(p['r1_p95_ms'])} | {_n(p['p95_delta_ms'], '+.2f')} | "
                     f"{_change(p['p95_ratio'])} | {p['throughput_delta']:+.2f} | "
                     f"{_change(p['throughput_ratio'])} |")
    lines += ["", "## Fixed candidate results", "", ranking_report(quality), "",
              *_http(timings), "", *_diagnostics(timings), "",
              "## Reproduction", "",
              "Use the verified Phase 1 run ID with `make bench-phase2 P1_RUN=<id>` on the isolated "
              "RTX 5090. See the [manifest](manifest.json), [control replay](replay.json), "
              "[development sweep](ranking-dev.json), [held-out scores](ranking-heldout.json), "
              "[raw timings](timings.json), [checks](checks.json) and [selection](selection.json). "
              "The results apply to this local synthetic workload.", ""]
    return "\n".join(lines)
