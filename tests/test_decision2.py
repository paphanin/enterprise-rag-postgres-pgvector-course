"""Synthetic gate inputs only. No model, network, benchmark file or DB is needed."""
import json
import unittest
from unittest.mock import patch

from bench.decision2 import RERANK_STAGES, STAGES, decide, markdown

QUALITY = dict(depth=20, batch=8, delta_ndcg=.02, delta_recall=0)


def runs(pairs=((100, 125),) * 3):
    rows = []
    for c in (5, 1, 10):
        for rep, (base, candidate) in enumerate(pairs, 1):
            for arm in (("R0", "R1") if rep % 2 else ("R1", "R0")):
                ms = base if arm == "R0" else candidate
                stages = STAGES if arm == "R0" else STAGES + RERANK_STAGES
                rows.append(dict(
                    arm=arm, concurrency=c, rep=rep, max_inflight=c, seed=5090 + rep,
                    precision="fp32", trace=f"{arm}-{c}-{rep}.jsonl.gz",
                    warmup=15, seconds=60, elapsed_s=60., attempted=600, success=600,
                    failed=0, timed_out=0, errors={}, warmup_errors={}, validated_s=10,
                    latency_ms=dict(p50=ms / 2, p95=ms, p99=ms + 1),
                    stages={k: dict(p50=.5, p95=1, p99=1.5) for k in stages},
                    fallbacks=0, rerank_truncations=0,
                ))
    return rows


class RerankDecision(unittest.TestCase):
    def test_inclusive_gates_and_rejection(self):
        d = decide(runs(), QUALITY)
        self.assertEqual(d["arm"], "R1")
        self.assertEqual(d["median_p95_ratio"], 1.25)
        self.assertEqual(d["median_p95_delta_ms"], 25)
        self.assertEqual(len(d["pairs"]), 9)
        for miss in [dict(delta_ndcg=.01999), dict(delta_recall=-.001)]:
            self.assertEqual(decide(runs(), QUALITY | miss)["arm"], "R0")
        self.assertEqual(decide(runs(((100, 126),) * 3), QUALITY)["arm"], "R0")

    def test_pairing_survives_drift_and_flags_a_split(self):
        # Ratio of medians would be 130/100, but the paired median is 1.20.
        rows = runs(((100, 120), (200, 130), (80, 140)))
        result = decide(rows, QUALITY)
        self.assertEqual(result["median_p95_ratio"], 1.2)
        self.assertTrue(result["inconsistent"])
        self.assertEqual(result["pairs_meeting_latency"], 2)
        self.assertEqual(result["arm"], "R1")

    def test_fallback_in_any_window_disqualifies_r1(self):
        for index in (1, 7, 13):
            rows = runs()
            rows[index]["warmup_errors"] = {"fallback": 1}
            self.assertEqual(decide(rows, QUALITY)["arm"], "R0")
            rows[index].update(warmup_errors={}, errors={"fallback": 1}, fallbacks=1,
                               success=599, failed=1, validated_s=599 / 60)
            self.assertEqual(decide(rows, QUALITY)["arm"], "R0")

    def test_total_candidate_failure_is_reportable(self):
        rows = runs()
        rows[1].update(latency_ms={}, stages={}, failed=600, success=0, timed_out=600,
                       errors={"timeout": 600}, validated_s=0)
        result = decide(rows, QUALITY)
        self.assertEqual(result["arm"], "R0")
        self.assertIsNone(result["median_p95_ratio"])
        self.assertIsNone(result["c5"]["R1"]["p95_ms"])
        json.dumps(result, allow_nan=False)

    def test_block_on_broken_measurements(self):
        for i, edits in [
            (0, {"warmup_errors": {"timeout": 1}}),
            (1, {"warmup_errors": {"isolation": 1}}),
            (1, {"precision": "bf16"}), (3, {"seed": 123}),
            (0, {"seconds": 30}), (1, {"fallbacks": 1}), (0, {"max_inflight": 4}),
            (1, {"trace": "R0-5-1.jsonl.gz"}), (1, {"validated_s": 999}),
            (1, {"stages": runs()[0]["stages"]}), (0, {"stages": runs()[1]["stages"]}),
        ]:
            with self.subTest(i=i, edits=edits), self.assertRaises(ValueError):
                rows = runs()
                rows[i].update(edits)
                decide(rows, QUALITY)
        for rows in (runs()[:-1], runs()[::-1], runs() + runs()):
            with self.assertRaises(ValueError):
                decide(rows, QUALITY)
        for invalid in ({}, QUALITY | dict(delta_ndcg=float("nan")), QUALITY | dict(batch=9),
                        QUALITY | dict(split="dev")):
            with self.assertRaises(ValueError):
                decide(runs(), invalid)

    def test_report_includes_all_traces_and_energy(self):
        rows = runs()
        rows[1].update(board=dict(sampled_wh_per_1000=1.2345, peak_used_mib=1234),
                       rerank_truncations=12, errors={"fallback": 3}, fallbacks=3,
                       success=597, failed=3, validated_s=597 / 60)
        with patch("bench.ranking.markdown", return_value="Score table"):
            report = markdown(rows, QUALITY, decide(rows, QUALITY))
        for item in ("1.2345", "1234", "Score table", "0.500%", "fallback × 3", "R0", "—"):
            self.assertIn(item, report)
        for row in rows:
            self.assertIn(row["trace"], report)
