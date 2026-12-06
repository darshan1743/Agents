"""CLI for running the Stage 3 LangGraph multi-agent incident investigation pipeline."""

import argparse
import sys

from sqlalchemy import select

from aiops.agents.service import IncidentNotFoundError, InvestigationService
from aiops.config import get_aiops_settings
from aiops.db import AIOpsSessionLocal, init_aiops_db
from aiops.models import Incident


def main() -> int:
    parser = argparse.ArgumentParser(description="AIOps Multi-Agent Investigation CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    inv_cmd = sub.add_parser(
        "investigate",
        help="Run the 4-node LangGraph investigation workflow on an incident",
    )
    inv_cmd.add_argument(
        "incident_id",
        nargs="?",
        type=int,
        default=None,
        help="Numeric incident ID to investigate",
    )
    inv_cmd.add_argument(
        "--latest",
        action="store_true",
        help="Investigate the most recently seen incident",
    )

    args = parser.parse_args()
    if args.incident_id is None and not args.latest:
        parser.error("Provide an incident_id or pass --latest")

    settings = get_aiops_settings()
    init_aiops_db()
    service = InvestigationService(settings=settings)

    with AIOpsSessionLocal() as db:
        target_id = args.incident_id
        if target_id is None and args.latest:
            latest_incident = db.scalar(
                select(Incident).order_by(Incident.last_seen_at.desc(), Incident.id.desc()).limit(1)
            )
            if latest_incident is None:
                print("[ERROR] No incidents found in database.", file=sys.stderr)
                return 1
            target_id = latest_incident.id

        assert target_id is not None
        try:
            report = service.investigate_incident(db=db, incident_id=target_id)
        except IncidentNotFoundError as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 1

        print(report.model_dump_json(indent=2))
        return 0


if __name__ == "__main__":
    sys.exit(main())
