"""Exercise orchestration without a checkout, database, network or model."""

from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from app.generation import REV, payload
from bench import all_phases as chain
from bench.fixtures import cases
from bench.grounding import fingerprint


IDS = [f"20261221T123456Z-{n:08x}" for n in (1, 2, 3)]


class OrchestrationTests(unittest.TestCase):
    def setUp(self):
        self.actions = []
        self.choices = [dict(index="snapshot", encoder=["cuda", "fp32", 5],
                             depth=10, batch=8) for _ in IDS]
        self.output = StringIO()

    def invoke(self, phase, ids):
        self.actions.append(("run", phase))
        self.assertEqual(ids, tuple(IDS[:phase-1]))
        return IDS[phase-1]

    def verify(self, phase, run_id, links, previous):
        self.actions.append(("verify", phase))
        self.assertEqual(run_id, IDS[phase-1])
        self.assertEqual(links, {f"phase{i}": f"digest{i}" for i in range(1, phase)})
        self.assertEqual(previous, f"commit{phase-1}" if phase > 1 else None)
        return self.choices[phase-1], f"digest{phase}", f"commit{phase}"

    def execute(self, *args, **kwargs):
        with redirect_stdout(self.output):
            return chain.run(*args, verify=kwargs.get("verify", self.verify),
                             invoke=kwargs.get("invoke", self.invoke))

    def test_order_verified_before_later_execution(self):
        self.assertEqual(self.execute(), IDS)
        self.assertEqual(self.actions, [(op, n) for n in (1, 2, 3) for op in ("run", "verify")])

    def test_explicit_resume_skips_only_verified_prefix(self):
        for length in (1, 2, 3):
            self.actions.clear()
            self.assertEqual(self.execute(*IDS[:length]), IDS)
            self.assertEqual([n for op, n in self.actions if op == "run"], list(range(length+1, 4)))
            self.assertEqual([n for op, n in self.actions if op == "verify"], [1, 2, 3])
        self.assertIn("verified and skipped", self.output.getvalue())

    def test_gaps_and_malformed_ids_rejected_before_launch(self):
        for inputs in ((None, IDS[1]), (IDS[0], None, IDS[2]), ("../elsewhere",), (IDS[0], "")):
            with self.subTest(inputs=inputs), self.assertRaises(ValueError):
                self.execute(*inputs)
        self.assertFalse(self.actions)
        with self.assertRaises(ValueError):
            self.execute(invoke=lambda n, ids: "failure")
        self.assertFalse(self.actions)

    def test_failed_gate_missing_artifact_and_subprocess_stop(self):
        for error in (ValueError("upstream drift"), FileNotFoundError(), RuntimeError("failed check")):
            def fail(phase, *args):
                if phase == 2:
                    raise error
                return self.verify(phase, *args)

            self.actions.clear()
            with self.assertRaises(type(error)):
                self.execute(*IDS[:2], verify=fail)
            self.assertEqual(self.actions, [("verify", 1)])
        with self.assertRaises(subprocess.CalledProcessError):
            def failed_run(*_):
                raise subprocess.CalledProcessError(1, "benchmark")
            self.execute(invoke=failed_run)
        self.assertNotIn(("run", 3), self.actions)

    def test_index_encoder_and_ranking_contract_must_match(self):
        for phase, key in ((2, "index"), (2, "encoder"), (3, "index"), (3, "depth"), (3, "batch")):
            self.actions.clear()
            with patch.dict(self.choices[phase-1], {key: "stale"}), self.assertRaises(ValueError):
                self.execute(*IDS)
            self.assertNotIn(("run", 3), self.actions)

    def test_subprocess_flags_last_line_and_exit_status(self):
        with patch("bench.all_phases.subprocess.Popen") as popen, redirect_stdout(self.output):
            child = popen.return_value.__enter__.return_value
            child.stdout = StringIO(f"progress\n{IDS[2]}\n")
            child.wait.return_value = 0
            self.assertEqual(chain._invoke(3, IDS[:2]), IDS[2])
            self.assertEqual(popen.call_args.args[0], [sys.executable, "-m", "bench.phase3",
                             "--phase1", IDS[0], "--phase2", IDS[1]])
            self.assertIn("progress", self.output.getvalue())
            child.stdout = StringIO(IDS[2])
            child.wait.return_value = child.returncode = 2
            with self.assertRaises(subprocess.CalledProcessError):
                chain._invoke(3, IDS[:2])


class InputTests(unittest.TestCase):
    def test_changed_or_added_inputs_invalidate_resume(self):
        for phase, path in ((1, "app/retrieval.py"), (1, "requirements-encoder.txt"),
                            (1, "db/migrate.sql"), (2, "app/rerank.py"), (2, "bench/ranking.py"),
                            (3, "app/generation.py"), (3, "bench/data/answers-v1.tsv"),
                            (3, f"bench/{REV}.json"), (3, "bench/decision3.py")):
            frozen = dict.fromkeys(chain._phase_inputs(phase), "digest")
            chain._source_check(phase, frozen, frozen)
            with self.subTest(path=path), self.assertRaises(ValueError):
                chain._source_check(phase, frozen, {**frozen, path: "drift"})
        with self.assertRaises(ValueError):
            chain._source_check(3, frozen, {**frozen, "db/migrations/099_new.sql": "extra"})

    def test_later_opt_in_extension_cannot_change_the_base_image(self):
        frozen = dict.fromkeys(chain._phase_inputs(1), "digest")
        old = b"FROM image@digest\n"
        frozen["Dockerfile"] = sha256(old).hexdigest()
        for line in (old, b"FROM other\n"):
            new = line + b"COPY scripts ./scripts\n"
            current = {**frozen, "Dockerfile": sha256(new).hexdigest(),
                       "app/main.py": "new hook", "app/config.py": "new settings"}
            if line == old:
                chain._source_check(1, frozen, current, lambda _: new)
            else:
                with self.assertRaises(ValueError):
                    chain._source_check(1, frozen, current, lambda _: new)

    def test_template_prompt_and_label_drift(self):
        body = payload([1, 2, 3])
        wire = json.dumps(body, separators=(",", ":")).encode()
        prompts = dict(revision=REV, template_sha256=chain.TEMPLATE,
                       prompts=[dict(id=q.id, payload=body, input_sha256=sha256(wire).hexdigest(),
                                     prompt_tokens=3) for q in cases("dev")])
        scores = dict(fingerprint=fingerprint(), split="heldout")
        get = {"prompts": prompts, "quality-G0": scores, "quality-G1": scores}.__getitem__
        chain._generation({"revision": REV}, get)
        for record, key in ((prompts, "template_sha256"), (scores, "fingerprint"),
                             (body, "seed"), (prompts["prompts"][0], "id")):
            with patch.dict(record, {key: "stale"}), self.assertRaises(ValueError):
                chain._generation({"revision": REV}, get)
