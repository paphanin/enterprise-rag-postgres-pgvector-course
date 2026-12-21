# Independent relevance review for campus-v1

I checked the frozen catalog and unknown-question files on 2026-12-21, before reviewing any model rankings. This was a separate AI review of the fixture author's labels. No human or native-speaker validation is claimed. The review left all queries, documents and labels unchanged.

## What was checked

I read each primary and translated question against its assigned source, compared the nearest deliberately similar notices, and checked unanswered questions against the catalog and the inventory-generation template. I also verified the generated document IDs and tenant bindings, language direction against the query and document scripts, distinct question IDs, and the absence of shared labelled source IDs or query text across splits. Inventory records describe objects and storage locations, so a matching noun alone cannot answer a policy question.

| Split | Distinct labelled sources | English → English | Thai → Thai | Thai → English | English → Thai | Unknown | Wrong tenant | Total queries |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | 16 | 8 | 8 | 2 | 6 | 4 | 4 | 32 |
| Held out | 52 | 40 | 12 | 12 | 12 | 14 | 4 | 94 |

Direction is query language → source language. Counts in the four language columns include only answerable cases. Each tenant has 12 development and 38 held-out answerable queries. The 76 held-out answerable cases cover 22 distractor, 21 paraphrase, 18 lexical and 15 near-duplicate questions. The 14 held-out unknowns include 10 English and 4 Thai queries. Two controls per language repeat an answerable query under the other tenant. The 1,024 unique source IDs have 1,024 distinct contents. No held-out labelled source occurs in the 128-document development batch.

## Findings

I found no source ID, direction, or tenant assignment that required correction. Several interpretations deserve care.

- `alder-cup` and `alder-plate` differ only in the item and collection day. The translated cup question preserves the item. The paired studio notices likewise distinguish upstairs (counter six) from downstairs (counter four).
- `ferry` concerns the last crossing from the island at 18:00. `ferry-first` asks for the first crossing from the mainland at 07:00. Neither notice supplies the fare requested by `ferry-price`. The garden and car-park shuttles have distinct intervals, and neither establishes the fare.
- `canoe-sunset` supplies the check-in pier. Its rationale describes departure more strongly than the passage does. The passage still answers the question about which pier the tour uses. Do not infer a departure location or boarding schedule.
- `drums` uses the broad term “percussion instruments” for an item-specific return rule. `clay` refers to unbaked modelling material without naming clay. The assigned sources are the best matches in this small collection. Extending the collection with other percussion instruments or modelling media would warrant reviewing these labels.
- `loom-pass` asks for an annual fee, while `loom` supplies a weekly reservation limit. `map-price` asks for a price where `maps` supplies a lead time. Neither is answerable from its related source. A retrieval hit on a negative case cannot demonstrate a correct answer.

The held-out set has 52 source groups, with 24 represented by two questions. Use source-level resampling for uncertainty. English-only cases account for 40 of the 76 answerable queries, so report per-direction outcomes alongside pooled metrics. A single expected source per query may omit alternative evidence in an expanded corpus.

## Reproduction and SHA-256

Run `python -m unittest discover -s tests -p test_quality.py -v` to check fixture integrity and metric behavior. Use `sha256sum bench/data/*-v1.tsv` for the raw UTF-8 files. Logical hashes cover ordered generated records and remain independent of platform line endings.

| Input | SHA-256 |
| --- | --- |
| `catalog-v1.tsv` | `028fe830e905a06b4c433af6b8e3e662f059e72d8d4213bbe7a82641efc89ef4` |
| `unknown-v1.tsv` | `b8ca1a86fc8d8dd63da465ba2ea635641eb187c7e62782ca3383da1b91d53a0e` |
| Generated corpus | `17f2c797406f0d97858b6ca54b71751c3f947dcfd2d529c326b8571bcbd56ba9` |
| Development cases | `1f3d28935a3a7c554921d2bef3939903a2d7c639d807cf3763c01980735da335` |
| Held-out cases | `bf8fad20465415816777285e70fbf80d9e47eabb1c36ac96ca2ae8e1e592a375` |
