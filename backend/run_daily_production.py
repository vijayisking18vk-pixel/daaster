"""Standalone script for Windows Task Scheduler daily DAASTER production."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core.config import settings
from app.core.database import init_db
from app.services.automation_runner import run_production_cycle


def main() -> int:
    settings.ensure_directories()
    init_db()
    result = run_production_cycle(force=False)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
