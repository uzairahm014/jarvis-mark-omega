"""Windowless launcher for Windows shortcuts and the packaged executable."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Frozen builds reuse this executable as the isolated plugin worker process.
if "--plugin-worker" in sys.argv:
    from app.plugins.worker import main as worker_main

    raise SystemExit(worker_main())

from app.main import main

if __name__ == "__main__":
    raise SystemExit(main())
