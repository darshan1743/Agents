import json
from pathlib import Path
from typing import Any

import numpy as np
import structlog
from rank_bm25 import BM25Okapi
from sqlalchemy import select
from sqlalchemy.orm import Session

from aiops.models import KnowledgeChunk
from aiops.rag.chunker import ChunkDocument, load_knowledge_directory
from aiops.rag.embeddings import BaseEmbedder
from aiops.rag.store import (
    BaseKnowledgeStore,
    IndexSummary,
    RetrievedChunk,
    tokenize_for_bm25,
)

logger = structlog.get_logger(__name__)

_UPSERT_BATCH_SIZE = 100
_DELETE_BATCH_SIZE = 1000


def _match_field(match: Any, field: str, default: Any = None) -> Any:
    if isinstance(match, dict):
        return match.get(field, default)
    return getattr(match, field, default)


def _normalize_tags(raw_tags: Any) -> list[str]:
    if isinstance(raw_tags, list):
        return [str(t) for t in raw_tags]
    if isinstance(raw_tags, str):
        try:
            parsed = json.loads(raw_tags)
            if isinstance(parsed, list):
                return [str(t) for t in parsed]
        except json.JSONDecodeError:
            return [t.strip() for t in raw_tags.split(",") if t.strip()]
    return []


class PineconeHybridKnowledgeStore(BaseKnowledgeStore):
    """Pinecone Serverless Hybrid RAG store combining dense vector search + BM25 + RRF."""

    def __init__(
        self,
        embedder: BaseEmbedder,
        *,
        api_key: str | None = None,
        index_name: str = "aiops-runbooks",
        namespace: str = "knowledge-base",
        cloud: str = "aws",
        region: str = "us-east-1",
        dimension: int = 384,
        client: Any | None = None,
        index: Any | None = None,
    ) -> None:
        if index is None and client is None and not api_key:
            raise ValueError(
                "PINECONE_API_KEY is required to initialize PineconeHybridKnowledgeStore "
                "when neither a Pinecone client nor index is provided."
            )
        self.embedder = embedder
        self.api_key = api_key
        self.index_name = index_name
        self.namespace = namespace
        self.cloud = cloud
        self.region = region
        self.dimension = dimension
        self._client = client
        self._index = index

    def _index_exists(self, client: Any) -> bool:
        if hasattr(client, "has_index"):
            return bool(client.has_index(self.index_name))
        listed = client.list_indexes()
        if hasattr(listed, "names"):
            return self.index_name in listed.names()
        for item in listed:
            name = item.get("name") if isinstance(item, dict) else getattr(item, "name", item)
            if name == self.index_name:
                return True
        return False

    def _get_index(self) -> Any:
        if self._index is not None:
            return self._index

        if self._client is None:
            from pinecone import Pinecone

            self._client = Pinecone(api_key=self.api_key)

        if not self._index_exists(self._client):
            from pinecone import ServerlessSpec

            logger.info(
                "pinecone_creating_serverless_index",
                index_name=self.index_name,
                dimension=self.dimension,
                cloud=self.cloud,
                region=self.region,
            )
            self._client.create_index(
                name=self.index_name,
                dimension=self.dimension,
                metric="cosine",
                spec=ServerlessSpec(cloud=self.cloud, region=self.region),
            )

        self._index = self._client.Index(self.index_name)
        return self._index

    def index_directory(self, db: Session, kb_dir: Path) -> IndexSummary:
        """Incrementally sync Markdown runbooks/postmortems to Pinecone and Postgres metadata."""
        disk_chunks = load_knowledge_directory(kb_dir)
        disk_by_id: dict[str, ChunkDocument] = {c.chunk_id: c for c in disk_chunks}

        existing_rows = list(db.scalars(select(KnowledgeChunk)).all())
        existing_by_id = {row.chunk_id: row for row in existing_rows}

        to_insert: list[ChunkDocument] = []
        to_update: list[tuple[KnowledgeChunk, ChunkDocument]] = []
        skipped = 0

        for chunk_id, doc in disk_by_id.items():
            row = existing_by_id.get(chunk_id)
            if row is None:
                to_insert.append(doc)
            elif row.content_hash != doc.content_hash or row.source_path != doc.source_path:
                to_update.append((row, doc))
            else:
                skipped += 1

        deleted_rows = [
            row for chunk_id, row in existing_by_id.items() if chunk_id not in disk_by_id
        ]
        deleted_ids = [row.chunk_id for row in deleted_rows]

        # Embed only newly added or modified chunks
        changed_docs = list(to_insert) + [doc for _, doc in to_update]
        vectors = (
            self.embedder.embed_texts([c.content for c in changed_docs])
            if changed_docs
            else []
        )

        if changed_docs or deleted_ids:
            index = self._get_index()

            if changed_docs:
                upsert_records = [
                    {
                        "id": doc.chunk_id,
                        "values": vectors[idx],
                        "metadata": {
                            "doc_id": doc.doc_id,
                            "doc_type": doc.doc_type,
                            "title": doc.title,
                            "section_heading": doc.section_heading,
                            "service": doc.service,
                            "component": doc.component,
                            "severity": doc.severity,
                            "tags": list(doc.tags),
                            "source_path": doc.source_path,
                            "content_hash": doc.content_hash,
                            "content": doc.content,
                        },
                    }
                    for idx, doc in enumerate(changed_docs)
                ]
                for start in range(0, len(upsert_records), _UPSERT_BATCH_SIZE):
                    batch = upsert_records[start : start + _UPSERT_BATCH_SIZE]
                    index.upsert(vectors=batch, namespace=self.namespace)

            if deleted_ids:
                for start in range(0, len(deleted_ids), _DELETE_BATCH_SIZE):
                    batch_ids = deleted_ids[start : start + _DELETE_BATCH_SIZE]
                    index.delete(ids=batch_ids, namespace=self.namespace)

        # Mirror metadata & hashes in Postgres knowledge_chunks for fast incremental diffing
        vec_idx = 0
        for doc in to_insert:
            db.add(
                KnowledgeChunk(
                    chunk_id=doc.chunk_id,
                    doc_id=doc.doc_id,
                    doc_type=doc.doc_type,
                    title=doc.title,
                    section_heading=doc.section_heading,
                    service=doc.service,
                    component=doc.component,
                    severity=doc.severity,
                    tags_json=json.dumps(doc.tags),
                    content=doc.content,
                    content_hash=doc.content_hash,
                    embedding_json=json.dumps(vectors[vec_idx]),
                    source_path=doc.source_path,
                )
            )
            vec_idx += 1

        for row, doc in to_update:
            row.doc_id = doc.doc_id
            row.doc_type = doc.doc_type
            row.title = doc.title
            row.section_heading = doc.section_heading
            row.service = doc.service
            row.component = doc.component
            row.severity = doc.severity
            row.tags_json = json.dumps(doc.tags)
            row.content = doc.content
            row.content_hash = doc.content_hash
            row.embedding_json = json.dumps(vectors[vec_idx])
            row.source_path = doc.source_path
            vec_idx += 1

        for row in deleted_rows:
            db.delete(row)

        db.commit()
        return IndexSummary(
            indexed=len(to_insert),
            updated=len(to_update),
            skipped=skipped,
            deleted=len(deleted_rows),
            total_chunks=len(disk_by_id),
        )

    def hybrid_search(
        self,
        db: Session,
        query: str,
        top_k: int = 5,
        component: str | None = None,
        doc_type: str | None = None,
        service: str | None = None,
        rrf_k: int = 60,
    ) -> list[RetrievedChunk]:
        """Run Pinecone dense vector query + BM25 lexical reranking fused via RRF."""
        del db  # Queries Pinecone serverless directly using metadata filters

        metadata_filter: dict[str, Any] = {}
        if component:
            metadata_filter["component"] = {"$eq": component}
        if doc_type:
            metadata_filter["doc_type"] = {"$eq": doc_type}
        if service:
            metadata_filter["service"] = {"$eq": service}

        query_vec = self.embedder.embed_query(query)
        candidate_k = max(top_k * 4, 20)

        query_kwargs: dict[str, Any] = {
            "vector": query_vec,
            "top_k": candidate_k,
            "namespace": self.namespace,
            "include_metadata": True,
        }
        if metadata_filter:
            query_kwargs["filter"] = metadata_filter

        index = self._get_index()
        response = index.query(**query_kwargs)
        raw_matches = _match_field(response, "matches", []) or []
        if not raw_matches:
            return []

        candidates: list[dict[str, Any]] = []
        for match in raw_matches:
            chunk_id = str(_match_field(match, "id", ""))
            score = float(_match_field(match, "score", 0.0) or 0.0)
            metadata = _match_field(match, "metadata", {}) or {}
            candidates.append(
                {
                    "chunk_id": chunk_id,
                    "vector_score": score,
                    "metadata": dict(metadata),
                }
            )

        # 1. Dense scores from Pinecone cosine similarity
        vector_scores = np.asarray(
            [c["vector_score"] for c in candidates],
            dtype=np.float32,
        )

        # 2. Sparse BM25 lexical scoring over retrieved dense candidates
        tokenized_corpus = [
            tokenize_for_bm25(str(c["metadata"].get("content", ""))) for c in candidates
        ]
        query_tokens = tokenize_for_bm25(query)
        if query_tokens and any(tokenized_corpus):
            bm25 = BM25Okapi(tokenized_corpus)
            bm25_scores = np.asarray(bm25.get_scores(query_tokens), dtype=np.float32)
        else:
            bm25_scores = np.zeros(len(candidates), dtype=np.float32)

        # 3. Reciprocal Rank Fusion (RRF)
        vec_order = np.argsort(-vector_scores, kind="stable")
        bm25_order = np.argsort(-bm25_scores, kind="stable")

        vec_ranks = {int(idx): rank + 1 for rank, idx in enumerate(vec_order)}
        bm25_ranks = {int(idx): rank + 1 for rank, idx in enumerate(bm25_order)}

        scored_indices: list[tuple[int, float]] = []
        for idx in range(len(candidates)):
            rrf = (1.0 / (rrf_k + vec_ranks[idx])) + (1.0 / (rrf_k + bm25_ranks[idx]))
            scored_indices.append((idx, rrf))

        scored_indices.sort(
            key=lambda item: (item[1], float(vector_scores[item[0]])),
            reverse=True,
        )

        results: list[RetrievedChunk] = []
        for idx, rrf_score in scored_indices[:top_k]:
            cand = candidates[idx]
            meta = cand["metadata"]
            chunk_id = cand["chunk_id"]
            source_path = str(meta.get("source_path", ""))
            section_heading = str(meta.get("section_heading", ""))
            citation = f"[{chunk_id} | {source_path}#{section_heading}]"
            results.append(
                RetrievedChunk(
                    chunk_id=chunk_id,
                    doc_id=str(meta.get("doc_id", "")),
                    doc_type=str(meta.get("doc_type", "runbook")),
                    title=str(meta.get("title", "")),
                    section_heading=section_heading,
                    service=str(meta.get("service", "all")),
                    component=str(meta.get("component", "general")),
                    severity=str(meta.get("severity", "medium")),
                    tags=_normalize_tags(meta.get("tags", [])),
                    source_path=source_path,
                    citation=citation,
                    content=str(meta.get("content", "")),
                    rrf_score=round(float(rrf_score), 6),
                    vector_score=round(float(vector_scores[idx]), 4),
                    bm25_score=round(float(bm25_scores[idx]), 4),
                )
            )
        return results
