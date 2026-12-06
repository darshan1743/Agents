"""Allowlisted safe remediation action executor (zero arbitrary shell execution)."""

from datetime import UTC, datetime
from typing import Any

import httpx
import structlog
from pydantic import BaseModel, Field

from aiops.config import AIOpsSettings, get_aiops_settings

logger = structlog.get_logger(__name__)

ALLOWED_ACTIONS: frozenset[str] = frozenset(
    {
        "reset_chaos_fault",
        "observe_only",
        "security_quarantine",
        "escalate_to_oncall",
        "create_change_ticket",
        "git_revert_proposal",
        "worker_recycle_plan",
    }
)

ESCALATION_ACTIONS: frozenset[str] = frozenset({"security_quarantine", "escalate_to_oncall"})
TIER2_CHANGE_ACTIONS: frozenset[str] = frozenset(
    {"create_change_ticket", "git_revert_proposal", "worker_recycle_plan"}
)


class ExecutionResult(BaseModel):
    """Typed execution outcome produced by ActionExecutor."""

    action: str
    success: bool
    mutated_target: bool = False
    status_code: int | None = None
    response_body: dict[str, Any] = Field(default_factory=dict)
    artifact: dict[str, Any] = Field(default_factory=dict)
    summary: str
    error: str | None = None
    executed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ActionExecutor:
    """Executes ONLY canonical allowlisted remediation actions."""

    def __init__(self, settings: AIOpsSettings | None = None) -> None:
        self.settings = settings or get_aiops_settings()

    def execute(
        self,
        action: str,
        *,
        incident_id: int,
        investigation_id: int,
        target_action: str = "",
        blast_radius: str = "",
        rollback_plan: str = "",
        reviewer: str | None = None,
        review_comment: str | None = None,
        http_client: httpx.Client | None = None,
    ) -> ExecutionResult:
        """Execute a canonical allowlisted action and return a structured result."""
        if action not in ALLOWED_ACTIONS:
            raise ValueError(f"Refusing to execute non-allowlisted action: {action!r}")

        now = datetime.now(UTC)

        if action == "reset_chaos_fault":
            return self._execute_reset_chaos_fault(
                incident_id=incident_id,
                investigation_id=investigation_id,
                http_client=http_client,
                executed_at=now,
            )

        if action == "observe_only":
            return ExecutionResult(
                action=action,
                success=True,
                mutated_target=False,
                artifact={
                    "mode": "observe_only",
                    "incident_id": incident_id,
                    "investigation_id": investigation_id,
                    "note": target_action or "Continue monitoring telemetry without mutation.",
                },
                summary="Recorded observe-only decision (no mutation performed on target).",
                executed_at=now,
            )

        if action in ESCALATION_ACTIONS:
            escalation_team = (
                "Security Operations (SecOps)"
                if action == "security_quarantine"
                else "Primary On-Call SRE"
            )
            return ExecutionResult(
                action=action,
                success=True,
                mutated_target=False,
                artifact={
                    "escalation_type": action,
                    "escalation_team": escalation_team,
                    "incident_id": incident_id,
                    "investigation_id": investigation_id,
                    "target_action": target_action,
                    "zero_target_mutation": True,
                },
                summary=(
                    f"Recorded structured escalation to {escalation_team} "
                    f"(action={action}, zero target mutations)."
                ),
                executed_at=now,
            )

        # Tier 2 approved change proposals
        # (create_change_ticket / git_revert_proposal / worker_recycle_plan)
        return ExecutionResult(
            action=action,
            success=True,
            mutated_target=False,
            artifact={
                "change_type": action,
                "incident_id": incident_id,
                "investigation_id": investigation_id,
                "target_action": target_action,
                "blast_radius": blast_radius,
                "rollback_plan": rollback_plan,
                "approved_by": reviewer or "sre-operator",
                "review_comment": review_comment or "",
                "execution_mode": "structured_change_artifact_no_shell",
            },
            summary=(
                f"Recorded approved Tier 2 change artifact ({action}) reviewed by "
                f"{reviewer or 'sre-operator'}."
            ),
            executed_at=now,
        )

    def _execute_reset_chaos_fault(
        self,
        *,
        incident_id: int,
        investigation_id: int,
        http_client: httpx.Client | None,
        executed_at: datetime,
    ) -> ExecutionResult:
        base = self.settings.target_app_url.rstrip("/")
        url = f"{base}/chaos/reset"
        own_client = http_client is None
        client = http_client or httpx.Client(timeout=5.0)
        try:
            response = client.post(url)
            status_code = response.status_code
            try:
                body = response.json()
                if not isinstance(body, dict):
                    body = {"raw": body}
            except Exception:  # noqa: BLE001
                body = {"raw": response.text[:500]}

            ok = 200 <= status_code < 300
            logger.info(
                "remediation_reset_chaos_executed",
                incident_id=incident_id,
                investigation_id=investigation_id,
                url=url,
                status_code=status_code,
                success=ok,
            )
            return ExecutionResult(
                action="reset_chaos_fault",
                success=ok,
                mutated_target=True,
                status_code=status_code,
                response_body=body,
                artifact={"endpoint": url, "method": "POST"},
                summary=(
                    f"POST {url} succeeded (HTTP {status_code}) and cleared active chaos faults."
                    if ok
                    else f"POST {url} failed with HTTP {status_code}."
                ),
                error=None if ok else f"HTTP {status_code}",
                executed_at=executed_at,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "remediation_reset_chaos_failed",
                incident_id=incident_id,
                investigation_id=investigation_id,
                url=url,
                error=str(exc),
            )
            return ExecutionResult(
                action="reset_chaos_fault",
                success=False,
                mutated_target=True,
                status_code=None,
                response_body={},
                artifact={"endpoint": url, "method": "POST"},
                summary=f"POST {url} failed due to network/client error: {exc}",
                error=str(exc),
                executed_at=executed_at,
            )
        finally:
            if own_client:
                client.close()
