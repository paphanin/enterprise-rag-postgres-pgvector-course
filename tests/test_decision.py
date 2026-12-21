"""Invented inputs for gate tests only. No benchmark files are written."""

import unittest

from bench.decision import STAGES, decide, markdown


def _runs(candidate="B", gpu_ms=(90, 90, 90), gpu_qps=95):
    rows = []
    for c in (5, 1, 10):
        arms = ["A", candidate]
        if candidate != "B" and c == 5:
            arms.insert(1, "B")
        for rep, ms in enumerate(gpu_ms, 1):
            for arm in arms if rep % 2 else reversed(arms):
                p95, qps = (ms, gpu_qps) if arm == candidate else (100, 100)
                rows.append(dict(
                    arm=arm, concurrency=c, rep=rep, max_inflight=c,
                    precision="bf16" if arm in ("C", "D") else "fp32",
                    trace=f"{arm}-{c}-{rep}.jsonl.gz", seed=5090 + rep,
                    seconds=60, elapsed_s=60, warmup=15, errors={}, warmup_errors={},
                    attempted=qps * 60, success=qps * 60, failed=0, timed_out=0, validated_s=qps,
                    latency_ms={"p50": p95 / 2, "p95": p95, "p99": p95 + 2},
                    stages={k: {"p50": 1., "p95": 2., "p99": 3.} for k in STAGES},
                    batches={1: qps * 60},
                ))
    return rows


class TestDecision(unittest.TestCase):
    def test_inclusive_thresholds_and_gpu_fp32_anchor(self):
        for candidate in "BCD":
            decision = decide(_runs(candidate), candidate, {"passed": True})
            self.assertEqual(decision["arm"], candidate)
            self.assertEqual(decision["median_p95_ratio"], .9)
            self.assertEqual(decision["median_throughput_ratio"], .95)
            self.assertIn("B", decision["c5"])
            self.assertFalse(decision["inconsistent"])

    def test_median_of_pairs_not_ratio_of_medians(self):
        rows = _runs(gpu_ms=[80, 100, 110])
        # Denominators 100, 120, 100. Median ratio 100/120. Ratio of medians 1.
        rows[3]["latency_ms"].update(p95=120, p99=125)
        decision = decide(rows, "B", {"passed": True})
        self.assertEqual(decision["arm"], "B")
        self.assertAlmostEqual(decision["median_p95_ratio"], 100/120)
        self.assertTrue(decision["inconsistent"])
        self.assertEqual(decision["pairs_meeting_performance"], 2)

    def test_gpu_can_be_rejected_independently(self):
        for rows, passed in [
            (_runs(gpu_ms=[91, 91, 91]), True),
            (_runs(gpu_qps=94), True),
            (_runs(), False),
        ]:
            result = decide(rows, "B", {"passed": passed})
            self.assertEqual(result["arm"], "A")
        rows = _runs()
        rows[1].update(success=0, failed=5700, timed_out=5700, validated_s=0,
                       errors={"timeout": 5700}, latency_ms={}, stages={}, batches={})
        decision = decide(rows, "B", {"passed": True})
        self.assertEqual(decision["arm"], "A")
        self.assertIsNone(decision["median_p95_ratio"])

    def test_block_on_invalid_measurements(self):
        for index, changes in [
            (0, {"warmup_errors": {"timeout": 1}}),
            (1, {"warmup_errors": {"isolation": 1}}),
            (1, {"errors": {"isolation": 1}}),
            (1, {"max_inflight": 4}),
            (1, {"seed": 123}),
            (1, {"precision": "bf16"}),
            (1, {"seconds": 15}),
            (0, {"stages": {}}),
            (0, {"validated_s": 0}),
            (0, {"latency_ms": {"p50": 1, "p95": float("nan"), "p99": 2}}),
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                rows = _runs()
                rows[index].update(changes)
                decide(rows, "B", {"passed": True})
        missing_anchor = [r for r in _runs("D") if r["arm"] != "B"]
        for rows in (_runs()[:-1], _runs() + [_runs()[0]], _runs()[::-1], missing_anchor):
            with self.assertRaises(ValueError):
                decide(rows, "D" if rows is missing_anchor else "B", {"passed": True})

    def test_report_retains_raw_links_and_missing_telemetry(self):
        rows = _runs()
        rows[1]["board"] = {"sampled_wh_per_1000": 1.2345}
        decision = decide(rows, "B", {"passed": True})
        decision.update(index_device="cuda", index_batch=32)
        indexing = [dict(device="cuda", batch=32, chunks=2, truncations=0, embedding_s=1,
                         chunks_s=2, tokens_s=17, tokens=17, index_s=2, write_s=1,
                         counts={"2": 1}, snapshot="abc", peak_rss_kib=100)]
        report = dict(semantic=True, split="heldout", metrics={}, failures=[])
        comparison = dict(passed=True, regressions=[], changes=[], top1_changes=[])
        text = markdown(rows, decision, indexing, {"A": report, "B": report}, {"B": comparison})
        self.assertIn("1.2345", text)
        self.assertIn("quality-B.json", text)
        self.assertIn("comparison-B.json", text)
        self.assertIn("—", text)
        for r in rows:
            self.assertIn(r["trace"], text)
