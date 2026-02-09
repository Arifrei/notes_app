import argparse
import sys
from pathlib import Path

from flask import Flask


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402
from models.database import close_db, get_db, init_db  # noqa: E402


def run_migration() -> None:
    app = Flask(__name__)
    app.config.from_object(Config)
    app.teardown_appcontext(close_db)

    with app.app_context():
        init_db()
        db = get_db()
        if db.backend == "sqlite":
            target = app.config.get("DATABASE_PATH")
        else:
            target = app.config.get("DATABASE_URL")

    print(f"Database migration complete. backend={db.backend} target={target}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Initialize or migrate database schema using current .env configuration."
    )
    parser.parse_args()

    try:
        run_migration()
        return 0
    except Exception as exc:
        print(f"Migration failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
