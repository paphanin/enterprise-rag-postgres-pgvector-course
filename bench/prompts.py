"""Run once on the selected, live index before any generator-only measurement."""
import argparse
from hashlib import sha256
import json
from uuid import UUID

from app.generation import load_tokenizer, pack, payload, REV
from bench.fixtures import cases


def render(tokenizer, case_id, query, rows):
    packed = pack(tokenizer, query, rows)
    body = payload(packed.input_ids)
    wire = json.dumps(body, separators=(",", ":")).encode()
    return dict(id=case_id, payload=body, prompt_tokens=len(packed.input_ids),
                input_sha256=sha256(wire).hexdigest(), template_text_sha256=sha256(packed.text.encode()).hexdigest(),
                sources=packed.sources, retrieved=packed.retrieved, truncations=packed.truncations)


def sanity(tokenizer):
    items = []
    for lang, query, content in [
        ("en", "What color is the library door?", "The library door is blue."),
        ("th", "ประตูห้องสมุดสีอะไร", "ประตูห้องสมุดเป็นสีฟ้า"),
    ]:
        rows = [dict(document_id=str(UUID("abcdefab-cdef-0000-0000-000000000001")), content=content)]
        items.append(render(tokenizer, lang, query, rows))
    return items


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--depth", type=int, choices=(10, 20))
    parser.add_argument("--rerank", type=int, choices=(1, 8))
    args = parser.parse_args()
    tokenizer = load_tokenizer()
    report = dict(tokenizer=type(tokenizer).__name__, revision=REV,
                  template_sha256=sha256(tokenizer.chat_template.encode()).hexdigest(),
                  sanity=sanity(tokenizer), prompts=[])
    if args.depth:
        from app.db import pool
        from app.embeddings import create_provider
        from app.retrieval import retrieve
        from app.rerank import BGE, rank_rows
        encoder = create_provider()
        scorer = BGE() if args.rerank else None
        pool.open()
        try:
            for case in cases("dev"):
                vector = encoder.embed(case.query)
                with pool.connection() as conn:
                    rows = retrieve(conn, tenant_id=case.tenant_id, query=case.query,
                                    vector=vector, model=encoder.name, limit=args.depth)
                if scorer:
                    rows, _ = rank_rows(scorer, case.query, rows, 5, args.rerank)
                report["prompts"].append(render(tokenizer, case.id, case.query, rows[:5]))
        finally:
            pool.close()
    print(json.dumps(report, ensure_ascii=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
