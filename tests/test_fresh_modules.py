"""Stale ``app`` modules are dropped after a push (app.ui.fresh_modules)."""

from __future__ import annotations

import os
import sys
import time

import pytest

import app
from app.ui import fresh_modules
from app.ui.fresh_modules import drop_stale_app_modules, newest_source_mtime


@pytest.fixture
def saved_modules():
    """Put every ``app`` module back after the test, whatever it removed."""
    before = {n: m for n, m in sys.modules.items() if n == "app" or n.startswith("app.")}
    stamp = app._IMPORTED_AT
    yield
    for name in [n for n in sys.modules if n == "app" or n.startswith("app.")]:
        del sys.modules[name]
    sys.modules.update(before)
    app._IMPORTED_AT = stamp


def test_package_records_its_import_time():
    assert isinstance(app._IMPORTED_AT, float) and app._IMPORTED_AT <= time.time()


def test_newest_source_mtime(tmp_path):
    assert newest_source_mtime(tmp_path) == 0.0
    (tmp_path / "a.py").write_text("x = 1\n")
    (tmp_path / "b.txt").write_text("not python\n")
    os.utime(tmp_path / "b.txt", (2e9, 2e9))
    assert newest_source_mtime(tmp_path) == pytest.approx((tmp_path / "a.py").stat().st_mtime)


def test_current_code_is_kept(tmp_path, saved_modules):
    source = tmp_path / "m.py"
    source.write_text("x = 1\n")
    os.utime(source, (1_000_000.0, 1_000_000.0))
    app._IMPORTED_AT = 2_000_000.0
    assert drop_stale_app_modules(tmp_path) == []
    assert "app.services.analysis" in sys.modules or "app" in sys.modules


def test_a_source_newer_than_the_import_drops_every_app_module(tmp_path, saved_modules):
    import app.services.analysis  # noqa: F401  (make sure a sibling package is loaded)

    source = tmp_path / "m.py"
    source.write_text("x = 1\n")
    app._IMPORTED_AT = source.stat().st_mtime - 10.0
    removed = drop_stale_app_modules(tmp_path)
    assert "app" in removed and "app.services.analysis" in removed
    assert fresh_modules.__name__ not in removed  # the running check stays
    assert not any(n == "app" or (n.startswith("app.") and n != fresh_modules.__name__) for n in sys.modules)
    # the next import reads the code on disk and records a new time
    import app as reloaded
    assert reloaded._IMPORTED_AT >= source.stat().st_mtime - 10.0


def test_a_package_without_the_timestamp_counts_as_stale(tmp_path, saved_modules):
    del app._IMPORTED_AT
    (tmp_path / "m.py").write_text("x = 1\n")
    assert "app" in drop_stale_app_modules(tmp_path)


def test_nothing_loaded_nothing_to_do(tmp_path, saved_modules):
    for name in [n for n in sys.modules if n == "app" or n.startswith("app.")]:
        del sys.modules[name]
    assert drop_stale_app_modules(tmp_path) == []


def test_entry_script_loads_new_code_after_a_push(saved_modules):
    """The hosted-app failure: pages ran new code against modules kept from before."""
    from pathlib import Path

    from streamlit.testing.v1 import AppTest

    entry = str(Path(__file__).resolve().parent.parent / "app" / "ui" / "streamlit_app.py")
    at = AppTest.from_file(entry, default_timeout=90).run()
    assert not at.exception
    import app.services.analysis as before

    sys.modules["app"]._IMPORTED_AT = 0.0  # as if every source file changed since the import
    at.run()
    assert not at.exception, at.exception
    assert sys.modules["app.services.analysis"] is not before
