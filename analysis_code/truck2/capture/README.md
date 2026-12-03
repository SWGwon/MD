# Source-informed prompt / delayed capture candidate analysis

Outputs: `/home/sgwon/MD/results/truck2/20261007_capture`.
This addresses the 2026-10-07 request to distinguish gamma-like prompt from
capture-like delayed using source measurements and PSD, and to produce charge
2D and capture-candidate time 1D histograms.

## Reproduction

Interpreter: `/home/sgwon/MD/analysis_code/IBD/.venv-s08/bin/python`.
Run in this order (use the interpreter above, not the shell's Python):

1. `prepare.py` — finalized ROOT/sidecar inventory, unique raw SHA and nonoverlap
   checks, old verified cache reuse, extraction of added 4-channel waveforms.
2. `calibrate.py` — source-only gamma bands and capture-reference density ratio.
3. `selection.py --sources` — independent source/null validation.
4. `selection.py` — all inventoried field files.
5. `summarize.py`
6. `time_model.py` — descriptive mixture test, not a capture-lifetime estimator.
7. `verify.py`
8. `plots.py`
9. `report.py`
10. `package.py`

No raw file is modified. Input waveform caches from the earlier campaign and
source analyses are required. The source raw SHA values are checked against their
verified extraction provenance. New ROOT files are fully hashed during extraction.

## Physics and selection

G is sqrt(Q220_CH0 * Q220_CH1), in ADC sample. The baseline is the first 100 samples
and Q220 uses peak [-20,+200) ns. Q40 uses peak [-20,+20) ns and the stored float32
pedestal (the existing verified cache numerical contract). No charge sum or MeV
conversion is used in selection or main figures.

Gamma-like PSD: mean(1-Q40/Q220) between the Co60 training 1st and 95th percentiles,
in G strata 2–4, 4–8, 8–16, 16–32, 32–50k. These are source-reference bands, not
truth-labelled gamma efficiencies, particularly in the high-charge source tails.

Capture reference: Cf even 30-second blocks, high-tail prompt followed by gamma-like
delayed. The tag requires mean PSD above the gamma 95th percentile and both PMT
tails above their respective gamma medians. Count each delayed once per window;
subtract ten near equal-width time controls and source-free background. Retain the
signed 2D G/PSD histogram. Smooth at one bin per axis, nonnegative-regularize the
signal density, and regularize the background with 0.5 pseudocount per cell.
Choose the density-ratio threshold that retains about 50% of the training template.
The threshold and reference are fixed without field events. An evaluated event's
dt and prompt G are not classifier inputs.

Cf/Co60/background odd 30-second blocks, independent AmBe, Cs and Ba133 are validation
data. The validation source background is also held out. Template selection fractions
are not IBD or absolute neutron efficiencies.

Main profile gamma_capture: common waveform quality, gamma-like prompt, gamma-like
AND capture-score delayed, G in [2k,50k), recorded CH2/CH3 peak OR >=30 ADC veto with
[-20,+200) us windows. Count all ordered pairs. 2D uses 2.08–30 us. Time 1D uses the
same non-time selection over 2.08–2000 us. Sources have no recorded veto channels;
apply a common 2.08 us nonparalyzable holdoff, without claiming equal absolute efficiency.

The existing IBD repository's `pair_indices`, `window_membership`, and the isolated
control's `finish_graph` are reused. We do not pretend to supply an official DSP/MeV/
efficiency-normalized IBD bundle. The extra isolated profile requires no additional
source records from 200 us before prompt through 200 us after delayed and rejects
shared events. Its near-sideband subtraction fails the Co60 null test, so only its raw
candidate counts/tables are offered as diagnostics. The primary validated role
selection is gamma_capture, without that isolation cut.

Near control: actual pair dt 100–379.2 us, scaled by 0.1 for 2.08–30 us. Source data
have known 120 Hz rate modulation, making distant time controls biased. Field near
controls contain additional slow correlated activity: neither near nor far subtraction
is a validated pure-neutron/IBD yield. Per-file 60 s field / 30 s source block covariance
retains joint signal/control fluctuations; source-free variance is added for source
comparisons. Training uncertainty and source-to-field systematics are not propagated.

## Important interpretation

The selected delayed band begins around G16k because of the learned cut. The band
itself is not an observed new capture peak. Confidence in the selection comes from
independent Cf/AmBe excess and gamma-source null tests plus the time distributions.
The measured source charge response is broad. No narrow peak is manufactured.

The empirical source-time-template + slow exponential + constant model fails the
reported goodness-of-fit tests. Do not report its approximately 140 us slow slope as
a Gd capture lifetime, or its fast amplitude as a pure neutron rate.

## Adding more data

Preserve this dated result snapshot before using a new output directory. Copy/update
the common OUT path and run the sequence above. `prepare.py` uses finalized metadata,
absolute timestamps, file prefixes for parking labels, an explicit known motion
filename, and duplicate-SHA/overlap checks. It does not infer new motion intervals;
new driving files need explicit operator annotation. Old input files are verified
and feature caches are reused. Changed acquisition configurations must be reviewed
before interpreting a common source classifier as transferable.

If copying is active, incomplete inputs are listed in excluded_at_snapshot.json;
rerun prepare after they finalize. At the end, results.json records any ROOT files
that appeared after the snapshot. Freeze a complete snapshot before drawing claims.

## Output data

`aggregate.npz`: exact 2D on/near/far/wide counts, dt counts and block covariance.
`capture_time_histogram.csv`: original dt bin boundaries and counts, not just densities.
`gamma_capture_candidates.parquet`: full main on-time provenance and features.
`gamma_capture_isolated_candidates.parquet`: separate stricter raw candidate list.
`CAPTURE_MODEL.npz`: signed training/control histograms and the fixed score map.
The slide ZIP contains figures, report, code, numerical aggregates and 100 example
candidate rows; full candidate lists and waveform caches remain in the output tree.
