"""Initialize local PostgreSQL tables and verify database connectivity."""

import sys

from app.config import get_settings
from app.db import check_db_connection, init_db


def main() -> int:
    settings = get_settings()
    ok, err = check_db_connection()
    if not ok:
        print(f"[ERROR] Cannot connect to database ({settings.database_url}): {err}")
        return 1
    init_db()
    print(f"[OK] Database initialized successfully at {settings.database_url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
