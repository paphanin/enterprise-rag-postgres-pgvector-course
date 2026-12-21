"""Offline, deterministic checks for paired candidate replay. No model imports."""

from copy import deepcopy
from hashlib import sha256
import json
import math
import unittest
from uuid import uuid5

from bench import ranking
from bench.fixtures import TENANTS, cases, documents


def _hits(tenant, truth, rank):
    eligible = [doc for doc in documents() if doc.tenant_id == tenant]
    ordered = [doc for doc in eligible if doc.document_id not in truth][:20]
    if rank is not None:
        ordered.insert(rank - 1, next(doc for doc in eligible if doc.document_id in truth))
    return [
        dict(
            document_id=str(doc.document_id), content=doc.content, title=doc.title,
            chunk_id=str(uuid5(doc.document_id, "0/" + sha256(doc.content.encode()).hexdigest())),
            metadata={"site": TENANTS.index(tenant)}, score=1 / (61 + i),
        )
        for i, doc in enumerate(ordered[:20])
    ]


def _reverse(scorer, query, rows, *, limit, batch_size):
    if limit != len(rows):
        raise AssertionError("All candidates need scores")
    ranked = [dict(item, reranker_score=float(i)) for i, item in enumerate(rows)]
    return ranked[::-1], dict(fallback=0, rerank_compute=limit / batch_size, rerank_truncations=0)


class RankingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = {str(doc.document_id): doc for doc in documents()}
        dev = cases("dev")
        answers = [c for c in dev if c.expected]
        negative = next(c for c in dev if c.kind == "cross-tenant")
        cls.frozen = []
        for case, rank in zip([*answers[:3], negative], (8, 1, None, None)):
            hits = _hits(case.tenant_id, case.expected, rank)
            entries = ranking.freeze(case, hits, cls.catalog, 20)
            cls.frozen.append((case, entries))

    def test_ndcg_and_repeated_documents(self):
        scores = ranking.scores(["a", "a", "b", "c", "d", "e", "f"], ["b", "f"])
        self.assertEqual(scores["recall"], 0.5)
        self.assertEqual(scores["mrr"], 0.5)
        self.assertAlmostEqual(scores["ndcg"], 1 / (math.log2(3) + 1))
        self.assertEqual(ranking.scores([], ["x"])["ndcg"], 0)
        with self.assertRaises(ValueError):
            ranking.scores(["a"], [])

    def test_missing_candidates_and_unanswerable_controls(self):
        trial = ranking.trial(self.frozen, None, _reverse, depth=10, batch=8)
        m = trial["metrics"]["overall"]
        self.assertEqual(m["answerable"], 3)
        self.assertEqual(m["no_answer"], 1)
        self.assertEqual(m["other_tenant_controls"], 1)
        self.assertEqual(m["no_answer_nonempty"], {"R0": 1, "R1": 1})
        self.assertAlmostEqual(m["candidate_recall"], 2 / 3)
        self.assertEqual(m["no_relevant_candidate"], 1)
        self.assertEqual(m["recoverable_misses"], 1)
        self.assertEqual(m["recovered"], 1)
        self.assertEqual(m["lost"], 1)
        self.assertAlmostEqual(m["R0"]["recall"], 1 / 3)
        self.assertAlmostEqual(m["R1"]["recall"], 1 / 3)

    def test_untrusted_or_drifted_candidates_rejected(self):
        case = self.frozen[0][0]
        for change in ({"chunk_id": "stale"}, {"score": float("nan")}, {"content": "stale"},
                       {"metadata": {}}, {"score": -1}):
            hits = _hits(case.tenant_id, case.expected, 1)
            hits[0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                ranking.freeze(case, hits, self.catalog, 20)
        other = TENANTS[1] if case.tenant_id == TENANTS[0] else TENANTS[0]
        with self.assertRaises(ValueError):
            ranking.freeze(case, _hits(other, (), None), self.catalog, 20)

    def test_fallback_mutation_and_score_errors_are_fatal(self):
        for field, value in (("fallback", 1), ("content", "corrupt"),
                             ("reranker_score", float("nan")), ("document_id", "wrong")):
            def broken(*args, **kwargs):
                hits, stats = _reverse(*args, **kwargs)
                if field == "fallback":
                    stats[field] = value
                else:
                    hits[0][field] = value
                return hits, stats

            with self.subTest(field=field), self.assertRaises(ValueError):
                ranking.trial(self.frozen, None, broken, depth=10, batch=1)

    def test_dev_compares_identical_candidates_and_checks_control(self):
        report = ranking.replay(self.frozen, None, _reverse, "dev", "test")
        self.assertEqual((report["depth"], report["batch"]), (10, 8))
        self.assertEqual(len(report["trials"]), 4)
        self.assertEqual(len({r["candidate_sha256"] for r in report["trials"]}), 2)
        serialized = json.dumps(report, ensure_ascii=False, allow_nan=False)
        self.assertNotIn(self.frozen[0][0].query, serialized)
        self.assertNotIn(self.frozen[0][1][0].content, serialized)
        self.assertIn(report["candidate_sha256"], ranking.markdown(report))
        p1 = dict(
            split="dev", model="test", fingerprints=report["fingerprints"],
            cases=[{"id": k, "rankings": {"hybrid": deepcopy(v)}} for k, v in report["control"].items()],
        )
        self.assertTrue(ranking.verify_control(report, p1))
        p1["cases"][0]["rankings"]["hybrid"][0]["score"] += 0.01
        with self.assertRaises(ValueError):
            ranking.verify_control(report, p1)
        with self.assertRaises(ValueError):
            ranking.replay(self.frozen, None, _reverse, "heldout", "test")

    def test_paired_bootstrap_never_splits_translations(self):
        # Opposite changes on the same source cancel in every draw.
        rows = [dict(group=group, delta={m: v for m in ranking.METRICS})
                for group in ("a", "b") for v in (-1, 1)]
        self.assertEqual(ranking.bootstrap(rows), {m: [0, 0] for m in ranking.METRICS})

    def test_actual_ranker_interface_with_frozen_heldout_settings(self):
        from app.rerank import FakeScorer, rank_rows

        case = cases("heldout")[0]
        entries = ranking.freeze(case, _hits(case.tenant_id, case.expected, 1), self.catalog, 20)
        report = ranking.replay([(case, entries)], FakeScorer(), rank_rows, "heldout", "test", 20, 8)
        self.assertEqual(len(report["trials"]), 1)
        self.assertEqual(report["cases"][0]["R0"], report["cases"][0]["R1"])
        self.assertEqual(report["delta_ndcg"], 0)
        self.assertEqual(report["delta_recall"], 0)
        self.assertEqual(len(report["cases"][0]["candidates"]), 20)
