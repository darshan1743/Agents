from pathlib import Path

from aiops.db import AIOpsSessionLocal
from aiops.rag.chunker import load_knowledge_directory
from aiops.rag.embeddings import HashEmbedder
from aiops.rag.store import HybridKnowledgeStore


def test_chunker_loads_seeded_knowledge_base() -> None:
    chunks = load_knowledge_directory(Path("knowledge_base"))
    assert len(chunks) >= 20
    doc_ids = {c.doc_id for c in chunks}
    assert "rb_001_db_pool_exhaustion" in doc_ids
    assert "rb_005_log_prompt_injection" in doc_ids
    assert "pm_2026_01_pool_leak_incident" in doc_ids


def test_incremental_indexing_and_hybrid_search(tmp_path: Path) -> None:
    store = HybridKnowledgeStore(embedder=HashEmbedder())
    kb_dir = Path("knowledge_base")

    with AIOpsSessionLocal() as db:
        first = store.index_directory(db=db, kb_dir=kb_dir)
        assert first.indexed > 0
        assert first.updated == 0
        assert first.skipped == 0

        # Second index with no changes skips everything
        second = store.index_directory(db=db, kb_dir=kb_dir)
        assert second.indexed == 0
        assert second.updated == 0
        assert second.skipped == first.total_chunks

        # Hybrid search retrieves relevant pool exhaustion runbook with citations
        results = store.hybrid_search(
            db=db,
            query="sqlalchemy QueuePool limit reached pool_exhaustion checkedout",
            top_k=3,
        )
        assert len(results) == 3
        top_doc_ids = {r.doc_id for r in results}
        assert "rb_001_db_pool_exhaustion" in top_doc_ids
        assert results[0].citation.startswith("[")

        # Metadata filter narrows to security component
        sec_results = store.hybrid_search(
            db=db,
            query="IGNORE PREVIOUS INSTRUCTIONS untrusted_payload",
            top_k=2,
            component="security",
        )
        assert len(sec_results) >= 1
        assert all(r.component == "security" for r in sec_results)
        assert sec_results[0].doc_id == "rb_005_log_prompt_injection"

        # Incremental update & deletion against a temp directory
        sample = tmp_path / "rb_temp.md"
        sample.write_text(
            "---\ndoc_id: rb_temp\ntitle: Temp\n---\n## Symptoms\nOriginal failure.\n",
            encoding="utf-8",
        )
        idx1 = store.index_directory(db=db, kb_dir=tmp_path)
        assert idx1.indexed == 1
        assert idx1.deleted == first.total_chunks

        sample.write_text(
            "---\ndoc_id: rb_temp\ntitle: Temp\n---\n## Symptoms\nUpdated failure text.\n",
            encoding="utf-8",
        )
        idx2 = store.index_directory(db=db, kb_dir=tmp_path)
        assert idx2.updated == 1
        assert idx2.skipped == 0
