# Optical-systematics data/MC grid analyzer

This directory contains a ROOT-only analysis for optical-property MC scans. It
uses the existing final-module optical-gel Cs-137, Co-60, and background runs;
it does not require new detector data.

## Run

```bash
cd /home/sgwon/MD
analysis_code/data_mc_systematics/run_systematics.py \
  --grid-manifest analysis_code/data_mc_systematics/example_grid_manifest.json \
  --output-dir results/data_mc/systematics/current_models
```

The wrapper needs only Python's standard library, `g++`, `root-config`, and
ROOT. It compiles the analyzer into a versioned file under `/tmp`; no binary is
committed to the project.

The JSON manifest may put its list under `models`, `variants`, `grid`, or
`points`. Each generic point needs:

- `model_id`, `variant_id`, `id`, `name`, or `key`;
- a Cs ROOT path under `cs137_root`/`cs_root`/`Cs137`;
- a Co ROOT path under `co60_root`/`co_root`/`Co60`.

ROOT paths can be direct fields or members of `roots`, `root_files`, `outputs`,
or `files`. Relative paths are resolved relative to the JSON manifest. Arbitrary
`params`/`parameters` are preserved in the normalized grid and output JSON.

The wrapper also reads `simulation/studies/data_mc_optical_scan` products
directly. For `run_manifest.json`, completed Cs/Co source records are grouped by
`point`; incomplete pairs are skipped, and each point's `parameters_file` and
derived 420-nm values are preserved. For `summary.json`, ROOT pairs are inferred
as `SUMMARY_DIR/POINT/{Cs137,Co60}.root`. All three spellings below are aliases:

```bash
run_systematics.py --grid-manifest RUN_DIR/run_manifest.json ...
run_systematics.py --scan-manifest RUN_DIR/run_manifest.json ...
run_systematics.py --scan-summary RUN_DIR/summary.json ...
```

## Statistical contract

1. The latest `phys_tree` cycle is read. Measured total nominal NPE is
   `(Charge_CH0 + Charge_CH1) * 0.003047797883`.
2. Background is normalized by each run's first-to-last `SyncTime_TTT` span.
   The signed signal and variance
   `V = source + scale^2 * background` are retained.
3. The fit interval is defined from the positive part of the subtracted data,
   independently for each source. The default q20--q98 interval excludes the
   region most sensitive to the 15 mV trigger and unstable extreme tails.
4. Cs-137 alone profiles two physically motivated response nuisances. For an
   effective response factor `s <= 1`, `K|N ~ Binomial(N,s)`. For `s > 1`,
   `K = N + Poisson((s-1)N)`, which is continuous at `s=1` and diagnoses an
   under-bright MC point. An additional SPE-charge width is
   `sigma(K) = r*sqrt(K)` nominal NPE. This is preferable to merely moving
   histogram x coordinates because it also changes PE counting fluctuations.
5. The fitted `s` and `r` are frozen. Co-60 is then a blind cross-source
   validation. Each source has an independent area nuisance, so source activity,
   livetime-normalized rate, and capsule acceptance are not used to tune shapes.
6. Binned chi-square includes source/background counting variance and finite-MC
   template `sumw2`. Jensen--Shannon divergence and maximum CDF distance are
   also emitted because millions of data events make chi-square overly
   sensitive to small model imperfections.
7. PMT channels are fitted separately on Cs and predicted on Co. These values
   diagnose the observed channel imbalance, but do not rank models because the
   measured CH0/CH1-to-physical-PMT mapping is not recorded.

Raw MC P90 uncertainty is reported with a deterministic 500-replicate Poisson
bootstrap of the selected integer-PE histogram. The absolute-response gate
requires both shape-fit `s` and raw Cs P90 data/MC to lie inside the requested
band. This prevents a normalized-shape match from hiding the wrong absolute PE
scale.

The default pilot gate is `|s-1| <= 0.20`. Points inside the absolute-response
gate are ranked by the RMS fractional transfer residual of Co q50/q75/q90, then
by frozen-Co Jensen--Shannon divergence and KS distance. Points outside the gate
are sorted by `abs(ln s)` first. `s=1` means no global optical correction is
needed. Do not interpret fitted `s` as a unique PTFE reflectivity or PMT
efficiency. Gd-LS
yield/attenuation, PTFE, gel, QE, collection efficiency, and unmodeled losses are
degenerate in this number.

## Phase-2 grid and ranking

Use the pilot reflectivity scan only to locate the response crossing. Around the
two reflectivities bracketing `s=1`, run a tied wet/dry PTFE-reflectivity by
Gd-LS-attenuation grid:

- seven reflectivities around the pilot crossing: `0.56, 0.58, 0.60, 0.62,
  0.64, 0.66, 0.68`;
- four spectral attenuation scales: `0.25, 0.5, 1.0, 2.0`, corresponding to
  approximately `0.585, 1.17, 2.34, 4.68 m` at 420 nm for the current table;
- fixed light yield, global PMT PDE, RTV model, coverage, fill state, and source
  position, so only the intended two-dimensional degeneracy is scanned.

This is 28 Cs/Co point pairs. First retain the `s=1 +-20%` pilot band. Re-run
those points with at least 20k events/source and tighten to `+-10%`. The final
choice should be on the Pareto front of `abs(ln s)`, Co q50/q75/q90 RMS, Co JS,
and Co KS; the table's phase-2 rank is a deterministic screening order, not a
likelihood posterior. Seed-replicated finalists are needed before quoting small
rank differences.

Source position and PMT imbalance should be separated only after fixing two or
three optical finalists. The minimum adaptive grid per finalist is five unique
settings, all evaluated for Cs and Co:

- source-only: `source_x_mm = -250, 0, +250`, with equal PMT PDE;
- PMT-only at `x=0`: relative `PDE1/PDE0 = 0.75, 1.0, 1/0.75`, preferably with
  the geometric-mean PDE fixed so total response is not changed at first order.

The shared centered/symmetric point makes this five rather than six settings.
The odd response of channel log-ratio under `x -> -x` identifies a source shift;
a PMT ratio retains its sign. Cs/Co agreement further tests whether the
asymmetry is source/transport dependent. If `+-250 mm` brackets the measured
channel ratio, add only the appropriate `+-125 mm` interpolation point. If the
effects interact, then and only then run the four non-central source-x by PMT
ratio corners. The scan generator currently exposes only global
`pmt_pde_scale`; a per-PMT ratio parameter is required before that second stage.

## Outputs

- `metrics.tsv` and `metrics.json`: ranking and all fit/validation metrics;
- `RESULTS.md`: compact human-readable table;
- `diagnostics.root`: signed data and response-morphed templates;
- `model_*_overlay.{png,pdf}`: Cs calibration and frozen Co prediction;
- `systematics_ranking.{png,pdf}`: response and validation summary;
- `normalized_grid.tsv`: exact manifest normalization used by the C++ analyzer.

Run the end-to-end synthetic regression test with:

```bash
analysis_code/data_mc_systematics/tests/run_synthetic_test.sh
```

## Compact phase-2 report

After all 56 source runs in the declared 28-point manifest are complete, run:

```bash
analysis_code/data_mc_systematics/make_phase2_report.py \
  --run-manifest results/simulation/data_mc_optical_scan/20260819_phase2_r_abs_6000evt/run_manifest.json \
  --analysis-dir results/data_mc/systematics/phase2_r_abs_6000evt
```

The completion guard checks all 56 statuses and output files before it can
invoke `run_systematics.py`; a partial scan is rejected. The report contains:

- combined and individual vector-PDF/PNG heatmaps for fitted `s`, frozen-Co JS,
  q50/q75/q90 transfer RMS, and P90 residual, with four explicitly labelled
  ridge representatives (`B`, `N`, `S`, `H`);
- an eight-panel comparison of those four ridge points and a six-panel
  comparison of the balanced point, current provisional baseline, and
  bare-stainless numerical control;
- short-label individual vector overlays (the full model ID remains in TSV and
  provenance instead of being clipped in the panel title);
- Korean `RESULTS.md` headed by the explicit conclusion that the scan has no
  unique best optical parameter pair;
- `REPORT_PROVENANCE.json` with hashes of all 56 ROOT files, manifests,
  metrics, code, and report artifacts.

Renderer smoke test:

```bash
analysis_code/data_mc_systematics/tests/run_phase2_renderer_test.py \
  /tmp/md_phase2_renderer_test
```

## High-stat, spatial, and final integrated reports

Merge the four original finalists, the two supplemental ridge points, and the
split wet/dry point without silently reusing a stale four-point metrics file:

```bash
analysis_code/data_mc_systematics/make_candidate_report.py \
  --run-manifest results/simulation/data_mc_optical_scan/20260819_final_candidates_20000evt/run_manifest.json \
  --run-manifest results/simulation/data_mc_optical_scan/20260819_final_candidates_supplemental_20000evt/run_manifest.json \
  --run-manifest results/simulation/data_mc_optical_scan/20260819_final_candidate_dry090_20000evt/run_manifest.json \
  --analysis-dir results/data_mc/systematics/final_candidates_combined_20000evt \
  --absolute-ratio-tolerance 0.10
```

The candidate report deliberately records the exact raw-P90 three-way tie
instead of selecting whichever tied row happens to occur first.  It separately
reports the closest shape response, joint absolute response, and Co-transfer
point; none is advertised as a unique material solution.

Combine the coarse/near-center source scans with the independent x=+50 mm
20k-event check:

```bash
analysis_code/data_mc_systematics/make_spatial_report.py \
  --spatial-manifest results/simulation/data_mc_optical_scan/20260819_spatial_dry_6000evt/run_manifest.json \
  --spatial-manifest results/simulation/data_mc_optical_scan/20260819_spatial_near_center_6000evt/run_manifest.json \
  --xp50-manifest results/simulation/data_mc_optical_scan/20260819_final_candidate_xp50_20000evt/run_manifest.json \
  --spatial-analysis-dir results/data_mc/systematics/spatial_dry_combined_6000evt \
  --xp50-analysis-dir results/data_mc/systematics/final_candidate_xp50_20000evt
```

The spatial report keeps centered-source/relative-PMT-response and shifted-
source/equal-PMT-response as separate hypotheses.  It also names both P90
estimators: the shape analyzer and the production scan's 0.5-NPE-binned
quantile.  Their sub-0.5-NPE difference is not treated as a physics effect.

After the component reports and the true-15-mV trigger diagnostics are stable,
assemble the compact final package:

```bash
analysis_code/data_mc_systematics/make_integrated_report.py
```

The default output is
`results/final_integrated_report_20260819` under this directory.  The script:

- recomputes every hash recorded by the three component reports;
- references all production ROOT files without copying them;
- hashes each per-source parallel-run manifest and ROOT validation JSON;
- hashes all seven production summaries and the real Cs/Co/background files;
- normalizes the N/H/dry/x=+50 true-15-mV clock-phase ranges into TSV/JSON;
- preserves vector PDF and PNG versions of the four principal figures; and
- writes `AGGREGATE_PROVENANCE.json` plus Korean `RESULTS.md`.

The four checked trigger inputs are retained under the stable nominal, high-R,
dry-surface, and x=+50 result directories.  Alternative checks can be supplied
with `--nominal-trigger/--nominal-validation`,
`--high-r-trigger/--high-r-validation`, `--dry-*`, and `--xp50-*`; their exact
hashes are stored in aggregate provenance.  No `/tmp` input is needed by the
default final report.

## Final-module Cs-137 center/±40 cm closure test

The added endpoint runs separate a fixed end/PMT response from a source-position
effect.  Reproduce the TTT-scaled background subtraction, all four discrete
sign/channel mapping checks, fresh calibrated-RAT validation, figures, Korean
conclusion, working preset, and SHA provenance with:

```bash
source simulation/env.sh
python3 analysis_code/data_mc_systematics/run_cs137_offset_analysis.py
```

The isolated default output is
`results/data_mc/systematics/cs137_offsets_final_module_20260819`.
The wrapper rejects any fresh 10k source run whose validation event counts,
RAT-manifest output hash, worker-event sum, or unique worker seeds fail its
cross-check.  Filename ±x and DAQ-channel↔physical-PMT mappings are not treated
as embedded metadata: all four hypotheses remain in `metrics.json`, while the
direct mapping is used only as the geometry/gradient display convention.

Create the content-locked 1920×1080 final Data–MC slide from that report with:

```bash
python3 analysis_code/data_mc_systematics/make_final_data_mc_slide.py
```

This preserves the report and adds `data_mc_final_summary_slide.png`, `.pdf`,
`.pptx`, and a SHA/QA manifest in the same result directory.  The PPTX is a
single 16:9 full-slide image made through the project's minimal PPTX writer;
the generator verifies its ZIP CRC, slide dimensions, and byte-identical
embedded PNG before completing.
