"""Benchmark reranking in isolation with the sealed Phase 1 retrieval control."""
import argparse
import json

from bench.cache import fetch
from bench.evidence import Attempt, ROOT, command, read, source, verify, write
from bench.fixtures import cases
from bench.load import connect
from bench.phase1 import measure, validate
from bench.quality import compare
from bench.stack import Lab, free_mib
from scripts.demo import check

MODEL = "BAAI/bge-reranker-v2-m3"
REV = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
RULES = dict(model=MODEL, revision=REV, license="Apache-2.0", precision="bf16",
             max_tokens=512, depth=[10, 20], batches=[1, 8], k=5, no_generator=True,
             development="Maximize nDCG@5 then Recall@5, minimize compute p95 then depth then batch",
             replay="Exact held-out IDs and scores, C5 pilot p95 within 25% of control",
             promotion="gain >= .02 nDCG@5, no recall loss, <= 25% C5 paired p95 increase, zero normal failures")


def restore(lab, folder, decision):
    lab.run.step("restore immutable Phase 1 index into empty project")
    lab.start_db()
    lab.compose("exec", "-T", "postgres", "pg_restore", "-U", "rag_app", "--single-transaction",
                "--clean", "--if-exists", "--no-owner", "--no-acl", "-d", "rag",
                data=(folder / "index.dump").read_bytes())
    lab.migrate()
    check(lab.snapshot() == decision["index"], "restored snapshot drift")
    lab.sql("ANALYZE documents; ANALYZE chunks_e5_v1;")
    lab.use(*decision["encoder"])
    lab.run.checks["restored"] = True


def replay(lab, folder, decision):
    run = lab.run
    run.step("phase 1 compatibility replay")
    arm = decision["arm"]
    old = read(folder / f"quality-{arm}.json")
    q = lab.offline("quality", "--split", "heldout")
    diff = compare(old, q)
    check(not diff["changes"], "replay quality drift")
    stats = measure(lab, arm, 5, 1, decision["encoder"], True)
    lab.stop()
    ratio = stats["latency_ms"]["p95"] / decision["c5"][arm]["p95_ms"]
    run.save("replay", dict(stats=stats, comparison=diff, latency_ratio=ratio, snapshot=lab.snapshot()))
    check(.75 <= ratio <= 1.25 and stats["max_inflight"] == 5 and not stats["failed"],
          "investigate replay latency drift")
    run.checks["replay"] = True


def configure(lab, selection, active, fault=False):
    lab.overlays = ["compose.rerank.yaml"]
    lab.env.update(RERANKER="bge" if active else "off",
                   RERANK_BATCH=str(selection["batch"]), CANDIDATE_DEPTH=str(selection["depth"]),
                   RERANK_FALLBACK="1" if fault else "0", TEST_RERANK_FAILURE="1" if fault else "0")


def rank_sweep(lab, split, old, options=None):
    from bench.ranking import verify_control
    lab.stop()
    lab.run.step(f"paired frozen candidate sweep {split}")
    extra = [] if not options else ["--depth", str(options["depth"]), "--batch", str(options["batch"])]
    report = json.loads(lab.compose("run", "--no-deps", "--rm", "-T", "api", "python",
                                    "-m", "bench.ranking", split, *extra, timeout=1500))
    lab.run.save(f"ranking-{split}", report)
    check(verify_control(report, old), "Phase 1 control mismatch")
    if options:
        check(all(report[k] == options[k] for k in ("depth", "batch")), "selection drift")
    print(split, report["depth"], report["batch"], report["delta_ndcg"], report["delta_recall"], flush=True)
    lab.run.checks[f"{split}_control"] = True
    return report


def exercise_failure(lab, selection, dev):
    lab.run.step("one transient ranker failure and recovery")
    lab.stop()
    configure(lab, selection, True, True)
    lab.start()
    case = cases("dev")[0]
    body = json.dumps(dict(tenant_id=str(case.tenant_id), query=case.query, limit=5))
    client = connect(lab.url)
    evidence = []
    try:
        for expected in (1, 0):
            client.request("POST", "/search", body, {"Content-Type": "application/json"})
            response = client.getresponse()
            data = json.loads(response.read())
            check(response.status == 200, "failed recovery request")
            timings = json.loads(response.getheader("X-Stage-Ms"))
            check(timings["fallback"] == expected and bool(response.getheader("X-Rerank-Fallback")) == bool(expected),
                  "missing fallback flag")
            results = data["results"]
            if expected:
                actual = [{"document_id": r["document_id"], "score": r["score"]} for r in results]
                check(actual == dev["control"][case.id], "fallback changed authorized order")
            else:
                check(len(results) == 5 and all("reranker_score" in r for r in results), "no recovery")
            evidence.append({"status": response.status, "timings": timings})
    finally:
        client.close()
    lab.run.save("fault", evidence)
    lab.stop()
    lab.run.checks["fault"] = True


def sequence():
    for c in (5, 1, 10):
        for rep in (1, 2, 3):
            for arm in (("R0", "R1") if rep % 2 else ("R1", "R0")):
                yield arm, c, rep


def benchmark(run, lab, folder, p1):
    from bench.decision2 import decide, markdown
    from bench.ranking import markdown as ranking_markdown

    restore(lab, folder, p1)
    replay(lab, folder, p1)
    arm = p1["arm"]
    dev = rank_sweep(lab, "dev", read(folder / f"dev-quality-{arm}.json"))
    selected = run.save("frozen", dict(depth=dev["depth"], batch=dev["batch"],
        encoder=p1["encoder"], index=p1["index"], schedule=list(sequence()),
        profiles={"R0": "disabled", "R1": MODEL + "@" + REV}))
    quality = rank_sweep(lab, "heldout", read(folder / f"quality-{arm}.json"), selected)
    exercise_failure(lab, selected, dev)
    results = []
    for name in ("R0", "R1"):
        configure(lab, selected, name == "R1")
        pilot = measure(lab, name, 5, 0, p1["encoder"], True)
        check(not pilot["failed"] and pilot["max_inflight"] == 5, "invalid online pilot")
    for name, c, rep in sequence():
        configure(lab, selected, name == "R1")
        results.append(measure(lab, name, c, rep, p1["encoder"]))
    run.save("timings", results)
    lab.stop()
    choice = decide(results, quality)
    choice.update(depth=selected["depth"], batch=selected["batch"], index=p1["index"],
                  encoder=p1["encoder"], revision=REV, model=MODEL, precision="bf16")
    run.report = (markdown(results, quality, choice) + "\n\n## Development sweep\n\n" +
                  ranking_markdown(dev) + "\n\nOnly the development split selected depth and batch. "
                  "The same frozen multilingual questions and labels were used in both phases. "
                  "The independent [label audit](../../../../docs/label-review.md) is an agent review. "
                  "No human bilingual adjudication took place. See [failure exercise](fault.json) and "
                  "[replay](replay.json). No generator was running.\n")
    run.step("post-run compatibility with reranking disabled")
    lab.overlays = []
    lab.use(*p1["encoder"])
    before = read(folder / f"quality-{arm}.json")
    after = lab.offline("quality", "--split", "heldout")
    post = run.save("compatibility", compare(before, after))
    run.checks["compatibility"] = not post["changes"] and lab.snapshot() == p1["index"]
    cmd = ["docker", "run", "--rm", "rag5090-course:local", "python", "-m", "unittest",
           "discover", "-s", "tests", "-v"]
    run.commands.append(cmd)
    write(run.path / "compatibility.log", command(*cmd))
    run.checks["course_unit_replay"] = True
    run.checks["source"] = source() == run.inputs["source"]
    run.checks["C5"] = all(not r["failed"] and not r["warmup_errors"] and r["max_inflight"] == 5
                           for r in results if r["concurrency"] == 5)
    run.decision = choice


def main(p1_run):
    p1, digest = verify(1, p1_run)
    with Attempt(2, RULES, {"phase1": digest}) as run:
        check(not command("git", "status", "--porcelain", "--", ".", ":(exclude)reports"),
              "snapshot sources first")
        check(free_mib() >= 24000, "GPU unavailable or occupied")
        fetch()
        fetch(MODEL, REV)
        validate(run)
        with Lab(run) as lab:
            benchmark(run, lab, ROOT / "phase-1" / p1_run, p1)
        run.checks["unloaded"] = free_mib() > 24000
    verify(2, run.id, {"phase1": digest})
    return run.id


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase1", required=True)
    print(main(parser.parse_args().phase1))
