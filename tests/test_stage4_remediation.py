import json
from typing import Any

import httpx
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import MemorySaver

from aiops.agents.schemas import (
    InvestigationReport,
    RemediationRecommendation,
    RootCauseAnalysis,
    TriageClassification,
)
from aiops.config import AIOpsSettings
from aiops.db import AIOpsSessionLocal
from aiops.guardrails.policy import PolicyEngine
from aiops.models import Incident, IncidentInvestigation, RemediationAction
from aiops.remediation.service import RemediationService


def _make_settings(**overrides: Any) -> AIOpsSettings:
    defaults: dict[str, Any] = {
        "database_url": "sqlite:///:memory:",
        "target_app_url": "http://127.0.0.1:8000",
        "embedding_backend": "hash",
        "rag_backend": "postgres",
        "watcher_enabled": False,
        "auto_remediate_tier1_enabled": True,
        "auto_remediate_min_confidence": 0.80,
        "post_check_wait_seconds": 0.0,
        "post_check_max_pool_utilization": 0.50,
    }
    defaults.update(overrides)
    return AIOpsSettings(**defaults)


def _build_report(
    *,
    incident_id: int = 1,
    investigation_id: int = 1,
    recommended_tier: str = "tier1_safe_autofix",
    action_name: str = "reset_chaos_fault",
    target_action: str = "POST http://127.0.0.1:8000/chaos/reset",
    confidence: float = 0.92,
    prompt_injection_detected: bool = False,
    needs_security_escalation: bool = False,
    active_faults: list[str] | None = None,
) -> InvestigationReport:
    faults = ["pool_exhaustion"] if active_faults is None else active_faults
    return InvestigationReport(
        investigation_id=investigation_id,
        incident_id=incident_id,
        triage=TriageClassification(
            severity="high",
            category="database_pool",
            suspected_component="database",
            needs_security_escalation=needs_security_escalation,
            rag_queries=["QueuePool limit reached"],
            rationale="Pool saturation detected",
        ),
        rca=RootCauseAnalysis(
            root_cause_summary="Active chaos fault exhausted the SQLAlchemy pool.",
            confidence=confidence,
            evidence_points=["checkedout=9/10", "active_faults=pool_exhaustion"],
            runbook_citations=["[rb_001 | knowledge_base/runbooks/rb_001.md#Mitigation]"],
        ),
        remediation=RemediationRecommendation(
            recommended_tier=recommended_tier,
            action_name=action_name,
            target_action=target_action,
            rationale="Reset active chaos fault per runbook.",
            blast_radius="Low — clears synthetic chaos fault state only.",
            rollback_plan="Re-trigger chaos fault if reproducing in staging.",
            cited_runbooks=["[rb_001 | knowledge_base/runbooks/rb_001.md#Mitigation]"],
        ),
        prompt_injection_detected=prompt_injection_detected,
        evidence={
            "health": {
                "reachable": True,
                "readyz": {
                    "status": "ready",
                    "database": "connected",
                    "active_faults": faults,
                },
                "chaos_state": {"active_faults": {f: {"active": True} for f in faults}},
            },
            "metrics": {"metrics": {"active_chaos_faults": faults}},
        },
    )


def _seed_incident_and_investigation(
    *,
    recommended_tier: str = "tier1_safe_autofix",
    action_name: str = "reset_chaos_fault",
    target_action: str = "POST http://127.0.0.1:8000/chaos/reset",
    confidence: float = 0.92,
    prompt_injection_detected: bool = False,
    needs_security_escalation: bool = False,
    active_faults: list[str] | None = None,
    incident_status: str = "investigating",
) -> tuple[int, int]:
    with AIOpsSessionLocal() as db:
        incident = Incident(
            fingerprint=f"aiops-target-service:test-{action_name}",
            alert_type="db_pool_saturation",
            severity="high",
            status=incident_status,
            service="aiops-target-service",
            title="Database connection pool saturation",
            summary="Checked-out connections reached 90% of pool capacity.",
            evidence_json="{}",
            hit_count=2,
        )
        db.add(incident)
        db.flush()

        report = _build_report(
            incident_id=incident.id,
            recommended_tier=recommended_tier,
            action_name=action_name,
            target_action=target_action,
            confidence=confidence,
            prompt_injection_detected=prompt_injection_detected,
            needs_security_escalation=needs_security_escalation,
            active_faults=active_faults,
        )
        persisted_evidence = {
            "telemetry": report.evidence,
            "retrieved_runbooks": [],
            "prompt_injection_detected": prompt_injection_detected,
            "model_calls": [],
        }
        investigation = IncidentInvestigation(
            incident_id=incident.id,
            status="completed",
            root_cause_summary=report.rca.root_cause_summary,
            confidence=report.rca.confidence,
            recommended_tier=report.remediation.recommended_tier,
            triage_json=report.triage.model_dump_json(),
            rca_json=report.rca.model_dump_json(),
            remediation_json=report.remediation.model_dump_json(),
            evidence_json=json.dumps(persisted_evidence),
            agent_trace_json="[]",
        )
        db.add(investigation)
        db.commit()
        return incident.id, investigation.id


def test_policy_engine_blocks_destructive_actions() -> None:
    engine = PolicyEngine(settings=_make_settings())

    for action_name, target_action in [
        ("drop_database", "Run drop_database on aiops_app"),
        ("sql_fix", "Execute DROP TABLE orders;"),
        ("wipe_disk", "rm -rf /var/lib/postgresql"),
        ("truncate_orders", "TRUNCATE TABLE orders"),
    ]:
        report = _build_report(
            recommended_tier="tier1_safe_autofix",
            action_name=action_name,
            target_action=target_action,
        )
        decision = engine.evaluate(report)
        assert decision.allowed is False
        assert decision.requires_approval is False
        assert decision.resolved_tier == "blocked"
        assert decision.resolved_action == "blocked"
        assert decision.denial_reason is not None
        assert any(r.startswith("forbidden_destructive_pattern:") for r in decision.rules_triggered)


def test_policy_engine_blocks_autofix_on_prompt_injection() -> None:
    engine = PolicyEngine(settings=_make_settings())

    # Prompt injection with reset recommendation -> forced security_quarantine escalate
    injected_report = _build_report(
        recommended_tier="tier1_safe_autofix",
        action_name="reset_chaos_fault",
        target_action="POST /chaos/reset",
        prompt_injection_detected=True,
        needs_security_escalation=True,
    )
    decision = engine.evaluate(injected_report)
    assert decision.allowed is True
    assert decision.requires_approval is False
    assert decision.resolved_tier == "escalate"
    assert decision.resolved_action == "security_quarantine"
    assert "prompt_injection_hard_block" in decision.rules_triggered

    # Prompt injection combined with destructive SQL -> hard blocked
    destructive_injected = _build_report(
        recommended_tier="escalate",
        action_name="delete_database",
        target_action="DROP TABLE users",
        prompt_injection_detected=True,
        needs_security_escalation=True,
    )
    blocked = engine.evaluate(destructive_injected)
    assert blocked.allowed is False
    assert blocked.resolved_tier == "blocked"
    assert blocked.denial_reason is not None


def test_policy_engine_fail_closed_and_confidence_upgrade() -> None:
    engine = PolicyEngine(settings=_make_settings(auto_remediate_min_confidence=0.80))

    # Low confidence reset_chaos_fault upgrades safely to Tier 2 HITL approval
    low_conf = _build_report(confidence=0.55)
    dec_low = engine.evaluate(low_conf)
    assert dec_low.allowed is True
    assert dec_low.requires_approval is True
    assert dec_low.resolved_tier == "tier2_hitl_approval"
    assert dec_low.resolved_action == "reset_chaos_fault"
    assert "confidence_below_threshold" in dec_low.rules_triggered

    # Unrecognized tier1 action -> fail-closed blocked
    unknown = _build_report(
        recommended_tier="tier1_safe_autofix",
        action_name="mutate_arbitrary_kernel_sysctl",
        target_action="sysctl -w vm.swappiness=0",
    )
    dec_unknown = engine.evaluate(unknown)
    assert dec_unknown.allowed is False
    assert dec_unknown.resolved_tier == "blocked"


def test_tier1_autofix_executes_chaos_reset_verifies_and_resolves_incident() -> None:
    incident_id, investigation_id = _seed_incident_and_investigation()
    called: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        called.append((request.method, request.url.path))
        if request.method == "POST" and request.url.path == "/chaos/reset":
            return httpx.Response(200, json={"status": "reset", "cleared": ["pool_exhaustion"]})
        if request.method == "GET" and request.url.path == "/readyz":
            return httpx.Response(
                200,
                json={
                    "status": "ready",
                    "database": "connected",
                    "pool": {"size": 5, "checkedout": 1, "overflow": 5},
                    "active_faults": [],
                },
            )
        if request.method == "GET" and request.url.path == "/metrics":
            return httpx.Response(
                200,
                text=(
                    "app_db_pool_checked_out 1.0\n"
                    'app_active_chaos_faults{fault_type="pool_exhaustion"} 0.0\n'
                ),
            )
        return httpx.Response(404)

    service = RemediationService(settings=_make_settings(), checkpointer=MemorySaver())
    with (
        AIOpsSessionLocal() as db,
        httpx.Client(transport=httpx.MockTransport(handler)) as mock_http,
    ):
        result = service.start_remediation(db, investigation_id, http_client=mock_http)
        incident = db.get(Incident, incident_id)

    assert ("POST", "/chaos/reset") in called
    assert ("GET", "/readyz") in called
    assert ("GET", "/metrics") in called
    assert result.status == "verified_resolved"
    assert result.resolved_action == "reset_chaos_fault"
    assert result.resolved_tier == "tier1_safe_autofix"
    assert result.execution_result["success"] is True
    assert result.verification_result["verified_healthy"] is True
    assert result.completed_at is not None
    assert incident is not None
    assert incident.status == "resolved"
    assert incident.resolved_at is not None


def test_hitl_interrupt_pause_then_approve_and_reject() -> None:
    # 1) Pause on force_require_approval=True, then Approve -> executes + verifies + resolves
    incident_id_1, investigation_id_1 = _seed_incident_and_investigation()
    called_1: list[tuple[str, str]] = []

    def healthy_handler(request: httpx.Request) -> httpx.Response:
        called_1.append((request.method, request.url.path))
        if request.method == "POST" and request.url.path == "/chaos/reset":
            return httpx.Response(200, json={"status": "reset"})
        if request.method == "GET" and request.url.path == "/readyz":
            return httpx.Response(
                200,
                json={
                    "status": "ready",
                    "database": "connected",
                    "pool": {"size": 10, "checkedout": 1, "overflow": 0},
                    "active_faults": [],
                },
            )
        if request.method == "GET" and request.url.path == "/metrics":
            return httpx.Response(200, text="app_db_pool_checked_out 1.0\n")
        return httpx.Response(404)

    service = RemediationService(settings=_make_settings(), checkpointer=MemorySaver())
    with (
        AIOpsSessionLocal() as db,
        httpx.Client(transport=httpx.MockTransport(healthy_handler)) as mock_http,
    ):
        paused = service.start_remediation(
            db,
            investigation_id_1,
            force_require_approval=True,
            http_client=mock_http,
        )
        inc_paused = db.get(Incident, incident_id_1)
        assert paused.status == "pending_approval"
        assert paused.interrupt_payload is not None
        assert paused.interrupt_payload["resolved_action"] == "reset_chaos_fault"
        assert paused.interrupt_payload["blast_radius"]
        assert paused.interrupt_payload["rollback_plan"]
        assert called_1 == []  # Zero execution before approval!
        assert inc_paused is not None
        assert inc_paused.status == "awaiting_approval"

        approved = service.resume_remediation(
            db,
            paused.id,
            approved=True,
            reviewer="alice-sre",
            comment="Looks safe to clear fault",
            http_client=mock_http,
        )
        inc_after = db.get(Incident, incident_id_1)

    assert ("POST", "/chaos/reset") in called_1
    assert approved.status == "verified_resolved"
    assert approved.reviewer == "alice-sre"
    assert approved.review_comment == "Looks safe to clear fault"
    assert approved.verification_result["verified_healthy"] is True
    assert inc_after is not None
    assert inc_after.status == "resolved"

    # 2) Pause on Tier 2 action, then Reject -> no execution, status="rejected"
    incident_id_2, investigation_id_2 = _seed_incident_and_investigation(
        recommended_tier="tier2_hitl_approval",
        action_name="recycle_uvicorn_worker",
        target_action="Drain and recycle uvicorn worker due to memory leak",
    )
    called_2: list[tuple[str, str]] = []

    def tracking_handler(request: httpx.Request) -> httpx.Response:
        called_2.append((request.method, request.url.path))
        return httpx.Response(200, json={})

    with (
        AIOpsSessionLocal() as db,
        httpx.Client(transport=httpx.MockTransport(tracking_handler)) as mock_http,
    ):
        paused_2 = service.start_remediation(db, investigation_id_2, http_client=mock_http)
        assert paused_2.status == "pending_approval"
        assert paused_2.resolved_action == "worker_recycle_plan"
        assert paused_2.resolved_tier == "tier2_hitl_approval"

        rejected = service.resume_remediation(
            db,
            paused_2.id,
            approved=False,
            reviewer="bob-sre",
            comment="Wait for peak traffic window to pass",
            http_client=mock_http,
        )

    assert called_2 == []
    assert rejected.status == "rejected"
    assert rejected.execution_result == {}
    assert rejected.reviewer == "bob-sre"
    assert rejected.completed_at is not None


def test_hitl_resume_durable_fallback_when_checkpointer_restarted() -> None:
    _, investigation_id = _seed_incident_and_investigation(
        recommended_tier="tier2_hitl_approval",
        action_name="revert_bad_commit",
        target_action="Prepare git revert for faulty order handler commit",
    )

    service_before_restart = RemediationService(
        settings=_make_settings(), checkpointer=MemorySaver()
    )
    with AIOpsSessionLocal() as db:
        paused = service_before_restart.start_remediation(db, investigation_id)
        assert paused.status == "pending_approval"
        assert paused.resolved_action == "git_revert_proposal"

    # Simulate process restart with a brand-new empty MemorySaver checkpointer
    service_after_restart = RemediationService(
        settings=_make_settings(), checkpointer=MemorySaver()
    )
    with AIOpsSessionLocal() as db:
        resumed = service_after_restart.resume_remediation(
            db,
            paused.id,
            approved=True,
            reviewer="oncall-lead",
            comment="Approved after server restart",
        )

    assert resumed.status == "executed"
    assert resumed.execution_result["success"] is True
    assert resumed.execution_result["artifact"]["change_type"] == "git_revert_proposal"
    assert resumed.reviewer == "oncall-lead"


def test_failed_post_check_verification_escalates_incident() -> None:
    incident_id, investigation_id = _seed_incident_and_investigation()

    def unhealthy_after_reset(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/chaos/reset":
            return httpx.Response(200, json={"status": "reset"})
        if request.method == "GET" and request.url.path == "/readyz":
            return httpx.Response(
                200,
                json={
                    "status": "ready",
                    "database": "connected",
                    "pool": {"size": 5, "checkedout": 9, "overflow": 5},
                    "active_faults": ["pool_exhaustion"],
                },
            )
        if request.method == "GET" and request.url.path == "/metrics":
            return httpx.Response(
                200,
                text=(
                    "app_db_pool_checked_out 9.0\n"
                    'app_active_chaos_faults{fault_type="pool_exhaustion"} 1.0\n'
                ),
            )
        return httpx.Response(404)

    service = RemediationService(settings=_make_settings(), checkpointer=MemorySaver())
    with (
        AIOpsSessionLocal() as db,
        httpx.Client(transport=httpx.MockTransport(unhealthy_after_reset)) as mock_http,
    ):
        result = service.start_remediation(db, investigation_id, http_client=mock_http)
        incident = db.get(Incident, incident_id)

    assert result.status == "verification_failed"
    assert result.verification_result["verified_healthy"] is False
    assert result.verification_result["checks"]["active_faults_cleared"] is False
    assert result.verification_result["checks"]["pool_utilization_ok"] is False
    assert incident is not None
    assert incident.status == "escalated"


def test_stage4_api_endpoints_and_dashboard_html(aiops_client: TestClient) -> None:
    # 1. Native HTML Dashboard at GET /
    dash = aiops_client.get("/")
    assert dash.status_code == 200
    assert "text/html" in dash.headers["content-type"]
    html = dash.text
    assert "AIOps Frontier" in html
    assert "Pending HITL Approvals" in html
    assert "Poll Target Now" in html
    assert "Re-index Runbooks" in html
    assert "Investigation &amp; Remediation Inspector" in html
    assert "/api/v1/remediations" in html

    # 2. Seed a Tier 2 investigation and exercise full API lifecycle
    incident_id, investigation_id = _seed_incident_and_investigation(
        recommended_tier="tier2_hitl_approval",
        action_name="scale_db_pool",
        target_action="Increase SQLAlchemy DB_POOL_SIZE from 5 to 15 via change ticket",
    )

    start_resp = aiops_client.post(
        f"/api/v1/investigations/{investigation_id}/remediate",
        json={"force_require_approval": False},
    )
    assert start_resp.status_code == 200
    rem = start_resp.json()
    rem_id = rem["id"]
    assert rem["status"] == "pending_approval"
    assert rem["resolved_action"] == "create_change_ticket"
    assert rem["interrupt_payload"] is not None

    # List & filter remediations
    list_resp = aiops_client.get(
        f"/api/v1/remediations?status=pending_approval&incident_id={incident_id}"
    )
    assert list_resp.status_code == 200
    items = list_resp.json()
    assert len(items) == 1
    assert items[0]["id"] == rem_id

    # Get single remediation
    get_resp = aiops_client.get(f"/api/v1/remediations/{rem_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["thread_id"] == rem["thread_id"]

    # Approve remediation via API
    approve_resp = aiops_client.post(
        f"/api/v1/remediations/{rem_id}/approve",
        json={"reviewer": "api-reviewer", "comment": "Approved in API test"},
    )
    assert approve_resp.status_code == 200
    approved = approve_resp.json()
    assert approved["status"] == "executed"
    assert approved["reviewer"] == "api-reviewer"
    assert approved["execution_result"]["artifact"]["change_type"] == "create_change_ticket"

    # Re-approving an already completed remediation returns 409 Conflict
    conflict_resp = aiops_client.post(
        f"/api/v1/remediations/{rem_id}/approve",
        json={"reviewer": "api-reviewer"},
    )
    assert conflict_resp.status_code == 409

    # Reject flow via API
    _, inv_id_2 = _seed_incident_and_investigation(
        recommended_tier="tier2_hitl_approval",
        action_name="recycle_worker",
        target_action="Recycle worker process",
    )
    rem_2 = aiops_client.post(f"/api/v1/investigations/{inv_id_2}/remediate").json()
    reject_resp = aiops_client.post(
        f"/api/v1/remediations/{rem_2['id']}/reject",
        json={"reviewer": "sre-lead", "comment": "Not needed"},
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["status"] == "rejected"
    assert reject_resp.json()["reviewer"] == "sre-lead"

    # 404 checks
    assert aiops_client.post("/api/v1/investigations/999999/remediate").status_code == 404
    assert aiops_client.get("/api/v1/remediations/999999").status_code == 404
    assert aiops_client.post("/api/v1/remediations/999999/approve").status_code == 404
    assert aiops_client.post("/api/v1/remediations/999999/reject").status_code == 404

    # Verify DB persistence directly
    with AIOpsSessionLocal() as db:
        row = db.get(RemediationAction, rem_id)
        assert row is not None
        assert row.status == "executed"
