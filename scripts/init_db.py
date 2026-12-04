"""Database initialization script."""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import init_db, get_db_path


def main() -> None:
    db_path = get_db_path()
    print(f"Initializing database at: {db_path.resolve()}")
    init_db()
    print("Database schema and indexes created successfully.")


if __name__ == "__main__":
    main()
