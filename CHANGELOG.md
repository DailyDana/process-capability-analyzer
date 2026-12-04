# Changelog

## 0.6.0 (2026-12-04)

### Changed
- Exclusion notes in a study report cite the rows of the sheet (`Row 64`,
  `Rows 62-66`), as the warnings from reading the file do, instead of 0-based
  data positions; a unit row under the header is counted. Chart points and
  rule violations still number the chart points. The capability page keeps
  its 0-based numbering, which matches its data preview.

### Fixed
- The hosted demo reloads every `app` module whose source changed since the
  process imported it (`app/ui/fresh_modules.py`). Streamlit reloads only
  modules under `app/ui`, so after a push the pages ran against the old
  analysis modules and every analysis failed with a `TypeError` until the app
  was rebooted.

### Fixed (study, before the first release)
- A unit row under the data header no longer shifts every subgroup by one
  row; it is read as units, with a warning.
- A unit in a tolerance header (`Tolerans (µm)`) is never dropped: lengths are
  converted, units without a conversion are not analysed with the reason.
  Without a unit column the unit comes from the nominal or tolerance header
  (`Tolerance (mm)`), with a warning; a µm tolerance next to a nominal without
  a unit is not analysed.
- A formula limit without a stored result in `Specs` makes the characteristic
  not analysed instead of quietly one-sided.
- Loader warnings are ordered by importance before the console (20) and the
  report (200) cut them, and the console only says "see the report" when the
  report has them.
- The summary notes a small sample (`small sample (n = N)`); console indices
  have no thousands separator; names match after NFC normalisation; sheet
  names fold the Turkish dotted and dotless i.
- `N°`/`N.`/`N (sıra)` columns are not read as the subgroup size; a lower
  tolerance with an explicit `+` is not guessed; separators the data lines
  never use are not chosen from the header; a blank first line of a CSV no
  longer breaks it; a nominal on a limit and notes about the specification
  file are reported; overflowing derived limits are a row error.
- Command line: an empty `--out`/`--summary`/`--specs` is an error; a study
  with nothing analysed exits 1; a path with a NUL byte is a plain error; the
  summary CSV is built before the report is written; an empty title falls back
  to the default and empty cover fields are left out.

### Added
- **Example data on the capability page**: a third data source loads one of
  three bundled datasets (piston rings Phase I; piston rings with limits from
  the first 25 subgroups; a synthetic individuals series) and presets the chart,
  subgroup size, specification limits and limit source. It never replaces data
  the user loaded without asking.
- **Capability study for several characteristics**: a service that analyses every
  column of a wide table against its own specification row with the existing
  engine (same numbers as a single analysis), classifies each characteristic
  (not analysed, not assessable, unstable, not capable, marginal, capable) and
  ranks them worst first. Subgroups are aligned to the sheet's row blocks: a
  blank cell leaves out its whole subgroup, and the left-out blocks are reported.
- **Study file loader**: reads an Excel workbook (data sheet plus `Specs` sheet)
  or a CSV with a separate specification file; English and Turkish headers,
  `;` and tab separators, decimal commas, limits from a nominal and tolerances,
  size limits checked while reading, and warnings for anything that could be
  read two ways. Numbers are never changed silently.
- **Study PDF**: one report with a cover, a summary table and one section per
  characteristic, with the notes from reading the file.
- **Unicode font in PDF reports**: DejaVu Sans (shipped with matplotlib) replaces
  Helvetica in the capability and study reports, so names such as `Ø25 h6 çap`
  and units such as `µm` print correctly.
- **Command line**: `spc-analyzer study DATA` (or `python -m app study DATA`)
  writes the report and prints the summary; options for the specification file,
  sheets, subgroup size, rules, cover text and a CSV summary; exit codes 0, 1,
  2 and 130.
- **Packaging**: `pip install .` installs the core and the `spc-analyzer`
  command; the `ui` extra adds Streamlit and the `dev` extra the test tools.
- **Example study and sample report**: `examples/study_shaft.xlsx` (synthetic
  turned-shaft data, made by `tools/make_sample_study.py`) and its report
  `docs/samples/study_shaft_en.pdf`.
- **Turkish reports**: the capability and study PDFs take a language
  (`build_pdf_bytes(..., lang="tr")`, `build_study_pdf_bytes(...)` in the
  study's language); every fixed text comes from the message catalogue, numbers
  use the decimal comma, and the texts of the lower layers (rule names,
  reliability warnings, confidence-interval caveats, the normality note,
  exclusion notes, chart titles, axes and legend) are translated in the report
  layer. The calculations appendix and the bibliography stay in English. The
  English reports are unchanged. Sample: `docs/samples/study_shaft_tr.pdf`.
- **`--lang {en,tr}`** for `spc-analyzer study`: the report and the printed
  summary in that language; the CSV summary keeps its columns, status codes and
  decimal point (only a failure reason follows the language).

## 0.5.0 (2026-11-20)

### Added
- **Attribute control charts** (p, np, c, u) on their own page: limits per
  sample for varying sample sizes, a baseline period or a known standard, the
  run rules that do not rely on normal zones, interpretation and CSV export.
  Reproduces the limits printed in the `qcc` documentation for four of
  Montgomery's datasets. Methodology: `docs/FORMULAS.md` §9.
- **Phase I / Phase II control limits**: limits from a baseline period, points
  left out with a recorded reason, later data judged against them, and frozen
  limits exported to and imported from CSV (§3.11).
- **Lag-1 autocorrelation check** before the I-MR chart, with an approximate
  significance test, a conclusion and a recommendation (§3.10).
- **Show your work**: formula, numbers and source for every capability index
  and Gage R&R quantity, in the UI and as an appendix of both PDF reports (§10).
- NIST StRD univariate datasets in the test suite (mean, standard deviation,
  lag-1 autocorrelation against certified values).
- A scheduled workflow that visits the hosted demos so they stay awake.

### Fixed
- Non-normal capability: identical measurements now give a plain error instead of an
  unhandled exception, and Box-Cox rejects a USL at or below zero instead of returning NaN.
- The descriptive summary now covers the same measurements as the indices when trailing
  readings are left out of the last subgroup.
- The analysis service reports an estimator that does not fit the data shape as an error.
- The non-normality warning points to the non-normal capability page.

## 0.4.0 (2026-10-23)

### Added
- **Capability for non-normal data** on its own page: percentile method
  (ISO 22514-2) on normal, lognormal, Weibull, gamma and exponential fits
  ranked by Anderson-Darling, or a Box-Cox transformation; expected and
  observed PPM; a natural lower bound in place of the LSL; the normal-theory
  result shown alongside. Exact maximum-likelihood fits. Reproduces the three
  model results of a published cycle-time study to the printed decimal.
  Methodology: `docs/FORMULAS.md` §8.

## 0.3.0 (2026-10-23)

### Added
- **Type-1 gauge study** (Bosch Procedure 1 / VDA 5 Verfahren 1) on its own
  page: Cg, Cgk, %Var, the bias t-test, resolution as % of tolerance,
  confidence intervals for Cg and Cgk, and the smallest tolerance the gauge
  would still pass. Verified against the Bosch Booklet 10 and BPI Consulting
  worked examples. Methodology: `docs/FORMULAS.md` §7.
- **PDF reports** for Gage R&R and Type-1 studies (built when the download
  button is clicked).

## 0.2.0 (2026-10-13)

### Added
- **Gage R&R (crossed, balanced)** on its own page: ANOVA (random-effects
  F tests, interaction pooled at p > 0.25 by convention) and the AIAG Average &
  Range method. Summary table with %Contribution, %Study Var and %Tolerance
  (k = 6 or 5.15), ndc, a range-chart consistency check, deterministic
  interpretation and CSV/Excel export. Methodology: `docs/FORMULAS.md` §6.
- Two reference studies in `examples/` (AIAG MSA 4th ed.; Houf & Burman 1988).
  The results match the published Minitab, SAS and BPI analyses of them to the
  printed decimal.
- `tools/make_gage_fixtures.py`, which regenerates the statsmodels ANOVA oracle
  used by the tests.

### Changed
- `app/ui/streamlit_app.py` is now a page router (`st.navigation`). The
  capability page moved to `app/ui/capability_page.py`. The entry point and the
  live-demo URL are unchanged.
- `use_container_width` replaced by `width="stretch"`. It has been deprecated
  since 2025 and is being removed from Streamlit.
- Requires Streamlit 1.62 or later (the tested version).

## 0.1.0 (2026-09-01)

First release: X̄–R, X̄–S and I–MR charts with Western Electric and Nelson
rules, Cp/Cpk and Pp/Ppk with stability-first interpretation, Cpk confidence
interval, CSV/Excel/PDF reports, Streamlit UI.
