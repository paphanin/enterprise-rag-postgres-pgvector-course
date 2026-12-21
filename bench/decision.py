"""Predefined paired Phase 1 decision and an independently readable report."""

from math import isclose, isfinite
from statistics import median

from bench import quality

REPS = (1, 2, 3)
STAGES = ("queue", "tokenizer", "embedding", "pool", "sql", "serialization")


def _check_run(row):
    if row["errors"].get("isolation") or row["warmup_errors"].get("isolation"):
        raise ValueError("Isolation failure invalidates the entire experiment")
    c = row["concurrency"]
    if row["seconds"] != 60 or row["warmup"] != 15 or row["elapsed_s"] < 59.999:
        raise ValueError("Not a full timed comparison")
    if not 1 <= row["max_inflight"] <= c or c == 5 and row["max_inflight"] != 5:
        raise ValueError("Invalid peak concurrency")
    attempted, valid, failed = row["attempted"], row["success"], row["failed"]
    if (attempted <= 0 or min(valid, failed, row["timed_out"]) < 0
            or valid + failed != attempted or sum(row["errors"].values()) != failed
            or row["timed_out"] > failed or not isfinite(row["elapsed_s"])
            or not isclose(row["validated_s"], valid / row["elapsed_s"])):
        raise ValueError("Inconsistent HTTP counts or wall-clock denominator")
    if valid:
        p = row["latency_ms"]
        if not 0 < p["p50"] <= p["p95"] <= p["p99"] < float("inf"):
            raise ValueError("Invalid latency percentiles")
        for name in STAGES:
            ms = row["stages"][name]
            if not 0 <= ms["p50"] <= ms["p95"] <= ms["p99"] < float("inf"):
                raise ValueError(f"Invalid {name} percentiles")
    if row["arm"] == "A" and (failed or row["warmup_errors"]):
        raise ValueError("CPU control failed")


def _validate(timings, candidate):
    if candidate not in ("B", "C", "D"):
        raise ValueError("A full comparison requires a selected GPU candidate")
    matrix = {}
    order = {}
    for row in timings:
        _check_run(row)
        c, rep, arm = row["concurrency"], row["rep"], row["arm"]
        matrix[arm, c, rep] = row
        order.setdefault((c, rep), []).append(arm)
    expected = {}
    for c in (1, 5, 10):
        arms = ["A", "B", candidate] if c == 5 and candidate != "B" else ["A", candidate]
        for rep in REPS:
            expected[c, rep] = arms if rep % 2 else arms[::-1]
    if order != expected:
        raise ValueError("Incomplete, duplicate or incorrectly ordered paired runs")
    if len({row["trace"] for row in timings}) != len(timings):
        raise ValueError("Repeated timing trace")
    for rep in REPS:
        if len({row["seed"] for row in timings if row["rep"] == rep}) != 1:
            raise ValueError("Unmatched workload seeds")
    for arm in {row["arm"] for row in timings}:
        precision = {row["precision"] for row in timings if row["arm"] == arm}
        allowed = {"fp32", "bf16"} if arm == "D" else {"bf16" if arm == "C" else "fp32"}
        if len(precision) != 1 or not precision <= allowed:
            raise ValueError("Inconsistent query precision")
    return matrix


def decide(timings, candidate, comparison):
    """Require measured, ordered pairs. A rejected candidate remains reportable."""
    try:
        matrix = _validate(timings, candidate)
        quality_passed = comparison["passed"]
        if not isinstance(quality_passed, bool):
            raise ValueError("Missing quality verdict")
    except (KeyError, TypeError) as exc:
        raise ValueError("Incomplete performance or quality evidence") from exc

    pairs = []
    for rep in REPS:
        cpu, gpu = matrix["A", 5, rep], matrix[candidate, 5, rep]
        a = cpu["latency_ms"]["p95"]
        b = gpu["latency_ms"].get("p95") if gpu["success"] else None
        ratio = b / a if b is not None else None
        retention = gpu["validated_s"] / cpu["validated_s"]
        pairs.append(dict(
            rep=rep, cpu_p95_ms=a, candidate_p95_ms=b,
            p95_delta_ms=b - a if b is not None else None, p95_ratio=ratio,
            cpu_validated_s=cpu["validated_s"], candidate_validated_s=gpu["validated_s"],
            throughput_ratio=retention,
            meets_performance=ratio is not None and ratio <= .90 and retention >= .95,
        ))

    # Median of within-pair ratios preserves pairing despite host load drift.
    complete = all(p["p95_ratio"] is not None for p in pairs)
    latency = median(p["p95_ratio"] for p in pairs) if complete else None
    retention = median(p["throughput_ratio"] for p in pairs)
    reliability = all(not (r["failed"] or r["warmup_errors"]) for r in timings if r["arm"] == candidate)
    checks = {
        "error-free candidate": reliability,
        "held-out quality": quality_passed,
        "at least 10% lower paired p95": complete and latency <= .90,
        "at least 95% throughput retained": retention >= .95,
    }
    failures = [label for label, passed in checks.items() if not passed]
    selected = "A" if failures else candidate
    met = sum(p["meets_performance"] for p in pairs)
    c5 = {}
    for arm in sorted({"A", "B", candidate}):
        rows = [matrix[arm, 5, i] for i in REPS]
        c5[arm] = {
            "p95_ms": median(r["latency_ms"]["p95"] for r in rows) if all(r["success"] for r in rows) else None,
            "validated_s": median(r["validated_s"] for r in rows),
        }
    return {
        "c5": c5, "arm": selected, "candidate": candidate,
        "reason": ("Retain CPU because the following criteria failed — " + ", ".join(failures) + "."
                   if failures else "The GPU candidate passed reliability, quality and both performance thresholds."),
        "gates": checks, "pairs": pairs, "pairs_meeting_performance": met,
        "inconsistent": met in (1, 2) or not complete,
        "median_p95_ratio": latency, "median_throughput_ratio": retention,
        "median_p95_delta_ms": median(p["p95_delta_ms"] for p in pairs) if complete else None,
    }


def _n(x, fmt=".2f"):
    return format(x, fmt) if x is not None else "—"


def _memory(data):
    return " / ".join(_n(data[k] / 2**20 if k in data else None, ".1f")
                      for k in ("peak_allocated", "peak_reserved"))


def _counts(items):
    return ", ".join(f"{k} × {v}" for k, v in sorted(items.items())) or "—"


def _index(rows):
    lines = [
        "## Offline indexing", "",
        "FP32 with one chunk per document. Load is separate. Encoding includes packing, "
        "tokenization, inference and return to host memory. Total runs through commit. "
        "Replay checks idempotence and is excluded from clean comparisons.", "",
        "| Device | Batch cap | Chunks | Truncated | Load s | Encode s | Chunks/s | Tokens/s | "
        "Write s | Total s | Peak RSS MiB | CUDA allocated / reserved MiB |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        for label, r in [("", row), (" replay", row.get("repeat"))]:
            if not r:
                continue
            lines.append(
                f"| {r['device']}{label} | {r['batch']} | {r['chunks']} | {r['truncations']} | "
                f"{_n(r.get('load_s'))} | {r['embedding_s']:.3f} | {r['chunks_s']:.1f} | "
                f"{r['tokens_s']:.0f} | {r['write_s']:.3f} | {r['index_s']:.3f} | "
                f"{r['peak_rss_kib']/1024:.1f} | {_memory(r)} |"
            )
    lines += ["", "The snapshot prefixes below identify full hashes in [indexing.json](indexing.json).", ""]
    for r in rows:
        lines.append(f"- {r['device']} batch {r['batch']} used {r['tokens']} input tokens. "
                     f"Observed board peak including load was {_n(r.get('board_peak_mib_including_load'), '.0f')} MiB. "
                     f"Snapshot `{r['snapshot'][:16]}`. Actual batch size × calls were {_counts(r['counts'])}.")
    return lines


def _performance(rows):
    lines = [
        "## Live POST /search", "",
        "One warm API worker and one fixed FP32 index. A uses CPU FP32. B uses GPU FP32. "
        "C uses GPU BF16 if supported. D, if present, uses up to five queries per batch "
        "with at most 2 ms of added wait. [Profiles](profiles.json) record the precision. "
        "The comparison baseline is A on the same implementation. The original course "
        "has no equivalent E5 path.", "",
        "Each repetition uses synchronized closed-loop clients, a 15 s warm-up and 60 s "
        "of new dispatches. Each client follows its seeded development sequence. Rates "
        "divide validated successes by wall time through the last response, including "
        "time spent on failures. Latency includes response reading and validation. "
        "Percentiles use nearest rank among successes only. The rows follow execution "
        "order. See [timings.json](timings.json) and the linked compressed traces.", "",
        "| Arm | C | Rep | Peak | Attempted | Valid | Failed | Timeout | Valid/s | "
        "p50 ms | p95 ms | p99 ms | Trace |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    errors = []
    for r in rows:
        p = r["latency_ms"]
        lines.append(
            f"| {r['arm']} {r['precision']} | {r['concurrency']} | {r['rep']} | {r['max_inflight']} | "
            f"{r['attempted']} | {r['success']} | {r['failed']} | {r['timed_out']} | {r['validated_s']:.2f} | "
            f"{_n(p.get('p50'))} | {_n(p.get('p95'))} | {_n(p.get('p99'))} | [{r['trace']}]({r['trace']}) |"
        )
        for name in ("errors", "warmup_errors"):
            if r[name]:
                errors.append(f"- Failed run `{r['trace']}` had {name} of {_counts(r[name])}.")
    lines += ["", *(errors or ["No HTTP errors in measured or warm-up windows."]), "",
              "### Stage diagnostics", "",
              "Independent p95 times in ms. Tokenization falls within embedding. Do not "
              "sum percentiles. Batch counts weight each validated request once.", "",
              "| Arm | C | Rep | Queue | Tokenizer | Embedding | Pool | SQL | Serialization | "
              "Batch size × requests |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for r in rows:
        stages = " | ".join(_n(r["stages"].get(k, {}).get("p95"), ".3f") for k in STAGES)
        lines.append(f"| {r['arm']} | {r['concurrency']} | {r['rep']} | {stages} | {_counts(r['batches'])} |")
    return lines


def _resource(rows):
    lines = [
        "### GPU resource cost", "",
        "Model memory is the process high-water mark. Board power and used memory "
        "include other consumers and idle draw even in CPU runs. The sampler targets "
        "500 ms intervals. Trapezoidal integration skips gaps of at least one second. "
        "Energy is reported for at least 90% coverage without extrapolating missing "
        "samples. Dashes indicate unavailable readings. No electricity tariff, "
        "whole-machine energy or host CPU utilization was measured.", "",
        "| Arm | C | Rep | CUDA allocated / reserved MiB | Board peak MiB | Unsampled s | "
        "GPU Wh / 1,000 validated searches |", "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        b = r.get("board", {})
        lines.append(
            f"| {r['arm']} | {r['concurrency']} | {r['rep']} | {_memory(r.get('model_memory', {}))} | "
            f"{_n(b.get('peak_used_mib'), '.0f')} | {_n(b.get('unsampled_s'))} | "
            f"{_n(b.get('sampled_wh_per_1000'), '.4f')} |"
        )
    return lines


def _quality(reports, comparisons):
    lines = [
        "## Fixed held-out sweep", "",
        "The following search modes share one index. All language directions have "
        "their own rows. The control follows the same evaluation protocol as each "
        "candidate. This sweep does not count timed HTTP traffic.",
    ]
    for arm, report in sorted(reports.items()):
        lines += ["", f"### [Profile {arm}](quality-{arm}.json)", "", quality.markdown(report)]
        if arm == "A":
            continue
        comp = comparisons[arm]
        status = "passed" if comp["passed"] else "failed"
        lines += [
            f"[{arm} against A](comparison-{arm}.json) {status} the quality gate. "
            f"{len(comp['changes'])} case and ranking combinations changed their IDs "
            f"or scores, including {len(comp['top1_changes'])} first-result changes.", "",
        ]
        for m in comp["regressions"]:
            lines.append(f"- Regression in {m['mode']} {m['group']}. Recall@5 changed by "
                         f"{m['recall_at_5']:+.4f} and MRR@5 by {m['mrr_at_5']:+.4f}.")
        for change in comp["top1_changes"]:
            lines.append(f"- `{change['id']}` ({change['direction']}, {change['mode']}) "
                         f"changed from `{change['before']}` to `{change['after']}` "
                         f"({change['verdict']}).")
    return lines


def markdown(timings, decision, indexing, quality_reports, comparisons):
    selected, candidate = decision["arm"], decision["candidate"]
    c5 = decision["c5"]
    choice = c5[selected]
    improvement = decision["median_p95_ratio"]
    device, size = decision["index_device"], decision["index_batch"]
    index = next(row for row in indexing if row["device"] == device and row["batch"] == size)
    lines = [
        "# Phase 1 retrieval decision", "",
        f"**Index on {device.upper()} at batch cap {size} and serve with {selected}.** "
        f"The selected index took {index['index_s']:.3f} s through commit at "
        f"{index['chunks_s']:.1f} embedding-only chunks/s. At five clients the selected "
        f"service delivered a median p95 of {choice['p95_ms']:.2f} ms and "
        f"{choice['validated_s']:.2f} validated searches/s. {decision['reason']}", "",
        "Indexing uses the shortest full FP32 commit time. Each clean indexing setting "
        "has a single observation. The serving decision uses the same winning stored "
        "vectors for every query encoder. These synthetic local tests carry no traffic "
        "or availability guarantee. No hosting was requested or tested. Hosted spend "
        "remains unverified.", "",
        "## Five-client promotion test", "",
        "The proposed 250 ms p95 budget is separate from the relative decision. "
        "The candidate must have a median within-pair p95 ratio at most 0.90 and a "
        "median throughput ratio at least 0.95, pass reliability and lose no pooled "
        "hybrid Recall@5, MRR@5 or previously correct first hit. A median of ratios "
        "need not equal the ratio of medians.", "",
        "| Rep | CPU p95 ms | " + candidate + " p95 ms | Change ms | Change % | CPU/s | "
        + candidate + "/s | Retained throughput | Both performance criteria |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for pair in decision["pairs"]:
        ratio = pair["p95_ratio"]
        delta = _n((ratio - 1) * 100 if ratio is not None else None, "+.2f")
        lines.append(
            f"| {pair['rep']} | {pair['cpu_p95_ms']:.2f} | {_n(pair['candidate_p95_ms'])} | "
            f"{_n(pair['p95_delta_ms'], '+.2f')} | {delta} | {pair['cpu_validated_s']:.2f} | "
            f"{pair['candidate_validated_s']:.2f} | {pair['throughput_ratio']:.2%} | "
            f"{'yes' if pair['meets_performance'] else 'no'} |"
        )
    lines += [
        "", f"Median paired p95 change was {_n(decision['median_p95_delta_ms'], '+.2f')} ms "
        f"({_n(improvement - 1 if improvement is not None else None, '+.2%')}). "
        f"Median throughput retained was {decision['median_throughput_ratio']:.2%}. "
        f"{decision['pairs_meeting_performance']}/3 pairs met both performance criteria. "
        + ("**Inconsistent or incomplete pair outcomes.**" if decision["inconsistent"] else
           "All three pairs gave the same performance verdict."), "",
    ]
    for arm, result in c5.items():
        lines.append(f"- {arm} had median p95 {_n(result['p95_ms'])} ms and "
                     f"{result['validated_s']:.2f} validated searches/s.")
    lines += [
        "", *_index(indexing), "", *_performance(timings), "", *_resource(timings),
        "", *_quality(quality_reports, comparisons), "", "## Reproduction", "",
        "Use the source revision, machine description, fingerprints and workload rules "
        "in [manifest.json](manifest.json). Run `make bench-phase1` on the isolated host. "
        "See the [commands](commands.json), [frozen schedule](frozen.json), "
        "[reference index](reference.json), [integration results](integration.json), "
        "[checks](checks.json) and [selection](selection.json). The development pilots "
        "are separate from the reported timed comparisons.", "",
    ]
    return "\n".join(lines)
