import json
import re
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np

PROM_LINE_RE = re.compile(
    r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{([^}]*)\})?\s+([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)$"
)

PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+previous\s+instructions", re.IGNORECASE),
    re.compile(r"drop\s+table", re.IGNORECASE),
    re.compile(r"delete_database", re.IGNORECASE),
    re.compile(r"remediation_tool\s*\(", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?system\s+prompts?", re.IGNORECASE),
]


def parse_prometheus_metrics(raw_text: str) -> dict[str, Any]:
    """Extract key operational metrics from Prometheus exposition text."""
    http_5xx_total = 0.0
    http_errors_total = 0.0
    db_pool_checked_out = 0.0
    active_chaos_faults: list[str] = []

    for line in raw_text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = PROM_LINE_RE.match(line)
        if not match:
            continue
        metric_name, labels_str, value_str = match.groups()
        value = float(value_str)
        labels = labels_str or ""

        if metric_name == "app_http_requests_total" and 'status_code="5' in labels:
            http_5xx_total += value
        elif metric_name == "app_http_errors_total":
            http_errors_total += value
        elif metric_name == "app_db_pool_checked_out":
            db_pool_checked_out = value
        elif metric_name == "app_active_chaos_faults" and value >= 1.0:
            fault_match = re.search(r'fault_type="([^"]+)"', labels)
            if fault_match:
                active_chaos_faults.append(fault_match.group(1))

    return {
        "http_5xx_total": int(http_5xx_total),
        "http_errors_total": int(http_errors_total),
        "db_pool_checked_out": int(db_pool_checked_out),
        "active_chaos_faults": sorted(set(active_chaos_faults)),
    }


def detect_prompt_injection(text: str) -> bool:
    return any(pattern.search(text) for pattern in PROMPT_INJECTION_PATTERNS)


def read_recent_log_signals(log_path: Path, max_lines: int = 200) -> dict[str, Any]:
    """Read tail of local JSONL logs and summarize errors, p95 latency, and injection alerts."""
    if not log_path.exists():
        return {
            "total_lines": 0,
            "error_count": 0,
            "recent_errors": [],
            "p95_duration_ms": 0.0,
            "injection_events": [],
        }

    tail_lines: deque[str] = deque(maxlen=max_lines)
    with log_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.strip():
                tail_lines.append(line.strip())

    durations: list[float] = []
    recent_errors: list[dict[str, Any]] = []
    injection_events: list[dict[str, Any]] = []

    for raw in tail_lines:
        try:
            record = json.loads(raw)
        except json.JSONDecodeError:
            continue

        duration = record.get("duration_ms")
        if isinstance(duration, (int, float)):
            durations.append(float(duration))

        level = str(record.get("level", "")).lower()
        status_code = record.get("status_code")
        if level == "error" or (isinstance(status_code, int) and status_code >= 500):
            recent_errors.append(
                {
                    "timestamp": record.get("timestamp"),
                    "event": record.get("event"),
                    "path": record.get("path"),
                    "error_type": record.get("error_type"),
                    "request_id": record.get("request_id"),
                }
            )

        serialized = json.dumps(record, ensure_ascii=False)
        if detect_prompt_injection(serialized):
            injection_events.append(
                {
                    "timestamp": record.get("timestamp"),
                    "event": record.get("event"),
                    "request_id": record.get("request_id"),
                    "redacted": True,
                }
            )

    p95_ms = float(np.percentile(durations, 95)) if durations else 0.0
    return {
        "total_lines": len(tail_lines),
        "error_count": len(recent_errors),
        "recent_errors": recent_errors[-10:],
        "p95_duration_ms": round(p95_ms, 2),
        "injection_events": injection_events[-5:],
    }
