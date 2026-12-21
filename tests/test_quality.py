"""Dependency-free checks of labels, ranking metrics and the fixed sweep."""

from collections import Counter
from contextlib import nullcontext
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest

from app.embeddings import DemoEmbeddingProvider
from bench.fixtures import TENANTS, cases, documents, fingerprints
from bench.quality import compare, document_scores, evaluate, markdown


class CorpusTests(unittest.TestCase):
    def test_unique_balanced_and_reproducible(self):
        docs = documents()
        self.assertEqual(Counter(d.tenant_id for d in docs), {t: 512 for t in TENANTS})
        self.assertEqual(len({d.document_id for d in docs}), 1024)
        self.assertEqual(len({d.content for d in docs}), 1024)
        self.assertTrue(any(len(d.content.split()) > 512 for d in docs[:8]))
        self.assertTrue(any(len(d.content.split()) < 25 for d in docs[:8]))
        # Change these only when intentionally publishing a new fixture version.
        self.assertEqual(fingerprints(), {
            "corpus": "17f2c797406f0d97858b6ca54b71751c3f947dcfd2d529c326b8571bcbd56ba9",
            "dev": "1f3d28935a3a7c554921d2bef3939903a2d7c639d807cf3763c01980735da335",
            "heldout": "bf8fad20465415816777285e70fbf80d9e47eabb1c36ac96ca2ae8e1e592a375",
        })

    def test_directions_and_translations_match_actual_sources(self):
        docs = {d.document_id: d for d in documents()}
        labels = {}
        for case in cases("dev") + cases("heldout"):
            query_lang, source_lang = case.direction.split("-")
            self.assertEqual(query_lang == "th", any("ก" <= ch <= "๛" for ch in case.query))
            if case.expected:
                doc = docs[case.expected[0]]
                self.assertEqual(source_lang == "th", any("ก" <= ch <= "๛" for ch in doc.content))
                self.assertEqual(labels.setdefault(case.group, case.expected), case.expected)
                self.assertTrue(doc.source_uri.endswith("/" + case.group))

    def test_source_splits_controls_and_label_ownership(self):
        dev, test = cases("dev"), cases("heldout")
        self.assertTrue({q.group for q in dev}.isdisjoint(q.group for q in test))
        self.assertEqual(len({q.id for q in dev + test}), len(dev + test))
        self.assertEqual(
            Counter(q.direction for q in test if q.expected),
            {"en-en": 40, "th-th": 12, "th-en": 12, "en-th": 12},
        )
        self.assertGreaterEqual(sum(q.kind == "unknown" for q in test), 10)
        docs = {d.document_id: d for d in documents()}
        pilot = {d.document_id for d in documents()[:128]}
        for q in dev + test:
            self.assertTrue(q.query and q.rationale)
            for doc_id in q.expected:
                self.assertEqual(docs[doc_id].tenant_id, q.tenant_id)
                self.assertEqual(doc_id in pilot, q in dev)
            if q.kind == "cross-tenant":
                self.assertFalse(q.expected)
                self.assertTrue(any(
                    r.expected and r.query == q.query and r.tenant_id != q.tenant_id
                    for r in dev + test
                ))
        with self.assertRaises(ValueError):
            cases("all")


class MetricTests(unittest.TestCase):
    def test_rank_before_cutoff_multiple_labels_and_misses(self):
        self.assertEqual(document_scores(["a", "a", "b", "c"], ["b", "c"], k=2), (0.5, 0.5))
        self.assertEqual(document_scores("abcdef", "f"), (0, 0))
        self.assertEqual(document_scores([], ["a"]), (0, 0))
        self.assertEqual(document_scores("abcde", "e"), (1, 0.2))
        with self.assertRaises(ValueError):
            document_scores(["a"], [])

    @classmethod
    def setUpClass(cls):
        cls.pool = SimpleNamespace(connection=nullcontext)
        cls.docs = {d.document_id: d for d in documents()}
        cls.labels = {(q.tenant_id, q.query): q.expected for q in cases("dev")}
        cls.provider = DemoEmbeddingProvider()

    def oracle(self, _, *, mode, tenant_id, query, vector, limit, model):
        self.assertEqual(vector, self.provider.embed(query))
        self.assertEqual(model, self.provider.name)
        self.assertEqual(limit, 5)
        # Deliberately include a wrong result on every no-answer control.
        fallback = next(d for d in self.docs.values() if d.tenant_id == tenant_id)
        ids = self.labels[tenant_id, query] or [fallback.document_id]
        return [{"document_id": str(i), "score": 1.0, "content": self.docs[i].content} for i in ids]

    def test_fixed_sweep_does_not_reward_no_answers_or_promote_demo(self):
        report = evaluate(self.provider, self.pool, "dev", retrieve=self.oracle)
        summary = report["metrics"]["hybrid"]["overall"]
        self.assertEqual(summary["recall_at_5"], 1)
        self.assertEqual(summary["mrr_at_5"], 1)
        self.assertEqual(summary["answerable"], 24)
        self.assertEqual(summary["no_answer_nonempty"], 8)
        self.assertEqual(summary["cross_tenant_controls"], 4)
        self.assertNotIn(cases("dev")[0].query, json.dumps(report))
        self.assertIn("wiring check only", markdown(report))
        self.assertFalse(compare(report, report)["passed"])

    def test_rejects_wrong_owner_content_and_nonfinite_score(self):
        for field, value in (
            ("document_id", next(str(d.document_id) for d in self.docs.values()
                                 if d.tenant_id != cases("dev")[0].tenant_id)),
            ("content", "stale"), ("score", float("nan")),
        ):
            def broken(*args, **kwargs):
                hit = self.oracle(*args, **kwargs)[0]
                return [{**hit, field: value}]

            with self.subTest(field=field), self.assertRaises(ValueError):
                evaluate(self.provider, self.pool, "dev", retrieve=broken)

    def test_changed_first_mismatch_and_regression(self):
        report = evaluate(self.provider, self.pool, "dev", retrieve=self.oracle)
        report["semantic"] = True  # Simulate a real-model decision record.
        self.assertTrue(compare(report, report)["passed"])
        changed = deepcopy(report)
        changed["cases"][0]["rankings"]["hybrid"] = []
        changed["metrics"]["hybrid"]["overall"]["mrr_at_5"] -= 1 / 24
        result = compare(report, changed)
        self.assertFalse(result["passed"])
        self.assertEqual(result["top1_changes"][0]["verdict"], "loss")
        self.assertEqual(result["regressions"][0]["group"], "overall")
        changed["fingerprints"]["dev"] = "unknown"
        with self.assertRaises(ValueError):
            compare(report, changed)
