import gzip
import json
from pathlib import Path
import tempfile
from time import sleep
import unittest

from bench.load import connect, exercise, percentiles


class LoadTests(unittest.TestCase):
    def test_loopback_only(self):
        for url in ("https://127.0.0.1", "http://127.0.0.1@example.org", "http://example.org",
                    "http://localhost", "http://127.0.0.1/anything", "http://127.0.0.1?x=1"):
            with self.assertRaises(ValueError):
                connect(url)

    def test_nearest_rank(self):
        self.assertEqual(percentiles(range(1, 101)), {"p50": 50, "p95": 95, "p99": 99})
        self.assertEqual(percentiles([]), {})

    def test_load_limit_trace_and_error_denominator(self):
        class Fake:
            queries = [1, 2]

            def __call__(self, client, i):
                sleep(.002)
                return {"error": "timeout"} if i == 1 else {"ms": {"batch": 1}}

        with tempfile.TemporaryDirectory() as target:
            trace = Path(target) / "trace.gz"
            result = exercise("http://127.0.0.1", Fake(), 5, .02, .05, trace)
            self.assertEqual(result["max_inflight"], 5)
            self.assertEqual(result["attempted"], result["failed"] + result["success"])
            self.assertGreater(result["timed_out"], 0)
            with gzip.open(trace) as f:
                rows = [json.loads(line) for line in f]
            self.assertGreater(len(rows), result["attempted"])
            self.assertEqual(sum(r["measured"] for r in rows), result["attempted"])
