import argparse
import json

from app.db import pool
from app.embeddings import embedding_provider
from app.retrieval import retrieve
from app.sample_data import DEMO_TENANT, seed


def main() -> None:
    parser = argparse.ArgumentParser(description="Enterprise RAG workshop CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("seed", help="Insert idempotent workshop data")
    search_parser = subparsers.add_parser("search", help="Run hybrid retrieval")
    search_parser.add_argument("query")
    search_parser.add_argument("--limit", type=int, default=3)
    args = parser.parse_args()

    pool.open()
    pool.wait()
    try:
        with pool.connection() as connection:
            if args.command == "seed":
                seed(connection, embedding_provider)
                print("Workshop data is ready.")
            else:
                results = retrieve(
                    connection,
                    embedding_provider,
                    tenant_id=DEMO_TENANT,
                    query=args.query,
                    limit=args.limit,
                )
                print(json.dumps(results, indent=2, default=str))
    finally:
        pool.close()


if __name__ == "__main__":
    main()
