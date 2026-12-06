"""Tests for Incident Lab faults, traffic generator, UI, detector, runbooks, and guardrails."""

import json
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from aiops.agents.schemas import (
    InvestigationReport,
    RemediationRecommendation,
    RootCauseAnalysis,
    TriageClassification,
)
from aiops.config import AIOpsSettings
from aiops.db import AIOpsSessionLocal
from aiops.guardrails.policy import PolicyEngine
from aiops.rag.chunker import load_knowledge_directory
from aiops.rag.embeddings import HashEmbedder
from aiops.rag.store import HybridKnowledgeStore
from aiops.remediation.verifier import PostCheckVerifier
from aiops.watcher.detector import evaluate_signals
from aiops.watcher.parsers import parse_prometheus_metrics, read_recent_log_signals
from app.chaos_state import chaos_manager


def _sample_order() -> dict[str, object]:
    return {
        "customer_email": "lab@example.com",
        "item_name": "Chaos Lab Widget",
        "quantity": 1,
        "unit_price_cents": 2500,
    }


def test_cpu_spike_trigger_observe_and_reset(client: TestClient) -> None:
    trig = client.post(
        "/chaos/trigger",
        json={"fault_type": "cpu_spike", "duration_seconds": 2, "threads": 1},
    )
    assert trig.status_code == 200
    assert trig.json()["fault_type"] == "cpu_spike"

    state = client.get("/chaos/state").json()
    assert "cpu_spike" in state["active_faults"]
    assert state["cpu_burn_threads"] >= 1

    metrics_text = client.get("/metrics").text
    assert 'app_active_chaos_faults{fault_type="cpu_spike"} 1.0' in metrics_text

    reset = client.post("/chaos/reset")
    assert reset.status_code == 200
    assert "cpu_spike" in reset.json()["cleared_faults"]

    after = client.get("/chaos/state").json()
    assert after["active_faults"] == {}
    assert after["cpu_burn_threads"] == 0


def test_dependency_timeout_returns_504_and_resets(client: TestClient) -> None:
    trig = client.post(
        "/chaos/trigger",
        json={
            "fault_type": "dependency_timeout",
            "timeout_ms": 20,
            "rate": 1.0,
            "dependency": "payment-gateway",
        },
    )
    assert trig.status_code == 200

    resp = client.post("/api/v1/orders", json=_sample_order())
    assert resp.status_code == 504
    body = resp.json()
    assert body["error_type"] == "DownstreamTimeoutError"
    assert body["dependency"] == "payment-gateway"

    metrics_text = client.get("/metrics").text
    assert 'app_active_chaos_faults{fault_type="dependency_timeout"} 1.0' in metrics_text
    assert 'app_downstream_timeouts_total{dependency="payment-gateway"}' in metrics_text

    client.post("/chaos/reset")
    ok = client.post("/api/v1/orders", json=_sample_order())
    assert ok.status_code == 201


def test_slow_db_adds_latency_and_resets(client: TestClient) -> None:
    trig = client.post(
        "/chaos/trigger",
        json={"fault_type": "slow_db", "latency_ms": 60},
    )
    assert trig.status_code == 200

    start = time.perf_counter()
    resp = client.get("/api/v1/orders")
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    assert resp.status_code == 200
    assert elapsed_ms >= 50.0

    metrics_text = client.get("/metrics").text
    assert 'app_active_chaos_faults{fault_type="slow_db"} 1.0' in metrics_text

    client.post("/chaos/reset")
    assert client.get("/chaos/state").json()["active_faults"] == {}


def test_disk_fill_writes_bounded_junk_and_reset_deletes(
    client: TestClient, tmp_path: Path
) -> None:
    original_dir = chaos_manager.disk_dir
    chaos_manager.disk_dir = tmp_path / "chaos_disk"
    try:
        trig = client.post(
            "/chaos/trigger",
            json={"fault_type": "disk_fill", "fill_mb": 1},
        )
        assert trig.status_code == 200
        details = trig.json()["details"]
        assert details["written_mb"] == 1
        assert details["total_mb"] >= 1.0
        assert any(chaos_manager.disk_dir.glob("*.bin"))

        metrics_text = client.get("/metrics").text
        assert 'app_active_chaos_faults{fault_type="disk_fill"} 1.0' in metrics_text
        parsed = parse_prometheus_metrics(metrics_text)
        assert parsed["chaos_disk_bytes"] >= 1024 * 1024

        reset = client.post("/chaos/reset")
        assert reset.status_code == 200
        assert reset.json()["freed_disk_mb"] >= 1.0
        assert not chaos_manager.disk_dir.exists()

        parsed_after = parse_prometheus_metrics(client.get("/metrics").text)
        assert parsed_after["chaos_disk_bytes"] == 0
    finally:
        chaos_manager.disk_dir = original_dir


def test_rate_limit_storm_returns_429_with_retry_after(client: TestClient) -> None:
    trig = client.post(
        "/chaos/trigger",
        json={"fault_type": "rate_limit_storm", "rate": 1.0, "retry_after_seconds": 7},
    )
    assert trig.status_code == 200

    resp = client.get("/api/v1/orders")
    assert resp.status_code == 429
    assert resp.headers.get("Retry-After") == "7"
    assert resp.json()["error_type"] == "RateLimitedError"

    metrics_text = client.get("/metrics").text
    assert 'app_active_chaos_faults{fault_type="rate_limit_storm"} 1.0' in metrics_text
    assert 'app_rate_limited_total{reason="rate_limit_storm"}' in metrics_text

    client.post("/chaos/reset")
    assert client.get("/api/v1/orders").status_code == 200


def test_bad_deploy_config_partial_outage_breaks_post_only(client: TestClient) -> None:
    trig = client.post(
        "/chaos/trigger",
        json={"fault_type": "bad_deploy_config", "rate": 1.0},
    )
    assert trig.status_code == 200

    # GET remains healthy while POST /api/v1/orders fails with KeyError -> HTTP 500
    get_resp = client.get("/api/v1/orders")
    assert get_resp.status_code == 200

    post_resp = client.post("/api/v1/orders", json=_sample_order())
    assert post_resp.status_code == 500
    assert post_resp.json()["error_type"] == "KeyError"

    metrics_text = client.get("/metrics").text
    assert 'app_active_chaos_faults{fault_type="bad_deploy_config"} 1.0' in metrics_text

    client.post("/chaos/reset")
    assert client.post("/api/v1/orders", json=_sample_order()).status_code == 201


def test_traffic_generator_inprocess_asgi_and_bounds(client: TestClient) -> None:
    # Default path /api/v1/orders with POST (concurrency=1 for in-memory SQLite StaticPool)
    resp = client.post(
        "/chaos/traffic",
        json={"requests": 10, "concurrency": 1, "path": "/api/v1/orders", "method": "POST"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["requested"] == 10
    assert data["completed"] == 10
    assert data["status_counts"].get("201") == 10
    assert data["p95_ms"] >= 0.0

    # With rate_limit_storm active, traffic reports 429 counts
    client.post(
        "/chaos/trigger",
        json={"fault_type": "rate_limit_storm", "rate": 1.0, "retry_after_seconds": 3},
    )
    resp_429 = client.post(
        "/chaos/traffic",
        json={"requests": 6, "concurrency": 2, "path": "/api/v1/orders", "method": "GET"},
    )
    assert resp_429.status_code == 200
    assert resp_429.json()["status_counts"].get("429") == 6

    # Rejects requests > 200
    too_many = client.post("/chaos/traffic", json={"requests": 250})
    assert too_many.status_code == 422


def test_incident_lab_ui_and_aiops_console_link(
    client: TestClient, aiops_client: TestClient
) -> None:
    resp = client.get("/lab")
    assert resp.status_code == 200
    html = resp.text
    assert "Incident Lab" in html
    assert "Scenario Presets" in html
    assert "Generate Synthetic Traffic" in html
    assert "Reset All Faults" in html
    assert "http://127.0.0.1:8001/" in html
    for fault in (
        "cpu_spike",
        "dependency_timeout",
        "slow_db",
        "disk_fill",
        "rate_limit_storm",
        "bad_deploy_config",
    ):
        assert fault in html

    aiops_html = aiops_client.get("/").text
    assert "http://127.0.0.1:8000/lab" in aiops_html
    assert "Incident Lab" in aiops_html


def test_new_watcher_parsers_and_detector_rules(tmp_path: Path) -> None:
    prom_sample = """
app_http_requests_total{method="POST",path="/api/v1/orders",status_code="504"} 4.0
app_http_requests_total{method="GET",path="/api/v1/orders",status_code="429"} 6.0
app_downstream_timeouts_total{dependency="payment-gateway"} 4.0
app_rate_limited_total{reason="rate_limit_storm"} 6.0
app_chaos_disk_bytes 33554432.0
app_disk_free_ratio 0.55
app_process_cpu_busy 1.42
app_chaos_cpu_burn_threads 2.0
app_active_chaos_faults{fault_type="cpu_spike"} 1.0
app_active_chaos_faults{fault_type="bad_deploy_config"} 1.0
"""
    parsed = parse_prometheus_metrics(prom_sample)
    assert parsed["http_504_total"] == 4
    assert parsed["http_429_total"] == 6
    assert parsed["downstream_timeouts_total"] == 4
    assert parsed["rate_limited_total"] == 6
    assert parsed["chaos_disk_bytes"] == 33_554_432
    assert parsed["process_cpu_busy"] == 1.42
    assert parsed["chaos_cpu_burn_threads"] == 2

    log_file = tmp_path / "app.jsonl"
    log_entries = [
        {
            "level": "error",
            "event": "downstream_timeout",
            "dependency": "payment-gateway",
            "error_type": "DownstreamTimeoutError",
            "status_code": 504,
        },
        {
            "level": "warning",
            "event": "request_rate_limited",
            "status_code": 429,
        },
        {
            "level": "warning",
            "event": "bad_deploy_config_lookup_failed",
            "method": "POST",
            "path": "/api/v1/orders",
            "config_key": "PRICING_V2_ENDPOINT",
        },
    ]
    log_file.write_text("\n".join(json.dumps(e) for e in log_entries) + "\n", encoding="utf-8")
    log_signals = read_recent_log_signals(log_file)
    assert len(log_signals["timeout_events"]) == 1
    assert log_signals["rate_limited_count"] == 1
    assert len(log_signals["bad_deploy_events"]) == 1

    alerts = evaluate_signals(
        service="aiops-target-service",
        readyz_ok=True,
        readyz_payload={
            "database": "connected",
            "pool": {"size": 5, "overflow": 5, "checkedout": 0},
            "active_faults": ["cpu_spike", "bad_deploy_config"],
        },
        readyz_error=None,
        metrics=parsed,
        log_signals=log_signals,
    )
    alert_types = {a.alert_type for a in alerts}
    assert {
        "high_cpu",
        "downstream_timeout",
        "rate_limit_storm",
        "disk_pressure",
        "partial_outage_bad_deploy",
    }.issubset(alert_types)


def test_new_runbooks_index_and_search() -> None:
    chunks = load_knowledge_directory(Path("knowledge_base"))
    doc_ids = {c.doc_id for c in chunks}
    expected = {
        "rb_006_cpu_spike",
        "rb_007_dependency_timeout",
        "rb_008_slow_db",
        "rb_009_disk_fill",
        "rb_010_rate_limit_storm",
        "rb_011_bad_deploy_config",
    }
    assert expected.issubset(doc_ids)

    store = HybridKnowledgeStore(embedder=HashEmbedder())
    with AIOpsSessionLocal() as db:
        idx = store.index_directory(db=db, kb_dir=Path("knowledge_base"))
        assert idx.total_chunks >= len(chunks)

        res_timeout = store.hybrid_search(
            db=db,
            query="DownstreamTimeoutError payment-gateway HTTP 504 dependency_timeout",
            top_k=3,
        )
        assert "rb_007_dependency_timeout" in {r.doc_id for r in res_timeout}

        res_deploy = store.hybrid_search(
            db=db,
            query="bad_deploy_config PRICING_V2_ENDPOINT KeyError POST /api/v1/orders",
            top_k=3,
        )
        assert "rb_011_bad_deploy_config" in {r.doc_id for r in res_deploy}


@pytest.mark.parametrize(
    "fault_type",
    [
        "cpu_spike",
        "dependency_timeout",
        "slow_db",
        "disk_fill",
        "rate_limit_storm",
        "bad_deploy_config",
    ],
)
def test_policy_engine_allows_reset_for_all_new_faults(fault_type: str) -> None:
    engine = PolicyEngine(settings=AIOpsSettings(auto_remediate_min_confidence=0.75))
    report = InvestigationReport(
        incident_id=101,
        triage=TriageClassification(
            severity="high",
            category="reliability",
            suspected_component="api",
            needs_security_escalation=False,
            rag_queries=[fault_type],
            rationale=f"Active {fault_type} detected in telemetry",
        ),
        rca=RootCauseAnalysis(
            root_cause_summary=f"Chaos fault '{fault_type}' is active on target service.",
            confidence=0.92,
            evidence_points=[f"active_faults contains {fault_type}"],
            runbook_citations=["[rb_006_cpu_spike:Safe Remediation]"],
        ),
        remediation=RemediationRecommendation(
            action_name="reset_chaos_fault",
            recommended_tier="tier1_safe_autofix",
            target_action="POST /chaos/reset",
            blast_radius="low",
            rationale="Clear active chaos fault safely.",
            rollback_plan="No rollback needed; fault is synthetic.",
        ),
        evidence={"active_faults": [fault_type]},
    )
    decision = engine.evaluate(report)
    assert decision.allowed is True
    assert decision.requires_approval is False
    assert decision.resolved_action == "reset_chaos_fault"
    assert decision.resolved_tier == "tier1_safe_autofix"


def test_post_check_verifier_confirms_active_faults_cleared(client: TestClient) -> None:
    client.post("/chaos/trigger", json={"fault_type": "bad_deploy_config", "rate": 1.0})

    verifier = PostCheckVerifier(
        settings=AIOpsSettings(target_app_url="http://testserver", post_check_wait_seconds=0.0)
    )
    # Use a sync httpx.Client wired to the FastAPI ASGI app via TestClient
    # Before reset, verifier must fail because active_faults is non-empty
    transport = httpx.MockTransport(
        lambda req: httpx.Response(
            status_code=client.get(req.url.path).status_code,
            content=client.get(req.url.path).content,
            headers=dict(client.get(req.url.path).headers),
        )
    )
    with httpx.Client(transport=transport) as http_client:
        before = verifier.verify("reset_chaos_fault", http_client=http_client)
        assert before.verified_healthy is False
        assert "bad_deploy_config" in before.checks["active_faults"]

        client.post("/chaos/reset")

        after = verifier.verify("reset_chaos_fault", http_client=http_client)
        assert after.verified_healthy is True
        assert after.checks["active_faults"] == []
