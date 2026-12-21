import time
import unittest
from threading import Event
from uuid import UUID

from app.config import Settings
from app.dispatch import Busy, EncoderQueue


class Fake:
    name = "fake"

    def __init__(self):
        self.started, self.release = Event(), Event()
        self.calls = []

    def queries(self, texts):
        self.calls.append(texts)
        self.started.set()
        if "block" in texts:
            self.release.wait(2)
        if "fail" in texts:
            raise ValueError
        if "short" in texts:
            return [], {}
        return [[t] for t in texts], {}


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.fake = Fake()
        self.queue = EncoderQueue(self.fake, 5, 5)
        self.addCleanup(self.queue.close)
        self.addCleanup(self.fake.release.set)

    def submit(self, text, ttl=2):
        return self.queue.submit(text, time.monotonic() + ttl)

    def test_out_of_order_consumers(self):
        futures = [self.submit(key) for key in ("tenant1", "ไทย", "tenant2", "x", "y")]
        results = [f.result(timeout=1)[0] for f in reversed(futures)]
        self.assertEqual(results, [["y"], ["x"], ["tenant2"], ["ไทย"], ["tenant1"]])

    def test_capacity_and_expiry(self):
        first = self.submit("block", .05)
        self.assertTrue(self.fake.started.wait(1))
        expired = self.submit("skip", .02)
        cancelled = self.submit("cancel")
        self.assertTrue(cancelled.cancel())
        last = [self.submit("ok"), self.submit("finish")]
        with self.assertRaises(TimeoutError):
            first.result(timeout=.06)
        with self.assertRaises(Busy):
            self.submit("busy")
        self.fake.release.set()
        for f in first, expired:
            with self.assertRaises(TimeoutError):
                f.result(timeout=1)
        self.assertEqual([f.result(timeout=1)[0] for f in last], [["ok"], ["finish"]])
        self.assertEqual(sum(self.fake.calls, []), ["block", "ok", "finish"])

    def test_error_and_recovery(self):
        for value in "fail", "short":
            with self.assertRaises(ValueError):
                self.submit(value).result(timeout=1)
        self.assertEqual(self.submit("ok").result(timeout=1)[1]["batch"], 1)

    def test_invalid_configs(self):
        for option in [dict(device="cuda"), dict(precision="bf16"), dict(mode="deployed"),
                       dict(provider="unknown"), dict(batch=5), dict(batch=0)]:
            with self.assertRaises(ValueError):
                Settings(**option)
        with self.assertRaises(ValueError):
            Settings(mode="deployed", tenant_tokens={"example" * 8: UUID(int=1)},
                     metrics_token="m" * 36, database_url="postgres://x:" + "s"*36 + "@db/rag")
