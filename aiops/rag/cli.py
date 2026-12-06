"""CLI for indexing and querying the Postgres-backed Hybrid RAG knowledge base."""

import argparse
import json
import sys
from pathlib import Path

from aiops.config import get_aiops_settings
from aiops.db import AIOpsSessionLocal, init_aiops_db
from aiops.rag.embeddings import get_embedder
from aiops.rag.store import HybridKnowledgeStore


def main() -> int:
    parser = argparse.ArgumentParser(description="Hybrid RAG Knowledge Base CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("index", help="Incrementally index Markdown runbooks/postmortems into Postgres")

    search_cmd = sub.add_parser("search", help="Run a hybrid RAG query")
    search_cmd.add_argument("query", type=str)
    search_cmd.add_argument("--top-k", type=int, default=3)
    search_cmd.add_argument("--component", type=str, default=None)
    search_cmd.add_argument("--doc-type", type=str, default=None)

    args = parser.parse_args()
    settings = get_aiops_settings()
    init_aiops_db()

    embedder = get_embedder(
        backend=settings.embedding_backend,
        model_name=settings.embedding_model,
    )
    store = HybridKnowledgeStore(embedder=embedder)

    with AIOpsSessionLocal() as db:
        if args.command == "index":
            summary = store.index_directory(db=db, kb_dir=Path(settings.knowledge_base_dir))
            print(json.dumps(summary.model_dump(), indent=2))
            return 0

        results = store.hybrid_search(
            db=db,
            query=args.query,
            top_k=args.top_k,
            component=args.component,
            doc_type=args.doc_type,
        )
        print(json.dumps([r.model_dump() for r in results], indent=2))
        return 0


if __name__ == "__main__":
    sys.exit(main())
