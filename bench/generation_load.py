"""Closed-loop generation benchmarks. Timed traces retain counts and clocks only."""
from collections import Counter
from hashlib import sha256
from http.client import HTTPException
import json
from math import isfinite
from time import perf_counter
from uuid import UUID

from bench.fixtures import cases, documents
from bench.load import exercise, percentiles
from bench.telemetry import Board


TIMEOUT = 55
REJECTIONS = {"invalid_citation", "missing_citation", "length", "empty"}
FAILURES = {"overload", "queue_timeout", "input_budget", "retrieval_failed", "timeout",
            "generator_unavailable", "invalid_stream"}
STAGES = ("retrieval_ms", "queue_ms", "server_ttft_ms", "generation_ttft_ms",
          "validation_ms", "rerank_queue_ms", "rerank_compute_ms", "pack_ms",
          "generator_dispatch_ms")


class GenerationError(Exception):
    """A bounded failure category. Never include a response body or credential."""

    def __init__(self, code, reason=None):
        self.code = code
        self.reason = reason if isinstance(reason, str) and reason in FAILURES else None
        super().__init__(code)


def require(ok, code="shape"):
    if not ok:
        raise GenerationError(code)


def _number(x):
    return type(x) in (float, int) and isfinite(x) and x >= 0


def _usage(data, expected=None):
    from app.generation import CONTEXT, MAX_TOKENS

    prompt, output = data["prompt_tokens"], data["completion_tokens"]
    require(type(prompt) is int and 0 < prompt <= CONTEXT - MAX_TOKENS
            and type(output) is int and 0 <= output <= MAX_TOKENS
            and data.get("total_tokens", prompt + output) == prompt + output
            and (expected is None or prompt == expected), "usage")
    return prompt, output


def _body(client, response, start):
    total = 0
    while True:
        remaining = TIMEOUT - (perf_counter() - start)
        if remaining <= 0:
            raise TimeoutError
        if client.sock:
            client.sock.settimeout(remaining)
        piece = response.read1(65536)
        if not piece:
            return
        total += len(piece)
        require(total <= 262144, "oversize")
        yield piece


def _events(chunks):
    """An SSE line may span HTTP chunks and UTF-8 characters. Dispatch on blank lines."""
    pending = b""
    event, data = "message", []
    for chunk in chunks:
        lines = (pending + chunk).split(b"\n")
        pending = lines.pop()
        for raw in lines:
            line = raw.removesuffix(b"\r").decode("utf-8")
            if not line:
                if data:
                    yield event, "\n".join(data)
                event, data = "message", []
            else:
                field, _, value = line.partition(":")
                if field == "event":
                    event = value.removeprefix(" ")
                elif field == "data":
                    data.append(value.removeprefix(" "))
    require(not pending and not data and event == "message", "fragmented_end")


class Arrival:
    def __init__(self, start):
        self.start = start
        self.parts, self.times = [], []

    def add(self, text):
        require(isinstance(text, str))
        if text:
            self.parts.append(text)
            # Standalone whitespace does not put visible text on screen.
            if text.strip() or self.times:
                self.times.append(round(1000 * (perf_counter() - self.start), 5))

    def record(self, sample):
        if self.times:
            sample["ms"]["ttft_ms"] = self.times[0]
            sample["inter_chunk_ms"] = [round(b - a, 5) for a, b in zip(self.times, self.times[1:])]


class _Client:
    def answer(self, client, case):
        """Return the final envelope, including explicit rejections, for fixed-size scoring."""
        return self._exchange(client, case)[0]

    def __call__(self, client, i):
        try:
            return self._exchange(client, self.queries[i])[1]
        except GenerationError as exc:
            return {"error": exc.code, **({"reason": exc.reason} if exc.reason else {})}

    def _exchange(self, client, case):
        require(client.host in ("127.0.0.1", "::1") and not getattr(client, "_tunnel_host", None),
                "nonlocal")
        try:
            body, headers = self.prepare(case)
            if client.sock:
                client.sock.settimeout(TIMEOUT)
            started = perf_counter()
            arrival = Arrival(started)
            client.request("POST", self.path, body, {"Content-Type": "application/json", **headers})
            with client.getresponse() as response:
                if response.status != 200:
                    reason = None
                    if response.getheader("Content-Type", "").startswith("application/json"):
                        try:
                            reason = json.loads(b"".join(_body(client, response, started))).get("reason")
                        except (ValueError, AttributeError):
                            pass
                    raise GenerationError(f"http_{response.status}", reason)
                require(not response.getheader("X-Rerank-Fallback"), "fallback")
                mime = response.getheader("Content-Type", "").split(";")[0].strip().lower()
                require(mime == ("text/event-stream" if self.stream else "application/json"), "mime")
                chunks = _body(client, response, started)
                final, sample = self.parse(case, chunks, arrival)
            arrival.record(sample)
            sample["ms"]["client_validation_ms"] = round(1000 * (perf_counter() - started), 5)
            return final, sample
        except GenerationError:
            client.close()
            raise
        except TimeoutError:
            client.close()
            raise GenerationError("timeout") from None
        except (OSError, HTTPException):
            client.close()
            raise GenerationError("transport") from None
        except (KeyError, TypeError, AttributeError, ValueError, OverflowError, IndexError):
            client.close()
            raise GenerationError("shape") from None


class Direct(_Client):
    """3A uses the exact frozen token arrays and parameter object for every arm."""
    path, stream = "/v1/completions", True

    def __init__(self, prompts):
        from app.generation import CONTEXT, MAX_TOKENS, payload

        self.queries = list(prompts)
        require(self.queries, "empty_prompts")
        self.bodies = {}
        for item in self.queries:
            body = item["payload"]
            ids = body["prompt"]
            require(isinstance(ids, list) and 0 < len(ids) <= CONTEXT - MAX_TOKENS
                    and all(type(token) is int and token >= 0 for token in ids)
                    and body == payload(ids) and item["id"] not in self.bodies, "prompt_drift")
            # Evidence JSON sorts object keys. Restore the exporter's key order
            # from the pinned recipe and verify identical request bytes on replay.
            wire = json.dumps(payload(ids), separators=(",", ":")).encode()
            require(("input_sha256" not in item or sha256(wire).hexdigest() == item["input_sha256"])
                    and item.get("prompt_tokens", len(ids)) == len(ids), "prompt_drift")
            self.bodies[item["id"]] = wire

    def prepare(self, case):
        return self.bodies[case["id"]], {}

    def parse(self, case, chunks, arrival):
        from app.generation import MODEL

        finish, usage, done = None, None, False
        for name, data in _events(chunks):
            require(not done and name == "message", "stream_order")
            if data == "[DONE]":
                done = True
                continue
            event = json.loads(data)
            require("error" not in event, "generator_error")
            require(event["model"] == MODEL, "wrong_model")
            choices = event["choices"]
            require(isinstance(choices, list) and len(choices) <= 1)
            if choices:
                choice = choices[0]
                require(finish is None and choice["index"] == 0, "stream_order")
                arrival.add(choice.get("text", ""))
                finish = choice.get("finish_reason")
                require(finish in (None, "length", "stop"), "finish_reason")
            if event.get("usage") is not None:
                require(usage is None and finish is not None, "stream_order")
                usage = event["usage"]
        require(done and finish and usage, "missing_final")
        n_in, n_out = _usage(usage, len(case["payload"]["prompt"]))
        text = "".join(arrival.parts)
        truncated = case.get("truncations", 0)
        require(type(truncated) is int and truncated >= 0)
        sample = dict(ms={"truncations": truncated}, prompt_tokens=n_in, output_tokens=n_out)
        if finish == "length":
            sample["error"] = "length"
        elif not text.strip():
            sample["error"] = "empty"
        else:
            require(n_out > 0, "usage")
        return dict(answer=text, usage=usage, finish_reason=finish), sample


def _final_event(chunks, arrival):
    final = None
    for name, data in _events(chunks):
        require(final is None, "stream_order")
        event = json.loads(data)
        if name == "error":
            code = event["code"]
            require(type(code) is int and 400 <= code <= 599)
            raise GenerationError(f"http_{code}", event.get("reason"))
        if name == "delta":
            require(event.get("provisional") is True, "unmarked_delta")
            arrival.add(event["text"])
        elif name == "final":
            final = event
        else:
            raise GenerationError("stream_order")
    require(isinstance(final, dict), "missing_final")
    return final


class Full(_Client):
    """3B. Validate tenant, packed evidence and citations separately from answer truth."""
    path = "/answer"

    def __init__(self, tokens, reranked=False, stream=True):
        self.tokens = tokens
        self.reranked = reranked
        self.stream = stream
        self.queries = cases("dev")
        self.owner = {str(d.document_id): d.tenant_id for d in documents()}

    def prepare(self, case):
        tenant = str(case.tenant_id)
        body = dict(tenant_id=tenant, question=case.query, stream=self.stream)
        return json.dumps(body, ensure_ascii=False).encode(), {"Authorization": "Bearer " + self.tokens[tenant]}

    def parse(self, case, chunks, arrival):
        from app.generation import ABSTAIN, validate

        final = _final_event(chunks, arrival) if self.stream else json.loads(b"".join(chunks))
        retrieved, sources, candidates = final["retrieved"], final["sources"], final["candidates"]
        require(isinstance(retrieved, list) and len(retrieved) == len(set(retrieved)) == 5
                and isinstance(candidates, list) and 5 <= len(candidates) <= 20
                and len(set(candidates)) == len(candidates)
                and isinstance(sources, dict) and 1 <= len(sources) <= 5
                and final["support"] == "unverified")
        require(all(self.owner.get(doc) == case.tenant_id for doc in candidates)
                and set(retrieved) <= set(candidates)
                and all(doc in retrieved and short == UUID(doc).hex[:12]
                        for short, doc in sources.items()), "isolation")
        status, answer, refs, reason = (final[k] for k in ("status", "answer", "citations", "reason"))
        require(isinstance(answer, str) and isinstance(refs, list)
                and all(isinstance(s, str) for s in refs))
        if status == "answered":
            require(answer.strip() and answer != ABSTAIN and reason is None)
            require(refs and all(key in sources for key in refs), "accepted_invalid_citation")
        elif status == "abstained":
            require(answer == ABSTAIN and not refs and reason is None)
        else:
            require(status == "invalid" and reason in REJECTIONS and not answer, "invalid_status")
        if self.stream:
            raw = "".join(arrival.parts)
            expected = validate(raw, sources, "length" if reason == "length" else "stop")
            require(all(expected[k] == final[k] for k in ("status", "answer", "citations", "reason")),
                    "final_mismatch")
        n_in, n_out = _usage(final["usage"])
        require(status == "invalid" or n_out > 0, "usage")
        stats = final["timings"]
        require(stats["fallback"] == 0, "fallback")
        require(stats["reranked"] == int(self.reranked), "wrong_arm")
        clocks = {k: stats[k] for k in STAGES}
        if stats["server_ttft_ms"] is None and stats["generation_ttft_ms"] is None:
            require(status == "invalid" and not arrival.times, "timing")
            del clocks["server_ttft_ms"], clocks["generation_ttft_ms"]
        require(all(_number(v) for v in clocks.values())
                and stats["retrieval_ms"] <= stats["generator_dispatch_ms"]
                <= clocks.get("server_ttft_ms", stats["validation_ms"])
                <= stats["validation_ms"]
                and all(type(stats[key]) is int and stats[key] >= 0
                        for key in ("truncations", "rerank_truncations"))
                and isinstance(stats["inter_chunk_ms"], list)
                and all(_number(v) for v in stats["inter_chunk_ms"]), "timing")
        sample = dict(ms=dict(clocks, truncations=stats["truncations"],
                              rerank_truncations=stats["rerank_truncations"]),
                      server_inter_chunk_ms=stats["inter_chunk_ms"], prompt_tokens=n_in,
                      output_tokens=n_out, status=status)
        if status == "invalid":
            sample["error"] = reason
        return final, sample


def _summary(result, rows, elapsed):
    """Include tokens actually consumed by rejected answers in resource accounting."""
    terminal = [r for r in rows if "output_tokens" in r]
    errors = result["errors"]
    prompt = [r["prompt_tokens"] for r in terminal]
    output = [r["output_tokens"] for r in terminal]
    result.update(
        terminal=len(terminal), terminal_latency_ms=percentiles([r["latency"] for r in terminal]),
        rejections={k: v for k, v in errors.items() if k in REJECTIONS},
        failure_reasons=Counter(r["reason"] for r in rows if "reason" in r),
        rejected=sum(errors.get(k, 0) for k in REJECTIONS),
        transport_errors={k: v for k, v in errors.items() if k not in REJECTIONS},
        statuses=Counter(r["status"] for r in terminal if "status" in r),
        invalid_citations=errors.get("accepted_invalid_citation", 0),
        cancellations=errors.get("http_499", 0), output_truncations=errors.get("length", 0),
        truncations=sum(r["ms"].get("truncations", 0) for r in terminal),
        prompt_tokens=sum(prompt), output_tokens=sum(output), output_tokens_s=sum(output) / elapsed,
        prompt_lengths=percentiles(prompt), output_lengths=percentiles(output),
    )
    for key in ("ttft_ms", *STAGES):
        samples = [r["ms"][key] for r in terminal if key in r["ms"]]
        result[key] = percentiles(samples)
        if key.endswith("ttft_ms"):
            result[key.removesuffix("_ms") + "_count"] = len(samples)
    for key, count in (("inter_chunk_ms", "client_intervals"), ("server_inter_chunk_ms", "server_intervals")):
        intervals = [v for r in terminal for v in r.get(key, [])]
        result[key] = percentiles(intervals)
        result[count] = len(intervals)


def measure(url, client, c, rep, trace, pilot=False):
    with Board() as board:
        def collect(result, rows, epoch, elapsed):
            board.observe(result, rows, epoch, elapsed)
            _summary(result, rows, elapsed)

        result = exercise(url, client, c, 5 if pilot else 15, 10 if pilot else 60, trace,
                          seed=5090 + rep, timeout=TIMEOUT, observer=collect)
    result.update(rep=rep, stream=client.stream)
    return result
