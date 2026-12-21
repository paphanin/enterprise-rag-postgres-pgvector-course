# Local generation and end-to-end evaluation

This is an opt-in, single-GPU demo with synthetic documents. The course
does not need a generator. The authenticated API and engine run in separate
containers on an isolated project network. Only loopback ports are published.
Keep the local machine private, since other users of the same host could
also reach the raw inference port. The API has no ingestion credential.
The engine has no database credentials. Neither service requires a paid API.

## Run

Use the Linux or Windows Python 3.12 host interpreter that can run Docker and
reach Docker's loopback ports. With Docker Desktop integration disabled, call
`python.exe` from the mounted WSL checkout or use PowerShell. For unit tests
on a Linux host install requirements.txt in a dedicated virtual environment.
The phase runners build and execute their unit suite inside the course image.

```bash
P1=20261221T125505Z-f381d753
P2=20261221T134420Z-20e3a9fd
python3 -m bench.phase3 --phase1 "$P1" --phase2 "$P2"
# Equivalent from this Windows host via Ubuntu
make PYTHON=python.exe bench-phase3 P1_RUN="$P1" P2_RUN="$P2"
```

Run only one of those equivalents. Obtain P3 from the final output or the
[results index](../reports/rtx5090/summary.md). A full run takes substantially
longer than the sum of measured intervals because the scheduler is restarted
and warmed when the profile changes. Disk needs include the pinned CUDA image,
the CPU course image, model downloads, Docker layers and a disposable volume.

```bash
# Clean chain, or resume by supplying the verified prefix
make bench-5090
make bench-5090 P1_RUN="$P1"
make bench-5090 P1_RUN="$P1" P2_RUN="$P2"
# Audit only, no measurement
make bench-5090 P1_RUN="$P1" P2_RUN="$P2" P3_RUN="$P3"
# Start the selected configuration and wait for Ctrl+C
python3 -m bench.serve --phase1 "$P1" --phase2 "$P2" --phase3 "$P3"
```

The combined runner rejects missing links, drifted source inputs, modified
evidence, failed decisions and mismatched upstream digests. It never promotes
a smoke run. Use the original local tagged revision for historical comparisons.
An interrupted or failed attempt stays in place. Restart that phase with a fresh
ID after correcting the cause. The private server writes short-lived bearer
credentials to the printed client.json file in the user's configuration
directory. Keep that file private. Ctrl+C tears down this dedicated project.
If a process is forcibly terminated, verify the unique ragbench project name
and remove only its own containers and named volumes. Never prune Docker
globally. The shared read-only model cache is retained.

## Contract

Use a fresh interpreter to make an authenticated buffered request, replacing
the command argument with the private file printed by the server. The command
does not put a token into shell history or print client credentials.

```python
import json, sys
from pathlib import Path
from urllib.request import Request, urlopen
config = json.loads(Path(sys.argv[1]).read_text())
tenant, token = next(iter(config["tokens"].items()))
body = {"tenant_id": tenant, "question": "Where do I go if I lose my roof allotment card?", "stream": False}
req = Request(config["url"] + "/answer", json.dumps(body).encode(),
              {"Content-Type": "application/json", "Authorization": "Bearer " + token})
with urlopen(req, timeout=55) as response:
    for line in response:
        print(line.decode().rstrip())
```

For SSE set stream to true. Only the single terminal final event contains a
validated answer. The delta events are explicitly provisional. A terminal
error, disconnect, missing final event, missing citation or ID outside the
packed map cannot count as an answered request. An abstention returns exactly
INSUFFICIENT_EVIDENCE. Validation checks citation membership. Independent
[answer scoring](grounding.md) is required to determine support. The generator
is optional and the authorized /search route stays up during its failure.
There is no cross-tenant result cache, answer retry or prefix caching.

## Controlled comparison

The [Qwen3-4B-Instruct-2507 model](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507)
and its Apache-2.0 tokenizer are pinned at cdbee75f17c01a7cc42f958dc650907174af0554.
The tokenizer's chat template is hashed. Both paths use its exact token arrays
with the [vLLM completions protocol](https://docs.vllm.ai/en/stable/serving/online_serving/openai_compatible_server/).
The image is pinned to v0.30.0 by digest. The runner checks its installed
CLI, BF16 placement and bilingual responses. The server uses eager execution,
one RTX 5090, a 4 GiB KV cache, 2,048 context tokens, 64 reserved output tokens,
greedy decoding and seed 5090. Each authorized source is capped at 320 tokens.
The packer drops complete low-ranked records when needed and rejects an
oversized query. It never clips an ID. The service admits 12 generation slots
and four additional requests. Wait limits are 2 s for admission, 20 s for the
first text, 10 s between updates and 45 s overall. Closing the HTTP stream
cancels upstream work.

3A freezes the development prompts, order, serialized requests, templates and
token counts from the selected retrieval configuration. The database and both
retrieval models stop. Only scheduler capacity changes between S1 and S10.
The client does not cache answers. In 3B G0 and G1 share a live, warmed
generator, depth and context recipe. G1 remains experimental when unpromoted.
Both paths run a separate held-out sweep and the selected one also runs matched
streaming and buffered tests at five clients. The monitoring samples track
engine occupancy, distinct from the number of simultaneous client requests.
Engine counters include warm-up. Timed request percentiles exclude it. The
load harness logs numeric case ordinals, durations, outcome categories and
counts. Only the fixed dataset and separate quality records contain synthetic
text. GPU energy covers sampled board power including idle consumption.
