from fastapi.testclient import TestClient


def test_aiops_health_and_rag_endpoints(aiops_client: TestClient) -> None:
    health = aiops_client.get("/healthz")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["rag_backend"] == "postgres"

    # Lifespan auto-indexed seeded runbooks; explicit reindex should skip unchanged
    reindex = aiops_client.post("/api/v1/rag/index")
    assert reindex.status_code == 200
    body = reindex.json()
    assert body["total_chunks"] >= 20
    assert body["skipped"] == body["total_chunks"]

    search = aiops_client.post(
        "/api/v1/rag/search",
        json={"query": "KeyError pricing_tier 500 error spike", "top_k": 3},
    )
    assert search.status_code == 200
    hits = search.json()
    assert len(hits) == 3
    assert any(h["doc_id"] == "rb_002_error_spike_regression" for h in hits)


def test_aiops_incidents_and_llm_status(aiops_client: TestClient) -> None:
    inc = aiops_client.get("/api/v1/incidents")
    assert inc.status_code == 200
    assert inc.json() == []

    missing = aiops_client.get("/api/v1/incidents/999")
    assert missing.status_code == 404

    llm = aiops_client.get("/api/v1/llm/status")
    assert llm.status_code == 200
    data = llm.json()
    assert data["primary_model"] == "deepseek/deepseek-chat"
    assert data["fallback_model"] == "gemini/gemini-2.5-flash"
    assert data["total_calls"] == 0
