"""Reranking contract tests. No model downloads, Torch or device are needed."""

from concurrent.futures import CancelledError, ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from threading import Event
from time import monotonic
from unittest import TestCase
from unittest.mock import Mock

from app.dispatch import Busy
from app.rerank import (
    Candidate, FakeScorer, NoOp, QueryTooLong, Reranker, TransientError, _prepare_inputs, rank_rows,
)


def row(i, text="garden", **updates):
    return {"document_id": f"d{i}", "chunk_id": f"c{i}", "content": text,
            "score": 1 / (60 + i), **updates}


class RankingTests(TestCase):
    def test_disabled_without_ml_imports(self):
        subprocess.run(
            [sys.executable, "-S", "-c", "import sys; from app.rerank import NoOp; "
             "NoOp().rank('test', [], 5, float('inf')); "
             "assert not {'torch','transformers'} & sys.modules.keys()"],
            check=True, cwd=Path(__file__).resolve().parents[1], timeout=10,
        )
        rows = [row(1), row(2)]
        self.assertEqual(NoOp().rank("test", rows, 1, monotonic() + 1)[0], rows[:1])
        self.assertNotIn("reranker_score", rows[0])

    def test_mixed_text_stable_ties_empty_and_short(self):
        rows = [row(1), row(2, "สวนดอกไม้"), row(3, "Visit the สวน today")]
        before = deepcopy(rows)
        ranked, stats = rank_rows(FakeScorer(), "สวน", rows)
        self.assertEqual([r["document_id"] for r in ranked], ["d2", "d3", "d1"])
        self.assertEqual([r["reranker_score"] for r in ranked], [1, 1, 0])
        self.assertEqual(ranked[0]["score"], rows[1]["score"])
        self.assertEqual(rows, before)
        self.assertEqual(stats["fallback"], 0)
        self.assertEqual(rank_rows(Mock(), "สวน", [])[0], [])

    def test_best_chunk_and_deterministic_duplicate_tie(self):
        rows = [row(1, "discard", chunk_id="z"), row(1, chunk_id="c"), row(1, chunk_id="c"),
                row(1, chunk_id="a", score=0.0)]
        ranked, _ = rank_rows(FakeScorer(), "discard", rows)
        self.assertEqual([r["chunk_id"] for r in ranked], ["c"])

    def test_out_of_order_keyed_reassembly_and_truncation_count(self):
        scorer = Mock()
        scorer.score.side_effect = lambda query, pairs: (
            [(p.chunk_id, int(p.document_id[1:])) for p in reversed(pairs)], 1
        )
        for batch, sizes in [(1, [1] * 19), (8, [8, 8, 3])]:
            scorer.reset_mock()
            ranked, stats = rank_rows(scorer, "q", [row(i) for i in range(19)], batch_size=batch)
            self.assertEqual([r["document_id"] for r in ranked], [f"d{i}" for i in range(18, 13, -1)])
            self.assertEqual([len(c.args[1]) for c in scorer.score.call_args_list], sizes)
            self.assertEqual(stats["rerank_truncations"], len(sizes))

    def test_fail_closed_on_mixed_tenants_ids_and_malformed_scores(self):
        for rows in ([row(1, tenant_id="a"), row(2, tenant_id="b")],
                     [row(1), row(2, chunk_id="c1")], [row(1, score=float("nan"))]):
            with self.assertRaises(ValueError):
                rank_rows(FakeScorer(), "q", rows)
        scorer = Mock()
        for invalid in [[], [("c9", 1)], [("c1", 1), ("c1", 2)],
                        *[[("c1", v)] for v in (float("nan"), float("inf"), None, True, "1")]]:
            scorer.score.return_value = invalid, 0
            with self.assertRaises(ValueError):
                rank_rows(scorer, "q", [row(1)])

    def test_truncate_only_passage_or_reject(self):
        class Raw(dict):
            def sequence_ids(self, i):
                return [None] + [0] * query_length + [None, None] + [1] * 600 + [None]

        tokenizer = Mock()
        tokenizer.pad.side_effect = lambda data, **kwargs: data
        for query_length in [3, 508]:
            ids = [0] + [7] * query_length + [2, 2] + [8] * 600 + [2]
            tokenizer.return_value = Raw(input_ids=[ids], attention_mask=[[1] * len(ids)])
            pairs = [Candidate("doc", "id", "passage")]
            if query_length == 508:
                with self.assertRaises(QueryTooLong):
                    _prepare_inputs(tokenizer, "long", pairs)
            else:
                inputs, truncated = _prepare_inputs(tokenizer, "short", pairs)
                self.assertEqual(inputs["input_ids"][0], ids[:511] + [2])
                self.assertEqual(len(inputs["attention_mask"][0]), 512)
                self.assertEqual(truncated, 1)


class QueueTests(TestCase):
    def setUp(self):
        self.started, self.release = Event(), Event()
        self.calls = []

        def score(query, pairs):
            self.calls.append(query)
            if query == "block":
                self.started.set()
                self.release.wait(3)
            if query == "transient":
                raise TransientError
            if query == "invalid":
                return [], 0
            return FakeScorer().score(query, pairs)

        self.scorer = Mock()
        self.scorer.score.side_effect = score
        self.ranker = Reranker(self.scorer, capacity=2, wait_ms=80, batch_size=1, allow_fallback=True)
        self.executor = ThreadPoolExecutor(max_workers=2)
        self.addCleanup(self.ranker.close)
        self.addCleanup(self.executor.shutdown)
        self.addCleanup(self.release.set)

    def test_deadlines_capacity_recovery_and_no_late_dispatch(self):
        running = self.executor.submit(self.ranker.rank, "block", [row(1), row(2)], 1,
                                       monotonic() + .25)
        self.assertTrue(self.started.wait(1))
        with self.assertRaises(TimeoutError):
            self.ranker.rank("queued", [row(2)], 1, monotonic() + 2)
        with self.assertRaises(TimeoutError):
            running.result(timeout=1)
        with self.assertRaises(Busy):
            self.ranker.rank("overflow", [row(1)], 1, monotonic() + 1)
        self.release.set()
        self.ranker.queue.join()
        self.assertEqual(self.calls, ["block"])
        self.assertEqual(self.ranker.rank("ok", [row(4)], 1, monotonic() + 1)[1]["fallback"], 0)

    def test_cancellation_between_batches(self):
        event = Event()
        running = self.executor.submit(self.ranker.rank, "block", [row(1), row(2)], 1,
                                       monotonic() + 3, cancelled=event)
        self.assertTrue(self.started.wait(1))
        event.set()
        self.release.set()
        with self.assertRaises(CancelledError):
            running.result(timeout=1)
        self.assertEqual(self.calls, ["block"])

    def test_freeze_and_no_tenant_crossover(self):
        tenant_a = [row(1, tenant_id="a")]
        task_a = self.executor.submit(self.ranker.rank, "block", tenant_a, 1, monotonic() + 3)
        self.assertTrue(self.started.wait(1))
        tenant_a[0]["content"] = "changed"
        task_b = self.executor.submit(self.ranker.rank, "q", [row(2, tenant_id="b")], 1,
                                      monotonic() + 3)
        self.release.set()
        self.assertEqual(task_b.result(timeout=1)[0][0]["tenant_id"], "b")
        first, stats = task_a.result(timeout=1)
        self.assertEqual((first[0]["tenant_id"], first[0]["content"]), ("a", "garden"))
        # A fast fake can complete within one Windows monotonic clock tick.
        self.assertTrue(stats["rerank_compute"] >= 0 and stats["rerank_queue"] >= 0)

    def test_only_explicit_transient_failure_can_fall_back(self):
        rows = [row(i) for i in range(10)]
        ranked, stats = self.ranker.rank("transient", rows, 5, monotonic() + 1)
        self.assertEqual(ranked, rows[:5])
        self.assertEqual(stats["fallback"], 1)
        with self.assertRaises(ValueError):
            self.ranker.rank("invalid", rows, 5, monotonic() + 1)
        with self.assertRaises(TimeoutError):
            self.ranker.rank("transient", rows, 5, monotonic() - 1)
        self.ranker.allow_fallback = False
        with self.assertRaises(TransientError):
            self.ranker.rank("transient", rows, 5, monotonic() + 1)
        self.ranker.close()
        with self.assertRaises(Busy):
            self.ranker.rank("q", rows, 5, monotonic() + 1)
