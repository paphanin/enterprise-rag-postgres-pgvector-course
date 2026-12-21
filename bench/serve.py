"""Ephemeral loopback-only service restored from the exact accepted chain."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import secrets
import threading

from bench.all_phases import run as chain
from bench.cache import fetch
from bench.engine import ServingLab
from bench.evidence import ROOT, read, write
from bench.phase2 import restore, MODEL, REV
from bench.qwen import download
from bench.stack import free_mib
from scripts.demo import check, private_file


class Session:
    def __init__(self):
        self.path = Path.home() / ".config" / "rag-course" / ("serving-" + secrets.token_hex(6))
        self.path.mkdir(mode=0o700, parents=True)
        self.checks = {}
        self.commands = []

    def step(self, label):
        print(datetime.now(timezone.utc).isoformat(timespec="seconds"), label, flush=True)

    def save(self, name, data):
        write(self.path / (name + ".json"), data)


def serve(one, two, three):
    chain(one, two, three)
    root = ROOT / "phase-3" / three
    p1 = read(ROOT / "phase-1" / one / "selection.json")["selected"]
    p2 = read(ROOT / "phase-2" / two / "selection.json")["selected"]
    choice = read(root / "selection.json")["selected"]
    check(free_mib() > 24000, "Free the dedicated RTX 5090 first")
    fetch()
    if choice["arm"] == "G1":
        fetch(MODEL, REV)
    download()
    session = Session()
    with ServingLab(session) as lab:
        lab.compose("build", "api", timeout=1800)
        restore(lab, ROOT / "phase-1" / one, p1)
        lab.packed = read(root / "prompts.json")
        lab.generation_overlay(p2, choice["arm"] == "G1")
        lab.engine(choice["sequences"])
        lab.upstream(p2, choice["arm"])
        config = session.path / "client.json"
        private_file(config, json.dumps(dict(url=lab.url, tokens=lab.tokens)).encode())
        print(f"API {lab.url} • credentials in {config} • Ctrl+C to stop", flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
        finally:
            config.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for n in (1, 2, 3):
        parser.add_argument(f"--phase{n}", required=True)
    args = parser.parse_args()
    serve(args.phase1, args.phase2, args.phase3)
