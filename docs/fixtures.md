# Campus v1 retrieval pilot

This fictional workshop covers public events, classes, equipment loans and local exhibits. Every item was written or generated for the course. Two tenants each have 512 one-chunk documents. No external data is needed.

## Reproduce the labels and check the freeze

Run these commands at the repository root with Python 3.12. They need only the standard library.

```bash
python -m unittest discover -s tests -p test_quality.py -v
python -c 'from bench.fixtures import fingerprints; print(fingerprints())'
```

[The catalogue](../bench/data/catalog-v1.tsv) provides 68 labelled sources. The title, passage, primary question, optional translated question, case type and relevance rationale occupy one row. [The unanswerable questions](../bench/data/unknown-v1.tsv) cover missing facts and absent subjects. [The generator](../bench/fixtures.py) adds 956 inventory records. The branches and inventory items reuse terms from the public notices. The notes vary in length, including over-budget examples. Large numbers of templated English distractors and many short answer-bearing passages limit how well this pilot models other collections.

Each source has a permanent synthetic URI and a UUIDv5 derived from it. The ordered document and query lists are hashed from canonical JSON so line endings do not change the digest. The [tests](../tests/test_quality.py) lock all three SHA-256 values and verify the source split, query and passage scripts, ownership, translation pairs, control construction, distinct passages and stable IDs. Publish changed labels as a separate version. Preserve historical labels, results and fingerprints.

## What is measured

The first 128 documents include the development sources and a mix of short and long inventory records. No held-out target is in this subset. A full comparison searches the same 1,024-document index for every query. Tuning uses development questions alone. The held-out questions have disjoint source groups. A translated query and the primary query on the same passage share a group and expected ID.

| Split | English → English | Thai → Thai | Thai → English | English → Thai | Missing fact or subject | Other tenant only |
|---|---:|---:|---:|---:|---:|---:|
| Development | 8 | 8 | 2 | 6 | 4 | 4 |
| Held out | 40 | 12 | 12 | 12 | 14 | 4 |

The first four columns count answerable questions, with the query language first. The held-out set has 76 answerable questions from 52 sources plus 18 no-answer controls. The last column replays an answerable question under the opposite tenant. A control can return irrelevant documents. Returning a forbidden document or content inconsistent with an authorized ID invalidates the sweep.

[The evaluator](../bench/quality.py) preserves query order and executes keyword, vector and hybrid retrieval at the same cutoff. It records case IDs, document IDs and rank scores for paired comparison. Recall@5 divides relevant documents found in the first five distinct documents by all relevant documents for that query. Reciprocal rank is one over the first relevant rank through five, or zero on a miss. Each macro average weights every answerable query equally. With one known relevant ID per answerable query, Recall@5 is the hit rate. No-answer cases have no relevance denominator and are reported as nonempty-result counts. Search has no abstention mechanism.

Device comparison checks pooled hybrid Recall@5 and MRR@5 for a decrease and flags any previously correct hybrid first result that becomes incorrect. Keyword results must stay identical. Per-language regressions, every changed first hit and all changed ordered lists and common-document score differences are available for inspection. A three-dimensional demo run checks the wiring only.

## Review and limits

Before measurement the fixture author checked each question against its source, including the requested fact, language direction, paired translation, opposing near-duplicate and tenant. For example, winter and summer hatchery tours start at different pools. The Thai ferries travel in opposite directions at different times. The loom notice gives a weekly booking limit but no annual fee. The author also checked that the generated inventories discuss collection records rather than these policies. This is a self-check. It does not establish agreement between independent bilingual annotators.

Single-source labels may miss other helpful evidence. Repeated translations are dependent observations. The four directions have different sample sizes and topic mixes. The lexical control uses PostgreSQL's English text search configuration, which does not provide a Thai segmentation benchmark. Interpret these results only for the stated fixture and configuration.
