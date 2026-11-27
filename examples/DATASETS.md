# Example datasets

## pistonrings.csv / pistonrings_phase1.csv — real production data

Inside diameter (mm) of piston rings for an automotive engine forging process.
40 samples of 5 rings, in production order (200 measurements).

* **Source:** dataset `pistonrings` from the R package `qcc` (Luca Scrucca).
  The measurements originate from Montgomery, *Introduction to Statistical
  Quality Control*, Tables 6.3/6.4 — the canonical worked X-bar/R example.
* **Specification:** nominal 74.000 mm, +/-0.05 -> LSL 73.95, USL 74.05.
* **Structure:** samples 1-25 are Phase I (limit establishment); samples 26-40
  are Phase II (monitoring), where the process drifts upward.
* `pistonrings_phase1.csv` is samples 1-25 only (125 measurements).

Because this dataset is published with worked results, it doubles as an
end-to-end check on the implementation. Published values vs. this application:

| quantity     | published | this application (Phase I) |
|--------------|-----------|----------------------------|
| x-bar-bar    | 74.001    | 74.00118                   |
| R-bar        | 0.023     | 0.02276                    |
| UCL (X-bar)  | 74.014    | 74.01431                   |
| LCL (X-bar)  | 73.988    | 73.98804                   |

Phase I is reported STABLE with 0 rule violations, Cp 1.70 / Cpk 1.66. All 40
samples together are reported UNSTABLE (N1, N5, N6): the Phase II drift is
caught.

Suggested settings: X-bar/R chart, subgroup size 5, Nelson rules. Both files
are offered under *Example data* on the capability page with these settings
(the 40-subgroup file with limits from the first 25 subgroups).

## study_shaft.xlsx — synthetic

A made-up capability study of a turned shaft: seven characteristics (six with
data) measured on 125 parts in production order (25 subgroups of 5). The data
is **synthetic**: it comes from a random generator with a fixed seed and
describes no real part, customer or company. It is made by
`tools/make_sample_study.py`, and a test runs that script again and compares it
with the workbook, so the file cannot drift from the script.

The sample is drawn on purpose, not taken as it comes: the generator keeps a
count of draws to skip for each column (`BURN` in the script), so that the
columns meant to be in control show no false alarm on their charts and no index
sits next to a status threshold. The thresholds of the application are the
ones it ships with. Diameters are recorded to 0.1 um, as a gauge of that
resolution would, so that rounding does not make a normal process look
non-normal; the roughness data is skewed on purpose.

The `Data` sheet has one column per characteristic and the `Specs` sheet one row
per characteristic. Each characteristic is built to show one status of the
study report:

| characteristic | status | what it shows |
|---|---|---|
| `Ø25 h6 çap` (mm) | capable | centred and tight |
| `Boy 120` (mm) | marginal | small spread, mean off the nominal; one blank cell leaves out its subgroup |
| `Kanal genişliği 8` (mm) | not capable | in control, but too much variation for the tolerance |
| `Yatak çapı Ø30` (mm) | unstable | the mean shifts half way through; indices alone look fine |
| `Yüzey pürüzlülüğü Ra` (µm) | capable | upper limit only, right-skewed data, normality rejected |
| `Sertlik` (HRC) | capable | individual readings (I-MR); blank and text cells left out with notes |
| `Eş eksenlilik` (mm) | not analysed | a `Specs` row without a data column |

The report made from it is `docs/samples/study_shaft_en.pdf`
(`python -m app study examples/study_shaft.xlsx ...`, see the README).

## sample_measurements.csv — synthetic

58 observations: a stable process seeded with one gross outlier and a sustained
shift at the end. Built to exercise the rule engine end to end; it is not real
measurement data. Analyzed as I-MR with USL 11.5 / LSL 8.5; offered under
*Example data* on the capability page with these settings.

## gage_rr_aiag.csv — AIAG MSA reference Gage R&R study

Crossed Gage R&R study: 10 parts, 3 appraisers (A, B, C), 3 trials, 90
readings. Long format: `part, operator, trial, value`.

* **Source:** the example study of the AIAG *Measurement Systems Analysis
  Reference Manual*, 4th ed. (2010). Readings transcribed from BPI Consulting,
  ["Three Ways to Analyze a Gage R&R Study"](https://www.spcforexcel.com/Downloads/pdf/Three-Ways-to-Analyze-a-Gage-RR.pdf)
  (2015), Table 1. The same data is the subject of Minitab's
  ["Example of Crossed Gage R&R Study"](https://support.minitab.com/minitab/help-and-how-to/quality-and-process-improvement/measurement-system-analysis/how-to/gage-study/crossed-gage-r-r-study/before-you-start/example).
  The transcription is confirmed by the sums of squares, which match Minitab's
  published ANOVA to every printed decimal.
* **Tolerance:** 8 (USL − LSL), as in Minitab's analysis.

Published results vs. this application (ANOVA, k = 6, tolerance 8; the
interaction p = 0.974 is pooled):

| source          | published %Study Var | app   | published %Tolerance | app   |
|-----------------|---------------------:|------:|---------------------:|------:|
| Total Gage R&R  | 27.86                | 27.86 | 22.68                | 22.68 |
| Repeatability   | 18.42                | 18.42 | 14.99                | 14.99 |
| Reproducibility | 20.90                | 20.90 | 17.01                | 17.01 |
| Part-to-Part    | 96.04                | 96.04 | 78.17                | 78.17 |

ndc = 4 in both. With the Average & Range method the application gives
EV 0.202, AV 0.230, GRR 0.306, PV 1.105, TV 1.146 and %GRR 26.68, which matches
BPI's Table 2. The full set of compared figures is in
`tests/test_msa_published.py`.

The range chart flags one cell: appraiser B on part 4 reads 0.01, 1.03, 0.20
(R = 1.02 > UCL 0.880). This is the application's own finding, not a published
figure.

## gage_rr_thermal_impedance.csv — Houf & Burman (1988)

Thermal impedance (°C/W × 100) of power modules: 10 parts, 3 operators, 3
trials.

* **Source:** Houf & Burman (1988), as listed and analysed in SAS/STAT 14.1,
  [PROC VARCOMP Example 121.2](https://support.sas.com/documentation/cdl/en/statug/68162/HTML/default/statug_varcomp_examples02.htm).
* **Specification:** 18 to 58 (tolerance 40), as in the SAS example.

Unlike the AIAG data, the operator × part interaction is strongly significant
(p ≈ 5e-7) and stays in the model. Published SAS results vs. this application:

| quantity           | SAS        | app        |
|--------------------|-----------:|-----------:|
| Var(part)          | 48.29259   | 48.29259   |
| Var(operator)      | 0.56461    | 0.56461    |
| Var(interaction)   | 0.72798    | 0.72798    |
| Var(error)         | 0.51111    | 0.51111    |
| GRR variance       | 1.80370    | 1.80370    |
| PTR (18, 58, k=6)  | 0.20145    | 0.20145    |

The two studies together cover both branches of the ANOVA (interaction pooled,
interaction kept). The readings are reproduced here, with attribution, only to
verify this implementation.

## type1_bosch.csv — Bosch Booklet 10, Type-1 study (Procedure 1)

50 readings of a setting master: part W450, reference value x_m = 6.002,
tolerance 0.060, resolution 0.001.

* **Source:** Robert Bosch GmbH,
  [Booklet 10, "Capability of Measurement and Test Processes"](https://assets.bosch.com/media/global/bosch_group/purchasing_and_logistics/information_for_business_partners/downloads/quality_docs/general_regulations/bosch_publications/booklet-no10-capability-of-measurement-and-test-processes_EN.pdf),
  worked example of Procedure 1. Readings checked against the PDF's form.

| quantity                 | Bosch          | app            |
|--------------------------|---------------:|---------------:|
| mean / s                 | 6.00090 / 0.00099488 | 6.00090 / 0.00099488 |
| Cg (95% interval)        | 2.01 (1.61-2.41) | 2.01 (1.61-2.41) |
| Cgk (95% interval)       | 1.64 (1.30-1.98) | 1.64 (1.30-1.98) |
| %RE                      | 1.67           | 1.67           |
| bias test                | significant    | significant (t = -7.82) |
| T_min(Cgk) / T_min(RE)   | 0.050696 / 0.020000 | 0.050696 / 0.020000 |
| T_min(Cg)                | 0.039701       | 0.039696 (cause of the 0.013% gap not stated) |

## type1_spcforexcel.csv — BPI Consulting Type-1 example

50 readings, reference value 12.306, specification 12.285-12.335 (T = 0.05).

* **Source:** BPI Consulting,
  [Type 1 Gage Study](https://www.spcforexcel.com/knowledge/measurement-systems-analysis-gage-rr/type-1-gage-study/).

| quantity | published | app |
|---|---:|---:|
| mean / s / bias | 12.3075 / 0.00485 / 0.0015 | 12.3075 / 0.00485 / 0.0015 |
| t / p | 2.185 / 0.0337 | 2.185 / 0.0337 |
| Cg / Cgk | 0.343 / 0.240 | 0.343 / 0.240 |
| %Var(Rep) / %Var(Rep+Bias) | 58.2 / 83.22 | 58.25 / 83.22 |

BPI's 58.2 comes from s rounded to 0.00485; the unrounded s gives 58.25.

## nonnormal_cycle_time.csv — iSixSigma cycle-time study

207 order cycle times in days; upper limit 30 days, natural lower bound 0.

* **Source:** iSixSigma, ["Are You Sure Your Data Is Normal?"](https://www.isixsigma.com/normality/are-you-sure-your-data-normal/),
  Table 1. Read from the page's HTML table. The source's own summary
  (Table 5: N 207, mean 21.787, StDev 12.135) matches the transcription.

| model | published PPM | app |
|---|---:|---:|
| Weibull, lower bound 0 | 233244.81 | 233244.81 |
| normal, lower bound 0 (s / c4) | 249535.66 | 249535.66 |
| Box-Cox, lambda 0.5 (s / c4) | 227113.29 | 227113.29 |
| normal, unbounded (s / c4) | 286011.34 | 286001.33 (lower tail differs by 10 PPM; unexplained) |

The published normal-based figures use `s / c4` (Minitab's default
unbiasing); the app's default is `s`, with `s / c4` as an option.

## attribute_orangejuice.csv, attribute_circuit.csv, attribute_pcmanufact.csv, attribute_dyedcloth.csv — attribute charts

Count data from Montgomery, *Introduction to Statistical Quality Control*, as
distributed in the R package `qcc` (Luca Scrucca) under the names
`orangejuice`, `circuit`, `pcmanufact` and `dyedcloth`.

* **Source:** the `.rda` files in the `data/` folder of
  https://github.com/luca-scr/qcc, converted to CSV without changes. The
  `trial` column marks the preliminary samples.
* **Published limits:** the output printed in the package documentation,
  https://luca-scr.github.io/qcc/articles/qcc.html.

| data | chart | published CL / LCL / UCL | app |
|---|---|---|---|
| orange juice (nonconforming cans in samples of 50), samples 1–30 | p | 0.2313333 / 0.05242755 / 0.4102391 | same |
| same | np | 11.56667 / 2.621377 / 20.51196 | same |
| orange juice, samples 15 and 23 removed | p | 0.215 / 0.04070284 / 0.3892972 | same |
| circuit boards (nonconformities per 100 boards), samples 1–26 | c | 19.84615 / 6.481447 / 33.21086 | same |
| circuit boards, samples 6 and 20 removed | c | 19.66667 / 6.362532 / 32.9708 | same |
| same | u | 0.1966667 / 0.06362532 / 0.329708 | same |
| personal computers (nonconformities per 5 units) | u | 1.93 / 0.06613305 / 3.793867 | same |

"Same" means equal to the digits printed. For `dyedcloth` (defects per 50 m²,
rolls of different size) the documentation prints no limits; the app's
per-sample limits are checked against the formula with `ubar = 153 / 107.5`.

## tests/fixtures/nist_strd — NIST Statistical Reference Datasets

The nine univariate datasets (PiDigits, Lottery, Lew, Mavro, Michelso,
NumAcc1–4) from https://www.itl.nist.gov/div898/strd/univ/homepage.html, as
downloaded. Each file's header carries the certified mean, standard deviation
and lag-1 autocorrelation, which the tests read from the file itself. Works
of the US government, not subject to copyright in the United States.
