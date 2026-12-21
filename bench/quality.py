"""Fixed-size document retrieval sweep, independent of timed client counts."""

from math import isfinite
from statistics import fmean

from bench.fixtures import cases, documents, fingerprints


MODES = "keyword", "vector", "hybrid"


def document_scores(ranked, relevant, k=5):
    """Deduplicate before cutoff. Empty truth belongs in a separate analysis."""
    truth = set(relevant)
    if not truth or k < 1:
        raise ValueError("Provide at least one relevant document and a positive cutoff")
    hits = [rank for rank, doc in enumerate(list(dict.fromkeys(ranked))[:k], 1) if doc in truth]
    return len(hits) / len(truth), 1 / hits[0] if hits else 0.0


def _summary(rows, mode):
    answers = [r for r in rows if r["expected"]]
    negatives = [r for r in rows if not r["expected"]]
    scores = [
        document_scores([d["document_id"] for d in r["rankings"][mode]], r["expected"])
        for r in answers
    ]
    nonempty = sum(bool(r["rankings"][mode]) for r in negatives)
    return {
        "answerable": len(answers),
        "recall_at_5": fmean(s[0] for s in scores) if answers else None,
        "mrr_at_5": fmean(s[1] for s in scores) if answers else None,
        "no_answer": len(negatives),
        "no_answer_nonempty": nonempty,
        "cross_tenant_controls": sum(r["kind"] == "cross-tenant" for r in negatives),
    }


def _validate(hits, case, catalog):
    seen = set()
    result = []
    previous = float("inf")
    for hit in hits:
        key = str(hit["document_id"])
        document = catalog.get(key)
        if not document or document.tenant_id != case.tenant_id or hit["content"] != document.content:
            raise ValueError(f"Unauthorized or stale result for {case.id}")
        score = float(hit["score"])
        if not isfinite(score) or score > previous or key in seen or len(seen) >= 5:
            raise ValueError(f"Invalid ranking for {case.id}")
        previous = score
        seen.add(key)
        result.append({"document_id": key, "score": score})
    return result


def _failures(rows, catalog):
    # Show misses and lower-ranked hits ahead of no-answer limitations. Include
    # the specific source slug, as several deliberate distractors share a title.
    examples = []
    for mode in ("hybrid", "vector", "keyword"):
        for row in rows:
            hits = row["rankings"][mode]
            expected = row["expected"]
            rank = next((i for i, d in enumerate(hits, 1) if d["document_id"] in expected), None)
            if rank == 1 or (not expected and not hits):
                continue
            first = catalog[hits[0]["document_id"]].source_uri.split("/")[-1] if hits else None
            examples.append({
                "id": row["id"], "mode": mode, "direction": row["direction"],
                "observed_first": first, "rank": rank, "rationale": row["rationale"],
                "outcome": ("no-answer returned hits" if not expected else
                            "miss at 5" if not rank else "relevant below first"),
            })
    return sorted(examples, key=lambda f: f["outcome"] == "no-answer returned hits")


def evaluate(provider, pool, split, retrieve=None):
    """Execute the same questions in the same order for all three rankings.

    Results retain IDs and scores but omit query text and document bodies.
    A dependency failure aborts the sweep. Never silently skip hard cases.
    """
    if retrieve is None:
        from app.retrieval import retrieve
    catalog = {str(d.document_id): d for d in documents()}
    rows = []
    for case in cases(split):
        vector = provider.embed(case.query)
        rankings = {}
        with pool.connection() as conn:
            for mode in MODES:
                hits = retrieve(
                    conn, tenant_id=case.tenant_id, query=case.query, vector=vector,
                    model=provider.name, mode=mode, limit=5,
                )
                rankings[mode] = _validate(hits, case, catalog)
        rows.append({
            "id": case.id, "group": case.group, "direction": case.direction,
            "kind": case.kind, "expected": list(map(str, case.expected)),
            "rationale": case.rationale, "rankings": rankings,
        })
    groups = {"overall": rows}
    for row in rows:
        groups.setdefault(row["direction"], []).append(row)
    return {
        "model": provider.name, "split": split, "fingerprints": fingerprints(),
        "semantic": provider.dimensions == 384,
        "metrics": {
            mode: {group: _summary(items, mode) for group, items in groups.items()}
            for mode in MODES
        },
        "cases": rows, "failures": _failures(rows, catalog),
    }


def compare(control, candidate):
    """Report every changed order and shared-ID score difference.

    Only the service's hybrid ranking gates promotion. A changed correct first
    hit becoming incorrect is disqualifying even if an unrelated query improves.
    """
    for key in ("fingerprints", "split", "model", "semantic"):
        if control[key] != candidate[key]:
            raise ValueError(f"Cannot pair different {key}")
    changes = []
    first_changes = []
    regressions = []
    deltas = {}
    for before, after in zip(control["cases"], candidate["cases"], strict=True):
        if any(before[k] != after[k] for k in ("id", "direction", "expected")):
            raise ValueError("Mismatched quality cases")
        for mode in MODES:
            old, new = (
                {d["document_id"]: d["score"] for d in r["rankings"][mode]}
                for r in (before, after)
            )
            if list(old.items()) == list(new.items()):
                continue
            change = {
                "id": before["id"], "mode": mode, "direction": before["direction"],
                "before": list(old), "after": list(new),
                "score_delta": {d: new[d] - old[d] for d in new if d in old and new[d] != old[d]},
            }
            changes.append(change)
            a, b = next(iter(old), None), next(iter(new), None)
            if a != b:
                expected = before["expected"]
                if not expected:
                    verdict = "unanswerable"
                elif a in expected and b not in expected:
                    verdict = "loss"
                elif b in expected and a not in expected:
                    verdict = "gain"
                else:
                    verdict = "both correct" if b in expected else "both wrong"
                first_changes.append({
                    "id": before["id"], "direction": before["direction"],
                    "mode": mode, "before": a, "after": b, "verdict": verdict,
                })
    for mode in MODES:
        deltas[mode] = {}
        for group, old in control["metrics"][mode].items():
            new = candidate["metrics"][mode][group]
            delta = {
                key: new[key] - old[key]
                for key in ("recall_at_5", "mrr_at_5") if old[key] is not None
            }
            deltas[mode][group] = delta
            if any(v < 0 for v in delta.values()):
                regressions.append({"mode": mode, "group": group, **delta})
    passed = (
        control["semantic"]
        and all(v >= 0 for v in deltas["hybrid"]["overall"].values())
        and not any(c["mode"] == "hybrid" and c["verdict"] == "loss" for c in first_changes)
        and not any(c["mode"] == "keyword" for c in changes)
    )
    return {
        "passed": passed, "deltas": deltas, "changes": changes,
        "top1_changes": first_changes, "regressions": regressions,
    }


def markdown(report):
    kind = "real model" if report["semantic"] else "wiring check only, no semantic claims"
    lines = [
        f"### Retrieval quality ({report['split']}, {kind})", "",
        "Direction runs from query to document. Overall pools answerable queries equally. "
        "Each question contributes once after document deduplication. "
        "No-answer controls are counted separately. The rankers cannot abstain. "
        "Returning a hit on those controls earns no credit.", "",
        "| Ranking | Direction | Answerable | Recall@5 | MRR@5 | Nonempty on no-answer |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for mode, groups in report["metrics"].items():
        for group, m in groups.items():
            negative = f"{m['no_answer_nonempty']}/{m['no_answer']}" if m["no_answer"] else "—"
            lines.append(
                f"| {mode} | {group} | {m['answerable']} | {m['recall_at_5']:.4f} "
                f"| {m['mrr_at_5']:.4f} | {negative} |"
            )
    lines.extend([
        "", "These are author-labelled synthetic cases. Translations share sources. "
        "One label per answerable question may miss alternate evidence. English text "
        "search is a lexical control and cannot establish Thai lexical quality.", "",
    ])
    shown = set()
    for failure in report["failures"]:
        if failure["id"] in shown:
            continue
        shown.add(failure["id"])
        rank = f" (rank {failure['rank']})" if failure["rank"] else ""
        lines.append(
            f"- `{failure['id']}` ({failure['mode']}) had {failure['outcome']}{rank}. "
            f"First result was `{failure['observed_first'] or 'empty'}`. {failure['rationale']}"
        )
        if len(shown) == 2:
            break
    return "\n".join(lines) + "\n"
