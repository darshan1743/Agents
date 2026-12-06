"""Initialize local PostgreSQL tables for both Target Service and AIOps Control Plane."""

import sys

from aiops.db import init_aiops_db
from app.config import get_settings
from app.db import check_db_connection, init_db


def main() -> int:
    settings = get_settings()
    ok, err = check_db_connection()
    if not ok:
        print(f"[ERROR] Cannot connect to database ({settings.database_url}): {err}")
        return 1
    init_db()
    init_aiops_db()
    print(f"[OK] Target + AIOps database tables initialized at {settings.database_url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
