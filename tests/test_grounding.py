"""Static label and scoring fixtures. No generator, model downloads or network."""

from copy import deepcopy
import json
import unittest
from uuid import UUID

from app.generation import validate
from bench import grounding
from bench.fixtures import cases, documents


def _id(doc):
    return UUID(doc).hex[:12]


def _event(content, docs):
    sources = {_id(doc): doc for doc in docs}
    return dict(validate(content, sources), sources=sources, retrieved=docs, candidates=docs)


def _perfect(split):
    results = {}
    for key, r in grounding.references(split).items():
        target = r["document_id"]
        if target == "-":
            results[key] = _event(grounding.INSUFFICIENT, [])
        else:
            results[key] = _event(r["reference"] + " [" + _id(target) + "]", [target])
    return results


class GroundingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = "alder-cup-en"
        cls.case = next(q for q in cases("heldout") if q.id == cls.key)
        cls.doc = str(cls.case.expected[0])
        cls.other = next(str(d.document_id) for d in documents() if d.tenant_id == cls.case.tenant_id)
        cls.wrong_tenant = next(str(d.document_id) for d in documents() if d.tenant_id != cls.case.tenant_id)
        cls.labels = grounding.references("heldout")
        cls.catalog = {str(d.document_id): d for d in documents()}

    def score(self, event):
        return grounding._score(self.case, self.labels[self.key], event, self.catalog)

    def test_all_labels_match_the_inventory_and_accept_approved_evidence(self):
        for split, total, positive in (("dev", 32, 24), ("heldout", 94, 76)):
            report = grounding.evaluate(split, _perfect(split))
            self.assertEqual(report["count"], total)
            self.assertEqual(report["supported"], positive)
            self.assertEqual(report["correct_abstentions"], total - positive)
            self.assertEqual(report["citation_precision"], 1)
            self.assertEqual(report["task_failures"], 0)
            self.assertEqual(set(report["examples"]), {"en", "th"})
            self.assertEqual(set(report["by_direction"]), {"en-en", "en-th", "th-en", "th-th"})
            self.assertIsNone(report["by_direction"]["en-th"]["abstention_rate"])
            self.assertIn("Observed examples", grounding.markdown(report))
            json.dumps(report, allow_nan=False)

    def test_valid_ids_do_not_make_claims_supported(self):
        wrong = _event(f"Thursday [{_id(self.doc)}]", [self.doc])
        self.assertTrue(self.score(wrong)["unsupported"])
        ambiguous = _event(f"Tuesday and free lunch [{_id(self.doc)}]", [self.doc])
        self.assertTrue(self.score(ambiguous)["pending"])
        self.assertFalse(self.score(ambiguous)["supported"])
        unrelated = _event(f"Tuesday [{_id(self.other)}]", [self.doc, self.other])
        self.assertTrue(self.score(unrelated)["unsupported"])
        extra = _event(f"Tuesday [{_id(self.doc)}] [{_id(self.other)}]", [self.doc, self.other])
        scored = self.score(extra)
        self.assertEqual((scored["supported_citations"], scored["citation_count"]), (1, 2))
        self.assertFalse(scored["supported"])

    def test_invalid_missing_and_malicious_evidence(self):
        missing = self.score(_event("Tuesday", [self.doc]))
        self.assertTrue(missing["missing_citation"])
        bad = _event("Tuesday [bad]", [self.doc])
        self.assertEqual(self.score(bad)["invalid_ids"], 1)
        self.assertEqual(self.score(bad)["accepted_invalid_ids"], 0)
        bad.update(status="answered", answer="Tuesday")
        self.assertEqual(self.score(bad)["accepted_invalid_ids"], 1)
        with self.assertRaises(ValueError):
            self.score(_event("Tuesday", [self.wrong_tenant]))
        bad["sources"] = {_id(self.other): self.doc}
        with self.assertRaises(ValueError):
            self.score(bad)

    def test_false_abstention_cause_at_each_stage(self):
        answer = _event(grounding.INSUFFICIENT, [self.other])
        for cause in ("missing_evidence", "ranking", "context_loss", "generation"):
            with self.subTest(cause=cause):
                row = self.score(answer)
                self.assertEqual(row["cause"], cause)
                self.assertTrue(row["false_abstention"])
            if cause == "missing_evidence":
                answer["candidates"] = [self.other, self.doc]
            if cause == "ranking":
                answer["retrieved"] = [self.other, self.doc]
            if cause == "context_loss":
                answer["sources"][_id(self.doc)] = self.doc

    def test_errors_and_pending_stay_in_denominators(self):
        good = _perfect("heldout")
        bad = deepcopy(good)
        bad["unknown-lamp"] = _event(f"Two [{_id(self.other)}]", [self.other])
        bad[self.key] = {"error": "timeout"}
        bad["alder-plate-en"]["provisional"] = True
        bad["alder-cup-th"]["answer"] = "uncertain paraphrase"
        del bad["unknown-mosaic"]
        g0, g1 = grounding.evaluate("heldout", good), grounding.evaluate("heldout", bad)
        self.assertEqual(g1["supported_accuracy"], 73 / 76)
        self.assertEqual(g1["abstention_rate"], 16 / 18)
        self.assertEqual(g1["task_failures"], 3)
        self.assertEqual(g1["pending"], 1)
        self.assertEqual(g1["unsupported_claims"], 1)
        self.assertEqual(len(grounding.compare(g0, g1)["changes"]), 5)
        self.assertIn("pending", grounding.markdown(g1))
        with self.assertRaises(ValueError):
            grounding.compare(g0, grounding.evaluate("dev", {}))

    def test_normalizes_script_and_punctuation_without_substring_credit(self):
        self.assertEqual(grounding._fact(self.labels[self.key], "  TUESDAY. "), "match")
        self.assertEqual(grounding._fact(self.labels["comet-th"], "๑๑วัน"), "match")
        self.assertEqual(grounding._fact(self.labels["comet-th"], "๑๒ วัน"), "contradiction")
        self.assertEqual(grounding._fact(self.labels["alder-cup-th"], "วันพฤหัสบดี"), "contradiction")
        self.assertEqual(grounding._fact(self.labels[self.key], "not Tuesday"), "pending")
