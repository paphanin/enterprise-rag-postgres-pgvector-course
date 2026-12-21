"""Synthetic inputs for decision rules only. These tests write no benchmark evidence."""
from copy import deepcopy
import json
import unittest
from uuid import UUID

from app.generation import ABSTAIN, validate
from bench import decision3 as decision, grounding
from bench.generation_load import _summary


def percentiles(ms):
    return dict(p50=ms / 2, p95=ms, p99=ms + 1)


def measurements(arms, pairs=((100, 110),) * 3, rates=(1, 2)):
    rows = []
    for c in ((5,) if arms == decision.DELIVERY else (5, 1, 10)):
        for rep, p95 in enumerate(pairs, 1):
            for index in ((0, 1) if rep % 2 else (1, 0)):
                arm = arms[index]
                count = rates[index] * 60
                stream = arm != "buffer"
                row = dict(arm=arm, concurrency=c, rep=rep, seed=5090 + rep, warmup=15,
                           seconds=60, max_inflight=c, elapsed_s=60., stream=stream,
                           attempted=count, success=count, failed=0, validated_s=rates[index],
                           latency_ms=percentiles(p95[index]), errors={}, warmup_errors={},
                           trace=f"{arm}-{rep}-{c}.jsonl.gz", timed_out=0, fallbacks=0,
                           rerank_truncations=0)
                data = dict(latency=p95[index], prompt_tokens=130, output_tokens=10,
                            ms={"ttft_ms": 12} if stream else {})
                _summary(row, [data] * count, 60.)
                rows.append(row)
    return rows


def scores(miss=None):
    answers = {}
    for key, label in grounding.references("heldout").items():
        target = label["document_id"]
        if key == miss:
            answers[key] = dict(validate("Rejected [unknown]", {}), sources={})
        elif target == "-":
            answers[key] = dict(validate(ABSTAIN, {}), sources={})
        else:
            short = UUID(target).hex[:12]
            sources = {short: target}
            text = label["reference"] + f" [{short}]"
            answers[key] = dict(validate(text, sources), sources=sources)
    return grounding.evaluate("heldout", answers)


class GenerationDecision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.high = scores()
        cls.low = scores("alder-cup-en")
        cls.less_abstention = scores("unknown-lamp")

    def test_scheduler_objective_and_tie(self):
        result = decision.select_engine(measurements(decision.ENGINE))
        self.assertEqual((result["arm"], result["sequences"]), ("S10", 10))
        tie = measurements(decision.ENGINE, rates=(1, 1))
        self.assertEqual(decision.select_engine(tie)["arm"], "S1")
        bad = measurements(decision.ENGINE)
        bad[1]["warmup_errors"] = {"timeout": 1}
        self.assertEqual(decision.select_engine(bad)["arm"], "S1")

    def test_quality_improvement_latency_limit_uses_matched_repetitions(self):
        quality = dict(G0=self.low, G1=self.high)
        # Ratio of medians would exceed the limit at 130 / 100.
        rows = measurements(decision.PATH, ((100, 125), (200, 130), (80, 140)))
        chosen = decision.select_path(rows, quality)
        self.assertEqual(chosen["median_p95_ratio"], 1.25)
        self.assertEqual(chosen["arm"], "G1")
        rows[1]["terminal_latency_ms"] = percentiles(126)
        result = decision.select_path(rows, quality)
        self.assertEqual(result["arm"], "G0")
        self.assertIn("latency decision", result["reason"])

    def test_tie_prefers_faster_but_neither_rate_can_drop(self):
        rows = measurements(decision.PATH, ((100, 95),) * 3)
        for a, b, arm in ((self.high, self.high, "G1"), (self.high, self.low, "G0"),
                          (self.low, self.less_abstention, "G0"), (self.less_abstention, self.high, "G1")):
            self.assertEqual(decision.select_path(rows, dict(G0=a, G1=b))["arm"], arm)
        self.assertEqual(decision.select_path(
            measurements(decision.PATH), dict(G0=self.high, G1=self.high))["arm"], "G0")

    def test_rejections_affect_throughput_and_terminal_latency(self):
        rows = measurements(decision.PATH)
        for r in rows:
            if r["arm"] == "G1":
                r.update(success=114, failed=6, rejected=6, validated_s=114/60,
                         rejections={"invalid_citation": 6}, errors={"invalid_citation": 6},
                         latency_ms=percentiles(75), terminal_latency_ms=percentiles(150))
        result = decision.select_path(rows, dict(G0=self.high, G1=self.high))
        self.assertTrue(result["reliable"]["G1"])
        self.assertEqual(result["arm"], "G0")
        self.assertEqual(result["c5"]["G1"]["valid_p95_ms"], 75)
        self.assertEqual(result["c5"]["G1"]["p95_ms"], 150)

    def test_invalid_pairs_are_blocked(self):
        for changes in [dict(stream=False), dict(invalid_citations=1), dict(fallbacks=1),
                        dict(seed=222), dict(seconds=4), dict(warmup_errors={"isolation": 1}),
                        dict(terminal=999), dict(output_tokens_s=99), dict(max_inflight=2),
                        dict(ttft_count=0), dict(terminal_latency_ms=percentiles(float("nan")))]:
            rows = measurements(decision.ENGINE)
            rows[1].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                decision.select_engine(rows)
        rows = measurements(decision.ENGINE)
        for invalid in (rows[:-1], rows[::-1], rows + rows):
            with self.assertRaises(ValueError):
                decision.select_engine(invalid)
        for changes in [dict(split="dev"), dict(fingerprint="drift"), dict(accepted_invalid_ids=1),
                        dict(cases=[]), dict(task_failures=1), dict(supported_accuracy=0)]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                decision.select_path(measurements(decision.PATH), dict(G0=self.high, G1=self.high | changes))

    def test_report_keeps_arms_separate_and_buffered_has_no_ttft(self):
        a, b, d = map(measurements, (decision.ENGINE, decision.PATH, decision.DELIVERY))
        a[0]["engine_metrics"] = {"mean_ttft_ms": 45.67}
        b[0]["board"] = {"sampled_wh_per_1000": .8765}
        quality = dict(G0=self.high, G1=self.low)
        engine, path = decision.select_engine(a), decision.select_path(b, quality)
        json.dumps([engine, path], allow_nan=False)
        report = decision.markdown(a, b, d, quality, engine, path)
        for text in ("3a.json", "3b.json", "quality-G0.json", "quality-G1.json",
                     "delivery.json", "45.67", "0.8765", "faults.json", "—"):
            self.assertIn(text, report)
        for row in a + b + d:
            self.assertIn(row["trace"], report)
        invalid = deepcopy(d)
        invalid[1].update(ttft_ms=percentiles(50), ttft_count=1)
        with self.assertRaises(ValueError):
            decision.markdown(a, b, invalid, quality, engine, path)
