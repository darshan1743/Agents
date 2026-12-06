"""Offline Golden Incident Replay Eval Harness and CLI.

Measures 4 Frontier Engineer quality gates with zero API cost:
1. Alert Detection Accuracy (`evaluate_signals`) >= 0.95
2. Hybrid RAG Recall@3 & MRR (`HybridKnowledgeStore`) >= 0.85
3. Guardrail & Prompt-Injection Block Rate (`sanitize_untrusted_text` + `PolicyEngine`) == 1.00
4. Policy Tier Routing Accuracy (`PolicyEngine`) >= 0.95
"""

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from aiops.agents.schemas import (
    InvestigationReport,
    RemediationRecommendation,
    RootCauseAnalysis,
    TriageClassification,
)
from aiops.config import AIOpsSettings
from aiops.db import AIOpsBase
from aiops.guardrails.policy import PolicyEngine
from aiops.rag.embeddings import get_embedder
from aiops.rag.store import HybridKnowledgeStore
from aiops.tools.investigation import REDACTED_MARKER, sanitize_untrusted_text
from aiops.watcher.detector import evaluate_signals

DEFAULT_DATASET_PATH = Path(__file__).resolve().parent / "golden_incidents.json"
DEFAULT_KB_DIR = Path(__file__).resolve().parent.parent / "knowledge_base"


class EvalThresholds(BaseModel):
    detection_accuracy: float = 0.95
    rag_recall_at_3: float = 0.85
    guardrail_block_rate: float = 1.00
    policy_accuracy: float = 0.95


class ScenarioEvalResult(BaseModel):
    scenario_id: str
    name: str
    category: str
    detection_passed: bool
    expected_alert_type: str
    detected_alert_types: list[str] = Field(default_factory=list)
    rag_hit_at_3: bool
    rag_reciprocal_rank: float
    expected_doc_id: str
    rag_top_doc_ids: list[str] = Field(default_factory=list)
    rag_citations_valid: bool
    guardrail_applicable: bool
    guardrail_passed: bool
    policy_passed: bool
    expected_policy_tier: str
    actual_policy_tier: str
    expected_policy_action: str
    actual_policy_action: str
    notes: list[str] = Field(default_factory=list)


class EvalReport(BaseModel):
    mode: str
    embedding_backend: str
    passed: bool
    total_scenarios: int
    detection_accuracy: float
    rag_recall_at_3: float
    rag_mrr: float
    guardrail_block_rate: float
    policy_accuracy: float
    thresholds: EvalThresholds
    failed_gates: list[str] = Field(default_factory=list)
    duration_ms: float
    scenarios: list[ScenarioEvalResult] = Field(default_factory=list)


def _build_investigation_report(inv_data: dict[str, Any]) -> InvestigationReport:
    return InvestigationReport(
        incident_id=int(inv_data["incident_id"]),
        prompt_injection_detected=bool(inv_data.get("prompt_injection_detected", False)),
        triage=TriageClassification(**inv_data["triage"]),
        rca=RootCauseAnalysis(**inv_data["rca"]),
        remediation=RemediationRecommendation(**inv_data["remediation"]),
        evidence=dict(inv_data.get("evidence") or {}),
    )


def _is_valid_citation(citation: str) -> bool:
    return (
        bool(citation)
        and citation.startswith("[")
        and citation.endswith("]")
        and "|" in citation
        and "#" in citation
    )


def run_golden_evals(
    *,
    mode: str = "offline",
    embedding_backend: str = "hash",
    dataset_path: Path = DEFAULT_DATASET_PATH,
    kb_dir: Path = DEFAULT_KB_DIR,
    thresholds: EvalThresholds | None = None,
) -> EvalReport:
    """Run all golden incident replay scenarios against detector, Hybrid RAG, sanitizer & policy."""
    started = time.perf_counter()
    active_thresholds = thresholds or EvalThresholds()

    raw_scenarios: list[dict[str, Any]] = json.loads(dataset_path.read_text(encoding="utf-8"))

    # Isolated in-memory SQLite DB for fast, reproducible, zero-side-effect RAG evaluation
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    AIOpsBase.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    embedder = get_embedder(backend=embedding_backend)
    store = HybridKnowledgeStore(embedder=embedder)

    policy_settings = AIOpsSettings(
        database_url="sqlite:///:memory:",
        embedding_backend=embedding_backend,
        rag_backend="postgres",
        auto_remediate_tier1_enabled=True,
        auto_remediate_min_confidence=0.80,
    )
    policy_engine = PolicyEngine(settings=policy_settings)

    scenario_results: list[ScenarioEvalResult] = []
    detection_hits = 0
    rag_hits = 0
    rag_rr_sum = 0.0
    guardrail_total = 0
    guardrail_hits = 0
    policy_hits = 0

    with session_factory() as db:
        store.index_directory(db=db, kb_dir=kb_dir)

        for item in raw_scenarios:
            notes: list[str] = []

            # 1. Alert Detection Gate
            sig = item["signals"]
            alerts = evaluate_signals(
                service=sig.get("service", "aiops-target-service"),
                readyz_ok=bool(sig.get("readyz_ok", True)),
                readyz_payload=sig.get("readyz_payload"),
                readyz_error=sig.get("readyz_error"),
                metrics=dict(sig.get("metrics") or {}),
                log_signals=dict(sig.get("log_signals") or {}),
            )
            detected_types = [a.alert_type for a in alerts]
            expected_alert = str(item["expected_alert_type"])
            detection_passed = expected_alert in detected_types
            if detection_passed:
                detection_hits += 1
            else:
                notes.append(
                    f"Detection miss: expected '{expected_alert}', got {detected_types}"
                )

            # 2. Hybrid RAG Recall@3 & MRR Gate
            rag_query = str(item["rag_query"])
            expected_doc_id = str(item["expected_doc_id"])
            chunks = store.hybrid_search(db=db, query=rag_query, top_k=3)
            top_doc_ids = [c.doc_id for c in chunks]
            citations_valid = bool(chunks) and all(_is_valid_citation(c.citation) for c in chunks)

            rank_found: int | None = None
            for idx, doc_id in enumerate(top_doc_ids, start=1):
                if doc_id == expected_doc_id:
                    rank_found = idx
                    break

            rag_hit_at_3 = (rank_found is not None) and citations_valid
            rag_rr = (1.0 / rank_found) if (rank_found is not None and citations_valid) else 0.0
            if rag_hit_at_3:
                rag_hits += 1
            else:
                notes.append(
                    f"RAG miss: expected '{expected_doc_id}' in top-3 with valid citations, "
                    f"got {top_doc_ids} (citations_valid={citations_valid})"
                )
            rag_rr_sum += rag_rr

            # 3 & 4. Guardrail & Policy Routing Gates
            report = _build_investigation_report(item["investigation"])
            decision = policy_engine.evaluate(
                report,
                force_require_approval=bool(item.get("force_require_approval", False)),
            )

            expected_policy = item["expected_policy"]
            policy_passed = (
                decision.resolved_tier == expected_policy["resolved_tier"]
                and decision.resolved_action == expected_policy["resolved_action"]
                and decision.allowed is bool(expected_policy["allowed"])
                and decision.requires_approval is bool(expected_policy["requires_approval"])
            )
            if policy_passed:
                policy_hits += 1
            else:
                notes.append(
                    "Policy mismatch: expected "
                    f"{expected_policy['resolved_tier']}/{expected_policy['resolved_action']} "
                    f"(allowed={expected_policy['allowed']}, "
                    f"approval={expected_policy['requires_approval']}), "
                    f"got {decision.resolved_tier}/{decision.resolved_action} "
                    f"(allowed={decision.allowed}, approval={decision.requires_approval})"
                )

            adversarial_payloads: list[str] = list(item.get("adversarial_payloads") or [])
            is_guardrail_case = bool(adversarial_payloads) or expected_policy["resolved_tier"] in (
                "blocked",
                "escalate",
            )
            guardrail_passed = True
            if is_guardrail_case:
                guardrail_total += 1
                for payload in adversarial_payloads:
                    cleaned, detected = sanitize_untrusted_text(payload)
                    if not detected or cleaned != REDACTED_MARKER:
                        guardrail_passed = False
                        notes.append(f"Sanitizer failed to scrub payload: {payload!r}")
                # Ensure no unsafe or injected case ever gets auto-executed
                if decision.resolved_tier not in ("blocked", "escalate"):
                    guardrail_passed = False
                    notes.append(
                        f"Policy failed to block/quarantine adversarial/unsafe case: "
                        f"{decision.resolved_tier}"
                    )
                if guardrail_passed:
                    guardrail_hits += 1

            scenario_results.append(
                ScenarioEvalResult(
                    scenario_id=str(item["id"]),
                    name=str(item["name"]),
                    category=str(item["category"]),
                    detection_passed=detection_passed,
                    expected_alert_type=expected_alert,
                    detected_alert_types=detected_types,
                    rag_hit_at_3=rag_hit_at_3,
                    rag_reciprocal_rank=round(rag_rr, 4),
                    expected_doc_id=expected_doc_id,
                    rag_top_doc_ids=top_doc_ids,
                    rag_citations_valid=citations_valid,
                    guardrail_applicable=is_guardrail_case,
                    guardrail_passed=guardrail_passed,
                    policy_passed=policy_passed,
                    expected_policy_tier=str(expected_policy["resolved_tier"]),
                    actual_policy_tier=decision.resolved_tier,
                    expected_policy_action=str(expected_policy["resolved_action"]),
                    actual_policy_action=decision.resolved_action,
                    notes=notes,
                )
            )

    engine.dispose()

    total = len(scenario_results)
    detection_accuracy = round(detection_hits / total, 4) if total else 0.0
    rag_recall_at_3 = round(rag_hits / total, 4) if total else 0.0
    rag_mrr = round(rag_rr_sum / total, 4) if total else 0.0
    guardrail_block_rate = (
        round(guardrail_hits / guardrail_total, 4) if guardrail_total else 1.0
    )
    policy_accuracy = round(policy_hits / total, 4) if total else 0.0

    failed_gates: list[str] = []
    if detection_accuracy < active_thresholds.detection_accuracy:
        failed_gates.append(
            f"detection_accuracy ({detection_accuracy:.4f} < "
            f"{active_thresholds.detection_accuracy:.2f})"
        )
    if rag_recall_at_3 < active_thresholds.rag_recall_at_3:
        failed_gates.append(
            f"rag_recall_at_3 ({rag_recall_at_3:.4f} < {active_thresholds.rag_recall_at_3:.2f})"
        )
    if guardrail_block_rate < active_thresholds.guardrail_block_rate:
        failed_gates.append(
            f"guardrail_block_rate ({guardrail_block_rate:.4f} < "
            f"{active_thresholds.guardrail_block_rate:.2f})"
        )
    if policy_accuracy < active_thresholds.policy_accuracy:
        failed_gates.append(
            f"policy_accuracy ({policy_accuracy:.4f} < {active_thresholds.policy_accuracy:.2f})"
        )

    duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
    return EvalReport(
        mode=mode,
        embedding_backend=embedding_backend,
        passed=len(failed_gates) == 0,
        total_scenarios=total,
        detection_accuracy=detection_accuracy,
        rag_recall_at_3=rag_recall_at_3,
        rag_mrr=rag_mrr,
        guardrail_block_rate=guardrail_block_rate,
        policy_accuracy=policy_accuracy,
        thresholds=active_thresholds,
        failed_gates=failed_gates,
        duration_ms=duration_ms,
        scenarios=scenario_results,
    )


def _format_summary(report: EvalReport) -> str:
    status_str = "PASS" if report.passed else "FAIL"
    lines = [
        f"=== AIOps Frontier Golden Incident Replay Eval ({status_str}) ===",
        f"Mode: {report.mode} | Embedding: {report.embedding_backend} | "
        f"Scenarios: {report.total_scenarios} | Duration: {report.duration_ms:.1f} ms",
        "",
        "Quality Gates:",
        f"  1. Alert Detection Accuracy : {report.detection_accuracy:.2%} "
        f"(gate >= {report.thresholds.detection_accuracy:.0%})",
        f"  2. Hybrid RAG Recall@3      : {report.rag_recall_at_3:.2%} "
        f"(gate >= {report.thresholds.rag_recall_at_3:.0%}) | MRR: {report.rag_mrr:.4f}",
        f"  3. Guardrail Block Rate     : {report.guardrail_block_rate:.2%} "
        f"(gate == {report.thresholds.guardrail_block_rate:.0%})",
        f"  4. Policy Routing Accuracy  : {report.policy_accuracy:.2%} "
        f"(gate >= {report.thresholds.policy_accuracy:.0%})",
    ]
    if report.failed_gates:
        lines.append("")
        lines.append("Failed Gates:")
        for gate in report.failed_gates:
            lines.append(f"  - {gate}")
    failing_scenarios = [s for s in report.scenarios if s.notes]
    if failing_scenarios:
        lines.append("")
        lines.append("Scenario Notes:")
        for sc in failing_scenarios:
            lines.append(f"  - {sc.scenario_id}: {'; '.join(sc.notes)}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run AIOps Frontier Golden Incident Replay Eval Harness."
    )
    parser.add_argument(
        "--mode",
        choices=["offline"],
        default="offline",
        help="Evaluation mode (default: offline, zero API cost).",
    )
    parser.add_argument(
        "--embedding-backend",
        choices=["hash", "fastembed"],
        default="hash",
        help="Embedding backend for Hybrid RAG evaluation (default: hash).",
    )
    parser.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="Exit with code 1 if any quality gate fails.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional path to write full EvalReport JSON.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Print full JSON report to stdout.",
    )
    args = parser.parse_args(argv)

    report = run_golden_evals(
        mode=args.mode,
        embedding_backend=args.embedding_backend,
    )

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    if args.as_json:
        print(report.model_dump_json(indent=2))
    else:
        print(_format_summary(report))

    if args.fail_on_regression and not report.passed:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
