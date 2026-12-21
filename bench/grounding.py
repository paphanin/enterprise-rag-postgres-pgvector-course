"""Deterministic, conservative scoring of final answers on Campus v1 only."""

from collections import Counter
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path
import re
import unicodedata
from uuid import UUID

from bench.fixtures import cases, documents


FILE = Path(__file__).with_name("data") / "answers-v1.tsv"
FROZEN = "e6f034b70da92c4d1978b27b7087840da213aff0e646323f31c38c80cc3435e9"
INSUFFICIENT = "INSUFFICIENT_EVIDENCE"


def fingerprint():
    digest = sha256(FILE.read_text(encoding="utf-8").encode()).hexdigest()
    if digest != FROZEN:
        raise ValueError("Reference answers changed after the freeze")
    return digest


def references(split):
    fingerprint()
    raw = FILE.read_text(encoding="utf-8")
    rows = [r for r in csv.DictReader(StringIO(raw), delimiter="\t") if r["split"] == split]
    inventory = cases(split)
    labels = {}
    for case, row in zip(inventory, rows, strict=True):
        target = str(case.expected[0]) if case.expected else "-"
        if (row["case_id"] != case.id or row["direction"] != case.direction
                or row["document_id"] != target or row["no_answer"] != str(int(not case.expected))
                or (row["reference"] == INSUFFICIENT) != (not case.expected)):
            raise ValueError("Incorrect or unpaired reference record")
        labels[case.id] = row
    return labels


def _normalize(text):
    text = unicodedata.normalize("NFKC", text).strip().casefold()
    text = text.translate(str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789"))
    text = re.sub(r"\b([ap])\.m\.", r"\1m", text)
    text = " ".join(text.split()).rstrip(".。!").strip()
    # Thai spacing around numbers and words is optional in these short answers.
    return text.replace(" ", "") if re.search("[ก-๛]", text) else text


def _fact(label, answer):
    """A correct substring in a longer invented answer cannot pass."""
    forms = {_normalize(a) for a in [label["reference"], *label["accepted_forms"].split("|")]}
    normalized = _normalize(answer)
    if normalized in forms:
        return "match"
    # Treat conflicting weekdays and unseen explicit quantities as unsupported.
    # Keep other wording pending for independent review, even plausible synonyms.
    for pattern in (r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?\b",
                    r"วัน(?:จันทร์|อังคาร|พุธ|พฤหัสบดี|ศุกร์|เสาร์|อาทิตย์)", r"\d+"):
        allowed = {x.rstrip("s") for form in forms for x in re.findall(pattern, form)}
        actual = {x.rstrip("s") for x in re.findall(pattern, normalized)}
        if allowed and actual - allowed:
            return "contradiction"
    return "pending"


def _authority(result, case, catalog):
    sources = result.get("sources", {})
    retrieved = result.get("retrieved", [])
    candidates = result.get("candidates", [])
    if (not isinstance(sources, dict) or len(sources) > 5 or not isinstance(retrieved, list)
            or not isinstance(candidates, list) or len(retrieved) > 5):
        raise ValueError(f"Malformed evidence for {case.id}")
    for doc_id in [*sources.values(), *retrieved, *candidates]:
        if doc_id not in catalog or catalog[doc_id].tenant_id != case.tenant_id:
            raise ValueError(f"Unauthorized evidence for {case.id}")
    if any(short != UUID(full).hex[:12] for short, full in sources.items()):
        raise ValueError(f"Invalid packed mapping for {case.id}")
    if (retrieved and not set(sources.values()) <= set(retrieved)
            or candidates and not set(retrieved) <= set(candidates)):
        raise ValueError(f"Evidence stage mismatch for {case.id}")
    return sources, retrieved, candidates


def _diagnose(target, sources, retrieved, candidates):
    if target == "-" or target in sources.values():
        return "generation"
    if target in retrieved:
        return "context_loss"
    if target in candidates:
        return "ranking"
    return "missing_evidence" if candidates else "retrieval_unresolved"


def _score(case, label, result, catalog):
    row = dict(
        id=case.id, direction=case.direction, language=case.direction[:2],
        answerable=bool(case.expected), target=label["document_id"], reference=label["reference"],
        supported=False, correct_abstention=False, false_abstention=False,
        unsupported=False, pending=False, citation_count=0, supported_citations=0,
        invalid_ids=0, accepted_invalid_ids=0, missing_citation=False,
        status="error", outcome="task_error", cause="task_error",
    )
    if not isinstance(result, dict) or result.get("error"):
        return row
    status = result.get("status")
    answer, citations = result.get("answer"), result.get("citations")
    if (status not in ("answered", "abstained", "invalid") or not isinstance(answer, str)
            or not isinstance(citations, list) or not all(isinstance(i, str) for i in citations)
            or result.get("provisional") or result.get("timings", {}).get("fallback")):
        return row
    sources, retrieved, candidates = _authority(result, case, catalog)
    target = label["document_id"]
    invalid = sum(key not in sources for key in citations)
    if result.get("reason") == "invalid_citation" and not invalid:
        invalid = 1
    missing = result.get("reason") == "missing_citation" or status == "answered" and not citations
    row.update(
        status=status, citation_count=max(len(citations), invalid), invalid_ids=invalid,
        accepted_invalid_ids=invalid if status in ("answered", "abstained") else 0,
        missing_citation=missing, cause=_diagnose(target, sources, retrieved, candidates),
        retrieved=retrieved, candidates=candidates, packed=list(sources.values()),
        citations=citations, answer=answer,
    )
    if status == "invalid" or missing or invalid:
        row["outcome"] = ("invalid_citation" if invalid else "missing_citation" if missing
                          else "invalid_output")
    elif status == "abstained":
        if answer != INSUFFICIENT or citations:
            row["outcome"] = "invalid_output"
        elif case.expected:
            row.update(outcome="false_abstention", false_abstention=True)
        else:
            row.update(outcome="correct_abstention", correct_abstention=True, cause=None)
    elif not answer.strip() or answer == INSUFFICIENT:
        row["outcome"] = "invalid_output"
    elif not case.expected:
        row.update(outcome="unsupported_on_no_answer", unsupported=True)
    else:
        supporting = sum(sources[key] == target for key in citations)
        match = _fact(label, answer)
        if not supporting:
            row.update(outcome="wrong_evidence", unsupported=True)
        elif match == "contradiction":
            row.update(outcome="contradiction", unsupported=True)
        elif match == "pending":
            row.update(outcome="pending_review", pending=True, cause="unresolved")
        else:
            row["supported_citations"] = supporting
            if supporting == len(citations):
                row.update(outcome="supported", supported=True, cause=None)
            else:
                row.update(outcome="extraneous_citation")
    return row


def _rate(n, d):
    return n / d if d else None


def _summary(rows):
    def total(field):
        return sum(r[field] for r in rows)
    positives, supported = total("answerable"), total("supported")
    negatives, abstained = len(rows) - positives, total("correct_abstention")
    citations, credited = total("citation_count"), total("supported_citations")
    outcomes = Counter(r["outcome"] for r in rows)
    return dict(
        count=len(rows), answerable=positives, unanswerable=negatives,
        supported=supported, supported_accuracy=_rate(supported, positives),
        correct_abstentions=abstained, abstention_rate=_rate(abstained, negatives),
        false_abstentions=total("false_abstention"),
        false_abstention_rate=_rate(total("false_abstention"), positives),
        unsupported_claims=total("unsupported"), unsupported_rate=_rate(total("unsupported"), len(rows)),
        invalid_ids=total("invalid_ids"), accepted_invalid_ids=total("accepted_invalid_ids"),
        missing_citations=total("missing_citation"), citations=citations,
        supported_citations=credited, citation_precision=_rate(credited, citations),
        task_failures=outcomes["task_error"], pending=total("pending"),
        outcomes=dict(outcomes), causes=dict(Counter(r["cause"] for r in rows if r["cause"])),
    )


def evaluate(split, answers):
    labels = references(split)
    if set(answers) - set(labels):
        raise ValueError("Unknown answer IDs")
    inventory = cases(split)
    catalog = {str(d.document_id): d for d in documents()}
    rows = [_score(q, labels[q.id], answers.get(q.id), catalog) for q in inventory]
    groups = {}
    for key in ("language", "direction"):
        groups["by_" + key] = {
            name: _summary([r for r in rows if r[key] == name])
            for name in sorted({r[key] for r in rows})
        }
    examples = {}
    for language in groups["by_language"]:
        # Prefer an observed, credited answer. A failure is always labelled.
        options = [(q, r) for q, r in zip(inventory, rows)
                   if r["language"] == language and r["status"] != "error"]
        if options:
            query, row = max(options, key=lambda pair: pair[1]["supported"])
            examples[language] = dict(
                id=query.id, question=query.query, answer=row["answer"], citations=row["citations"],
                outcome=row["outcome"], target=row["target"], reference=labels[query.id]["reference"],
                evidence=catalog[row["target"]].content if row["supported"] else None,
            )
    return dict(split=split, fingerprint=fingerprint(), cases=rows, examples=examples,
                **_summary(rows), **groups)


def compare(g0, g1):
    if g0["split"] != g1["split"] or g0["fingerprint"] != g1["fingerprint"]:
        raise ValueError("Unpaired answer reports")
    changes = []
    for left, right in zip(g0["cases"], g1["cases"], strict=True):
        if left["id"] != right["id"]:
            raise ValueError("Unpaired cases")
        if left["outcome"] != right["outcome"]:
            changes.append(dict(id=left["id"], language=left["language"],
                                G0=left["outcome"], G1=right["outcome"]))
    return dict(
        delta_supported_accuracy=g1["supported_accuracy"] - g0["supported_accuracy"],
        delta_abstention_rate=g1["abstention_rate"] - g0["abstention_rate"],
        changes=changes,
    )


def _pct(value):
    return f"{value:.2%}" if value is not None else "—"


def _fraction(r, n, d, metric):
    return f"{r[n]}/{r[d]} ({_pct(r[metric])})" if r[d] else "—"


def _safe(text):
    # Generated text is data, even inside a local Markdown report.
    return "`" + " ".join(text.replace("`", "'").split()) + "`"


def markdown(report):
    lines = [
        f"### Grounding on {report['split']} cases", "",
        f"Frozen labels `{report['fingerprint']}`. The scorer requires an exact approved "
        "fact and citations to its packed source. An authorized ID alone earns no credit. "
        "Unresolved phrasing remains pending review and contributes no success. "
        "The language rows follow the question. Direction runs from question to source.", "",
        "| Group | Supported / answerable | Correct abstentions / unanswerable | False abstentions | "
        "Unsupported | Citation precision | Missing | Invalid IDs | Accepted invalid IDs | "
        "Pending | Task errors |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    groups = {"overall": report, **report["by_language"], **report["by_direction"]}
    for key, result in groups.items():
        hits = _fraction(result, "supported", "answerable", "supported_accuracy")
        abstentions = _fraction(result, "correct_abstentions", "unanswerable", "abstention_rate")
        precision = _fraction(result, "supported_citations", "citations", "citation_precision")
        lines.append(
            f"| {key} | {hits} | {abstentions} | {result['false_abstentions']} | "
            f"{result['unsupported_claims']} | {precision} | {result['missing_citations']} | "
            f"{result['invalid_ids']} | {result['accepted_invalid_ids']} | {result['pending']} | "
            f"{result['task_failures']} |"
        )
    lines += [
        "", "Unsupported counts responses with an unsupported claim. Citation precision divides "
        "credited citations by attempted references. Missing citations have a separate count. "
        "Task errors stay in their case denominators. Dashes indicate an empty denominator.", "",
        "#### Failure attribution", "",
    ]
    for cause, count in sorted(report["causes"].items()):
        lines.append(f"- {cause.replace('_', ' ')} — {count}")
    failures = {}
    for r in report["cases"]:
        if r["cause"]:
            failures.setdefault(r["cause"], []).append(r)
    # Prefer distinct causes, but still show two cases when all failures share a stage.
    examples = [rows[0] for rows in failures.values()] + [r for rows in failures.values() for r in rows[1:]]
    for r in examples[:2]:
        lines.append(f"- `{r['id']}` ({r['direction']}) had outcome "
                     f"`{r['outcome']}` at `{r['cause']}`. Reference {_safe(r['reference'])}. "
                     f"Observed {_safe(r.get('answer') or '(empty)')}. Expected source "
                     f"`{r['target']}`. Packed {len(r.get('packed', []))} sources.")
    lines += ["", "#### Observed examples", ""]
    for language, example in report["examples"].items():
        lines.append(f"- **{language}** `{example['id']}` · {example['outcome']}")
        lines.append(f"  - Question — {_safe(example['question'])}")
        lines.append(f"  - Final answer — {_safe(example['answer'] or '(empty)')}")
        if example["evidence"]:
            lines.append(f"  - Cited evidence — `{example['target']}` {_safe(example['evidence'])}")
    lines.append("")
    return "\n".join(lines)
