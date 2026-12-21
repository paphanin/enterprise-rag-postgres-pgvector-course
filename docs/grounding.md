# Campus v1 answer evaluation

[The frozen table](../bench/data/answers-v1.tsv) contains all 32 development cases and 94 held-out cases, with a case ID, direction, no-answer flag, acceptable document UUID, reference fact and approved answer forms. It derives from the original synthetic sources in [Campus v1](fixtures.md). Each answerable question has one known supporting source. A dash in the document column denotes no authorized evidence. Those rows require the exact abstention token `INSUFFICIENT_EVIDENCE`.

Before any generation tests, the evaluator author wrote the expected facts and translated short answers from the source passages, included same-language extracts, checked the IDs, directions and no-answer flags against the frozen retrieval labels, and locked the UTF-8 table with LF endings at SHA-256 `e6f034b70da92c4d1978b27b7087840da213aff0e646323f31c38c80cc3435e9`. This is independent of model output. These labels have no claim of independent human adjudication. New evidence or accepted paraphrases require a fresh version and a fresh paired run. Never edit the held-out list to improve an observed score.

## Reproduce the checks

From the repository root on Python 3.12, run the following without downloading a model.

```bash
python -c 'from bench.grounding import fingerprint, references; print(fingerprint(), len(references("dev")), len(references("heldout")))'
python -m unittest discover -s tests -p test_grounding.py -v
```

The [evaluator](../bench/grounding.py) accepts a dictionary keyed by case ID. Values contain the final validated response envelope, or a task error. For two complete sweeps, use these calls.

```python
from bench.grounding import evaluate, compare, markdown

g0 = evaluate("heldout", answers_g0)
g1 = evaluate("heldout", answers_g1)
changes = compare(g0, g1)
print(markdown(g0), markdown(g1))
```

Missing tasks, errors, provisional text and fallbacks get no credit. An unexpected case ID or an unknown or wrong-tenant source in the candidate, retrieved or packed lists invalidates the sweep. Never count provisional deltas as answers. The quality sweep is separate from closed-loop throughput.

## Scoring contract

- **Supported accuracy** divides correct supported responses by all answerable questions. The held-out denominator is 76. An accepted answer must match an approved full phrase in the query language and cite the expected packed source. Every cited ID must resolve to that source. Phrases normalize Unicode NFKC, case, whitespace, Thai digits, common AM/PM punctuation and final periods or exclamation marks. Thai spacing is ignored. Substring matches receive no credit.
- **Correct abstention rate** divides exact validated abstentions without citations by all unanswerable questions. The held-out denominator is 18, including four questions with evidence available only to another tenant. False abstentions divide abstentions on answerable questions by all answerable questions.
- **Unsupported claims** count a maximum of one response per case. These comprise non-abstaining answers on no-answer cases, assertions citing only unrelated evidence, and nonmatching facts with conflicting explicit weekdays or digit values when the approved forms include those types of facts. The rate uses all questions. This conservative count does not cover every possible contradiction.
- **Citation precision** is the number of citations paired with a matched fact and the expected packed document divided by all attempted citations, including rejected and duplicate references. A malformed citation rejection with no parsed invalid ID contributes one invalid attempt. Mixed relevant and extraneous citations receive partial citation credit only. Missing citations are counted separately and receive no answer credit. Invalid IDs and invalid IDs accepted by the service are separate counts. A zero denominator has no defined rate.
- **Pending review** covers unrecognized wording with an otherwise plausible citation. It may include valid paraphrases, translations, incorrect statements or extra claims. These cases remain in their original denominators without success credit. This is a lower-bound exact-match evaluation. It is not a general entailment test. A reviewer can inspect each case alongside its source, reference and attempted answer in the saved quality records.

Each result includes raw counts and scores overall, by query language and by query-to-document direction. Translations share sources and the class sizes differ. Paired differences compare the same case IDs. The examples select the first credited answer in each language if available. Otherwise the result labels the observed outcome.

## Failure attribution

The evaluator separates the observed outcome from its likely pipeline stage. Missing evidence means the labelled document was absent from the authorized candidate pool. A ranking miss has the document in that pool but outside the retrieved five. Context loss drops a retrieved target during packing. A generation error occurs when the target was packed or the question lacked an answer. When the candidate inventory is unavailable, retrieval attribution stays unresolved. The diagnosis uses document presence and cannot prove which tokens the model read. The answer-bearing sources in this fixture are short. Aggregate passage truncation counters alone cannot identify loss of a particular fact.
