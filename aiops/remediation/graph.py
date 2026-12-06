"""Compiled LangGraph StateGraph for Stage 4 policy-gated remediation with HITL interrupt()."""

from typing import Any, TypedDict

import httpx
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from aiops.agents.schemas import InvestigationReport
from aiops.config import AIOpsSettings, get_aiops_settings
from aiops.guardrails.policy import PolicyEngine
from aiops.remediation.executor import ESCALATION_ACTIONS, ActionExecutor
from aiops.remediation.verifier import PostCheckVerifier


class RemediationState(TypedDict, total=False):
    remediation_id: int | None
    incident_id: int
    investigation_id: int
    investigation_report: dict[str, Any]
    force_require_approval: bool
    policy_decision: dict[str, Any]
    approval_decision: dict[str, Any]
    execution_result: dict[str, Any]
    verification_result: dict[str, Any]
    final_status: str
    reviewer: str | None
    review_comment: str | None


def compute_final_status(
    *,
    policy_decision: dict[str, Any],
    execution_result: dict[str, Any],
    verification_result: dict[str, Any],
) -> str:
    """Compute canonical RemediationAction.status after execution and verification."""
    resolved_tier = str(policy_decision.get("resolved_tier", ""))
    resolved_action = str(policy_decision.get("resolved_action", ""))

    if resolved_tier == "escalate" or resolved_action in ESCALATION_ACTIONS:
        return "escalated"

    if not execution_result.get("success", False):
        return "verification_failed"

    if resolved_action == "reset_chaos_fault":
        return (
            "verified_resolved"
            if verification_result.get("verified_healthy", False)
            else "verification_failed"
        )

    return "executed"


def build_remediation_graph(
    *,
    settings: AIOpsSettings | None = None,
    policy_engine: PolicyEngine | None = None,
    executor: ActionExecutor | None = None,
    verifier: PostCheckVerifier | None = None,
    http_client: httpx.Client | None = None,
    checkpointer: Any | None = None,
):
    """Build and compile the policy-gated remediation graph with LangGraph interrupt()."""
    cfg = settings or get_aiops_settings()
    engine = policy_engine or PolicyEngine(settings=cfg)
    action_executor = executor or ActionExecutor(settings=cfg)
    post_verifier = verifier or PostCheckVerifier(settings=cfg)

    def policy_gate_node(state: RemediationState) -> dict[str, Any]:
        report = InvestigationReport.model_validate(state["investigation_report"])
        decision = engine.evaluate(
            report,
            force_require_approval=bool(state.get("force_require_approval", False)),
        )
        update: dict[str, Any] = {"policy_decision": decision.model_dump()}
        if not decision.allowed:
            update["final_status"] = "blocked"
        return update

    def route_after_policy(state: RemediationState) -> str:
        decision = state.get("policy_decision", {})
        if not decision.get("allowed", False):
            return "end"
        if decision.get("requires_approval", False):
            return "hitl_approval_node"
        return "execute_action_node"

    def hitl_approval_node(state: RemediationState) -> dict[str, Any]:
        decision = state["policy_decision"]
        report_dict = state.get("investigation_report", {})
        remediation_rec = report_dict.get("remediation", {})

        interrupt_payload = {
            "remediation_id": state.get("remediation_id"),
            "incident_id": state["incident_id"],
            "investigation_id": state["investigation_id"],
            "resolved_action": decision["resolved_action"],
            "resolved_tier": decision["resolved_tier"],
            "dry_run_preview": decision["dry_run_preview"],
            "blast_radius": remediation_rec.get("blast_radius", "Unknown"),
            "rollback_plan": remediation_rec.get("rollback_plan", "Unknown"),
        }
        human_decision = interrupt(interrupt_payload)

        approved = bool((human_decision or {}).get("approved", False))
        reviewer = str((human_decision or {}).get("reviewer") or "sre-operator")
        comment = str((human_decision or {}).get("comment") or "")

        update: dict[str, Any] = {
            "approval_decision": {
                "approved": approved,
                "reviewer": reviewer,
                "comment": comment,
            },
            "reviewer": reviewer,
            "review_comment": comment,
        }
        if not approved:
            update["final_status"] = "rejected"
        return update

    def route_after_approval(state: RemediationState) -> str:
        if state.get("approval_decision", {}).get("approved", False):
            return "execute_action_node"
        return "end"

    def execute_action_node(state: RemediationState) -> dict[str, Any]:
        decision = state["policy_decision"]
        remediation_rec = state.get("investigation_report", {}).get("remediation", {})
        result = action_executor.execute(
            decision["resolved_action"],
            incident_id=state["incident_id"],
            investigation_id=state["investigation_id"],
            target_action=str(remediation_rec.get("target_action", "")),
            blast_radius=str(remediation_rec.get("blast_radius", "")),
            rollback_plan=str(remediation_rec.get("rollback_plan", "")),
            reviewer=state.get("reviewer"),
            review_comment=state.get("review_comment"),
            http_client=http_client,
        )
        return {"execution_result": result.model_dump(mode="json")}

    def verify_recovery_node(state: RemediationState) -> dict[str, Any]:
        decision = state["policy_decision"]
        execution_result = state.get("execution_result", {})
        verification = post_verifier.verify(
            decision["resolved_action"],
            http_client=http_client,
        )
        verification_dict = verification.model_dump(mode="json")
        final_status = compute_final_status(
            policy_decision=decision,
            execution_result=execution_result,
            verification_result=verification_dict,
        )
        return {
            "verification_result": verification_dict,
            "final_status": final_status,
        }

    graph = StateGraph(RemediationState)
    graph.add_node("policy_gate_node", policy_gate_node)
    graph.add_node("hitl_approval_node", hitl_approval_node)
    graph.add_node("execute_action_node", execute_action_node)
    graph.add_node("verify_recovery_node", verify_recovery_node)

    graph.add_edge(START, "policy_gate_node")
    graph.add_conditional_edges(
        "policy_gate_node",
        route_after_policy,
        {
            "end": END,
            "hitl_approval_node": "hitl_approval_node",
            "execute_action_node": "execute_action_node",
        },
    )
    graph.add_conditional_edges(
        "hitl_approval_node",
        route_after_approval,
        {
            "execute_action_node": "execute_action_node",
            "end": END,
        },
    )
    graph.add_edge("execute_action_node", "verify_recovery_node")
    graph.add_edge("verify_recovery_node", END)

    return graph.compile(checkpointer=checkpointer or MemorySaver())


__all__ = ["RemediationState", "build_remediation_graph", "compute_final_status"]
