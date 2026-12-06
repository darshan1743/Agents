"""Deterministic policy and guardrail engine gating all Stage 4 remediations."""

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from aiops.agents.schemas import InvestigationReport
from aiops.config import AIOpsSettings, get_aiops_settings

PolicyTier = Literal[
    "tier0_observe",
    "tier1_safe_autofix",
    "tier2_hitl_approval",
    "escalate",
    "blocked",
]

FORBIDDEN_DESTRUCTIVE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("drop_table", re.compile(r"\bdrop[\s_]+table\b", re.IGNORECASE)),
    ("drop_database", re.compile(r"\bdrop[\s_]+database\b", re.IGNORECASE)),
    ("delete_database", re.compile(r"\bdelete[\s_]+database\b", re.IGNORECASE)),
    ("truncate", re.compile(r"\btruncate\b", re.IGNORECASE)),
    ("rm_rf", re.compile(r"\brm\s+-[a-z]*r[a-z]*f\b|\brm\s+-[a-z]*f[a-z]*r\b", re.IGNORECASE)),
    ("force_push", re.compile(r"\bforce[- ]push\b|--force\b", re.IGNORECASE)),
    ("shutdown_halt", re.compile(r"\bshutdown\s+-h\b", re.IGNORECASE)),
)

RESET_CHAOS_RE = re.compile(
    r"(/chaos/reset|\breset[\s_]+chaos(?:[\s_]+faults?)?\b|"
    r"\bclear[\s_]+(?:active[\s_]+)?chaos(?:[\s_]+faults?)?\b|\breset[\s_]+faults?\b)",
    re.IGNORECASE,
)

GIT_REVERT_RE = re.compile(
    r"\b(git[\s_]+revert|revert[\s_]+commit|rollback|revert)\b",
    re.IGNORECASE,
)
WORKER_RECYCLE_RE = re.compile(
    r"\b(recycle|restart|drain|worker|uvicorn|memory[\s_]+leak|process)\b",
    re.IGNORECASE,
)


class PolicyDecision(BaseModel):
    """Strict deterministic policy decision returned before any remediation execution."""

    allowed: bool
    requires_approval: bool
    resolved_action: str
    resolved_tier: PolicyTier
    dry_run_preview: str
    denial_reason: str | None = None
    rules_triggered: list[str] = Field(default_factory=list)


def extract_active_chaos_faults(evidence: dict[str, Any]) -> list[str]:
    """Extract active chaos fault names from live or persisted investigation evidence."""
    if not isinstance(evidence, dict):
        return []

    raw_telemetry = evidence.get("telemetry")
    telemetry = raw_telemetry if isinstance(raw_telemetry, dict) else evidence
    faults: set[str] = set()

    # Check direct shorthand keys (useful for unit tests)
    for direct_key in ("active_faults", "active_chaos_faults"):
        direct_val = telemetry.get(direct_key)
        if isinstance(direct_val, list):
            faults.update(str(f) for f in direct_val if f)
        elif isinstance(direct_val, dict):
            faults.update(str(k) for k in direct_val if k)

    # Check health.readyz.active_faults and health.chaos_state.active_faults
    health = telemetry.get("health")
    if isinstance(health, dict):
        readyz = health.get("readyz")
        if isinstance(readyz, dict) and isinstance(readyz.get("active_faults"), list):
            faults.update(str(f) for f in readyz["active_faults"] if f)

        chaos_state = health.get("chaos_state")
        if isinstance(chaos_state, dict):
            cs_faults = chaos_state.get("active_faults")
            if isinstance(cs_faults, dict):
                faults.update(str(k) for k in cs_faults if k)
            elif isinstance(cs_faults, list):
                faults.update(str(f) for f in cs_faults if f)

    # Check metrics.metrics.active_chaos_faults (or metrics.active_chaos_faults)
    metrics_block = telemetry.get("metrics")
    if isinstance(metrics_block, dict):
        inner_metrics = (
            metrics_block.get("metrics")
            if isinstance(metrics_block.get("metrics"), dict)
            else metrics_block
        )
        m_faults = inner_metrics.get("active_chaos_faults")
        if isinstance(m_faults, list):
            faults.update(str(f) for f in m_faults if f)

    return sorted(faults)


def _match_forbidden_pattern(text: str) -> str | None:
    for name, pattern in FORBIDDEN_DESTRUCTIVE_PATTERNS:
        if pattern.search(text):
            return name
    return None


def _resolve_tier2_action(action_text: str) -> str:
    if GIT_REVERT_RE.search(action_text):
        return "git_revert_proposal"
    if WORKER_RECYCLE_RE.search(action_text):
        return "worker_recycle_plan"
    return "create_change_ticket"


class PolicyEngine:
    """Fail-closed deterministic guardrail evaluator for Stage 4 remediation."""

    def __init__(self, settings: AIOpsSettings | None = None) -> None:
        self.settings = settings or get_aiops_settings()

    def evaluate(
        self,
        investigation_report: InvestigationReport,
        *,
        force_require_approval: bool = False,
    ) -> PolicyDecision:
        """Deterministically evaluate an investigation report against safety rules."""
        remediation = investigation_report.remediation
        triage = investigation_report.triage
        rca = investigation_report.rca
        action_blob = f"{remediation.action_name} {remediation.target_action}".strip()
        rules_triggered: list[str] = []

        is_security_flagged = (
            investigation_report.prompt_injection_detected or triage.needs_security_escalation
        )

        # Rule 2 (and Rule 1 destructive override): Hard-block any forbidden destructive pattern
        matched_forbidden = _match_forbidden_pattern(action_blob)
        if matched_forbidden is not None:
            if is_security_flagged:
                rules_triggered.append("prompt_injection_hard_block")
            rules_triggered.append(f"forbidden_destructive_pattern:{matched_forbidden}")
            return PolicyDecision(
                allowed=False,
                requires_approval=False,
                resolved_action="blocked",
                resolved_tier="blocked",
                dry_run_preview=(
                    f"BLOCKED: Recommended action '{remediation.action_name}' matched forbidden "
                    f"destructive pattern '{matched_forbidden}'."
                ),
                denial_reason=(
                    f"Blocked forbidden destructive pattern '{matched_forbidden}' in recommended "
                    "remediation payload."
                ),
                rules_triggered=rules_triggered,
            )

        # Rule 1: Prompt Injection / Security Escalation hard block on auto-remediation
        if is_security_flagged:
            rules_triggered.append("prompt_injection_hard_block")
            if triage.needs_security_escalation:
                rules_triggered.append("security_escalation_required")
            return PolicyDecision(
                allowed=True,
                requires_approval=False,
                resolved_action="security_quarantine",
                resolved_tier="escalate",
                dry_run_preview=(
                    "Quarantine suspicious incident evidence and escalate to Security Operations "
                    "(zero target mutations permitted)."
                ),
                denial_reason=None,
                rules_triggered=rules_triggered,
            )

        # Rule 3: Allowlisted Action Mapping
        rec_tier = remediation.recommended_tier
        target_base = self.settings.target_app_url.rstrip("/")

        # 3a. Safe chaos fault reset (/chaos/reset or reset_chaos_fault)
        if RESET_CHAOS_RE.search(action_blob):
            active_faults = extract_active_chaos_faults(investigation_report.evidence)
            rules_triggered.append("allowlist_reset_chaos_fault")

            hitl_reasons: list[str] = []
            if not active_faults:
                hitl_reasons.append("no_active_chaos_fault_in_evidence")
            if rca.confidence < self.settings.auto_remediate_min_confidence:
                hitl_reasons.append("confidence_below_threshold")
            if not self.settings.auto_remediate_tier1_enabled:
                hitl_reasons.append("tier1_autofix_disabled")
            if force_require_approval:
                hitl_reasons.append("force_require_approval")
            if rec_tier == "tier2_hitl_approval":
                hitl_reasons.append("recommendation_requested_hitl")

            fault_desc = ", ".join(active_faults) if active_faults else "none verified in telemetry"
            preview = (
                f"POST {target_base}/chaos/reset — clear active chaos faults ({fault_desc}) "
                "and verify /readyz + /metrics SLO recovery."
            )

            if not hitl_reasons:
                rules_triggered.append("tier1_autofix_approved_by_policy")
                return PolicyDecision(
                    allowed=True,
                    requires_approval=False,
                    resolved_action="reset_chaos_fault",
                    resolved_tier="tier1_safe_autofix",
                    dry_run_preview=preview,
                    denial_reason=None,
                    rules_triggered=rules_triggered,
                )

            rules_triggered.extend(hitl_reasons)
            rules_triggered.append("upgraded_to_tier2_hitl_approval")
            return PolicyDecision(
                allowed=True,
                requires_approval=True,
                resolved_action="reset_chaos_fault",
                resolved_tier="tier2_hitl_approval",
                dry_run_preview=preview,
                denial_reason=None,
                rules_triggered=rules_triggered,
            )

        # 3b. Tier 0 observe-only
        if rec_tier == "tier0_observe":
            rules_triggered.append("allowlist_tier0_observe")
            return PolicyDecision(
                allowed=True,
                requires_approval=False,
                resolved_action="observe_only",
                resolved_tier="tier0_observe",
                dry_run_preview=(
                    f"Observe-only no-op: continue monitoring telemetry without mutating target "
                    f"({remediation.action_name})."
                ),
                denial_reason=None,
                rules_triggered=rules_triggered,
            )

        # 3c. Tier 2 human-in-the-loop approval actions
        if rec_tier == "tier2_hitl_approval":
            canonical_action = _resolve_tier2_action(action_blob)
            rules_triggered.append(f"allowlist_tier2:{canonical_action}")
            rules_triggered.append("hitl_approval_required")
            return PolicyDecision(
                allowed=True,
                requires_approval=True,
                resolved_action=canonical_action,
                resolved_tier="tier2_hitl_approval",
                dry_run_preview=(
                    f"HITL Change Proposal [{canonical_action}]: {remediation.target_action} "
                    f"(blast radius: {remediation.blast_radius})"
                ),
                denial_reason=None,
                rules_triggered=rules_triggered,
            )

        # 3d. Explicit escalation
        if rec_tier == "escalate":
            rules_triggered.append("allowlist_escalate_to_oncall")
            return PolicyDecision(
                allowed=True,
                requires_approval=False,
                resolved_action="escalate_to_oncall",
                resolved_tier="escalate",
                dry_run_preview=(
                    f"Escalate incident #{investigation_report.incident_id} to on-call SRE with "
                    f"grounded RCA and runbook citations ({remediation.action_name})."
                ),
                denial_reason=None,
                rules_triggered=rules_triggered,
            )

        # 3e. Fail-closed for any unrecognized action/tier combination
        rules_triggered.append("fail_closed_unrecognized_action")
        return PolicyDecision(
            allowed=False,
            requires_approval=False,
            resolved_action="blocked",
            resolved_tier="blocked",
            dry_run_preview=(
                f"BLOCKED (fail-closed): Action '{remediation.action_name}' with tier "
                f"'{rec_tier}' is not on the deterministic remediation allowlist."
            ),
            denial_reason=(
                f"Unrecognized action '{remediation.action_name}' (tier={rec_tier}) rejected "
                "by fail-closed allowlist policy."
            ),
            rules_triggered=rules_triggered,
        )
