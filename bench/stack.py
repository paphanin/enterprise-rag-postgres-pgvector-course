"""Dedicated short-lived PostgreSQL project. No host database or model server."""
import json
from hashlib import sha256
import secrets
import subprocess

from bench.cache import CACHE
from bench.evidence import write
from bench.fixtures import documents, TENANTS
from scripts.demo import Stack, check, credentials, docker, request, wait_for


class Lab(Stack):
    def __init__(self, run):
        super().__init__("ragbench-" + secrets.token_hex(8), "rag5090-course:local", credentials(), "encoder")
        self.env.update(MODEL_CACHE_PATH=str(CACHE), ENCODER_IMAGE="rag5090-encoder:local",
                        ENCODER_PRECISION="fp32", QUERY_BATCH="1")
        self.run = run
        self.gpu = False
        self.running = False
        self.overlays = []
        self.profile = None

    def compose(self, *args, **kwargs):
        files = ["compose.yaml", "compose.encoder.yaml"]
        if self.gpu:
            files.append("compose.cuda.yaml")
        files.extend(self.overlays)
        cmd = ["compose", "-p", self.name, *[a for f in files for a in ("-f", f)], *args]
        self.run.commands.append(["docker", *cmd])
        proc = subprocess.run(["docker", *cmd], env=self.env, capture_output=True,
                              input=kwargs.get("data"), timeout=kwargs.get("timeout", 240))
        if proc.returncode:
            # Keep only exception class and source references, never bind values.
            lines = proc.stderr.decode(errors="replace").splitlines()
            import re
            safe = [s[:120].split(":")[0] for s in lines if
                    re.match(r'^(?:  File "/course/|\w+(?:\.\w+)*(?:Error|Exception):)', s)]
            if safe:
                write(self.run.path / f"diagnostic-{len(self.run.commands)}.log", "\n".join(safe))
            raise RuntimeError(f"Compose failed at step {len(self.run.commands)}")
        return proc.stdout

    def __enter__(self):
        check(not docker("volume", "ls", "-q", "--filter",
                         f"label=com.docker.compose.project={self.name}").strip(), "project exists")
        return self

    def __exit__(self, *args):
        self.compose("down", "--volumes", "--remove-orphans")

    def use(self, device, precision="fp32", batch=1):
        self.stop()
        self.gpu = device == "cuda"
        self.env.update(ENCODER_PRECISION=precision, QUERY_BATCH=str(batch))

    def sql(self, query):
        return self.compose("exec", "-T", "postgres", "psql", "-X", "-At", "-U", "rag_app",
                            "-d", "rag", "-v", "ON_ERROR_STOP=1", data=query.encode())

    def snapshot(self):
        rows = self.sql("""
            SELECT d.tenant_id, d.document_id, d.source_uri, d.title, d.version, d.checksum,
              d.status, c.chunk_id, c.chunk_index, c.content_hash, c.metadata,
              c.embedding_model, c.embedding::text
            FROM documents d JOIN chunks_e5_v1 c USING (tenant_id,document_id)
            ORDER BY d.tenant_id,d.document_id,c.chunk_index;
        """)
        counts = self.sql("""
            SELECT tenant_id,count(*),min(vector_dims(embedding)),max(vector_dims(embedding))
            FROM documents JOIN chunks_e5_v1 USING (tenant_id,document_id)
            WHERE status='ready' GROUP BY tenant_id ORDER BY tenant_id;
        """).decode().splitlines()
        check(counts == [f"{t}|{sum(d.tenant_id == t for d in documents())}|384|384" for t in TENANTS]
              and len(rows.splitlines()) == len(documents()), "invalid snapshot")
        return sha256(rows).hexdigest()

    def offline(self, *args):
        self.stop()
        return json.loads(self.compose("run", "--no-deps", "--rm", "-T", "api",
                                       "python", "-m", "bench.offline", *args, timeout=1200))

    def start(self):
        self.compose("up", "-d", "--no-deps", "--force-recreate", "api")
        self.running = True
        self.get_port()
        wait_for(lambda: request(self.port, "/readyz") == (200, {"status": "ok"}), 90)
        self.url = f"http://127.0.0.1:{self.port}"

    def stop(self):
        if self.running:
            self.compose("rm", "-s", "-f", "api")
            self.running = False
            if self.gpu:
                wait_for(lambda: free_mib() > 24000, 30)


def free_mib():
    return int(subprocess.check_output(["nvidia-smi", "--id=0", "--query-gpu=memory.free",
                                        "--format=csv,noheader,nounits"]))
