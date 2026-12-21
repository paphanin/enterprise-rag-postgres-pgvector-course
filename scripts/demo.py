"""Private CPU demo and release commands. Requires only Python 3.12 and Docker Compose."""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = Path.home() / ".config" / "rag-course"
TENANT = "00000000-0000-0000-0000-000000000001"
SAMPLE = {"tenant_id": TENANT, "query": "How do I reset my password?", "limit": 3}
DIGEST = re.compile(r"ghcr\.io/[a-z0-9_./-]+@sha256:[a-f0-9]{64}")


class CheckFailed(RuntimeError):
    """Only constant, safe messages belong in diagnostics."""


def check(condition, message):
    if not condition:
        raise CheckFailed(message)


def credentials():
    return {
        **{key: secrets.token_hex(32) for key in
           ("POSTGRES_PASSWORD", "INGEST_PASSWORD", "SEARCH_PASSWORD", "METRICS_TOKEN")},
        "TENANT_TOKENS": json.dumps({secrets.token_hex(32): TENANT}),
    }


def private_file(path, data):
    with open(path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as out:
        out.write(data)


def request(port, path, payload=None, token=None, timeout=4):
    # Direct loopback only. Ignore environment proxies and never follow redirects.
    conn = HTTPConnection("127.0.0.1", port, timeout=timeout)
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        body = json.dumps(payload).encode() if payload is not None else None
        conn.request("POST" if body else "GET", path, body, headers)
        response = conn.getresponse()
        raw = response.read()
        return response.status, raw.decode() if path == "/metrics" else json.loads(raw)
    finally:
        conn.close()


def wait_for(probe, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if probe():
                return
        except (HTTPException, OSError, ValueError):
            pass
        time.sleep(0.15)
    raise CheckFailed("probe deadline exceeded")


def docker(*args, env=None, data=None, timeout=180):
    # Do not echo subprocess diagnostics. Even Compose validation errors can include secrets.
    proc = subprocess.run(["docker", *args], cwd=ROOT, env=env, input=data,
                          capture_output=True, timeout=timeout)
    if proc.returncode:
        raise CheckFailed(f"Docker {args[0]} failed with exit {proc.returncode}")
    return proc.stdout


class Stack:
    def __init__(self, name, image, config, overlay="deploy"):
        self.name = name
        self.overlay = overlay
        self.env = {
            **os.environ, "COMPOSE_DISABLE_ENV_FILE": "1", "POSTGRES_USER": "rag_app",
            "POSTGRES_DB": "rag", "API_PORT": "18000", "DB_POOL_MIN_SIZE": "2",
            "DB_POOL_MAX_SIZE": "10", "DB_STATEMENT_TIMEOUT_MS": "1500",
            "TEST_EMBEDDING_DELAY_MS": "0", **config, "API_IMAGE": image,
        }
        self.token = next(iter(json.loads(config["TENANT_TOKENS"])))

    def compose(self, *args, **kwargs):
        return docker("compose", "-p", self.name, "-f", "compose.yaml",
                      "-f", f"compose.{self.overlay}.yaml", *args, env=self.env, **kwargs)

    def get_port(self):
        address = self.compose("port", "api", "8000").decode().strip()
        check(address.startswith("127.0.0.1:"), "unsafe port mapping")
        self.port = int(address.split(":")[-1])

    def start_db(self):
        self.compose("up", "-d", "--wait", "--wait-timeout", "90", "postgres")

    def migrate(self):
        self.compose("run", "--rm", "-T", "--no-deps", "migrate")

    def backup(self):
        return self.compose("exec", "-T", "postgres", "pg_dump", "-U", "rag_app",
                            "-Fc", "--no-owner", "--no-acl", "rag")

    def restore_fresh(self, data):
        # Run only on the brand new, random restore project created below.
        check(self.name.startswith("ragrestore-"), "restore requires a fresh project")
        existing = docker("volume", "ls", "-q", "--filter",
                          f"label=com.docker.compose.project={self.name}")
        check(not existing.strip(), "restore volume already exists")
        self.start_db()
        self.compose("exec", "-T", "postgres", "pg_restore", "-U", "rag_app",
                     "--single-transaction", "--clean", "--if-exists", "--no-owner",
                     "--no-acl", "-d", "rag", data=data)
        self.migrate()

    def smoke(self, timeout=45):
        self.get_port()
        wait_for(lambda: request(self.port, "/readyz") == (200, {"status": "ok"}), timeout)
        check(request(self.port, "/search", SAMPLE)[0] in (401, 403), "anonymous search accepted")
        mismatched = dict(SAMPLE, tenant_id="00000000-0000-0000-0000-000000000002")
        check(request(self.port, "/search", mismatched, self.token)[0] == 403, "tenant mismatch")
        code, result = request(self.port, "/search", SAMPLE, self.token)
        check(code == 200 and result.get("results")
              and result["results"][0]["title"] == "Password reset policy",
              "authenticated smoke failed")
        check(request(self.port, "/metrics")[0] in (401, 403, 404), "anonymous metrics accepted")

    def activate(self, image, timeout=45):
        self.env["API_IMAGE"] = image
        self.compose("up", "-d", "--no-deps", "--no-build", "--force-recreate", "api")
        self.smoke(timeout)

    def deploy(self, candidate, previous, timeout=45):
        self.start_db()
        # Migration is an independently verified, additive change. An incompatible
        # migration must use the restore runbook before attempting an image change.
        self.migrate()
        if not previous:
            self.compose("run", "--rm", "-T", "--no-deps", "ingest")
        try:
            self.activate(candidate, timeout)
        except Exception as failure:
            if previous:
                self.activate(previous)
                raise CheckFailed("candidate failed, prior image restored and verified") from failure
            self.compose("stop", "api")
            raise CheckFailed("initial deployment failed, API stopped") from failure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["up", "down", "smoke", "metrics", "backup",
                                            "restore-test", "release"])
    parser.add_argument("--image", help="Immutable GHCR digest, release only")
    parser.add_argument("--file", type=Path, help="Backup destination or restore input")
    args = parser.parse_args()
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    config_path = HOME / "credentials.json"
    release = HOME / "active-image"
    if not config_path.exists() and args.command in ("up", "release"):
        private_file(config_path, json.dumps(credentials()).encode())
    config = json.loads(config_path.read_text())
    previous = release.read_text().strip() if release.exists() else None
    if args.command == "release":
        check(DIGEST.fullmatch(args.image or ""), "immutable GHCR digest required")
        check(not previous or DIGEST.fullmatch(previous), "use a dedicated release host")
        docker("pull", args.image, timeout=600)
        image = args.image
    elif args.command == "up":
        check(not previous or previous.startswith("rag-demo-local:"), "dedicated local host required")
        image = "rag-demo-local:" + secrets.token_hex(6)
        docker("build", "-t", image, ".", timeout=900)
    else:
        image = previous or "rag-demo-local:inactive"
    app = Stack("rag-private-demo", image, config)
    if args.command in ("release", "up"):
        if previous:
            app.start_db()
            private_file(HOME / f"pre-upgrade-{time.time_ns()}.dump", app.backup())
        app.deploy(image, previous)
        pending = release.with_suffix(".new")
        pending.write_text(image)
        pending.replace(release)
        print("Authenticated smoke passed on 127.0.0.1:18000")
    elif args.command == "smoke":
        app.smoke()
        print("Readiness, access controls and seeded search verified")
    elif args.command == "metrics":
        app.get_port()
        status, body = request(app.port, "/metrics", token=config["METRICS_TOKEN"])
        check(status == 200, "metrics authentication failed")
        print(body, end="")
    elif args.command == "down":
        app.compose("down")
    else:
        check(args.file is not None, "--file is required")
        if args.command == "backup":
            private_file(args.file, app.backup())
        else:
            restore = Stack("ragrestore-" + secrets.token_hex(10), image, config)
            restore.env["API_PORT"] = "0"
            try:
                restore.restore_fresh(args.file.read_bytes())
                restore.activate(image)
            finally:
                restore.compose("down", "--volumes")


if __name__ == "__main__":
    try:
        main()
    except CheckFailed as error:
        sys.exit(str(error))
    except Exception as error:
        sys.exit(f"Operation failed ({type(error).__name__})")
