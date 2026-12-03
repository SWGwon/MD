# truck2: time stability and exploratory IBD search

Input: 63 immutable ROOT files in `/home/sgwon/MD/data/truck2`, 36,643,703 events,
2026-09-28 through 2026-10-01 (KST). Outputs:
`/home/sgwon/MD/results/truck2/20261002_time_stability/analysis_report.html` and
`analysis_report.pdf`. The HTML includes the complete Korean analysis and figures;
the PDF contains figures plus a concise summary. Raw ROOT files and prior studies
are not modified. Existing IBD code is imported from its source checkout.

Run sequentially (cached extractions are reused):

```bash
bash /home/sgwon/MD/analysis_code/truck2/time_stability/run.sh
```

The environment is the existing `analysis_code/IBD/.venv-s08`. No new packages
are required. This study is intentionally scoped to the fixed 63-file campaign;
use a new output directory and update the constants for a different campaign.
The final existing framework bundle is immutable. If its input/config/code changes,
use a new framework output rather than overwriting or silently reusing it.

## Methods and outputs

- `prepare.py`: chronological inventory, full SHA256 and embedded metadata/time
  validation through the existing IBD `ManifestBuilder`. Latest tree cycle only.
- `extract.py`: all scalars, then **every** CH0/CH1 waveform using the existing
  `gdls_comparison.analyze.extract`. First 100 sample baseline, Q60 and Q220,
  quality/coincidence, saturation, baseline RMS. Native charge checked on all rows.
- `time_series.py`: 60/300 s and per-file tables with actual observed exposure.
  Absolute time anchors have only metadata clock precision. No cross-file pairing.
- `time_statistics.py`: descriptive rates, 24 h harmonic plus linear/group terms
  with one-hour HAC, exploratory 30 min change scans corrected for overdispersion
  and all 10 metrics. Neither generator causality nor a daily cycle is established.
- `periodicity.py`: exact 50/60/100/120 Hz phase tests, 756 comparisons. The
  Poisson-null test cannot exclude a drifting or nonperiodic generator signal.
- Official IBD CLI: original DAY4 exploratory profile, four shifted controls,
  geometry/singles normalization, reverse and recorded-muon controls, joint
  within-segment block bootstrap. GUI-reopenable `ibd_framework/` bundle.
- `sensitivity.py`: eight declared profiles through the same `PairEvaluator` and
  graph logic. Common-waveform charge/quality, all-record isolation, varied timing,
  delayed threshold, veto threshold and main-shower veto. Equal-window subtraction
  here is a diagnostic; it does not include the official geometric alpha correction.
  `candidate_controls.parquet` includes both on and off rows, original file SHA,
  tree cycle, exact entry/TTT, charge and tail proxy. Rows are not truth IBD events.
- `source_comparison.py`: same-charge all-pair comparisons with the existing 0.6
  AmBe/Cf/background/Cs/Co60 references, common holdoff and source-background
  subtraction. These all-pair diagnostics intentionally differ from isolated
  candidates; source veto coverage and geometry differ. Single-exponential fits
  are diagnostics and their poor goodness of fit must not be hidden.
- `verify.py`: nine independent brute-force boundary cases, exact on/off parity
  with all 63 official framework segments, all 751,105 sensitivity candidate/control
  rows reconnected to cached original TTT/charge, time-bin conservation. Also full
  SHA256 of all five original reference RAW inputs and 64 distributed waveform
  cache comparisons per reference. `verification.json` contains evidence.
- `fit_components.py`: exploratory short exponential plus linear continuum,
  using the full time-block covariance, with 5–100, 10–100 and 5–150 μs ranges.
  The model-dependent short component is not an identified neutron or IBD rate.
- `report.py`: Korean standalone HTML, vector multipage PDF, PNG/PDF figure files.

DAQ live time, MeV calibration, validated particle PSD, complete muon history,
generator ON/OFF, mod configuration changes and reactor state/distance are unknown.
The accidental-subtracted correlated excess is **not** an IBD measurement or an
IBD significance. No absolute IBD upper limit or efficiency is inferred.

## Follow-up: baseline drift and apparent muon modulation

After the original pipeline, reproduce the follow-up in this order:

```bash
/home/sgwon/MD/analysis_code/IBD/.venv-s08/bin/python /home/sgwon/MD/analysis_code/truck2/time_stability/muon_stability.py
/home/sgwon/MD/analysis_code/IBD/.venv-s08/bin/python /home/sgwon/MD/analysis_code/truck2/time_stability/baseline_diagnostic.py
/home/sgwon/MD/analysis_code/IBD/.venv-s08/bin/python /home/sgwon/MD/analysis_code/truck2/time_stability/diagnostic_report.py
```

`muon_stability.py` compares veto thresholds, individual channels and coincidence
with main-channel peak times. These remain tags conditional on the main trigger,
not an independently measured muon flux. `baseline_diagnostic.py` folds 61 full
regular files by elapsed time from acquisition start and checks original waveforms
in six files using alternative baseline windows and detrending. The short file and
mod004 are excluded only from the common run-age curve, not the original analysis.

The Korean `baseline_veto_followup.html` contains these results and records the
user-confirmed location near Hanbit, inside an outdoor truck. The report generator
adds a visible follow-up link to `analysis_report.html` and preserves the original
as `analysis_report_before_followup.html`. Run it after `report.py`, which rebuilds
the main report. The original PDF and IBD selections are unchanged. Observed
restart-associated CH0 drift does not identify the responsible hardware component;
local pressure, truck temperature and generator operation have not been matched.

`temporal_followup.py` adds the next follow-up at
`temporal_followup/report.html`: it jointly fits acquisition-age effects and slow
calendar-time terms, checks all four channels in the existing raw samples, and
uses the embedded per-run maximum channel temperature (not truck air temperature).
Run it with the same Python environment after the preceding diagnostics. Its
`verification.json` checks time-bin alignment and model rank and fingerprints all
input tables. No temperature correction or new IBD selection is applied.

`kps_plan.py` builds `kps_plan/analysis_plan.html`, a prospective field-operation
analysis plan for the user-confirmed additional A 2 days, B 4 days, C 4 days
campaign under unchanged measurement conditions. It also creates empty site,
operations and environment log templates, a metric matrix, and an English abstract
draft that distinguishes existing results from planned work. Existing log templates
are preserved on rerun. This plan does not assert completed multi-site measurements.
