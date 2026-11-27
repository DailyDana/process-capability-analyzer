"""Packaging metadata in ``pyproject.toml`` (Task 5).

Checked from the text (no ``tomllib``: the project supports Python 3.10) and
without installing anything: the core dependencies match ``requirements.txt``,
Streamlit is only an extra, the console script points at an importable
function, and importing the command line does not load Streamlit.
"""

from __future__ import annotations

import importlib
import re
import subprocess
import sys
from pathlib import Path

import app

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def _section(name: str) -> str:
    """The body of ``[name]`` up to the next table header."""
    match = re.search(rf"^\[{re.escape(name)}\]\s*$(.*?)(?=^\[|\Z)", PYPROJECT, re.M | re.S)
    assert match, f"[{name}] missing from pyproject.toml"
    return match.group(1)


def _array(body: str, key: str) -> list[str]:
    match = re.search(rf"^{re.escape(key)}\s*=\s*\[(.*?)\]", body, re.M | re.S)
    assert match, f"{key} missing"
    return re.findall(r'"([^"]+)"', re.sub(r"#[^\n]*", "", match.group(1)))


def _name(requirement: str) -> str:
    return re.split(r"[<>=!~;\[ ]", requirement, maxsplit=1)[0].strip().lower()


def _requirements() -> dict[str, str]:
    """``requirements.txt`` as name -> requirement (comments dropped)."""
    out = {}
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            out[_name(line)] = line.replace(" ", "")
    return out


CORE = _array(_section("project"), "dependencies")
EXTRAS = _section("project.optional-dependencies")


def test_core_dependencies_are_the_requirements_with_the_same_bounds():
    reqs = _requirements()
    assert [_name(r) for r in CORE] == ["numpy", "scipy", "pandas", "openpyxl", "matplotlib",
                                        "reportlab"]
    for requirement in CORE:
        assert _name(requirement) in reqs, requirement
        assert requirement.replace(" ", "") == reqs[_name(requirement)]


def test_streamlit_is_not_a_core_dependency():
    assert "streamlit" not in {_name(r) for r in CORE}


def test_extras_match_the_requirements():
    reqs = _requirements()
    ui = _array(EXTRAS, "ui")
    dev = _array(EXTRAS, "dev")
    assert ui == [reqs["streamlit"]]
    assert [r.replace(" ", "") for r in dev] == [reqs["pytest"], reqs["pypdf"]]
    assert set(reqs) == {_name(r) for r in CORE + ui + dev}  # nothing left out


def test_console_script_target_is_importable():
    scripts = _section("project.scripts")
    match = re.search(r'^spc-analyzer\s*=\s*"([\w.]+):(\w+)"', scripts, re.M)
    assert match, "spc-analyzer script missing"
    module = importlib.import_module(match.group(1))
    assert callable(getattr(module, match.group(2)))
    assert (match.group(1), match.group(2)) == ("app.cli", "main")


def test_version_is_unchanged():
    assert re.search(r'^version\s*=\s*"0\.5\.0"\s*$', _section("project"), re.M)
    assert app.__version__ == "0.5.0"


def test_importing_the_cli_does_not_load_streamlit():
    result = subprocess.run(
        [sys.executable, "-c", "import sys, app.cli; assert 'streamlit' not in sys.modules"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=300,
    )
    assert result.returncode == 0, result.stderr
