# Optical-gel data/MC comparison

This pipeline compares the final-module optical-gel measurements with fresh
RAT-PAC simulations made from the current detector geometry.

Run from anywhere:

```bash
/home/sgwon/MD/analysis_code/data_mc_comparison/run_optical_gel_data_mc_comparison.sh
```

The default inputs are:

- data: `data/final_module/optical_gel/{Cs137,Co60,background}_1hr_prod.root`
- primary MC: `Cs137_underfill_2L_mc.root` and `Co60_underfill_2L_mc.root`
  (exact 2 L underfill)
- systematic MC: `Cs137_mc.root` and `Co60_mc.root` (full fill)

Use `--data-dir`, `--mc-dir`, or `--output-dir` to override those directories.
The runner fails if any ROOT input or MC production manifest is missing.

## Definitions

- The highest-cycle `phys_tree` is used from each measured ROOT file.
- Measured total NPE is `(Charge_CH0 + Charge_CH1) * 0.003047797883`.
  The measurement HV was adjusted to a target gain of `1e7` (user-supplied
  condition). Values remain **nominal NPE** because the ROOT files do not carry
  a run-specific SPE charge calibration and uncertainty for each PMT.
- Background counts are scaled by the source/background first-to-last
  `SyncTime_TTT` span at 125 MHz. Exact first/last ticks and spans are recorded.
- Signed background-subtracted histograms are preserved in `comparison.root`.
  Negative bins are clipped to zero only for quantiles and normalized overlays.
- Quantiles and unit-area normalization use the established broad windows
  0--800 nominal NPE/PE for Cs-137 and 0--1500 for Co-60, in 0.5-NPE bins;
  figures show a narrower x-axis view.
- MC total PE is `mcpecount`; PMT PE values come from `mcPMTID` and `mcPMTNPE`.
  The MC shape sample requires `mcpecount > 0`, with zero values retained for an
  individual PMT when the other PMT has hits.
- Data and MC curves are independently normalized to unit area. Source activity
  and absolute rate are not compared.
- The measurement hardware trigger threshold was 15 mV with negative-polarity
  CH0-or-CH1 self-triggering. It is not applied to the primary MC because the
  current H6527 setup falls back to RAT's generic pulse/SPE-charge model rather
  than a validated H6527 electronics pulse/noise response.

The common response-scale check uses Cs-137 P90 to scale the exact-2-L-underfill
MC and then predicts Co-60 P90 without refitting. A corresponding full-fill
check is stored as a systematic. These are diagnostics, not precision energy or
optical calibrations: although the target gain is known, realized run-specific
SPE calibration, trigger response, source capsule/position, and optical-property
uncertainties remain.

A separate provisional trigger-sensitivity audit combines the stored per-PE MC
times/charges with RAT's generic fallback lognormal pulse, 50 ohm load, 2 ns
sampling, and a 15 mV negative channel-OR threshold. Across clock phases it
accepts 98.701--98.758% of nonzero-PE Cs-137 events and 99.276--99.324% of
nonzero-PE Co-60 events. Conditional P90 changes by less than 0.4% and moves
upward, so this provisional model cannot explain the approximately threefold
nominal data/MC response-scale difference. The audit is recorded in
`metrics.json` but is not applied to the primary spectra.

An archived May 2026 DAQ configuration has threshold register 14622; when
combined with the Cs-run median baselines it would imply effective CH0/CH1
threshold depths near 93.63/76.00 mV, not 15 mV. That file predates the August
data and is not embedded in the ROOT files, so it is retained only as a
provenance warning. The user-supplied 15 mV threshold is authoritative here.

The measured files do not encode their liquid fill state. Exact 2 L underfill is
therefore an explicit working assumption, and the full-fill comparison cannot by
itself identify which state was measured. The physical mapping of measured
CH0/CH1 to simulated PMT ID0/1 is also absent, so channel-asymmetry magnitude is
useful but left/right assignment is unverified.

## Outputs

The default output directory is
`results/data_mc/optical_gel/20260819_current_geometry_20000evt`.
It contains:

- `RESULTS.md`: human-readable metrics and interpretation
- `metrics.json` and `metrics.tsv`: machine-readable total and PMT quantiles
- `comparison.root`: signed, clipped, normalized, and MC histograms
- `Cs137_absolute_npe_overlay.{pdf,png}` and
  `Co60_absolute_npe_overlay.{pdf,png}`
- `Cs_calibrated_Co_prediction.{pdf,png}`
- `comparison_manifest.json`: SHA-256 hashes for all data/MC inputs, all four MC
  manifests, analysis sources, exact TTT spans, and generated artifacts
