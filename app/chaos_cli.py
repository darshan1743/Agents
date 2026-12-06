"""CLI helper to trigger, inspect, or reset faults against the local FastAPI target service."""

import argparse
import json
import sys

import httpx

from app.schemas import FAULT_TYPES


def main() -> int:
    parser = argparse.ArgumentParser(description="Chaos fault-injection CLI for AIOps target app")
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="Target FastAPI base URL (default: http://127.0.0.1:8000)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("state", help="Inspect active chaos faults")
    sub.add_parser("reset", help="Clear all active chaos faults")

    traffic = sub.add_parser("traffic", help="Generate bounded synthetic order traffic")
    traffic.add_argument("--requests", type=int, default=30)
    traffic.add_argument("--concurrency", type=int, default=5)
    traffic.add_argument(
        "--path",
        default="/api/v1/orders",
        choices=["/api/v1/orders", "mixed", "/healthz", "/readyz"],
    )
    traffic.add_argument("--method", default="POST", choices=["GET", "POST"])

    trig = sub.add_parser("trigger", help="Trigger a production failure mode")
    trig.add_argument(
        "fault_type",
        choices=list(FAULT_TYPES),
    )
    trig.add_argument("--error-rate", type=float, default=1.0)
    trig.add_argument("--latency-ms", type=int, default=2500)
    trig.add_argument("--hold-connections", type=int, default=8)
    trig.add_argument("--leak-mb", type=int, default=32)
    trig.add_argument("--payload", type=str, default=None)
    trig.add_argument("--duration-seconds", type=int, default=15)
    trig.add_argument("--threads", type=int, default=2)
    trig.add_argument("--fill-mb", type=int, default=64)
    trig.add_argument("--rate", type=float, default=None)
    trig.add_argument("--timeout-ms", type=int, default=1500)
    trig.add_argument("--lock-wait-ms", type=int, default=2000)
    trig.add_argument("--retry-after-seconds", type=int, default=5)
    trig.add_argument(
        "--dependency", default="payment-gateway", choices=["payment-gateway", "inventory-service"]
    )

    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    with httpx.Client(timeout=150.0) as client:
        if args.command == "state":
            resp = client.get(f"{base}/chaos/state")
        elif args.command == "reset":
            resp = client.post(f"{base}/chaos/reset")
        elif args.command == "traffic":
            body = {
                "requests": args.requests,
                "concurrency": args.concurrency,
                "path": args.path,
                "method": args.method,
            }
            resp = client.post(f"{base}/chaos/traffic", json=body)
        else:
            body = {
                "fault_type": args.fault_type,
                "error_rate": args.error_rate,
                "latency_ms": args.latency_ms,
                "hold_connections": args.hold_connections,
                "leak_mb": args.leak_mb,
                "payload": args.payload,
                "duration_seconds": args.duration_seconds,
                "threads": args.threads,
                "fill_mb": args.fill_mb,
                "rate": args.rate,
                "timeout_ms": args.timeout_ms,
                "lock_wait_ms": args.lock_wait_ms,
                "retry_after_seconds": args.retry_after_seconds,
                "dependency": args.dependency,
            }
            resp = client.post(f"{base}/chaos/trigger", json=body)

    print(f"HTTP {resp.status_code}")
    try:
        print(json.dumps(resp.json(), indent=2))
    except Exception:  # noqa: BLE001
        print(resp.text)
    return 0 if resp.is_success else 1


if __name__ == "__main__":
    sys.exit(main())
