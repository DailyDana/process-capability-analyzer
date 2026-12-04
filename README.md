# SPC / Process Capability Analyzer

[![Live demo](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://spc-analyzer.streamlit.app/)
[![CI](https://github.com/DailyDana/process-capability-analyzer/actions/workflows/ci.yml/badge.svg)](https://github.com/DailyDana/process-capability-analyzer/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)

**[Try it live -> spc-analyzer.streamlit.app](https://spc-analyzer.streamlit.app/)** — no install. On the
capability page, choose *Example data* under *Data source* to load the piston-ring
study (Phase I, or all 40 subgroups judged against the first 25) or a synthetic
individuals series, with the chart and specification limits already set. The Gage
R&R page opens on the AIAG reference study and reproduces Minitab's published
results without any input.

Free, open-source statistics for the three questions a supplier answers before
shipping a new part: **is the gauge good enough** (Type-1 study and Gage R&R),
**is the process stable** (SPC charts for measurements and for counts), and
**is it capable** (Cp/Cpk vs Pp/Ppk, also for non-normal data). Every method is
checked against published results, and every output is a **defensible
engineering statement**, not just a chart:

> *"Cpk = 1.09 from within-subgroup sigma, but the individuals chart shows an
> N1 outlier and an N2 run — this Cpk is not trustworthy evidence of future
> performance until the process is stabilized."*

It is intended for quality/manufacturing/process engineers who need SPC charts,
Cp/Cpk vs Pp/Ppk analysis, stability assessment, and audit-ready reports from
production measurement data.

## Key features

- **Type-1 gauge study (Cg/Cgk):** the Bosch Procedure 1 / VDA 5 study of the
  gauge alone, with the bias t-test, resolution check, confidence intervals for
  Cg and Cgk, and the tightest tolerance the gauge can still check. Reproduces
  the Bosch Booklet 10 worked example, intervals included.
- **Gage R&R (crossed):** ANOVA (random-effects F tests, interaction pooled at
  p > 0.25 by convention) and the AIAG Average & Range method. Reports EV, AV,
  interaction, GRR, PV, %Contribution, %Study Var, %Tolerance (k = 6 or 5.15) and
  ndc. A range chart checks repeat readings **before** anything is concluded.
  Verified to the published decimal against Minitab, SAS and BPI analyses of
  two reference studies.
- **Control charts:** X̄–R, X̄–S, and I–MR with proper 3σ limits from the
  published control-chart constants (never plain ±3·stdev of the plotted data).
- **Attribute charts:** p, np, c and u for counted data, with limits per
  sample when the sample size varies. Reproduces the limits printed for four
  textbook datasets.
- **Phase I / Phase II:** set the limits from a stable baseline period, leave
  out points with a recorded assignable cause, judge later data against them,
  and export the frozen limits to reuse in a later session.
- **Independence check:** lag-1 autocorrelation before the I–MR chart, with a
  warning when consecutive readings are correlated (limits too narrow).
- **Show your work:** every capability index and Gage R&R quantity can be
  expanded into its formula, the numbers filled in and the source; the same
  table closes the PDF reports.
- **Run-rule engine:** full **Western Electric** (4 rules) and **Nelson**
  (8 rules) sets, kept distinct (WE4 = 8-in-a-row ≠ Nelson N2 = 9-in-a-row),
  with structured violations: rule ID, name, affected observations, direction,
  explanation. Overlapping violations are preserved.
- **Capability vs performance, never interchanged:** Cp/Cpk from
  **within-subgroup** sigma (R̄/d₂, S̄/c₄, pooled, or MR̄/d₂ by regime);
  Pp/Ppk from **overall** sigma. One-sided specifications handled correctly
  (no fake Cp/Pp).
- **Stability before capability:** SPC rules are evaluated first, and every
  capability result carries the stability verdict. A high Cpk on an unstable
  process is explicitly caveated, never silently reported as "capable".
- **Non-normal capability:** Pp/Ppk by the ISO 22514-2 percentile method on
  exact maximum-likelihood fits (normal, lognormal, Weibull, gamma,
  exponential) ranked by Anderson-Darling, or by Box-Cox, with a natural lower
  bound option and the normal-theory result shown alongside. Reproduces a
  published cycle-time study to the printed decimal.
- **Sigma level / DPMO** (Z-bench from the normal model; the 1.5σ shift is an
  opt-in, clearly-labeled convention).
- **Cpk confidence interval** (Bissell 1990 / Montgomery approximation, flagged
  as approximate, with its assumptions attached).
- **Deterministic interpretation engine** — rule-based, reproducible, no LLM:
  statistical conclusions (facts) strictly separated from engineering
  recommendations (advice), each with a stable trigger code and severity.
- **Reliability guards:** small-sample, few-subgroups, zero-variation,
  non-normality (Shapiro–Wilk + Anderson–Darling), and instability warnings —
  advisory, never suppressing the numbers.
- **Capability study for several characteristics:** one Excel file (or CSV plus
  a specification table) in, one PDF report out, from the command line:
  every characteristic analysed with the same engine as the capability page,
  ranked worst first (see the section below).
- **Reporting:** full-precision CSV, Excel workbooks and PDF reports with
  embedded charts for capability, Type-1 and Gage R&R studies, plus PNG/SVG
  chart export.
- **Streamlit UI** with data import (CSV/Excel/manual), cleaning transparency
  (every excluded row listed with its reason), and configurable thresholds.

![Example I-MR chart](docs/images/example_imr_chart.png)

## PPAP scenario: the gauge first, then the process

A supplier launching a part for an automotive customer must show, for every
critical characteristic, that the measurement system is adequate **and** that the
process is capable. The order matters. A capability study run with an unproven
gauge measures the gauge as much as the process. The usual sequence is a Type-1
study of the gauge on a reference part (Cg and Cgk of at least 1.33, common with
German customers), a Gage R&R under 10% (10-30% only with customer approval),
then an initial process study with Ppk of at least 1.67. Customer-specific
requirements take precedence.

The Type-1 page opens on the Bosch Booklet 10 example: Cg = 2.01 and Cgk = 1.64,
capable, but with a statistically significant bias (t = -7.82). The tool passes
the gauge and suggests correcting the offset at the next calibration. It also
reports that the gauge would still pass down to a tolerance of 0.051.

The AIAG reference study, opened by default on the Gage R&R page, shows what
the tool does with a gauge that is not ready:

1. **Repeat readings first.** The range chart flags appraiser B on part 4
   (0.01, 1.03, 0.20 → R = 1.02, above the UCL of 0.88). Every figure below is
   reported with that caveat until the cell is explained or re-measured.
2. **Verdict.** GRR is 27.9% of study variation and 22.7% of the tolerance: *may
   be acceptable depending on the application*. ndc = 4 (< 5): the gauge cannot
   reliably tell these parts apart.
3. **Where the variation comes from.** Repeatability (18.4%) and
   reproducibility (20.9%) are comparable, so the recommendation is to work on
   the gauge set-up and the measurement method together. The interaction plot
   shows where to start on the method: appraiser C reads lowest on all ten
   parts (average −0.25 against +0.19 for A).

Only once the study passes does the tool recommend proceeding to the capability
study on the other page.

![R chart by operator for the AIAG study](docs/images/gage_rr_range_chart.png)

## Architecture

```
Data input (CSV / Excel / manual)
        ↓
app/data        validation & cleaning (per-row records, nothing silently dropped)
        ↓
app/statistics  descriptive stats · control-chart constants · sigma estimators
        ↓
app/spc         control limits (X̄–R, X̄–S, I–MR) · WE/Nelson rule engine
        ↓
app/capability  Cp/Cpk (within σ) · Pp/Ppk (overall σ) · guards · Cpk CI
app/msa         Gage R&R: ANOVA · Average & Range · range check · ndc
        ↓
app/interpret   deterministic conclusions ⟂ recommendations
        ↓
app/reporting   CSV · Excel · PDF serialization (no statistics recomputed)
        ↓
app/ui          Streamlit presentation (thin; calls app/services only)
```

Dependencies point **downward only**. The statistical core (`data`,
`statistics`, `spc`, `capability`, `msa`, `interpret`) is pure Python with no UI or
I/O dependency and is fully unit-tested. `app/services` orchestrates the
sequence-of-analysis (validate → charts → **stability first** → sigma →
capability → interpretation); `app/charts` renders validated results without
recalculating them; `app/reporting` serializes without recomputing. Each layer
has exactly one source of truth: limits come from `app/spc`, capability from
`app/capability`, charts from `app/charts`, interpretation from
`app/interpret`.

The complete statistical methodology — every formula, constant, assumption,
convention, and reference — is documented in
[`docs/FORMULAS.md`](docs/FORMULAS.md).

## Installation

Requires **Python 3.10+**. On Windows (PowerShell or git-bash):

```bash
git clone <repository-url> spc-analyzer
cd spc-analyzer

# Create and activate a virtual environment
python -m venv .venv
source .venv/Scripts/activate        # git-bash
# .venv\Scripts\Activate.ps1         # PowerShell
# source .venv/bin/activate          # Linux/macOS

# Install dependencies
pip install -r requirements.txt
```

Run the application:

```bash
streamlit run app/ui/streamlit_app.py
```

The app opens at `http://localhost:8501`.

## Usage

A typical analysis session:

1. **Upload measurements** (section 1) — CSV/Excel file or manual entry; select
   the measurement column. The cleaning summary shows exactly how many rows are
   usable and why any were excluded.
2. **Enter specifications** (section 2) — USL and/or LSL, optional nominal,
   measurement unit, and traceability metadata (characteristic, part, machine,
   operator).
3. **Select the SPC chart** (sidebar) — X̄–R, X̄–S, or I–MR, subgroup size,
   rule set (Nelson / Western Electric / both), and within-σ estimator.
4. **Review stability** (section 5) — control charts with CL/UCL/LCL, flagged
   out-of-control points, and the violations table.
5. **Review capability** (section 6) — Cp/Cpk (within) beside Pp/Ppk (overall),
   sigma level, DPMO, the Cpk confidence interval, and all reliability
   warnings.
6. **Review the interpretation** (section 7) — factual statistical conclusions
   and, separately, engineering recommendations with their triggers.
7. **Export** (section 8) — CSV, Excel, PDF report, or PNG/SVG charts.

For a **Gage R&R** study, switch to the *Gage R&R (MSA)* page. Upload a long-format
file with one row per reading (part, operator, measurement, optional trial),
choose the method, and optionally enter the tolerance. A missing reading is
reported by row rather than dropped, because a crossed study must be balanced.
Results export to CSV, Excel and PDF.

The *Type-1 gauge (MSA)* page takes a single column of readings of one
reference part, plus the reference value, the tolerance and, optionally, the
resolution. K and L (20% and 6 by default) are in the sidebar.

## Capability study for several characteristics

A customer file usually holds many characteristics. The `study` command reads
one measurement table and one specification table and writes a single PDF: a
summary table with the worst characteristic first, then one section per
characteristic with the same charts, indices and interpretation as the
capability page. The numbers are the ones a single analysis of that column
gives.

**Input.** A workbook with a data sheet and a sheet called `Specs`, or a CSV
data file plus a separate specification file (`--specs`).

- The data sheet is wide: one column per characteristic, one row per part in
  production order, the column header being the characteristic's name. With
  subgroups, every `n` consecutive rows form one subgroup. A shorter column may
  be left blank below its last value.
- `Specs` has one row per characteristic. Accepted headers (case, punctuation
  and a unit in brackets at the end do not matter; Turkish names work, with or
  without the dotted and dotless i):
  `characteristic` (`karakteristik`, `özellik`, `name`, `ad`), `lsl`
  (`alt limit`), `usl` (`üst limit`), `nominal` (`hedef`, `target`), `unit`
  (`birim`), `subgroup size` (`n`, `altgrup`) and `chart` (`xbar_r`, `xbar_s`,
  `imr` or `auto`). Instead of limits, a `nominal` with tolerance columns
  (`tolerance`, `upper tolerance`, `lower tolerance`) gives them. A column the
  loader does not recognise is ignored with a warning.
- Semicolon-separated CSV files and decimal commas (`12,5`) are read, so a file
  saved by a Turkish Excel opens as it is. Text that could be read in two ways
  is never changed silently: it is either left out with a note or read one way
  with a warning, and both go into the report.

**Run it** on the synthetic shaft study in this repository (from the repository
root, with the environment from the installation section active):

```bash
python -m app study examples/study_shaft.xlsx --out shaft_report.pdf --title "Capability study: turned shaft (synthetic data)" --part-id "SHAFT-001"
```

```
#  Characteristic        Unit    n  Chart  Stable     Cp    Cpk     Pp    Ppk  Status        Note
-  --------------------  ----  ---  -----  ------  -----  -----  -----  -----  ------------  ----------------------------------------
1  Eş eksenlilik         mm    n/a         n/a       n/a    n/a    n/a    n/a  Not analysed  Column 'Eş eksenlilik' was not found in…
2  Yatak çapı Ø30        mm    125  X̄–R    no      2.251  2.013  1.698  1.519  Unstable
3  Kanal genişliği 8     mm    125  X̄–R    yes     0.644  0.635  0.648  0.640  Not capable
4  Boy 120               mm    120  X̄–R    yes     1.897  1.140  1.921  1.154  Marginal      1 incomplete subgroup left out
5  Sertlik               HRC   121  I–MR   yes     1.432  1.405  1.535  1.505  Capable
6  Yüzey pürüzlülüğü Ra  µm    125  X̄–R    yes       n/a  1.581    n/a  1.523  Capable
7  Ø25 h6 çap            mm    125  X̄–R    yes     1.765  1.759  1.770  1.764  Capable

Report:  <repository>/shaft_report.pdf
```

The summary goes to standard output. `Report:` shows the full path of the
report; above, `<repository>` stands for the folder of your clone. Standard
error gets two lines:

```
Analysing 7 characteristics and writing the report…
1 of 7 characteristic(s) could not be analysed; the report lists the reasons.
```

The data in `examples/study_shaft.xlsx` is synthetic; it is made by
`tools/make_sample_study.py` and each characteristic is built to show one
status. `Eş eksenlilik` has a specification row but no data column on purpose,
so the report lists it as not analysed and the command exits with code 1. The
finished report is in [`docs/samples/study_shaft_en.pdf`](docs/samples/study_shaft_en.pdf).

**Turkish report.** `--lang tr` writes the whole report in Turkish (headings,
tables, interpretation, status names, decimal comma) and prints the summary
table in Turkish; the numbers are the same as in English. The calculations
table (`--calculations`), the bibliography, error messages and the notes from
reading the file stay in English. The sample is
[`docs/samples/study_shaft_tr.pdf`](docs/samples/study_shaft_tr.pdf):

```bash
python -m app study examples/study_shaft.xlsx --lang tr --out docs/samples/study_shaft_tr.pdf --title "Yeterlilik çalışması: tornalanmış mil (sentetik veri)" --part-id "SHAFT-001"
```

Useful options (`python -m app study --help` lists all of them):

| option | meaning |
|---|---|
| `--specs FILE` | specification table from a separate file (needed for CSV data) |
| `--sheet NAME`, `--specs-sheet NAME` | data sheet; name of the specification sheet (default `Specs`) |
| `--subgroup-size N` | subgroup size for rows of `Specs` that give none (default 5) |
| `--rules {nelson,western_electric,all}` | run rules for the control charts (default `nelson`) |
| `--unordered` | the rows are not in production order: no control charts, Pp/Ppk only |
| `--out REPORT.pdf` | report file (default `<data name>_study.pdf` next to the data) |
| `--summary SUMMARY.csv` | also write the summary table as CSV |
| `--title`, `--part-id`, `--customer`, `--prepared-by` | text on the cover |
| `--lang {en,tr}` | language of the report and of the printed summary (default `en`); the CSV summary keeps its columns, status codes and decimal point (only a failure reason follows the language) |
| `--calculations` | add each characteristic's calculations table (show your work) |
| `--quiet` | print nothing on standard output |

Exit codes: `0` the report was written and every characteristic was analysed
(an unstable or not capable process is a result, not an error); `1` the report
was written but at least one characteristic could not be analysed (the report
says why); `2` the input could not be read, the arguments are wrong or the
output could not be written; `130` stopped with Ctrl+C. An existing report is
replaced; the command never writes over its input files.

**Installation as a package.** The package is not on PyPI yet. From a clone,
`pip install .` installs the analysis core and the `spc-analyzer` command (the
same as `python -m app`); `pip install ".[ui]"` adds Streamlit for the web
interface. The command-line interface does not import Streamlit.

### Limits and known behaviour

- The single-characteristic capability page (Streamlit) cuts the cleaned values
  into consecutive subgroups, while a study leaves out a whole subgroup when one
  of its rows is blank or invalid, so the same column can give a different
  number of subgroups on the two paths.
- In Excel, TRUE and FALSE cells count as the numbers 1 and 0, and the data
  sheet is the first sheet that is not `Specs`, even when that sheet is hidden
  (name the sheet with `--sheet`).
- A file is limited to 50 MB (400 MB once an Excel file is unpacked), 1,048,576
  rows, 2,000 columns and 10 million cells (empty cells inside the used range
  count); a specification header longer than 256 characters is ignored.
- The summary CSV (`--summary`) uses commas; in Excel locales that expect a
  semicolon (Turkish, for one), a double click opens it in a single column, so
  import it with *Data > From Text/CSV* instead.
- `--quiet` silences the progress line and the table, but warnings about the
  file and the number of characteristics that could not be analysed still go to
  standard error.
- The status is decided on the unrounded index, so a table value shown as
  `1.330` can be below the 1.33 limit.
- Row numbers in the exclusion notes of a study report are the rows of the
  sheet (the first data row under the header is `Row 2`), as in the warnings
  from reading the files. Point numbers in the charts and in the rule
  violations count the chart points, not the rows of the sheet. The capability
  page does not know the rows of an uploaded file and numbers its exclusion
  notes from 0, as in its data preview.
- A row of units right under the data header (`mm`, `µm`, `HRC`) is read as
  units, not as measurements, with a warning: the subgroups start at the row
  after it, and its unit fills an empty unit in `Specs` (a different unit in
  `Specs` wins, with a warning). Any other first row of text only stays a data
  row, and a warning says that the subgroups counted from it may be shifted.
- A unit in the bracket of a tolerance or nominal header (`Tolerans (µm)`) is
  compared with the characteristic's unit: µm, mm, cm and m are converted, with
  a warning giving both values; a unit with no conversion (`in` against `mm`)
  or a relative tolerance (`%`, `‰`, `ppm`) is not analysed, and the report
  says why. Without a unit column the unit comes from the nominal header
  (`Nominal (mm)`), else from the tolerance header (`Tolerance (mm)`), with a
  warning; a tolerance in µm (or a scaled unit such as `0.001 mm`) next to a
  nominal without a unit is not analysed, since the nominal cannot be assumed
  to be in µm. A positive lower tolerance written
  with an explicit `+` in text (`+0.02`) is not analysed either: give the LSL.
- A limit, nominal or tolerance cell in `Specs` that holds a formula without a
  stored result (a workbook written by a script, never saved in Excel) makes
  that characteristic not analysed; open the file in Excel and save it. On the
  data sheet such a cell still reads as blank and is left out with a note.
- When there are many warnings, the most important come first (values far
  outside their limits, units, ambiguous numbers, limits that could not be
  set, then header and row notes); the console prints 20 and the report up to
  200, and both say how many they leave out.
- Infinite indices are written `inf` and `-inf` in the summary CSV (pandas
  reads them as numbers); a spreadsheet opened with a double click may show
  `-inf` as an error, so import the file as described above.

## Example

### Verification against published results

`examples/pistonrings.csv` holds 200 real piston-ring diameter measurements
(40 samples of 5) from an automotive forging process, taken from the `qcc`
package and originally published as Montgomery's worked X-bar/R example. Because
the reference results are published, the dataset doubles as an end-to-end check
on this implementation. Analyzed as X-bar/R with subgroup size 5:

| quantity     | published | this application |
|--------------|-----------|------------------|
| x-bar-bar    | 74.001    | 74.00118         |
| R-bar        | 0.023     | 0.02276          |
| UCL (X-bar)  | 74.014    | 74.01431         |
| LCL (X-bar)  | 73.988    | 73.98804         |

Phase I (samples 1-25) is reported stable with no rule violations, Cp 1.70 /
Cpk 1.66; including the Phase II samples the drift is caught as N1/N5/N6 and the
capability verdict is caveated accordingly. With samples 1-25 set as the
baseline, the frozen limits flag samples 37-39 and nothing in the baseline.
See [`examples/DATASETS.md`](examples/DATASETS.md).

### Attribute-chart verification against published results

Four of Montgomery's count datasets, as shipped with the R package `qcc`
(`examples/attribute_*.csv`). The limits printed in the `qcc` documentation
are reproduced to the 7 digits printed, and the same samples are flagged:

| data | chart | published CL / LCL / UCL |
|---|---|---|
| orange juice cans, samples 1-30 | p | 0.2313333 / 0.05242755 / 0.4102391 |
| same, samples 15 and 23 removed | p | 0.215 / 0.04070284 / 0.3892972 |
| circuit boards, samples 1-26 | c | 19.84615 / 6.481447 / 33.21086 |
| personal computers | u | 1.93 / 0.06613305 / 3.793867 |

### Numerical accuracy

The mean, standard deviation and lag-1 autocorrelation are tested against the
certified values of the nine NIST StRD univariate datasets, including the
ones built to break a naively computed variance (values near 10^7 or 10^12
that differ only in the last digit).

### Gage R&R verification against published results

Two reference studies ship in `examples/`, each with independently published
analyses ([`examples/DATASETS.md`](examples/DATASETS.md)):

| study | published analysis | what matches |
|---|---|---|
| AIAG MSA 4th ed. example (10 parts × 3 appraisers × 3 trials) | Minitab, *Example of Crossed Gage R&R Study* | every ANOVA SS/MS/F/p in both models; every variance component, %Contribution, %Study Var and %Tolerance; ndc = 4 |
| same | BPI Consulting (2015), Average & Range | EV 0.202, AV 0.230, GRR 0.306, PV 1.105, TV 1.146, %GRR 26.68 |
| Houf & Burman (1988), thermal impedance | SAS/STAT PROC VARCOMP Example 121.2 | all four variance components, GRR, precision-to-tolerance 0.20145 |

The ANOVA is additionally checked against statsmodels on simulated studies, and
a Monte Carlo test checks that the variance-component estimators are unbiased.

### Type-1 verification against published results

| study | what matches |
|---|---|
| Bosch Booklet 10, Procedure 1 worked example (n = 50) | Cg 2.01, Cgk 1.64, both 95% intervals (1.61-2.41, 1.30-1.98), %RE 1.67, "bias significant", T_min(Cgk) 0.050696 |
| BPI Consulting, Type 1 Gage Study (n = 50) | t 2.185, p 0.0337, Cg 0.343, Cgk 0.240, %Var(Rep+Bias) 83.22 |

Two published figures were computed from rounded intermediates (Bosch's
T_min(Cg), BPI's %Var(Rep) of 58.2). The tests and
[`examples/DATASETS.md`](examples/DATASETS.md) record both values.

### Non-normal verification against published results

`examples/nonnormal_cycle_time.csv` is the 207-order cycle-time study from
iSixSigma (upper limit 30 days, lower bound 0). The published Weibull
(233244.81 PPM), bounded-normal (249535.66) and Box-Cox (227113.29) results
are reproduced exactly. The last two use `s / c4`, which the source software
applies by default; here it is an option. The one figure not matched (the
unbounded-normal total, 10 PPM apart) is recorded in
[`examples/DATASETS.md`](examples/DATASETS.md).

### Synthetic rule-engine example

The repository also ships `examples/sample_measurements.csv` (58 observations:
a stable process seeded with one gross outlier and a sustained shift at the
end). Analyzed as I–MR with USL = 11.5, LSL = 8.5 (mm), the application
reports:

- **Stability:** UNSTABLE — rules N1, N2, N4, N5, N6 triggered (the outlier and
  the tail shift are both caught).
- **Capability:** Cpk ≈ 1.09 (within), Ppk ≈ 0.88 (overall) — reported but
  explicitly caveated as unreliable while the process is out of control.
- **Headline:** *"Process is statistically UNSTABLE; capability indices are
  retained but are not reliable evidence of future performance until the
  process is brought into control."*

The chart image above is the actual output for this dataset.

## Testing

```bash
python -m pytest
```

The suite holds more than two thousand tests (all passing, on Python 3.10 / 3.11 / 3.12 in CI; one is skipped unless the golden files are being regenerated), covering:

- known-answer verification of every statistic against independently
  hand-computed values (constants are additionally cross-validated against
  their exact mathematical definitions),
- every WE/Nelson rule triggered by crafted deterministic sequences,
- the Cp/Cpk-vs-Pp/Ppk separation (including a test proving Pp/Ppk cannot be
  affected by the within-subgroup sigma),
- edge cases: missing/non-numeric values, duplicates, tiny samples, zero
  variation, one-sided and invalid specifications,
- chart-model fidelity (rendered values bit-identical to the calculators),
- interpretation scenarios asserting on structured codes, not prose,
- full-pipeline integration tests (CSV → analysis → interpretation → CSV/Excel/
  PDF), with PDF content verified by text extraction (all three reports),
- Type-1 studies against the Bosch Booklet 10 and BPI worked examples,
- non-normal capability against a published study, exact maximum-likelihood
  conditions, analytic quantiles and a Monte Carlo convergence check,
- attribute charts against the limits printed for four textbook datasets,
  Phase I / Phase II on the piston-ring data, and the frozen-limits file
  round trip,
- the nine NIST StRD univariate datasets (mean, standard deviation, lag-1
  autocorrelation) against their certified values,
- every show-your-work value against the reported value it explains,
- Gage R&R against two published studies (Minitab, SAS, BPI), an independent
  ANOVA implementation (statsmodels, stored as fixtures), a hand-computed study
  and a Monte Carlo unbiasedness check,
- execution of the real Streamlit pages via Streamlit's `AppTest` harness.
- capability studies of several characteristics: the file loader, sameness of every
  study number with a single analysis, the PDF report, the command line and the
  synthetic example study (regenerated and compared with the committed workbook).

Code-coverage percentages are not claimed because coverage is not currently
measured.

## Statistical disclaimer

- **Stability and capability are different questions.** SPC control charts ask
  *"is the process statistically stable/predictable?"*; capability indices ask
  *"can the stable process meet the specification?"*. An unstable process
  should **not** be treated as reliably capable regardless of its Cpk.
- Capability indices assume the relevant statistical conditions —
  approximately normal data, rational subgrouping, and statistical control.
  The application tests and warns about these assumptions but cannot make an
  invalid assumption true.
- Capability thresholds (e.g. Cpk ≥ 1.33 "capable") are **engineering
  conventions** that vary by industry and customer standard; they are
  configurable in the app and are not universal statistical laws.
- The Cpk confidence interval is a large-sample approximation and is not exact.
- Non-normal Ppk rests on the fitted model's 0.135 % and 99.865 % tails: with
  fewer than about 100 observations those are mostly extrapolation, and a poor
  fit (or a mixture of processes) makes them unreliable. The page warns in both
  cases. Johnson transformations are not implemented.
- Attribute charts assume binomial or Poisson variation. With very large
  samples real data are usually overdispersed and these charts over-signal;
  Laney p'/u' charts are not implemented. Only the run rules that do not rely
  on normal zones are applied to them.
- The autocorrelation test is a large-sample approximation. It tells you the
  I-MR limits are suspect; it does not correct them.
- The Type-1 limits (Cg, Cgk >= 1.33; resolution <= 5% of T) and its K = 20%,
  L = 6 defaults are Bosch conventions; customers may set others.
- Gage R&R covers **crossed, balanced studies of variable data** only. Attribute
  agreement, nested designs, linearity and bias studies are not implemented. The
  %GRR bands (10% / 30%) and ndc ≥ 5 are AIAG conventions, configurable in the
  app, and are applied to %Study Var, not %Contribution.
- This software is an engineering analysis aid. It does **not** replace
  professional engineering judgment or customer-specific quality requirements.

## License

Apache License 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE).

Apache 2.0 was chosen over MIT deliberately: it carries an explicit patent
grant (§3) and a fuller warranty/liability disclaimer (§§7–8), which matter
for a tool whose output informs manufacturing quality decisions. Every
runtime dependency is permissively licensed (BSD / MIT / PSF / Apache-2.0),
so there is no copyleft obligation.

## References

Montgomery, D.C., *Introduction to Statistical Quality Control*, 7th ed.
(Wiley, 2013) · AIAG, *Statistical Process Control Reference Manual*, 2nd ed.
(2005) · NIST/SEMATECH *e-Handbook of Statistical Methods*, §6 · David &
Nagaraja, *Order Statistics*, 3rd ed. (Wiley, 2003) · Bissell, A.F., "How
reliable is your capability index?", *Applied Statistics* 39(3), 1990 · ASTM,
*Manual on Presentation of Data and Control Chart Analysis* (STP-15D) · ISO
22514-2 · Clements, "Process capability calculations for non-normal
distributions", *Quality Progress* 22(9), 1989 · AIAG,
*Measurement Systems Analysis Reference Manual*, 4th ed. (2010) · Robert Bosch
GmbH, *Booklet 10: Capability of Measurement and Test Processes* · Burdick,
Borror & Montgomery, *Design and Analysis of Gauge R&R Studies* (ASA-SIAM, 2005).
Per-formula citations: [`docs/FORMULAS.md`](docs/FORMULAS.md).
