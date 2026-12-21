"""Freeze authorized candidates once. Replay them without a second retrieval."""

import argparse
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from math import isfinite, log2
from random import Random
from statistics import fmean
from uuid import uuid5

from bench.fixtures import TENANTS, cases, documents, fingerprints
from bench.load import percentiles
from bench.quality import document_scores


METRICS = ("recall", "mrr", "ndcg")
BOOTSTRAPS = 2000
SEED = 5090


@dataclass(frozen=True)
class Candidate:
    document_id: str
    chunk_id: str
    content: str
    score: float

    def public(self):
        return dict(document_id=self.document_id, chunk_id=self.chunk_id, score=self.score,
                    text_sha256=sha256(self.content.encode()).hexdigest())


def _digest(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def freeze(case, hits, catalog, depth):
    """Campus v1 has exactly one chunk per source with a deterministic ID."""
    if len(hits) != depth:
        raise ValueError(f"Incomplete candidate set for {case.id}")
    result = []
    seen = set()
    for hit in hits:
        doc_id = hit["document_id"]
        doc = catalog.get(doc_id)
        if (not doc or doc.tenant_id != case.tenant_id or hit["content"] != doc.content
                or hit["title"] != doc.title or hit["metadata"] != {"site": TENANTS.index(doc.tenant_id)}):
            raise ValueError(f"Unauthorized or stale evidence for {case.id}")
        expected_id = uuid5(doc.document_id, "0/" + sha256(doc.content.encode()).hexdigest())
        if doc_id in seen or str(expected_id) != hit["chunk_id"] or not isfinite(hit["score"]):
            raise ValueError(f"Invalid candidate for {case.id}")
        result.append(Candidate(doc_id, hit["chunk_id"], doc.content, hit["score"]))
        seen.add(doc_id)
    if sorted(result, key=lambda item: (-item.score, item.document_id)) != result:
        raise ValueError(f"Unexpected first-stage ordering for {case.id}")
    return tuple(result)


def collect(provider, pool, split, depth):
    from app.db import ready
    from app.retrieval import retrieve

    catalog = {str(d.document_id): d for d in documents()}
    frozen = []
    with pool.connection() as conn:
        if not ready(conn, provider.name):
            raise RuntimeError("Incompatible index")
    for case in cases(split):
        vector = provider.embed(case.query)
        with pool.connection() as conn:
            hits = retrieve(conn, tenant_id=case.tenant_id, query=case.query,
                            vector=vector, model=provider.name, limit=depth)
        frozen.append((case, freeze(case, hits, catalog, depth)))
    return tuple(frozen)


def verify_control(report, phase1_quality):
    """Compare the full authorized first five including scores and no-answer cases."""
    for key in ("split", "model", "fingerprints"):
        if report[key] != phase1_quality[key]:
            raise ValueError(f"Phase 1 {key} drift")
    expected = {r["id"]: r["rankings"]["hybrid"] for r in phase1_quality["cases"]}
    if (not expected or len(expected) != len(phase1_quality["cases"])
            or any(len(r) != 5 for r in expected.values()) or expected != report["control"]):
        raise ValueError("Phase 1 top five or case inventory drift")
    return True


def scores(ids, expected):
    """Binary relevance. Every answerable query remains in the denominator."""
    unique = list(dict.fromkeys(ids))[:5]
    truth = set(expected)
    recall, mrr = document_scores(unique, truth)
    ideal = sum(1 / log2(i + 2) for i in range(min(5, len(truth))))
    dcg = sum(1 / log2(i + 2) for i, doc in enumerate(unique) if doc in truth)
    return dict(recall=recall, mrr=mrr, ndcg=dcg / ideal)


def _one(case, entries, scorer, rank_rows, batch):
    before = [item.public() for item in entries]
    ranked, stats = rank_rows(scorer, case.query, [asdict(item) for item in entries],
                              limit=len(entries), batch_size=batch)
    if stats["fallback"] or len(ranked) != len(entries):
        raise ValueError(f"Fallback or incomplete scoring for {case.id}")
    expected_rows = {item.document_id: item for item in entries}
    raw = {}
    for hit in ranked:
        key = hit["document_id"]
        score = hit["reranker_score"]
        if (key not in expected_rows or key in raw or not isfinite(score)
                or any(hit[field] != value for field, value in asdict(expected_rows[key]).items())):
            raise ValueError(f"Reranker changed evidence for {case.id}")
        raw[key] = score
    if list(raw.values()) != sorted(raw.values(), reverse=True):
        raise ValueError(f"Reranker order mismatch for {case.id}")
    pool_ids = list(expected_rows)
    r0, r1 = pool_ids[:5], list(raw)[:5]
    truth = list(map(str, case.expected))
    row = dict(
        id=case.id, direction=case.direction, group=case.group, kind=case.kind, expected=truth,
        candidate_sha256=_digest(before),
        candidates=[dict(item, reranker_score=raw[item["document_id"]]) for item in before],
        R0=r0, R1=r1, compute_ms=stats["rerank_compute"], truncations=stats["rerank_truncations"],
    )
    if truth:
        a, b = scores(r0, truth), scores(r1, truth)
        row.update(candidate_recall=document_scores(pool_ids, truth, len(entries))[0],
                   metrics={"R0": a, "R1": b},
                   delta={k: b[k] - a[k] for k in METRICS})
    return row


def bootstrap(rows, draws=BOOTSTRAPS):
    """Paired source-cluster bootstrap. Each source contributes all translations."""
    grouped = {}
    for row in rows:
        grouped.setdefault(row["group"], []).append(row["delta"])
    clusters = [(len(values), *(sum(d[m] for d in values) for m in METRICS))
                for values in grouped.values()]
    if not clusters:
        return {}
    samples = {k: [] for k in METRICS}
    rng = Random(SEED)
    for _ in range(draws):
        sample = rng.choices(clusters, k=len(clusters))
        size, *totals = map(sum, zip(*sample))
        for key, total in zip(METRICS, totals):
            samples[key].append(total / size)
    bounds = {}
    for key, values in samples.items():
        values.sort()
        tail = draws // 40
        bounds[key] = [values[tail], values[-tail-1]]
    return bounds


def summarize(rows):
    answers = [r for r in rows if r["expected"]]
    negatives = [r for r in rows if not r["expected"]]
    possible = [r for r in answers if r["candidate_recall"]]
    recoverable = [r for r in possible if not r["metrics"]["R0"]["recall"]]
    result = {
        "answerable": len(answers), "sources": len({r["group"] for r in answers}),
        "no_answer": len(negatives),
        "other_tenant_controls": sum(r["kind"] == "cross-tenant" for r in negatives),
        "no_answer_nonempty": {arm: sum(bool(r[arm]) for r in negatives) for arm in ("R0", "R1")},
    }
    if not answers:
        return result
    result.update(
        candidate_recall=fmean(r["candidate_recall"] for r in answers),
        no_relevant_candidate=len(answers) - len(possible),
        recoverable_misses=len(recoverable),
        recovered=sum(bool(r["metrics"]["R1"]["recall"]) for r in recoverable),
        lost=sum(r["delta"]["recall"] < 0 for r in answers),
        delta={m: fmean(r["delta"][m] for r in answers) for m in METRICS},
        delta_ci95=bootstrap(answers),
    )
    for arm in ("R0", "R1"):
        result[arm] = {m: fmean(r["metrics"][arm][m] for r in answers) for m in METRICS}
    return result


def trial(frozen, scorer, rank_rows, depth, batch):
    rows = [_one(case, entries[:depth], scorer, rank_rows, batch) for case, entries in frozen]
    groups = {"overall": rows}
    for row in rows:
        groups.setdefault(row["direction"], []).append(row)
    metrics = {key: summarize(items) for key, items in groups.items()}
    delta = metrics["overall"]["delta"]
    return dict(
        depth=depth, batch=batch, metrics=metrics, delta_ndcg=delta["ndcg"],
        delta_recall=delta["recall"], compute_ms=percentiles([r["compute_ms"] for r in rows]),
        truncations=sum(r["truncations"] for r in rows), cases=rows,
        candidate_sha256=_digest([(r["id"], r["candidate_sha256"]) for r in rows]),
    )


def choose(trials):
    return min(trials, key=lambda r: (
        -r["metrics"]["overall"]["R1"]["ndcg"], -r["metrics"]["overall"]["R1"]["recall"],
        r["compute_ms"]["p95"], r["depth"], r["batch"],
    ))


def replay(frozen, scorer, rank_rows, split, model, depth=None, batch=None):
    if split == "dev":
        if depth is not None or batch is not None:
            raise ValueError("Development must test all depth and batch combinations")
        configurations = [(10, 1), (10, 8), (20, 8), (20, 1)]
    elif split == "heldout" and depth in (10, 20) and batch in (1, 8):
        configurations = [(depth, batch)]
    else:
        raise ValueError("Held-out replay requires a frozen depth and batch")
    if not frozen or any(len(items) < max(d for d, _ in configurations) for _, items in frozen):
        raise ValueError("Missing frozen candidates")
    trials = [trial(frozen, scorer, rank_rows, d, b) for d, b in configurations]
    for d in {r["depth"] for r in trials}:
        if len({r["candidate_sha256"] for r in trials if r["depth"] == d}) != 1:
            raise ValueError("Candidate drift between batch settings")
    control = {
        case.id: [dict(document_id=item.document_id, score=item.score) for item in entries[:5]]
        for case, entries in frozen
    }
    best = choose(trials) if split == "dev" else trials[0]
    # The selected score table is already available in 'cases'. Store each
    # remaining development score table once, including unfavorable results.
    summaries = [{k: v for k, v in t.items() if k != "cases"} for t in trials]
    return dict(
        **best, split=split, model=model, fingerprints=fingerprints(), control=control,
        trials=summaries, other_score_tables={
            f"depth-{t['depth']}-batch-{t['batch']}": t["cases"] for t in trials if t is not best
        }, bootstrap={"draws": BOOTSTRAPS, "seed": SEED, "unit": "source"},
    )


def _examples(report):
    catalog = {str(d.document_id): d.source_uri.split("/")[-1] for d in documents()}
    rationale = {c.id: c.rationale for c in cases(report["split"])}
    def describe(r):
        if not r["candidate_recall"]:
            return "first-stage miss"
        if r["delta"]["ndcg"] < 0:
            return "reranking regression"
        if r["metrics"]["R1"]["ndcg"] < 1:
            return "remaining ranking error"
        return "corrected first-stage ordering"

    examples = {}
    for row in report["cases"]:
        if row["expected"] and min(row["metrics"][arm]["ndcg"] for arm in ("R0", "R1")) < 1:
            examples.setdefault(describe(row), []).append(row)
    chosen = sorted(examples.values(), key=lambda rows: (
        not any(r["delta"]["ndcg"] < 0 for r in rows), bool(rows[0]["candidate_recall"])
    ))
    # Prefer distinct failure types when available.
    for row in ([group[0] for group in chosen] + [r for group in chosen for r in group[1:]])[:2]:
        ranks = []
        for arm in ("R0", "R1"):
            first = catalog[row[arm][0]]
            rank = next((i for i, key in enumerate(row[arm], 1) if key in row["expected"]), None)
            where = f"at rank {rank}" if rank else "outside the first five"
            ranks.append(f"{arm} put `{first}` first with the target {where}")
        yield (f"- `{row['id']}` ({row['direction']}) had a {describe(row)}. "
               f"{'. '.join(ranks)}. {rationale[row['id']]}")


def markdown(report):
    lines = [
        f"### Ranking replay on {report['split']} cases", "",
        f"Depth {report['depth']}, pair batch cap {report['batch']}, output five documents. "
        "R0 keeps the frozen order. R1 scores the same authorized texts. Both include "
        "candidate misses in the answerable denominator. Scores use binary relevance. "
        "Direction runs from query to source. This pilot reuses the complete Campus v1 "
        "labels with no extension.", "",
        f"Candidate fingerprint `{report['candidate_sha256']}`. "
        f"The selected replay truncated {report['truncations']} passages.", "",
    ]
    if report["split"] == "dev":
        lines += [
            "The development rule maximizes R1 nDCG@5, then R1 Recall@5. Ties prefer "
            "lower p95 scoring time, then smaller depth and batch.", "",
            "| Depth | Batch | Candidate recall | R0 nDCG@5 | R1 nDCG@5 | R1 Recall@5 | "
            "Scoring p95 ms | Truncated |", "|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for run in report["trials"]:
            m = run["metrics"]["overall"]
            lines.append(f"| {run['depth']} | {run['batch']} | {m['candidate_recall']:.4f} | "
                         f"{m['R0']['ndcg']:.4f} | {m['R1']['ndcg']:.4f} | {m['R1']['recall']:.4f} | "
                         f"{run['compute_ms']['p95']:.2f} | {run['truncations']} |")
        lines.append("")
    lines += [
        "| Direction | Answerable | Sources | Candidate recall | Arm | Recall@5 | MRR@5 | nDCG@5 |",
        "|---|---:|---:|---:|---|---:|---:|---:|",
    ]
    for direction, m in report["metrics"].items():
        for arm in ("R0", "R1"):
            lines.append(f"| {direction} | {m['answerable']} | {m['sources']} | "
                         f"{m['candidate_recall']:.4f} | {arm} | {m[arm]['recall']:.4f} | "
                         f"{m[arm]['mrr']:.4f} | {m[arm]['ndcg']:.4f} |")
    lines += [
        "", f"R1 minus R0, with paired 95% percentile intervals from {BOOTSTRAPS:,} bootstrap draws "
        f"of sources with replacement (seed {SEED}). Each sampled source contributes all "
        "its translated questions together. Small groups yield imprecise intervals. "
        "The fixture is synthetic and the labels are not exhaustive.", "",
        "| Direction | Δ Recall@5 | Δ MRR@5 | Δ nDCG@5 | Regressions |",
        "|---|---:|---:|---:|---|",
    ]
    for direction, m in report["metrics"].items():
        cells = []
        for key in METRICS:
            lo, hi = m["delta_ci95"][key]
            cells.append(f"{m['delta'][key]:+.4f} [{lo:+.4f}, {hi:+.4f}]")
        down = ", ".join(k for k in METRICS if m["delta"][k] < 0) or "none"
        lines.append(f"| {direction} | " + " | ".join(cells) + f" | {down} |")
    lines += [
        "", "Recoverable misses have a relevant candidate outside R0's first five. "
        "Lost means an R0 top-five hit disappeared from R1's first five. Neither "
        "ranking abstains, so a nonempty result on a no-answer case earns no credit.", "",
        "| Direction | No relevant candidate | Recovered / recoverable | Lost | "
        "No-answer | Other tenant only | R0 nonempty | R1 nonempty |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for direction, m in report["metrics"].items():
        lines.append(f"| {direction} | {m['no_relevant_candidate']} | {m['recovered']} / "
                     f"{m['recoverable_misses']} | {m['lost']} | {m['no_answer']} | "
                     f"{m['other_tenant_controls']} | {m['no_answer_nonempty']['R0']} | "
                     f"{m['no_answer_nonempty']['R1']} |")
    lines += ["", *_examples(report), ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=("dev", "heldout"))
    parser.add_argument("--depth", type=int, choices=(10, 20))
    parser.add_argument("--batch", type=int, choices=(1, 8))
    opts = parser.parse_args()
    if (opts.split == "dev" and (opts.depth or opts.batch)
            or opts.split == "heldout" and not (opts.depth and opts.batch)):
        parser.error("Supply both --depth and --batch only for heldout")
    from app.db import pool
    from app.embeddings import create_provider, E5_NAME
    from app.rerank import BGE, rank_rows

    provider = create_provider()
    if provider.name != E5_NAME:
        raise ValueError("Expected the frozen E5 encoder")
    pool.open()
    try:
        frozen = collect(provider, pool, opts.split, opts.depth or 20)
    finally:
        pool.close()
    scorer = BGE()
    report = replay(frozen, scorer, rank_rows, opts.split, provider.name, opts.depth, opts.batch)
    report.update(reranker=scorer.diagnostic, peak_memory=scorer.memory())
    print(json.dumps(report, ensure_ascii=True, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
