"""Private vLLM lifecycle, immutable inputs and independent scheduler observations."""
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets
from threading import Event, Thread
from time import perf_counter

from bench.evidence import digest, read, write
from bench.fixtures import TENANTS
from bench.generation_load import Direct
from bench.load import connect
from bench.phase2 import configure
from bench.stack import Lab, free_mib
from scripts.demo import check, docker, wait_for

TAG = "vllm/vllm-openai:v0.30.0@sha256:8a69ffad015f138d7170c4ddc429e230a3bc1c1719f67e14324749df200a4b90"


def get(url, path):
    conn = connect(url, timeout=4)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        body = response.read().decode()
        if response.status != 200:
            raise OSError("service unavailable")
        return body
    finally:
        conn.close()


def metrics(url):
    result = {}
    for line in get(url, "/metrics").splitlines():
        if line.startswith("vllm:"):
            key = line[5:].split("{")[0]
            if " " not in key:
                result[key] = float(line.split()[-1])
    return result


class Scheduler:
    """Server counters span warmup + measured requests. They are not client TTFT."""
    def __init__(self, url):
        self.url = url
        self.stop = Event()
        self.samples = []
        self.gaps = 0

    def watch(self):
        while not self.stop.wait(.5):
            try:
                m = metrics(self.url)
                self.samples.append([round(perf_counter()-self.start, 3),
                    m.get("num_requests_running"), m.get("num_requests_waiting"),
                    m.get("kv_cache_usage_perc")])
            except (OSError, ValueError):
                self.gaps += 1

    def __enter__(self):
        self.before = metrics(self.url)
        self.start = perf_counter()
        self.thread = Thread(target=self.watch, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join(timeout=6)

    def summary(self):
        after = metrics(self.url)
        data = dict(columns=["offset_s", "running", "waiting", "kv_fraction"], interval_ms=500,
                    samples=self.samples, missing=self.gaps, window="includes warmup and drain")
        for i, name in enumerate(("max_running", "max_waiting", "max_kv_fraction"), 1):
            data[name] = max((row[i] for row in self.samples if row[i] is not None), default=None)
        for stat, name in (("request_queue_time_seconds", "mean_queue_ms"),
                           ("time_to_first_token_seconds", "mean_ttft_ms"),
                           ("iteration_tokens_total", "mean_tokens_per_engine_iteration")):
            n, total = stat + "_count", stat + "_sum"
            count = after.get(n, 0) - self.before.get(n, 0)
            if count and total in after:
                factor = 1000 if "seconds" in stat else 1
                data[name] = (after[total] - self.before.get(total, 0)) * factor / count
                data[name + "_count"] = count
        return data


class ServingLab(Lab):
    def __init__(self, run):
        super().__init__(run)
        self.tokens = {str(t): secrets.token_hex(32) for t in TENANTS}
        self.env.update(TENANT_TOKENS=json.dumps({v: k for k, v in self.tokens.items()}),
                        GEN_SEQUENCES="10")
        self.sequences = None
        self.serving = None
        self.starts = []
        self.releases = []

    def __exit__(self, *args):
        # Keep the generator volume in the project definition during final cleanup,
        # even after the generation-free compatibility checks.
        if "compose.generator.yaml" not in self.overlays:
            self.overlays.append("compose.generator.yaml")
        return super().__exit__(*args)

    def generation_overlay(self, p2, active):
        configure(self, p2, active)
        self.overlays.append("compose.generator.yaml")

    def stop(self):
        if self.running:
            self.compose("rm", "-s", "-f", "api")
            self.running = False
            self.serving = None
            # Eager vLLM can keep additional allocator blocks after a long run.
            # Check removal and remaining headroom independently of that allocator.
            wait_for(lambda: free_mib() > (8192 if self.sequences else 24000), 45)
            check(not self.compose("ps", "-q", "api").strip(), "retrieval worker still running")
            self.releases.append(dict(before=self.api_idle, after=free_mib(), engine=self.sequences))

    def upstream(self, p2, arm):
        if self.running and self.serving == arm:
            return
        self.stop()
        self.api_idle = free_mib()
        self.generation_overlay(p2, arm == "G1")
        self.start()
        self.serving = arm

    def preflight(self):
        cli = ["run", "--rm", "--gpus", "1", "--entrypoint", "vllm", TAG, "serve", "--help=all"]
        self.run.commands.append(["docker", *cli])
        help_text = docker(*cli, timeout=300).decode(errors="replace")
        flags = re.findall(r"^\s+- (--[a-z0-9-]+)$", Path("compose.generator.yaml").read_text(), re.M)
        check(all(flag in help_text for flag in flags), "installed CLI does not support configuration")
        self.run.save("cli", dict(image=TAG, checked_flags=flags, free_mib=free_mib(),
                                  help_sha256=sha256(help_text.encode()).hexdigest()))
        self.run.checks["cli"] = True

    def freeze(self, p1, p2, p2_folder):
        self.run.step("pack selected context and measure upstream headroom")
        self.use(*p1["encoder"])
        args = ["--depth", str(p2["depth"])]
        if p2["arm"] == "R1":
            args += ["--rerank", str(p2["batch"])]
        packed = json.loads(self.compose("run", "--rm", "-T", "--no-deps", "api",
                                        "python", "-m", "bench.prompts", *args))
        old = read(p2_folder / "ranking-dev.json")["cases"]
        check([(r["id"], r[p2["arm"]]) for r in old] ==
              [(r["id"], r["retrieved"]) for r in packed["prompts"]], "packed evidence drift")
        self.run.save("prompts", packed)
        file = self.run.path / "prompts.json"
        self.packed = read(file)
        self.direct = Direct(self.packed["prompts"])
        self.run.checks["frozen_prompts"] = True
        headroom = {"idle": free_mib()}
        for arm in ("G0", "G1"):
            self.upstream(p2, arm)
            headroom[arm] = free_mib()
            self.stop()
        headroom["after_release"] = free_mib()
        self.run.save("headroom", dict(free_mib=headroom, input_digest=digest(file),
            generator_kv_bytes=4294967296, minimum_free_before_load_mib=20480))
        check(min(headroom.values()) > 20480, "insufficient GPU headroom for this profile")
        # 3A has no running database, retrieval worker, or reranker.
        self.compose("stop", "postgres")

    def stop_engine(self):
        if self.sequences is None:
            return
        self.compose("rm", "-s", "-f", "generator", timeout=90)
        self.sequences = None
        wait_for(lambda: free_mib() > 24000, 45)

    def engine(self, n):
        if self.sequences == n:
            return
        check(n in (1, 10), "invalid scheduler")
        self.stop_engine()
        self.run.step(f"vLLM start, scheduler capacity {n}")
        self.env["GEN_SEQUENCES"] = str(n)
        info = dict(sequences=n, free_before_mib=free_mib())
        start = perf_counter()
        self.compose("up", "-d", "--no-deps", "--force-recreate", "generator", timeout=600)
        host = self.compose("port", "generator", "8000").decode().strip()
        check(host.startswith("127.0.0.1:"), "nonlocal model binding")
        self.engine_url = "http://" + host
        wait_for(lambda: get(self.engine_url, "/health") is not None, 420)
        info["startup_s"] = perf_counter() - start
        info["version"] = json.loads(get(self.engine_url, "/version"))["version"]
        check(info["version"].startswith("0.30.0"), "vLLM version drift")
        self.sequences = n
        conn = connect(self.engine_url, 55)
        driver = Direct(self.packed["sanity"])
        try:
            info["sanity"] = [driver.answer(conn, case) for case in driver.queries]
        finally:
            conn.close()
        check("blue" in info["sanity"][0]["answer"].lower()
              and "ฟ้า" in info["sanity"][1]["answer"], "bilingual preflight failed")
        info["through_warm_s"] = perf_counter() - start
        info["free_after_mib"] = free_mib()
        info["device_delta_mib"] = info["free_before_mib"] - info["free_after_mib"]
        stats = self.compose("stats", "--no-stream", "--format", "{{.MemUsage}}", "generator")
        info["container_ram"] = stats.decode().strip()
        logs = docker("logs", self.compose("ps", "-q", "generator").decode().strip()).decode(errors="replace")
        match = re.search(r"Model loading took ([\d.]+) GiB memory", logs)
        info["weights_gib_reported"] = float(match[1]) if match else None
        self.starts.append(info)
        self.run.save(f"engine-start-{len(self.starts):02}", info)
