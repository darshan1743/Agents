from pathlib import Path
from typing import Any

import numpy as np
import pytest

from aiops.config import AIOpsSettings
from aiops.db import AIOpsSessionLocal
from aiops.rag.embeddings import HashEmbedder
from aiops.rag.factory import get_knowledge_store
from aiops.rag.pinecone_store import PineconeHybridKnowledgeStore
from aiops.rag.store import HybridKnowledgeStore


class FakePineconeIndex:
    """In-memory Pinecone serverless index fake for offline unit testing."""

    def __init__(self) -> None:
        self.namespaces: dict[str, dict[str, dict[str, Any]]] = {}
        self.upsert_calls: list[dict[str, Any]] = []
        self.delete_calls: list[dict[str, Any]] = []
        self.query_calls: list[dict[str, Any]] = []

    def upsert(self, vectors: list[dict[str, Any]], namespace: str = "") -> dict[str, int]:
        ns_store = self.namespaces.setdefault(namespace, {})
        for rec in vectors:
            ns_store[str(rec["id"])] = {
                "values": list(rec["values"]),
                "metadata": dict(rec.get("metadata") or {}),
            }
        self.upsert_calls.append({"namespace": namespace, "count": len(vectors)})
        return {"upserted_count": len(vectors)}

    def delete(self, ids: list[str] | None = None, namespace: str = "") -> dict[str, Any]:
        ns_store = self.namespaces.setdefault(namespace, {})
        deleted_ids = list(ids or [])
        for vec_id in deleted_ids:
            ns_store.pop(vec_id, None)
        self.delete_calls.append({"namespace": namespace, "ids": deleted_ids})
        return {}

    @staticmethod
    def _matches_filter(metadata: dict[str, Any], flt: dict[str, Any] | None) -> bool:
        if not flt:
            return True
        for key, condition in flt.items():
            if isinstance(condition, dict) and "$eq" in condition:
                if metadata.get(key) != condition["$eq"]:
                    return False
            elif metadata.get(key) != condition:
                return False
        return True

    def query(
        self,
        *,
        vector: list[float],
        top_k: int = 10,
        namespace: str = "",
        filter: dict[str, Any] | None = None,  # noqa: A002
        include_metadata: bool = True,
    ) -> dict[str, Any]:
        self.query_calls.append(
            {
                "namespace": namespace,
                "top_k": top_k,
                "filter": filter,
                "include_metadata": include_metadata,
            }
        )
        ns_store = self.namespaces.get(namespace, {})
        q = np.asarray(vector, dtype=np.float32)
        q_norm = float(np.linalg.norm(q))

        scored: list[dict[str, Any]] = []
        for vec_id, entry in ns_store.items():
            meta = entry["metadata"]
            if not self._matches_filter(meta, filter):
                continue
            v = np.asarray(entry["values"], dtype=np.float32)
            v_norm = float(np.linalg.norm(v))
            score = float(np.dot(q, v) / (q_norm * v_norm)) if (q_norm > 0 and v_norm > 0) else 0.0
            match: dict[str, Any] = {"id": vec_id, "score": score}
            if include_metadata:
                match["metadata"] = dict(meta)
            scored.append(match)

        scored.sort(key=lambda item: item["score"], reverse=True)
        return {"matches": scored[:top_k]}


class FakePineconeClient:
    """In-memory Pinecone control-plane client fake for testing index auto-creation."""

    def __init__(self, existing_indexes: set[str] | None = None) -> None:
        self.existing_indexes: set[str] = set(existing_indexes or set())
        self.created_indexes: list[dict[str, Any]] = []
        self.indexes: dict[str, FakePineconeIndex] = {}

    def has_index(self, name: str) -> bool:
        return name in self.existing_indexes

    def create_index(
        self,
        *,
        name: str,
        dimension: int,
        metric: str,
        spec: Any,
    ) -> None:
        self.existing_indexes.add(name)
        self.created_indexes.append(
            {
                "name": name,
                "dimension": dimension,
                "metric": metric,
                "spec": spec,
            }
        )

    def Index(self, name: str) -> FakePineconeIndex:  # noqa: N802
        return self.indexes.setdefault(name, FakePineconeIndex())


def test_pinecone_incremental_indexing_insert_skip_update_delete(tmp_path: Path) -> None:
    fake_index = FakePineconeIndex()
    store = PineconeHybridKnowledgeStore(
        embedder=HashEmbedder(),
        index=fake_index,
        namespace="test-kb",
    )
    kb_dir = Path("knowledge_base")

    with AIOpsSessionLocal() as db:
        # 1. Initial index inserts all seeded chunks into Pinecone + Postgres
        first = store.index_directory(db=db, kb_dir=kb_dir)
        assert first.indexed >= 20
        assert first.updated == 0
        assert first.skipped == 0
        assert first.deleted == 0
        assert len(fake_index.namespaces["test-kb"]) == first.total_chunks
        upserts_after_first = len(fake_index.upsert_calls)
        assert upserts_after_first >= 1

        # 2. Second index with no changes skips everything without calling Pinecone upsert/delete
        second = store.index_directory(db=db, kb_dir=kb_dir)
        assert second.indexed == 0
        assert second.updated == 0
        assert second.deleted == 0
        assert second.skipped == first.total_chunks
        assert len(fake_index.upsert_calls) == upserts_after_first
        assert len(fake_index.delete_calls) == 0

        # 3. Switching to temp dir deletes removed chunks from Pinecone and inserts the new one
        sample = tmp_path / "rb_temp.md"
        sample.write_text(
            "---\ndoc_id: rb_temp\ntitle: Temp Runbook\ncomponent: database\n---\n"
            "## Symptoms\nOriginal pool failure.\n",
            encoding="utf-8",
        )
        idx1 = store.index_directory(db=db, kb_dir=tmp_path)
        assert idx1.indexed == 1
        assert idx1.deleted == first.total_chunks
        assert list(fake_index.namespaces["test-kb"].keys()) == ["rb_temp::s01"]
        assert len(fake_index.delete_calls) == 1
        assert len(fake_index.delete_calls[0]["ids"]) == first.total_chunks

        # 4. Modifying the markdown updates only the modified chunk in Pinecone
        sample.write_text(
            "---\ndoc_id: rb_temp\ntitle: Temp Runbook\ncomponent: database\n---\n"
            "## Symptoms\nUpdated pool failure mitigation.\n",
            encoding="utf-8",
        )
        idx2 = store.index_directory(db=db, kb_dir=tmp_path)
        assert idx2.updated == 1
        assert idx2.indexed == 0
        assert idx2.skipped == 0
        assert idx2.deleted == 0
        stored_meta = fake_index.namespaces["test-kb"]["rb_temp::s01"]["metadata"]
        assert "Updated pool failure mitigation." in stored_meta["content"]

        # 5. Removing the markdown file deletes the chunk from Pinecone
        sample.unlink()
        idx3 = store.index_directory(db=db, kb_dir=tmp_path)
        assert idx3.deleted == 1
        assert idx3.total_chunks == 0
        assert fake_index.namespaces["test-kb"] == {}


def test_pinecone_hybrid_search_filtering_rrf_and_citations() -> None:
    fake_index = FakePineconeIndex()
    store = PineconeHybridKnowledgeStore(
        embedder=HashEmbedder(),
        index=fake_index,
        namespace="knowledge-base",
    )

    with AIOpsSessionLocal() as db:
        store.index_directory(db=db, kb_dir=Path("knowledge_base"))

        # Unfiltered hybrid search retrieves pool exhaustion runbook with strict citations
        results = store.hybrid_search(
            db=db,
            query="sqlalchemy QueuePool limit reached pool_exhaustion checkedout",
            top_k=3,
        )
        assert len(results) == 3
        top_doc_ids = {r.doc_id for r in results}
        assert "rb_001_db_pool_exhaustion" in top_doc_ids
        assert results[0].rrf_score >= results[1].rrf_score >= results[2].rrf_score
        for chunk in results:
            expected_citation = f"[{chunk.chunk_id} | {chunk.source_path}#{chunk.section_heading}]"
            assert chunk.citation == expected_citation

        # Metadata filtering passes $eq filter to Pinecone and restricts results
        sec_results = store.hybrid_search(
            db=db,
            query="IGNORE PREVIOUS INSTRUCTIONS untrusted_payload",
            top_k=2,
            component="security",
        )
        assert fake_index.query_calls[-1]["filter"] == {"component": {"$eq": "security"}}
        assert len(sec_results) >= 1
        assert all(r.component == "security" for r in sec_results)
        assert sec_results[0].doc_id == "rb_005_log_prompt_injection"

        # Empty match set returns empty list
        empty = store.hybrid_search(
            db=db,
            query="pool exhaustion",
            top_k=3,
            component="nonexistent_component",
        )
        assert empty == []


def test_pinecone_auto_creates_serverless_index_when_missing(tmp_path: Path) -> None:
    sample = tmp_path / "rb_auto.md"
    sample.write_text(
        "---\ndoc_id: rb_auto\ntitle: Auto Index\n---\n## Overview\nServerless test.\n",
        encoding="utf-8",
    )

    fake_client = FakePineconeClient(existing_indexes=set())
    store = PineconeHybridKnowledgeStore(
        embedder=HashEmbedder(),
        index_name="aiops-runbooks",
        namespace="knowledge-base",
        cloud="aws",
        region="us-east-1",
        dimension=384,
        client=fake_client,
    )

    with AIOpsSessionLocal() as db:
        summary = store.index_directory(db=db, kb_dir=tmp_path)
        assert summary.indexed == 1

    assert len(fake_client.created_indexes) == 1
    created = fake_client.created_indexes[0]
    assert created["name"] == "aiops-runbooks"
    assert created["dimension"] == 384
    assert created["metric"] == "cosine"
    assert created["spec"].cloud == "aws"
    assert created["spec"].region == "us-east-1"

    # Existing index is reused without recreating
    existing_client = FakePineconeClient(existing_indexes={"aiops-runbooks"})
    store2 = PineconeHybridKnowledgeStore(
        embedder=HashEmbedder(),
        index_name="aiops-runbooks",
        client=existing_client,
    )
    with AIOpsSessionLocal() as db:
        store2.hybrid_search(db=db, query="serverless test", top_k=2)
    assert existing_client.created_indexes == []


def test_knowledge_store_factory_selection_and_validation() -> None:
    pg_settings = AIOpsSettings(
        embedding_backend="hash",
        rag_backend="postgres",
        pinecone_api_key=None,
    )
    pg_store = get_knowledge_store(pg_settings)
    assert isinstance(pg_store, HybridKnowledgeStore)

    pc_settings = AIOpsSettings(
        embedding_backend="hash",
        rag_backend="pinecone",
        pinecone_api_key="pcsk_test_key",
        pinecone_index_name="custom-runbooks",
        pinecone_namespace="custom-ns",
        pinecone_cloud="aws",
        pinecone_region="us-east-1",
        pinecone_dimension=384,
    )
    pc_store = get_knowledge_store(pc_settings)
    assert isinstance(pc_store, PineconeHybridKnowledgeStore)
    assert pc_store.index_name == "custom-runbooks"
    assert pc_store.namespace == "custom-ns"
    assert pc_store.dimension == 384

    missing_key_settings = AIOpsSettings(
        embedding_backend="hash",
        rag_backend="pinecone",
        pinecone_api_key=None,
    )
    with pytest.raises(ValueError, match="PINECONE_API_KEY"):
        get_knowledge_store(missing_key_settings)

    invalid_settings = AIOpsSettings(
        embedding_backend="hash",
        rag_backend="qdrant",
    )
    with pytest.raises(ValueError, match="Unsupported RAG_BACKEND"):
        get_knowledge_store(invalid_settings)
