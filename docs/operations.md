# Retrieval operations

## Local course and disposable validation

Use Python 3.12 and Docker with [Compose 2.24.4 or newer](https://docs.docker.com/reference/compose-file/merge/#replace-value).
Run commands from this checkout. On WSL 2 with native Docker integration,
use `python3`. When Docker Desktop is available only to Windows and the checkout
is on a Windows drive, use Windows Python (`python.exe` from WSL or `py -3.12`
from PowerShell). The HTTP checks must use the same loopback as Docker Desktop.
No part of this procedure needs a cloud account.

The [quick start](../README.md#quick-start) publishes only the teaching API
on 127.0.0.1, default port 8000. Its caller can switch tenants. Keep it local.
`POSTGRES_USER` owns the DB, `rag_search` serves queries, and `rag_ingest` is
used by the CLI. The DB has no host port. Only the teaching API container has
both course DSNs for compatibility with the CLI. The non-root API process
runs one worker. See [storage and migration](storage.md) before upgrading.

```bash
python tests/integration/stack.py --suite integration
python tests/integration/stack.py --suite all --output "$HOME/rag-check-$(date +%s).json"
```

The first command builds the current image, upgrades a populated legacy DB,
reapplies migrations, seeds twice, checks direct SQL and the HTTP contract,
then sends eight synchronized waves of five requests through a one-connection
pool. Both tenants have a document called Locker and distinct content. Every
row must match the request. This is a correctness smoke, separate from timed
experiments. The output path must be new.

The second command adds recovery, deployment and restore drills. Each run
creates fresh, randomly named `ragcheck-*`, `ragdeploy-*` and `ragrestore-*`
projects with automatically assigned loopback ports. No credentials or raw
queries go into the JSON. Cleanup uses only the generated names. If interrupted,
inspect `docker compose ls --all` and confirm the exact project label before
removing just its resources. Never use a global prune.

| Drill | Expected evidence |
| --- | --- |
| Terminate the sole idle API backend | One budgeted read retry and a valid, isolated result |
| Hold an exclusive lock on chunks | At C=5 one SQL 504 and four pool 503s, then connection return |
| Stop PostgreSQL | Liveness stays 200, readiness becomes 503, search fails within budget |
| Inject a 1,100 ms delay in the test encoder | 504 at the 500 ms test budget, normal operation after removing the delay |
| Start API while the DB is absent | Liveness before readiness, then successful search on retained data |
| Restore a custom-format backup | New volume, reinstalled roles, authenticated smoke |
| Switch to an intentionally unready image | Recreate the previous API and repeat its authenticated smoke |

Recovery timestamps in milliseconds start at lock release, the request to
restart PostgreSQL, or the request to replace the delayed encoder. The cold
restart clock starts just before starting the DB. Times include Docker and
polling overhead. The first validated search follows the first ready response.
The client fails the drill for an invalid response or latency exceeding
2,700 ms (2,200 ms server deadline plus 500 ms transport allowance).
The post-smoke resource sample is a Docker snapshot, separate from peak
utilization during real-model load.

## Private single-host CPU demo

This is a small, single-host deployment of the teaching encoder. It has one DB,
one API instance and no availability guarantee. Use a dedicated local Docker
context, project name `rag-private-demo` and port 18000. Never combine the demo
and test overlays.

```bash
python scripts/demo.py up
python scripts/demo.py smoke
python scripts/demo.py metrics
python scripts/demo.py backup --file "$HOME/rag-demo-01.dump"
python scripts/demo.py restore-test --file "$HOME/rag-demo-01.dump"
python scripts/demo.py down
```

`up` builds a locally tagged image, creates distinct random credentials once
under `~/.config/rag-course/credentials.json`, applies and verifies migrations,
seeds through an isolated one-shot CLI, and verifies the authenticated endpoint.
It checks that anonymous search, a tenant mismatch and anonymous metrics access
are rejected. Tenant bearer tokens map to local UUIDs, with a distinct bearer
credential for metrics. Public docs and API ingestion are disabled. The private
API container has no ingestion credential. Protect the state directory with
owner-only permissions or Windows ACLs, and restrict access to Docker itself.
Anyone with Docker administration privileges can inspect container variables.
Do not print rendered Compose configuration or upload backups and credentials.

To query the local demo without putting credentials in shell history, use this
from the repository root in Bash or an equivalent Python session.

```bash
python - <<'PY'
import json
from scripts.demo import HOME, SAMPLE, request
tokens = json.loads((HOME / "credentials.json").read_text())["TENANT_TOKENS"]
status, response = request(18000, "/search", SAMPLE, next(iter(json.loads(tokens))))
assert status == 200
print(response["results"][0]["title"])
PY
```

`down` retains data. Repeating `up` makes a pre-upgrade backup before
activating the newly built API. Keep the previous image, backup and state
directory until validation. Use `backup` with a new file in a protected
directory. Copy it to separately secured storage, then test restoration with
`restore-test`. The restore command only writes a new, isolated database.
It never replaces the live volume. For an incompatible migration, stop writers,
preserve current data, restore the known-good backup with its matching release,
verify grants, checksums and isolation, reconcile later writes and plan a
controlled switch. See [storage recovery](storage.md#recovery-and-image-maintenance).

Verify teardown with these read-only checks.

```bash
docker ps -a --filter label=com.docker.compose.project=rag-private-demo
docker volume ls --filter label=com.docker.compose.project=rag-private-demo
```

The first should be empty. The second normally shows the retained data volume.
After an **explicit decision to delete this installation**, verify the volume's
project label, retain an approved backup, and remove only the verified
`rag-private-demo_pgdata` volume by name. Repeat both checks. Retire that
installation's private state, backups and images according to its retention
policy. On a host, also verify removal of billable resources and reconcile the
invoice as described in the [cost ledger](costs.md).

## Monitoring and errors

| Response | Meaning |
| --- | --- |
| 200 | Valid response, including an empty result set |
| 401 / 403 | Missing or invalid credentials / authenticated tenant mismatch |
| 422 | Invalid fields or request bounds |
| 503 | Exhausted capacity, unavailable dependency or failed readiness |
| 504 | Embedding, SQL or request deadline expired |

Use `/livez` for process liveness and `/readyz` for the encoder, DB, schema,
manifest and permissions. `/health` preserves the course response. The API
submits embedding before borrowing a DB connection. Only transient read
disconnects qualify for a single bounded retry. An expired response does not
mean GPU work stopped. Late outputs are discarded and the worker remains
occupied until the forward pass finishes. There is no automatic write replay.

`python scripts/demo.py metrics` prints an authenticated, local Prometheus
snapshot. For a repeatable monitoring view, connect a local Prometheus scraper
to `127.0.0.1:18000/metrics` with `authorization.type: Bearer` and
`authorization.credentials_file` pointing at a private file containing the
metrics credential alone. Keep the scraper and UI private. In the expression
browser run the following over a five-minute window. HTTP series include all
routes, including probes. Use the load client for validated search throughput.

| View | PromQL |
| --- | --- |
| HTTP p95 seconds | `histogram_quantile(0.95, sum by (le) (rate(rag_request_duration_seconds_bucket[5m])))` |
| HTTP 2xx/s | `sum(rate(rag_requests_total{status="2xx"}[5m]))` |
| HTTP 5xx fraction | `(sum(rate(rag_requests_total{status="5xx"}[5m])) or vector(0)) / clamp_min(sum(rate(rag_requests_total[5m])), 1e-9)` |
| Per-stage p95 seconds | `histogram_quantile(0.95, sum by (stage,le) (rate(rag_stage_duration_seconds_bucket[5m])))` |
| Dependency errors and retries | `sum by (stage,kind) (increase(rag_errors_total[5m]))` |
| Connections and requests | `rag_pool_used` and `rag_inflight` |

## Continuous integration and guarded release

CI builds the same image it tests on Ubuntu with Python 3.12. Fork PRs require
no secrets, remote model downloads or GPU. Integration diagnostics contain
bounded step names and error categories. GitHub-hosted workflows must be run
separately to establish their status.

Release is a manual, serialized workflow. Before use, configure protected
`main` and both GitHub environments (`package-approval`, `private-demo`) for
main-only deployments with required independent reviewers. A workflow file
cannot enable those repository settings. Keep secrets in the deployment
environment only. See [GitHub's secure use guidance](https://docs.github.com/en/actions/reference/security/secure-use).
Review pinned action commits, Python locks, base digests and DB compatibility
together during dependency upgrades. Rerun unit tests and the full disposable
suite before approving new pins.

1. Prepare an approved, dedicated Linux host with Python 3.12, Docker Compose,
   private working storage, SSH restricted to approved clients, and read-only
   GHCR pull access if needed. Define `DEPLOY_USER_AT_HOST`,
   `DEPLOY_PRIVATE_KEY` and independently verified `DEPLOY_KNOWN_HOSTS` as
   protected environment secrets. No DB or tenant credential belongs in Actions.
2. Dispatch only after explicit publication and deployment approval. The
   workflow reruns CI on protected main, carries the tested image archive to
   a package-only job, pushes to GHCR, then passes its immutable registry digest
   to a separate deploy job. The deploy job transfers only versioned deployment
   files over host-key-checked SSH. Re-run the entire workflow after a failure
   so the image artifact belongs to the same run attempt.
3. On the host, `python3 scripts/demo.py release --image "$APPROVED_DIGEST"`
   pulls the digest, backs up existing data, runs the migration verification
   and switches only the API. Readiness and authenticated smoke must succeed.
   A failed candidate triggers reactivation and smoke testing of the previous
   image. A first failed deployment stops the API. If rollback also fails,
   suspend traffic and use the restore procedure. Image rollback assumes an
   additive migration compatible with both releases.
4. Keep access private through loopback or an authorized SSH tunnel, e.g.
   `ssh -N -L 18000:127.0.0.1:18000 user@approved-host`. Public access needs
   separate approval and a TLS reverse proxy with authenticated tenant mapping,
   request-size caps, per-client rate and concurrency limits, resource limits,
   and explicit denial of metrics, DB and administration paths. Do not publish
   the API or DB directly. No public proxy is provisioned by this repository.

Hosting requires explicit account, region, access policy, spending limit and
deletion date. No release or external provisioning is part of local validation.
