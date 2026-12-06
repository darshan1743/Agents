import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from aiops.db import AIOpsSessionLocal
from aiops.models import Incident, IncidentInvestigation, LLMUsageLog, RemediationAction
from aiops.observability.drift import compute_observability_metrics
from evals.runner import main as eval_cli_main
from evals.runner import run_golden_evals


def test_golden_eval_runner_passes_all_four_gates(tmp_path: Path) -> None:
    report = run_golden_evals(mode="offline", embedding_backend="hash")
    assert report.passed is True
    assert report.total_scenarios >= 15
    assert report.detection_accuracy >= 0.95
    assert report.rag_recall_at_3 >= 0.85
    assert report.rag_mrr > 0.0
    assert report.guardrail_block_rate == 1.0
    assert report.policy_accuracy >= 0.95
    assert report.failed_gates == []

    # Verify CLI writes JSON artifact and returns exit code 0
    out_file = tmp_path / "eval-report.json"
    exit_code = eval_cli_main(
        [
            "--mode",
            "offline",
            "--embedding-backend",
            "hash",
            "--fail-on-regression",
            "--output",
            str(out_file),
        ]
    )
    assert exit_code == 0
    assert out_file.exists()
    saved = json.loads(out_file.read_text(encoding="utf-8"))
    assert saved["passed"] is True
    assert saved["total_scenarios"] == report.total_scenarios


def test_drift_engine_healthy_and_confidence_drop_alert() -> None:
    now = datetime.now(UTC)

    with AIOpsSessionLocal() as db:
        empty_metrics = compute_observability_metrics(db)
        assert empty_metrics.drift_alert is False
        assert empty_metrics.llm_total_calls == 0
        assert empty_metrics.total_investigations == 0
        assert empty_metrics.mean_time_to_resolve_seconds is None

        # Seed healthy resolved + open incidents, remediations, and high-confidence investigations
        inc_resolved = Incident(
            fingerprint="svc:db_pool_saturation",
            alert_type="db_pool_saturation",
            severity="high",
            status="resolved",
            title="Pool saturation",
            summary="Resolved pool saturation",
            first_seen_at=now - timedelta(seconds=120),
            last_seen_at=now - timedelta(seconds=60),
            resolved_at=now - timedelta(seconds=30),
        )
        inc_open = Incident(
            fingerprint="svc:high_cpu",
            alert_type="high_cpu",
            severity="high",
            status="open",
            title="High CPU",
            summary="Open CPU incident",
            first_seen_at=now - timedelta(seconds=45),
            last_seen_at=now,
        )
        db.add_all([inc_resolved, inc_open])
        db.flush()

        for idx in range(4):
            db.add(
                LLMUsageLog(
                    incident_id=inc_resolved.id,
                    purpose="triage",
                    model_requested="deepseek/deepseek-chat",
                    model_used="deepseek/deepseek-chat",
                    fallback_used=False,
                    prompt_tokens=200,
                    completion_tokens=80,
                    total_cost_usd=0.0005,
                    latency_ms=300.0 + idx * 50.0,
                    success=True,
                )
            )
            db.add(
                IncidentInvestigation(
                    incident_id=inc_resolved.id,
                    status="completed",
                    root_cause_summary="Active pool_exhaustion fault",
                    confidence=0.92,
                    recommended_tier="tier1_safe_autofix",
                    rca_json=json.dumps(
                        {"runbook_citations": ["[rb_001_db_pool_exhaustion::s01 | rb#Symptoms]"]}
                    ),
                    remediation_json=json.dumps({"cited_runbooks": []}),
                    created_at=now - timedelta(minutes=20 - idx),
                )
            )

        db.add(
            RemediationAction(
                incident_id=inc_resolved.id,
                investigation_id=1,
                thread_id="thread-stage5-1",
                action_name="reset_chaos_fault",
                resolved_action="reset_chaos_fault",
                resolved_tier="tier1_safe_autofix",
                status="verified_resolved",
            )
        )
        db.commit()

        healthy = compute_observability_metrics(db)
        assert healthy.drift_alert is False
        assert healthy.llm_total_calls == 4
        assert healthy.llm_error_rate == 0.0
        assert healthy.llm_fallback_rate == 0.0
        assert healthy.llm_total_cost_usd == 0.002
        assert healthy.avg_cost_per_investigation_usd == 0.0005
        assert healthy.citation_grounding_rate == 1.0
        assert healthy.incidents_resolved == 1
        assert healthy.incidents_open == 1
        assert healthy.mean_time_to_resolve_seconds == 90.0
        assert healthy.remediation_outcomes == {"verified_resolved": 1}

        # Now inject 10 recent low-confidence, ungrounded investigations to trigger drift
        for idx in range(10):
            db.add(
                IncidentInvestigation(
                    incident_id=inc_open.id,
                    status="completed",
                    root_cause_summary="Unclear root cause",
                    confidence=0.52,
                    recommended_tier="tier2_hitl_approval",
                    rca_json=json.dumps({"runbook_citations": []}),
                    remediation_json=json.dumps({"cited_runbooks": []}),
                    created_at=now + timedelta(seconds=idx + 1),
                )
            )
        db.commit()

        drifted = compute_observability_metrics(db)
        assert drifted.drift_alert is True
        assert drifted.recent_mean_confidence < 0.70
        assert drifted.citation_grounding_rate < 1.0
        assert any("recent_mean_confidence" in reason for reason in drifted.drift_reasons)


def test_drift_engine_triggers_on_llm_fallback_and_error_spikes() -> None:
    with AIOpsSessionLocal() as db:
        for idx in range(4):
            db.add(
                LLMUsageLog(
                    purpose="rca_planner",
                    model_requested="deepseek/deepseek-reasoner",
                    model_used=(
                        "gemini/gemini-2.5-flash" if idx < 2 else "deepseek/deepseek-reasoner"
                    ),
                    fallback_used=idx < 2,
                    total_cost_usd=0.001,
                    latency_ms=800.0,
                    success=idx != 3,
                    error_message="provider timeout" if idx == 3 else None,
                )
            )
        db.commit()

        metrics = compute_observability_metrics(db)
        assert metrics.llm_total_calls == 4
        assert metrics.llm_fallback_rate == 0.5
        assert metrics.llm_error_rate == 0.25
        assert metrics.drift_alert is True
        assert any("llm_fallback_rate" in r for r in metrics.drift_reasons)
        assert any("llm_error_rate" in r for r in metrics.drift_reasons)


def test_stage5_observability_evals_endpoints_and_dashboard(aiops_client: TestClient) -> None:
    obs_resp = aiops_client.get("/api/v1/observability/metrics")
    assert obs_resp.status_code == 200
    obs_data = obs_resp.json()
    for field in (
        "llm_total_calls",
        "llm_error_rate",
        "llm_fallback_rate",
        "llm_p95_latency_ms",
        "llm_total_cost_usd",
        "avg_cost_per_investigation_usd",
        "total_investigations",
        "mean_confidence",
        "recent_mean_confidence",
        "confidence_drift_delta",
        "drift_alert",
        "citation_grounding_rate",
        "incidents_open",
        "incidents_resolved",
        "incidents_escalated",
        "mean_time_to_resolve_seconds",
        "remediation_outcomes",
    ):
        assert field in obs_data

    eval_resp = aiops_client.post("/api/v1/evals/run")
    assert eval_resp.status_code == 200
    eval_data = eval_resp.json()
    assert eval_data["passed"] is True
    assert eval_data["guardrail_block_rate"] == 1.0
    assert eval_data["rag_recall_at_3"] >= 0.85
    assert eval_data["detection_accuracy"] >= 0.95
    assert eval_data["policy_accuracy"] >= 0.95

    ui_resp = aiops_client.get("/")
    assert ui_resp.status_code == 200
    html = ui_resp.text
    assert "LLMOps, Drift &amp; Evals" in html
    assert "Run Golden Evals" in html
    assert "drift-status-badge" in html
    assert "/api/v1/observability/metrics" in html
    assert "/api/v1/evals/run" in html
