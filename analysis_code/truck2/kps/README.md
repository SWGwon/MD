# KPS interim truck analysis, frozen 2026-10-06 snapshot

This analysis addresses truck deployment, response reproducibility, and an
exploratory IBD-like prompt/delayed candidate selection. It supersedes the earlier
neutron-background-first presentation narrative, not the earlier measured data.

## Reproduce this snapshot

Use `/home/sgwon/MD/analysis_code/IBD/.venv-s08/bin/python` to run, in order:

1. `analyze.py`
2. `summarize.py`
3. `verify.py`
4. `report.py`
5. `package.py`

Outputs: `/home/sgwon/MD/results/truck2/20261006_kps`.
The waveform caches under `results/truck2/20261006_campaign/cache` and
`results/truck2/20261006_source_precision/cache` are required; no ROOT rewriting occurs.
Primary output: `gamma_like_on_candidates.parquet`. Full control tables and broad
selection tables are also retained in the result directory. Parquet rows carry
file SHA256, tree cycle, entry indices, original TTT, G, PSD, and time shift.

`AnalysisConfig` in the existing IBD repository hard-codes a 60 ns DSP contract.
We therefore adapt only its pair enumeration/evaluator/graph algorithms and
explicitly describe our external 220 ns geometric charge. This is not an official
end-to-end IBD pipeline result or a validated S04 background-normalization bundle.

## Selection and statistics

- G = sqrt(Q220_CH0 * Q220_CH1), baseline first 100 samples, peak [-20,+200) ns.
- Main candidate: both G in [2000,16000), both gamma-like using Co60-only trained
  P40 thresholds, 5 <= dt < 100 us, recorded CH2/CH3 >=30 ADC OR veto,
  -20/+200 us veto, all-record isolation before prompt/after delayed 200 us,
  simultaneous rejection of pairs sharing an event.
- Broad diagnostic: both G in [2000,50000), no PSD. Sensitivity: 1 ms post-veto.
- Shift controls: 1/2/5/10 ms, equal-width windows and identical prompt core per
  60 s block. Equal-shift mean remains unvalidated for veto/isolation acceptance.
  Joint block covariance accounts for reused records across controls but cannot
  establish the physical correctness of the subtraction model.
- A/B response: mean of hourly quantiles, 5000 circular 2/4-file block resamples.
  No pre-specified equivalence tolerance; natural spectra are response proxies.

## Incorporating the remaining week

This directory is a FROZEN snapshot, not a daemon watching acquisition. Do not run
the old report unchanged on expanded data: narrative counts and planned/observed
labels are intentionally snapshot-specific. `analyze.py` stops if current ROOT
file membership differs from the inventoried snapshot.

1. Keep this snapshot. Create a new result directory and copy/version the analysis.
2. Inventory only finalized files with complete ROOT trees and metadata. Record
   actual site and motion boundaries from the operator; do not infer site C from
   a file index. The old campaign prepare.py labels every non-parking_2 file as
   parking_1, so its site classification MUST be updated for site C before use.
3. Reuse unchanged files by SHA; extract common Q60/Q220 and Q40 features only for
   new files using the existing campaign/source_precision extraction routines.
   Check TTT ordering, metadata, gate parity, acquisition configuration, and hash.
4. Replace this snapshot's index-based early/A/driving/B group mapping with an
   explicit file/prefix-to-site-and-motion manifest. Reject unknown mappings.
5. Keep G gates, source PSD thresholds, time windows and candidate logic unchanged.
   Add A/B/C aggregate and local before/after-move comparisons. Record changes to
   hardware/configuration explicitly; do not absorb them by renormalizing away.
6. Rerun independent validation and refresh every number/caption/conclusion and
   observed-vs-planned date. Only then claim two weeks and three measured sites.
7. “Unchanged response” requires a physically justified tolerance and uncertainty
   on the response observable; avoid turning the present observed difference into
   a retrospective pass threshold. If spectrum-shape differences remain, report
   their magnitude and retain the distinction from calibrated gain stability.

No source position efficiency, MeV scale, complete muon history, DAQ busy-time
correction, or true IBD detection efficiency is claimed.
