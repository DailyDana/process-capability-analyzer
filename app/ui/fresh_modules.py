"""Drop ``app`` modules that are older than their source files.

Streamlit reloads a changed module only when it lies under the folder of the
main script (``app/ui``). On Streamlit Community Cloud a push therefore left
``app.services``, ``app.spc`` and the other packages in memory as they were
when the process started, while the pages already ran the new code. Twice that
made every analysis fail with a ``TypeError`` (a page passing a field that the
old ``AnalysisRequest`` did not have) until the app was rebooted by hand.

:func:`drop_stale_app_modules` runs at the top of the entry script on every
rerun. ``app/__init__.py`` records when the package was imported; if any
``.py`` file under ``app/`` has been modified since, every ``app`` module is
removed from ``sys.modules`` so the pages import the code on disk. All of them
go, not only the changed ones, so no old class is mixed with new ones.
"""

from __future__ import annotations

import sys
from pathlib import Path

_APP_DIR = Path(__file__).resolve().parent.parent


def newest_source_mtime(root: Path = _APP_DIR) -> float:
    """Latest modification time of a ``.py`` file under ``root`` (0 if none)."""
    newest = 0.0
    for path in root.rglob("*.py"):
        try:
            newest = max(newest, path.stat().st_mtime)
        except OSError:  # a file removed while we look
            continue
    return newest


def drop_stale_app_modules(root: Path = _APP_DIR) -> list[str]:
    """Remove every ``app`` module if the source changed after the import.

    Returns the names removed (empty when the loaded code is current). A
    package imported without the timestamp (a process started before this
    check existed) counts as stale. This module itself is kept: the caller is
    running it.
    """
    package = sys.modules.get("app")
    if package is None:
        return []
    loaded_at = getattr(package, "_IMPORTED_AT", None)
    if isinstance(loaded_at, float) and newest_source_mtime(root) <= loaded_at:
        return []
    names = [n for n in sys.modules if (n == "app" or n.startswith("app.")) and n != __name__]
    for name in names:
        del sys.modules[name]
    return names
