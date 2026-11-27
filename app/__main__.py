"""``python -m app study ...``: the same command line as ``spc-analyzer``."""

from __future__ import annotations

import sys

try:
    from app.cli import main
except KeyboardInterrupt:  # Ctrl+C while the command line loads: as app.cli does it
    try:
        sys.stderr.write("Interrupted.\n")
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    raise SystemExit(130) from None

if __name__ == "__main__":
    raise SystemExit(main())
