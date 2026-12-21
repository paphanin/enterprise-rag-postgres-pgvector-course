"""Two independently measured contracts, linked to the same verified retrieval state."""
import argparse
from pathlib import Path
import subprocess
import sys

from bench import decision3, faults, grounding, qwen
from bench.all_phases import _verify, _linked, RUN_ID
from bench.cache import fetch
from bench.engine import ServingLab, Scheduler
from bench.evidence import Attempt, ROOT, command, digest, read, source, verify, write
from bench.fixtures import cases
from bench.generation_load import Full, GenerationError, measure, REJECTIONS
from bench.load import connect
from bench.phase1 import validate
from bench.phase2 import restore, MODEL as RANKER, REV as RANKER_REV
from bench.stack import free_mib
from scripts.demo import check, wait_for

RULES = dict(model=qwen.MODEL, revision=qwen.REV, license="Apache-2.0", precision="bf16",
             context_tokens=2048, output_tokens=64, seed=5090, temperature=0, prefix_cache=False,
             engine="Higher C5 median validated throughput, tie by lower terminal p95",
             limits=[1, 10], kv_bytes=4294967296, max_batched_tokens=2048,
             path="No drop in either accuracy. If tied prefer faster. Require p95 ratio <=1.25 for gains.",
             delivery="Matched C5 comparison. Deltas provisional, final validation mandatory.",
             reliability="No tenant leaks, accepted invalid IDs, fallback or transport failures at C5",
             labels=grounding.fingerprint())


def pairs(arms, levels=(5, 1, 10)):
    for c in levels:
        for rep in (1, 2, 3):
            for arm in (arms if rep % 2 else arms[::-1]):
                yield arm, c, rep


def measure_one(lab, stage, arm, c, rep, client, pilot=False):
    tag = f"{stage}-{'pilot-' if pilot else ''}{arm}-c{c}-r{rep}"
    run = lab.run
    run.step(tag)
    target = lab.engine_url if stage == "3a" else lab.url
    with Scheduler(lab.engine_url) as observed:
        row = measure(target, client, c, rep, run.path / f"{tag}.jsonl.gz", pilot)
    row.update(arm=arm, engine_metrics=observed.summary(), sequences=lab.sequences,
               path=lab.serving, stage=stage)
    run.save(tag, row)
    print(tag, row["terminal_latency_ms"], round(row["validated_s"], 3),
          row["errors"], row["warmup_errors"], flush=True)
    for issues in (row["errors"], row["warmup_errors"]):
        check(not set(issues).intersection({"isolation", "fallback", "wrong_arm", "accepted_invalid_citation"}),
              "invalid generation path")
        if c == 5:
            check(not set(issues) - REJECTIONS, "C5 transport or validation failure")
    check(row["max_inflight"] == c and row["terminal"] > 0, "invalid load sample")
    return row


def fixed(lab):
    run = lab.run
    # The only active process in this project during 3A is vLLM.
    check(not lab.running, "retrieval process running")
    recipe = {"prompts": digest(run.path / "prompts.json"), "rules": RULES,
              "compose": digest(Path("compose.generator.yaml"))}
    for n in RULES["limits"]:
        lab.engine(n)
        services = lab.compose("ps", "--services", "--status", "running").decode().splitlines()
        check(services == ["generator"], "invalid 3A isolation")
        measure_one(lab, "3a", f"S{n}", 5, 0, lab.direct, True)
    arms = ("S1", "S10")
    run.save("frozen-3a", dict(recipe=recipe, schedule=list(pairs(arms))))
    rows = []
    for arm, c, rep in pairs(arms):
        lab.engine(int(arm[1:]))
        rows.append(measure_one(lab, "3a", arm, c, rep, lab.direct))
    run.save("3a", rows)
    check(recipe["prompts"] == digest(run.path / "prompts.json"), "prompt drift")
    engine = run.save("selection-3a", decision3.select_engine(rows))
    run.checks["generator_only"] = True
    print("Selected scheduler:", engine["arm"], engine["reason"], flush=True)
    return engine, rows


def answers(lab, p2, arm):
    run = lab.run
    run.step(f"held-out answers {arm}")
    lab.upstream(p2, arm)
    client = Full(lab.tokens, reranked=arm == "G1")
    conn = connect(lab.url, 55)
    responses = {}
    try:
        for case in cases("heldout"):
            try:
                responses[case.id] = client.answer(conn, case)
            except GenerationError as exc:
                responses[case.id] = {"error": exc.code}
    finally:
        conn.close()
    run.save("answers-" + arm, responses)
    report = run.save("quality-" + arm, grounding.evaluate("heldout", responses))
    print(arm, "supported", report["supported"], "abstentions", report["correct_abstentions"],
          "pending", report["pending"], "failures", report["task_failures"], flush=True)
    check(not report["accepted_invalid_ids"] and not report["task_failures"], "invalid quality run")
    return report


def live(lab, engine, p2):
    run = lab.run
    lab.engine(engine["sequences"])
    lab.start_db()
    check(lab.snapshot() == p2["index"], "retrieval snapshot drift")
    arms = ("G0", "G1")
    run.save("frozen-3b", dict(sequences=lab.sequences, schedule=list(pairs(arms)),
                                rules=RULES, encoder=p2["encoder"], depth=p2["depth"],
                                batch=p2["batch"], index=p2["index"],
                                engine_digest=digest(run.path / "selection-3a.json")))
    for arm in arms:
        lab.upstream(p2, arm)
        check(free_mib() > 4096, "insufficient headroom")
        measure_one(lab, "3b", arm, 5, 0, Full(lab.tokens, arm == "G1"), True)
    quality = {arm: answers(lab, p2, arm) for arm in arms}
    run.save("quality-paired", grounding.compare(quality["G0"], quality["G1"]))
    rows = []
    for arm, c, rep in pairs(arms):
        lab.upstream(p2, arm)
        rows.append(measure_one(lab, "3b", arm, c, rep, Full(lab.tokens, arm == "G1")))
    run.save("3b", rows)
    choice = run.save("selection-3b", decision3.select_path(rows, quality))
    run.checks["complete_service"] = True
    lab.upstream(p2, choice["arm"])
    delivery = []
    for method, c, rep in pairs(("stream", "buffer"), (5,)):
        client = Full(lab.tokens, choice["arm"] == "G1", stream=method == "stream")
        delivery.append(measure_one(lab, "delivery", method, c, rep, client))
    run.save("delivery", delivery)
    run.checks["matched_delivery"] = True
    return rows, delivery, quality, choice


def compatibility(lab, p1, p2, folder):
    from bench.phase2 import rank_sweep
    from bench.quality import compare
    run = lab.run
    run.step("tear down and restart with generator stopped")
    lab.stop()
    lab.stop_engine()
    run.save("starts", lab.starts)
    run.save("upstream-releases", lab.releases)
    lab.compose("down")
    lab.overlays = []
    lab.start_db()
    check(lab.snapshot() == p1["index"], "lost retrieval state after teardown")
    run.checks["retained_index"] = True
    lab.use(*p1["encoder"])
    before = read(folder / ("quality-" + p1["arm"] + ".json"))
    delta = run.save("phase1-compatibility", compare(before, lab.offline("quality", "--split", "heldout")))
    check(not delta["changes"], "Phase 1 drift")
    lab.stop()
    # Fixed settings, no retuning. The existing heldout report has its own filename here.
    result = rank_sweep(lab, "heldout", before, p2)
    old = read(ROOT / "phase-2" / run.p2_run / "ranking-heldout.json")
    check(result["candidate_sha256"] == old["candidate_sha256"] and
          [(r["R0"], r["R1"]) for r in result["cases"]] ==
          [(r["R0"], r["R1"]) for r in old["cases"]], "Phase 2 drift")
    run.checks["prior_sweeps"] = True
    cmd = [sys.executable, "tests/integration/stack.py", "--suite", "integration", "--image",
           "rag5090-course:local", "--output", str(run.path / "compatibility.json")]
    run.commands.append(cmd)
    subprocess.run(cmd, check=True, timeout=900)
    cmd = ["docker", "run", "--rm", "rag5090-course:local", "python", "-m", "unittest",
           "discover", "-s", "tests", "-v"]
    run.commands.append(cmd)
    write(run.path / "compatibility.log", command(*cmd))
    run.checks["generator_off"] = True


def benchmark(run, lab, p1, p2, folder):
    lab.preflight()
    restore(lab, folder, p1)
    lab.freeze(p1, p2, ROOT / "phase-2" / run.p2_run)
    engine, gen = fixed(lab)
    paths, delivery, quality, choice = live(lab, engine, p2)
    run.report = decision3.markdown(gen, paths, delivery, quality, engine, choice)
    faults.verify(lab, p2, choice["arm"])
    compatibility(lab, p1, p2, folder)
    run.report += ("\n\n## Verification and limitations\n\n"
        "The authenticated outage, client cancellation, overload and restart exercises are "
        "recorded in [faults.json](faults.json). The generator was then stopped. The "
        "retrieval index survived teardown, and both earlier quality controls were replayed. "
        "Observed startup times and memory deltas are in [starts.json](starts.json). "
        "The device delta includes the CUDA context and allocator. WSL did not expose "
        "per-process GPU accounting. The synthetic labels are conservative, with unresolved "
        "language variants left pending. This is a single-machine test with no hosted run.\n")
    run.checks["source"] = source() == run.inputs["source"]
    run.decision = dict(choice, index=p1["index"], encoder=p1["encoder"], depth=p2["depth"],
                        batch=p2["batch"], model=qwen.MODEL, revision=qwen.REV,
                        sequences=engine["sequences"], scheduler=engine["arm"], settings=RULES)


def main(p1_id, p2_id):
    check(RUN_ID.fullmatch(p1_id) and RUN_ID.fullmatch(p2_id), "invalid prerequisite ID")
    p1, h1, base = _verify(1, p1_id, {}, None)
    p2, h2, _ = _verify(2, p2_id, {"phase1": h1}, base)
    _linked(2, p2, [p1])
    links = {"phase1": h1, "phase2": h2}
    with Attempt(3, RULES, links) as run:
        run.p2_run = p2_id
        check(not command("git", "status", "--porcelain", "--", ".", ":(exclude)reports"),
              "snapshot sources first")
        check(free_mib() >= 24000, "GPU occupied")
        fetch()
        fetch(RANKER, RANKER_REV)
        qwen.download()
        validate(run)
        with ServingLab(run) as lab:
            benchmark(run, lab, p1, p2, ROOT / "phase-1" / p1_id)
        wait_for(lambda: free_mib() > 24000, 45)
        run.checks["unloaded"] = True
    verify(3, run.id, links)
    return run.id


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase1", required=True)
    parser.add_argument("--phase2", required=True)
    args = parser.parse_args()
    print(main(args.phase1, args.phase2))
