import argparse
import json

from app.config import settings
from app.db import pool
from app.embeddings import create_provider
from app.retrieval import retrieve
from app.sample_data import DEMO_TENANT, seed


def main() -> None:
    parser = argparse.ArgumentParser(description="Enterprise RAG workshop CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("seed", help="Insert idempotent workshop data")
    search_parser = subparsers.add_parser("search", help="Run hybrid retrieval")
    search_parser.add_argument("query")
    search_parser.add_argument("--limit", type=int, choices=range(1, 21), default=3)
    args = parser.parse_args()

    if settings.mode != "teaching":
        parser.error("Use the private course CLI container or the authenticated API")
    if args.command == "seed":
        if not settings.ingest_url:
            parser.error("Seed requires INGEST_URL")
        seed(create_provider())
        print("Workshop data is ready.")
        return

    if not args.query.strip() or len(args.query) > 2000:
        parser.error("Query must contain 1 to 2000 characters")
    provider = create_provider()
    vector = provider.embed(args.query)
    with pool:
        with pool.connection(timeout=5) as connection:
            results = retrieve(
                connection,
                tenant_id=DEMO_TENANT,
                query=args.query,
                vector=vector,
                model=provider.name,
                limit=args.limit,
                timeout_ms=settings.statement_timeout_ms,
            )
    print(json.dumps(results, indent=2, default=str))


if __name__ == "__main__":
    main()
