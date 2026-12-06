import json
import re
from abc import ABC, abstractmethod
from pathlib import Path

import numpy as np
from pydantic import BaseModel
from rank_bm25 import BM25Okapi
from sqlalchemy import select
from sqlalchemy.orm import Session

from aiops.models import KnowledgeChunk
from aiops.rag.chunker import ChunkDocument, load_knowledge_directory
from aiops.rag.embeddings import BaseEmbedder

LEXICAL_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+")


def tokenize_for_bm25(text: str) -> list[str]:
    return [tok.lower() for tok in LEXICAL_TOKEN_RE.findall(text)]


class IndexSummary(BaseModel):
    indexed: int
    updated: int
    skipped: int
    deleted: int
    total_chunks: int


class RetrievedChunk(BaseModel):
    chunk_id: str
    doc_id: str
    doc_type: str
    title: str
    section_heading: str
    service: str
    component: str
    severity: str
    tags: list[str]
    source_path: str
    citation: str
    content: str
    rrf_score: float
    vector_score: float
    bm25_score: float


class BaseKnowledgeStore(ABC):
    """Pluggable interface for Hybrid RAG knowledge base backends."""

    @abstractmethod
    def index_directory(self, db: Session, kb_dir: Path) -> IndexSummary:
        """Incrementally sync Markdown runbooks/postmortems into the vector store."""

    @abstractmethod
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
        """Run hybrid dense vector + BM25 search fused with Reciprocal Rank Fusion (RRF)."""


class HybridKnowledgeStore(BaseKnowledgeStore):
    """Postgres-backed Hybrid RAG store combining dense cosine similarity + BM25 + RRF."""

    def __init__(self, embedder: BaseEmbedder) -> None:
        self.embedder = embedder

    def index_directory(self, db: Session, kb_dir: Path) -> IndexSummary:
        """Incrementally sync Markdown runbooks/postmortems into Postgres."""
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

        # Embed only newly added or modified chunks
        texts_to_embed = [c.content for c in to_insert] + [c.content for _, c in to_update]
        vectors = self.embedder.embed_texts(texts_to_embed) if texts_to_embed else []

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

        deleted = 0
        for chunk_id, row in existing_by_id.items():
            if chunk_id not in disk_by_id:
                db.delete(row)
                deleted += 1

        db.commit()
        return IndexSummary(
            indexed=len(to_insert),
            updated=len(to_update),
            skipped=skipped,
            deleted=deleted,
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
        """Run hybrid dense vector + BM25 search fused with Reciprocal Rank Fusion (RRF)."""
        stmt = select(KnowledgeChunk)
        if component:
            stmt = stmt.where(KnowledgeChunk.component == component)
        if doc_type:
            stmt = stmt.where(KnowledgeChunk.doc_type == doc_type)
        if service:
            stmt = stmt.where(KnowledgeChunk.service == service)

        rows = list(db.scalars(stmt).all())
        if not rows:
            return []

        # 1. Dense cosine similarity
        query_vec = np.asarray(self.embedder.embed_query(query), dtype=np.float32)
        matrix = np.asarray(
            [json.loads(r.embedding_json) for r in rows],
            dtype=np.float32,
        )
        vector_scores = matrix @ query_vec

        # 2. Sparse BM25 lexical matching
        tokenized_corpus = [tokenize_for_bm25(r.content) for r in rows]
        bm25 = BM25Okapi(tokenized_corpus)
        query_tokens = tokenize_for_bm25(query)
        bm25_scores = (
            np.asarray(bm25.get_scores(query_tokens), dtype=np.float32)
            if query_tokens
            else np.zeros(len(rows), dtype=np.float32)
        )

        # 3. Reciprocal Rank Fusion (RRF)
        vec_order = np.argsort(-vector_scores)
        bm25_order = np.argsort(-bm25_scores)

        vec_ranks = {int(idx): rank + 1 for rank, idx in enumerate(vec_order)}
        bm25_ranks = {int(idx): rank + 1 for rank, idx in enumerate(bm25_order)}

        scored_indices: list[tuple[int, float]] = []
        for idx in range(len(rows)):
            rrf = (1.0 / (rrf_k + vec_ranks[idx])) + (1.0 / (rrf_k + bm25_ranks[idx]))
            scored_indices.append((idx, rrf))

        scored_indices.sort(key=lambda item: item[1], reverse=True)

        results: list[RetrievedChunk] = []
        for idx, rrf_score in scored_indices[:top_k]:
            row = rows[idx]
            citation = f"[{row.chunk_id} | {row.source_path}#{row.section_heading}]"
            results.append(
                RetrievedChunk(
                    chunk_id=row.chunk_id,
                    doc_id=row.doc_id,
                    doc_type=row.doc_type,
                    title=row.title,
                    section_heading=row.section_heading,
                    service=row.service,
                    component=row.component,
                    severity=row.severity,
                    tags=json.loads(row.tags_json),
                    source_path=row.source_path,
                    citation=citation,
                    content=row.content,
                    rrf_score=round(float(rrf_score), 6),
                    vector_score=round(float(vector_scores[idx]), 4),
                    bm25_score=round(float(bm25_scores[idx]), 4),
                )
            )
        return results
