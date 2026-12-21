"""Generation wire and measurement tests using in-memory HTTP responses."""
import gzip
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import UUID

from app.generation import ABSTAIN, MODEL, payload, validate
from bench import generation_load as load
from bench.fixtures import cases, documents
from bench.load import exercise

CASE = cases("dev")[0]
DOCS = [str(d.document_id) for d in documents() if d.tenant_id == CASE.tenant_id][:10]
OTHER = next(str(d.document_id) for d in documents() if d.tenant_id != CASE.tenant_id)
SOURCES = {UUID(doc).hex[:12]: doc for doc in DOCS[:5]}
REF = next(iter(SOURCES))
TEXT = f"คำตอบ [{REF}]"
TOKENS = {str(CASE.tenant_id): "dummy-only"}
USAGE = {"prompt_tokens": 3, "completion_tokens": 5}
PROMPT = dict(id="test", payload=payload([1, 2, 3]))


def frame(data, event=None):
    raw = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    prefix = f"event: {event}\r\n" if event else ""
    return (prefix + "data: " + raw + "\r\n\r\n").encode()


def direct(text=TEXT, finish="stop", usage=USAGE):
    def item(part, reason=None):
        return frame(dict(model=MODEL, choices=[dict(index=0, text=part, finish_reason=reason)]))

    return (b": keepalive\r\n\r\n" + item("") + item(text[:1]) + item(text[1:], finish)
            + frame(dict(model=MODEL, choices=[], usage=usage)) + frame("[DONE]"))


def final(text=TEXT):
    return dict(**validate(text, SOURCES), sources=SOURCES, retrieved=DOCS[:5], candidates=DOCS,
                usage=USAGE, timings=dict(retrieval_ms=10., pack_ms=1., generator_dispatch_ms=13.,
                                         queue_ms=.5, generation_ttft_ms=2.,
                                         server_ttft_ms=15., validation_ms=60., fallback=0, reranked=0,
                                         truncations=1, rerank_truncations=0, rerank_queue_ms=0.,
                                         rerank_compute_ms=0., inter_chunk_ms=[1., 3.]))


def events(result, text=TEXT):
    return (b"".join(frame(dict(text=s, provisional=True), "delta") for s in ("", text[:1], text[1:]))
            + frame(result, "final"))


class FakeResponse:
    def __init__(self, body, stream=True, status=200):
        self.body = body
        self.status = status
        self.stream = stream

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def getheader(self, name, default=None):
        if name == "Content-Type":
            return "text/event-stream; charset=utf-8" if self.stream else "application/json"
        return default

    def read1(self, size):
        # Split even UTF-8 characters, SSE lines and CRLF pairs across network chunks.
        part, self.body = self.body[:2], self.body[2:]
        return part


class Fake:
    host, sock = "127.0.0.1", None

    def __init__(self, body, stream=True, status=200):
        self.args = body, stream, status
        self.closed = False
        self.calls = []

    def request(self, method, path, body, headers):
        self.calls.append((path, json.loads(body), headers))

    def getresponse(self):
        return FakeResponse(*self.args)

    def close(self):
        self.closed = True


class GenerationTests(unittest.TestCase):
    def test_direct_model_usage_finish_and_frozen_payload(self):
        client = load.Direct([PROMPT])
        conn = Fake(direct())
        self.assertEqual(client.answer(conn, PROMPT)["answer"], TEXT)
        self.assertEqual(conn.calls[0][:2], ("/v1/completions", PROMPT["payload"]))
        timed = client(Fake(direct()), 0)
        self.assertIn("ttft_ms", timed["ms"])
        self.assertEqual(len(timed["inter_chunk_ms"]), 1)
        self.assertEqual(timed["output_tokens"], 5)
        self.assertNotIn(TEXT, json.dumps(timed, ensure_ascii=False))
        with self.assertRaises(load.GenerationError):
            load.Direct([dict(id="a", payload=payload([1]) | {"seed": 2})])
        with self.assertRaises(load.GenerationError):
            load.Direct([PROMPT | {"input_sha256": "mismatch"}])
        original = json.dumps(PROMPT["payload"], separators=(",", ":")).encode()
        frozen = json.loads(json.dumps(PROMPT, sort_keys=True))
        replay = load.Direct([frozen | {"input_sha256": sha256(original).hexdigest()}])
        self.assertEqual(replay.prepare(frozen)[0], original)
        for wire, expected in [
            (direct()[:-10], "fragmented_end"),
            (direct(usage=USAGE | {"prompt_tokens": 4}), "usage"),
            (direct(finish="length"), "length"), (direct(text=""), "empty"),
            (direct() + frame("[DONE]"), "stream_order"),
        ]:
            self.assertEqual(client(Fake(wire), 0)["error"], expected)

    def test_bearer_full_modes_and_no_buffered_ttft(self):
        a = load.Full(TOKENS)
        conn = Fake(events(final()))
        self.assertEqual(a.answer(conn, CASE), final())
        self.assertEqual(conn.calls[0][0], "/answer")
        self.assertEqual(conn.calls[0][1]["question"], CASE.query)
        self.assertEqual(conn.calls[0][2]["Authorization"], "Bearer dummy-only")
        streamed = a(Fake(events(final(ABSTAIN), ABSTAIN)), 0)
        self.assertEqual(streamed["status"], "abstained")
        self.assertIn("ttft_ms", streamed["ms"])
        buffered = load.Full(TOKENS, stream=False)(
            Fake(json.dumps(final()).encode(), stream=False), 0)
        self.assertNotIn("ttft_ms", buffered["ms"])
        self.assertEqual(buffered["ms"]["server_ttft_ms"], 15.)
        self.assertNotIn("inter_chunk_ms", buffered)

    def test_terminal_event_and_failure_boundaries(self):
        client = load.Full(TOKENS)
        partial = frame({"text": TEXT, "provisional": True}, "delta")
        for wire, reason in [
            (partial, "missing_final"),
            (partial + frame({"code": 504, "reason": "private"}, "error"), "http_504"),
            (events(final()) + frame(final(), "final"), "stream_order"),
            (events(final(), "unrelated"), "final_mismatch"),
            (frame({"text": TEXT}, "delta"), "unmarked_delta"),
            (events(final() | {"citations": ["bogus"]}), "accepted_invalid_citation"),
            (events(final() | {"candidates": DOCS[:-1] + [OTHER]}), "isolation"),
            (events(final() | {"sources": {REF: OTHER}}), "isolation"),
        ]:
            conn = Fake(wire)
            self.assertEqual(client(conn, 0), {"error": reason})
            self.assertTrue(conn.closed)
            self.assertEqual(len(conn.calls), 1)
        self.assertEqual(client(Fake(b"", status=503), 0), {"error": "http_503"})
        self.assertEqual(client(Fake(frame({"code": 504, "reason": "timeout"}, "error")), 0),
                         {"error": "http_504", "reason": "timeout"})
        conn = Fake(b"")
        with patch.object(conn, "getresponse", side_effect=TimeoutError):
            self.assertEqual(client(conn, 0), {"error": "timeout"})
        conn.host = "external.example"
        with self.assertRaisesRegex(load.GenerationError, "nonlocal"):
            client.answer(conn, CASE)

    def test_rejections_keep_usage_and_never_become_scored_successes(self):
        client = load.Full(TOKENS)
        text = "Unsupported [aaaaaaaaaaaa]"
        bad = final(text)
        self.assertEqual(client.answer(Fake(events(bad, text)), CASE)["status"], "invalid")
        rejected = client(Fake(events(bad, text)), 0)
        self.assertEqual(rejected["error"], "invalid_citation")
        self.assertEqual(rejected["prompt_tokens"], 3)
        empty = final("")
        empty["timings"].update(server_ttft_ms=None, generation_ttft_ms=None, inter_chunk_ms=[])
        missed = client(Fake(events(empty, "")), 0)
        self.assertEqual(missed["error"], "empty")
        self.assertNotIn("ttft_ms", missed["ms"])
        summary = {"errors": {"invalid_citation": 1, "empty": 1, "http_503": 1}}
        load._summary(summary, [rejected | {"latency": 30}, missed | {"latency": 20},
                                {"error": "http_503", "latency": 8}], 2.)
        self.assertEqual(summary["terminal"], 2)
        self.assertEqual(summary["rejected"], 2)
        self.assertEqual(summary["invalid_citations"], 0)
        self.assertEqual(summary["transport_errors"], {"http_503": 1})
        self.assertEqual(summary["output_tokens_s"], 5.)
        self.assertEqual(summary["ttft_count"], 1)
        self.assertEqual(summary["server_ttft_count"], 1)

    def test_fallback_and_reranked_arms(self):
        client = load.Full(TOKENS, reranked=True)
        data = final()
        self.assertEqual(client(Fake(events(data)), 0)["error"], "wrong_arm")
        data["timings"].update(reranked=1, rerank_compute_ms=1.2, rerank_truncations=2)
        self.assertEqual(client(Fake(events(data)), 0)["ms"]["rerank_truncations"], 2)
        data["timings"]["fallback"] = 1
        self.assertEqual(client(Fake(events(data)), 0)["error"], "fallback")

    def test_closed_loop_sanitizes_trace_and_keeps_latency_denominators(self):
        def quick(url, client, concurrency, warmup, seconds, trace, **kw):
            self.assertEqual((warmup, seconds, kw["seed"], kw["timeout"]), (15, 60, 5092, 55))
            return exercise(url, client, concurrency, 0, .04, trace, **kw)

        with TemporaryDirectory() as folder, patch("bench.load.connect", side_effect=lambda *_: Fake(direct())), \
                patch.object(load, "Board"), patch.object(load, "exercise", side_effect=quick):
            trace = Path(folder) / "fake.jsonl.gz"
            result = load.measure("http://127.0.0.1", load.Direct([PROMPT]), 1, 2, trace)
            self.assertEqual(result["failed"], 0)
            self.assertEqual(result["success"], result["terminal"])
            self.assertEqual(result["terminal_latency_ms"], result["latency_ms"])
            self.assertEqual(result["output_tokens"], 5 * result["success"])
            self.assertEqual(result["client_intervals"], result["success"])
            with gzip.open(trace, "rt", encoding="utf-8") as file:
                for line in file:
                    row = json.loads(line)
                    self.assertNotIn("answer", row)
                    self.assertNotIn("sources", row)
                    self.assertNotIn("payload", row)
                    self.assertNotIn("prompt", row)
                    self.assertIn("client_validation_ms", row["ms"])
