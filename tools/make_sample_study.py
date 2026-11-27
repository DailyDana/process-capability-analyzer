"""Regenerate the synthetic example workbook ``examples/study_shaft.xlsx``.

This is a developer tool, not part of the application:

    python tools/make_sample_study.py                      # rewrites examples/study_shaft.xlsx
    python tools/make_sample_study.py --out some/file.xlsx

All the data is synthetic: it is drawn from a random generator with a fixed
seed and describes no real part, customer or company. The measurements are a
turned shaft, 25 subgroups of 5 consecutive parts (125 rows), in production
order. The tests (``tests/test_sample_study.py``) run this script again and
compare the cells with the workbook in the repository, so the file cannot
drift from the script.

The workbook has a ``Data`` sheet (one column per characteristic) and a
``Specs`` sheet (one row per characteristic). Each characteristic is built to
show one status of the study report:

* ``Ø25 h6 çap`` (mm): centred and tight; the study calls it capable.
* ``Boy 120`` (mm): spread is small, but the mean sits off the nominal, so the
  index falls into the marginal band. One blank cell in the middle of the
  column leaves out its whole subgroup (the aligned-subgroup rule).
* ``Kanal genişliği 8`` (mm): in control, but the variation is too large for
  the tolerance; not capable.
* ``Yatak çapı Ø30`` (mm): the mean shifts half way through the run; the chart
  flags it and the study calls the process unstable, whatever its indices.
* ``Yüzey pürüzlülüğü Ra`` (µm): upper limit only, right-skewed readings (as
  roughness usually is); capable on paper, with a normality warning.
* ``Sertlik`` (HRC): individual readings (subgroup size 1, I-MR). A few cells
  are blank or hold text, as in a real shop-floor sheet; they are left out
  with a note.
* ``Eş eksenlilik`` (mm): has a row in ``Specs`` but no column in ``Data``
  (the measurement was never taken), so the report lists it as not analysed.

The noise of every column is drawn in a fixed order and then shifted and
scaled, so changing the parameters of one column does not move the others.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional, Sequence

import numpy as np
from openpyxl import Workbook

SEED = 20261127
SUBGROUPS = 25
SUBGROUP_SIZE = 5
ROWS = SUBGROUPS * SUBGROUP_SIZE

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "examples" / "study_shaft.xlsx"

#: Data sheet column order.
COLUMNS = (
    "Ø25 h6 çap",
    "Boy 120",
    "Kanal genişliği 8",
    "Yatak çapı Ø30",
    "Yüzey pürüzlülüğü Ra",
    "Sertlik",
)

#: Draws thrown away before each column's noise is drawn. A control chart of a
#: short series raises a false alarm now and then, so the sample is drawn so
#: that the columns meant to be in control stay quiet: for the columns that
#: need it, the start of the noise was moved until the chart has no signal, the
#: nearest point is at least 5% of the half-width (UCL - CL) away from a control
#: limit and every Cp, Cpk, Pp and Ppk is at least 0.05 away from the 1.00, 1.33 and
#: 1.67 bands (the other columns were settled in the same order, as every
#: change moves the draws after it). The thresholds of the application were
#: not touched. Do not change a value without checking all statuses again.
BURN = {
    "Ø25 h6 çap": 0,
    "Boy 120": 0,
    "Kanal genişliği 8": 0,
    "Yatak çapı Ø30": 0,
    "Yüzey pürüzlülüğü Ra": 43,
    "Sertlik": 414,
}

#: Specs sheet: name, unit, LSL, USL, nominal, subgroup size.
SPEC_HEADER = ("Characteristic", "Unit", "LSL", "USL", "Nominal", "Subgroup size")
SPECS = (
    ("Ø25 h6 çap", "mm", 24.987, 25.000, 24.9935, 5),
    ("Boy 120", "mm", 119.9, 120.1, 120.0, 5),
    ("Kanal genişliği 8", "mm", 8.00, 8.10, 8.05, 5),
    ("Yatak çapı Ø30", "mm", 29.980, 30.020, 30.000, 5),
    ("Yüzey pürüzlülüğü Ra", "µm", None, 1.6, None, 5),
    ("Sertlik", "HRC", 58.0, 62.0, 60.0, 1),
    ("Eş eksenlilik", "mm", None, 0.05, None, 5),
)

#: Zero-based row of the single blank cell in the middle of ``Boy 120``.
BOY_BLANK_ROW = 62
#: Zero-based rows of the hardness cells that are blank or hold text.
SERTLIK_BLANK_ROWS = (17, 94)
SERTLIK_TEXT_ROWS = {41: "n/a", 108: "ölçülmedi"}


def build_columns() -> dict[str, list]:
    """The ``Data`` sheet: column name -> 125 cell values (None is a blank cell)."""
    rng = np.random.default_rng(SEED)
    # Standardised noise, drawn column by column in a fixed order.
    z: dict[str, np.ndarray] = {}
    for name in COLUMNS:
        rng.standard_normal(BURN[name])
        if name == "Yüzey pürüzlülüğü Ra":
            z[name] = rng.gamma(shape=5.0, scale=1.0, size=ROWS)    # right-skewed
        else:
            z[name] = rng.standard_normal(ROWS)
    index = np.arange(ROWS)

    shaft = 24.9935 + 0.0011 * z["Ø25 h6 çap"]
    length = 120.040 + 0.020 * z["Boy 120"]
    slot = 8.050 + 0.026 * z["Kanal genişliği 8"]
    shift = np.where(index >= 70, 0.0045, 0.0)              # step at row 71
    bearing = 30.000 + shift + 0.0032 * z["Yatak çapı Ø30"]
    roughness = 0.33 + 0.080 * z["Yüzey pürüzlülüğü Ra"]    # gamma: mean 0.73, skewed
    hardness = 60.0 + 0.40 * z["Sertlik"]

    # Rounding to the gauge's resolution. The two bore and shaft diameters have a
    # spread of a few micrometres, so they are recorded to 0.1 um (4 decimals):
    # at 1 um (3 decimals) 125 readings would take only a handful of different
    # values, and a normality test would reject that step pattern, which says
    # something about the rounding and nothing about the process.
    data: dict[str, list] = {
        "Ø25 h6 çap": [round(float(v), 4) for v in shaft],
        "Boy 120": [round(float(v), 3) for v in length],
        "Kanal genişliği 8": [round(float(v), 3) for v in slot],
        "Yatak çapı Ø30": [round(float(v), 4) for v in bearing],
        "Yüzey pürüzlülüğü Ra": [round(float(v), 2) for v in roughness],
        "Sertlik": [round(float(v), 1) for v in hardness],
    }
    data["Boy 120"][BOY_BLANK_ROW] = None
    for row in SERTLIK_BLANK_ROWS:
        data["Sertlik"][row] = None
    for row, text in SERTLIK_TEXT_ROWS.items():
        data["Sertlik"][row] = text
    return data


def build_workbook() -> Workbook:
    book = Workbook()
    sheet = book.active
    sheet.title = "Data"
    data = build_columns()
    sheet.append(list(COLUMNS))
    for row in range(ROWS):
        sheet.append([data[name][row] for name in COLUMNS])
    specs = book.create_sheet("Specs")
    specs.append(list(SPEC_HEADER))
    for spec in SPECS:
        specs.append(list(spec))
    return book


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Write the synthetic example study workbook.")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="output file (default: %(default)s)")
    args = parser.parse_args(argv)
    out = Path(args.out)
    build_workbook().save(out)
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
