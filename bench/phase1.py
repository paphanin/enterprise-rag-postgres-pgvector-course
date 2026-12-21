"""Run from the repo root with Python 3.12. Never reuses an old test database."""
import argparse
import re
import subprocess
import sys

from bench.cache import fetch
from bench.evidence import Attempt, command, read, source, verify, write
from bench.load import Search, exercise
from bench.quality import compare
from bench.stack import Lab, free_mib
from bench.telemetry import Board
from scripts.demo import check, docker, request

RULES = dict(objective="C5 median paired p95 ratio <= .90, throughput ratio >= .95",
             quality="no pooled hybrid Recall@5 or MRR@5 loss or new top-1 miss",
             reliability="zero isolation failures, zero unexpected C5 errors",
             pilot="5 s warm, 10 s measured C5. Choose fastest eligible GPU p95 on dev",
             batching="D if p95 GPU queue > 1 ms. Stop batch pilots at <5% gain or <2 GiB free",
             indexing="Fastest FP32 through commit, validate sealed index with serving encoder",
             proposed_budget_ms=250, cpu_threads=4, tf32=False, query_cache=False,
             retrieval="ready exact cosine + english websearch, top40 each, RRF60, dedup documents")


def validate(run):
    run.step("unit and integration")
    for name, file in (("course", "Dockerfile"), ("encoder", "Dockerfile.encoder")):
        cmd = ["build", "-q", "-f", file, "-t", f"rag5090-{name}:local", "."]
        run.commands.append(["docker", *cmd])
        image = docker(*cmd, timeout=1800).decode().strip()
        write(run.path / f"{name}.image", image)
    cmd = ["run", "--rm", "rag5090-course:local", "python", "-m", "unittest", "discover", "-s", "tests", "-v"]
    run.commands.append(["docker", *cmd])
    write(run.path / "tests.log", command("docker", *cmd))
    run.checks["unit"] = True
    cmd = [sys.executable, "tests/integration/stack.py", "--suite", "all", "--image",
           "rag5090-course:local", "--output", str(run.path/"integration.json")]
    run.commands.append(cmd)
    subprocess.run(cmd, check=True, timeout=900)
    run.checks["integration"] = read(run.path / "integration.json")["passed"]


def measure(lab, arm, c, rep, profile, pilot=False):
    run = lab.run
    tag = f"{'pilot' if pilot else 'load'}-{arm}-c{c}-r{rep}"
    run.step(tag)
    if lab.profile != arm or not lab.running:
        lab.use(*profile)
        lab.start()
        lab.profile = arm
    with Board() as board:
        result = exercise(lab.url, Search(reranked=arm == "R1"), c, 5 if pilot else 15, 10 if pilot else 60,
                          run.path / (tag + ".jsonl.gz"), seed=5090 + rep, observer=board.observe)
    status, metrics = request(lab.port, "/metrics", token=lab.env["METRICS_TOKEN"])
    check(status == 200, "scrape failed")
    write(run.path / (tag + ".prom"), metrics)
    model_memory = {k: int(float(v)) for k, v in re.findall(
        r'rag_model_memory_bytes\{kind="([a-z_]+)"\} ([^\n]+)', metrics)}
    result.update(arm=arm, rep=rep, precision=profile[1], model_memory=model_memory)
    run.save(tag, result)
    print(arm, c, result["latency_ms"], round(result["validated_s"], 2), result["errors"], flush=True)
    check(not any("isolation" in e for e in (result["errors"], result["warmup_errors"])),
          "tenant mismatch")
    return result


def index(lab, device, size, repeat=False):
    run = lab.run
    run.step(f"index {device} batch {size}")
    lab.use(device)
    lab.sql("TRUNCATE chunks, chunks_e5_v1, documents;")
    with Board() as board:
        row = lab.offline("index", "--size", str(size), *(["--repeat"] if repeat else []))
    row["board_peak_mib_including_load"] = max((p[2] for p in board.samples), default=None)
    row["snapshot"] = lab.snapshot()
    print(device, size, round(row["chunks_s"], 2), "chunks/s", round(row["index_s"], 2), "s", flush=True)
    return row


def quality(lab, arm, profile, split):
    lab.run.step(f"{split} quality {arm}")
    lab.use(*profile)
    result = lab.offline("quality", "--split", split)
    name = ("dev-" if split == "dev" else "") + "quality-" + arm
    return lab.run.save(name, result)


def paired(profiles, candidate):
    for c in (5, 1, 10):
        arms = ["A"]
        if candidate:
            if c == 5 and candidate != "B":
                arms.append("B")
            arms.append(candidate)
        for rep in (1, 2, 3):
            for arm in arms if rep % 2 else reversed(arms):
                yield arm, c, rep, profiles[arm]


def benchmark(lab, gpu):
    from bench.decision import decide, markdown
    run = lab.run
    lab.start_db()
    lab.migrate()
    profiles = {"A": ["cpu", "fp32", 1]}
    if gpu:
        profiles["B"] = ["cuda", "fp32", 1]
    sizes = [1, 32]
    for arm, profile in list(profiles.items()):
        run.step("real forward " + arm)
        lab.use(*profile)
        env = run.save("environment-" + arm, lab.offline("preflight"))
        check(not env["tf32"] and env["known_retrieval"], "precision or known hit")
        if env.get("bf16"):
            profiles["C"] = ["cuda", "bf16", 1]
        pilot = run.save("batch-pilot-" + arm, lab.offline("pilot"))
        if arm == "B":
            choices = [b for b in pilot["batches"] if "error" not in b]
            check(any(b["batch"] == 32 for b in choices), "common batch unavailable")
            fastest = max(choices, key=lambda b: b["chunks_s"])["batch"]
            if fastest not in sizes:
                sizes.append(fastest)
    run.checks["real_preflight"] = True
    records = []
    for device in (["cpu", "cuda"] if gpu else ["cpu"]):
        for size in (sizes if device == "cuda" else [1, 32]):
            row = index(lab, device, size, repeat=device == "cpu" and size == 32)
            records.append(run.save(f"index-{device}-{size}", row))
    run.save("indexing", records)
    winner = min(records, key=lambda r: r["index_s"])
    if winner != records[-1]:
        replay = run.save("reference-build", index(lab, winner["device"], winner["batch"]))
        check(replay["snapshot"] == winner["snapshot"], "index reproducibility")
    fixed = winner["snapshot"]
    run.save("reference", winner)
    run.checks["index"] = True
    (run.path / "index.dump").write_bytes(lab.backup())
    lab.sql("ANALYZE documents; ANALYZE chunks_e5_v1;")
    pilots, dev = {}, {}
    for arm, profile in profiles.items():
        pilots[arm] = measure(lab, arm, 5, 0, profile, True)
        dev[arm] = quality(lab, arm, profile, "dev")
    check(not pilots["A"]["failed"] and pilots["A"]["max_inflight"] == 5, "CPU pilot")
    def eligible(arm):
        return (not pilots[arm]["failed"] and pilots[arm]["max_inflight"] == 5
                and compare(dev["A"], dev[arm])["passed"])

    options = [arm for arm in ("B", "C") if arm in profiles and eligible(arm)]
    speed = lambda arm: pilots[arm]["latency_ms"]["p95"]
    best = min(options, key=speed) if options else None
    if best and pilots[best]["stages"]["queue"]["p95"] > 1:
        profiles["D"] = ["cuda", profiles[best][1], 5]
        pilots["D"] = measure(lab, "D", 5, 0, profiles["D"], True)
        dev["D"] = quality(lab, "D", profiles["D"], "dev")
        if eligible("D") and speed("D") < speed(best):
            best = "D"
    if gpu and not best:
        best = "B"  # keep the required FP32 control even when it cannot be promoted
    run.save("profiles", profiles)
    run.save("frozen", dict(candidate=best, index=fixed, eligible=options,
                             schedule=list(paired(profiles, best))))
    checks = {arm: quality(lab, arm, profile, "heldout") for arm, profile in profiles.items()}
    differences = {a: run.save("comparison-" + a, compare(checks["A"], q))
                   for a, q in checks.items() if a != "A"}
    run.checks["fixed_snapshot"] = lab.snapshot() == fixed
    timings = [measure(lab, *row) for row in paired(profiles, best)]
    run.save("timings", timings)
    lab.stop()
    check(lab.snapshot() == fixed, "index drift")
    if not gpu:
        run.report = "GPU unavailable. CPU A completed separately. Inspect timings.json and quality-A.json.\n"
        run.step("GPU profile unavailable")
        return
    run.step("decision")
    decision = decide(timings, best, differences[best])
    if not eligible(best):
        decision.update(arm="A", reason="GPU candidate did not pass the development sweep")
    decision.update(index_device=winner["device"], index_batch=winner["batch"], index=fixed,
                    encoder=profiles[decision["arm"]], model=checks["A"]["model"])
    run.report = markdown(timings, decision, records, checks, differences)
    run.step("cold restart and index verification")
    lab.compose("restart", "postgres")
    lab.start_db()
    lab.use(*decision["encoder"])
    lab.start()
    from bench.load import connect
    client = connect(lab.url)
    try:
        check("error" not in Search()(client, 0), "cold restart smoke failed")
    finally:
        client.close()
    lab.stop()
    run.checks["restart"] = lab.snapshot() == fixed
    run.checks["C5"] = all(r["max_inflight"] == 5 and not r["failed"] and not r["warmup_errors"]
                           for r in timings if r["concurrency"] == 5)
    run.checks["source"] = source() == run.inputs["source"]
    run.decision = decision


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cpu-only", action="store_true", help="Unsealed CPU evidence if CUDA unavailable")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.preflight:
        from bench.evidence import environment
        print(environment())
        return
    with Attempt(1, RULES) as run:
        check(not command("git", "status", "--porcelain", "--", ".", ":(exclude)reports"),
              "Commit or snapshot benchmark sources first")
        fetch()
        validate(run)
        free = 0
        if not args.cpu_only:
            try:
                free = free_mib()
            except (FileNotFoundError, subprocess.CalledProcessError):
                pass
        if 0 < free < 24000:
            raise RuntimeError("GPU occupied. Free the isolated device before benchmarking")
        with Lab(run) as lab:
            benchmark(lab, free >= 24000)
    verify(1, run.id)
    return run.id


if __name__ == "__main__":
    result = main()
    if result:
        print(result)
