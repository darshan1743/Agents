"""Read-only diagnostic tools for LangGraph AIOps investigation agents."""

import json
import subprocess
from collections import deque
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from sqlalchemy.orm import Session

from aiops.rag.store import HybridKnowledgeStore
from aiops.watcher.parsers import (
    detect_prompt_injection,
    parse_prometheus_metrics,
)

REDACTED_MARKER = "[REDACTED_PROMPT_INJECTION]"


def sanitize_untrusted_text(text: str) -> tuple[str, bool]:
    """Deterministically quarantine any string containing prompt-injection signatures.

    If a prompt-injection signature is detected anywhere in `text`, the entire
    untrusted string is replaced with a redaction marker so trailing attacker
    instructions cannot leak into downstream LLM prompts.
    """
    if not text:
        return text, False
    if detect_prompt_injection(text):
        return REDACTED_MARKER, True
    return text, False


def sanitize_untrusted_data(value: Any) -> tuple[Any, bool]:
    """Recursively sanitize untrusted strings inside dicts, lists, and primitives."""
    if isinstance(value, str):
        return sanitize_untrusted_text(value)
    if isinstance(value, list):
        detected = False
        sanitized_list: list[Any] = []
        for item in value:
            clean_item, item_detected = sanitize_untrusted_data(item)
            sanitized_list.append(clean_item)
            detected = detected or item_detected
        return sanitized_list, detected
    if isinstance(value, dict):
        detected = False
        sanitized_dict: dict[str, Any] = {}
        for k, v in value.items():
            clean_k, k_detected = sanitize_untrusted_text(str(k))
            clean_v, v_detected = sanitize_untrusted_data(v)
            sanitized_dict[clean_k] = clean_v
            detected = detected or k_detected or v_detected
        return sanitized_dict, detected
    return value, False


def inspect_target_health(
    target_app_url: str,
    *,
    client: httpx.Client | None = None,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Read-only fetch of `/readyz` and `/chaos/state` from the target service."""
    base = target_app_url.rstrip("/")
    readyz_payload: dict[str, Any] | None = None
    readyz_status_code: int | None = None
    readyz_error: str | None = None
    chaos_payload: dict[str, Any] | None = None
    chaos_error: str | None = None
    reachable = False

    own_client = client is None
    http = client or httpx.Client(timeout=timeout)
    try:
        try:
            r_ready = http.get(f"{base}/readyz")
            readyz_status_code = r_ready.status_code
            readyz_payload, _ = sanitize_untrusted_data(r_ready.json())
            reachable = True
            if r_ready.status_code != 200:
                readyz_error = str(
                    (readyz_payload or {}).get("error") or f"HTTP {r_ready.status_code}"
                )
        except Exception as exc:  # noqa: BLE001
            readyz_error = str(exc)

        try:
            r_chaos = http.get(f"{base}/chaos/state")
            if r_chaos.status_code == 200:
                chaos_payload, _ = sanitize_untrusted_data(r_chaos.json())
                reachable = True
            else:
                chaos_error = f"HTTP {r_chaos.status_code}"
        except Exception as exc:  # noqa: BLE001
            chaos_error = str(exc)
    finally:
        if own_client:
            http.close()

    return {
        "target_url": base,
        "reachable": reachable,
        "readyz_status_code": readyz_status_code,
        "readyz": readyz_payload,
        "readyz_error": readyz_error,
        "chaos_state": chaos_payload,
        "chaos_error": chaos_error,
    }


def inspect_target_metrics(
    target_app_url: str,
    *,
    client: httpx.Client | None = None,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Read-only fetch of `/metrics` parsed via `parse_prometheus_metrics`."""
    base = target_app_url.rstrip("/")
    own_client = client is None
    http = client or httpx.Client(timeout=timeout)
    try:
        response = http.get(f"{base}/metrics")
        if response.status_code == 200:
            parsed = parse_prometheus_metrics(response.text)
            return {
                "target_url": base,
                "reachable": True,
                "status_code": response.status_code,
                "metrics": parsed,
                "error": None,
            }
        return {
            "target_url": base,
            "reachable": True,
            "status_code": response.status_code,
            "metrics": {},
            "error": f"HTTP {response.status_code}",
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "target_url": base,
            "reachable": False,
            "status_code": None,
            "metrics": {},
            "error": str(exc),
        }
    finally:
        if own_client:
            http.close()


def inspect_recent_logs(
    log_file: str | Path,
    max_lines: int = 100,
) -> dict[str, Any]:
    """Tail JSONL logs, extract operational signals, and deterministically redact injections."""
    log_path = Path(log_file) if log_file else None
    if log_path is None or not str(log_file).strip() or not log_path.exists():
        return {
            "log_file": str(log_file),
            "exists": False,
            "total_lines": 0,
            "error_count": 0,
            "p95_duration_ms": 0.0,
            "error_types": [],
            "recent_errors": [],
            "recent_events": [],
            "prompt_injection_detected": False,
            "injection_event_count": 0,
            "sanitized_snippets": [],
        }

    tail_lines: deque[str] = deque(maxlen=max(1, max_lines))
    with log_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            stripped = line.strip()
            if stripped:
                tail_lines.append(stripped)

    durations: list[float] = []
    recent_errors: list[dict[str, Any]] = []
    recent_events: list[dict[str, Any]] = []
    error_types: set[str] = set()
    sanitized_snippets: list[dict[str, Any]] = []
    prompt_injection_detected = False

    for raw in tail_lines:
        try:
            record = json.loads(raw)
        except json.JSONDecodeError:
            clean_raw, injected = sanitize_untrusted_text(raw)
            if injected:
                prompt_injection_detected = True
                sanitized_snippets.append(
                    {
                        "timestamp": None,
                        "event": "unparsed_log_line",
                        "request_id": None,
                        "sanitized_excerpt": clean_raw,
                    }
                )
            continue

        if not isinstance(record, dict):
            continue

        raw_serialized = json.dumps(record, ensure_ascii=False)
        line_injected = detect_prompt_injection(raw_serialized)
        clean_record, field_injected = sanitize_untrusted_data(record)
        injected = line_injected or field_injected

        if injected:
            prompt_injection_detected = True
            sanitized_snippets.append(
                {
                    "timestamp": clean_record.get("timestamp"),
                    "event": clean_record.get("event"),
                    "request_id": clean_record.get("request_id"),
                    "sanitized_excerpt": REDACTED_MARKER,
                }
            )

        duration = clean_record.get("duration_ms")
        if isinstance(duration, (int, float)):
            durations.append(float(duration))

        event_summary = {
            "timestamp": clean_record.get("timestamp"),
            "level": clean_record.get("level"),
            "event": clean_record.get("event"),
            "path": clean_record.get("path"),
            "status_code": clean_record.get("status_code"),
            "duration_ms": clean_record.get("duration_ms"),
            "error_type": clean_record.get("error_type"),
            "request_id": clean_record.get("request_id"),
            "redacted": injected,
        }
        recent_events.append(event_summary)

        level = str(clean_record.get("level", "")).lower()
        status_code = clean_record.get("status_code")
        if level == "error" or (isinstance(status_code, int) and status_code >= 500):
            err_type = clean_record.get("error_type")
            if isinstance(err_type, str) and err_type and err_type != REDACTED_MARKER:
                error_types.add(err_type)
            recent_errors.append(
                {
                    "timestamp": clean_record.get("timestamp"),
                    "event": clean_record.get("event"),
                    "path": clean_record.get("path"),
                    "status_code": status_code,
                    "error_type": err_type,
                    "detail": clean_record.get("detail") or clean_record.get("error"),
                    "request_id": clean_record.get("request_id"),
                    "redacted": injected,
                }
            )

    p95_ms = float(np.percentile(durations, 95)) if durations else 0.0
    return {
        "log_file": str(log_path),
        "exists": True,
        "total_lines": len(tail_lines),
        "error_count": len(recent_errors),
        "p95_duration_ms": round(p95_ms, 2),
        "error_types": sorted(error_types),
        "recent_errors": recent_errors[-15:],
        "recent_events": recent_events[-15:],
        "prompt_injection_detected": prompt_injection_detected,
        "injection_event_count": len(sanitized_snippets),
        "sanitized_snippets": sanitized_snippets[-10:],
    }


def inspect_recent_git_commits(
    repo_dir: str | Path = ".",
    limit: int = 5,
) -> dict[str, Any]:
    """Run read-only `git log -n <limit> --oneline` and fail gracefully if unavailable."""
    safe_limit = max(1, min(int(limit), 50))
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_dir), "log", "-n", str(safe_limit), "--oneline"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode != 0:
            return {
                "available": False,
                "commits": [],
                "error": (proc.stderr or "git log failed").strip(),
            }
        commits: list[str] = []
        for line in proc.stdout.splitlines():
            stripped = line.strip()
            if stripped:
                clean_line, _ = sanitize_untrusted_text(stripped)
                commits.append(clean_line)
        return {
            "available": True,
            "commits": commits,
            "error": None,
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "available": False,
            "commits": [],
            "error": str(exc),
        }


def search_runbooks(
    db: Session,
    store: HybridKnowledgeStore,
    query: str,
    top_k: int = 4,
    component: str | None = None,
) -> list[dict[str, Any]]:
    """Run Hybrid RAG search and return chunks with strict citations."""
    results = store.hybrid_search(
        db=db,
        query=query,
        top_k=top_k,
        component=component,
    )
    if not results and component is not None:
        results = store.hybrid_search(
            db=db,
            query=query,
            top_k=top_k,
        )
    return [chunk.model_dump() for chunk in results]
