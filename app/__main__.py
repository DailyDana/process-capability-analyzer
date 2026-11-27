"""``python -m app study ...``: the same command line as ``spc-analyzer``."""

from __future__ import annotations

from app.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
