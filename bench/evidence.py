"""Append-only attempt directories and verifiable local source snapshots."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import io
import zipfile
import platform
import re
import secrets
import subprocess
import sys
import traceback

from bench.fixtures import fingerprints
from scripts.demo import check

ROOT = Path("reports/rtx5090")
BASE = "6386207e4686434cd0c0f936cb6b9603d8b098b8"


def write(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        if isinstance(data, str):
            f.write(data)
        else:
            json.dump(data, f, sort_keys=True, indent=2, allow_nan=False)
            f.write("\n")
    return data


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def command(*cmd, timeout=60):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    check(p.returncode == 0, f"{cmd[0]} command failed")
    return p.stdout.decode("utf-8", errors="replace").strip()


def source():
    return {p: digest(Path(p)) for p in command("git", "ls-files").splitlines()
            if not p.startswith("reports/")}


def environment():
    import os
    info = dict(python=sys.version, machine=platform.machine(), host=platform.platform(),
                cpu=platform.processor(), logical_cpu=os.cpu_count(), compose=command("docker", "compose", "version"),
                docker=command("docker", "version", "--format", "{{.Server.Version}}"))
    if sys.platform == "win32":
        info["wsl"] = subprocess.check_output(["wsl", "--version"]).decode("utf-16le", errors="replace")
        info["cpu_name"] = command("powershell", "-NoProfile", "-Command",
                                   "(Get-CimInstance Win32_Processor).Name")
    try:
        info["gpu"] = command("nvidia-smi", "--query-gpu=name,driver_version,memory.total,memory.free,display_active",
                              "--format=csv")
    except Exception:
        info["gpu"] = None
    return info


class Attempt:
    def __init__(self, phase, rules, previous=None):
        self.phase = phase
        self.id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(4)
        self.path = ROOT / f"phase-{phase}" / self.id
        self.path.mkdir(parents=True)
        self.checks = {}
        self.decision = {}
        self.report = ""
        self.stage = "initializing"
        self.rules = rules
        self.previous = previous or {}
        self.inputs = {}
        self.commands = []

    def save(self, name, data):
        return write(self.path / (name + ".json"), data)

    def step(self, label):
        self.stage = label
        print(datetime.now().isoformat(timespec="seconds"), self.id, label, flush=True)

    def __enter__(self):
        self.step("preflight")
        self.inputs = {"source": source(), "data": fingerprints(), "upstream": self.previous}
        self.sha = command("git", "rev-parse", "HEAD")
        self.save("manifest", dict(phase=self.phase, run=self.id, git=self.sha, base=BASE,
            host=environment(), inputs=self.inputs, rules=self.rules, invocation=sys.argv,
            percentiles="nearest rank, successes only", throughput="validated / elapsed through drain",
            protocol=dict(warmup_s=15, measured_s=60, concurrency=[1, 5, 10], repetitions=3, seed=5090)))
        return self

    def __exit__(self, kind, exc, tb):
        error = ""
        if exc is not None:
            # Sanitized frame names and line numbers only.
            frames = [f"{Path(x.filename).name}:{x.lineno}" for x in traceback.extract_tb(tb)]
            error = f"{self.stage} {kind.__name__} {' '.join(frames)}\n"
        ok = not error and bool(self.decision) and self.checks and all(self.checks.values())
        self.save("checks", self.checks)
        self.save("commands", self.commands)
        write(self.path / "failure.log", error)
        write(self.path / "summary.md", self.report if ok else
              f"# Phase {self.phase} blocked at {self.stage}\n\nCheck failure.log, checks.json and partial results. "
              f"Correct the failure and run the invocation from manifest.json in a fresh attempt.\n\n{self.report}")
        files = {p.name: digest(p) for p in self.path.iterdir() if p.is_file()}
        self.save("selection", dict(passed=bool(ok), phase=self.phase, run=self.id, git=self.sha,
                                    reason=self.decision.get("reason", self.stage), inputs=self.inputs,
                                    selected=self.decision if ok else {}, files=files))
        self.step("passed" if ok else "blocked")
        if exc is None:
            check(ok, "checkpoint validation failed")


def verify(phase, run_id, upstream=None):
    check(bool(re.fullmatch(r"\d{8}T\d{6}Z-[a-f0-9]{8}", run_id)), "invalid run id")
    folder = ROOT / f"phase-{phase}" / run_id
    file = folder / "selection.json"
    info = read(file)
    check(info["passed"] and info["phase"] == phase and info["run"] == run_id, "unaccepted attempt")
    check(info["inputs"]["data"] == fingerprints(), "fixture drift")
    check(info["inputs"]["upstream"] == (upstream or {}), "upstream drift")
    for name, sha in info["files"].items():
        check(Path(name).name == name and digest(folder / name) == sha, "evidence drift")
    check(all(read(folder / "checks.json").values()), "failed evidence")
    check(read(folder / "manifest.json")["inputs"] == info["inputs"], "manifest drift")
    archive = subprocess.check_output(["git", "archive", "--format=zip", info["git"]])
    with zipfile.ZipFile(io.BytesIO(archive)) as snapshot:
        for name, sha in info["inputs"]["source"].items():
            check(sha256(snapshot.read(name)).hexdigest() == sha, "source snapshot drift")
    return info["selected"], digest(file)
