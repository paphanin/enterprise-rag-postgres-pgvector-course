"""Exercise the actual course containers. Never connect to an existing project or public URL."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys
from threading import Barrier, Lock
import time
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.demo import (  # noqa: E402
    CheckFailed, SAMPLE, Stack, check, credentials, docker, request, wait_for,
)

A, B, EMPTY, LEGACY = (str(UUID(int=i)) for i in (71, 72, 88, 89))
MARKERS = {A: "ZEPHYR71", B: "SAFFRON72"}
FIELDS = {"chunk_id", "document_id", "title", "content", "metadata", "score"}
PSQL = ["psql", "-X", "-qAt", "-U", "rag_app", "-d", "rag", "-v", "ON_ERROR_STOP=1"]
CLOCK = time.perf_counter


def elapsed(start):
    return round((CLOCK() - start) * 1000, 2)


class Disposable(Stack):
    def sql(self, statement):
        return docker("exec", "-i", self.db, *PSQL, data=statement.encode()).decode().strip()

    def start_api(self):
        self.compose("up", "-d", "--no-build", "--no-deps", "--force-recreate", "api")
        self.get_port()
        wait_for(lambda: request(self.port, "/readyz") == (200, {"status": "ok"}))

    def setup(self, report):
        self.start_db()
        self.db = self.compose("ps", "-q", "postgres").decode().strip()
        # The init scripts on this fresh volume are exactly the original 001-004 layout.
        self.sql(f"""
          INSERT INTO documents VALUES ('{LEGACY}', '{LEGACY}', 'legacy', 'Archive',
                                        1, 'ready', 'v1', now());
        """)
        self.migrate()
        self.migrate()
        check(self.sql(f"SELECT checksum FROM documents WHERE document_id='{LEGACY}'") == "v1",
              "legacy document was lost")
        report["upgrade_preserved_data"] = True
        self.start_api()
        check(request(self.port, "/health") == (200, {"status": "ok"}), "health failed")
        check(self.compose("exec", "-T", "api", "id", "-u").strip() != b"0", "root API")
        for _ in range(2):
            self.compose("exec", "-T", "api", "python", "-m", "app.cli", "seed")
        check(self.sql(f"SELECT count(*) FROM documents WHERE tenant_id='{SAMPLE['tenant_id']}'")
              == "3", "non-idempotent CLI seed")
        cli = self.compose("exec", "-T", "api", "python", "-m", "app.cli", "search", SAMPLE["query"])
        check(json.loads(cli)[0]["title"] == "Password reset policy", "CLI sample failed")
        report["cli_and_repeat_seed"] = True
        # One ready and one ineligible document per tenant, same title across tenants.
        for tenant, marker in MARKERS.items():
            for status, text in (("ready", marker), ("ingesting", "UNPUBLISHED")):
                self.sql(f"""
                    WITH inserted AS (
                      INSERT INTO documents VALUES (gen_random_uuid(), '{tenant}', '{status}',
                        'Locker', 1, '{status}', 's', now()) RETURNING document_id
                    )
                    INSERT INTO chunks (tenant_id, chunk_id, document_id, chunk_index, content,
                                        embedding, embedding_model, content_hash)
                      SELECT '{tenant}', gen_random_uuid(), document_id, 0, 'Locker {text}',
                             '[1,1,1]', 'educational-keyword-v1', 'c' FROM inserted;
                """)

    def isolated_search(self, tenant):
        payload = dict(SAMPLE, tenant_id=tenant, query="Locker", limit=20)
        code, body = request(self.port, "/search", payload)
        check(code == 200 and body["query"] == payload["query"], "HTTP marker search failed")
        rows = body["results"]
        check(len(rows) == 1 and rows[0]["content"] == "Locker " + MARKERS[tenant],
              "isolation or publication failure")

    def verify_http(self, report):
        code, body = request(self.port, "/search", SAMPLE)
        check(code == 200 and set(body) == {"query", "results"} and body["query"] == SAMPLE["query"]
              and len(body["results"]) == 3 and body["results"][0]["title"] == "Password reset policy",
              "sample search failed")
        for row in body["results"]:
            check(set(row) == FIELDS and UUID(row["chunk_id"]) and UUID(row["document_id"])
                  and isinstance(row["metadata"], dict) and isinstance(row["score"], (float, int)),
                  "invalid result shape")
        for bad in ({}, {"query": "test"}, dict(SAMPLE, query=""), dict(SAMPLE, query=" " * 2),
                    dict(SAMPLE, query="z" * 2001), dict(SAMPLE, limit=0), dict(SAMPLE, limit=21),
                    dict(SAMPLE, tenant_id="invalid")):
            status, error = request(self.port, "/search", bad)
            check(status == 422 and isinstance(error["detail"], str), "unsanitized validation")
        code, body = request(self.port, "/search", dict(SAMPLE, tenant_id=EMPTY))
        check(code == 200 and body["results"] == [], "empty tenant returned results")
        self.verify_isolation()
        report["contract"] = True
        start = Barrier(5, timeout=8)
        lock = Lock()
        active = peak = 0

        def client(i):
            nonlocal active, peak
            for j in range(8):
                with lock:
                    active += 1
                    peak = max(active, peak)
                start.wait()
                self.isolated_search((A, B)[(i + j) % 2])
                with lock:
                    active -= 1

        with ThreadPoolExecutor(5) as group:
            list(group.map(client, range(5)))
        check(peak == 5, "did not reach five callers")
        report["smoke"] = {"clients": 5, "validated": 40, "peak_callers": peak,
                           "failures": 0, "leaks": 0, "pool_max": 1, "timed_baseline": False}
        self.metrics()
        logs = self.compose("logs", "--no-color", "api").decode()
        for value in (SAMPLE["query"], A, B, *MARKERS.values(), "Traceback", *(
                self.env[k] for k in ("INGEST_PASSWORD", "SEARCH_PASSWORD", "METRICS_TOKEN"))):
            check(value not in logs, "sensitive API log")
        report["private_metrics_and_log_redaction"] = True

    def verify_isolation(self):
        for tenant in (A, B) * 4:
            self.isolated_search(tenant)

    def metrics(self):
        check(request(self.port, "/metrics")[0] in (401, 403, 404), "public metrics")
        code, body = request(self.port, "/metrics", token=self.env["METRICS_TOKEN"])
        check(code == 200 and all(s in body for s in (
            "rag_requests_total", "rag_request_duration_seconds_bucket", "rag_inflight",
            "rag_stage_duration_seconds_bucket", "rag_pool_used",
        )), "missing metrics")
        check(not any(value in body for value in (A, B, *MARKERS.values(), SAMPLE["query"])),
              "sensitive metric")
        check(re.search(r"^rag_pool_used 0(?:\.0+)?$", body, re.M), "borrowed connection leaked")
        return body

    def timed_failure(self):
        start = CLOCK()
        code, response = request(self.port, "/search", SAMPLE)
        ms = elapsed(start)
        check(isinstance(response.get("detail"), str) and ms <= 2700, "unbounded or invalid failure")
        return {"status": code, "ms": ms}

    def lock_exercise(self, report):
        # A real PostgreSQL lock makes one SQL call time out. The other clients
        # must hit the shorter pool budget. Closing this test-only session unlocks.
        cmd = ["docker", "exec", "-i", self.db, *PSQL]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as holder:
            try:
                holder.stdin.write(b"BEGIN; LOCK TABLE chunks IN ACCESS EXCLUSIVE MODE;\n")
                holder.stdin.flush()
                wait_for(lambda: self.sql(
                    "SELECT count(*) FROM pg_locks WHERE relation='chunks'::regclass"
                    " AND mode='AccessExclusiveLock' AND granted") == "1", 10)
                barrier = Barrier(5, timeout=5)

                def call(_):
                    barrier.wait()
                    return self.timed_failure()

                with ThreadPoolExecutor(5) as group:
                    failures = list(group.map(call, range(5)))
                report["blocked_sql_and_pool"] = {"requests": failures, "failed": len(failures)}
                counts = Counter(item["status"] for item in failures)
                check(counts == {503: 4, 504: 1}, "expected one SQL and four pool timeouts")
            finally:
                holder.stdin.close()
                holder.wait(timeout=10)
        self.recovered(report["blocked_sql_and_pool"], CLOCK())

    def recovered(self, record, start):
        wait_for(lambda: request(self.port, "/readyz") == (200, {"status": "ok"}))
        record["ready_ms"] = elapsed(start)
        failed = []

        def search():
            status, body = request(self.port, "/search", SAMPLE)
            if status != 200:
                failed.append(status)
                return False
            return body["results"][0]["title"] == "Password reset policy"

        wait_for(search)
        record.update(first_search_ms=elapsed(start), failed_search_probes=failed)
        self.verify_isolation()
        self.metrics()
        record["post_recovery_isolation_and_pool"] = True

    def recovery(self, report):
        check(self.sql("SELECT pg_terminate_backend(pid, 3000) FROM pg_stat_activity "
                       "WHERE state='idle' AND usename='rag_search'") == "t",
              "no idle connection available for retry test")
        self.isolated_search(A)
        check('rag_errors_total{kind="retry",stage="sql"} 1.0' in self.metrics(),
              "expected one retry after stale connection")
        report["transient_disconnect_retried_once"] = True
        self.lock_exercise(report)
        docker("stop", "-t", "5", self.db)
        check(request(self.port, "/livez")[0] == 200, "DB loss broke liveness")
        check(request(self.port, "/readyz")[0] == 503, "DB loss kept readiness")
        failure = self.timed_failure()
        check(failure["status"] in (503, 504), "DB loss did not fail closed")
        report["db_restart"] = {"requests": [failure], "failed": 1}
        start = CLOCK()
        docker("start", self.db)
        self.recovered(report["db_restart"], start)

        self.env["TEST_EMBEDDING_DELAY_MS"] = "1100"
        self.start_api()
        failure = self.timed_failure()
        check(failure["status"] == 504, "embedding timeout not enforced")
        report["embedding_timeout"] = {"requests": [failure], "failed": 1}
        self.env["TEST_EMBEDDING_DELAY_MS"] = "0"
        start = CLOCK()
        self.start_api()
        self.recovered(report["embedding_timeout"], start)

        self.compose("down")
        self.compose("up", "-d", "--no-build", "--no-deps", "api")
        self.get_port()
        wait_for(lambda: request(self.port, "/livez")[0] == 200)
        check(request(self.port, "/readyz")[0] == 503, "ready before database startup")
        start = CLOCK()
        self.compose("up", "-d", "postgres")
        report["cold_restart"] = {"api_alive_before_db": True}
        self.recovered(report["cold_restart"], start)


def deployment(image, config, report):
    app = Stack("ragdeploy-" + secrets.token_hex(10), image, config)
    app.env["API_PORT"] = "0"
    bad = app.name + "-broken"
    built = False
    try:
        app.deploy(image, None)
        report["fresh_deploy_and_auth"] = True
        ids = app.compose("ps", "-q", "api", "postgres").decode().split()
        check(len(ids) == 2, "missing demo container")
        stats = docker("stats", "--no-stream", "--format", "{{json .}}", *ids)
        report["post_smoke_sample"] = {
            row["Name"].removeprefix(app.name + "-").removesuffix("-1"):
                {k: row[k] for k in ("CPUPerc", "MemUsage", "PIDs")}
            for row in map(json.loads, stats.splitlines())
        }
        snapshot = app.backup()
        restore = Stack("ragrestore-" + secrets.token_hex(10), image, config)
        restore.env["API_PORT"] = "0"
        try:
            restore.restore_fresh(snapshot)
            restore.activate(image)
            report["restore_verified_bytes"] = len(snapshot)
        finally:
            restore.compose("down", "--volumes")
        # Create a separate, unready image. Its process has no network listener.
        docker("build", "-t", bad, "-", data=(
            f'FROM {image}\nCMD ["python","-c","import time; time.sleep(60)"]\n').encode())
        built = True
        try:
            app.deploy(bad, image, timeout=3)
        except CheckFailed as exc:
            check("prior image restored and verified" in str(exc), "rollback failed")
            report["failed_candidate_rolled_back"] = True
        else:
            raise CheckFailed("broken image passed")
    finally:
        app.compose("down", "--volumes")
        if built:
            docker("image", "rm", bad)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["integration", "recovery", "all"], default="all")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--image", help="Already built local course image")
    args = parser.parse_args()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        check(not args.output.exists(), "refusing to replace evidence")
    name = "ragcheck-" + secrets.token_hex(10)
    config = credentials()
    image = args.image or name + "-api"
    check(re.fullmatch(r"[A-Za-z0-9_./:-]+", image), "invalid image reference")
    app = Disposable(name, image, config, overlay="test")
    report = {"suite": args.suite, "project": name, "passed": False,
              "timer": "perf_counter", "source_command": "python tests/integration/stack.py --suite " + args.suite}

    def step(label):
        report["stage"] = label
        print(label, flush=True)

    built = False
    try:
        try:
            if not args.image:
                step("image build")
                docker("build", "-t", image, ".", timeout=900)
                built = True
            report["image_id"] = docker("image", "inspect", image, "--format", "{{.Id}}").decode().strip()
            step("migration and CLI")
            app.setup(report)
            step("SQL isolation and atomic writes")
            app.compose("exec", "-T", "api", "python", "-m", "unittest", "discover",
                        "-s", "tests/integration", "-p", "test_storage.py", "-v")
            report["storage"] = True
            step("contract, metrics and concurrent isolation")
            app.verify_http(report)
            if args.suite in ("recovery", "all"):
                step("bounded failure and recovery")
                app.recovery(report)
                step("private deployment, restore and rollback")
                deployment(image, config, report)
        finally:
            app.compose("down", "--volumes")
            if built:
                docker("image", "rm", image)
            check(not docker("volume", "ls", "-q", "--filter",
                             f"label=com.docker.compose.project={name}").strip(), "cleanup failed")
        report.update(passed=True, stage="complete")
    except Exception as error:
        report["error"] = str(error) if isinstance(error, CheckFailed) else type(error).__name__
    text = json.dumps(report, indent=2)
    if args.output:
        with args.output.open("x", encoding="utf-8") as file:
            print(text, file=file)
    print(text)
    return int(not report["passed"])


if __name__ == "__main__":
    sys.exit(main())
