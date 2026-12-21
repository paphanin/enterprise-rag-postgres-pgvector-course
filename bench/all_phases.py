"""Run only the missing suffix of a verified local benchmark chain."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys


RUN_ID = re.compile(r"\d{8}T\d{6}Z-[a-f0-9]{8}")
# Pinned Qwen tokenizer_config.json at blob 51c1be0d9192e7f6e6596de71d0f07d58fbc32ac.
TEMPLATE = "64f85b198065d0fba2a81f37e10ed68161ce2c19a754c7100e67e0ca2ee9c326"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _invoke(phase, previous):
    cmd = [sys.executable, "-m", f"bench.phase{phase}"]
    for number, run_id in enumerate(previous, 1):
        cmd.extend([f"--phase{number}", run_id])
    last = ""
    with subprocess.Popen(
        cmd, stdout=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
        env=dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8"),
    ) as child:
        for line in child.stdout:
            print(line, end="", flush=True)
            if line.strip():
                last = line.strip()
        if child.wait():
            raise subprocess.CalledProcessError(child.returncode, cmd)
    return last


def _phase_inputs(phase):
    from app.embeddings import E5_REV

    # The opt-in HTTP/configuration hooks and load instrumentation evolve
    # between phases. Their original versions remain verified by git archive.
    # Compare shared retrieval logic and the stage-specific contracts directly.
    core = {
        "Dockerfile", "Dockerfile.encoder", ".dockerignore", "compose.yaml", "compose.encoder.yaml",
        "compose.cuda.yaml", "app/db.py", "app/retrieval.py", "app/ingestion.py",
        "app/dispatch.py", "app/embeddings.py", "app/e5.py", "bench/cache.py",
        f"bench/{E5_REV}.json", "bench/offline.py", "bench/decision.py",
        "bench/quality.py", "bench/fixtures.py", "bench/data/catalog-v1.tsv",
        "bench/data/unknown-v1.tsv", "bench/telemetry.py", "requirements.txt",
        "requirements-encoder.txt", "db/migrate.sql",
    }
    if phase >= 2:
        from app.rerank import BGE_REV
        core.update({"app/rerank.py", f"bench/{BGE_REV}.json", "compose.rerank.yaml",
                     "bench/ranking.py", "bench/decision2.py", "bench/load.py"})
    if phase >= 3:
        from app.generation import REV
        core.update({
            "app/main.py", "app/config.py", "app/answer.py", "app/generation.py",
            "bench/engine.py", "bench/generation_load.py", "bench/grounding.py",
            "bench/data/answers-v1.tsv", "bench/prompts.py", "bench/qwen.py",
            f"bench/{REV}.json", "compose.generator.yaml", "bench/phase3.py", "bench/decision3.py",
        })
    return core


def _source_check(phase, frozen, current, read_bytes=lambda name: Path(name).read_bytes()):
    core = _phase_inputs(phase)
    core.update(p for p in frozen.keys() | current.keys() if p.startswith(("db/", "requirements")))
    for name in sorted(core):
        if (phase < 3 and name in ("Dockerfile", "Dockerfile.encoder", ".dockerignore")
                and name in frozen and name in current and current[name] != frozen[name]):
            # Phase 3 copied scripts for in-image tests. Allow only that exact
            # added line. Image digests, installation and entrypoint must match.
            added = b"!scripts/\n" if name == ".dockerignore" else b"COPY scripts ./scripts\n"
            contents = read_bytes(name)
            if (contents.count(added) == 1 and sha256(contents).hexdigest() == current[name]
                    and sha256(contents.replace(added, b"")).hexdigest() == frozen[name]):
                continue
        require(name in frozen and frozen[name] == current.get(name), f"Changed input {name}")


def _retrieval(selected, get):
    from app.embeddings import E5_NAME
    from bench.decision import decide

    ref, frozen = get("reference"), get("frozen")
    arm, candidate = selected["arm"], frozen["candidate"]
    require(arm in ("A", candidate) and selected["model"] == E5_NAME, "Encoder selection drift")
    require(selected["index"] == ref["snapshot"] == frozen["index"]
            and selected["index_device"] == ref["device"] and selected["index_batch"] == ref["batch"],
            "Index selection drift")
    require(selected["encoder"] == get("profiles")[arm], "Encoder profile drift")
    replay = decide(get("timings"), candidate, get("comparison-" + candidate))
    require(selected["candidate"] == candidate and selected["c5"] == replay["c5"]
            and selected["gates"] == replay["gates"], "Retrieval gate drift")
    pilot = get(f"pilot-{candidate}-c5-r0")
    from bench.quality import compare
    eligible = (not pilot["failed"] and pilot["max_inflight"] == 5
                and compare(get("dev-quality-A"), get("dev-quality-" + candidate))["passed"])
    require(arm == (replay["arm"] if eligible else "A"), "Retrieval decision drift")


def _reranking(selected, get):
    from app.rerank import BGE_NAME
    from bench.decision2 import decide

    frozen = get("frozen")
    require(selected["model"] + "@" + selected["revision"] == BGE_NAME
            and frozen["profiles"]["R1"] == BGE_NAME, "Reranker revision drift")
    require(all(selected[k] == frozen[k] for k in ("index", "encoder", "batch", "depth")),
            "Frozen reranker settings changed")
    require(selected["index"] == get("replay")["snapshot"], "Replayed index changed")
    replay = decide(get("timings"), get("ranking-heldout"))
    require(all(selected[k] == replay[k] for k in ("arm", "gates", "c5", "batch", "depth")),
            "Reranker decision drift")


def _generation(selected, get):
    from app.generation import REV, payload
    from bench.fixtures import cases
    from bench.grounding import fingerprint
    from bench.qwen import REV as snapshot

    prompts = get("prompts")
    require(selected["revision"] == REV == snapshot == prompts["revision"]
            and prompts["template_sha256"] == TEMPLATE, "Generator revision or template drift")
    require([r["id"] for r in prompts["prompts"]] == [q.id for q in cases("dev")],
            "Fixed prompt order changed")
    for row in prompts["prompts"]:
        body = payload(row["payload"]["prompt"])
        wire = json.dumps(body, separators=(",", ":")).encode()
        require(body == row["payload"] and row["input_sha256"] == sha256(wire).hexdigest()
                and row["prompt_tokens"] == len(body["prompt"]), "Generator recipe drift")
    for arm in ("G0", "G1"):
        quality = get("quality-" + arm)
        require(quality["fingerprint"] == fingerprint() and quality["split"] == "heldout",
                "Grounding inputs changed")


def _linked(phase, selected, previous):
    if phase > 1:
        for key in ("index", "encoder"):
            require(selected[key] == previous[0][key], f"Phase 1 {key} mismatch")
    if phase == 3:
        for key in ("depth", "batch"):
            require(selected[key] == previous[1][key], f"Phase 2 {key} mismatch")


def _verify(phase, run_id, links, previous_sha):
    from bench.evidence import ROOT, command, digest, read, source, verify

    folder = ROOT / f"phase-{phase}" / run_id
    path = folder / "selection.json"
    info = read(path)
    sha = info["git"]
    require(bool(re.fullmatch("[0-9a-f]{40}", sha)), "Invalid source revision")
    command("git", "merge-base", "--is-ancestor", sha, "HEAD")
    if previous_sha:
        command("git", "merge-base", "--is-ancestor", previous_sha, sha)
    require(not command("git", "status", "--porcelain", "--untracked-files=no", "--", str(path)),
            "Tracked selection has local edits")
    selected, fingerprint = verify(phase, run_id, links)
    require(selected and selected == info["selected"] and fingerprint == digest(path),
            "Selection changed while validating")

    def get(name):
        filename = name + ".json"
        require(filename in info["files"], f"Unsealed evidence {filename}")
        return read(folder / filename)

    manifest, checks = get("manifest"), get("checks")
    require(manifest["git"] == sha and manifest["run"] == run_id and manifest["phase"] == phase,
            "Manifest identity drift")
    require(checks and all(value is True for value in checks.values()), "No accepted checks")
    _source_check(phase, info["inputs"]["source"], source())
    if phase == 1:
        from bench.phase1 import RULES
        require(manifest["rules"] == RULES, "Phase 1 rules changed")
        require("index.dump" in info["files"], "Unsealed Phase 1 database")
        _retrieval(selected, get)
    elif phase == 2:
        from bench.phase2 import RULES
        require(manifest["rules"] == RULES, "Phase 2 rules changed")
        _reranking(selected, get)
    else:
        _generation(selected, get)
    return selected, fingerprint, sha


def run(phase1=None, phase2=None, phase3=None, *, invoke=_invoke, verify=_verify):
    supplied = (phase1, phase2, phase3)
    for i, value in enumerate(supplied):
        if value is not None:
            require(all(supplied[:i]), "Resume requires every earlier phase ID")
            require(bool(RUN_ID.fullmatch(value)), "Invalid resume ID")
    ids, links, selected = [], {}, []
    sha = None
    for phase, supplied_id in enumerate(supplied, 1):
        run_id = supplied_id or invoke(phase, tuple(ids))
        require(bool(RUN_ID.fullmatch(run_id)), f"No valid Phase {phase} ID returned")
        choice, fingerprint, sha = verify(phase, run_id, dict(links), sha)
        _linked(phase, choice, selected)
        ids.append(run_id)
        links[f"phase{phase}"] = fingerprint
        selected.append(choice)
        action = "verified and skipped" if supplied_id else "completed and verified"
        print(f"Phase {phase} {action} {run_id}", flush=True)
    return ids


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for phase in (1, 2, 3):
        parser.add_argument(f"--phase{phase}", metavar="RUN_ID")
    args = parser.parse_args()
    from bench.evidence import command
    require(not command("git", "status", "--porcelain", "--", ".", ":(exclude)reports"),
            "Snapshot local source changes before running or resuming")
    run(**vars(args))


if __name__ == "__main__":
    main()
