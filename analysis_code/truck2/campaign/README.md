# Truck2 expanded field campaign, 2026-10-06 snapshot

This directory analyzes the 138 ROOT files in `/home/sgwon/MD/data/truck2`:
80,238,462 records and 136.372975 hours of observed timestamp span. Outputs are
isolated under `/home/sgwon/MD/results/truck2/20261006_campaign`. Raw input files, previous
results, and existing IBD/source-analysis code are unchanged.

## Reproduce

```bash
bash /home/sgwon/MD/analysis_code/truck2/campaign/run.sh
```

The existing `analysis_code/IBD/.venv-s08` environment supplies numpy, scipy,
matplotlib, uproot and pyarrow. The run needs the original ROOT files, external
RAW sidecars/config snapshots, prior 63-file main waveform caches, and the
existing 0.6 GdLS source-reference results. Paths are explicit in `common.py`.
Use a new output directory and update the fixed snapshot assertions for future
data. Cached per-file summaries are not automatically invalidated by changes
to their analysis code; if definitions change, use a fresh output directory.

## Stages and definitions

- `prepare.py`: chronological inventory, embedded/external metadata, raw digest
  association, config hashes, event counts and TTT endpoints. No RAW modification.
- `extract.py`: first-100-sample baselines for all four channels, Q60/Q220 for
  main channels, timing/quality/saturation. Reuses old main waveforms only for
  unchanged inputs; final full ROOT SHA equality is independently verified.
  Native ROOT baseline windows differ (63 files: 411; 75 files: 150 samples).
  All native main charges are independently reconstructed or matched to the
  previously validated source cache, and every record's TTT/counter is checked.
- `summarize.py`: per-file, 60 s and 300 s summaries; 10 s relocation summaries;
  common charge/noise histograms; all-pair 1/2/5/10 ms shifted diagnostics through
  existing `truck2/source_comparison.py`; fixed 50/60/100/120 Hz phase tests.
- `statistics.py`: primary A = 46 full mod005 files, B = 42 mod007 files;
  2/4-file circular block bootstrap; temperature × local-clock common-support
  comparisons; run-age and channel-temperature summaries; pair covariance fits.
- `motion.py`: operator-identified part47 driving file; same first 540 s controls.
  All 46 A and 42 B full files, and a 61–65 C run-maximum-temperature A subset.
- `response_checks.py`: baseline/noise/charge-response comparisons and local
  pre/post time windows. Short-gap increase precedes driving; charge asymmetry
  already changes in the final nominally stationary A file.
- `isolated.py`: uses existing IBD `PairEvaluator` and graph logic with common
  waveform main AND veto processing. Baseline and two sensitivity profiles.
  Equal-shift subtraction is exploratory and omits official S04 opportunity
  corrections; this is not a GUI-reopenable S04 analysis bundle. Selected baseline
  on/off rows in `isolated/*.parquet` retain ROOT SHA, cycle, entries and TTT.
- `verify.py`: all-file time/count conservation and partitions; full SHA parity
  for 63 reused inputs; 768 independently recalculated distributed waveform
  records across eight files; full RAW SHA of three source controls; reconnects
  all 833,010 isolated on/off rows; 25 independent exhaustive pair checks.
- `report.py`: Korean self-contained HTML, 12 vector PDF/PNG figures, multipage
  figure PDF, figure claims/captions, and Claude handoff text.
- `package.py`: writes key findings, abstract draft, source fingerprints and
  a portable ZIP. Large feature caches and candidate parquet files stay local.

Rates divide by observed TTT span, not hardware live time. CH2/CH3 tags are
conditional on recorded CH0 AND CH1 triggers, not independent muon flux. Charge
is ADC·sample, not MeV. Site and date are confounded. The user identifies motion
at file level; the subsequent 995 s metadata gap is not continuous acquisition
or measured arrival-to-ready time. No efficiency, gain invariance, generator
causation, neutron truth count, or IBD detection is inferred.
